\name{capre_explain}
\alias{capre_explain}
\alias{capre_to_json}
\alias{print.capre_recourse_result}
\title{Search for priced recourse under risk and overlap constraints}
\description{
Evaluate individual actions and bundles on a finite grid. Compare operational
cost, risk reduction, disagreement among models and local training support.
}
\usage{
capre_explain(query_row, predict_fn, train_df, feature_columns, outcome,
  price_table = NULL, dag = NULL, scm = NULL, causal_predict_fn = NULL,
  threshold = 0.5, budget = 6.0,
  mode = c("auto", "causal_priced", "causal_unpriced",
           "flat_locked_priced", "flat_priced", "flat_unpriced"),
  total_cfs = 3L, max_bundle_size = 2L, max_anchor_levers = 8L,
  seed = 12345L, dispersion_fn = NULL, causal_dispersion_fn = NULL,
  lambda_md = 0, min_overlap_ess = 0, rival_dags = NULL,
  require_all_graphs = FALSE)

capre_to_json(result)

\method{print}{capre_recourse_result}(x, ...)
}
\arguments{
  \item{query_row}{Named numeric values, a list or one-row data frame with
  the factual features. Missing values use training medians.}
  \item{predict_fn}{Function returning event probabilities by row, or a fit
  supported by \code{\link{capre_as_predictor}}.}
  \item{train_df}{Training data frame for action grids, scale units, local
  support, and structural equations when needed.}
  \item{feature_columns}{Character vector of numeric feature names. Ancestor-gated
  modes evaluate overlap over observed outcome ancestors within
  \code{feature_columns}; flat modes evaluate overlap over all supplied columns.}
  \item{outcome}{Name of the graph outcome.}
  \item{price_table}{Optional \code{\link{capre_price_table}} object. Without
  one the search is unpriced: cost is absolute change in training standard
  deviations and no budget applies.}
  \item{dag}{Optional \code{\link{capre_dag_spec}} object, required for the
  ancestor-gated modes. A partial graph from
  \code{\link{capre_dag_from_tiers}} is enough.}
  \item{scm}{Optional fitted structural equations. Causal propagation uses
  a linear ridge fit on \code{train_df} by default.}
  \item{causal_predict_fn}{Optional predictor for either ancestor-gated mode,
  typically fitted on observed ancestors.}
  \item{threshold}{Maximum accepted risk including the disagreement penalty.}
  \item{budget}{Maximum permitted cost in priced modes. Ignored in unpriced
  modes.}
  \item{mode}{Search mode. The default \code{"auto"} chooses from what was
  supplied. See Details.}
  \item{total_cfs}{Maximum number of distinct options to return.}
  \item{max_bundle_size}{Maximum number of direct actions searched together.}
  \item{max_anchor_levers}{Maximum number of ranked levers used to form bundles.}
  \item{seed}{Integer seed for local Shapley attribution, or \code{NULL} to
  advance the active random number stream.}
  \item{dispersion_fn}{Optional function of a data frame returning nonnegative
  risk-scale dispersions, one per row or a common scalar.}
  \item{causal_dispersion_fn}{Optional dispersion function for either
  ancestor-gated mode. It takes precedence in those modes.}
  \item{lambda_md}{Nonnegative multiplier on model disagreement.}
  \item{min_overlap_ess}{Minimum permitted kernel effective sample size.}
  \item{rival_dags}{Optional named list of competing
  \code{\link{capre_dag_spec}} objects used to attach a cross-graph
  sensitivity audit (\code{graph_sensitivity}) to the result.}
  \item{require_all_graphs}{\code{TRUE} or \code{FALSE}. When \code{TRUE}
  (requiring \code{rival_dags}), candidate search and bundle pruning retain
  only plans that pass the identifiability gate, buffered risk cutoff and
  overlap floor across every supplied graph.}
  \item{result, x}{A result from \code{capre_explain}.}
  \item{...}{Ignored by \code{print}.}
}
\details{
Only a predictor and training data are required. With \code{mode = "auto"}
the search follows the inputs: a graph and a price table give
\code{"causal_priced"}, a graph alone gives \code{"causal_unpriced"}, a price
table alone gives \code{"flat_priced"}, and neither gives
\code{"flat_unpriced"}. A message names the mode whenever it is not
\code{"causal_priced"}. Naming a mode yourself turns the message off.

\code{"flat_unpriced"} searches feature changes using absolute distances in
training standard deviations and ignores locks, directional prices and the
budget. \code{"flat_priced"} enforces lever locks, prices and the budget.
\code{"flat_locked_priced"} also restricts direct action to observed outcome
ancestors. \code{"causal_priced"} adds residual-preserving propagation and
uses local causal Shapley contributions to prioritize levers.
\code{"causal_unpriced"} keeps the graph and the propagation and drops the
prices. Because no price table says which causes are levers, it acts on the
upstream causes: observed ancestors of the outcome that have no observed
cause of their own among \code{feature_columns}. Downstream causes move
through the structural equations. All gated modes score with
\code{causal_predict_fn} when supplied.

In priced modes only inputs listed as modifiable in \code{price_table} can
move. A warning is given when no input can move.

A native ensemble supplies its weighted dispersion automatically. An explicit
dispersion function for the selected predictor overrides that value. In gated
modes a supplied causal ensemble takes priority over the general
\code{dispersion_fn}. The general function serves as a fallback for a plain
causal predictor. A predictor without a dispersion source uses zero.

For post-action risk \eqn{r} and disagreement \eqn{d}, a candidate must have
\eqn{r+\lambda_{md}d} at or below the threshold, reduce mean risk from the
factual state and meet the overlap floor. The search uses
\code{\link{capre_overlap_ess}} with its default covariance ridge and bandwidth.
It checks these conditions again when pruning bundles. The grid and bundle
limits make the search approximate.
}
\value{
\code{capre_explain} returns a list of class \code{capre_recourse_result} with
elements:
\describe{
  \item{\code{mode}}{Character name of the evaluated solver mode.}
  \item{\code{threshold}}{Numeric target risk threshold.}
  \item{\code{budget}}{Numeric shift budget, or \code{NULL} in
  \code{"flat_unpriced"}.}
  \item{\code{risk_before}}{Baseline predicted probability at \code{query_row}.}
  \item{\code{model_disagreement_before}}{Baseline inter-learner spread.}
  \item{\code{overlap_ess_before}}{Baseline kernel effective sample size.}
  \item{\code{lambda_md}}{Applied disagreement multiplier.}
  \item{\code{min_overlap_ess}}{Applied minimum kernel effective sample size.}
  \item{\code{already_below_threshold}}{Logical; \code{TRUE} when the factual
  state already satisfies both the adjusted risk bound and overlap floor.}
  \item{\code{admissible_levers}}{Character vector of levers with at least one
  budget-feasible grid step.}
  \item{\code{rejected_non_ancestors}}{Character vector of excluded
  non-ancestor features in gated modes.}
  \item{\code{confounded_ancestors}}{Character vector of observed outcome
  ancestors whose effect on the outcome cannot be identified by adjusting for
  observed nodes, from \code{\link{capre_confounded_ancestors}}.}
  \item{\code{causal_shap_attributions}}{Named list of local interventional
  Causal Shapley attributions.}
  \item{\code{options}}{List of candidate counterfactual bundles (possibly
  empty), where each element is a named list containing \code{actions},
  \code{propagated_state}, \code{risk_before}, \code{risk_after},
  \code{total_cost}, \code{domains}, \code{model_disagreement},
  \code{overlap_ess}, \code{icer} (cost divided by predicted risk reduction)
  and \code{descent_curve} (interpolated risks along the segment from factual
  to final state).}
  \item{\code{graph_sensitivity}}{Present when \code{rival_dags} is supplied:
  a \code{\link{capre_graph_sensitivity}} audit across the primary and rival
  graphs.}
}
\code{capre_to_json} returns a length-one character JSON representation of
\code{result}. The \code{print} method shows the mode, the risk before and
one line per option with its cost, risk and actions. It returns its argument
invisibly. Use \code{str} or \code{unclass} to see every element.
}
\examples{
train <- data.frame(x = seq(0, 1, length.out = 30))
prices <- capre_price_table(list(capre_lever_spec("x", cost_up = 0.5)))
risk <- function(d) 0.8 - 0.6 * d$x
res <- capre_explain(c(x = 0), risk, train, "x", "injury", prices,
                     mode = "flat_priced", threshold = 0.45,
                     dispersion_fn = function(d) 0.02, lambda_md = 1,
                     min_overlap_ess = 4)
res$options[[1]]$icer
invisible(capre_to_json(res))
}
\seealso{\code{\link{capre_fit_scm}}, \code{\link{capre_superlearner}},
\code{\link{capre_elastic_warp}}, \code{\link{capre_graph_sensitivity}}}
