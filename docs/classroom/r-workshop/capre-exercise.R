# Source from RStudio or run Rscript capre-exercise.R.
exercise_dir <- local({
  paths <- unlist(lapply(sys.frames(), function(frame) frame$ofile))
  if (!length(paths)) paths <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
  dirname(normalizePath(tail(paths, 1L), mustWork = TRUE))
})
source(file.path(exercise_dir, "class-lab.R"), local = TRUE)

run_capre_exercise <- function(seed = design$seed, recording_price = 0.08, gamma_u = 1,
                               price_noise_sd = 0, lambda_md = 0.5) {
  frozen <- seed == design$seed && gamma_u == 1
  if (frozen) {
    cohort <- read.csv(file.path(data_dir, "credit-underwriting-cohort.csv"))
  } else {
    scenario <- simulate_workshop(seed, gamma_u)
    cohort <- scenario$cohort
  }
  fit <- fit_workshop(cohort, seed)
  predictions <- predict_cases(fit, recording_price, price_noise_sd, lambda_md, seed)
  key <- if (frozen) read.csv(file.path(data_dir, "oracle-answer-key.csv")) else scenario$key
  audit_workshop(fit, predictions, key)
}

# Extension D of the student worksheet calls this function with gamma_u = 0. Other settings to try:
# recording_price = 1.60 or 6.00 (extension A), price_noise_sd = 0.35 (noisy price quotes),
# lambda_md = 0 or 1 (a smaller or larger penalty for model disagreement), or another seed.
if (sys.nframe() == 0L) print(run_capre_exercise()$summary, row.names = FALSE)
