"""Precomputes genuine CAPRE v0.4 credit-underwriting cohort, 6-applicant worked
review table, and SuperLearner model-dependence rays into `docs/data/worked_cohort.json`
and `docs/fallback_cohort.mjs` with strict mathematical contract assertions."""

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
    make_credit_default_demo,
)


def oracle_default_prob(row: dict, u_dist: float, eps_u: float, eps_c: float, actions: dict) -> float:
    paydown = float(actions.get("auto_paydown_usd", row["auto_paydown_usd"]))
    savings = float(actions.get("savings_transfer_usd", row["savings_transfer_usd"]))
    hours = float(actions.get("extra_work_hours", row["extra_work_hours"]))
    hist = float(actions.get("credit_history_years", row["credit_history_years"]))

    util = float(
        actions.get(
            "revolving_util_pct",
            np.clip(
                54.0 - 20.0 * np.tanh((paydown - 180.0) / 145.0) - 1.35 * (hours - 3.5) + 12.0 * u_dist + eps_u,
                2.0,
                99.0,
            ),
        )
    )
    cushion = float(
        actions.get(
            "cushion_months",
            np.clip(
                2.2
                + 0.0080 * (savings - 140.0)
                + 0.15 * (hours - 3.5)
                - 0.026 * (util - 54.0)
                - 0.55 * u_dist
                + eps_c,
                0.0,
                12.0,
            ),
        )
    )
    logit_y = (
        -4.36
        + 1.25 * u_dist
        - 0.065 * (hist - 7.5)
        - 0.0026 * (paydown - 180.0)
        + 0.052 * (util - 54.0)
        - 0.85 * (cushion - 2.2)
    )
    return float(1.0 / (1.0 + np.exp(-logit_y)))


def main() -> None:
    demo = make_credit_default_demo(n=2000, gamma_u=1.0, seed=42)
    rng = np.random.default_rng(42)
    u_dist = rng.normal(0.0, 1.0, size=2000)
    _paydown = np.clip(np.round(rng.normal(180.0, 110.0, size=2000)), 0.0, 600.0)
    _savings = np.clip(np.round(rng.normal(140.0, 95.0, size=2000)), 0.0, 500.0)
    _hours = np.clip(np.round(rng.normal(3.5, 3.2, size=2000)), 0.0, 16.0)
    _hist = np.round(np.clip(rng.normal(7.5, 4.5, size=2000), 1.0, 30.0), 1)
    eps_u = rng.normal(0.0, 6.5, size=2000)
    eps_c = rng.normal(0.0, 0.45, size=2000)

    train_df = demo.df.iloc[:1500].reset_index(drop=True)
    test_df = demo.df.iloc[1500:].reset_index(drop=True)
    u_test = u_dist[1500:]
    eu_test = eps_u[1500:]
    ec_test = eps_c[1500:]

    sl_full = CapreSuperLearner(feature_columns=demo.feature_columns, cv_folds=5, seed=42).fit(
        train_df, train_df[demo.outcome]
    )
    sl_anc = CapreSuperLearner(
        feature_columns=demo.ancestor_columns,
        cv_folds=5,
        monotonic_cst={"auto_paydown_usd": -1, "savings_transfer_usd": -1, "extra_work_hours": -1},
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
        "File 01 · Auto Refinance",
        "File 02 · Debt Consolidation",
        "File 03 · Equipment Line",
        "File 04 · Small-Business Loan",
        "File 05 · Home Repair",
        "File 06 · Working Capital",
    ]

    proxies = {"hard_inquiries_12m", "overdraft_alerts_12m"}
    locked_mediators = {"revolving_util_pct", "cushion_months"}
    cand_indices = [
        i for i in range(len(test_df))
        if p_anc[i] > tau + 0.04 and p_full[i] > tau + 0.04 and test_df.iloc[i]["overdraft_alerts_12m"] >= 5
    ]

    pure_alert_hits = []
    pure_proxy_hits = []
    mixed_proxy_hits = []
    hero_scores = {}
    for idx in cand_indices:
        row = test_df.iloc[idx]
        r_fp = expl.explain(row, threshold=tau, budget=5.0, mode="flat_priced")
        r_cp = expl.explain(row, threshold=tau, budget=5.0, mode="causal_priced", lambda_md=0.35)
        if not (r_fp.options and r_cp.options):
            continue
        fp_acts = set(r_fp.options[0].actions)
        if not (fp_acts & proxies):
            continue
        oracle_0 = oracle_default_prob(row.to_dict(), float(u_test[idx]), float(eu_test[idx]), float(ec_test[idx]), {})
        oracle_c = oracle_default_prob(
            row.to_dict(), float(u_test[idx]), float(eu_test[idx]), float(ec_test[idx]), r_cp.options[0].actions
        )
        if oracle_0 > tau and oracle_c <= tau:
            hero_scores[idx] = float(r_cp.options[0].risk_after) + float(oracle_c)
            if fp_acts.issubset(proxies) and "overdraft_alerts_12m" in fp_acts:
                pure_alert_hits.append(idx)
            elif fp_acts.issubset(proxies):
                pure_proxy_hits.append(idx)
            else:
                mixed_proxy_hits.append(idx)

    picked = []
    for pool in (pure_alert_hits, pure_proxy_hits, mixed_proxy_hits):
        for idx in pool:
            if idx not in picked:
                picked.append(idx)
            if len(picked) == 6:
                break
        if len(picked) == 6:
            break
    # Place the pure-alert hit with the strongest oracle risk reduction at picked[3] (File 04 · Small-Business Loan)
    if pure_alert_hits:
        hero = min(pure_alert_hits, key=lambda idx: hero_scores[idx])
        if hero in picked:
            j = picked.index(hero)
            picked[j], picked[3] = picked[3], picked[j]
        else:
            picked[3] = hero

    assert len(picked) == 6, f"Expected 6 flagged credit files, got {len(picked)}"

    ward_patients = []
    for b_idx, t_idx in enumerate(picked):
        row = test_df.iloc[t_idx]
        factual = {c: round(float(row[c]), 2) for c in demo.feature_columns}
        oracle_pre = round(
            oracle_default_prob(factual, float(u_test[t_idx]), float(eu_test[t_idx]), float(ec_test[t_idx]), {}),
            4,
        )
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
                    oracle_default_prob(
                        factual, float(u_test[t_idx]), float(eu_test[t_idx]), float(ec_test[t_idx]), act
                    ),
                    4,
                )
                used_proxy = any(k in proxies for k in act)
                used_locked = any(k in locked_mediators for k in act)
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
                "id": f"F{b_idx + 1}",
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

    # Ray A: off-manifold inquiry/alert freeze evaluated on the 8-feature model + 8-feature overlap index
    ray_proxy_rows = []
    for a in alphas:
        r = dict(focus_fact)
        r["hard_inquiries_12m"] = max(0.0, focus_fact["hard_inquiries_12m"] * (1.0 - 0.92 * a))
        r["overdraft_alerts_12m"] = max(0.0, focus_fact["overdraft_alerts_12m"] * (1.0 - 0.92 * a))
        ray_proxy_rows.append(r)
    df_ray_proxy = pd.DataFrame(ray_proxy_rows)[list(demo.feature_columns)]
    disp_proxy = sl_full.predict_with_dispersion(df_ray_proxy)
    ess_proxy = ov_full.ess_batch(df_ray_proxy)

    # Ray B: manifold-coupled CAPRE budget paydown + reserve transfer progression via spline SCM on 6 ancestors
    ray_capre_rows = []
    for a in alphas:
        act = {
            "auto_paydown_usd": min(450.0, focus_fact["auto_paydown_usd"] + 240.0 * a),
            "savings_transfer_usd": min(350.0, focus_fact["savings_transfer_usd"] + 160.0 * a),
            "extra_work_hours": min(12.0, focus_fact["extra_work_hours"] + 3.0 * a),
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
                "feature_basis": "All 8 features (including inquiry and alert counts)",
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
