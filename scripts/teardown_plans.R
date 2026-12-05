# Plans shown on docs/teardown.html for each combination of optional inputs.
# Run from the repo root after any change to the credit generator or to capre_explain():
#   Rscript scripts/teardown_plans.R
# Paste the printed JSON into the data-plans attribute in docs/teardown.html.
# Key = graph, learners, price table (1 = supplied). Applicant 1739 of the default credit cohort.
library(capre)

d <- capre_credit_demo_data()
past_applicants <- d$df[1:1500, ]
inputs <- d$feature_columns
applicant <- d$df[1739, inputs]

fit <- stats::glm(stats::reformulate(inputs, "loan_default"), data = past_applicants, family = stats::binomial())
model <- function(df) as.numeric(stats::predict(fit, newdata = df, type = "response"))
ensemble <- capre_superlearner(past_applicants, inputs, "loan_default", cv_folds = 5, seed = 42)
graph <- capre_dag_from_tiers(
  "loan_default",
  sinks = c("hard_inquiries_12m", "overdraft_alerts_12m"),
  baseline = "credit_history_years",
  levers = c("auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"),
  mediators = c("revolving_util_pct", "cushion_months")
)
prices <- d$price_table

short <- c(auto_paydown_usd = "paydown", savings_transfer_usd = "savings", extra_work_hours = "work hours",
           credit_history_years = "history", revolving_util_pct = "utilization", cushion_months = "cushion",
           hard_inquiries_12m = "inquiries", overdraft_alerts_12m = "alerts")

out <- character(0)
for (g in 0:1) for (l in 0:1) for (p in 0:1) {
  args <- list(applicant, predict_fn = if (l) ensemble else model, train_df = past_applicants,
               feature_columns = inputs, outcome = "loan_default", threshold = 0.10)
  if (g) args$dag <- graph
  if (l) { args$lambda_md <- 1; args$min_overlap_ess <- 30 }
  if (p) { args$price_table <- prices; args$budget <- 4.5 }
  r <- suppressMessages(do.call(capre_explain, args))
  plans <- vapply(r$options, function(o) paste(short[names(o$actions)], collapse = " + "), character(1))
  out <- c(out, sprintf('"%d%d%d": {"mode": "%s", "plans": "%s"}', g, l, p, r$mode, paste(plans, collapse = " | ")))
}
cat("{", paste(out, collapse = ", "), "}\n", sep = "")
