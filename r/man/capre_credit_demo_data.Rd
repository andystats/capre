\name{capre_credit_demo_data}
\alias{capre_credit_demo_data}
\title{Simulate a credit underwriting and loan-default recourse example}
\description{
Generate a synthetic consumer and small-business credit cohort with a
debt-paydown pathway, a liquid-reserve pathway and two recording counts that
depend on latent cash-flow fragility. Each row represents one simulated loan
application.
}
\usage{
capre_credit_demo_data(n = 2000, gamma_u = 1.0, seed = 42)
}
\arguments{
  \item{n}{Positive integer number of simulated loan applications.}
  \item{gamma_u}{Finite coefficient of latent cash-flow fragility in the
  outcome log odds. With a fixed seed, changing it preserves the feature
  values.}
  \item{seed}{Integer simulation seed, or \code{NULL} to advance the active
  random number stream.}
}
\details{
Automated monthly principal paydown (\code{auto_paydown_usd}, 0 to 600 USD) and
verified additional weekly work hours (\code{extra_work_hours}, 0 to 16 hours)
lower revolving card utilization (\code{revolving_util_pct}, 2 to 99 percent).
Automated monthly reserve transfers (\code{savings_transfer_usd}, 0 to 500 USD),
additional work hours and lower utilization raise the liquid emergency buffer
(\code{cushion_months}, 0 to 12 months). Credit-file age
(\code{credit_history_years}, 1 to 30 years), utilization, reserve months and
principal paydown enter 12-month default risk (\code{loan_default}). Latent
cash-flow fragility influences both underwriting mediators, default and the two
12-month recording counts (\code{hard_inquiries_12m} and
\code{overdraft_alerts_12m}), which are observed non-ancestors of default.

The price table permits increases in automated paydown, reserve transfers and
work hours. Automated paydown and reserve transfers share one household budget
restructuring setup charge of 0.45. Changing credit-file age is governed by
calendar time and priced above typical short-horizon budgets. Revolving
utilization and liquid reserve months are locked against direct edits because
applicants cannot overwrite underwriting ratios without changing upstream cash
flows. The inquiry and alert counts carry low prices in both directions.
}
\section{Generating model}{
The cohort is simulated from the structural equations below (matched to
\code{make_credit_default_demo()} in the Python \pkg{capre} package). No
borrower records are used. Because the generating equations are known, the true
counterfactual default probability under any action can be evaluated directly.

Latent cash-flow fragility \eqn{U} is standard normal and is excluded from the
returned data frame. Four exogenous features are drawn independently of \eqn{U}
and of each other, then rounded and bounded:
\tabular{lll}{
  Feature \tab Normal mean and SD \tab Rounding and range \cr
  \code{auto_paydown_usd} \tab 180, 110 \tab whole dollar, 0 to 600 \cr
  \code{savings_transfer_usd} \tab 140, 95 \tab whole dollar, 0 to 500 \cr
  \code{extra_work_hours} \tab 3.5, 3.2 \tab whole hour, 0 to 16 \cr
  \code{credit_history_years} \tab 7.5, 4.5 \tab one decimal, 1 to 30
}

The two endogenous underwriting mediators add independent normal errors with
standard deviations 6.5 and 0.45 before bounding and rounding:
\deqn{\mathrm{util} = \mathrm{clamp}\bigl(54 - 20\,\tanh\{(\mathrm{paydown} - 180)/145\} - 1.35\,(\mathrm{hours} - 3.5) + 12\,U + \varepsilon_U,\; 2,\; 99\bigr)}{revolving_util_pct = clamp(54 - 20 tanh((auto_paydown_usd - 180)/145) - 1.35 (extra_work_hours - 3.5) + 12 U + e_U, 2, 99)}
\deqn{\mathrm{cushion} = \mathrm{clamp}\bigl(2.2 + 0.008\,(\mathrm{savings} - 140) + 0.15\,(\mathrm{hours} - 3.5) - 0.026\,(\mathrm{util} - 54) - 0.55\,U + \varepsilon_C,\; 0,\; 12\bigr)}{cushion_months = clamp(2.2 + 0.008 (savings_transfer_usd - 140) + 0.15 (extra_work_hours - 3.5) - 0.026 (util - 54) - 0.55 U + e_C, 0, 12)}

The two 12-month recording counts are Poisson draws driven by \eqn{U}:
\deqn{\mathrm{inquiries} \sim \mathrm{Poisson}\{\exp(1.60 + 0.62\,U)\}}{hard_inquiries_12m ~ Poisson(exp(1.60 + 0.62 U))}
\deqn{\mathrm{alerts} \sim \mathrm{Poisson}\{\exp(1.35 + 0.68\,U)\}}{overdraft_alerts_12m ~ Poisson(exp(1.35 + 0.68 U))}

Twelve-month default is a Bernoulli draw with log odds
\deqn{\mathrm{logit}\,\Pr(\mathrm{loan\_default} = 1) = -4.36 + 1.25\,\gamma_U\,U - 0.065\,(\mathrm{history} - 7.5) - 0.0026\,(\mathrm{paydown} - 180)}{logit P(loan_default = 1) = -4.36 + 1.25 gamma_u U - 0.065 (credit_history_years - 7.5) - 0.0026 (auto_paydown_usd - 180)}
\deqn{\qquad\qquad {} + 0.052\,(\mathrm{util} - 54) - 0.85\,(\mathrm{cushion} - 2.2)}{                             + 0.052 (util - 54) - 0.85 (cushion - 2.2)}
where \eqn{\gamma_U}{gamma_u} is the \code{gamma_u} argument.
}
\value{
A list with \code{df} (eight observed numeric features and the binary outcome
\code{loan_default}), \code{dag} (including the latent node \code{U_distress}),
\code{price_table}, \code{feature_columns}, \code{ancestor_columns} (observed
ancestors in feature order), and \code{outcome} (the string
\code{"loan_default"}).
}
\examples{
d <- capre_credit_demo_data(n = 40)
names(d$df)
d$ancestor_columns
capre_non_ancestors(d$dag, d$outcome)
attr(d$price_table, "domain_setup_costs")
}
\seealso{\code{\link{capre_icu_demo_data}}, \code{\link{capre_price_table}}, \code{\link{capre_explain}}}
