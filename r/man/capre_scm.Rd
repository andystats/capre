\name{capre_scm}
\alias{capre_fit_scm}
\alias{print.capre_scm}
\alias{capre_predict_node}
\alias{capre_intervene}
\alias{capre_causal_shap_local}
\title{Fit structural equations, propagate interventions and attribute risk}
\description{
Fit an additive equation for each observed feature given its observed parents.
Abduct the factual residuals, set intervention targets, then predict the
affected descendants in topological order.
}
\usage{
capre_fit_scm(dag, df, outcome, ridge_lambda = 1e-3,
  method = c("ridge", "spline"))

\method{print}{capre_scm}(x, ...)

capre_predict_node(scm, col, state_list)

capre_intervene(scm, factual, actions, clip_to_observed = TRUE,
  ancestors_only = TRUE)

capre_causal_shap_local(scm, factual, predict_fn, background_df,
  model_columns, n_orders = 20L, seed = 12345L)
}
\arguments{
  \item{dag}{A \code{\link{capre_dag_spec}} object.}
  \item{df}{Training data frame with numeric or logical feature columns.}
  \item{outcome}{Outcome node. Its risk is scored separately.}
  \item{ridge_lambda}{Nonnegative ridge penalty on centered design columns.
  The intercept is free. Zero fits least squares.}
  \item{method}{Use linear parent terms (\code{"ridge"}) or additive natural
  cubic spline terms (\code{"spline"}).}
  \item{scm, x}{A fitted \code{capre_scm} object.}
  \item{...}{Ignored by \code{print}.}
  \item{col}{One observed feature in the fitted equations.}
  \item{state_list}{Named values of the parents, or a data frame of states.}
  \item{factual}{Named numeric vector, list or one-row data frame describing
  one observation. Missing modeled features use their fitted means.}
  \item{actions}{Named numeric targets on the original feature scales.}
  \item{clip_to_observed}{\code{TRUE} or \code{FALSE}. Clip propagated descendants to their
  training ranges after adding their residuals.}
  \item{ancestors_only}{\code{TRUE} or \code{FALSE}. Restrict propagation to outcome ancestors.
  Explicit action targets still take their assigned values.}
  \item{predict_fn}{Function returning a numeric risk per row, or an object
  supported by \code{\link{capre_as_predictor}}.}
  \item{background_df}{Reference rows for the attribution calculation.}
  \item{model_columns}{Character vector of features supplied to the predictor.}
  \item{n_orders}{Number of sampled orders consistent with graph ancestry.}
  \item{seed}{Integer seed for background sampling and path order, or
  \code{NULL} to advance the active random number stream.}
}
\details{
For a node with fitted mean function \eqn{g}, factual value \eqn{x} and
parents \eqn{p}, the abducted residual is \eqn{e=x-g(p)}. The propagated value
before clipping is \eqn{g(p^*)+e} at the intervened parent values \eqn{p^*}.
Both evaluations use the same fitted basis and boundary knots. Spline fits use
three basis columns for parents with at least five distinct training values.
Other parents enter linearly. Training equations use median imputation for
missing parent or response values, with zero for an entirely missing feature.

Attributions average changes in predicted risk when factual values enter an
interventional coalition. Orders respect ancestry and favor eligible nodes
with more descendants. The background uses up to 64 sampled rows.
}
\value{
\code{capre_fit_scm} returns a list of class \code{capre_scm} with elements
\code{dag}, \code{outcome}, \code{method}, \code{outcome_ancestors},
\code{feature_order}, \code{coefs} (per-node \code{intercept}, \code{beta} and
\code{spline_specs}), \code{parents}, \code{means} and \code{bounds}.
\code{capre_predict_node} returns a numeric vector of fitted conditional means
for each supplied state. \code{capre_intervene} returns a named list of numeric
feature values under the intervention. \code{capre_causal_shap_local} returns a
named numeric vector of risk contributions on the prediction scale;
non-ancestors receive contribution zero.
}
\examples{
g <- capre_dag_from_dagitty("dag { x -> m -> injury }")
x <- seq(-2, 2, length.out = 40)
df <- data.frame(x = x, m = x^2 + sin(x) / 10)
scm <- capre_fit_scm(g, df, "injury", method = "spline")
patient <- list(x = 0.2, m = 0.3)
capre_predict_node(scm, "m", patient)
capre_intervene(scm, patient, c(x = 1), clip_to_observed = FALSE)
capre_causal_shap_local(scm, patient, function(z) plogis(z$m),
                        df[1:8, ], c("x", "m"), n_orders = 2)
}
\seealso{\code{\link{capre_explain}}, \code{\link{capre_ancestors}}}
