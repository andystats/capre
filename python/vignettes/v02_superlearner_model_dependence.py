"""Vignette 02: Addressing Counterfactual Model Dependence with CapreSuperLearner.

Demonstrates how DAG ancestor gating, spline SCM propagation, convex disutility bounds,
and CapreSuperLearner inter-learner dispersion (`sigma_MD`) shrink King and Zeng's (2006)
counterfactual model dependence on cash-flow credit underwriting recourse.
"""

from __future__ import annotations

from pathlib import Path
import sys
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from capre import (
    CapreExplainer,
    CapreSuperLearner,
    DAGSpec,
    LinearStructuralModel,
    MahalanobisOverlapIndex,
    make_credit_default_demo,
)


def main() -> None:
    demo = make_credit_default_demo(n=2000, gamma_u=1.0, seed=2026)
    train_df = demo.df.iloc[:1500].reset_index(drop=True)
    test_df = demo.df.iloc[1500:].reset_index(drop=True)

    sl_full = CapreSuperLearner(
        feature_columns=demo.feature_columns,
        cv_folds=5,
        seed=2026,
    ).fit(train_df, train_df[demo.outcome])

    sl_anc = CapreSuperLearner(
        feature_columns=demo.ancestor_columns,
        cv_folds=5,
        monotonic_cst={
            "auto_paydown_usd": -1,
            "savings_transfer_usd": -1,
            "extra_work_hours": -1,
            "revolving_util_pct": 1,
            "cushion_months": -1,
        },
        seed=2026,
    ).fit(train_df, train_df[demo.outcome])

    tau = sl_anc.oof_youden_threshold()
    scm_spline = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="spline").fit(train_df)

    explainer = CapreExplainer.from_superlearner(
        causal_superlearner=sl_anc,
        flat_superlearner=sl_full,
        train_df=train_df,
        feature_columns=demo.feature_columns,
        outcome=demo.outcome,
        price_table=demo.price_table,
        dag=demo.dag,
        scm=scm_spline,
    )

    # Compare model-dependence dispersion across 40 flagged test applicants:
    # (a) Plain search (flat_unpriced) vs (b) CAPRE conservative SuperLearner plan
    p_test = sl_anc.predict_risk(test_df)
    flagged = test_df.loc[p_test > tau + 0.08].iloc[:40].reset_index(drop=True)
    ov_anc = MahalanobisOverlapIndex(demo.ancestor_columns).fit(train_df)

    unpriced_md, unpriced_ess = [], []
    capre_md, capre_ess = [], []
    first_row = None
    first_res = None
    for i in range(len(flagged)):
        row = flagged.iloc[i]
        r_unp = explainer.explain(row, threshold=tau, budget=5.0, mode="flat_unpriced")
        r_cap = explainer.explain(
            row, threshold=tau, budget=5.0, mode="causal_priced", lambda_md=0.5, min_overlap_ess=15.0
        )
        if r_unp.options:
            st_df = pd.DataFrame([r_unp.options[0].propagated_state])
            unpriced_md.append(
                float(sl_full.predict_with_dispersion(st_df[list(demo.feature_columns)]).model_disagreement[0])
            )
            unpriced_ess.append(float(ov_anc.ess_batch(st_df[list(demo.ancestor_columns)])[0]))
        if r_cap.options:
            capre_md.append(float(r_cap.options[0].model_disagreement))
            capre_ess.append(float(r_cap.options[0].overlap_ess or 0.0))
            if first_res is None:
                first_row = row
                first_res = r_cap

    assert first_row is not None and first_res is not None
    g_tiers = DAGSpec.from_tiers(
        demo.outcome,
        sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
        baseline=["credit_history_years"],
        levers=["auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"],
        mediators=["revolving_util_pct", "cushion_months"],
    )
    g_nomed = DAGSpec.from_tiers(
        demo.outcome,
        sinks=["hard_inquiries_12m", "overdraft_alerts_12m"],
        features=demo.feature_columns,
    )
    gs = explainer.graph_sensitivity(
        first_row,
        first_res.options[:1],
        graphs={"primary": demo.dag, "tiers_4": g_tiers, "no_mediation": g_nomed},
        threshold=tau,
        lambda_md=0.5,
        min_overlap_ess=15.0,
        scm_method="spline",
    )
    gs_rows = "\n".join(
        f"| `{g_nm}` | `{ev.all_actions_ancestors}` | {ev.risk_after:.4f} | {ev.buffered_risk:.4f} | {ev.overlap_ess:.1f} | `{ev.passes}` |"
        for g_nm, ev in gs.options[0].evaluations.items()
    )

    weights_rows = "\n".join(
        f"| `{name}` | {w:.3f} | {sl_anc.cv_logloss_[name]:.4f} |"
        for name, w in zip(sl_anc.learner_names_, sl_anc.weights_)
    )

    md = f"""# Vignette 2: Addressing Counterfactual Model Dependence with `CapreSuperLearner`

King and Zeng (*Political Analysis* 2006) showed that functional forms with nearly identical in-distribution fit diverge sharply when queried at off-manifold counterfactuals. `capre` combines external structural constraints (`DAGSpec`, spline `LinearStructuralModel`, convex `PriceTable`) with cross-validated `CapreSuperLearner` dispersion ($`\\sigma_{{\\mathrm{{MD}}}}`$) and Mahalanobis Kish Effective Sample Size (`overlap_ess`).

## 1. Cross-Validated `CapreSuperLearner` Weights on Credit Ancestors (`n = 1500` Training Applicants)

| Candidate Learner | Simplex Weight | 5-Fold CV Log-Loss |
| :--- | :---: | :---: |
{weights_rows}
| **SuperLearner Ensemble** | **1.000** | **{sl_anc.cv_logloss_['superlearner']:.4f}** |

## 2. Model Disagreement and Local Support under the Plain Search and CAPRE (`n = 40` Flagged Applicants, $`\\tau^* = {tau:.3f}`$)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD ($`\\sigma_{{\\mathrm{{MD}}}}`$) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Plain search `flat_unpriced` (8 features, no DAG) | `{len(unpriced_md)}/{len(flagged)}` | {float(np.mean(unpriced_md)):.4f} | {float(np.median(unpriced_ess)):.1f} |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `{len(capre_md)}/{len(flagged)}` | {float(np.mean(capre_md)):.4f} | {float(np.median(capre_ess)):.1f} |

Enforcing $`\\hat{{p}}_{{\\mathrm{{SL}}}}(x') + \\lambda_{{\\mathrm{{MD}}}} \\sigma_{{\\mathrm{{MD}}}}(x') \\le \\tau^*`$ alongside `min_overlap_ess = 15.0` rejects counterfactuals that rely on single-learner extrapolation outside historical underwriting support.

## 3. Cross-Graph Structural Sensitivity Across Competing Domain Graphs

Within-graph learner agreement does not certify effectiveness under competing causal assumptions. `explainer.graph_sensitivity(...)` audits each option's identifiability gate and ancestor-matched estimation pass inside each domain-specified graph separately:

| Competing Graph | Ancestor Valid | Risk After | Buffered Risk | Overlap `ESS` | Passes |
| :--- | :---: | :---: | :---: | :---: | :---: |
{gs_rows}

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting the cross-graph structural sensitivity diagnostic (`CapreExplainer.graph_sensitivity` and `capre_graph_sensitivity()`) across competing domain-specified causal graphs, keeping structural identification sensitivity distinct from within-graph learner disagreement and overlap.
"""
    out_path = HERE / "v02_superlearner_model_dependence.md"
    out_path.write_text(md, encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
