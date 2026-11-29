"""Precomputes genuine CAPRE v0.3.0 cohort, 6-patient worked ward table, and
SuperLearner model-dependence rays into `docs/data/worked_cohort.json` and
`docs/fallback_cohort.mjs` with strict mathematical contract assertions."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "python" / "src"))

from capre import (
    CapreExplainer,
    CapreSuperLearner,
    LinearStructuralModel,
    MahalanobisOverlapIndex,
    make_icu_hapri_demo,
)


def oracle_hapri_prob(row: dict, u_sev: float, eps_tol: float, eps_alb: float, actions: dict) -> float:
    bmi = float(actions.get("bmi", row["bmi"]))
    mob = float(actions.get("braden_mobility", row["braden_mobility"]))
    turn = float(actions.get("turning_q2h_pct", row["turning_q2h_pct"]))
    nutr = float(actions.get("enteral_nutrition_pct", row["enteral_nutrition_pct"]))
    if "braden_mobility" in actions and "turning_q2h_pct" not in actions:
        turn = float(np.clip(row["turning_q2h_pct"] + 6.5 * (mob - float(row["braden_mobility"])), 10.0, 100.0))
    alb = float(actions.get("serum_albumin", np.clip(3.25 - 0.42 * u_sev + 0.0012 * (nutr - 60.0) + eps_alb, 1.4, 4.6)))
    tol = float(
        actions.get(
            "tissue_tolerance",
            0.62 * (mob - 2.5)
            + 0.024 * (turn - 65.0)
            + 0.011 * (nutr - 60.0)
            - 0.022 * max(0.0, bmi - 30.0)
            + 0.35 * (alb - 3.2)
            - 0.45 * u_sev
            + eps_tol,
        )
    )
    logit_y = -1.35 - 1.30 * tol - 0.38 * (mob - 2.5) + 0.55 * u_sev
    return float(1.0 / (1.0 + np.exp(-logit_y)))


def main() -> None:
    demo = make_icu_hapri_demo(n=1400, gamma_u=1.0, seed=42)
    rng = np.random.default_rng(42)
    u_sev = rng.normal(0.0, 1.0, size=1400)
    _bmi = np.clip(28.5 + 5.2 * rng.normal(size=1400), 16.5, 52.0)
    _mob = np.clip(np.round(2.7 - 0.55 * u_sev + rng.normal(0.0, 0.65, size=1400)), 1.0, 4.0)
    _turn = np.clip(68.0 - 11.0 * u_sev + 6.5 * (_mob - 2.5) + rng.normal(0.0, 11.0, size=1400), 10.0, 100.0)
    _nutr = np.clip(64.0 - 12.0 * u_sev + rng.normal(0.0, 15.0, size=1400), 0.0, 100.0)
    eps_alb = rng.normal(0.0, 0.28, size=1400)
    eps_tol = rng.normal(0.0, 0.45, size=1400)

    train_df = demo.df.iloc[:1000].reset_index(drop=True)
    test_df = demo.df.iloc[1000:].reset_index(drop=True)
    u_test = u_sev[1000:]
    et_test = eps_tol[1000:]
    ea_test = eps_alb[1000:]

    sl_full = CapreSuperLearner(feature_columns=demo.feature_columns, cv_folds=5, seed=42).fit(
        train_df, train_df[demo.outcome]
    )
    sl_anc = CapreSuperLearner(
        feature_columns=demo.ancestor_columns,
        cv_folds=5,
        monotonic_cst={"braden_mobility": -1, "turning_q2h_pct": -1, "enteral_nutrition_pct": -1},
        seed=42,
    ).fit(train_df, train_df[demo.outcome])

    tau = round(sl_anc.oof_youden_threshold(), 4)
    scm_spline = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="spline").fit(train_df)
    expl = CapreExplainer.from_superlearner(
        causal_superlearner=sl_anc,
        flat_superlearner=sl_full,
        train_df=train_df,
        feature_columns=demo.feature_columns,
        outcome=demo.outcome,
        price_table=demo.price_table,
        dag=demo.dag,
        scm=scm_spline,
    )

    p_anc = sl_anc.predict_risk(test_df)
    p_full = sl_full.predict_risk(test_df)
    labels = [
        "Bed 01 · Trauma",
        "Bed 02 · Sepsis",
        "Bed 03 · Post-op",
        "Bed 04 · Cardiac",
        "Bed 05 · Respiratory",
        "Bed 06 · Neuro-ICU",
    ]

    cand_indices = [
        i for i in range(len(test_df))
        if p_anc[i] > tau + 0.10 and p_full[i] > tau + 0.10 and test_df.iloc[i]["lab_count_48h"] >= 32
    ]

    picked = []
    for idx in cand_indices:
        row = test_df.iloc[idx]
        r_fp = expl.explain(row, threshold=tau, budget=5.0, mode="flat_priced")
        r_cp = expl.explain(row, threshold=tau, budget=5.0, mode="causal_priced", lambda_md=0.35)
        if r_fp.options and r_cp.options and any(k in ("lab_count_48h", "lactate_draws_48h") for k in r_fp.options[0].actions):
            picked.append(idx)
        if len(picked) == 6:
            break
    for idx in cand_indices:
        if len(picked) == 6:
            break
        if idx not in picked:
            picked.append(idx)

    assert len(picked) == 6, f"Expected 6 ward patients, got {len(picked)}"

    ward_patients = []
    for b_idx, t_idx in enumerate(picked):
        row = test_df.iloc[t_idx]
        factual = {c: round(float(row[c]), 2) for c in demo.feature_columns}
        oracle_pre = round(oracle_hapri_prob(factual, float(u_test[t_idx]), float(et_test[t_idx]), float(ea_test[t_idx]), {}), 4)
        modes_out = {}
        for mode in ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"):
            res = expl.explain(
                row,
                threshold=tau,
                budget=5.0,
                mode=mode,
                lambda_md=0.35 if mode == "causal_priced" else 0.0,
            )
            if res.options:
                opt = res.options[0]
                act = {k: round(float(v), 2) for k, v in opt.actions.items()}
                oracle_post = round(
                    oracle_hapri_prob(factual, float(u_test[t_idx]), float(et_test[t_idx]), float(ea_test[t_idx]), act),
                    4,
                )
                used_proxy = any(k in ("lab_count_48h", "lactate_draws_48h") for k in act)
                used_locked = any(k in ("tissue_tolerance", "serum_albumin") for k in act)
                # Unified ICER: effort units per 10 percentage points of predicted risk drop
                drop_10pp = max(1e-9, (opt.risk_before - opt.risk_after) * 10.0)
                modes_out[mode] = {
                    "flipped": True,
                    "actions": act,
                    "model_risk_before": round(float(opt.risk_before), 4),
                    "model_risk_after": round(float(opt.risk_after), 4),
                    "oracle_risk_after": oracle_post,
                    "cost": round(float(opt.total_cost), 2),
                    "icer_per_10pp": round(float(opt.total_cost / drop_10pp), 2),
                    "sigma_md": round(float(opt.model_disagreement), 4),
                    "ess": round(float(opt.overlap_ess or 0.0), 1),
                    "used_proxy": used_proxy,
                    "used_locked": used_locked,
                }
            else:
                modes_out[mode] = {
                    "flipped": False,
                    "actions": {},
                    "model_risk_before": round(float(res.risk_before), 4),
                    "model_risk_after": round(float(res.risk_before), 4),
                    "oracle_risk_after": oracle_pre,
                    "cost": 0.0,
                    "icer_per_10pp": None,
                    "sigma_md": 0.0,
                    "ess": None,
                    "used_proxy": False,
                    "used_locked": False,
                }
        ward_patients.append(
            {
                "id": f"P{b_idx + 1}",
                "bed_label": labels[b_idx],
                "factual": factual,
                "model_risk_before": round(float(p_anc[t_idx]), 4),
                "flat_risk_before": round(float(p_full[t_idx]), 4),
                "oracle_risk_before": oracle_pre,
                "modes": modes_out,
            }
        )

    focus_idx = picked[3]
    focus_row = test_df.iloc[focus_idx]
    focus_fact = {c: float(focus_row[c]) for c in demo.feature_columns}
    alphas = np.linspace(0.0, 1.0, 11)

    ov_full = MahalanobisOverlapIndex(demo.feature_columns).fit(train_df)
    ov_anc = MahalanobisOverlapIndex(demo.ancestor_columns).fit(train_df)

    # Ray A: off-manifold lab-draw cut evaluated on the 8-feature model + 8-feature overlap index
    ray_proxy_rows = []
    for a in alphas:
        r = dict(focus_fact)
        r["lab_count_48h"] = max(4.0, focus_fact["lab_count_48h"] * (1.0 - 0.90 * a))
        r["lactate_draws_48h"] = max(0.0, focus_fact["lactate_draws_48h"] * (1.0 - 0.95 * a))
        ray_proxy_rows.append(r)
    df_ray_proxy = pd.DataFrame(ray_proxy_rows)[list(demo.feature_columns)]
    disp_proxy = sl_full.predict_with_dispersion(df_ray_proxy)
    ess_proxy = ov_full.ess_batch(df_ray_proxy)

    # Ray B: manifold-coupled CAPRE turn-team + nutrition progression via spline SCM on 6 ancestors
    ray_capre_rows = []
    for a in alphas:
        act = {
            "braden_mobility": min(4.0, focus_fact["braden_mobility"] + 1.5 * a),
            "turning_q2h_pct": min(88.0, focus_fact["turning_q2h_pct"] + (86.0 - focus_fact["turning_q2h_pct"]) * a),
            "enteral_nutrition_pct": min(84.0, focus_fact["enteral_nutrition_pct"] + (82.0 - focus_fact["enteral_nutrition_pct"]) * a),
        }
        ray_capre_rows.append(scm_spline.intervene(focus_fact, act, clip_to_observed=True, ancestors_only=True))
    df_ray_capre = pd.DataFrame(ray_capre_rows)[list(demo.feature_columns)]
    disp_capre = sl_anc.predict_with_dispersion(df_ray_capre)
    ess_capre = ov_anc.ess_batch(df_ray_capre)

    # Strict Popoviciu & convex-hull assertions on exported rays
    for label, d_obj in (("proxy", disp_proxy), ("capre", disp_capre)):
        half_range = 0.5 * (d_obj.max_risk - d_obj.min_risk)
        assert np.all(d_obj.model_disagreement <= half_range + 1e-7), f"Popoviciu violated on {label}"
        assert np.all((d_obj.mean_risk >= d_obj.min_risk - 1e-7) & (d_obj.mean_risk <= d_obj.max_risk + 1e-7))

    payload = {
        "meta": {
            "threshold_tau": tau,
            "budget_default": 5.0,
            "n_train": len(train_df),
            "n_test": len(test_df),
            "superlearner_weights_ancestors": sl_anc.summary_dict()["weights"],
            "superlearner_cv_logloss_ancestors": sl_anc.summary_dict()["cv_logloss"],
        },
        "ward_patients": ward_patients,
        "model_dependence_rays": {
            "focus_bed": labels[3],
            "steps": [round(float(a), 2) for a in alphas],
            "proxy_shortcut_ray": {
                "feature_basis": "All 8 features (including surveillance counts)",
                "mean_risk": [round(float(x), 4) for x in disp_proxy.mean_risk],
                "sigma_md": [round(float(x), 4) for x in disp_proxy.model_disagreement],
                "ess": [round(float(x), 1) for x in ess_proxy],
                "per_learner": {
                    k: [round(float(x), 4) for x in v]
                    for k, v in disp_proxy.per_learner_risks.items()
                },
            },
            "capre_manifold_ray": {
                "feature_basis": "6 causal ancestors (propagated via spline SCM)",
                "mean_risk": [round(float(x), 4) for x in disp_capre.mean_risk],
                "sigma_md": [round(float(x), 4) for x in disp_capre.model_disagreement],
                "ess": [round(float(x), 1) for x in ess_capre],
                "per_learner": {
                    k: [round(float(x), 4) for x in v]
                    for k, v in disp_capre.per_learner_risks.items()
                },
            },
        },
    }

    out_file = REPO_ROOT / "docs" / "data" / "worked_cohort.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    json_str = json.dumps(payload, indent=2)
    out_file.write_text(json_str, encoding="utf-8")

    fallback_mjs = REPO_ROOT / "docs" / "fallback_cohort.mjs"
    fallback_mjs.write_text(f"export const FALLBACK_COHORT = {json_str};\n", encoding="utf-8")
    print(f"Wrote {out_file} and {fallback_mjs}")


if __name__ == "__main__":
    main()
