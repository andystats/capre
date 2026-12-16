# Part 4: is the gain from TMLE's correction, or from the learners it was given?
#
# The library in estimate_effects.R includes logistic regression, which is close to the model that generated the data.
# This script scores the same plans four ways: outcome model from the library or a random forest alone, each with the
# plain plug-in and with TMLE. The treatment model uses the library throughout. TMLE with the library is in
# tmle_estimates.csv already, so three combinations run here.
#
# Usage: Rscript learner_check.R <folder of plan CSVs> <output CSV>

suppressPackageStartupMessages({library(lmtp); library(SuperLearner); library(parallel)})
args <- commandArgs(TRUE)
files <- sort(list.files(args[[1]], "^plans_.*csv$", full.names = TRUE))

score_one <- function(file) {
  suppressPackageStartupMessages({library(lmtp); library(SuperLearner)})
  # The forest used in the benchmark: 250 trees, at least 10 stays in a leaf
  assign("SL.forest", function(...) SL.ranger(..., num.trees = 250, min.node.size = 10, min.bucket = 10), globalenv())
  levers <- c("braden_mobility", "repositioning_q2h", "nutrition_kcal_pct")
  adjust <- list(baseline = c("bmi", "serum_albumin"),
                 baseline_and_records = c("bmi", "serum_albumin", "lab_count_48h", "lactate_draws_48h"))
  library_all <- c("SL.mean", "SL.glm", "SL.earth", "SL.ranger")
  d <- read.csv(file)
  planned <- d$has_plan == 1
  moved <- d
  moved[levers] <- d[paste0(levers, "_plan")]
  # Cross-fitted plug-in: in each fold, the learner with the best cross-validated risk predicts both risks
  plug_in <- function(learners, covariates) {
    set.seed(1)
    fold <- sample(rep_len(1:5, nrow(d)))
    change <- numeric(nrow(d))
    for (k in 1:5) {
      test <- fold == k
      fit <- suppressWarnings(SuperLearner(d$hapri[!test], d[!test, covariates], rbind(moved, d)[rep(test, 2), covariates],
                                           family = binomial(), SL.library = learners, cvControl = list(V = 5)))
      risk <- fit$library.predict[, which.min(fit$cvRisk)]
      change[test] <- risk[seq_len(sum(test))] - risk[-seq_len(sum(test))]
    }
    mean(change[planned])
  }
  tmle_forest <- function(baseline) {
    set.seed(1)
    fit <- suppressWarnings(lmtp_tmle(
      d, trt = list(levers), outcome = "hapri", baseline = baseline, shifted = moved, mtp = TRUE,
      outcome_type = "binomial", folds = 5, learners_outcome = "SL.forest", learners_trt = library_all,
      control = lmtp_control(.learners_outcome_folds = 5, .learners_trt_folds = 5)
    ))
    (fit$estimate@x - mean(d$hapri)) / mean(planned)
  }
  rows <- lapply(names(adjust), function(set) {
    data.frame(file = basename(file), adjust = set, truth = mean((d$true_after - d$true_before)[planned]),
               plugin_library = plug_in(library_all, c(adjust[[set]], levers)),
               plugin_forest = plug_in("SL.forest", c(adjust[[set]], levers)),
               tmle_forest = tmle_forest(adjust[[set]]))
  })
  do.call(rbind, rows)
}

if (length(files) == 1L) {
  out <- score_one(files)
} else {
  cl <- makeCluster(min(length(files), max(1L, detectCores() - 2L)))
  out <- do.call(rbind, parLapplyLB(cl, files, score_one))
  stopCluster(cl)
}
write.csv(out, args[[2]], row.names = FALSE)
print(out, digits = 3)
