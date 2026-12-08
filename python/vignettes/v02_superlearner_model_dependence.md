# Vignette 2: Addressing Counterfactual Model Dependence with `CapreSuperLearner`

King and Zeng (*Political Analysis* 2006) showed that functional forms with nearly identical in-distribution fit diverge sharply when queried at off-manifold counterfactuals. `capre` combines external structural constraints (`DAGSpec`, spline `LinearStructuralModel`, convex `PriceTable`) with cross-validated `CapreSuperLearner` dispersion ($`\sigma_{\mathrm{MD}}`$) and Mahalanobis Kish Effective Sample Size (`overlap_ess`).

## 1. Cross-Validated `CapreSuperLearner` Weights on Credit Ancestors (`n = 1500` Training Applicants)

| Candidate Learner | Simplex Weight | 5-Fold CV Log-Loss |
| :--- | :---: | :---: |
| `elastic_glm` | 0.278 | 0.1847 |
| `additive_gam` | 0.275 | 0.1847 |
| `hist_gbdt` | 0.217 | 0.1968 |
| `regularized_rf` | 0.231 | 0.1893 |
| **SuperLearner Ensemble** | **1.000** | **0.1825** |

## 2. Model Disagreement and Local Support under the Plain Search and CAPRE (`n = 40` Flagged Applicants, $`\tau^* = 0.080`$)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD ($`\sigma_{\mathrm{MD}}`$) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Plain search `flat_unpriced` (8 features, no DAG) | `40/40` | 0.0590 | 41.7 |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `35/40` | 0.0189 | 138.6 |

Enforcing $`\hat{p}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}} \sigma_{\mathrm{MD}}(x') \le \tau^*`$ alongside `min_overlap_ess = 15.0` rejects counterfactuals that rely on single-learner extrapolation outside historical underwriting support.

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting the cross-graph structural sensitivity diagnostic (`CapreExplainer.graph_sensitivity` and `capre_graph_sensitivity()`) across competing domain-specified causal graphs, keeping structural identification sensitivity distinct from within-graph learner disagreement and overlap.
