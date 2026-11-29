# Vignette 2: Addressing Counterfactual Model Dependence with `CapreSuperLearner`

King and Zeng (*Political Analysis* 2006) showed that functional forms with nearly identical in-distribution fit diverge sharply when queried at off-manifold counterfactuals. `capre` combines external structural constraints (`DAGSpec`, spline `LinearStructuralModel`, convex `PriceTable`) with cross-validated `CapreSuperLearner` dispersion (`sigma_MD`) and Mahalanobis Kish Effective Sample Size (`overlap_ess`).

## 1. Cross-Validated `CapreSuperLearner` Weights on Causal Ancestors

| Candidate Learner | Simplex Weight | 5-Fold CV Log-Loss |
| :--- | :---: | :---: |
| `elastic_glm` | 0.333 | 0.3492 |
| `additive_gam` | 0.207 | 0.3648 |
| `hist_gbdt` | 0.190 | 0.3727 |
| `regularized_rf` | 0.271 | 0.3539 |
| **SuperLearner Ensemble** | **1.000** | **0.3508** |

## 2. Empirical Reduction in Model Disagreement and Off-Support Extrapolation (`n = 40` Flagged Stays)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD (`sigma_MD`) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Unstructured `flat_unpriced` (8 features, no DAG) | `40/40` | 0.1456 | 5.3 |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `37/40` | 0.0426 | 41.8 |

Enforcing `r_after + lambda_md * sigma_MD <= tau*` alongside `min_overlap_ess = 10.0` rejects counterfactuals that rely on single-learner extrapolation outside historical ICU support.
