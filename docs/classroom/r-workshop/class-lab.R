# Run Rscript class-lab.R [output-directory], or source this file to use the functions.
lab_dir <- local({
  paths <- unlist(lapply(sys.frames(), function(frame) frame$ofile))
  if (!length(paths)) paths <- sub("^--file=", "", grep("^--file=", commandArgs(), value = TRUE))
  dirname(normalizePath(tail(paths, 1L), mustWork = TRUE))
})
for (module in c("R/superlearner.R", "R/capre.R", "R/datasets.R", "R/plot.R", "design.R")) {
  source(file.path(lab_dir, module), local = TRUE)
}

fit_workshop <- function(cohort, seed = design$seed) {
  fit <- split_cohort(cohort)
  fit$full <- capre_superlearner(fit$train, features, "loan_default", cv_folds = 3, seed = seed)
  fit$ancestor <- capre_superlearner(fit$train, ancestors, "loan_default", cv_folds = 3, seed = seed)
  fit$scm <- capre_fit_scm(dag, fit$train, "loan_default")
  fit$scales <- vapply(fit$train[features], sd, numeric(1))
  fit
}

predict_cases <- function(fit, proxy_cost = 0.08, price_noise_sd = 0, lambda_md = 0.5, seed = design$seed) {
  stopifnot(is.finite(lambda_md), lambda_md >= 0)
  estimated <- workshop_prices(proxy_cost, price_noise_sd, seed)
  plans <- fixed <- list()
  for (i in seq_len(nrow(fit$cases))) {
    row <- fit$cases[i, ]
    for (mode in modes) {
      result <- capre_explain(row, fit$full, fit$train, features, "loan_default", estimated, dag, fit$scm,
                              causal_predict_fn = fit$ancestor, threshold = design$threshold,
                              budget = design$budget, mode = mode, total_cfs = 1L, max_bundle_size = 2L,
                              max_anchor_levers = 3L, lambda_md = lambda_md, seed = seed)
      below <- result$risk_before <= design$threshold
      opt <- if (!below && length(result$options)) result$options[[1L]] else NULL
      actions <- if (is.null(opt)) "{}" else as.character(jsonlite::toJSON(opt$actions, auto_unbox = TRUE, digits = NA))
      value <- function(name) if (is.null(opt)) NA_real_ else opt[[name]]
      status <- if (below) "already_below" else if (is.null(opt)) "no_option" else "flip"
      plans[[length(plans) + 1L]] <- data.frame(
        applicant_id = row$applicant_id, mode = mode, status = status, actions = actions,
        model_before = result$risk_before, model_after = value("risk_after"), search_cost = value("total_cost"),
        model_disagreement = value("model_disagreement"), overlap_ess = value("overlap_ess"))
    }
    actions <- fixed_actions(row)
    for (plan in names(actions)) {
      act <- actions[[plan]]
      if (plan == "proxy_cut") {
        state <- as.list(row[features])
        state[names(act)] <- act
        model <- fit$full
        predictor <- "all_eight"
      } else {
        state <- capre_intervene(fit$scm, row, act)
        model <- fit$ancestor
        predictor <- "six_ancestors"
      }
      scores <- capre_predict_superlearner(model, rbind(row[features], as.data.frame(state[features])))
      before <- scores$mean_risk[1]
      after <- scores$mean_risk[2]
      spread <- scores$model_disagreement[2]
      fixed[[length(fixed) + 1L]] <- data.frame(
        applicant_id = row$applicant_id, plan = plan, predictor = predictor, model_before = before,
        model_after = after, model_disagreement = spread,
        model_flip = before > design$threshold && after + lambda_md * spread <= design$threshold,
        estimated_cost = capre_total_cost(estimated, row, act, fit$scales))
    }
  }
  list(plans = do.call(rbind, plans), fixed = do.call(rbind, fixed))
}

audit_workshop <- function(fit, predictions, key) {
  stopifnot(!anyDuplicated(key$applicant_id), setequal(key$applicant_id, fit$cases$applicant_id))
  true_prices <- workshop_prices()
  plans <- predictions$plans
  fixed <- predictions$fixed
  check_recourse <- function(before, after, cost) {
    is.finite(after) & before > design$threshold & after <= design$threshold & cost <= design$budget
  }
  grades <- lapply(seq_len(nrow(plans)), function(i) {
    row <- fit$cases[match(plans$applicant_id[i], fit$cases$applicant_id), ]
    act <- jsonlite::fromJSON(plans$actions[i], simplifyVector = FALSE)
    before <- key$oracle_risk_factual[match(row$applicant_id, key$applicant_id)]
    cost <- if (length(act)) capre_total_cost(true_prices, row, act, fit$scales) else NA_real_
    after <- if (is.finite(cost)) oracle_after(row, act, before) else NA_real_
    data.frame(oracle_before = before, oracle_after = after, true_cost = cost,
               proxy_edit = any(names(act) %in% proxies), infeasible_edit = length(act) > 0 && !is.finite(cost),
               oracle_recourse = check_recourse(before, after, cost))
  })
  plans <- cbind(plans, do.call(rbind, grades))
  fixed <- cbind(fixed, key[match(fixed$applicant_id, key$applicant_id), setdiff(names(key), "applicant_id")])
  is_bundle <- fixed$plan == "budget_bundle"
  key_after <- ifelse(is_bundle, fixed$oracle_risk_budget_bundle, fixed$oracle_risk_proxy_cut)
  fixed$oracle_after <- vapply(seq_len(nrow(fixed)), function(i) {
    row <- fit$cases[match(fixed$applicant_id[i], fit$cases$applicant_id), ]
    oracle_after(row, fixed_actions(row)[[fixed$plan[i]]], fixed$oracle_risk_factual[i])
  }, numeric(1))
  stopifnot(isTRUE(all.equal(fixed$oracle_after, key_after)))
  fixed$true_cost <- vapply(seq_len(nrow(fixed)), function(i) {
    row <- fit$cases[match(fixed$applicant_id[i], fit$cases$applicant_id), ]
    capre_total_cost(true_prices, row, fixed_actions(row)[[fixed$plan[i]]], fit$scales)
  }, numeric(1))
  stopifnot(isTRUE(all.equal(fixed$true_cost[is_bundle], fixed$oracle_true_cost_budget_bundle[is_bundle])))
  fixed$oracle_recourse <- check_recourse(fixed$oracle_risk_factual, fixed$oracle_after, fixed$true_cost)
  summary <- do.call(rbind, lapply(modes, function(mode) {
    x <- plans[plans$mode == mode, ]
    data.frame(mode = mode, n_flagged = nrow(x), model_flips = sum(x$status == "flip"),
               already_below = sum(x$status == "already_below"), no_option = sum(x$status == "no_option"),
               proxy_plans = sum(x$proxy_edit), infeasible_plans = sum(x$infeasible_edit),
               oracle_recourse = sum(x$oracle_recourse), median_md = median(x$model_disagreement, na.rm = TRUE),
               median_ess = median(x$overlap_ess, na.rm = TRUE))
  }))
  list(summary = summary, plans = plans, fixed = fixed)
}

save_results <- function(result, output_dir) {
  dir.create(output_dir, showWarnings = FALSE, recursive = TRUE)
  for (name in c("summary", "plans", "fixed")) {
    file <- if (name == "fixed") "fixed-plans" else name
    write.csv(result[[name]], file.path(output_dir, paste0(file, ".csv")), row.names = FALSE, na = "")
  }
  tab <- result$summary
  grDevices::png(file.path(output_dir, "comparison.png"), width = 930, height = 490, res = 110)
  on.exit(grDevices::dev.off(), add = TRUE)
  layout(matrix(1:2, ncol = 1), heights = c(8, 1))
  par(mar = c(3.5, 9.5, 3, 1.5), las = 1, fg = "#193D42", col.axis = "#193D42")
  counts <- t(as.matrix(tab[rev(seq_len(nrow(tab))), c("model_flips", "oracle_recourse")]))
  cols <- c("#087E83", "#916138")
  positions <- barplot(counts, beside = TRUE, horiz = TRUE, names.arg = rev(tab$mode), col = cols,
                       border = NA, axes = FALSE, xlim = c(0, max(tab$n_flagged) + 0.35),
                       space = c(0.12, 0.65), main = "Classifier flips and budget-valid oracle recourse")
  text(as.vector(counts) + 0.07, as.vector(positions), labels = as.vector(counts), adj = 0, cex = 0.8)
  axis(1, at = 0:max(tab$n_flagged))
  mtext("Number of flagged applicants", 1, line = 2.1)
  par(mar = rep(0, 4))
  plot.new()
  legend("center", horiz = TRUE, bty = "n", fill = cols,
         legend = c("Classifier flip", "Oracle recourse within budget"), cex = 0.85)
  result$summary
}

run_class_lab <- function(output_dir = "output") {
  fit <- fit_workshop(read.csv(file.path(data_dir, "credit-underwriting-cohort.csv")))
  predictions <- predict_cases(fit)
  key <- read.csv(file.path(data_dir, "oracle-answer-key.csv"))
  save_results(audit_workshop(fit, predictions, key), output_dir)
}

if (sys.nframe() == 0L) {
  args <- commandArgs(trailingOnly = TRUE)
  print(run_class_lab(if (length(args)) args[[1]] else "output"), row.names = FALSE)
}
