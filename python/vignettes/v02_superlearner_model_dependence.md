# Vignette 2: Addressing Counterfactual Model Dependence with `CapreSuperLearner`

King and Zeng (*Political Analysis* 2006) showed that functional forms with nearly identical in-distribution fit diverge sharply when queried at off-manifold counterfactuals. `capre` combines external structural constraints (`DAGSpec`, spline `LinearStructuralModel`, convex `PriceTable`) with cross-validated `CapreSuperLearner` dispersion ($`\sigma_{\mathrm{MD}}`$) and Mahalanobis Kish Effective Sample Size (`overlap_ess`).

## 1. Cross-Validated `CapreSuperLearner` Weights on Credit Ancestors (`n = 1500` Training Applicants)

| Candidate Learner | Simplex Weight | 5-Fold CV Log-Loss |
| :--- | :---: | :---: |
| `elastic_glm` | 0.276 | 0.1847 |
| `additive_gam` | 0.274 | 0.1847 |
| `hist_gbdt` | 0.221 | 0.1962 |
| `regularized_rf` | 0.229 | 0.1893 |
| **SuperLearner Ensemble** | **1.000** | **0.1824** |

## 2. Model Disagreement and Local Support under the Plain Search and CAPRE (`n = 40` Flagged Applicants, $`\tau^* = 0.081`$)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD ($`\sigma_{\mathrm{MD}}`$) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Plain search `flat_unpriced` (8 features, no DAG) | `40/40` | 0.0577 | 37.5 |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `35/40` | 0.0203 | 138.6 |

Enforcing $`\hat{p}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}} \sigma_{\mathrm{MD}}(x') \le \tau^*`$ alongside `min_overlap_ess = 15.0` rejects counterfactuals that rely on single-learner extrapolation outside historical underwriting support.

## 3. Cross-Graph Structural Sensitivity Across Competing Domain Graphs

Within-graph learner agreement does not certify effectiveness under competing causal assumptions. `explainer.graph_sensitivity(...)` audits each option's identifiability gate and ancestor-matched estimation pass inside each domain-specified graph separately:

| Competing Graph | Ancestor Valid | Risk After | Buffered Risk | Overlap `ESS` | Passes |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `primary` | `True` | 0.0672 | 0.0717 | 359.2 | `True` |
| `tiers_4` | `True` | 0.1050 | 0.1131 | 360.9 | `False` |
| `no_mediation` | `True` | 0.4984 | 0.5432 | 172.5 | `False` |

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting the cross-graph structural sensitivity diagnostic (`CapreExplainer.graph_sensitivity` and `capre_graph_sensitivity()`) across competing domain-specified causal graphs, keeping structural identification sensitivity distinct from within-graph learner disagreement and overlap.
