\name{capre_icu_demo_data}
\alias{capre_icu_demo_data}
\title{Simulate an intensive care pressure-injury recourse example}
\description{
Generate a synthetic intensive care unit (ICU) cohort with a mobility pathway,
a nutrition pathway and two surveillance measures that depend on latent
severity. Each row represents one simulated ICU stay.
}
\usage{
capre_icu_demo_data(n = 800, gamma_u = 1.0, seed = 42)
}
\arguments{
  \item{n}{Positive integer number of simulated stays.}
  \item{gamma_u}{Finite coefficient of latent severity in the outcome log
  odds. With a fixed seed, changing it preserves the feature values.}
  \item{seed}{Integer simulation seed, or \code{NULL} to advance the active
  random number stream.}
}
\details{
Braden mobility ranges from 1 to 4. Turning adherence and enteral nutrition
are percentages from 0 to 100. Mobility and turning affect tissue tolerance.
Nutrition affects serum albumin, which enters both the tissue-tolerance and
injury equations. Body mass index (BMI) also enters injury risk. Latent
severity influences both mediators, injury and the two 48-hour surveillance
counts. The counts are observed non-ancestors of injury.

The price table permits increases in mobility, turning and nutrition. Mobility
and turning share one setup charge of 0.45. Changing BMI is costly. Serum
albumin and tissue tolerance are locked against direct action. The surveillance
counts carry low prices in both directions. The prices and risks are simulated
quantities for comparing recourse methods.
}
\section{Generating model}{
The cohort is simulated from the structural equations below. No patient
records are used. The variable names follow risk factors for
hospital-acquired pressure injury, and the coefficients are fixed in the
function. Because the model is known, the true effect of any action can be
worked out and compared with what a recourse method reports.

Latent severity \eqn{U} is standard normal and is left out of the returned
data. Four features are drawn independently of \eqn{U} and of each other,
then rounded and limited to a range:
\tabular{lll}{
  Feature \tab Normal mean and standard deviation \tab Rounding and range \cr
  \code{bmi} \tab 28, 5.5 \tab one decimal, 16 to 55 \cr
  \code{braden_mobility} \tab 2.5, 0.9 \tab whole number, 1 to 4 \cr
  \code{turning_q2h_pct} \tab 63, 18 \tab whole number, 0 to 100 \cr
  \code{enteral_nutrition_pct} \tab 65, 20 \tab whole number, 0 to 100
}

The two mediators add independent normal errors with standard deviations
0.27 and 0.38:
\deqn{\mathrm{albumin} = 3.2 + 0.015\,(\mathrm{nutrition} - 65) - 0.21\,U + \varepsilon_A}{serum_albumin = 3.2 + 0.015 (enteral_nutrition_pct - 65) - 0.21 U + e_A}
\deqn{\mathrm{tolerance} = 0.52\,(\mathrm{mobility} - 2.5) + 0.48\,\tanh\{(\mathrm{turning} - 60)/18\}}{tissue_tolerance = 0.52 (braden_mobility - 2.5) + 0.48 tanh((turning_q2h_pct - 60)/18)}
\deqn{\qquad\qquad {} + 0.35\,(\mathrm{albumin} - 3.2) - 0.25\,U + \varepsilon_T}{                   + 0.35 (serum_albumin - 3.2) - 0.25 U + e_T}

The two surveillance counts are Poisson draws that depend on severity alone:
\deqn{\mathrm{labs} \sim \mathrm{Poisson}\{\exp(2.45 + 0.50\,U)\}}{lab_count_48h ~ Poisson(exp(2.45 + 0.50 U))}
\deqn{\mathrm{lactates} \sim \mathrm{Poisson}\{\exp(0.85 + 0.60\,U)\}}{lactate_draws_48h ~ Poisson(exp(0.85 + 0.60 U))}

The outcome is a Bernoulli draw with log odds
\deqn{\mathrm{logit}\,\Pr(\mathrm{hapri} = 1) = -0.85 + \gamma_U\,U + 0.055\,(\mathrm{bmi} - 28)}{logit P(hapri = 1) = -0.85 + gamma_u U + 0.055 (bmi - 28)}
\deqn{\qquad\qquad {} - 1.25\,\mathrm{tolerance} - 0.85\,(\mathrm{albumin} - 3.2)}{                     - 1.25 tissue_tolerance - 0.85 (serum_albumin - 3.2)}
where \eqn{\gamma_U}{gamma_u} is the \code{gamma_u} argument.

The returned graph has one edge for each term above: severity into both
mediators, both counts and the outcome; mobility and turning into tissue
tolerance; nutrition into albumin; albumin into tissue tolerance and the
outcome; tissue tolerance and BMI into the outcome. The counts do not enter
any other equation. They predict injury because both follow severity, yet
changing them leaves injury risk unchanged. Mobility, turning, nutrition and
BMI are independent of severity, so their effects are unconfounded. The two
mediators share severity with the outcome.
}
\value{
A list with \code{df} (eight observed numeric features and the binary
hospital-acquired pressure injury outcome \code{hapri}), \code{dag} (including
the latent node \code{U_severity}), \code{price_table}, \code{feature_columns},
\code{ancestor_columns} (observed ancestors in feature order), and
\code{outcome} (the string \code{"hapri"}). The latent severity values are
excluded from the data frame.
}
\examples{
d <- capre_icu_demo_data(n = 40)
names(d$df)
d$ancestor_columns
capre_non_ancestors(d$dag, d$outcome)
attr(d$price_table, "domain_setup_costs")
}
\seealso{\code{\link{capre_price_table}}, \code{\link{capre_explain}}}
