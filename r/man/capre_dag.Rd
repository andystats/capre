\name{capre_dag}
\alias{capre_dag_spec}
\alias{capre_dag_from_dagitty}
\alias{capre_dag_from_tiers}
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

capre_require_node(dag, node)

capre_parents(dag, node, observed_only = FALSE)

capre_children(dag, node, observed_only = FALSE)

capre_ancestors(dag, node, observed_only = FALSE)

capre_descendants(dag, node, observed_only = FALSE)

capre_non_ancestors(dag, outcome, observed_only = TRUE)

capre_confounded_ancestors(dag, outcome)

capre_topological_order(dag, observed_only = FALSE)

\method{print}{capre_dag_spec}(x, ...)
}
\arguments{
  \item{edges_df}{Data frame with character columns \code{from} and \code{to}.
  Each row points from a parent to a child.}
  \item{nodes}{Optional character vector of extra nodes, including isolated nodes.}
  \item{latent_nodes}{Character vector of unobserved nodes.}
  \item{text}{DAGitty text with one declaration or edge chain per line or
  separated by semicolons. Supports forward, reverse and bidirected arrows,
  and node declarations with \code{[latent]}. Wrap a name that contains spaces
  or punctuation in double quotes. Expand grouped braces before use. A statement
  that cannot be read as a node, an attribute or an edge produces an error.}
  \item{sinks}{Character vector of non-ancestor variables known to lie
  downstream of illness or clinical recording (for example, blood-draw counts).}
  \item{features}{Optional character vector of all candidate features; any
  feature not listed in \code{sinks}, \code{baseline} or \code{mediators} is
  placed in \code{levers}.}
  \item{baseline}{Character vector of pre-intervention baseline covariates.}
  \item{levers}{Character vector of modifiable upstream intervention levers.}
  \item{mediators}{Character vector of endogenous intermediate states; no
  internal mediator-to-mediator edges are required for reduced-form propagation.}
  \item{latent_severity}{Logical. Add a latent severity parent into
  \code{levers}, \code{mediators}, \code{sinks} and \code{outcome}.}
  \item{dag}{A \code{capre_dag_spec} object.}
  \item{node}{Name of one graph node.}
  \item{outcome}{Name of the outcome node.}
  \item{observed_only}{Logical. Remove latent nodes from the returned names.
  Paths can still pass through latent nodes.}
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
\code{capre_confounded_ancestors} returns observed outcome ancestors that
share a latent ancestor reaching the outcome along a directed path that does
not pass through outgoing edges of that ancestor (an unmeasured backdoor path).
\code{capre_topological_order} returns node names with each parent before
its children.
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
g_quoted <- capre_dag_from_dagitty("dag { \"serum albumin\" -> injury }")
capre_parents(g_quoted, "injury")
capre_topological_order(g, observed_only = TRUE)
g_part <- capre_dag_from_tiers("y", sinks = "labs", levers = "turn",
                               mediators = c("m1", "m2"), latent_severity = TRUE)
capre_non_ancestors(g_part, "y")
}
\seealso{\code{\link{capre_fit_scm}}, \code{\link{capre_explain}}}
