# The kit has one design for both languages. class-lab.R sets lab_dir before sourcing this file.
data_dir <- file.path(lab_dir, "..", "data")
design <- jsonlite::fromJSON(file.path(data_dir, "workshop-design.json"), simplifyVector = FALSE)
features <- names(design$levers)
recording_counts <- c("hard_inquiries_12m", "overdraft_alerts_12m")
dag <- capre_dag_from_dagitty(design$dag)
ancestors <- intersect(features, capre_ancestors(dag, "loan_default", observed_only = TRUE))
modes <- c("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced")

workshop_uniforms <- function(seed, n) {
  if (length(seed) != 1L || !is.finite(seed) || seed != floor(seed) ||
      seed < 0 || seed >= 2147483646) stop("Use an integer seed from 0 to 2147483645.")
  state <- as.double(seed) + 1
  values <- numeric(n)
  for (i in seq_len(n)) {
    state <- (48271 * state) %% 2147483647
    values[i] <- state / 2147483647
  }
  values
}

workshop_prices <- function(recording_price = 0.08, price_noise_sd = 0, seed = design$seed) {
  stopifnot(is.finite(recording_price), recording_price >= 0, is.finite(price_noise_sd), price_noise_sd >= 0)
  noise_seed <- (as.double(seed) + 7919) %% 2147483646
  shocks <- exp(price_noise_sd * qnorm(workshop_uniforms(noise_seed, 32)))
  j <- 1L
  specs <- list()
  for (f in features) {
    spec <- design$levers[[f]]
    if (!identical(spec$modifiable, FALSE)) {
      spec$cost_up <- (if (f %in% recording_counts) recording_price else spec$cost_up) * shocks[j]
      spec$cost_down <- (if (f %in% recording_counts) recording_price else Inf) * shocks[j + 1L]
      setup <- if (is.null(spec$setup_cost)) 0 else spec$setup_cost
      spec$setup_cost <- setup * shocks[j + 2L]
      spec$bounds <- unlist(spec$bounds)
      j <- j + 3L
    }
    specs[[f]] <- do.call(capre_lever_spec, c(list(feature = f), spec))
  }
  capre_price_table(specs, c(budget = design$budget_setup * shocks[j]))
}

split_cohort <- function(cohort) {
  stopifnot(nrow(cohort) == design$n_applicants, !anyDuplicated(cohort$applicant_id))
  cohort <- cohort[order(cohort$applicant_id), ]
  train <- cohort[seq_len(design$n_train), ]
  test <- cohort[-seq_len(design$n_train), ]
  rule <- design$flag
  flagged <- test$auto_paydown_usd <= rule$max_paydown & test$savings_transfer_usd <= rule$max_savings &
    test$extra_work_hours <= rule$max_hours & test$overdraft_alerts_12m >= rule$min_alerts
  cases <- utils::head(test[flagged, ], design$n_flags)
  if (!nrow(cases)) stop("No test applicant meets the classroom flag for this scenario.")
  list(train = train, cases = cases)
}

fixed_actions <- function(row) {
  goal <- design$fixed
  list(silence_alarm = list(hard_inquiries_12m = max(0, row$hard_inquiries_12m - goal$inquiry_cut),
                            overdraft_alerts_12m = max(0, row$overdraft_alerts_12m - goal$alert_cut)),
       budget_bundle = list(auto_paydown_usd = max(row$auto_paydown_usd, goal$paydown_goal),
                            savings_transfer_usd = max(row$savings_transfer_usd, goal$savings_goal)))
}

oracle_after <- function(row, actions, factual_risk) {
  k <- design$structural
  delta <- function(f) if (is.null(actions[[f]])) 0 else actions[[f]] - row[[f]]
  paydown <- delta("auto_paydown_usd")
  savings <- delta("savings_transfer_usd")
  hours <- delta("extra_work_hours")
  util <- k$paydown_util * paydown + k$hours_util * hours
  cushion <- k$savings_cushion * savings + k$hours_cushion * hours + k$util_cushion * util
  shift <- k$util_logit * util + k$cushion_logit * cushion + k$paydown_logit * paydown
  if (shift == 0) return(factual_risk)
  plogis(qlogis(factual_risk) + shift)
}

simulate_workshop <- function(seed = design$seed, gamma_u = 1) {
  stopifnot(is.finite(gamma_u), gamma_u >= 0)
  n <- design$n_applicants
  streams <- matrix(workshop_uniforms(seed, 10 * n), nrow = n)
  z <- qnorm(streams[, 1:9])
  u <- z[, 1]
  k <- design$structural
  bound <- function(x, a, b) pmin(b, pmax(a, x))
  history <- round(bound(8.0 + 4.2 * z[, 2], 1.0, 28.0), 1)
  paydown <- bound(25 * round((260 - 42 * gamma_u * u + 130 * z[, 3]) / 25), 0, 600)
  savings <- bound(25 * round((215 - 35 * gamma_u * u + 110 * z[, 4]) / 25), 0, 500)
  hours <- bound(round(6.0 - 1.1 * gamma_u * u + 3.2 * z[, 5]), 0, 16)
  util <- 52.0 + k$paydown_util * (paydown - 260) + k$hours_util * (hours - 6.0) +
    k$history_util * (history - 8.0) + 1.5 * gamma_u * u + 5.2 * z[, 6]
  cushion <- 4.40 + k$savings_cushion * (savings - 215) + k$hours_cushion * (hours - 6.0) +
    k$util_cushion * (util - 52.0) - 0.10 * gamma_u * u + 0.36 * z[, 7]
  inquiries <- bound(round(4.0 + 1.2 * u + 1.8 * z[, 8]), 0, 30)
  alerts <- bound(round(6.5 + 4.2 * u + 0.5 * z[, 9]), 0, 24)
  p <- plogis(-4.75 + k$util_logit * (util - 52.0) + k$cushion_logit * (cushion - 4.40) +
                k$paydown_logit * (paydown - 260) + k$history_logit * (history - 8.0) + 1.75 * u)
  cohort <- data.frame(applicant_id = sprintf("APP-%04d", seq_len(n)), credit_history_years = history,
                       auto_paydown_usd = paydown, savings_transfer_usd = savings, extra_work_hours = hours,
                       revolving_util_pct = util, cushion_months = cushion, hard_inquiries_12m = inquiries,
                       overdraft_alerts_12m = alerts, loan_default = as.integer(streams[, 10] < p))
  split <- split_cohort(cohort)
  scales <- vapply(split$train[features], sd, numeric(1))
  true_prices <- workshop_prices()
  key <- do.call(rbind, lapply(seq_len(nrow(split$cases)), function(i) {
    row <- split$cases[i, ]
    before <- p[match(row$applicant_id, cohort$applicant_id)]
    bundle <- fixed_actions(row)$budget_bundle
    data.frame(applicant_id = row$applicant_id, oracle_risk_factual = before, oracle_risk_silence_alarm = before,
               oracle_risk_budget_bundle = oracle_after(row, bundle, before),
               oracle_true_cost_budget_bundle = capre_total_cost(true_prices, row, bundle, scales))
  }))
  list(cohort = cohort, key = key)
}
