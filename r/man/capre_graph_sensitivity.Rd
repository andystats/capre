\name{capre_graph_sensitivity}
\alias{capre_graph_sensitivity}
\alias{print.capre_graph_sensitivity}
\alias{as.data.frame.capre_graph_sensitivity}
\title{Audit recourse options across competing causal graphs}
\description{
Evaluate candidate recourse plans across a named list of domain-specified
competing causal graphs while keeping identification and estimation separate
within each graph.
}
\usage{
capre_graph_sensitivity(query_row, options, graphs, train_df,
  feature_columns, outcome, predict_fn = NULL,
  causal_predict_fn = NULL, price_table = NULL, primary_dag = NULL,
  threshold = NULL, lambda_md = NULL, min_overlap_ess = NULL,
  scm_method = c("ridge", "spline"),
  confounding_rule = c("adjustment", "latent_path"),
  graph_scms = NULL, graph_predictors = NULL,
  predictor_factory = NULL, dispersion_fn = NULL,
  causal_dispersion_fn = NULL)

\method{print}{capre_graph_sensitivity}(x, ...)

\method{as.data.frame}{capre_graph_sensitivity}(x, row.names = NULL,
  optional = FALSE, summary = FALSE, ...)
}
\arguments{
  \item{query_row}{Named numeric values, a list or one-row data frame with
  the factual features. Missing values use training medians.}
  \item{options}{A \code{capre_recourse_result} from
  \code{\link{capre_explain}}, a single named numeric action vector, an option
  list containing \code{actions}, or a list of option lists or action vectors.}
  \item{graphs}{Non-empty named list of \code{\link{capre_dag_spec}} objects
  representing competing causal assumptions.}
  \item{train_df}{Training data frame holding \code{feature_columns} and,
  when outcome models are refitted across distinct ancestor sets, the binary
  \code{outcome} column.}
  \item{feature_columns}{Character vector of numeric feature names.}
  \item{outcome}{Name of the outcome node present in every graph.}
  \item{predict_fn}{Optional predictor on \code{feature_columns}.}
  \item{causal_predict_fn}{Optional predictor fitted on the primary graph's
  observed ancestors.}
  \item{price_table}{Optional \code{\link{capre_price_table}} used to price
  raw action vectors.}
  \item{primary_dag}{Optional \code{\link{capre_dag_spec}} naming the graph on
  which \code{causal_predict_fn} was fitted.}
  \item{threshold}{Maximum accepted buffered risk. Defaults to
  \code{options$threshold} when \code{options} is a
  \code{capre_recourse_result}, and \code{0.5} otherwise.}
  \item{lambda_md}{Nonnegative multiplier on model disagreement. Inherits from
  \code{options$lambda_md} when \code{NULL}.}
  \item{min_overlap_ess}{Minimum required kernel effective sample size.
  Inherits from \code{options$min_overlap_ess} when \code{NULL}.}
  \item{scm_method}{Structural equation method (\code{"ridge"} or
  \code{"spline"}) used when fitting per-graph structural models.}
  \item{confounding_rule}{Rule passed to
  \code{\link{capre_confounded_ancestors}} (\code{"adjustment"} or
  \code{"latent_path"}).}
  \item{graph_scms}{Optional named list of pre-fitted \code{\link{capre_fit_scm}}
  objects keyed by graph name.}
  \item{graph_predictors}{Optional named list of predictors keyed by graph
  name.}
  \item{predictor_factory}{Optional function
  \code{function(train_df, anc_cols, outcome)} returning a predictor for each
  distinct observed ancestor set.}
  \item{dispersion_fn, causal_dispersion_fn}{Optional dispersion callbacks.}
  \item{x}{A \code{capre_graph_sensitivity} object.}
  \item{row.names, optional}{Passed to \code{data.frame}.}
  \item{summary}{\code{TRUE} or \code{FALSE}. Return one summary row per
  option instead of one row per option-by-graph pair.}
  \item{...}{Ignored by \code{print} and \code{as.data.frame}.}
}
\details{
Within each competing graph \eqn{G_k}, evaluation proceeds in two separate
layers:
\enumerate{
  \item \strong{Identifiability gate.} Checks whether every intervened feature
  in the plan is an observed ancestor of \code{outcome} under \eqn{G_k}
  (\code{all_actions_ancestors}), records any non-ancestor edits
  (\code{non_ancestor_actions}), and flags unadjustable intervened levers
  (\code{confounded_actions}) as well as propagated downstream mediators
  (\code{confounded_mediators}) using \code{\link{capre_confounded_ancestors}}.
  \item \strong{Estimation pass.} Propagates only the ancestor subset of the
  plan through \eqn{G_k}'s additive structural equations (so non-ancestors
  under \eqn{G_k} carry zero interventional effect), scores the resulting
  state on an outcome predictor matched to \eqn{G_k}'s observed ancestor set,
  and computes inter-learner disagreement and ancestor-space Mahalanobis Kish
  effective sample size via \code{\link{capre_overlap_ess}}.
}

When two competing graphs share the same observed ancestor set, they reuse
the same outcome predictor and overlap reference while propagating through
their own structural equations. When a competing graph changes the observed
ancestor set and no override is supplied in \code{graph_predictors} or
\code{predictor_factory}, the function refits a matched
\code{\link{capre_superlearner}} (if a \code{capre_superlearner} was supplied
and \code{outcome} is in \code{train_df}) or a standardized ridge-penalized
logistic model on that ancestor subset.
}
\value{
\code{capre_graph_sensitivity} returns a list of class
\code{capre_graph_sensitivity} with \code{graph_names}, \code{threshold},
\code{lambda_md}, \code{min_overlap_ess}, \code{confounding_rule} and
\code{options}. Each element of \code{options} summarizes one candidate plan
(\code{option_index}, \code{actions}, \code{total_cost}, \code{n_graphs},
\code{n_ancestor_valid}, \code{n_unconfounded_actions},
\code{n_unconfounded_pathways}, \code{n_passing}, \code{pass_rate},
\code{all_graphs_pass}, \code{min_risk_after}, \code{max_risk_after},
\code{max_buffered_risk}, \code{min_overlap_ess}) and carries per-graph
\code{evaluations}.

\code{as.data.frame} returns a tidy data frame with one row per option and
graph (or one summary row per option when \code{summary = TRUE}).
}
\note{
Dr. Imran Sarmad suggested checking whether each recommendation holds
across a small set of rival causal graphs supplied by domain experts.
CAPRE evaluates the supplied graphs without performing causal discovery.
}
\examples{
d <- capre_credit_demo_data(n = 300, seed = 42)
train <- d$df[1:240, ]
query <- d$df[241:300, ]
fit_anc <- glm(reformulate(d$ancestor_columns, d$outcome), data = train,
               family = binomial())
pred_anc <- function(nd) as.numeric(predict(fit_anc, newdata = nd,
                                            type = "response"))
flagged <- query[which(pred_anc(query) > 0.20)[1], d$feature_columns]

res <- capre_explain(
  flagged, predict_fn = pred_anc, causal_predict_fn = pred_anc,
  train_df = train, feature_columns = d$feature_columns,
  outcome = d$outcome, price_table = d$price_table, dag = d$dag,
  threshold = 0.12, budget = 5.0, mode = "causal_priced"
)

g_tiers <- capre_dag_from_tiers(
  d$outcome,
  sinks = c("hard_inquiries_12m", "overdraft_alerts_12m"),
  baseline = "credit_history_years",
  levers = c("auto_paydown_usd", "savings_transfer_usd", "extra_work_hours"),
  mediators = c("revolving_util_pct", "cushion_months")
)
g_sinks <- capre_dag_from_tiers(
  d$outcome,
  sinks = c("hard_inquiries_12m", "overdraft_alerts_12m"),
  features = d$feature_columns
)

sens <- capre_graph_sensitivity(
  flagged, res,
  graphs = list(full = d$dag, tiers = g_tiers, no_mediation = g_sinks),
  train_df = train, feature_columns = d$feature_columns,
  outcome = d$outcome, causal_predict_fn = pred_anc,
  price_table = d$price_table, primary_dag = d$dag
)
print(sens)
as.data.frame(sens, summary = TRUE)
}
\seealso{\code{\link{capre_explain}}, \code{\link{capre_dag_from_tiers}},
\code{\link{capre_confounded_ancestors}}}
