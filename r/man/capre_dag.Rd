\name{capre_dag}
\alias{capre_dag_spec}
\alias{capre_dag_from_dagitty}
\alias{capre_dag_from_tiers}
\alias{capre_dag_from_daglettes}
\alias{capre_require_node}
\alias{capre_parents}
\alias{capre_children}
\alias{capre_ancestors}
\alias{capre_descendants}
\alias{capre_non_ancestors}
\alias{capre_confounded_ancestors}
\alias{capre_topological_order}
\alias{print.capre_dag_spec}
\title{Construct and query a directed acyclic graph}
\description{
Declare full or partial causal structure over observed and latent variables.
Query the resulting graph to separate upstream intervention candidates from
downstream recording sinks without requiring a complete pairwise graph.
}
\usage{
capre_dag_spec(edges_df, nodes = NULL, latent_nodes = character(0))

capre_dag_from_dagitty(text)

capre_dag_from_tiers(outcome, sinks = character(0), features = NULL,
  baseline = character(0), levers = character(0),
  mediators = character(0), latent_severity = FALSE)

capre_dag_from_daglettes(outcome, features, daglettes = list(),
  no_effect = NULL, roles = NULL)

capre_require_node(dag, node)

capre_parents(dag, node, observed_only = FALSE)

capre_children(dag, node, observed_only = FALSE)

capre_ancestors(dag, node, observed_only = FALSE)

capre_descendants(dag, node, observed_only = FALSE)

capre_non_ancestors(dag, outcome, observed_only = TRUE)

capre_confounded_ancestors(dag, outcome,
  rule = c("adjustment", "latent_path"))

capre_topological_order(dag, observed_only = FALSE)

\method{print}{capre_dag_spec}(x, ...)
}
\arguments{
  \item{edges_df}{Data frame with character columns \code{from} and \code{to}.
  Each row points from a parent to a child. A blank endpoint is an error.}
  \item{nodes}{Optional character vector of extra nodes, including isolated nodes.}
  \item{latent_nodes}{Character vector of unobserved nodes.}
  \item{text}{DAGitty text with one declaration or edge chain per line or
  separated by semicolons. Supports forward, reverse and bidirected arrows,
  and node declarations with \code{[latent]}. Wrap a name that contains spaces
  or punctuation in double quotes. Expand grouped braces before use. A statement
  that cannot be read as a node, an attribute or an edge produces an error.
  Text with no nodes and no edges gives a warning and an empty graph.}
  \item{sinks}{Character vector of non-ancestor variables known to lie
  downstream of illness or clinical recording (for example, blood-draw counts).}
  \item{features}{Optional character vector of all candidate features; any
  feature not listed in \code{sinks}, \code{baseline} or \code{mediators} is
  placed in \code{levers}. For \code{capre_dag_from_daglettes} it is required
  and lists every observed variable, including every column the risk model uses.}
  \item{baseline}{Character vector of pre-intervention baseline covariates.}
  \item{levers}{Character vector of modifiable upstream intervention levers.}
  \item{mediators}{Character vector of endogenous intermediate states; no
  internal mediator-to-mediator edges are required for reduced-form propagation.}
  \item{latent_severity}{Logical. Add a latent severity parent into
  \code{levers}, \code{mediators}, \code{sinks} and \code{outcome}.}
  \item{daglettes}{Subgraphs the analyst will defend: a \code{capre_dag_spec},
  DAGitty text such as \code{"turning -> tissue"}, or a list of either.}
  \item{no_effect}{Optional data frame with columns \code{from} and \code{to}.
  Each row states that \code{from} does not affect \code{to}, directly or through
  other variables.}
  \item{roles}{Optional graph from \code{capre_dag_from_tiers}. Its arrows are
  possible, not claimed, so \code{no_effect} can remove them. Its sinks are claims.}
  \item{dag}{A \code{capre_dag_spec} object.}
  \item{node}{Name of one graph node, as a single character string.}
  \item{outcome}{Name of the outcome node.}
  \item{observed_only}{\code{TRUE} or \code{FALSE}. Remove latent nodes from the returned names.
  Paths can still pass through latent nodes.}
  \item{rule}{How \code{capre_confounded_ancestors} decides. See Details.}
  \item{x}{A \code{capre_dag_spec} object.}
  \item{...}{Ignored by \code{print}.}
}
\value{
The constructors return a \code{capre_dag_spec} list with \code{nodes},
\code{edges} and \code{latent_nodes}. Directed cycles produce an error. Each
bidirected pair in DAGitty text generates a latent common parent.
\code{capre_require_node} returns invisible \code{NULL} for a known node and
signals an error otherwise.

The parent and child queries return sorted character vectors of immediate
neighbors. The ancestor and descendant queries return all nodes reachable
upstream or downstream, excluding the starting node. \code{capre_non_ancestors}
returns nodes other than the outcome and its ancestors.
\code{capre_confounded_ancestors} returns observed outcome ancestors whose
effect on the outcome is confounded by a latent node. See Details for the two
rules. \code{capre_topological_order} returns node names with each parent
before its children.
}
\details{
\code{capre_dag_from_daglettes} joins several small graphs and leaves the rest
open. A feature keeps an arrow to the outcome unless the claims rule it out. In
\code{capre_dag_spec} and \code{capre_dag_from_dagitty}, by contrast, an arrow
that is not listed is absent. What follows from the claims is applied too: if
\code{a} causes \code{c} and \code{a} does not affect the outcome, \code{c}
does not affect the outcome either. If the levers affect one mediator and not
another, an arrow between the two can only run from the second to the first, and
that arrow is left open. Claims that contradict each other produce an error,
because they belong in rival graphs (see \code{\link{capre_graph_sensitivity}}).
No other arrow between features is added, because its direction is unknown, so an
action is carried through to another feature only along arrows in
\code{daglettes} or \code{roles}. Unmeasured common
causes are not added either. Name them as latent nodes.

\code{capre_confounded_ancestors} offers two rules. Both consider only
ancestors that have a latent ancestor of their own.

\code{rule = "adjustment"} (the default) returns an ancestor when no set of
observed nodes satisfies the adjustment criterion for its total effect on the
outcome (Pearl 1995; Shpitser, VanderWeele and Robins 2010). The check uses
the result that, when any valid adjustment set exists, the observed ancestors
of the pair that are not descendants of a node on a causal path between them
form one (VanderWeele and Shpitser 2011; van der Zander, Liskiewicz and
Textor 2019). That set is tested by d-separation after removing the first
edge of each causal path. This is the test used by \pkg{dagitty} (Textor et
al. 2016), and the two agree.

\code{rule = "latent_path"} returns an ancestor whenever one of its latent
ancestors reaches the outcome along a directed path that avoids its outgoing
edges, whether or not an observed node blocks that path. This was the only
rule up to version 0.3.0. It returns every ancestor the adjustment rule
returns and sometimes more. In \code{U -> a -> x -> y} with \code{U -> y} and
\code{U} latent, it returns \code{a} and \code{x}, while the adjustment rule
returns only \code{a}, because holding \code{a} fixed blocks the one backdoor
path from \code{x}.

An ancestor that the adjustment rule does not return has an effect that can
be identified from the observed nodes. That does not mean a given fit used
such a set: \code{\link{capre_fit_scm}} regresses each node on its graph
parents, and an ancestor-gated predictor conditions on the observed outcome
ancestors it was given. Shrier and Platt (2008) give an introduction to
reading backdoor paths from a graph.
}
\references{
Pearl, J. (1995). Causal diagrams for empirical research. \emph{Biometrika},
82, 669--688. \doi{10.1093/biomet/82.4.669}.

Shpitser, I., VanderWeele, T. J. and Robins, J. M. (2010). On the validity of
covariate adjustment for estimating causal effects. In \emph{Proceedings of
the 26th Conference on Uncertainty in Artificial Intelligence}.

Shrier, I. and Platt, R. W. (2008). Reducing bias through directed acyclic
graphs. \emph{BMC Medical Research Methodology}, 8, 70.
\doi{10.1186/1471-2288-8-70}.

Textor, J., van der Zander, B., Gilthorpe, M. S., Liskiewicz, M. and Ellison,
G. T. H. (2016). Robust causal inference using directed acyclic graphs: the R
package 'dagitty'. \emph{International Journal of Epidemiology}, 45,
1887--1894. \doi{10.1093/ije/dyw341}.

van der Zander, B., Liskiewicz, M. and Textor, J. (2019). Separators and
adjustment sets in causal graphs: complete criteria and an algorithmic
framework. \emph{Artificial Intelligence}, 270, 1--40.
\doi{10.1016/j.artint.2018.12.006}.

VanderWeele, T. J. and Shpitser, I. (2011). A new criterion for confounder
selection. \emph{Biometrics}, 67, 1406--1413.
\doi{10.1111/j.1541-0420.2011.01619.x}.
}
\examples{
edges <- data.frame(from = c("turning", "tissue"), to = c("tissue", "injury"))
g <- capre_dag_spec(edges, nodes = "unit")
capre_require_node(g, "unit")
capre_parents(g, "tissue")
capre_children(g, "turning")
capre_ancestors(g, "injury")
capre_descendants(g, "turning")
g <- capre_dag_from_dagitty("dag { U [latent]; U -> labs; U -> m -> y; U -> y }")
capre_non_ancestors(g, "y")
capre_confounded_ancestors(g, "y")
g_blocked <- capre_dag_from_dagitty("dag { U [latent]; U -> a -> x -> y; U -> y }")
capre_confounded_ancestors(g_blocked, "y")
capre_confounded_ancestors(g_blocked, "y", rule = "latent_path")
g_quoted <- capre_dag_from_dagitty("dag { \"serum albumin\" -> injury }")
capre_parents(g_quoted, "injury")
capre_topological_order(g, observed_only = TRUE)
g_part <- capre_dag_from_tiers("y", sinks = "labs", levers = "turn",
                               mediators = c("m1", "m2"), latent_severity = TRUE)
capre_non_ancestors(g_part, "y")
# Join two one-arrow DAGlettes and one exclusion. Nutrition stays open as a cause.
g_join <- capre_dag_from_daglettes(
  "injury", features = c("turning", "tissue", "nutrition", "labs"),
  daglettes = list("turning -> tissue", "tissue -> injury"),
  no_effect = data.frame(from = "labs", to = "injury"))
capre_ancestors(g_join, "injury")
}
\seealso{\code{\link{capre_fit_scm}}, \code{\link{capre_explain}}}
