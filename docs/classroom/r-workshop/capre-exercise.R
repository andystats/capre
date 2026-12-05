# Source from RStudio or run Rscript capre-exercise.R.
exercise_dir <- local({
  paths <- unlist(lapply(sys.frames(), function(frame) frame$ofile))
  if (!length(paths)) paths <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
  dirname(normalizePath(tail(paths, 1L), mustWork = TRUE))
})
source(file.path(exercise_dir, "class-lab.R"), local = TRUE)

run_capre_exercise <- function(seed = design$seed, proxy_cost = 0.08, gamma_u = 1,
                               price_noise_sd = 0, lambda_md = 0.5) {
  frozen <- seed == design$seed && gamma_u == 1
  if (frozen) {
    cohort <- read.csv(file.path(data_dir, "credit-underwriting-cohort.csv"))
  } else {
    scenario <- simulate_workshop(seed, gamma_u)
    cohort <- scenario$cohort
  }
  fit <- fit_workshop(cohort, seed)
  predictions <- predict_cases(fit, proxy_cost, price_noise_sd, lambda_md, seed)
  key <- if (frozen) read.csv(file.path(data_dir, "oracle-answer-key.csv")) else scenario$key
  audit_workshop(fit, predictions, key)
}

# 1. Inspect the held-out IDs and compare the full and ancestor feature sets.
# 2. Try proxy_cost = 1.60. Which selected actions change under cost-only search?
# 3. Try price_noise_sd = 0.35. Compare estimated and true budget-bundle costs.
# 4. Try lambda_md = 0 and lambda_md = 1. Inspect disagreement and overlap for one applicant.
# 5. Try gamma_u = 0 and gamma_u = 1 at the same seed. Compare each run to its own key.
if (sys.nframe() == 0L) print(run_capre_exercise()$summary, row.names = FALSE)
