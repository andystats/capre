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

## 2. Empirical Reduction in Model Disagreement and Off-Support Extrapolation (`n = 40` Flagged Applicants, $`\tau^* = 0.081`$)

| Counterfactual Regime | Returned Options | Mean Inter-Learner SD ($`\sigma_{\mathrm{MD}}`$) | Median 6-Ancestor Kish `ESS` |
| :--- | :---: | :---: | :---: |
| Unstructured `flat_unpriced` (8 features, no DAG) | `40/40` | 0.0577 | 37.5 |
| Conservative `CAPRE` (`lambda_md = 0.5`, spline SCM) | `35/40` | 0.0203 | 138.6 |

Enforcing $`\hat{p}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}} \sigma_{\mathrm{MD}}(x') \le \tau^*`$ alongside `min_overlap_ess = 15.0` rejects counterfactuals that rely on single-learner extrapolation outside historical underwriting support.
