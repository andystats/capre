# Vignette 2: Addressing Counterfactual Model Dependence with `CapreSuperLearner`

King and Zeng (*Political Analysis* 2006) showed that functional forms with nearly identical in-distribution fit diverge sharply when queried at off-manifold counterfactuals. `capre` combines external structural constraints (`DAGSpec`, spline `LinearStructuralModel`, convex `PriceTable`) with cross-validated `CapreSuperLearner` dispersion ($`\sigma_{\mathrm{MD}}`$) and Mahalanobis Kish Effective Sample Size (`overlap_ess`).

## 1. Cross-Validated `CapreSuperLearner` Weights on Credit Ancestors

| Candidate Learner | Simplex Weight | 5-Fold CV Log-Loss |
| :--- | :---: | :---: |
| `elastic_glm` | 0.326 | 0.3640 |
| `additive_gam` | 0.356 | 0.3616 |
| `hist_gbdt` | 0.156 | 0.4045 |
| `regularized_rf` | 0.162 | 0.3837 |
| **SuperLearner Ensemble** | **1.000** | **0.3627** |

## 2. Empirical Reduction in Model Disagreement and Off-Support Extrapolation (`n = 40` Flagged Applicants)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD ($`\sigma_{\mathrm{MD}}`$) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Unstructured `flat_unpriced` (8 features, no DAG) | `39/40` | 0.1017 | 29.4 |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `28/40` | 0.0491 | 77.4 |

Enforcing $`\hat{p}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}} \sigma_{\mathrm{MD}}(x') \le \tau^*`$ alongside `min_overlap_ess = 10.0` rejects counterfactuals that rely on single-learner extrapolation outside historical underwriting support.
