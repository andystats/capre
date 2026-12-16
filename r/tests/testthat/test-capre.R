test_that("capre_explain blocks diagnostic proxy trap, verifies elastic warp isometry, and propagates mediators", {
  set.seed(20261127)
  n <- 600
  u_sev <- rnorm(n)
  bmi <- rnorm(n, 29, 6)
  mobility <- pmin(pmax(round(rnorm(n, 2.2, 0.8)), 1), 4)
  turning <- pmin(pmax(round(rnorm(n, 7.5, 1.8)), 2), 12)
  skin_perfusion <- 0.55 * mobility + 0.15 * (turning - 7.5) - 0.5 * u_sev + rnorm(n, 0, 0.4)
  lab_count <- pmin(pmax(round(8 + 6 * pmax(0, u_sev) + rnorm(n, 0, 1.5)), 1), 40)
  lp <- -0.6 + 1.4 * u_sev + 0.08 * (bmi - 28) - 0.9 * mobility - 0.18 * (turning - 7.5) - 0.8 * skin_perfusion
  hapri <- rbinom(n, 1, plogis(lp))

  df <- data.frame(
    bmi = bmi,
    mobility = mobility,
    turning = turning,
    skin_perfusion = skin_perfusion,
    lab_count = lab_count,
    hapri = hapri
  )

  edges <- data.frame(
    from = c("U_sev", "U_sev", "U_sev", "bmi", "mobility", "mobility", "turning", "turning", "skin_perfusion"),
    to   = c("lab_count", "skin_perfusion", "hapri", "hapri", "skin_perfusion", "hapri", "skin_perfusion", "hapri", "hapri"),
    stringsAsFactors = FALSE
  )
  dag <- capre_dag_spec(edges, latent_nodes = "U_sev")
  expect_equal(capre_non_ancestors(dag, "hapri"), "lab_count")
  expect_equal(capre_confounded_ancestors(dag, "hapri"), "skin_perfusion")

  prices <- capre_price_table(
    list(
      capre_lever_spec("mobility", modifiable = TRUE, setup_cost = 0.4, cost_up = 0.9, convexity = 1.25, cost_down = Inf, bounds = c(1, 4), step = 1, domain = "nursing_mobility"),
      capre_lever_spec("turning", modifiable = TRUE, setup_cost = 0.3, cost_up = 0.8, convexity = 1.15, cost_down = Inf, bounds = c(2, 12), step = 1, domain = "nursing_mobility"),
      capre_lever_spec("skin_perfusion", modifiable = FALSE, cost_up = Inf, cost_down = Inf, domain = "physiology"),
      capre_lever_spec("bmi", modifiable = TRUE, setup_cost = 6.0, cost_up = 20.0, cost_down = 20.0, bounds = c(16, 55), domain = "chronic"),
      capre_lever_spec("lab_count", modifiable = TRUE, setup_cost = 0.1, cost_up = 0.2, cost_down = 0.2, bounds = c(1, 40), step = 1, domain = "diagnostics")
    ),
    domain_setup_costs = list(nursing_mobility = 0.45)
  )

  z_warp <- capre_elastic_warp(
    prices,
    list(mobility = 1, turning = 6, lab_count = 20),
    list(mobility = 3, turning = 9, lab_count = 5),
    allowed_features = c("mobility", "turning")
  )
  expect_equal(unname(z_warp[["lab_count"]]), 0)
  c_bundle <- capre_total_cost(prices, list(mobility = 1, turning = 6), list(mobility = 3, turning = 9))
  expect_equal(0.45 + sum(z_warp^2), c_bundle, tolerance = 1e-6)

  feats <- c("bmi", "mobility", "turning", "skin_perfusion", "lab_count")
  anc_feats <- c("bmi", "mobility", "turning", "skin_perfusion")
  fit_all <- glm(hapri ~ bmi + mobility + turning + skin_perfusion + lab_count, data = df, family = binomial())
  fit_anc <- glm(hapri ~ bmi + mobility + turning + skin_perfusion, data = df, family = binomial())
  pred_all <- function(nd) as.numeric(predict(fit_all, newdata = nd, type = "response"))
  pred_anc <- function(nd) as.numeric(predict(fit_anc, newdata = nd, type = "response"))

  low_q <- data.frame(bmi = 22, mobility = 4, turning = 12, skin_perfusion = 2.5, lab_count = 3)
  res_low <- capre_explain(low_q, pred_all, df, feats, "hapri", prices, dag = dag, causal_predict_fn = pred_anc, threshold = 0.35, budget = 5.0, mode = "causal_priced")
  expect_true(res_low$already_below_threshold)
  expect_equal(length(res_low$options), 0L)
  expect_false("bmi" %in% res_low$admissible_levers)

  query <- data.frame(bmi = 34, mobility = 1, turning = 7, skin_perfusion = -0.5, lab_count = 28)
  res_flat <- capre_explain(query, pred_all, df, feats, "hapri", prices, threshold = 0.40, budget = 5.0, mode = "flat_priced")
  res_causal <- capre_explain(query, pred_all, df, feats, "hapri", prices, dag = dag, causal_predict_fn = pred_anc, threshold = 0.40, budget = 5.0, mode = "causal_priced", max_bundle_size = 2L)

  expect_true("lab_count" %in% res_causal$rejected_non_ancestors)
  expect_equal(res_causal$causal_shap_attributions$lab_count, 0)
  expect_gt(length(res_causal$options), 0L)
  expect_true("lab_count" %in% names(res_flat$options[[1]]$actions))
  expect_false("lab_count" %in% names(res_causal$options[[1]]$actions))
  expect_gt(res_causal$options[[1]]$propagated_state$skin_perfusion, query$skin_perfusion)
})

test_that("capre_dag_from_dagitty parses header comments, reverse arrows, and bidirected arcs", {
  nav_txt <- "# Header comment
  dag {
    bb=\"0,0,1,1\"
    alb_low_48h [exposure]
    hapri_384h [outcome]
    age
    braden_pressure_proxies
    lab_ordering
    age -> hapri_384h
    alb_low_48h <- age
    braden_pressure_proxies -> hapri_384h
    lab_ordering -> alb_low_48h
    alb_low_48h <-> hapri_384h
    alb_low_48h <-> lab_ordering
  }"
  dag <- capre_dag_from_dagitty(nav_txt)
  expect_true("braden_pressure_proxies" %in% capre_ancestors(dag, "hapri_384h", observed_only = TRUE))
  expect_true("lab_ordering" %in% capre_non_ancestors(dag, "hapri_384h", observed_only = TRUE))
  expect_error(capre_dag_from_dagitty("dag { {a b} -> c }"))
})

test_that("the ICU generator returns reproducible observed data, graph and prices", {
  set.seed(2026)
  rng <- .Random.seed
  d <- capre_icu_demo_data()
  expect_identical(.Random.seed, rng)
  expect_identical(d, capre_icu_demo_data(800, 1, 42))
  expect_named(d, c("df", "dag", "price_table", "feature_columns", "ancestor_columns", "outcome"))
  expect_equal(nrow(d$df), 800L)
  expect_identical(d$outcome, "hapri")
  expect_identical(names(d$df), c(d$feature_columns, d$outcome))
  expect_false("U_severity" %in% names(d$df))
  expect_equal(d$dag$latent_nodes, "U_severity")
  expect_setequal(d$ancestor_columns, capre_ancestors(d$dag, d$outcome, TRUE))
  proxies <- c("lab_count_48h", "lactate_draws_48h")
  expect_setequal(capre_non_ancestors(d$dag, d$outcome), proxies)
  for (p in proxies) expect_equal(capre_parents(d$dag, p), "U_severity")
  expect_true(all(d$df$turning_q2h_pct >= 0 & d$df$turning_q2h_pct <= 100))
  expect_true(all(d$df$enteral_nutrition_pct >= 0 & d$df$enteral_nutrition_pct <= 100))
  expect_equal(capre_parents(d$dag, "serum_albumin", TRUE), "enteral_nutrition_pct")
  prices <- d$price_table
  expect_identical(attr(prices, "domain_setup_costs"), c(mobility = 0.45))
  expect_equal(prices$braden_mobility$domain, prices$turning_q2h_pct$domain)
  expect_true(all(vapply(prices[c("braden_mobility", "turning_q2h_pct",
                                  "enteral_nutrition_pct", "bmi", proxies)], `[[`, logical(1), "modifiable")))
  expect_false(prices$serum_albumin$modifiable || prices$tissue_tolerance$modifiable)
  expect_gt(prices$bmi$cost_down, prices$lab_count_48h$cost_down)
  other <- capre_icu_demo_data(gamma_u = 0)
  expect_identical(other$df[d$feature_columns], d$df[d$feature_columns])
  expect_false(identical(other$df$hapri, d$df$hapri))
  expect_error(capre_icu_demo_data(n = 0), "n")
})

test_that("the credit generator returns reproducible observed data, graph and prices", {
  set.seed(2026)
  rng <- .Random.seed
  d <- capre_credit_demo_data()
  expect_identical(.Random.seed, rng)
  expect_identical(d, capre_credit_demo_data(2000, 1, 42))
  expect_named(d, c("df", "dag", "price_table", "feature_columns", "ancestor_columns", "outcome"))
  expect_equal(nrow(d$df), 2000L)
  expect_true(is.integer(d$df$hard_inquiries_12m))
  expect_true(is.integer(d$df$overdraft_alerts_12m))
  expect_identical(d$outcome, "loan_default")
  expect_identical(names(d$df), c(d$feature_columns, d$outcome))
  expect_false("U_distress" %in% names(d$df))
  expect_equal(d$dag$latent_nodes, "U_distress")
  expect_setequal(d$ancestor_columns, capre_ancestors(d$dag, d$outcome, TRUE))
  proxies <- c("hard_inquiries_12m", "overdraft_alerts_12m")
  expect_setequal(capre_non_ancestors(d$dag, d$outcome), proxies)
  expect_setequal(capre_confounded_ancestors(d$dag, d$outcome), c("revolving_util_pct", "cushion_months"))
  for (p in proxies) expect_equal(capre_parents(d$dag, p), "U_distress")
  expect_true(all(d$df$revolving_util_pct >= 2 & d$df$revolving_util_pct <= 99))
  expect_true(all(d$df$cushion_months >= 0 & d$df$cushion_months <= 12))
  prices <- d$price_table
  expect_identical(attr(prices, "domain_setup_costs"), c(budget = 0.45))
  expect_equal(prices$auto_paydown_usd$domain, prices$savings_transfer_usd$domain)
  expect_false(prices$revolving_util_pct$modifiable || prices$cushion_months$modifiable)
  expect_gt(prices$credit_history_years$cost_up, prices$hard_inquiries_12m$cost_up)
  other <- capre_credit_demo_data(gamma_u = 0)
  expect_identical(other$df[d$feature_columns], d$df[d$feature_columns])
  expect_false(identical(other$df$loan_default, d$df$loan_default))
  expect_error(capre_credit_demo_data(n = 0), "n")
})

test_that("the stack uses stratified held-out risks, log loss and a Youden cutoff", {
  set.seed(103)
  n <- 150
  dat <- data.frame(x = rnorm(n), z = rnorm(n))
  dat$y <- rbinom(n, 1, plogis(-0.3 + dat$x * dat$z + 0.5 * dat$x))
  rng <- .Random.seed
  sl <- capre_superlearner(dat, c("x", "z"), "y", cv_folds = 4)
  expect_identical(.Random.seed, rng)
  expect_s3_class(sl, "capre_superlearner")
  expect_identical(sl, capre_superlearner(dat, c("x", "z"), "y", 4))
  expect_equal(sort(unique(sl$fold_id)), 1:4)
  expect_true(all(apply(table(dat$y, sl$fold_id), 1, function(x) diff(range(x)) <= 1)))
  p <- sl$oof_predictions
  expect_equal(dim(p), c(n, 4L))
  expect_true(all(p > 0 & p < 1))
  for (k in 1:4) {
    test <- sl$fold_id == k
    ref <- glm(y ~ x + z, data = dat[!test, ], family = binomial())
    expect_equal(p[test, "glm_main"], unname(predict(ref, dat[test, ], type = "response")), tolerance = 1e-6)
  }
  expect_true(all(sl$weights >= 0))
  expect_equal(sum(sl$weights), 1)
  expect_identical(names(sl$weights), colnames(p))
  loss <- function(v) -mean(ifelse(dat$y == 1, log(v), log1p(-v)))
  expect_lte(sl$oof_log_loss, min(apply(p, 2, loss)) + 1e-10)
  expect_equal(sl$oof_risk, drop(p %*% sl$weights))
  expect_equal(loss(sl$oof_risk), sl$oof_log_loss)
  observed <- p
  observed[dat$y == 0, ] <- 1 - p[dat$y == 0, ]
  gradient <- -colMeans(observed / drop(observed %*% sl$weights))
  expect_lt(max(gradient[sl$weights > 0]) - min(gradient), 1e-6)
  youden <- function(cut) mean(sl$oof_risk[dat$y == 1] >= cut) -
    mean(sl$oof_risk[dat$y == 0] >= cut)
  expect_equal(youden(sl$oof_youden_threshold), max(vapply(sl$oof_risk, youden, numeric(1))))
  expect_error(capre_superlearner(dat, "x", "y", 1), "cv_folds")
  expect_error(capre_superlearner(dat, c("x", "y"), "y"), "distinct")
  dat$y <- 0
  expect_error(capre_superlearner(dat, "x", "y"), "each class")
})

test_that("prediction reports the weighted spread across all four learners", {
  d <- capre_icu_demo_data(120)
  cols <- c("braden_mobility", "bmi", "constant")
  d$df$constant <- 3
  d$df$bmi[c(1, 5, 8)] <- NA_real_
  sl <- capre_superlearner(d$df, cols, d$outcome, 3)
  # Exercise unequal positive weights even if the fitted optimum is a vertex.
  sl$weights[] <- c(.1, .2, .3, .4)
  nd <- d$df[c(1, 3, 5), ]
  pred <- capre_predict_superlearner(sl, nd)
  expect_named(pred, c("mean_risk", "model_disagreement", "min_risk", "max_risk", "per_learner"))
  p <- pred$per_learner
  expect_equal(pred$mean_risk, drop(p %*% sl$weights))
  w_disp <- 0.5 * sl$weights + 0.5 / ncol(p)
  sd_ref <- apply(p, 1, function(v) sqrt(sum(w_disp * (v - sum(w_disp * v))^2)))
  expect_equal(pred$model_disagreement, sd_ref)
  expect_equal(pred$min_risk, apply(p, 1, min))
  expect_equal(pred$max_risk, apply(p, 1, max))
  expect_equal(dim(capre_predict_superlearner(sl, nd[1, ])$per_learner), c(1, 4))
  expect_equal(dim(capre_predict_superlearner(sl, nd[FALSE, ])$per_learner), c(0, 4))
  expect_equal(capre_as_predictor(sl)(nd), pred$mean_risk)
  f <- function(x) x$bmi
  expect_identical(capre_as_predictor(f), f)
  expect_error(capre_as_predictor(1), "Expected")
  expect_error(capre_as_predictor(sl)(nd["bmi"]), "columns")
})

test_that("an installed SuperLearner fit works with the predictor adapter", {
  skip_if_not_installed("SuperLearner")
  d <- capre_icu_demo_data(90)
  x <- d$df[c("bmi", "serum_albumin")]
  fit <- SuperLearner::SuperLearner(Y = d$df$hapri, X = x, family = binomial(),
                                   SL.library = "SL.glm", cvControl = list(V = 2),
                                   env = asNamespace("SuperLearner"))
  expected <- as.numeric(predict(fit, x[1:3, ], onlySL = TRUE)$pred)
  expect_equal(capre_as_predictor(fit)(d$df[1:3, ]), expected)
})

test_that("overlap is the Gaussian Mahalanobis Kish ESS for each query", {
  x <- data.frame(a = c(0, 1, 2, 2, 4), b = c(1, 3, 2, 4, 6))
  q <- data.frame(a = c(2, 8), b = c(3, 7))
  h <- 0.8
  sigma <- cov(x) + diag(0.01, 2)
  direct <- apply(q, 1, function(v) {
    w <- exp(-stats::mahalanobis(x, v, sigma) / (2 * h^2))
    sum(w)^2 / sum(w^2)
  })
  expect_equal(capre_overlap_ess(x, names(x), q, bandwidth_scale = h), unname(direct))
  expect_equal(capre_overlap_ess(rbind(x, c(NA, 1)), names(x), q), capre_overlap_ess(x, names(x), q))
  expect_equal(capre_overlap_ess(x, "a", data.frame(a = 1e8)), 1)
  expect_equal(capre_overlap_ess(x, "a", data.frame(a = NA_real_)), NA_real_)
  expect_equal(capre_overlap_ess(x[1, ], names(x), q), c(1, 1))
  expect_equal(capre_overlap_ess(x, names(x), q[FALSE, ]), numeric())
  expect_error(capre_overlap_ess(x, "a", q, bandwidth_scale = 0), "positive")
  expect_error(capre_overlap_ess(x[1, ], names(x), q, ridge = 0), "Singular")
})

test_that("spline mediation reuses training knots and each factual residual", {
  x <- seq(-2, 2, length.out = 100)
  dat <- data.frame(x = x, m = x^2 + 0.1 * sin(8 * x), z = 2 * x^2 + cos(x))
  dag <- capre_dag_from_dagitty("dag { x -> m -> z -> y }")
  scm <- capre_fit_scm(dag, dat, "y", method = "spline")
  ridge <- capre_fit_scm(dag, dat, "y")
  predict_m <- function(model) capre_predict_node(model, "m", dat)
  expect_lt(mean((dat$m - predict_m(scm))^2), 0.1 * mean((dat$m - predict_m(ridge))^2))
  b <- splines::ns(x, df = 3)
  xc <- sweep(b, 2, colMeans(b), "-")
  beta <- solve(crossprod(xc) + diag(.001, 3), crossprod(xc, dat$m - mean(dat$m)))
  ref_m <- function(v) drop(mean(dat$m) + sweep(predict(b, v), 2, colMeans(b), "-") %*% beta)
  fact <- list(x = .35, m = .8, z = 4)
  expect_equal(capre_intervene(scm, fact, list()), fact)
  expect_equal(capre_intervene(scm, fact, list(x = fact$x)), fact)
  act <- capre_intervene(scm, fact, list(x = 2.5), clip_to_observed = FALSE)
  expect_equal(act$m, unname(fact$m + ref_m(2.5) - ref_m(fact$x)))
  expect_equal(act$z - capre_predict_node(scm, "z", act),
               fact$z - capre_predict_node(scm, "z", fact))
  expect_equal(capre_intervene(scm, fact, list(x = 20))$m, max(dat$m))
  expect_equal(capre_intervene(scm, fact, list(x = 2, m = .2))$m, .2)
  expect_equal(capre_fit_scm(dag, dat, "y", method = "ridge"), ridge)
  expect_error(capre_fit_scm(dag, dat, "y", ridge_lambda = -1), "ridge_lambda")
  subset_shap <- capre_causal_shap_local(scm, fact, function(d) d$m, dat, "m", n_orders = 1)
  expect_true(is.finite(subset_shap[["m"]]))
  expect_equal(capre_causal_shap_local(scm, list(m = NA_real_), function(d) d$m,
                                       dat, "m", n_orders = 1),
               capre_causal_shap_local(scm, list(m = scm$means$m), function(d) d$m,
                                       dat, "m", n_orders = 1))
  small <- capre_intervene(scm, fact, list(x = fact$x + 1e-10), clip_to_observed = FALSE)
  expect_gt(abs(small$m - fact$m), 0)
  expect_equal(small$m, unname(fact$m + ref_m(small$x) - ref_m(fact$x)), tolerance = 1e-10)
})

test_that("dispersion and overlap gates apply to singletons, bundles and pruning", {
  train <- data.frame(x = c(rep(0, 12), rep(1, 12), 0, 1),
                      z = c(rep(0, 12), rep(1, 12), 1, 0))
  features <- names(train)
  q <- train[1, ]
  prices <- capre_price_table(lapply(features, capre_lever_spec, cost_up = 0.2, step = 1))
  risk <- function(d) 0.8 - 0.35 * (d$x + d$z)
  spread <- function(d) ifelse(d$x + d$z == 1, .2, .01)
  run <- function(...) capre_explain(q, risk, train, features, "y", prices,
                                     mode = "flat_priced", threshold = .55, ...)
  plain <- run()
  expect_length(plain$options[[1]]$actions, 1L)
  expect_equal(plain$options[[1]]$model_disagreement, 0)
  ess <- capre_overlap_ess(train, features, data.frame(x = c(0, 1), z = c(1, 1)))
  expect_gt(ess[2], ess[1])
  for (fit in list(run(dispersion_fn = spread, lambda_md = 1), run(min_overlap_ess = mean(ess)))) {
    expect_length(fit$options, 1L)
    opt <- fit$options[[1]]
    expect_setequal(names(opt$actions), features)
    expect_equal(opt$overlap_ess, ess[2])
    expect_equal(opt$icer, opt$total_cost / (opt$risk_before - opt$risk_after))
    expect_lte(opt$risk_after + fit$lambda_md * opt$model_disagreement, fit$threshold)
    expect_gte(opt$overlap_ess, fit$min_overlap_ess)
    json <- jsonlite::fromJSON(capre_to_json(fit), simplifyVector = FALSE)
    expect_true(all(c("icer", "overlap_ess", "model_disagreement") %in% names(json$options[[1]])))
  }
  expect_length(run(min_overlap_ess = nrow(train) + 1)$options, 0)
  expect_error(run(lambda_md = -1), "lambda_md")
  expect_error(run(dispersion_fn = function(d) -1), "Dispersion")
  lower <- capre_explain(q, function(d) .50 - .1 * d$x, train, features, "y", prices,
                         threshold = .55, mode = "flat_priced", lambda_md = 1,
                         dispersion_fn = function(d) .1)
  expect_false(lower$already_below_threshold)
  expect_gt(length(lower$options), 0)
})

test_that("recourse extracts dispersion from the active predictive or causal ensemble", {
  set.seed(91)
  train <- data.frame(x = runif(120, -2, 2), z = rnorm(120))
  train$y <- rbinom(120, 1, plogis(-2 * train$x + .2 * train$z))
  features <- c("x", "z")
  sl <- capre_superlearner(train, features, "y", 3)
  sl$weights[] <- 0.25
  q <- data.frame(x = -1.8, z = 0)
  dag <- capre_dag_from_dagitty("dag { x -> y; z -> y }")
  prices <- capre_price_table(list(capre_lever_spec("x"), capre_lever_spec("z", FALSE)))
  for (mode in c("flat_priced", "flat_locked_priced", "causal_priced")) {
    flat <- mode == "flat_priced"
    res <- capre_explain(q, if (flat) sl else function(d) 1, train, features, "y", prices,
                         dag = dag, causal_predict_fn = if (flat) NULL else sl,
                         dispersion_fn = if (flat) NULL else function(d) 1,
                         mode = mode, threshold = .45, lambda_md = .8, min_overlap_ess = 2)
    expect_gt(length(res$options), 0)
    for (opt in res$options) {
      nd <- as.data.frame(opt$propagated_state)
      pred <- capre_predict_superlearner(sl, nd)
      expect_equal(opt$model_disagreement, unname(pred$model_disagreement))
      expect_equal(opt$risk_after, unname(pred$mean_risk))
      expect_lte(opt$risk_after + .8 * opt$model_disagreement, .45)
      expect_equal(opt$overlap_ess, capre_overlap_ess(train, features, nd))
    }
  }
  blocked <- capre_explain(q, sl, train, features, "y", prices, dag = dag, causal_predict_fn = sl,
                           causal_dispersion_fn = function(nd) 1, lambda_md = 1, threshold = .45)
  expect_length(blocked$options, 0L)
})

test_that("the adjustment rule agrees with dagitty on fixed graphs", {
  skip_if_not_installed("dagitty")
  specs <- c(
    "dag { U [latent]; U -> a -> x -> y; U -> y }",
    "dag { U [latent]; U -> x -> m -> y; U -> m; w -> x; w -> y }",
    "dag { U1 [latent]; U2 [latent]; U1 -> x; U1 -> c; U2 -> c; U2 -> y; c -> x; x -> y }",
    "dag { U [latent]; x -> m -> y; x -> d; m -> d; U -> d; U -> w -> y; w -> x }",
    "dag { U [latent]; U -> a; U -> b; a -> x; b -> y; x -> y; a -> y }"
  )
  for (txt in specs) {
    g <- capre_dag_from_dagitty(txt)
    flagged <- capre_confounded_ancestors(g, "y")
    for (x in capre_ancestors(g, "y", observed_only = TRUE)) {
      sets <- dagitty::adjustmentSets(dagitty::dagitty(txt), exposure = x, outcome = "y", effect = "total")
      expect_identical(x %in% flagged, length(sets) == 0L, info = paste(txt, x))
    }
  }
})

test_that("backdoor confounding check, DAGitty validation, and seed = NULL behave as documented", {
  g_unconf <- capre_dag_from_dagitty("dag { U [pos=\"0,1\", latent]; U -> x -> y }")
  expect_equal(capre_confounded_ancestors(g_unconf, "y"), character(0))
  g_conf <- capre_dag_from_dagitty("dag { U [pos=\"0,1\", latent]; U -> x -> y; U -> y }")
  expect_equal(capre_confounded_ancestors(g_conf, "y"), "x")
  g_blocked <- capre_dag_from_dagitty("dag { U [latent]; U -> a -> x -> y; U -> y }")
  expect_equal(capre_confounded_ancestors(g_blocked, "y"), "a")
  expect_equal(capre_confounded_ancestors(g_blocked, "y", rule = "latent_path"), c("a", "x"))
  g_collider <- capre_dag_from_dagitty("dag { U1 [latent]; U2 [latent]; U1 -> x; U1 -> c; U2 -> c; U2 -> y; c -> x; x -> y }")
  expect_equal(capre_confounded_ancestors(g_collider, "y"), c("c", "x"))
  expect_error(capre_confounded_ancestors(g_conf, "y", rule = "other"), "should be one of")
  expect_error(capre_dag_from_dagitty("pdag { a -> b }"), "dag")
  expect_error(capre_dag_from_dagitty("dag { a -- b }"), "Undirected")
  expect_error(capre_dag_spec(data.frame(from = c("a", "b"), to = c("b", "a"))), "cycle")
  expect_error(capre_dag_spec(data.frame(from = NA_character_, to = "b")), "NA")
  expect_error(capre_price_table(list(capre_lever_spec("x"), capre_lever_spec("x"))), "Duplicate")

  set.seed(777)
  d1 <- capre_icu_demo_data(n = 50, seed = NULL)
  d2 <- capre_icu_demo_data(n = 50, seed = NULL)
  expect_false(identical(d1$df, d2$df))
  unp <- capre_explain(d1$df[1, d1$feature_columns], function(nd) rep(0.2, nrow(nd)),
                       d1$df, d1$feature_columns, d1$outcome, d1$price_table,
                       threshold = 0.5, mode = "flat_unpriced", seed = NULL)
  expect_null(unp$budget)

  # Partial-knowledge constructors: sink-only and Frisch-Waugh-Lovell reduced-form block invariance
  g_sink <- capre_dag_from_tiers("hapri", sinks = c("lab_count_48h", "lactate_draws_48h"),
                                 features = d1$feature_columns)
  expect_setequal(capre_non_ancestors(g_sink, "hapri"), c("lab_count_48h", "lactate_draws_48h"))
  expect_setequal(capre_ancestors(g_sink, "hapri", observed_only = TRUE), d1$ancestor_columns)

  set.seed(404)
  n <- 140
  w <- rnorm(n); a1 <- rnorm(n); a2 <- rnorm(n)
  m1 <- 0.7 * a1 - 0.3 * a2 + 0.4 * w + rnorm(n, 0, 0.5)
  m2 <- 1.4 * m1 + 0.5 * a2 - 0.2 * w + rnorm(n, 0, 0.4)
  df_m <- data.frame(w = w, a1 = a1, a2 = a2, m1 = m1, m2 = m2, labs = rnorm(n))
  g_12 <- capre_dag_from_dagitty("dag { w -> m1; a1 -> m1; a2 -> m1; w -> m2; a1 -> m2; a2 -> m2; m1 -> m2; m1 -> y; m2 -> y; labs }")
  g_21 <- capre_dag_from_dagitty("dag { w -> m2; a1 -> m2; a2 -> m2; w -> m1; a1 -> m1; a2 -> m1; m2 -> m1; m1 -> y; m2 -> y; labs }")
  g_tiers <- capre_dag_from_tiers("y", sinks = "labs", baseline = "w", levers = c("a1", "a2"),
                                  mediators = c("m1", "m2"), latent_severity = TRUE)
  expect_equal(capre_non_ancestors(g_tiers, "y"), "labs")
  expect_equal(capre_confounded_ancestors(g_tiers, "y"), c("a1", "a2", "m1", "m2"))

  s_12 <- capre_fit_scm(g_12, df_m, "y", ridge_lambda = 0)
  s_21 <- capre_fit_scm(g_21, df_m, "y", ridge_lambda = 0)
  s_tr <- capre_fit_scm(g_tiers, df_m, "y", ridge_lambda = 0)
  act <- list(a1 = df_m$a1[2] + 1.5, a2 = df_m$a2[2] - 1.0)
  out_12 <- capre_intervene(s_12, df_m[2, ], act, clip_to_observed = FALSE)
  out_21 <- capre_intervene(s_21, df_m[2, ], act, clip_to_observed = FALSE)
  out_tr <- capre_intervene(s_tr, df_m[2, ], act, clip_to_observed = FALSE)
  expect_equal(out_tr[c("m1", "m2")], out_12[c("m1", "m2")], tolerance = 1e-11)
  expect_equal(out_tr[c("m1", "m2")], out_21[c("m1", "m2")], tolerance = 1e-11)
})

test_that("capre_dag_from_daglettes joins claims and leaves the rest open", {
  feats <- c("turning", "nutrition", "tissue", "albumin", "labs")
  labs_out <- data.frame(from = "labs", to = "injury")

  # Two one-arrow DAGlettes give a path that neither gives alone, and silence rules nothing out
  g <- capre_dag_from_daglettes(
    "injury", feats,
    list("turning -> tissue", capre_dag_spec(data.frame(from = "tissue", to = "injury"))),
    no_effect = labs_out
  )
  expect_equal(capre_non_ancestors(g, "injury"), "labs")
  expect_equal(capre_parents(g, "tissue"), "turning")
  g_one <- capre_dag_from_daglettes("injury", feats, "turning -> tissue")
  expect_length(capre_non_ancestors(g_one, "injury"), 0L)

  # With exclusions alone it is the sink-only graph
  same_graph <- function(g1, g2) {
    expect_equal(g1$nodes, g2$nodes)
    expect_setequal(paste(g1$edges$from, g1$edges$to), paste(g2$edges$from, g2$edges$to))
  }
  same_graph(capre_dag_from_daglettes("injury", feats, no_effect = labs_out),
             capre_dag_from_tiers("injury", features = feats, sinks = "labs"))

  # What follows from the claims: a consequence of the outcome, or of a variable with no effect, is no cause
  g <- capre_dag_from_daglettes("injury", feats, c("injury -> labs", "nutrition -> albumin"),
                                no_effect = data.frame(from = "nutrition", to = "injury"))
  expect_equal(capre_non_ancestors(g, "injury"), c("albumin", "labs", "nutrition"))

  # Arrows that come from role tiers are possible, not claimed, so an exclusion removes them
  levers <- c("turning", "nutrition")
  roles <- capre_dag_from_tiers("injury", levers = levers, mediators = c("tissue", "albumin"), sinks = "labs")
  g <- capre_dag_from_daglettes("injury", feats, roles = roles,
                                no_effect = data.frame(from = levers, to = "albumin"))
  expect_length(capre_parents(g, "albumin"), 0L)
  # Tissue responds to the levers and albumin does not, so an arrow between them can only leave albumin
  expect_equal(capre_parents(g, "tissue"), c("albumin", "nutrition", "turning"))
  crossed <- capre_dag_from_daglettes("injury", feats, roles = roles,
                                      no_effect = data.frame(from = levers, to = c("albumin", "tissue")))
  expect_equal(capre_parents(crossed, "albumin"), "nutrition")
  expect_equal(capre_parents(crossed, "tissue"), "turning")
  expect_equal(capre_ancestors(g, "injury"), c("albumin", "nutrition", "tissue", "turning"))
  same_graph(capre_dag_from_daglettes("injury", feats, roles = roles), roles)
  g <- capre_dag_from_daglettes("injury", feats, "U [latent]; U -> turning; U -> injury", roles = roles)
  expect_equal(capre_confounded_ancestors(g, "injury"), "turning")
})

test_that("capre_dag_from_daglettes refuses contradictions and unknown names", {
  roles <- capre_dag_from_tiers("y", levers = c("a", "b"), mediators = "m", sinks = "s")
  join <- function(...) capre_dag_from_daglettes("y", c("a", "b", "m", "s"), ...)
  arrow <- function(from, to) data.frame(from = from, to = to)

  expect_error(join(c("a -> b", "b -> a")), "form a cycle")
  expect_error(join(c("a -> b", "b -> m", "m -> a")), "form a cycle")
  expect_error(join(c("a -> m", "m -> y"), no_effect = arrow("a", "y")), "give it a path")
  expect_error(join(roles, no_effect = arrow("a", "m")), "supply that graph as roles")
  expect_error(join("m -> a", roles = roles), "contradict roles")
  expect_error(join("s -> y", roles = roles), "give it a path")
  expect_error(join(no_effect = arrow("a", "y"), roles = roles), "through m")
  expect_error(join("typo -> y"), "Not listed in features: typo")
  expect_error(join(no_effect = arrow("typo", "y")), "Unknown name in no_effect: typo")
  expect_error(join("a [latent]; a -> y"), "Marked latent")
  expect_error(join(list(1)), "as a capre_dag_spec")
  expect_error(join(no_effect = c("a", "y")), "data frame with columns from and to")
})

test_that("capre_dag_from_dagitty rejects statements it cannot read instead of dropping them", {
  for (bad in c("dag { a => b }", "dag { a > b }", "dag { a - > b }", "dag { a to b\n b -> c }",
                "dag { a b\n a -> c }", "dag { a=>b }", "dag { a>b }", "dag { a-->b }",
                "dag { a:b -> y }")) {
    expect_error(capre_dag_from_dagitty(bad), "Unrecognized", info = bad)
  }
  expect_error(capre_dag_from_dagitty("dag { a -> b c -> d }"), "Malformed")

  g <- capre_dag_from_dagitty("dag {\n bb = \"0,0,1,1\"\n scale=2\n z\n a -> b\n}")
  expect_equal(g$nodes, c("a", "b", "z"))
  expect_equal(nrow(g$edges), 1L)
})

test_that("capre_dag_from_dagitty reads double-quoted node names", {
  g <- capre_dag_from_dagitty("dag {
    \"Serum albumin\" [pos=\"0.3,0.4\"]
    \"U sev\" [latent]
    Nutrition [exposure]
    Nutrition -> \"Serum albumin\"
    \"Serum albumin\" -> HAPrI
    \"U sev\" -> \"Serum albumin\"
    \"U sev\" -> HAPrI
    \"lab count\"
  }")
  expect_equal(g$nodes, c("HAPrI", "Nutrition", "Serum albumin", "U sev", "lab count"))
  expect_equal(g$latent_nodes, "U sev")
  expect_equal(capre_parents(g, "HAPrI"), c("Serum albumin", "U sev"))
  expect_equal(capre_non_ancestors(g, "HAPrI"), "lab count")
  expect_equal(capre_confounded_ancestors(g, "HAPrI"), "Serum albumin")

  same <- capre_dag_from_dagitty("dag { \"a\" -> b; a -> c }")
  expect_equal(same$nodes, c("a", "b", "c"))
  odd <- capre_dag_from_dagitty("dag { \"dose; mg -> {x}\" -> y; \"a:b\" -> y }")
  expect_equal(capre_parents(odd, "y"), c("a:b", "dose; mg -> {x}"))

  expect_error(capre_dag_from_dagitty("dag { \"a -> b }"), "Unbalanced")
  expect_error(capre_dag_from_dagitty("dag { \"\" -> b }"), "Empty quoted")
  expect_error(capre_dag_from_dagitty("dag { \"a\"b -> c }"), "Unrecognized")
})

test_that("capre_dag_from_dagitty reads the latent tag only as an attribute keyword", {
  g <- capre_dag_from_dagitty("dag { x [label=\"latent class; score\"]; U [pos=\"1,2\", Latent]; U -> x -> y }")
  expect_equal(g$latent_nodes, "U")
  expect_equal(capre_ancestors(g, "y", observed_only = TRUE), "x")
})

test_that("capre_dag_layout, capre_to_dagitty, and plot.capre_dag_spec round-trip and render cleanly", {
  d <- capre_icu_demo_data(n = 120)
  lay <- capre_dag_layout(d$dag, outcome = d$outcome, price_table = d$price_table, labels = TRUE)
  expect_equal(nrow(lay), length(d$dag$nodes))
  expect_equal(lay$role[lay$node == "hapri"], "outcome")
  expect_equal(lay$role[lay$node == "U_severity"], "latent")
  expect_true(all(lay$role[lay$node %in% c("lab_count_48h", "lactate_draws_48h")] == "sink"))
  expect_true(all(lay$role[lay$node %in% c("serum_albumin", "tissue_tolerance")] == "mediator"))
  expect_true(all(lay$confounded[lay$node %in% c("serum_albumin", "tissue_tolerance")]))
  expect_true(all(lay$role[lay$node %in% c("braden_mobility", "turning_q2h_pct", "enteral_nutrition_pct")] == "lever"))
  expect_equal(lay$role[lay$node == "bmi"], "baseline")

  txt <- capre_to_dagitty(d$dag, outcome = d$outcome,
                          exposure = "turning_q2h_pct", price_table = d$price_table)
  rt <- capre_dag_from_dagitty(txt)
  expect_equal(rt$nodes, d$dag$nodes)
  expect_equal(rt$latent_nodes, d$dag$latent_nodes)
  expect_equal(rt$edges[order(rt$edges$from, rt$edges$to), ],
               d$dag$edges[order(d$dag$edges$from, d$dag$edges$to), ],
               ignore_attr = TRUE)

  scm <- capre_fit_scm(d$dag, d$df, d$outcome)
  grDevices::pdf(NULL)
  on.exit(grDevices::dev.off(), add = TRUE)
  lay_grid <- plot(d$dag, outcome = d$outcome, price_table = d$price_table,
                   scm = scm, edge_labels = c("bmi->hapri" = "+0.06"), engine = "grid")
  expect_s3_class(lay_grid, "data.frame")

  if (requireNamespace("ggplot2", quietly = TRUE)) {
    p <- plot(d$dag, outcome = d$outcome, price_table = d$price_table,
              scm = scm, edge_labels = c("bmi->hapri" = "+0.06"), engine = "ggplot2")
    expect_s3_class(p, "ggplot")
    print(p)
  }
  if (requireNamespace("dagitty", quietly = TRUE)) {
    dg <- capre_to_dagitty(d$dag, outcome = d$outcome, price_table = d$price_table, as_dagitty = TRUE)
    expect_s3_class(dg, "dagitty")
  }
})

test_that("pricing print/as.data.frame methods and edge-case validations hold", {
  d <- capre_icu_demo_data(n = 80)
  tbl <- as.data.frame(d$price_table)
  expect_equal(nrow(tbl), 8L)
  expect_equal(tbl$setup_cost[tbl$feature == "braden_mobility"], 0)
  expect_equal(tbl$setup_cost[tbl$feature == "enteral_nutrition_pct"], 0.35)
  expect_output(print(d$dag), "capre_dag_spec: 10 nodes")
  expect_output(print(d$price_table$turning_q2h_pct), "capre_lever_spec: turning_q2h_pct")
  expect_output(print(d$price_table), "Shared domain setup: mobility = 0.45")

  pt0 <- capre_price_table(list(capre_lever_spec("x", cost_up = 0, cost_down = 0)))
  expect_equal(capre_total_cost(pt0, c(x = 1), c(x = Inf)), Inf)
  expect_equal(unname(capre_elastic_warp(pt0, c(x = 1), c(x = -Inf))[["x"]]), -Inf)

  expect_error(capre_price_table(list(capre_lever_spec("x")),
                                 domain_setup_costs = c(a = 1, a = 2)), "unique")
  expect_error(capre_total_cost(d$price_table, c(turning_q2h_pct = 50),
                                c(turning_q2h_pct = 60, turning_q2h_pct = 70)), "unique")
  expect_error(capre_elastic_warp(d$price_table, c(turning_q2h_pct = 50),
                                  c(turn_typo = 60)), "missing from factual")
  expect_error(capre_total_cost(d$price_table, c(turning_q2h_pct = Inf),
                                c(turning_q2h_pct = 60)), "finite")
  expect_error(capre_total_cost(d$price_table, c(turning_q2h_pct = 50),
                                c(turning_q2h_pct = 60),
                                scale_by = c(turning_q2h_pct = -5)), "scale_by")
})

test_that("capre_explain chooses its mode from the inputs it is given", {
  d <- capre_credit_demo_data(n = 700, seed = 11)
  train <- d$df[seq_len(500), ]
  fit <- stats::glm(stats::reformulate(d$feature_columns, d$outcome), data = train, family = stats::binomial())
  pf <- function(df) as.numeric(stats::predict(fit, newdata = df, type = "response"))
  risk <- pf(d$df[501:700, ])
  row <- d$df[500L + which.max(risk), d$feature_columns]
  thr <- as.numeric(stats::quantile(pf(train), 0.75))
  run <- function(...) capre_explain(row, pf, train, d$feature_columns, d$outcome, threshold = thr, ...)
  counts <- c("hard_inquiries_12m", "overdraft_alerts_12m")
  levers <- c("auto_paydown_usd", "savings_transfer_usd", "extra_work_hours")

  expect_message(r0 <- run(), "flat_unpriced")
  expect_identical(r0$mode, "flat_unpriced")
  expect_null(r0$budget)
  expect_setequal(r0$admissible_levers, d$feature_columns)
  expect_identical(suppressMessages(run(price_table = capre_price_table(list()), mode = "flat_unpriced"))$options, r0$options)

  expect_message(r1 <- run(price_table = d$price_table, budget = 4.5), "flat_priced")
  expect_identical(r1$mode, "flat_priced")

  expect_message(r2 <- run(dag = d$dag), "causal_unpriced")
  expect_identical(r2$mode, "causal_unpriced")
  expect_null(r2$budget)
  expect_setequal(r2$admissible_levers, c(levers, "credit_history_years"))
  expect_setequal(r2$rejected_non_ancestors, counts)
  for (o in r2$options) {
    expect_false(any(names(o$actions) %in% c(counts, "revolving_util_pct", "cushion_months")))
    expect_lte(o$risk_after, thr)
  }

  tiers <- capre_dag_from_tiers(d$outcome, sinks = counts, baseline = "credit_history_years",
                                levers = levers, mediators = c("revolving_util_pct", "cushion_months"))
  expect_identical(suppressMessages(run(dag = tiers))$mode, "causal_unpriced")

  expect_silent(r3 <- run(dag = d$dag, price_table = d$price_table, budget = 4.5))
  expect_identical(r3$mode, "causal_priced")
  expect_identical(r3$options, run(dag = d$dag, price_table = d$price_table, budget = 4.5, mode = "causal_priced")$options)

  expect_error(run(dag = d$dag, mode = "causal_priced"), "requires a capre_price_table")
  expect_error(run(mode = "flat_priced"), "requires a capre_price_table")
  expect_error(run(mode = "causal_unpriced"), "requires a capre_dag_spec")
  expect_error(run(price_table = list()), "Expected a capre_price_table")
  expect_warning(r4 <- run(dag = d$dag, price_table = capre_price_table(list()), mode = "causal_priced"), "No input can move")
  expect_length(r4$options, 0L)
})

test_that("graph inputs are checked and reported in plain terms", {
  g <- capre_dag_from_dagitty("dag { U [latent]; U -> a -> b; a -> c }")

  # A non-ASCII name without an encoding mark, as produced in a C locale
  bare <- rawToChar(charToRaw("gr\u00f6\u00dfe"))
  intl <- capre_dag_spec(data.frame(from = c(bare, " z "), to = c("y", "y")))
  expect_equal(intl$nodes, c("gr\u00f6\u00dfe", "y", "z"))
  expect_equal(capre_parents(intl, "y"), c("gr\u00f6\u00dfe", "z"))
  expect_equal(capre_dag_from_tiers("y", levers = bare)$nodes, c("gr\u00f6\u00dfe", "y"))

  expect_error(capre_parents(g, c("a", "b")), "one node name")
  expect_error(capre_ancestors(g, NA_character_), "one node name")
  expect_error(capre_parents(g, "zzz"), "Node 'zzz' is not present")
  expect_error(capre_topological_order("a -> b"), "Expected a capre_dag_spec")
  expect_error(capre_topological_order(list(nodes = "a")), "Expected a capre_dag_spec")

  expect_error(capre_ancestors(g, "b", observed_only = "yes"), "observed_only must be TRUE or FALSE")
  expect_error(capre_parents(g, "a", observed_only = NA), "observed_only must be TRUE or FALSE")
  expect_error(capre_non_ancestors(g, "b", observed_only = 1), "observed_only must be TRUE or FALSE")
  expect_error(capre_topological_order(g, observed_only = "no"), "observed_only must be TRUE or FALSE")
  expect_error(capre_dag_from_tiers("y", levers = "x", latent_severity = "yes"), "latent_severity must be TRUE or FALSE")
  expect_error(capre_lever_spec("x", modifiable = "yes"), "modifiable must be TRUE or FALSE")
  expect_equal(capre_ancestors(g, "b", observed_only = TRUE), "a")
  expect_equal(capre_descendants(g, "U"), c("a", "b", "c"))

  expect_error(capre_dag_spec(data.frame(from = c("a", ""), to = c("b", "c"))), "non-empty")
  expect_error(capre_dag_spec(data.frame(from = "a", to = "  ")), "non-empty")
  expect_warning(empty <- capre_dag_from_dagitty("dag { }"), "No nodes or edges")
  expect_length(empty$nodes, 0L)
  expect_warning(capre_dag_from_dagitty("dag {\n bb=\"0,0,1,1\"\n}"), "No nodes or edges")
  expect_silent(capre_dag_from_dagitty("dag { z }"))

  expect_error(capre_icu_demo_data(n = 0), "n must be a single finite whole number of at least 1")
  expect_error(capre_credit_demo_data(n = 2.5), "n must be a single finite whole number of at least 1")
  expect_error(capre_credit_demo_data(n = 50, seed = 1.5), "seed must be a single finite whole number\\.")
  expect_error(capre_icu_demo_data(n = 50, seed = "a"), "seed must be a single finite whole number\\.")
})

test_that("capre_confounded_ancestors stays quick on a large layered graph", {
  set.seed(11)
  n <- 200L
  nodes <- paste0("n", seq_len(n))
  e <- do.call(rbind, lapply(2:n, function(i) {
    data.frame(from = nodes[sample(max(1, i - 6):(i - 1), min(3, i - 1))], to = nodes[i])
  }))
  g <- capre_dag_spec(rbind(e, data.frame(from = "U", to = nodes[c(5, 50, n)])), latent_nodes = "U")
  y <- nodes[n]
  slow_latent_path <- function(dag, outcome) {
    out <- character(0)
    for (x in capre_ancestors(dag, outcome, observed_only = TRUE)) {
      x_lat <- intersect(capre_ancestors(dag, x), dag$latent_nodes)
      cut <- dag
      cut$edges <- dag$edges[dag$edges$from != x, , drop = FALSE]
      if (length(intersect(x_lat, capre_ancestors(cut, outcome)))) out <- c(out, x)
    }
    out
  }
  adj <- capre_confounded_ancestors(g, y)
  lat <- capre_confounded_ancestors(g, y, rule = "latent_path")
  expect_equal(lat, slow_latent_path(g, y))
  expect_true(all(adj %in% lat))
  expect_true(length(adj) > 0L)
})

test_that("fitted objects have predict and print methods", {
  d <- capre_credit_demo_data(n = 300)
  sl <- capre_superlearner(d$df, d$ancestor_columns, d$outcome, cv_folds = 2)
  expect_equal(predict(sl, d$df[1:5, ]), capre_predict_superlearner(sl, d$df[1:5, ])$mean_risk)
  expect_equal(stats::predict(sl, newdata = d$df[1:5, ]), capre_as_predictor(sl)(d$df[1:5, ]))
  expect_output(print(sl), "capre_superlearner: 4 learners on [0-9]+ features, outcome loan_default")
  expect_output(print(sl), "Out-of-fold log loss = ")

  scm <- capre_fit_scm(d$dag, d$df, d$outcome)
  expect_output(print(scm), "capre_scm: [0-9]+ observed features, [0-9]+ fitted equations \\(ridge\\), outcome loan_default")
  expect_output(print(scm), "No observed parents:")

  query <- d$df[which(predict(sl, d$df) > 0.2)[1], d$feature_columns, drop = FALSE]
  res <- capre_explain(query_row = query, predict_fn = sl, train_df = d$df,
                       feature_columns = d$feature_columns, outcome = d$outcome,
                       price_table = d$price_table, dag = d$dag, causal_predict_fn = sl,
                       mode = "causal_priced", threshold = 0.15, budget = 6)
  expect_output(print(res), "capre_recourse_result: mode causal_priced, threshold 0.15, budget 6")
  expect_output(print(res), sprintf("Options: %d", length(res$options)))
  flat <- capre_explain(query_row = query, predict_fn = function(x) rep(0.01, nrow(x)), train_df = d$df,
                        feature_columns = d$feature_columns, outcome = d$outcome, mode = "flat_unpriced")
  expect_output(print(flat), "no budget")
  expect_output(print(flat), "already passes")
  expect_output(expect_invisible(print(res)))
})

test_that("capre_graph_sensitivity separates per-graph gating from estimation and enforces consensus recourse", {
  d <- capre_credit_demo_data(n = 800, seed = 42)
  train <- d$df[seq_len(640), ]
  test <- d$df[641:800, ]

  sl_anc <- capre_superlearner(train, d$ancestor_columns, d$outcome, cv_folds = 3, seed = 42)
  sl_full <- capre_superlearner(train, d$feature_columns, d$outcome, cv_folds = 3, seed = 42)

  p_te <- predict(sl_anc, test)
  q_row <- test[which(p_te > 0.16 & p_te < 0.30)[1L], d$feature_columns, drop = FALSE]

  g_tiers <- capre_dag_from_tiers(
    d$outcome,
    sinks = c("hard_inquiries_12m", "overdraft_alerts_12m"),
    baseline = "credit_history_years",
    levers = c("auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"),
    mediators = c("revolving_util_pct", "cushion_months")
  )
  g_tiers_conf <- capre_dag_from_tiers(
    d$outcome,
    sinks = c("hard_inquiries_12m", "overdraft_alerts_12m"),
    baseline = "credit_history_years",
    levers = c("auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"),
    mediators = c("revolving_util_pct", "cushion_months"),
    latent_severity = TRUE
  )
  g_paydown_sink <- capre_dag_from_tiers(
    d$outcome,
    sinks = c("hard_inquiries_12m", "overdraft_alerts_12m", "auto_paydown_usd"),
    baseline = "credit_history_years",
    levers = c("savings_transfer_usd", "extra_work_hours"),
    mediators = c("revolving_util_pct", "cushion_months")
  )
  rivals <- list(tiers = g_tiers, tiers_latent = g_tiers_conf, paydown_as_sink = g_paydown_sink)

  res_plain <- capre_explain(
    q_row, predict_fn = sl_full, causal_predict_fn = sl_anc,
    train_df = train, feature_columns = d$feature_columns, outcome = d$outcome,
    price_table = d$price_table, dag = d$dag, threshold = 0.10, budget = 5.0,
    lambda_md = 0.25, min_overlap_ess = 10, mode = "causal_priced"
  )
  expect_null(res_plain$graph_sensitivity)

  res_aud <- capre_explain(
    q_row, predict_fn = sl_full, causal_predict_fn = sl_anc,
    train_df = train, feature_columns = d$feature_columns, outcome = d$outcome,
    price_table = d$price_table, dag = d$dag, threshold = 0.10, budget = 5.0,
    lambda_md = 0.25, min_overlap_ess = 10, mode = "causal_priced",
    rival_dags = rivals
  )
  expect_identical(res_aud$options, res_plain$options)
  expect_s3_class(res_aud$graph_sensitivity, "capre_graph_sensitivity")
  gs <- res_aud$graph_sensitivity
  expect_identical(gs$graph_names, c("primary", "tiers", "tiers_latent", "paydown_as_sink"))

  df_detail <- as.data.frame(gs)
  df_sum <- as.data.frame(gs, summary = TRUE)
  expect_equal(nrow(df_sum), length(res_aud$options))
  expect_equal(nrow(df_detail), length(res_aud$options) * 4L)
  expect_output(print(gs), "capre_graph_sensitivity: 4 graphs")
  expect_output(print(res_aud), "graphs\\]")

  pay_idx <- which(vapply(gs$options, function(o) "auto_paydown_usd" %in% names(o$actions), logical(1)))
  expect_gt(length(pay_idx), 0L)
  po <- gs$options[[pay_idx[[1L]]]]
  expect_equal(po$evaluations$primary$confounded_actions, character(0))
  expect_true("revolving_util_pct" %in% po$evaluations$primary$confounded_mediators)
  expect_true("auto_paydown_usd" %in% po$evaluations$tiers_latent$confounded_actions)
  expect_false(po$evaluations$paydown_as_sink$all_actions_ancestors)
  expect_equal(po$evaluations$paydown_as_sink$non_ancestor_actions, "auto_paydown_usd")
  expect_false(po$evaluations$paydown_as_sink$passes)
  if (identical(names(po$actions), "auto_paydown_usd")) {
    expect_equal(po$evaluations$paydown_as_sink$risk_after,
                 po$evaluations$paydown_as_sink$risk_before, tolerance = 1e-12)
  }

  js <- jsonlite::fromJSON(capre_to_json(res_aud), simplifyVector = FALSE)
  expect_equal(unlist(js$graph_sensitivity$graph_names), gs$graph_names)

  # Consensus mode excludes levers that fail ancestry in any rival graph and preserves required multi-lever bundles
  res_cons <- capre_explain(
    q_row, predict_fn = sl_full, causal_predict_fn = sl_anc,
    train_df = train, feature_columns = d$feature_columns, outcome = d$outcome,
    price_table = d$price_table, dag = d$dag, threshold = 0.10, budget = 5.5,
    lambda_md = 0.2, min_overlap_ess = 5, mode = "causal_priced",
    rival_dags = rivals, require_all_graphs = TRUE
  )
  expect_false("auto_paydown_usd" %in% res_cons$admissible_levers)
  for (opt_s in res_cons$graph_sensitivity$options) {
    expect_false("auto_paydown_usd" %in% names(opt_s$actions))
    expect_true(opt_s$all_graphs_pass)
    expect_lte(opt_s$max_buffered_risk, 0.10 + 1e-9)
  }

  # Asymmetric mediation test: pruning must retain both levers when each graph mediates a different lever
  tr_asym <- data.frame(
    a = seq(0, 1, length.out = 60),
    b = sin(seq(0, 6, length.out = 60)) * 0.5 + 0.5
  )
  tr_asym$m1 <- tr_asym$a
  tr_asym$m2 <- tr_asym$b
  pt_asym <- capre_price_table(list(
    capre_lever_spec("a", cost_up = 0.3, bounds = c(0, 1), step = 1, domain = "da"),
    capre_lever_spec("b", cost_up = 0.3, bounds = c(0, 1), step = 1, domain = "db"),
    capre_lever_spec("m1", modifiable = FALSE),
    capre_lever_spec("m2", modifiable = FALSE)
  ))
  g1_asym <- capre_dag_from_dagitty("dag { a -> m1 -> y; b -> y; m2 -> y }")
  g2_asym <- capre_dag_from_dagitty("dag { b -> m2 -> y; a -> y; m1 -> y }")
  pred_asym <- function(nd) pmin(0.99, pmax(0.01, 0.75 - 0.35 * nd$m1 - 0.35 * nd$m2))
  q_asym <- data.frame(a = 0, b = 0, m1 = 0, m2 = 0)

  r_g1 <- capre_explain(q_asym, pred_asym, tr_asym, c("a", "b", "m1", "m2"), "y",
                        price_table = pt_asym, dag = g1_asym, threshold = 0.45, budget = 4, mode = "causal_priced")
  expect_equal(names(r_g1$options[[1L]]$actions), "a")

  r_both <- capre_explain(q_asym, pred_asym, tr_asym, c("a", "b", "m1", "m2"), "y",
                          price_table = pt_asym, dag = g1_asym, threshold = 0.45, budget = 4, mode = "causal_priced",
                          rival_dags = list(g2 = g2_asym), require_all_graphs = TRUE, max_bundle_size = 2L)
  expect_length(r_both$options, 1L)
  expect_setequal(names(r_both$options[[1L]]$actions), c("a", "b"))
  expect_true(r_both$graph_sensitivity$options[[1L]]$all_graphs_pass)

  # Standalone functional call on a non-ancestor edit
  proxy_sens <- capre_graph_sensitivity(
    q_row, options = c(overdraft_alerts_12m = 0),
    graphs = list(causal = d$dag, tiers = g_tiers),
    train_df = train, feature_columns = d$feature_columns, outcome = d$outcome,
    price_table = d$price_table, threshold = 0.10
  )
  expect_equal(proxy_sens$options[[1L]]$n_ancestor_valid, 0L)
  expect_equal(proxy_sens$options[[1L]]$n_passing, 0L)
  expect_equal(proxy_sens$options[[1L]]$evaluations$causal$risk_after,
               proxy_sens$options[[1L]]$evaluations$causal$risk_before, tolerance = 1e-12)

  expect_error(capre_explain(q_row, sl_anc, train, d$feature_columns, d$outcome,
                             dag = d$dag, price_table = d$price_table, require_all_graphs = TRUE),
               "require_all_graphs")
  expect_error(capre_graph_sensitivity(q_row, res_plain, list(), train, d$feature_columns, d$outcome,
                                       causal_predict_fn = sl_anc), "at least one")
  expect_error(capre_graph_sensitivity(q_row, res_plain, list(d$dag), train, d$feature_columns, d$outcome,
                                       causal_predict_fn = sl_anc), "non-empty name")
})