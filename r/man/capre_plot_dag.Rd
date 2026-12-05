\name{capre_plot_dag}
\alias{capre_plot_dag}
\alias{plot.capre_dag_spec}
\alias{capre_dag_layout}
\alias{capre_to_dagitty}
\title{Lay out, export and plot a labeled causal recourse graph}
\description{
Classify each graph node by its role in recourse search, compute deterministic
left-to-right causal coordinates, export to \code{dagitty} syntax (with
optional \code{ggdag}-ready coordinates) and draw a labeled graph with
optional structural equation coefficients.
}
\usage{
capre_plot_dag(dag, outcome = NULL, price_table = NULL, scm = NULL,
  edge_labels = NULL, labels = NULL, budget = Inf, show_legend = TRUE,
  text_size = 3.4, engine = c("auto", "ggplot2", "grid"))

\method{plot}{capre_dag_spec}(x, ...)

capre_dag_layout(dag, outcome = NULL, price_table = NULL, budget = Inf,
  labels = NULL, x_gap = 3.5, y_gap = 1.3)

capre_to_dagitty(dag, outcome = NULL, exposure = NULL, price_table = NULL,
  coords = TRUE, as_dagitty = FALSE)
}
\arguments{
  \item{dag, x}{A \code{capre_dag_spec} object.}
  \item{outcome}{Optional name of the outcome node. Supplying \code{outcome}
  separates upstream ancestors from excluded non-ancestor sinks and flags
  confounded ancestors.}
  \item{price_table}{Optional \code{capre_price_table} used to distinguish
  modifiable levers from locked or chronic baseline ancestors.}
  \item{scm}{Optional \code{capre_scm} object from \code{\link{capre_fit_scm}}.
  When supplied, observed parent-to-child arrows are labeled with their fitted
  structural slopes (or \code{"spline"} for multi-basis spline terms).}
  \item{edge_labels}{Optional custom edge labels: either a named character
  vector keyed by \code{"from->to"} or a data frame with columns \code{from},
  \code{to} and \code{label}. Overrides or supplements \code{scm}.}
  \item{labels}{Optional node display labels: \code{TRUE} replaces underscores
  with spaces, or a named character vector maps node names to display text.}
  \item{budget}{Numeric budget threshold used with \code{price_table} to mark
  levers whose setup cost exceeds \code{budget} as locked.}
  \item{show_legend}{Logical. Display the node-role legend along the bottom.}
  \item{text_size}{Numeric label text size.}
  \item{engine}{Rendering backend: \code{"auto"} uses \pkg{ggplot2} when
  installed and falls back to base \pkg{grid} otherwise.}
  \item{x_gap, y_gap}{Horizontal and vertical spacing between layout tiers.}
  \item{exposure}{Optional character vector of exposure nodes to tag with
  \code{[exposure]} in \code{dagitty} output.}
  \item{coords}{Logical. Embed \code{pos="x,y"} coordinates from
  \code{capre_dag_layout} in the \code{dagitty} string.}
  \item{as_dagitty}{Logical. Return a \code{dagitty} object directly (requires
  the optional \pkg{dagitty} package).}
  \item{...}{Arguments passed from \code{plot()} to \code{capre_plot_dag()}.}
}
\value{
\code{capre_dag_layout} returns a data frame with one row per node and columns
\code{node}, \code{label}, \code{role}, \code{confounded}, \code{latent},
\code{modifiable}, \code{x} and \code{y}.

\code{capre_to_dagitty} returns a character string in \code{dagitty} format,
or a \code{dagitty} object when \code{as_dagitty = TRUE}.

\code{capre_plot_dag} and \code{plot.capre_dag_spec} return a \code{ggplot}
object when rendered with \pkg{ggplot2}, or draw onto the active \pkg{grid}
device and return the layout data frame invisibly when \code{engine = "grid"}.
}
\examples{
d <- capre_credit_demo_data()
lay <- capre_dag_layout(d$dag, outcome = d$outcome, price_table = d$price_table)
lay[, c("node", "role", "confounded")]

txt <- capre_to_dagitty(d$dag, outcome = d$outcome, price_table = d$price_table)
identical(capre_dag_from_dagitty(txt)$edges, d$dag$edges)

scm <- capre_fit_scm(d$dag, d$df, d$outcome)
p <- plot(d$dag, outcome = d$outcome, price_table = d$price_table, scm = scm)
}
\seealso{\code{\link{capre_dag_spec}}, \code{\link{capre_fit_scm}}, \code{\link{capre_price_table}}}
