# capre 0.3.0

* Added a reproducible two-pathway ICU pressure-injury simulation with a causal graph, a price table and two surveillance proxies.
* Added a four-learner ensemble with out-of-fold log-loss weights, a Youden threshold and per-learner risk predictions. The predictor adapter also accepts fitted objects from the optional SuperLearner package.
* Added natural cubic spline structural equations. Interventions reuse the training knots and the observation's additive residuals.
* Added a disagreement penalty and a minimum Mahalanobis-kernel effective sample size to recourse search. Every option reports both diagnostics and its incremental cost per unit of predicted risk reduction.
* Added reference pages and two worked vignettes covering the four search modes, pricing, mediation and model dependence.
