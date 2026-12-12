\name{capre-package}
\alias{capre-package}
\alias{capre}
\docType{package}
\title{Causal Price-Elastic Recourse with Graph Gating}
\description{
Search for counterfactual actions that bring a predicted risk below a target
at the lowest operational cost. The search respects a causal graph, so it
acts on features that lie upstream of the outcome and leaves out recording
measures that only track it. Each returned option reports its cost, its risk
after propagation through structural equations, the disagreement among
learners and the local training support.
}
\details{
A typical analysis has five steps.
\enumerate{
  \item \strong{Declare the causal structure.} Use
  \code{\link{capre_dag_from_dagitty}} for a full graph,
  \code{\link{capre_dag_from_tiers}} for partial knowledge such as a list of
  downstream recording sinks, or \code{\link{capre_dag_spec}} for an edge
  table. Query the graph with \code{\link{capre_ancestors}},
  \code{\link{capre_non_ancestors}} and
  \code{\link{capre_confounded_ancestors}}.
  \item \strong{Price the levers.} Use \code{\link{capre_lever_spec}} and
  \code{\link{capre_price_table}} to state which features can change, what
  each direction costs and which levers share a setup cost.
  \code{\link{capre_total_cost}} prices a bundle and
  \code{\link{capre_elastic_warp}} expresses variable effort as a squared
  distance.
  \item \strong{Fit the structural equations.} \code{\link{capre_fit_scm}}
  fits one additive equation per observed feature given its parents.
  \code{\link{capre_intervene}} propagates an action to its descendants and
  \code{\link{capre_causal_shap_local}} attributes risk to candidate levers.
  \item \strong{Fit a risk model.} Supply any function that returns event
  probabilities by row, or use \code{\link{capre_superlearner}} to stack four
  learners by cross-validated log loss. \code{\link{capre_as_predictor}}
  adapts a fitted ensemble, and \code{\link{capre_overlap_ess}} measures how
  many training rows support a query.
  \item \strong{Search for recourse.} \code{\link{capre_explain}} evaluates
  single actions and bundles under a risk threshold and a cost budget. Its
  five modes cover an unpriced search, a priced search on the full
  prediction surface, two priced ancestor-gated searches and an unpriced
  search that keeps the graph. \code{\link{capre_to_json}} serializes the
  result.
}

Only step 4 and the training data are required. The graph, the price table
and the structural equations are optional, and \code{capre_explain} chooses
its mode from the ones supplied.

\code{\link{capre_credit_demo_data}} simulates a consumer and small-business
credit underwriting cohort with a graph and a price table for trying these
steps (\code{\link{capre_icu_demo_data}} provides an analogous intensive care
cohort).

Two vignettes give worked analyses. See
\code{vignette("capre-getting-started", package = "capre")} for graph gating,
pricing and propagation, and
\code{vignette("capre-superlearner-model-dependence", package = "capre")}
for model disagreement and overlap. Run \code{help(package = "capre")} for
the full index of help pages.
}
\section{Acknowledgments}{
We thank Dr. Imran Sarmad for suggesting that we test each recommended
action across a small set of rival causal graphs supplied by domain experts.
The check in \code{\link{capre_graph_sensitivity}} keeps causal identification
separate from statistical estimation and involves no causal discovery.
}
\author{
Andrew Wilson \email{wilson.stats@gmail.com}
}
\references{
Karimi, A.-H., Schoelkopf, B. and Valera, I. (2021). Algorithmic recourse:
from counterfactual explanations to interventions. In \emph{Proceedings of
the 2021 ACM Conference on Fairness, Accountability, and Transparency},
353--362. \doi{10.1145/3442188.3445899}.

King, G. and Zeng, L. (2006). The dangers of extreme counterfactuals.
\emph{Political Analysis}, 14, 131--159. \doi{10.1093/pan/mpj004}.

Mothilal, R. K., Sharma, A. and Tan, C. (2020). Explaining machine learning
classifiers through diverse counterfactual explanations. In \emph{Proceedings
of the 2020 Conference on Fairness, Accountability, and Transparency},
607--617. \doi{10.1145/3351095.3372850}.

Pearl, J. (1995). Causal diagrams for empirical research. \emph{Biometrika},
82, 669--688. \doi{10.1093/biomet/82.4.669}.

Textor, J., van der Zander, B., Gilthorpe, M. S., Liskiewicz, M. and Ellison,
G. T. H. (2016). Robust causal inference using directed acyclic graphs: the R
package 'dagitty'. \emph{International Journal of Epidemiology}, 45,
1887--1894. \doi{10.1093/ije/dyw341}.

van der Laan, M. J., Polley, E. C. and Hubbard, A. E. (2007). Super learner.
\emph{Statistical Applications in Genetics and Molecular Biology}, 6(1),
Article 25. \doi{10.2202/1544-6115.1309}.
}
\seealso{
\code{\link{capre_dag_spec}}, \code{\link{capre_price_table}},
\code{\link{capre_fit_scm}}, \code{\link{capre_superlearner}},
\code{\link{capre_explain}}, \code{\link{capre_graph_sensitivity}},
\code{\link{capre_credit_demo_data}},
\code{\link{capre_icu_demo_data}}
}
\examples{
d <- capre_credit_demo_data()
train <- d$df[seq_len(1500), ]
fit_risk <- function(columns) {
  model <- glm(reformulate(columns, d$outcome), data = train,
               family = binomial())
  function(newdata) as.numeric(predict(model, newdata, type = "response"))
}
ancestor_risk <- fit_risk(d$ancestor_columns)
test <- d$df[1501:2000, ]
query <- test[which(ancestor_risk(test) > 0.18)[1], d$feature_columns, drop = FALSE]

# Recording measures that the graph excludes from the search
capre_non_ancestors(d$dag, d$outcome)

res <- capre_explain(
  query_row = query, predict_fn = fit_risk(d$feature_columns),
  train_df = train, feature_columns = d$feature_columns,
  outcome = d$outcome, price_table = d$price_table, dag = d$dag,
  causal_predict_fn = ancestor_risk,
  mode = "causal_priced", threshold = 0.10, budget = 5.0
)
res$risk_before
if (length(res$options) > 0L) res$options[[1]][c("actions", "risk_after", "total_cost")]
}
\keyword{package}
