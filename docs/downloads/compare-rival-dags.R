# Compare rival DAGs with the development version of capre from GitHub.
# To install with remotes, run this line once in a fresh R session.
# remotes::install_github("andystats/capre", subdir = "r")
#
# Run this whole file in R. The credit data are synthetic.
library(capre)

# Hold out the applicant used in the R teardown.
d <- capre_credit_demo_data(n = 2000, seed = 42)
train <- d$df[1:1500, ]
applicant <- d$df[1739, d$feature_columns]

# Keep every node, including hidden distress. Remove just the direct
# hours-to-reserves arrow. Hours can still affect reserves via card use.
original <- d$dag
keep <- with(original$edges,
             !(from == "extra_work_hours" & to == "cushion_months"))
rival <- capre_dag_spec(original$edges[keep, ],
                        nodes = original$nodes,
                        latent_nodes = original$latent_nodes)

# Supply alternate plans as target values. Test each plan on its own.
plans <- list(
  shift    = c(extra_work_hours = applicant$extra_work_hours + 5),
  payment  = c(auto_paydown_usd = applicant$auto_paydown_usd + 75),
  transfer = c(savings_transfer_usd = applicant$savings_transfer_usd + 100)
)

# The training data include the binary outcome. CAPRE can fit the score
# model on the observed causes shared by the two graphs.
audit <- capre_graph_sensitivity(
  query_row = applicant, options = plans,
  graphs = list(A = original, B = rival),
  train_df = train, feature_columns = d$feature_columns,
  outcome = d$outcome, price_table = d$price_table,
  threshold = 0.10, min_overlap_ess = 30
)

by_graph <- as.data.frame(audit)
by_plan <- as.data.frame(audit, summary = TRUE)
print(by_graph[, c("actions", "graph", "risk_before", "risk_after",
                   "overlap_ess", "passes")])
print(by_graph[, c("actions", "graph", "non_ancestor_actions",
                   "confounded_actions", "confounded_mediators")])
print(by_plan[, c("actions", "n_passing", "n_graphs", "all_graphs_pass",
                  "n_unconfounded_actions", "n_unconfounded_pathways")])

# Follow the change in the two balances for each plan and graph.
for (i in seq_along(plans)) {
  cat("\n", names(plans)[i], "\n")
  print(do.call(rbind, lapply(audit$options[[i]]$evaluations, function(ev) {
    unlist(ev$propagated_state[c("revolving_util_pct", "cushion_months")])
  })))
}
