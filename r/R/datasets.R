capre_icu_demo_data <- function(n = 800, gamma_u = 1.0, seed = 42) {
  .check_scalar(n, "n", lower = 1, whole = TRUE)
  if (!is.numeric(gamma_u) || length(gamma_u) != 1L || !is.finite(gamma_u)) {
    stop("gamma_u must be a finite severity coefficient.")
  }
  clamp <- function(x, lo, hi) pmin(hi, pmax(lo, x))
  df <- .with_seed(seed, {
    severity <- stats::rnorm(n)
    bmi <- round(clamp(stats::rnorm(n, 28, 5.5), 16, 55), 1)
    mobility <- clamp(round(stats::rnorm(n, 2.5, 0.9)), 1, 4)
    turning <- clamp(round(stats::rnorm(n, 63, 18)), 0, 100)
    nutrition <- clamp(round(stats::rnorm(n, 65, 20)), 0, 100)

    albumin <- 3.2 + 0.015 * (nutrition - 65) - 0.21 * severity + stats::rnorm(n, 0, 0.27)
    tolerance <- 0.52 * (mobility - 2.5) + 0.48 * tanh((turning - 60) / 18) +
      0.35 * (albumin - 3.2) - 0.25 * severity + stats::rnorm(n, 0, 0.38)
    labs <- stats::rpois(n, exp(2.45 + 0.50 * severity))
    lactates <- stats::rpois(n, exp(0.85 + 0.60 * severity))
    log_odds <- -0.85 + gamma_u * severity + 0.055 * (bmi - 28) -
      1.25 * tolerance - 0.85 * (albumin - 3.2)
    data.frame(braden_mobility = mobility, turning_q2h_pct = turning,
               enteral_nutrition_pct = nutrition, bmi = bmi, serum_albumin = albumin,
               tissue_tolerance = tolerance, lab_count_48h = labs,
               lactate_draws_48h = lactates,
               hapri = stats::rbinom(n, 1L, stats::plogis(log_odds)))
  })

  dag <- capre_dag_from_dagitty("dag {
    U_severity [latent]
    U_severity -> lab_count_48h
    U_severity -> lactate_draws_48h
    U_severity -> serum_albumin
    U_severity -> tissue_tolerance
    U_severity -> hapri
    braden_mobility -> tissue_tolerance
    turning_q2h_pct -> tissue_tolerance
    enteral_nutrition_pct -> serum_albumin
    serum_albumin -> tissue_tolerance
    serum_albumin -> hapri
    tissue_tolerance -> hapri
    bmi -> hapri
  }")
  prices <- capre_price_table(list(
    capre_lever_spec("braden_mobility", cost_up = 0.70, cost_down = Inf,
                     convexity = 1.25, bounds = c(1, 4), step = 1, domain = "mobility"),
    capre_lever_spec("turning_q2h_pct", cost_up = 0.55, cost_down = Inf,
                     convexity = 1.15, bounds = c(0, 100), step = 1, domain = "mobility"),
    capre_lever_spec("enteral_nutrition_pct", setup_cost = 0.35, cost_up = 0.60,
                     cost_down = Inf, bounds = c(0, 100), step = 1, domain = "nutrition"),
    capre_lever_spec("bmi", setup_cost = 6, cost_up = 20, cost_down = 20,
                     bounds = c(16, 55), domain = "chronic"),
    capre_lever_spec("serum_albumin", modifiable = FALSE, domain = "physiology"),
    capre_lever_spec("tissue_tolerance", modifiable = FALSE, domain = "physiology"),
    capre_lever_spec("lab_count_48h", setup_cost = 0.04, cost_up = 0.08, cost_down = 0.08,
                     bounds = c(0, Inf), step = 1, domain = "surveillance"),
    capre_lever_spec("lactate_draws_48h", setup_cost = 0.04, cost_up = 0.08, cost_down = 0.08,
                     bounds = c(0, Inf), step = 1, domain = "surveillance")
  ), domain_setup_costs = c(mobility = 0.45))
  features <- setdiff(names(df), "hapri")
  list(df = df, dag = dag, price_table = prices, feature_columns = features,
       ancestor_columns = intersect(features, capre_ancestors(dag, "hapri", observed_only = TRUE)),
       outcome = "hapri")
}

capre_credit_demo_data <- function(n = 2000, gamma_u = 1.0, seed = 42) {
  .check_scalar(n, "n", lower = 1, whole = TRUE)
  if (!is.numeric(gamma_u) || length(gamma_u) != 1L || !is.finite(gamma_u)) {
    stop("gamma_u must be a finite distress coefficient.")
  }
  clamp <- function(x, lo, hi) pmin(hi, pmax(lo, x))
  df <- .with_seed(seed, {
    distress <- stats::rnorm(n)
    paydown <- clamp(round(stats::rnorm(n, 180, 110)), 0, 600)
    savings <- clamp(round(stats::rnorm(n, 140, 95)), 0, 500)
    hours <- clamp(round(stats::rnorm(n, 3.5, 3.2)), 0, 16)
    history_yrs <- round(clamp(stats::rnorm(n, 7.5, 4.5), 1, 30), 1)

    util_raw <- clamp(
      54.0 - 20.0 * tanh((paydown - 180.0) / 145.0) -
        1.35 * (hours - 3.5) + 12.0 * distress + stats::rnorm(n, 0, 6.5),
      2.0, 99.0
    )
    cushion_raw <- clamp(
      2.2 + 0.0080 * (savings - 140.0) + 0.15 * (hours - 3.5) -
        0.026 * (util_raw - 54.0) - 0.55 * distress + stats::rnorm(n, 0, 0.45),
      0.0, 12.0
    )
    inquiries <- stats::rpois(n, exp(1.60 + 0.62 * distress))
    alerts <- stats::rpois(n, exp(1.35 + 0.68 * distress))
    log_odds <- -4.36 + 1.25 * gamma_u * distress -
      0.065 * (history_yrs - 7.5) - 0.0026 * (paydown - 180.0) +
      0.052 * (util_raw - 54.0) - 0.85 * (cushion_raw - 2.2)

    data.frame(
      auto_paydown_usd = paydown,
      savings_transfer_usd = savings,
      extra_work_hours = hours,
      credit_history_years = history_yrs,
      revolving_util_pct = round(util_raw, 2),
      cushion_months = round(cushion_raw, 3),
      hard_inquiries_12m = inquiries,
      overdraft_alerts_12m = alerts,
      loan_default = stats::rbinom(n, 1L, stats::plogis(log_odds))
    )
  })

  dag <- capre_dag_from_dagitty("dag {
    U_distress [latent]
    U_distress -> hard_inquiries_12m
    U_distress -> overdraft_alerts_12m
    U_distress -> revolving_util_pct
    U_distress -> cushion_months
    U_distress -> loan_default
    auto_paydown_usd -> revolving_util_pct
    auto_paydown_usd -> loan_default
    extra_work_hours -> revolving_util_pct
    savings_transfer_usd -> cushion_months
    extra_work_hours -> cushion_months
    revolving_util_pct -> cushion_months
    revolving_util_pct -> loan_default
    cushion_months -> loan_default
    credit_history_years -> loan_default
  }")
  prices <- capre_price_table(list(
    capre_lever_spec("auto_paydown_usd", cost_up = 0.95, cost_down = Inf,
                     convexity = 1.20, bounds = c(0, 600), step = 25, domain = "budget"),
    capre_lever_spec("savings_transfer_usd", cost_up = 0.85, cost_down = Inf,
                     convexity = 1.15, bounds = c(0, 500), step = 25, domain = "budget"),
    capre_lever_spec("extra_work_hours", setup_cost = 0.55, cost_up = 1.05,
                     cost_down = Inf, convexity = 1.30, bounds = c(0, 16), step = 1,
                     domain = "earnings"),
    capre_lever_spec("credit_history_years", setup_cost = 6, cost_up = 20,
                     cost_down = 20, bounds = c(1, 30), domain = "chronic"),
    capre_lever_spec("revolving_util_pct", modifiable = FALSE, domain = "underwriting"),
    capre_lever_spec("cushion_months", modifiable = FALSE, domain = "underwriting"),
    capre_lever_spec("hard_inquiries_12m", setup_cost = 0.04, cost_up = 0.08,
                     cost_down = 0.08, bounds = c(0, Inf), step = 1, domain = "surveillance"),
    capre_lever_spec("overdraft_alerts_12m", setup_cost = 0.04, cost_up = 0.08,
                     cost_down = 0.08, bounds = c(0, Inf), step = 1, domain = "surveillance")
  ), domain_setup_costs = c(budget = 0.45))
  features <- setdiff(names(df), "loan_default")
  list(df = df, dag = dag, price_table = prices, feature_columns = features,
       ancestor_columns = intersect(features, capre_ancestors(dag, "loan_default", observed_only = TRUE)),
       outcome = "loan_default")
}
