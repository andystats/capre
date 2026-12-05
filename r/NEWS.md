# capre (development version)

* `capre_confounded_ancestors()` gains `rule`. The new default `rule = "adjustment"` returns an observed outcome ancestor only when no set of observed nodes satisfies the adjustment criterion for its effect on the outcome, so an ancestor whose backdoor paths are all blocked by observed nodes is no longer returned. `rule = "latent_path"` keeps the earlier behavior. The `confounded_ancestors` field of `capre_explain()` follows the new default. Results for the credit and ICU demo graphs are unchanged. The help page now cites the adjustment criterion and the `dagitty` paper.
* `capre_explain()` now needs only a predictor and training data. `price_table` is optional, and the new default `mode = "auto"` chooses the search from what was supplied: a graph and a price table give `"causal_priced"`, a graph alone gives the new `"causal_unpriced"`, a price table alone gives `"flat_priced"`, and neither gives `"flat_unpriced"`. A message names the mode whenever it is not `"causal_priced"`. Calls that name a mode behave as before.
* New mode `"causal_unpriced"`: ancestor gating and propagation with cost measured in training standard deviations and no budget. It acts on upstream causes (observed ancestors of the outcome with no observed cause of their own among the features).
* `capre_explain()` now warns when no input can move, for example when the price table lists no modifiable cause of the outcome. Earlier it returned zero options without a message.
* Added a package overview help page, so `?capre` and `help("capre")` open a summary of the workflow with links to the main functions and vignettes.
* `capre_dag_from_dagitty()` now stops on a statement it cannot read. Earlier, a line such as `a => b` or `a to b` was reduced to its first word and the edge was dropped without a message.
* `capre_dag_from_dagitty()` reads double-quoted node names, including names with spaces as exported by dagitty.net, and reads a quoted node marked `[latent]` as latent. The word "latent" inside a quoted attribute value no longer marks a node as latent.
* The `capre_icu_demo_data()` help page gives the full generating model: every structural equation, coefficient and error scale.
* Added `capre_credit_demo_data()` (matched to Python's `make_credit_default_demo()`) simulating a two-pathway consumer and small-business credit underwriting cohort (`loan_default`, shared `"budget"` domain setup cost, locked underwriting mediators and non-causal inquiry/alert counts), while keeping `capre_icu_demo_data()` available for backward compatibility.
* Added `capre_plot_dag()` (and S3 method `plot.capre_dag_spec()`), `capre_dag_layout()`, and `capre_to_dagitty()` to lay out, role-classify, export to `dagitty`/`ggdag`, and plot labeled causal recourse graphs with optional fitted `capre_fit_scm()` or custom edge weights.
* Added `print()` methods for `capre_dag_spec`, `capre_lever_spec` and `capre_price_table`, plus `as.data.frame.capre_price_table()`.
* `capre_total_cost()` and `capre_elastic_warp()` now reject duplicate feature names, unknown candidate features, non-finite factual values and negative or missing `scale_by` units, and handle infinite target values without producing `NaN` when a directional slope is zero.

# capre 0.3.0

* Added a reproducible two-pathway ICU pressure-injury simulation with a causal graph, a price table and two surveillance proxies.
* Added a four-learner ensemble with out-of-fold log-loss weights, a Youden threshold and per-learner risk predictions. The predictor adapter also accepts fitted objects from the optional SuperLearner package.
* Added natural cubic spline structural equations. Interventions reuse the training knots and the observation's additive residuals.
* Added a disagreement penalty and a minimum Mahalanobis-kernel effective sample size to recourse search. Every option reports both diagnostics and its incremental cost per unit of predicted risk reduction.
* Added reference pages and two worked vignettes covering the four search modes, pricing, mediation and model dependence.
