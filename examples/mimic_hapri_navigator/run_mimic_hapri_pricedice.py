"""End-to-end MIMIC-IV `haprI_repro` + Causal Navigator workflow for `pricedice`.

Streams the locked AJCC 48-hour ICU cohort in memory from BigQuery, idempotently
aligns Braden subscale headers against `mimiciv_icu.d_items` (`224054..224059`),
computes out-of-bag (OOB) Youden operating thresholds, excludes surveillance
missingness indicators from the ancestor-gated random forest, and evaluates four
recourse regimes across 80 strictly flagged high-risk test admissions:
  1. `flat_unpriced`      : Unpriced flat counterfactual search
  2. `flat_priced`        : Cost-weighted search WITHOUT a DAG (exposes proxy trap)
  3. `flat_locked_priced` : Cost-weighted search with proxies locked, NO SCM propagation
  4. `causal_priced`      : Two-pathway DAG ancestor gate + Causal SHAP + SCM propagation

Privacy & DUA invariant:
  - Row-level MIMIC records remain strictly in process memory (never written to disk).
  - Committed output (`results/mimic_hapri_pricedice_summary.json`) enforces
    patient-level and complementary small-cell suppression (`min_cell = 11`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.model_selection import train_test_split

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(REPO_ROOT / "python" / "src"))

from capre import (  # noqa: E402
    CapreExplainer,
    DAGSpec,
    HAPRI_AJCC_FEATURES,
    LinearStructuralModel,
    NAVIGATOR_CONCEPT_MAP,
    build_safe_recourse_summary,
    ensure_braden_d_items_labels,
    expand_conceptual_dag,
    hapri_ajcc_price_table,
    remap_pre20261017_braden_feature,
)

BILLING_PROJECT = os.environ.get("BQ_BILLING_PROJECT", "your-gcp-project")
BQ_TABLE = os.environ.get("BQ_HAPRI_TABLE", f"{BILLING_PROJECT}.haprI_repro.icu_analytic_v4")
SEED = 20260831
TEST_FRAC = 0.30
N_TOP_RISK = 50
N_ABOVE_CUT_BORDERLINE = 30
BUDGET = 4.5
MIN_CELL = 11

SIBLING_ROOT = REPO_ROOT.parent
NAVIGATOR_KIT_BRIDGE = Path(
    os.environ.get(
        "NAVIGATOR_BQ_BRIDGE_R",
        str(SIBLING_ROOT / "mimic-navigator-kit" / "R" / "navigator_bq_bridge.R"),
    )
)
HAPRI_DICE_SUMMARY = Path(
    os.environ.get(
        "HAPRI_DICE_SUMMARY_JSON",
        str(SIBLING_ROOT / "HAPrI-AJCC-reproduction-public" / "results" / "prediction_suite" / "dice_summary.json"),
    )
)


def fetch_ajcc_cohort_in_memory() -> pd.DataFrame:
    """Query `icu_analytic_v4` (`meets_ajcc_criteria == 1`, `eligible_last`) in memory."""
    cols_sql = ", ".join(["subject_id", "hadm_id", "hapri"] + HAPRI_AJCC_FEATURES)
    sql = (
        f"SELECT {cols_sql} "
        f"FROM `{BQ_TABLE}` "
        f"WHERE meets_ajcc_criteria = 1 "
        f"QUALIFY ROW_NUMBER() OVER (PARTITION BY subject_id ORDER BY icu_admission_rank DESC, hadm_id ASC) = 1 "
        f"ORDER BY hadm_id ASC"
    )

    try:
        from google.cloud import bigquery  # type: ignore

        client = bigquery.Client(project=BILLING_PROJECT)
        return client.query(sql).to_dataframe()
    except ImportError:
        pass

    if not NAVIGATOR_KIT_BRIDGE.exists():
        raise RuntimeError(
            f"BigQuery Python client unavailable and R bridge not found at {NAVIGATOR_KIT_BRIDGE}."
        )

    r_expr = "\n".join(
        [
            f"suppressPackageStartupMessages(source('{NAVIGATOR_KIT_BRIDGE.as_posix()}'))",
            f"sql <- {json.dumps(sql)}",
            f"df <- bq_fetch_frame('{BILLING_PROJECT}', sql)",
            "cat('__CSV_BEGIN__\\n')",
            "cat(readr::format_csv(df, na = ''))",
        ]
    )
    proc = subprocess.run(
        ["Rscript", "--vanilla", "-"],
        input=r_expr,
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Rscript BigQuery fetch failed (rc={proc.returncode}):\n{proc.stderr}")
    marker = "__CSV_BEGIN__\n"
    if marker not in proc.stdout:
        raise RuntimeError("Unexpected Rscript BigQuery output (missing CSV marker).")
    csv_text = proc.stdout.split(marker, 1)[1]
    return pd.read_csv(io.StringIO(csv_text), low_memory=False)


def impute_with_indicators(
    train_X: pd.DataFrame, X: pd.DataFrame
) -> tuple[pd.DataFrame, list[str]]:
    out = X.copy()
    ind = {}
    for c in train_X.columns:
        med = float(train_X[c].median())
        fill_val = 0.0 if np.isnan(med) else med
        if train_X[c].isna().any():
            ind[f"{c}_observed"] = (~X[c].isna()).astype(np.int8)
        out[c] = X[c].fillna(fill_val)
    ind_df = pd.DataFrame(ind, index=X.index)
    full = pd.concat([out, ind_df], axis=1)
    return full, list(ind_df.columns)


def main() -> None:
    print("[mimic-pricedice] Streaming AJCC eligible_last cohort from BigQuery in memory...", flush=True)
    frame = fetch_ajcc_cohort_in_memory()
    frame, braden_realigned = ensure_braden_d_items_labels(frame)
    frame["gender"] = frame["gender"].astype(str).str.upper().map({"M": 1.0, "F": 0.0})
    frame = frame.sort_values("hadm_id").reset_index(drop=True)

    n_total = len(frame)
    n_events = int(frame["hapri"].sum())
    print(
        f"[mimic-pricedice] Cohort loaded in memory: n={n_total:,}, events={n_events:,} "
        f"({100*n_events/n_total:.2f}%), braden_d_items_realigned={braden_realigned}",
        flush=True,
    )

    train_df, test_df = train_test_split(
        frame, test_size=TEST_FRAC, random_state=SEED, stratify=frame["hapri"]
    )
    train_X_raw = train_df[HAPRI_AJCC_FEATURES].reset_index(drop=True)
    test_X_raw = test_df[HAPRI_AJCC_FEATURES].reset_index(drop=True)
    y_train = train_df["hapri"].to_numpy(dtype=int)
    y_test = test_df["hapri"].to_numpy(dtype=int)

    train_imp, ind_cols = impute_with_indicators(train_X_raw, train_X_raw)
    test_imp, _ = impute_with_indicators(train_X_raw, test_X_raw)
    full_model_cols = HAPRI_AJCC_FEATURES + ind_cols

    icu_dag = DAGSpec.from_dagitty((HERE / "hapri_icu_dag.dagitty").read_text(encoding="utf-8"))
    nav_snap = json.loads((HERE / "navigator_albumin_dag_snapshot.json").read_text(encoding="utf-8"))
    nav_expanded = expand_conceptual_dag(nav_snap["dagittyText"], NAVIGATOR_CONCEPT_MAP)

    anc_cols = sorted(icu_dag.ancestors("hapri", observed_only=True) & set(HAPRI_AJCC_FEATURES))
    non_anc_cols = sorted(icu_dag.non_ancestors("hapri", observed_only=True) & set(HAPRI_AJCC_FEATURES))
    confounded_anc_cols = sorted(icu_dag.confounded_ancestors("hapri") & set(HAPRI_AJCC_FEATURES))

    # Exclude `*_observed` indicators from rf_anc because x_observed == (count_x_48h > 0)
    print(
        f"[mimic-pricedice] Fitting OOB full RF ({len(full_model_cols)} cols) and surveillance-free ancestor RF ({len(anc_cols)} cols)...",
        flush=True,
    )
    rf_full = RandomForestClassifier(
        n_estimators=300, min_samples_leaf=5, oob_score=True, n_jobs=-1, random_state=SEED
    ).fit(train_imp[full_model_cols], y_train)
    rf_anc = RandomForestClassifier(
        n_estimators=300, min_samples_leaf=5, oob_score=True, n_jobs=-1, random_state=SEED
    ).fit(train_imp[anc_cols], y_train)

    # Out-of-bag Youden thresholds prevent in-sample forest overfitting
    oob_full = rf_full.oob_decision_function_[:, 1]
    fpr, tpr, thr = roc_curve(y_train, oob_full)
    cut_full = float(thr[np.argmax(tpr - fpr)])

    oob_anc = rf_anc.oob_decision_function_[:, 1]
    fpr_a, tpr_a, thr_a = roc_curve(y_train, oob_anc)
    cut_anc = float(thr_a[np.argmax(tpr_a - fpr_a)])

    p_test_full = rf_full.predict_proba(test_imp[full_model_cols])[:, 1]
    p_test_anc = rf_anc.predict_proba(test_imp[anc_cols])[:, 1]
    auc_full = float(roc_auc_score(y_test, p_test_full))
    auc_anc = float(roc_auc_score(y_test, p_test_anc))

    rf_full.n_jobs = 1
    rf_anc.n_jobs = 1
    print(
        f"[mimic-pricedice] Test AUROC: full={auc_full:.4f} (OOB cut={cut_full:.4f}), "
        f"surveillance-free ancestor RF={auc_anc:.4f} (OOB cut={cut_anc:.4f})",
        flush=True,
    )

    # Strictly flagged above-threshold queries on BOTH models (zero already-below-threshold stays!)
    rng = np.random.default_rng(SEED)
    both_flagged = np.flatnonzero((p_test_full > cut_full + 0.01) & (p_test_anc > cut_anc + 0.01))
    ranked_flagged = both_flagged[np.argsort(-p_test_full[both_flagged])]
    top = ranked_flagged[:N_TOP_RISK]
    borderline_pool = np.setdiff1d(
        np.flatnonzero(
            (p_test_full > cut_full + 0.005)
            & (p_test_full <= cut_full * 1.35)
            & (p_test_anc > cut_anc + 0.005)
            & (p_test_anc <= cut_anc * 1.35)
        ),
        top,
    )
    borderline = rng.choice(
        borderline_pool, size=min(N_ABOVE_CUT_BORDERLINE, len(borderline_pool)), replace=False
    )
    queries = np.unique(np.concatenate([top, borderline]))
    print(
        f"[mimic-pricedice] Evaluating {len(queries)} strictly flagged high-risk test stays across 4 modes...",
        flush=True,
    )

    train_features_df = train_imp[HAPRI_AJCC_FEATURES].copy()
    scm = LinearStructuralModel(icu_dag, outcome="hapri").fit(train_features_df)
    price_table = hapri_ajcc_price_table(HAPRI_AJCC_FEATURES)

    # Instantiate once using observed pre-imputation train_X_raw for unshrunken SDs and quantiles
    explainer = CapreExplainer(
        predict_proba_fn=lambda X_feat: rf_anc.predict_proba(X_feat[anc_cols])[:, 1],
        causal_predict_proba_fn=lambda X_feat: rf_anc.predict_proba(X_feat[anc_cols])[:, 1],
        train_df=train_features_df,
        raw_train_df=train_X_raw,
        feature_columns=HAPRI_AJCC_FEATURES,
        outcome="hapri",
        price_table=price_table,
        dag=icu_dag,
        scm=scm,
    )

    results_by_mode: dict[str, list] = {
        "flat_unpriced": [],
        "flat_priced": [],
        "flat_locked_priced": [],
        "causal_priced": [],
    }

    for q_idx in queries:
        q_row = test_imp.iloc[q_idx]
        fixed_ind = {c: int(q_row[c]) for c in ind_cols}

        def pred_full_for_patient(X_feat: pd.DataFrame) -> np.ndarray:
            ind_mat = pd.DataFrame(
                {c: np.full(len(X_feat), fixed_ind[c], dtype=np.int8) for c in ind_cols},
                index=X_feat.index,
            )
            full_mat = pd.concat([X_feat[HAPRI_AJCC_FEATURES], ind_mat], axis=1)
            return rf_full.predict_proba(full_mat[full_model_cols])[:, 1]

        q_feat = q_row[HAPRI_AJCC_FEATURES]
        for m, cut in (
            ("flat_unpriced", cut_full),
            ("flat_priced", cut_full),
            ("flat_locked_priced", cut_anc),
            ("causal_priced", cut_anc),
        ):
            results_by_mode[m].append(
                explainer.explain(
                    q_feat,
                    threshold=cut,
                    budget=BUDGET,
                    mode=m,
                    total_cfs=3,
                    max_bundle_size=2,
                    seed=SEED,
                    predict_proba_override=pred_full_for_patient,
                )
            )

    mode_summaries = {
        m: build_safe_recourse_summary(res_list, mode_label=m, min_cell=MIN_CELL)
        for m, res_list in results_by_mode.items()
    }

    dice_ml_ref = None
    if HAPRI_DICE_SUMMARY.exists():
        raw_dice = json.loads(HAPRI_DICE_SUMMARY.read_text(encoding="utf-8"))
        is_pre_fix = str(raw_dice.get("build_id", "")) < "20261017"
        unsuppressed = [
            r for r in raw_dice.get("per_feature_summary", []) if r.get("suppressed_small_cell") == 0
        ]
        remapped_all = []
        for r in unsuppressed:
            entry = dict(r)
            raw_feat = str(r["feature"])
            true_feat = remap_pre20261017_braden_feature(raw_feat) if is_pre_fix else raw_feat
            entry["feature_d_items_verified"] = true_feat
            remapped_all.append(entry)
        dice_ml_ref = {
            "source": "HAPrI-AJCC-reproduction-public/results/prediction_suite/dice_summary.json",
            "build_id": raw_dice.get("build_id"),
            "braden_headers_remapped_to_d_items": bool(is_pre_fix),
            "n_queries": raw_dice["queries"]["n"],
            "n_with_counterfactuals": raw_dice["queries"]["n_with_counterfactuals"],
            "top_changed_features": remapped_all[:12],
            "all_braden_features_d_items_verified": [
                e for e in remapped_all if str(e["feature_d_items_verified"]).startswith("min_Braden_")
            ],
        }

    out_payload = {
        "build_timestamp_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "data_source": {
            "cohort_description": "MIMIC-IV v3.1 first-48h adult ICU landmark cohort (meets_ajcc_criteria == 1, eligible_last, first-stay ICU HAPrI)",
            "in_memory_only": True,
            "braden_d_items_realigned_at_runtime": bool(braden_realigned),
            "n_cohort": n_total,
            "n_events": n_events,
            "prevalence": round(n_events / n_total, 4),
            "train_n": int(len(train_df)),
            "test_n": int(len(test_df)),
        },
        "discrimination_check": {
            "n_base_predictors": len(HAPRI_AJCC_FEATURES),
            "n_missingness_indicators_in_full_rf": len(ind_cols),
            "rf_full_43_predictors_plus_indicators_test_auc": round(auc_full, 4),
            "rf_ancestor_27_predictors_no_indicators_test_auc": round(auc_anc, 4),
            "oob_youden_threshold_full": round(cut_full, 4),
            "oob_youden_threshold_ancestor": round(cut_anc, 4),
            "n_ancestors": len(anc_cols),
            "n_confounded_ancestors": len(confounded_anc_cols),
            "n_latent_nodes": len(icu_dag.latent_nodes),
            "n_rejected_surveillance_non_ancestors": len(non_anc_cols),
            "rejected_non_ancestors": non_anc_cols,
        },
        "navigator_dag_check": {
            "study_name": nav_snap["studyName"],
            "expanded_ancestors_of_hapri": sorted(nav_expanded.ancestors("hapri", observed_only=True)),
            "expanded_non_ancestors_of_hapri": sorted(nav_expanded.non_ancestors("hapri", observed_only=True)),
        },
        "queries": {
            "n": int(len(queries)),
            "selection": "strictly flagged above OOB Youden threshold on both full and ancestor RFs",
            "n_top_risk": int(len(top)),
            "n_above_threshold_borderline": int(len(queries) - len(top)),
            "budget": BUDGET,
            "min_distinct_patient_cell_suppression": MIN_CELL,
        },
        "published_dice_ml_reference": dice_ml_ref,
        "modes": mode_summaries,
    }

    out_dir = HERE / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "mimic_hapri_pricedice_summary.json"
    out_file.write_text(json.dumps(out_payload, indent=2, allow_nan=False), encoding="utf-8")
    print(f"[mimic-pricedice] Wrote DUA-safe summary to {out_file}", flush=True)
    for m, s in mode_summaries.items():
        print(
            f"  {m:18s}: n_recourse={s['n_with_recourse']} (rate={s['classifier_flip_rate']}, note={s['flip_suppression_note']}), "
            f"proxy_share={s['primary_option_proxy_share_among_flipped']} ({s['proxy_suppression_note']}), "
            f"median_cost={s['median_cost_among_flipped']}",
            flush=True,
        )


if __name__ == "__main__":
    main()
