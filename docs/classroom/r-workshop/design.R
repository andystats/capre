# The kit has one design for both languages. class-lab.R sets lab_dir before sourcing this file.
data_dir <- file.path(lab_dir, "..", "data")
design <- jsonlite::fromJSON(file.path(data_dir, "workshop-design.json"), simplifyVector = FALSE)
features <- names(design$levers)
proxies <- c("lab_count_48h", "lactate_draws_48h")
dag <- capre_dag_from_dagitty(design$dag)
ancestors <- intersect(features, capre_ancestors(dag, "hapri", observed_only = TRUE))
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

workshop_prices <- function(proxy_cost = 0.08, price_noise_sd = 0, seed = design$seed) {
  stopifnot(is.finite(proxy_cost), proxy_cost >= 0, is.finite(price_noise_sd), price_noise_sd >= 0)
  noise_seed <- (as.double(seed) + 7919) %% 2147483646
  shocks <- exp(price_noise_sd * qnorm(workshop_uniforms(noise_seed, 32)))
  j <- 1L
  specs <- list()
  for (f in features) {
    spec <- design$levers[[f]]
    if (!identical(spec$modifiable, FALSE)) {
      spec$cost_up <- (if (f %in% proxies) proxy_cost else spec$cost_up) * shocks[j]
      spec$cost_down <- (if (f %in% proxies) proxy_cost else Inf) * shocks[j + 1L]
      setup <- if (is.null(spec$setup_cost)) 0 else spec$setup_cost
      spec$setup_cost <- setup * shocks[j + 2L]
      spec$bounds <- unlist(spec$bounds)
      j <- j + 3L
    }
    specs[[f]] <- do.call(capre_lever_spec, c(list(feature = f), spec))
  }
  capre_price_table(specs, c(mobility = design$mobility_setup * shocks[j]))
}

split_cohort <- function(cohort) {
  stopifnot(nrow(cohort) == design$n_stays, !anyDuplicated(cohort$patient_id))
  cohort <- cohort[order(cohort$patient_id), ]
  train <- cohort[seq_len(design$n_train), ]
  test <- cohort[-seq_len(design$n_train), ]
  rule <- design$flag
  flagged <- test$braden_mobility <= rule$max_mobility & test$turning_q2h_pct <= rule$max_turning &
    test$lab_count_48h >= rule$min_labs
  cases <- utils::head(test[flagged, ], design$n_flags)
  if (!nrow(cases)) stop("No test stay meets the classroom flag for this scenario.")
  list(train = train, cases = cases)
}

fixed_actions <- function(row) {
  goal <- design$fixed
  list(proxy_cut = list(lab_count_48h = max(0, row$lab_count_48h - goal$lab_cut),
                        lactate_draws_48h = max(0, row$lactate_draws_48h - goal$lactate_cut)),
       turn_bundle = list(braden_mobility = max(row$braden_mobility, goal$mobility_goal),
                          turning_q2h_pct = max(row$turning_q2h_pct, goal$turning_goal)))
}

oracle_after <- function(row, actions, factual_risk) {
  k <- design$structural
  delta <- function(f) if (is.null(actions[[f]])) 0 else actions[[f]] - row[[f]]
  mobility <- delta("braden_mobility")
  albumin <- k$nutrition_albumin * delta("enteral_nutrition_pct")
  tissue <- k$mobility_tissue * mobility + k$turning_tissue * delta("turning_q2h_pct") +
    k$albumin_tissue * albumin
  shift <- k$tissue_logit * tissue + k$mobility_logit * mobility
  if (shift == 0) return(factual_risk)
  plogis(qlogis(factual_risk) + shift)
}

simulate_workshop <- function(seed = design$seed, gamma_u = 1) {
  stopifnot(is.finite(gamma_u), gamma_u >= 0)
  n <- design$n_stays
  streams <- matrix(workshop_uniforms(seed, 10 * n), nrow = n)
  z <- qnorm(streams[, 1:9])
  u <- z[, 1]
  k <- design$structural
  bound <- function(x, a, b) pmin(b, pmax(a, x))
  bmi <- round(bound(28.5 + 5.2 * z[, 2], 16.5, 52), 1)
  mob <- bound(round(2.65 - 0.45 * gamma_u * u + 0.75 * z[, 3]), 1, 4)
  turn <- bound(round(65 - 8 * gamma_u * u + 16 * z[, 4]), 0, 100)
  food <- bound(round(64 - 7 * gamma_u * u + 16 * z[, 5]), 0, 100)
  albumin <- 3.25 + k$nutrition_albumin * (food - 65) - 0.20 * gamma_u * u + 0.25 * z[, 6]
  tissue <- k$mobility_tissue * (mob - 2.5) + k$turning_tissue * (turn - 65) +
    k$albumin_tissue * (albumin - 3.2) + k$bmi_tissue * (bmi - 28) - 0.18 * gamma_u * u + 0.45 * z[, 7]
  labs <- bound(round(35 + 8 * u + 4 * z[, 8]), 0, 120)
  lactates <- bound(round(5 + 2 * u + 1.4 * z[, 9]), 0, 24)
  p <- plogis(-0.95 + k$tissue_logit * tissue + k$mobility_logit * (mob - 2.5) +
                k$bmi_logit * (bmi - 28) + 1.25 * u)
  cohort <- data.frame(patient_id = sprintf("ICU-%04d", seq_len(n)), bmi = bmi, braden_mobility = mob,
                       turning_q2h_pct = turn, enteral_nutrition_pct = food, serum_albumin = albumin,
                       tissue_tolerance = tissue, lab_count_48h = labs, lactate_draws_48h = lactates,
                       hapri = as.integer(streams[, 10] < p))
  split <- split_cohort(cohort)
  scales <- vapply(split$train[features], sd, numeric(1))
  true_prices <- workshop_prices()
  key <- do.call(rbind, lapply(seq_len(nrow(split$cases)), function(i) {
    row <- split$cases[i, ]
    before <- p[match(row$patient_id, cohort$patient_id)]
    bundle <- fixed_actions(row)$turn_bundle
    data.frame(patient_id = row$patient_id, oracle_risk_factual = before, oracle_risk_proxy_cut = before,
               oracle_risk_turn_bundle = oracle_after(row, bundle, before),
               oracle_true_cost_turn_bundle = capre_total_cost(true_prices, row, bundle, scales))
  }))
  list(cohort = cohort, key = key)
}
