\name{capre_superlearner}
\alias{capre_superlearner}
\alias{capre_predict_superlearner}
\alias{predict.capre_superlearner}
\alias{print.capre_superlearner}
\alias{capre_as_predictor}
\alias{capre_overlap_ess}
\title{Stack binary risk learners and measure disagreement and local overlap}
\description{
Estimate a convex mixture of four prediction rules by cross-validated binary
log loss. Measure the spread of their risk predictions and the effective
number of training rows supporting a query.
}
\usage{
capre_superlearner(df, feature_columns, outcome, cv_folds = 5, seed = 42)

capre_predict_superlearner(sl, newdata)

\method{predict}{capre_superlearner}(object, newdata, ...)

\method{print}{capre_superlearner}(x, ...)

capre_as_predictor(obj)

capre_overlap_ess(train_df, columns, query_df, ridge = 0.01,
  bandwidth_scale = 1.0)
}
\arguments{
  \item{df, train_df}{Training data frame of numeric or logical features.}
  \item{feature_columns, columns}{Character vector of distinct feature names.
  The outcome must be excluded from \code{feature_columns}.}
  \item{outcome}{Name of a complete binary response, coded zero or one, with
  at least two observations of each class.}
  \item{cv_folds}{Integer number of stratified folds, between two and the
  number of training rows.}
  \item{seed}{Integer seed for allocating rows to folds, or \code{NULL} to
  advance the active random number stream.}
  \item{sl, object, x}{A fitted \code{capre_superlearner} object.}
  \item{...}{Ignored.}
  \item{newdata, query_df}{Data frame with one row per query and all selected
  feature columns. Other columns are ignored.}
  \item{obj}{A risk function, a \code{capre_superlearner}, or a fitted object
  from the optional \pkg{SuperLearner} package with its learner fits saved.}
  \item{ridge}{Nonnegative value added to each diagonal element of the
  sample covariance in the original measurement units. Use a positive value
  for rank-deficient designs.}
  \item{bandwidth_scale}{Positive Gaussian bandwidth in Mahalanobis distance
  units. Larger values give more distant rows greater weight.}
}
\details{
The library consists of a main-effects binomial generalized linear model,
a ridge logistic regression with all pairwise products, an additive binomial
model with three natural cubic spline basis columns per continuous feature,
and a local smoother on empirical quartile bins. For the smoother, a training
row at squared bin distance \eqn{d^2} receives weight \eqn{\exp(-d^2/2)}.
One additional observation at the training event rate stabilizes the average.
Spline terms use a linear term for features with fewer than five distinct
values. Separated or nonconvergent unpenalized fits use a small ridge penalty.

Each fold learns its medians, scales, knots, cut points and coefficients from
its training portion. Probabilities are bounded away from zero and one.
Nonnegative weights summing to one minimize binary log loss on the held-out
probabilities. The learners are then refitted on all training rows. A risk at
or above the reported Youden cutoff predicts an event. Ties for the maximum
of sensitivity plus specificity minus one use the highest observed cutoff.

At query \eqn{x}, let \eqn{p_k} be learner \eqn{k}'s probability and
\eqn{p=\sum_k w_k p_k} the ensemble probability. Using floored dispersion
weights \eqn{\tilde{w}_k = 0.5 w_k + 0.5/K} and center
\eqn{\tilde{p}=\sum_k \tilde{w}_k p_k}, the disagreement is
\eqn{\sqrt{\sum_k \tilde{w}_k(p_k-\tilde{p})^2}}, ensuring non-zero spread
when learners diverge even at a simplex vertex.

For overlap, let \eqn{S} be the regularized sample covariance. Training row
\eqn{x_i} has kernel weight
\eqn{a_i=\exp(-(x_i-x)^T S^{-1}(x_i-x)/(2h^2))}, with bandwidth \eqn{h}.
The Kish effective sample size is \eqn{(\sum_i a_i)^2/\sum_i a_i^2}.
Incomplete training rows are omitted from this calculation. A query with a
missing coordinate receives \code{NA}.
}
\value{
\code{capre_superlearner} returns a list of class \code{capre_superlearner}
with final \code{learners}, \code{feature_columns}, \code{outcome}, simplex
\code{weights}, row-level \code{fold_id}, an \eqn{n} by four
\code{oof_predictions} matrix, stacked \code{oof_risk}, \code{oof_log_loss}
and \code{oof_youden_threshold}.

\code{capre_predict_superlearner} returns numeric vectors \code{mean_risk},
\code{model_disagreement}, \code{min_risk} and \code{max_risk}, and a
\code{per_learner} matrix with rows for queries and columns for learners.
The extremes span all four learners, including any with zero weight.
The \code{predict} method returns the \code{mean_risk} vector alone. The
\code{print} method shows the learner weights, the out-of-fold log loss and
the Youden cutoff, and returns its argument invisibly.
\code{capre_as_predictor} returns a function of one data frame that supplies
a risk per row. \code{capre_overlap_ess} returns one numeric effective sample
size per query in input order.
}
\references{
King, G. and Zeng, L. (2006). The dangers of extreme counterfactuals.
\emph{Political Analysis}, 14, 131--159. \doi{10.1093/pan/mpj004}.

Kish, L. (1965). \emph{Survey Sampling}. John Wiley & Sons, New York.

van der Laan, M. J., Polley, E. C. and Hubbard, A. E. (2007). Super learner.
\emph{Statistical Applications in Genetics and Molecular Biology}, 6(1),
Article 25. \doi{10.2202/1544-6115.1309}.
}
\examples{
d <- capre_icu_demo_data(64)
cols <- c("bmi", "tissue_tolerance")
sl <- capre_superlearner(d$df, cols, d$outcome, cv_folds = 2)
patient <- d$df[1:2, ]
capre_predict_superlearner(sl, patient)$model_disagreement
predict(sl, patient)
capre_as_predictor(sl)(patient)
capre_overlap_ess(d$df, cols, patient)
}
\seealso{\code{\link{capre_explain}}}
