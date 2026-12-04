\name{capre_pricing}
\alias{capre_lever_spec}
\alias{capre_price_table}
\alias{capre_total_cost}
\alias{capre_elastic_warp}
\alias{print.capre_lever_spec}
\alias{print.capre_price_table}
\alias{as.data.frame.capre_price_table}
\title{Price an action bundle and express variable effort in warped coordinates}
\description{
Specify which features can change, the cost of each direction and how levers
share setup costs. The warp expresses each variable cost as a squared distance.
}
\usage{
capre_lever_spec(feature, modifiable = TRUE, setup_cost = 0,
  cost_up = 1, cost_down = 1, convexity = 1, bounds = c(-Inf, Inf),
  step = NULL, domain = "general", rationale = "")

capre_price_table(lever_list, domain_setup_costs = list())

capre_total_cost(price_table, factual, actions, scale_by = NULL)

capre_elastic_warp(price_table, factual, candidate, scale_by = NULL,
  allowed_features = NULL)

\method{print}{capre_lever_spec}(x, ...)

\method{print}{capre_price_table}(x, ...)

\method{as.data.frame}{capre_price_table}(x, row.names = NULL, optional = FALSE, ...)
}
\arguments{
  \item{feature}{Name of one numeric feature.}
  \item{modifiable}{Logical. Can the search directly change this feature?}
  \item{setup_cost}{Nonnegative charge for activating a lever.}
  \item{cost_up, cost_down}{Nonnegative costs for increasing or decreasing a
  feature by one scale unit. Use \code{Inf} to prohibit a direction.}
  \item{convexity}{Positive power applied to the absolute scaled change.}
  \item{bounds}{Numeric lower and upper limits on the action target.}
  \item{step}{Optional positive grid spacing for the recourse search.}
  \item{domain}{Name of the operational domain for the lever.}
  \item{rationale}{Optional description of the pricing assumption.}
  \item{lever_list}{List of lever specifications, one per feature.}
  \item{domain_setup_costs}{Named numeric vector or list of nonnegative charges.
  Each named domain pays once per bundle in place of its individual setup costs.}
  \item{price_table}{A \code{capre_price_table} object.}
  \item{factual}{Named numeric vector, list or one-row data frame of finite initial values.}
  \item{actions, candidate}{Named targets on the original feature scales.
  The warp treats omitted targets as unchanged.}
  \item{scale_by}{Optional named positive scale units. The default is one
  original feature unit.}
  \item{allowed_features}{Optional character vector of coordinates to include.
  The warp projects other coordinates to zero.}
  \item{x}{A \code{capre_lever_spec} or \code{capre_price_table} object.}
  \item{row.names, optional, ...}{Passed to \code{data.frame} or ignored by \code{print}.}
}
\details{
For signed change \eqn{\delta} in scale units, directional price \eqn{p}
and exponent \eqn{a}, the signed coordinate is
\eqn{\mathrm{sign}(\delta)\sqrt{p|\delta|^a}}.
Its square is the variable cost. Adding the applicable setup charges to the
sum of squared coordinates recovers the total price of a feasible bundle.
}
\value{
\code{capre_lever_spec} returns a named list of class \code{capre_lever_spec}
containing \code{feature}, \code{modifiable}, \code{setup_cost}, \code{cost_up},
\code{cost_down}, \code{convexity}, \code{bounds}, \code{step}, \code{domain}
and \code{rationale}. \code{capre_price_table} returns a named list of class
\code{capre_price_table} with a \code{domain_setup_costs} attribute.
\code{capre_total_cost} returns one numeric cost, with \code{Inf} for an
infeasible change. \code{capre_elastic_warp} returns a named numeric vector of
signed coordinates (one per factual feature), with signed infinity for an
infeasible included change.
}
\examples{
prices <- capre_price_table(list(
  capre_lever_spec("mobility", domain = "care", cost_up = 0.7),
  capre_lever_spec("turning", domain = "care", cost_up = 0.4)
), domain_setup_costs = c(care = 0.45))
patient <- c(mobility = 1, turning = 60)
target <- c(mobility = 2, turning = 80)
units <- c(mobility = 1, turning = 10)
z <- capre_elastic_warp(prices, patient, target, units)
tot <- capre_total_cost(prices, patient, target, units)
stopifnot(isTRUE(all.equal(0.45 + sum(z^2), tot)))
}
\seealso{\code{\link{capre_explain}}}
