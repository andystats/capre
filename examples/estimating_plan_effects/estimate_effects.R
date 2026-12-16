# Part 2: what would happen to injury risk, on average, if every stay with a CAPRE plan followed it?
#
# Reads the cohorts written by make_plans.py. A plan is a modified treatment policy: it moves each stay's levers
# from their current values to the planned ones, and leaves stays without a plan alone. Cross-fitted TMLE (lmtp)
# estimates the mean outcome under that policy. The answer is reported per stay with a plan, in points of risk.
#
# With `blur`, the two record counts get added noise of 1 and 2 times their own standard deviation, and only those two
# adjustment sets are run. This asks how much the answer depends on the records tracking hidden severity closely.
#
# Usage: Rscript estimate_effects.R <folder of plan CSVs> <output CSV> [blur]

suppressPackageStartupMessages({library(lmtp); library(SuperLearner); library(parallel)})
args <- commandArgs(TRUE)
files <- sort(list.files(args[[1]], "^plans_.*csv$", full.names = TRUE))
blur <- length(args) > 2 && args[[3]] == "blur"
if (blur) files <- grep("_g0.0_", files, value = TRUE, invert = TRUE)

estimate_one <- function(file, blur = FALSE) {
  suppressPackageStartupMessages({library(lmtp); library(SuperLearner)})
  levers <- c("braden_mobility", "repositioning_q2h", "nutrition_kcal_pct")
  adjust <- list(baseline = c("bmi", "serum_albumin"),
                 baseline_and_records = c("bmi", "serum_albumin", "lab_count_48h", "lactate_draws_48h"))
  learners <- c("SL.mean", "SL.glm", "SL.earth", "SL.ranger")
  d <- read.csv(file)
  if (blur) {
    records <- c("lab_count_48h", "lactate_draws_48h")
    set.seed(2)
    for (k in 1:2) for (r in records) d[[paste0(r, "_blur", k)]] <- d[[r]] + rnorm(nrow(d), 0, k * sd(d[[r]]))
    adjust <- lapply(c(records_blur1 = "_blur1", records_blur2 = "_blur2"),
                     function(b) c("bmi", "serum_albumin", paste0(records, b)))
  }
  planned <- d$has_plan == 1
  moved <- d
  moved[levers] <- d[paste0(levers, "_plan")]
  rows <- lapply(names(adjust), function(set) {
    set.seed(1)
    fit <- suppressWarnings(lmtp_tmle(
      d, trt = list(levers), outcome = "hapri", baseline = adjust[[set]], shifted = moved, mtp = TRUE,
      outcome_type = "binomial", folds = 5, learners_outcome = learners, learners_trt = learners,
      control = lmtp_control(.learners_outcome_folds = 5, .learners_trt_folds = 5)
    ))
    share <- mean(planned)
    effect <- (fit$estimate@x - mean(d$hapri)) / share
    eif <- (fit$estimate@eif - mean(fit$estimate@eif) - (d$hapri - mean(d$hapri)) - effect * (planned - share)) / share
    se <- sd(eif) / sqrt(nrow(d))
    data.frame(file = basename(file), adjust = set, n = nrow(d), n_planned = sum(planned),
               promised = mean((d$model_after - d$model_before)[planned]),
               truth = mean((d$true_after - d$true_before)[planned]),
               tmle = effect, se = se, low = effect - 1.96 * se, high = effect + 1.96 * se,
               max_weight = max(fit$density_ratios), weight_ess = sum(fit$density_ratios)^2 / sum(fit$density_ratios^2))
  })
  do.call(rbind, rows)
}

if (length(files) == 1L) {
  out <- estimate_one(files, blur)
} else {
  cl <- makeCluster(min(length(files), max(1L, detectCores() - 2L)))
  out <- do.call(rbind, parLapplyLB(cl, files, estimate_one, blur = blur))
  stopCluster(cl)
}
write.csv(out, args[[2]], row.names = FALSE)
print(out, digits = 3)
