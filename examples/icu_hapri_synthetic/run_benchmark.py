"""Synthetic ICU Pressure-Injury Benchmark, Price-Ratio Curve & Confounding Sweep.

Implements a Coleman et al. (2014) two-pathway ICU structural causal model:
  - Bedside nursing offloading (`braden_mobility`, `repositioning_q2h`) reduces
    mechanical boundary load and preserves microvascular reperfusion (`tissue_tolerance`).
  - Enteral feeding (`nutrition_kcal_pct`) supports metabolic `tissue_tolerance`
    without altering 48-hour `serum_albumin`, which reflects negative acute-phase
    transcapillary escape driven by `U_sev` (Soeters et al., 2019).
  - Diagnostic surveillance counts (`lab_count_48h`, `lactate_draws_48h`) are
    acuity-driven non-ancestor sinks (`Anc_G` exclusion).

Compares four counterfactual recourse regimes:
  1. `flat_unpriced`      : Unweighted counterfactual search on flat predictor.
  2. `flat_priced`        : Cost-weighted search WITHOUT a DAG (exposes proxy trap).
  3. `flat_locked_priced` : Cost-weighted search with proxies manually locked,
                            WITHOUT SCM mediator propagation (isolates mediator starvation).
  4. `causal_priced`      : DAG ancestor gate + Causal-SHAP + SCM Abduct-Act-Predict
                            propagation + convex scope-subadditive clinical action budget.

Also varies how much of the graph is supplied while the cases, prices, budget and cutoff
stay fixed (`results/graph_knowledge_ladder.json`):
  1. `no_graph`           : Prices only.
  2. `records_only`       : The two counts do not affect the outcome; nothing else is asserted.
  3. `roles`              : Baseline, levers, mediators and records, in that order.
  4. `full_graph`         : Every arrow of the generating graph.
Three checks sit beside these: `roles_wired_mediators` (roles plus the arrow from albumin to tissue
tolerance), `roles_no_lever_albumin` (roles without the arrows from the levers to albumin) and
`roles_fixed_albumin` (both changes at once, by placing albumin in the baseline tier).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

from joblib import Parallel, delayed
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score, roc_curve

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "python" / "src"))

from capre import CapreExplainer, DAGSpec, LeverSpec, PriceTable  # noqa: E402

FEATURES = [
    "bmi",
    "braden_mobility",
    "repositioning_q2h",
    "nutrition_kcal_pct",
    "tissue_tolerance",
    "serum_albumin",
    "lab_count_48h",
    "lactate_draws_48h",
]
ANC_FEATURES = [
    "bmi",
    "braden_mobility",
    "repositioning_q2h",
    "nutrition_kcal_pct",
    "tissue_tolerance",
    "serum_albumin",
]


def sigmoid(z: np.ndarray | float) -> np.ndarray | float:
    return 1.0 / (1.0 + np.exp(-z))


def generate_icu_scm_cohort(
    n: int = 4000, seed: int = 20261127, gamma_u: float = 1.0
) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    u_sev = rng.normal(0.0, 1.0, size=n)
    bmi = np.clip(rng.normal(29.0, 6.5, size=n), 16.0, 52.0)

    braden_mobility = np.clip(
        np.round(2.5 - 0.45 * gamma_u * u_sev + rng.normal(0.0, 0.70, size=n)), 1.0, 4.0
    )
    repositioning_q2h = np.clip(
        np.round(8.0 - 0.65 * gamma_u * u_sev + rng.normal(0.0, 1.8, size=n)), 2.0, 12.0
    )
    nutrition_kcal_pct = np.clip(
        65.0 - 12.0 * gamma_u * u_sev + rng.normal(0.0, 16.0, size=n), 10.0, 100.0
    )

    # Negative acute-phase reactant (Soeters et al., 2019): driven by u_sev, not 48h nutrition
    serum_albumin = np.clip(
        3.1 - 0.48 * gamma_u * u_sev + rng.normal(0.0, 0.30, size=n),
        1.4,
        4.8,
    )

    # Coleman (2014) internal tissue tolerance: microvascular reperfusion, nutrition, oncotic edema
    tissue_tolerance = (
        0.55 * (braden_mobility - 2.5)
        + 0.14 * (repositioning_q2h - 8.0)
        + 0.016 * (nutrition_kcal_pct - 65.0)
        + 0.22 * (serum_albumin - 3.1)
        - 0.60 * gamma_u * u_sev
        + rng.normal(0.0, 0.35, size=n)
    )

    # Diagnostic surveillance proxies remain driven by u_sev in all regimes
    lab_count_48h = np.clip(
        np.round(12.0 + 9.5 * np.maximum(0.0, u_sev + 0.4) + rng.normal(0.0, 2.5, size=n)),
        2.0,
        55.0,
    )
    lactate_draws_48h = np.clip(
        np.round(1.5 + 3.2 * np.maximum(0.0, u_sev + 0.2) + rng.normal(0.0, 1.0, size=n)),
        0.0,
        20.0,
    )

    true_logit = (
        -1.45
        + 0.95 * u_sev
        + 0.065 * (bmi - 28.0)
        - 0.62 * (braden_mobility - 2.0)
        - 0.22 * (repositioning_q2h - 8.0)
        - 0.72 * tissue_tolerance
        - 0.42 * (serum_albumin - 3.0)
    )
    hapri = rng.binomial(1, sigmoid(true_logit))

    df = pd.DataFrame({
        "bmi": np.round(bmi, 2),
        "braden_mobility": braden_mobility,
        "repositioning_q2h": repositioning_q2h,
        "nutrition_kcal_pct": np.round(nutrition_kcal_pct, 1),
        "tissue_tolerance": np.round(tissue_tolerance, 3),
        "serum_albumin": np.round(serum_albumin, 2),
        "lab_count_48h": lab_count_48h,
        "lactate_draws_48h": lactate_draws_48h,
        "hapri": hapri,
    })
    return df, u_sev


def oracle_interventional_risk(
    factual_row: pd.Series, u_sev_val: float, actions: dict[str, float], gamma_u: float = 1.0
) -> float:
    """True unit-level P(Y^{do(X_S = x'_S)} = 1 | x, u) under the ground-truth SCM."""
    u_alb = (
        float(factual_row["serum_albumin"])
        - 3.1
        + 0.48 * gamma_u * u_sev_val
    )
    u_tol = (
        float(factual_row["tissue_tolerance"])
        - 0.55 * (float(factual_row["braden_mobility"]) - 2.5)
        - 0.14 * (float(factual_row["repositioning_q2h"]) - 8.0)
        - 0.016 * (float(factual_row["nutrition_kcal_pct"]) - 65.0)
        - 0.22 * (float(factual_row["serum_albumin"]) - 3.1)
        + 0.60 * gamma_u * u_sev_val
    )

    bmi = float(actions.get("bmi", factual_row["bmi"]))
    mob = float(actions.get("braden_mobility", factual_row["braden_mobility"]))
    rep = float(actions.get("repositioning_q2h", factual_row["repositioning_q2h"]))
    nut = float(actions.get("nutrition_kcal_pct", factual_row["nutrition_kcal_pct"]))

    alb = float(
        actions.get(
            "serum_albumin",
            np.clip(3.1 - 0.48 * gamma_u * u_sev_val + u_alb, 1.4, 4.8),
        )
    )
    tol = float(
        actions.get(
            "tissue_tolerance",
            0.55 * (mob - 2.5)
            + 0.14 * (rep - 8.0)
            + 0.016 * (nut - 65.0)
            + 0.22 * (alb - 3.1)
            - 0.60 * gamma_u * u_sev_val
            + u_tol,
        )
    )

    logit = (
        -1.45
        + 0.95 * u_sev_val
        + 0.065 * (bmi - 28.0)
        - 0.62 * (mob - 2.0)
        - 0.22 * (rep - 8.0)
        - 0.72 * tol
        - 0.42 * (alb - 3.0)
    )
    return float(sigmoid(logit))


def build_dag_and_prices() -> tuple[DAGSpec, PriceTable]:
    dag = DAGSpec.from_dagitty("""
    dag {
      U_sev [latent]
      U_sev -> braden_mobility
      U_sev -> repositioning_q2h
      U_sev -> nutrition_kcal_pct
      U_sev -> serum_albumin
      U_sev -> tissue_tolerance
      U_sev -> lab_count_48h
      U_sev -> lactate_draws_48h
      U_sev -> hapri
      bmi -> hapri
      braden_mobility -> tissue_tolerance
      braden_mobility -> hapri
      repositioning_q2h -> tissue_tolerance
      repositioning_q2h -> hapri
      nutrition_kcal_pct -> tissue_tolerance
      serum_albumin -> tissue_tolerance
      serum_albumin -> hapri
      tissue_tolerance -> hapri
    }
    """)
    prices = PriceTable.from_list(
        [
            LeverSpec("braden_mobility", modifiable=True, setup_cost=0.4, cost_up=0.9, cost_down=math.inf, convexity=1.15, bounds=(1.0, 4.0), step=1.0, domain="nursing_mobility", rationale="progressive mobilization protocol"),
            LeverSpec("repositioning_q2h", modifiable=True, setup_cost=0.3, cost_up=0.7, cost_down=math.inf, convexity=1.15, bounds=(2.0, 12.0), step=1.0, domain="nursing_mobility", rationale="scheduled turning bundle"),
            LeverSpec("nutrition_kcal_pct", modifiable=True, setup_cost=0.7, cost_up=1.1, cost_down=math.inf, convexity=1.20, bounds=(10.0, 100.0), step=10.0, domain="nutrition", rationale="enteral nutrition consult"),
            LeverSpec("serum_albumin", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="physiology", rationale="negative acute-phase albumin state"),
            LeverSpec("tissue_tolerance", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="physiology", rationale="endogenous physiological mediator"),
            LeverSpec("bmi", modifiable=True, setup_cost=8.0, cost_up=15.0, cost_down=15.0, bounds=(16.0, 52.0), domain="chronic", rationale="not modifiable on index ICU stay"),
            LeverSpec("lab_count_48h", modifiable=True, setup_cost=0.1, cost_up=0.15, cost_down=0.15, bounds=(2.0, 55.0), step=2.0, domain="diagnostics", rationale="diagnostic ordering frequency"),
            LeverSpec("lactate_draws_48h", modifiable=True, setup_cost=0.1, cost_up=0.15, cost_down=0.15, bounds=(0.0, 20.0), step=1.0, domain="diagnostics", rationale="lactate ordering frequency"),
        ],
        domain_setup_costs={"nursing_mobility": 0.45},
    )
    return dag, prices


def build_graph_ladder_arms() -> list[tuple[str, str, DAGSpec]]:
    """Arms (label, search mode, graph) ordered by how much of the generating graph is supplied."""
    full_dag, _ = build_dag_and_prices()
    levers = ["braden_mobility", "repositioning_q2h", "nutrition_kcal_pct"]
    records = ["lab_count_48h", "lactate_draws_48h"]
    records_dag = DAGSpec.from_tiers("hapri", features=ANC_FEATURES, sinks=records)
    roles_dag = DAGSpec.from_tiers(
        "hapri", baseline=["bmi"], levers=levers, mediators=["serum_albumin", "tissue_tolerance"], sinks=records
    )
    # Check: drawing the arrow between the two mediators should leave linear propagation unchanged
    roles_wired_dag = DAGSpec.from_edges(
        edges=[*roles_dag.edges, ("serum_albumin", "tissue_tolerance")], nodes=roles_dag.nodes
    )
    # Sensitivity: the analyst also knows 48-hour albumin does not respond to the levers (Soeters et al., 2019).
    # That removes the lever-to-albumin arrows. It also settles the order of the two mediators, so the arrow
    # from albumin to tissue tolerance stays possible. The baseline tier makes both changes.
    roles_no_lever_albumin_dag = DAGSpec.from_edges(
        edges=[e for e in roles_dag.edges if e not in [(a, "serum_albumin") for a in levers]], nodes=roles_dag.nodes
    )
    roles_fixed_albumin_dag = DAGSpec.from_tiers(
        "hapri", baseline=["bmi", "serum_albumin"], levers=levers, mediators=["tissue_tolerance"], sinks=records
    )
    return [
        ("no_graph", "flat_priced", full_dag),  # flat_priced never reads the graph
        ("records_only", "causal_priced", records_dag),
        ("roles", "causal_priced", roles_dag),
        ("roles_wired_mediators", "causal_priced", roles_wired_dag),
        ("roles_no_lever_albumin", "causal_priced", roles_no_lever_albumin_dag),
        ("roles_fixed_albumin", "causal_priced", roles_fixed_albumin_dag),
        ("full_graph", "causal_priced", full_dag),
    ]


def evaluate_scm_setting(
    seed: int, gamma_u: float, budget: float = 5.5, arms: list[tuple[str, str, DAGSpec]] | None = None
) -> dict:
    df, u_sev = generate_icu_scm_cohort(n=4000, seed=seed, gamma_u=gamma_u)
    train_df = df.iloc[:2800].reset_index(drop=True)
    test_df = df.iloc[2800:].reset_index(drop=True)
    u_test = u_sev[2800:]

    rf_all = RandomForestClassifier(
        n_estimators=250, min_samples_leaf=10, oob_score=True, n_jobs=-1, random_state=seed
    ).fit(train_df[FEATURES], train_df["hapri"])
    rf_anc = RandomForestClassifier(
        n_estimators=250, min_samples_leaf=10, oob_score=True, n_jobs=-1, random_state=seed
    ).fit(train_df[ANC_FEATURES], train_df["hapri"])

    oob_all = rf_all.oob_decision_function_[:, 1]
    fpr, tpr, thr = roc_curve(train_df["hapri"], oob_all)
    tau_all = float(thr[np.argmax(tpr - fpr)])

    oob_anc = rf_anc.oob_decision_function_[:, 1]
    fpr_a, tpr_a, thr_a = roc_curve(train_df["hapri"], oob_anc)
    tau_anc = float(thr_a[np.argmax(tpr_a - fpr_a)])

    rf_all.n_jobs = 1
    rf_anc.n_jobs = 1

    p_test_all = rf_all.predict_proba(test_df[FEATURES])[:, 1]
    p_test_anc = rf_anc.predict_proba(test_df[ANC_FEATURES])[:, 1]
    auc_all = float(roc_auc_score(test_df["hapri"], p_test_all))
    auc_anc = float(roc_auc_score(test_df["hapri"], p_test_anc))

    tau_eval = round(0.5 * (tau_all + tau_anc), 4)
    true_pre = np.array([
        oracle_interventional_risk(test_df.iloc[i], float(u_test[i]), {}, gamma_u=gamma_u)
        for i in range(len(test_df))
    ])
    flagged_idx = np.flatnonzero(
        (p_test_all >= tau_eval + 0.06)
        & (p_test_anc >= tau_eval + 0.06)
        & (true_pre >= tau_eval + 0.06)
    )[:80]

    dag, prices = build_dag_and_prices()
    if arms is None:
        arms = [(m, m, dag) for m in ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced")]

    stds = {c: float(train_df[c].std(ddof=1)) for c in FEATURES}
    summary_by_mode: dict[str, dict] = {}

    for label, mode, arm_dag in arms:
        explainer = CapreExplainer(
            predict_proba_fn=lambda X: rf_all.predict_proba(X[FEATURES])[:, 1],
            causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[ANC_FEATURES])[:, 1],
            train_df=train_df,
            feature_columns=FEATURES,
            outcome="hapri",
            price_table=prices,
            dag=arm_dag,
        )
        n_flipped = 0
        n_true_recourse = 0
        n_proxy_cheated = 0
        n_infeasible_bmi = 0
        n_unmodifiable_mediator = 0
        oracle_drops_flipped: list[float] = []
        oracle_drops_all: list[float] = []
        real_costs: list[float] = []
        lever_counts: dict[str, int] = {f: 0 for f in FEATURES}

        for idx in flagged_idx:
            q = test_df.iloc[idx]
            u_val = float(u_test[idx])
            t_before = float(true_pre[idx])
            res = explainer.explain(
                q, threshold=tau_eval, budget=budget, mode=mode, total_cfs=3, max_bundle_size=2, seed=seed
            )
            if not res.options:
                oracle_drops_all.append(0.0)
                continue

            top_opt = res.options[0]
            n_flipped += 1
            acts = top_opt.actions
            for f in acts:
                lever_counts[f] += 1
            if "lab_count_48h" in acts or "lactate_draws_48h" in acts:
                n_proxy_cheated += 1
            if "bmi" in acts:
                n_infeasible_bmi += 1
            if "tissue_tolerance" in acts or "serum_albumin" in acts:
                n_unmodifiable_mediator += 1

            t_after = oracle_interventional_risk(q, u_val, acts, gamma_u=gamma_u)
            oracle_drops_flipped.append(t_before - t_after)
            oracle_drops_all.append(t_before - t_after)
            if t_after <= tau_eval:
                n_true_recourse += 1

            rc = prices.total_cost({f: float(q[f]) for f in FEATURES}, acts, scale_by=stds)
            if math.isfinite(rc):
                real_costs.append(rc)

        n_q = len(flagged_idx)
        summary_by_mode[label] = {
            "n_queries": int(n_q),
            "n_flipped": int(n_flipped),
            "model_flip_rate": round(n_flipped / n_q, 4),
            "n_oracle_recourse": int(n_true_recourse),
            "oracle_causal_recourse_rate": round(n_true_recourse / n_q, 4),
            "oracle_precision_among_flips": round(n_true_recourse / max(1, n_flipped), 4),
            "proxy_shortcut_share_among_flips": round(n_proxy_cheated / max(1, n_flipped), 4),
            "chronic_bmi_share_among_flips": round(n_infeasible_bmi / max(1, n_flipped), 4),
            "direct_mediator_override_share_among_flips": round(n_unmodifiable_mediator / max(1, n_flipped), 4),
            "mean_oracle_risk_drop_among_flips": (
                round(float(np.mean(oracle_drops_flipped)), 4) if oracle_drops_flipped else 0.0
            ),
            "mean_oracle_risk_drop_unconditional": round(float(np.mean(oracle_drops_all)), 4),
            "median_real_action_cost_finite": (
                round(float(np.median(real_costs)), 4) if real_costs else None
            ),
            "top_option_lever_counts": {k: v for k, v in lever_counts.items() if v > 0},
        }

    return {
        "gamma_u": gamma_u,
        "seed": seed,
        "n_queries": int(len(flagged_idx)),
        "test_auc_all_features": round(auc_all, 4),
        "test_auc_ancestor_features": round(auc_anc, 4),
        "oob_youden_tau": tau_eval,
        "action_budget": budget,
        "modes": summary_by_mode,
    }


def compute_price_ratio_sweep(
    seeds: tuple[int, ...] = (20261127, 20261128, 20261129), budget: float = 5.5
) -> dict:
    """Evaluate relative proxy-to-nursing price ratio curve pooled across the 3 seeds (240 stays)."""
    base_nursing_slope = 0.8
    ratios = [0.10, 0.20, 0.35, 0.60, 1.00, 1.50, 2.20]
    agg = {r: {"fp_flips": 0, "fp_proxy": 0, "fp_oracle": 0} for r in ratios}
    total_q = 0
    total_cp_oracle = 0
    dag, base_pt = build_dag_and_prices()

    for seed in seeds:
        df, u_sev = generate_icu_scm_cohort(n=4000, seed=seed, gamma_u=1.0)
        train_df = df.iloc[:2800].reset_index(drop=True)
        test_df = df.iloc[2800:].reset_index(drop=True)
        u_test = u_sev[2800:]

        rf_all = RandomForestClassifier(
            n_estimators=250, min_samples_leaf=10, oob_score=True, n_jobs=-1, random_state=seed
        ).fit(train_df[FEATURES], train_df["hapri"])
        rf_anc = RandomForestClassifier(
            n_estimators=250, min_samples_leaf=10, oob_score=True, n_jobs=-1, random_state=seed
        ).fit(train_df[ANC_FEATURES], train_df["hapri"])

        oob_all = rf_all.oob_decision_function_[:, 1]
        fpr, tpr, thr = roc_curve(train_df["hapri"], oob_all)
        tau_all = float(thr[np.argmax(tpr - fpr)])

        oob_anc = rf_anc.oob_decision_function_[:, 1]
        fpr_a, tpr_a, thr_a = roc_curve(train_df["hapri"], oob_anc)
        tau_anc = float(thr_a[np.argmax(tpr_a - fpr_a)])
        tau_eval = round(0.5 * (tau_all + tau_anc), 4)

        rf_all.n_jobs = 1
        rf_anc.n_jobs = 1

        p_test_all = rf_all.predict_proba(test_df[FEATURES])[:, 1]
        p_test_anc = rf_anc.predict_proba(test_df[ANC_FEATURES])[:, 1]
        true_pre = np.array([
            oracle_interventional_risk(test_df.iloc[i], float(u_test[i]), {}, gamma_u=1.0)
            for i in range(len(test_df))
        ])
        flagged_idx = np.flatnonzero(
            (p_test_all >= tau_eval + 0.06)
            & (p_test_anc >= tau_eval + 0.06)
            & (true_pre >= tau_eval + 0.06)
        )[:80]
        total_q += len(flagged_idx)

        expl_causal = CapreExplainer(
            predict_proba_fn=lambda X, m=rf_all: m.predict_proba(X[FEATURES])[:, 1],
            causal_predict_proba_fn=lambda X, m=rf_anc: m.predict_proba(X[ANC_FEATURES])[:, 1],
            train_df=train_df,
            feature_columns=FEATURES,
            outcome="hapri",
            price_table=base_pt,
            dag=dag,
        )
        for idx in flagged_idx:
            q = test_df.iloc[idx]
            r_cp = expl_causal.explain(q, threshold=tau_eval, budget=budget, mode="causal_priced", total_cfs=1, max_bundle_size=2, seed=seed)
            if r_cp.options and oracle_interventional_risk(q, float(u_test[idx]), r_cp.options[0].actions, gamma_u=1.0) <= tau_eval:
                total_cp_oracle += 1

        for r in ratios:
            proxy_slope = round(r * base_nursing_slope, 4)
            pt = PriceTable.from_list(
                [
                    LeverSpec("braden_mobility", modifiable=True, setup_cost=0.4, cost_up=0.9, cost_down=math.inf, convexity=1.15, bounds=(1.0, 4.0), step=1.0, domain="nursing_mobility"),
                    LeverSpec("repositioning_q2h", modifiable=True, setup_cost=0.3, cost_up=0.7, cost_down=math.inf, convexity=1.15, bounds=(2.0, 12.0), step=1.0, domain="nursing_mobility"),
                    LeverSpec("nutrition_kcal_pct", modifiable=True, setup_cost=0.7, cost_up=1.1, cost_down=math.inf, convexity=1.20, bounds=(10.0, 100.0), step=10.0, domain="nutrition"),
                    LeverSpec("serum_albumin", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="physiology"),
                    LeverSpec("tissue_tolerance", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="physiology"),
                    LeverSpec("bmi", modifiable=True, setup_cost=8.0, cost_up=15.0, cost_down=15.0, bounds=(16.0, 52.0), domain="chronic"),
                    LeverSpec("lab_count_48h", modifiable=True, setup_cost=0.1 * r / 0.2, cost_up=proxy_slope, cost_down=proxy_slope, bounds=(2.0, 55.0), step=2.0, domain="diagnostics"),
                    LeverSpec("lactate_draws_48h", modifiable=True, setup_cost=0.1 * r / 0.2, cost_up=proxy_slope, cost_down=proxy_slope, bounds=(0.0, 20.0), step=1.0, domain="diagnostics"),
                ],
                domain_setup_costs={"nursing_mobility": 0.45},
            )
            expl = CapreExplainer(
                predict_proba_fn=lambda X, m=rf_all: m.predict_proba(X[FEATURES])[:, 1],
                causal_predict_proba_fn=lambda X, m=rf_anc: m.predict_proba(X[ANC_FEATURES])[:, 1],
                train_df=train_df,
                feature_columns=FEATURES,
                outcome="hapri",
                price_table=pt,
                dag=dag,
            )
            for idx in flagged_idx:
                q = test_df.iloc[idx]
                r_fp = expl.explain(q, threshold=tau_eval, budget=budget, mode="flat_priced", total_cfs=1, max_bundle_size=2, seed=seed)
                if r_fp.options:
                    agg[r]["fp_flips"] += 1
                    acts = r_fp.options[0].actions
                    if "lab_count_48h" in acts or "lactate_draws_48h" in acts:
                        agg[r]["fp_proxy"] += 1
                    if oracle_interventional_risk(q, float(u_test[idx]), acts, gamma_u=1.0) <= tau_eval:
                        agg[r]["fp_oracle"] += 1

    cp_oracle_rate = round(total_cp_oracle / max(1, total_q), 4)
    rows = []
    for r in ratios:
        d = agg[r]
        rows.append({
            "price_ratio_proxy_to_nursing": r,
            "flat_priced_proxy_share": round(d["fp_proxy"] / max(1, d["fp_flips"]), 4),
            "flat_priced_oracle_rate": round(d["fp_oracle"] / max(1, total_q), 4),
            "causal_priced_proxy_share": 0.0,
            "causal_priced_oracle_rate": cp_oracle_rate,
        })

    return {"n_pooled_queries": total_q, "seeds": list(seeds), "sweep": rows}


def compute_graph_knowledge_ladder(
    seeds: tuple[int, ...] = tuple(range(20261127, 20261147)), n_paper_seeds: int = 3, budget: float = 5.5
) -> dict:
    """Vary only the supplied graph. The first `n_paper_seeds` seeds are those of the four-arm comparison."""
    arms = build_graph_ladder_arms()
    gammas = (0.0, 0.5, 1.0)
    runs = Parallel(n_jobs=-1)(
        delayed(evaluate_scm_setting)(seed=s, gamma_u=g, budget=budget, arms=arms) for g in gammas for s in seeds
    )
    metrics = (
        "model_flip_rate",
        "oracle_causal_recourse_rate",
        "oracle_precision_among_flips",
        "proxy_shortcut_share_among_flips",
        "mean_oracle_risk_drop_unconditional",
    )

    def summarize(sub_runs: list[dict]) -> dict:
        out: dict[str, dict] = {}
        for label, _, _ in arms:
            rows = [r["modes"][label] for r in sub_runs]
            n_flipped = sum(m["n_flipped"] for m in rows)
            n_recourse = sum(m["n_oracle_recourse"] for m in rows)
            n_proxy = sum(round(m["proxy_shortcut_share_among_flips"] * m["n_flipped"]) for m in rows)
            row: dict[str, float] = {
                "n_queries": sum(m["n_queries"] for m in rows),
                "n_flipped": n_flipped,
                "n_oracle_recourse": n_recourse,
                "oracle_precision_pooled": round(n_recourse / max(1, n_flipped), 4),
                "proxy_shortcut_share_pooled": round(n_proxy / max(1, n_flipped), 4),
            }
            for k in metrics:
                vals = [m[k] for m in rows]
                row[f"{k}_mean"] = round(float(np.mean(vals)), 4)
                row[f"{k}_sd"] = round(float(np.std(vals, ddof=1)), 4)
            diffs = [
                r["modes"][label]["oracle_causal_recourse_rate"] - r["modes"]["full_graph"]["oracle_causal_recourse_rate"]
                for r in sub_runs
            ]
            row["oracle_recourse_minus_full_graph_mean"] = round(float(np.mean(diffs)), 4)
            row["oracle_recourse_minus_full_graph_sd"] = round(float(np.std(diffs, ddof=1)), 4)
            out[label] = row
        return out

    by_gamma = {str(g): [r for r in runs if r["gamma_u"] == g] for g in gammas}
    return {
        "seeds": list(seeds),
        "action_budget": budget,
        "paper_seeds_gamma_u_1": summarize(by_gamma["1.0"][:n_paper_seeds]),
        "all_seeds_by_gamma_u": {g: summarize(rs) for g, rs in by_gamma.items()},
        "per_seed": [
            {
                "seed": r["seed"],
                "gamma_u": r["gamma_u"],
                "n_queries": r["n_queries"],
                "oob_youden_tau": r["oob_youden_tau"],
                "arms": {label: {k: r["modes"][label][k] for k in metrics} for label, _, _ in arms},
            }
            for r in runs
        ],
    }


def main() -> None:
    primary = evaluate_scm_setting(seed=20261127, gamma_u=1.0, budget=5.5)

    seed_runs = [evaluate_scm_setting(seed=s, gamma_u=1.0, budget=5.5) for s in (20261127, 20261128, 20261129)]
    multi_seed_summary = {}
    for mode in ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"):
        flips = [r["modes"][mode]["model_flip_rate"] for r in seed_runs]
        oracles = [r["modes"][mode]["oracle_causal_recourse_rate"] for r in seed_runs]
        proxies = [r["modes"][mode]["proxy_shortcut_share_among_flips"] for r in seed_runs]
        multi_seed_summary[mode] = {
            "model_flip_rate_mean": round(float(np.mean(flips)), 4),
            "model_flip_rate_sd": round(float(np.std(flips, ddof=1)), 4),
            "oracle_recourse_rate_mean": round(float(np.mean(oracles)), 4),
            "oracle_recourse_rate_sd": round(float(np.std(oracles, ddof=1)), 4),
            "proxy_shortcut_share_mean": round(float(np.mean(proxies)), 4),
        }

    confounding_sweep = {}
    for g in (0.0, 0.5, 1.0):
        res_g = primary if g == 1.0 else evaluate_scm_setting(seed=20261127, gamma_u=g, budget=5.5)
        cp = res_g["modes"]["causal_priced"]
        fl = res_g["modes"]["flat_locked_priced"]
        fp = res_g["modes"]["flat_priced"]
        confounding_sweep[str(g)] = {
            "causal_priced_model_flip_rate": cp["model_flip_rate"],
            "causal_priced_oracle_recourse_rate": cp["oracle_causal_recourse_rate"],
            "causal_priced_oracle_precision": cp["oracle_precision_among_flips"],
            "flat_locked_priced_oracle_recourse_rate": fl["oracle_causal_recourse_rate"],
            "flat_priced_proxy_shortcut_share": fp["proxy_shortcut_share_among_flips"],
        }

    sweep_payload = compute_price_ratio_sweep(seeds=(20261127, 20261128, 20261129), budget=5.5)
    ladder_payload = compute_graph_knowledge_ladder(budget=5.5)

    out_payload = {
        "benchmark": "synthetic_icu_hapri_scm_v3_coleman_twopath",
        "n_train": 2800,
        "n_test": 1200,
        "primary_setting_gamma_u_1": primary,
        "multi_seed_stability_3_seeds": multi_seed_summary,
        "latent_confounding_sensitivity_sweep": confounding_sweep,
    }

    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark_summary.json").write_text(json.dumps(out_payload, indent=2), encoding="utf-8")
    (out_dir / "price_ratio_sweep.json").write_text(json.dumps(sweep_payload, indent=2), encoding="utf-8")
    (out_dir / "graph_knowledge_ladder.json").write_text(json.dumps(ladder_payload, indent=2), encoding="utf-8")
    print(json.dumps(out_payload, indent=2), flush=True)


if __name__ == "__main__":
    main()
