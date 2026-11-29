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
