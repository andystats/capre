# `capre`: Causal Price-Elastic Recourse

`capre` (**Causal Price-Elastic Recourse**) generates actionable, budget-feasible counterfactual recourse plans by combining:

1. **DAG & Partial-Knowledge Tier Gating (`DAGSpec`, `DAGSpec.from_tiers`):** Excludes non-ancestor recording counts (such as 12-month credit-bureau inquiry tallies, banking-app overdraft alerts, 48-hour laboratory draw counts, and missingness indicators) without requiring a complete DAG (supporting sink-only exclusions or coarse `(baseline, levers, mediators, sinks)` tiers), while flagging `confounded_ancestors` where no observed adjustment set identifies their total effect on the outcome.
2. **Abduct-Act-Predict Propagation & Interventional Causal Shapley (`LinearStructuralModel`):** Propagates upstream interventions through ridge or cubic-spline structural mediator equations and ranks candidate levers by marginal-residual Interventional Causal Shapley efficiency.
3. **Microeconomic Disutility & Effort-Isometric Surface Warping (`LeverSpec`, `PriceTable`):** Models shared domain initiation costs (economies of scope), directional convex marginal effort, Incremental Cost-Effectiveness Ratios (`icer`), Net Benefit (`net_benefit`), and effort-isometric coordinate maps $`z = \Psi_x(x')`$ (`PriceTable.elastic_warp_vector`), while selecting diverse candidate bundles across action domains and lever sets.
4. **`SuperLearner` Stacking & Model-Dependence Bounds (`CapreSuperLearner`, `MahalanobisOverlapIndex`):** Pairs cross-validated log-loss ensemble predictions with inter-learner dispersion $`\sigma_{\mathrm{MD}}(x')`$ (supporting conservative gating $`\hat{f}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}}\sigma_{\mathrm{MD}}(x') \le \tau^*`$) and Kish Effective Sample Size (`overlap_ess`) counterfactual support diagnostics.

## Installation

```bash
pip install capre
```

## Quick Example

`capre` (`v0.5.0.dev0`; latest PyPI release `v0.4.0`) ships with `make_credit_default_demo()` (matched to R's `capre_credit_demo_data()`) as well as the ICU benchmark `make_icu_hapri_demo()`:

```python
from capre import (
    CapreExplainer,
    CapreSuperLearner,
    LinearStructuralModel,
    make_credit_default_demo,
)

demo = make_credit_default_demo(n=2000, seed=42)
sl_anc = CapreSuperLearner(
    feature_columns=demo.ancestor_columns,
    monotonic_cst={"auto_paydown_usd": -1, "savings_transfer_usd": -1, "extra_work_hours": -1},
    seed=42,
).fit(demo.df, demo.df[demo.outcome])
tau = sl_anc.oof_youden_threshold()

scm = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="spline").fit(demo.df)
explainer = CapreExplainer.from_superlearner(
    causal_superlearner=sl_anc,
    train_df=demo.df,
    feature_columns=demo.feature_columns,
    outcome=demo.outcome,
    price_table=demo.price_table,
    dag=demo.dag,
    scm=scm,
)

flagged_applicant = demo.df.loc[sl_anc.predict_risk(demo.df) > tau + 0.08].iloc[0]
result = explainer.explain(
    flagged_applicant, threshold=tau, budget=5.0, lambda_md=0.5, min_overlap_ess=15.0
)
print(result.to_json())
```

Only a predictor and training data are required. `price_table`, `dag` and `scm` are optional, and `explain()` defaults to `mode="auto"`, which chooses the search from the inputs supplied: a graph and a price table give `causal_priced`, a graph alone gives `causal_unpriced`, a price table alone gives `flat_priced`, and neither gives `flat_unpriced`.

## Vignettes and Interactive Companion

- **Python Package Tour (5 Parts):** https://andystats.github.io/capre/tour/python/
- **Python PDF Vignette (User Guide):** https://andystats.github.io/capre/vignettes/capre-python-guide.pdf
- **Interactive Visual Primer:** https://andystats.github.io/capre/
- **Compare rival DAGs:** [Worked example](https://andystats.github.io/capre/graph-sensitivity.html) with `capre_graph_sensitivity()` in R. The Python equivalent is `CapreExplainer.graph_sensitivity()`.
- **CAPRE for the Classroom (R & Python Workshops):** https://andystats.github.io/capre/classroom/

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting that we test whether each recommended action holds up across a small set of rival causal graphs supplied by domain experts. This check keeps causal identification separate from statistical estimation and involves no causal discovery.
