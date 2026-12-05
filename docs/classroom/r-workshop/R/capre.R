# ==============================================================================
# capre: R implementation of Causal Price-Elastic Recourse (CAPRE)
# ==============================================================================

# Non-ASCII names that arrive without an encoding mark break radix sorting.
.mark_utf8 <- function(x) {
  fix <- Encoding(x) == "unknown" & validUTF8(x)
  Encoding(x[fix]) <- "UTF-8"
  x
}

.clean_names <- function(x) .mark_utf8(trimws(as.character(x)))

.sort_chr <- function(x) {
  if (!length(x)) return(character(0))
  x <- .mark_utf8(as.character(x))
  tryCatch(sort(x, method = "radix"), error = function(e) sort(x))
}

.check_flag <- function(x, name) {
  if (!is.logical(x) || length(x) != 1L || is.na(x)) {
    stop(name, " must be TRUE or FALSE.", call. = FALSE)
  }
}

capre_dag_spec <- function(edges_df, nodes = NULL, latent_nodes = character(0)) {
  stopifnot(is.data.frame(edges_df), all(c("from", "to") %in% names(edges_df)))
  if (anyNA(edges_df$from) || anyNA(edges_df$to) || anyNA(nodes) || anyNA(latent_nodes)) {
    stop("Node and edge names in capre_dag_spec must not be NA.")
  }
  from <- .clean_names(edges_df$from)
  to <- .clean_names(edges_df$to)
  if (any(!nzchar(from) | !nzchar(to))) {
    stop("Edge endpoints in capre_dag_spec must be non-empty names.")
  }
  if (any(from == to)) {
    stop("Self-loops are not allowed in capre_dag_spec.")
  }
  edges_clean <- unique(data.frame(from = from, to = to, stringsAsFactors = FALSE))
  latents <- unique(.clean_names(latent_nodes))
  latents <- latents[nzchar(latents)]
  all_nodes <- .sort_chr(unique(c(edges_clean$from, edges_clean$to, .clean_names(nodes), latents)))
  all_nodes <- all_nodes[nzchar(all_nodes)]
  dag <- structure(
    list(
      nodes = all_nodes,
      edges = edges_clean,
      latent_nodes = latents
    ),
    class = "capre_dag_spec"
  )
  capre_topological_order(dag)
  dag
}

print.capre_dag_spec <- function(x, ...) {
  n_nodes <- length(x$nodes)
  n_lat <- length(x$latent_nodes)
  n_edges <- nrow(x$edges)
  lat_str <- if (n_lat > 0L) {
    sprintf(" (%d latent: %s)", n_lat, paste(x$latent_nodes, collapse = ", "))
  } else {
    ""
  }
  cat(sprintf("capre_dag_spec: %d %s%s, %d %s\n",
              n_nodes, if (n_nodes == 1L) "node" else "nodes",
              lat_str,
              n_edges, if (n_edges == 1L) "edge" else "edges"))
  if (n_nodes > 0L) {
    obs <- setdiff(x$nodes, x$latent_nodes)
    if (length(obs) > 0L) {
      cat("  Observed:", paste(obs, collapse = ", "), "\n")
    }
  }
  invisible(x)
}

capre_dag_from_dagitty <- function(text) {
  if (!is.character(text) || length(text) != 1L || is.na(text)) {
    stop("Supply a single non-missing character string to capre_dag_from_dagitty.")
  }
  lines0 <- unlist(strsplit(text, "\n", fixed = TRUE))
  lines0 <- lines0[!grepl("^\\s*(#|//)", lines0, perl = TRUE)]
  trimmed <- trimws(paste(lines0, collapse = "\n"))
  if (grepl("^\\s*(pdag|mag|pag|digraph)\\b", trimmed, ignore.case = TRUE, perl = TRUE)) {
    stop("Only 'dag { ... }' specifications are supported in capre_dag_from_dagitty.")
  }
  body <- sub("^\\s*dag\\s*\\{", "", trimmed, ignore.case = TRUE, perl = TRUE)
  body <- sub("\\}\\s*$", "", body, perl = TRUE)

  # Double-quoted node names may hold spaces and punctuation. Swap each one,
  # outside attribute brackets, for a placeholder token until parsing is done.
  q_prefix <- "__Q"
  while (grepl(q_prefix, body, fixed = TRUE)) q_prefix <- paste0(q_prefix, "_")
  q_hits <- gregexpr("\\[[^\\]]*\\]|\"[^\"]*\"", body, perl = TRUE)
  q_found <- regmatches(body, q_hits)[[1L]]
  is_quoted <- startsWith(q_found, "\"")
  q_tokens <- sprintf("%s%d__", q_prefix, seq_len(sum(is_quoted)))
  q_names <- trimws(substr(q_found[is_quoted], 2L, nchar(q_found[is_quoted]) - 1L))
  q_found[is_quoted] <- q_tokens
  q_found[!is_quoted] <- gsub("[;\n]", " ", q_found[!is_quoted], perl = TRUE)
  regmatches(body, q_hits) <- list(q_found)
  if (grepl("\"", gsub("\\[[^\\]]*\\]", "", body, perl = TRUE), fixed = TRUE)) {
    stop("Unbalanced double quote in capre_dag_from_dagitty.")
  }
  show_line <- function(x) {
    for (i in seq_along(q_tokens)) {
      x <- gsub(q_tokens[[i]], paste0("\"", q_names[[i]], "\""), x, fixed = TRUE)
    }
    trimws(x)
  }
  arrow_glyphs <- c("\u2190", "\u2192", "\u2194")
  node_name <- function(x, raw) {
    hit <- match(x, q_tokens)
    if (!is.na(hit)) {
      if (!nzchar(q_names[[hit]])) stop("Empty quoted node name in DAGitty line: ", show_line(raw))
      return(q_names[[hit]])
    }
    if (grepl(q_prefix, x, fixed = TRUE) ||
        grepl("[<>=@'()|,:]", x, perl = TRUE) ||
        grepl("^-|-$", x, perl = TRUE) ||
        any(vapply(arrow_glyphs, grepl, logical(1), x = enc2utf8(x), fixed = TRUE, useBytes = TRUE))) {
      stop("Unrecognized node name '", show_line(x), "' in DAGitty line: ", show_line(raw),
           ". Check the arrow spelling, or wrap an unusual name in double quotes.")
    }
    x
  }

  if (grepl("[\\{\\}]", body, perl = TRUE)) {
    stop("Grouped brace syntax '{a b} -> c' is not supported; expand edges explicitly.")
  }
  raw_lines <- unlist(strsplit(body, "[;\n]+", perl = TRUE))
  from <- character(0)
  to <- character(0)
  nodes <- character(0)
  latents <- character(0)

  for (raw in raw_lines) {
    line <- trimws(raw)
    if (!nzchar(line) || grepl("^(#|//)", line, perl = TRUE)) next
    if (grepl("^bb\\s*=", line, ignore.case = TRUE, perl = TRUE)) next

    attr_hits <- regmatches(
      line,
      gregexpr("([^\\s\\[\\]]+)\\s*\\[[^\\]]*\\]", line, perl = TRUE)
    )[[1L]]
    for (m in attr_hits) {
      attrs <- gsub("\"[^\"]*\"", " ", sub("^[^\\[]*\\[", "", m, perl = TRUE), perl = TRUE)
      if (grepl("\\blatent\\b", attrs, ignore.case = TRUE, perl = TRUE)) {
        latents <- unique(c(latents, node_name(sub("\\s*\\[.*$", "", m, perl = TRUE), raw)))
      }
    }

    clean <- trimws(gsub("\\[[^\\]]*\\]", " ", line, perl = TRUE))
    if (!nzchar(clean)) next
    if (grepl("(?<!<)--(?!>)", clean, perl = TRUE)) {
      stop("Undirected '--' edges are not supported in capre_dag_from_dagitty: ", show_line(raw))
    }

    op_hits <- gregexpr("(<->|->|<-)", clean, perl = TRUE)[[1L]]
    if (identical(as.integer(op_hits), -1L)) {
      toks <- strsplit(clean, "\\s+", perl = TRUE)[[1L]]
      if (length(toks) > 1L) {
        stop("Unrecognized DAGitty statement: ", show_line(raw),
             ". Write one node per line, or join nodes with '->', '<-' or '<->'.")
      }
      tok <- toks[[1L]]
      if (grepl("=", tok, fixed = TRUE)) {
        value <- sub("^[^=]*=", "", tok, perl = TRUE)
        if (!grepl("^[A-Za-z][A-Za-z0-9_.]*=", tok, perl = TRUE) ||
            !(value %in% q_tokens || grepl("^[A-Za-z0-9_.,+-]*$", value, perl = TRUE))) {
          stop("Unrecognized DAGitty statement: ", show_line(raw))
        }
        next
      }
      nodes <- unique(c(nodes, node_name(tok, raw)))
      next
    }

    ops <- regmatches(clean, list(op_hits))[[1L]]
    operands <- trimws(regmatches(clean, list(op_hits), invert = TRUE)[[1L]])
    if (any(!nzchar(operands)) || any(grepl("\\s", operands, perl = TRUE))) {
      stop("Malformed or ambiguous DAGitty edge line: ", show_line(raw))
    }
    operands <- vapply(operands, node_name, character(1), raw = raw, USE.NAMES = FALSE)
    for (k in seq_along(ops)) {
      lhs <- operands[[k]]
      rhs <- operands[[k + 1L]]
      if (ops[[k]] == "->") {
        from <- c(from, lhs)
        to <- c(to, rhs)
      } else if (ops[[k]] == "<-") {
        from <- c(from, rhs)
        to <- c(to, lhs)
      } else if (ops[[k]] == "<->") {
        pair <- .sort_chr(c(lhs, rhs))
        u_nm <- paste0("_U_", pair[[1L]], "_", pair[[2L]])
        latents <- unique(c(latents, u_nm))
        from <- c(from, u_nm, u_nm)
        to <- c(to, lhs, rhs)
      }
    }
  }
  if (!length(from) && !length(nodes) && !length(latents)) {
    warning("No nodes or edges were found in the DAGitty text. Returning an empty graph.")
  }
  capre_dag_spec(data.frame(from = from, to = to, stringsAsFactors = FALSE), nodes = nodes, latent_nodes = latents)
}

capre_dag_from_tiers <- function(
  outcome,
  sinks = character(0),
  features = NULL,
  baseline = character(0),
  levers = character(0),
  mediators = character(0),
  latent_severity = FALSE
) {
  if (!is.character(outcome) || length(outcome) != 1L || is.na(outcome) || !nzchar(trimws(outcome))) {
    stop("outcome must be a single non-empty character string.")
  }
  .check_flag(latent_severity, "latent_severity")
  out_node <- trimws(outcome)
  clean_tier <- function(x, nm) {
    if (is.null(x) || !length(x)) return(character(0))
    if (anyNA(x)) stop(sprintf("%s must not contain NA.", nm))
    vals <- unique(trimws(as.character(x)))
    if (any(!nzchar(vals))) stop(sprintf("%s must not contain empty names.", nm))
    vals
  }
  sink_v <- clean_tier(sinks, "sinks")
  base_v <- clean_tier(baseline, "baseline")
  lever_v <- clean_tier(levers, "levers")
  med_v <- clean_tier(mediators, "mediators")
  feat_v <- clean_tier(features, "features")

  assigned <- c(out_node, sink_v, base_v, lever_v, med_v)
  if (anyDuplicated(assigned)) {
    dup <- assigned[duplicated(assigned)][[1L]]
    stop(sprintf("Node '%s' is assigned to multiple tiers in capre_dag_from_tiers.", dup))
  }
  extra <- setdiff(feat_v, assigned)
  lever_v <- c(lever_v, extra)
  if (!length(c(sink_v, base_v, lever_v, med_v))) {
    stop("Supply at least one feature across sinks, features, baseline, levers or mediators.")
  }

  from <- character(0)
  to <- character(0)
  up_nodes <- c(base_v, lever_v)
  for (u in up_nodes) {
    if (length(med_v)) {
      from <- c(from, rep.int(u, length(med_v)))
      to <- c(to, med_v)
    }
    from <- c(from, u)
    to <- c(to, out_node)
  }
  if (length(med_v)) {
    from <- c(from, med_v)
    to <- c(to, rep.int(out_node, length(med_v)))
  }

  nodes <- unique(c(out_node, sink_v, base_v, lever_v, med_v))
  latents <- character(0)
  if (latent_severity) {
    u_lat <- if ("U_severity" %in% nodes) "_U_tier_severity" else "U_severity"
    latents <- u_lat
    nodes <- c(nodes, u_lat)
    targets <- c(lever_v, med_v, sink_v, out_node)
    from <- c(from, rep.int(u_lat, length(targets)))
    to <- c(to, targets)
  }
  capre_dag_spec(data.frame(from = from, to = to, stringsAsFactors = FALSE), nodes = nodes, latent_nodes = latents)
}

capre_require_node <- function(dag, node) {
  if (!inherits(dag, "capre_dag_spec")) stop("Expected a capre_dag_spec object.")
  if (!is.character(node) || length(node) != 1L || is.na(node)) {
    stop("Supply one node name as a single non-missing character string.")
  }
  if (!(node %in% dag$nodes)) {
    stop(sprintf("Node '%s' is not present in capre_dag_spec.", node))
  }
  invisible(NULL)
}

capre_parents <- function(dag, node, observed_only = FALSE) {
  capre_require_node(dag, node)
  .check_flag(observed_only, "observed_only")
  ps <- unique(dag$edges$from[dag$edges$to == node])
  if (observed_only) ps <- setdiff(ps, dag$latent_nodes)
  .sort_chr(ps)
}

capre_children <- function(dag, node, observed_only = FALSE) {
  capre_require_node(dag, node)
  .check_flag(observed_only, "observed_only")
  cs <- unique(dag$edges$to[dag$edges$from == node])
  if (observed_only) cs <- setdiff(cs, dag$latent_nodes)
  .sort_chr(cs)
}

capre_ancestors <- function(dag, node, observed_only = FALSE) {
  capre_require_node(dag, node)
  .check_flag(observed_only, "observed_only")
  visited <- setdiff(.reach(split(dag$edges$from, dag$edges$to), node), node)
  if (observed_only) visited <- setdiff(visited, dag$latent_nodes)
  .sort_chr(visited)
}

capre_descendants <- function(dag, node, observed_only = FALSE) {
  capre_require_node(dag, node)
  .check_flag(observed_only, "observed_only")
  visited <- setdiff(.reach(split(dag$edges$to, dag$edges$from), node), node)
  if (observed_only) visited <- setdiff(visited, dag$latent_nodes)
  .sort_chr(visited)
}

capre_non_ancestors <- function(dag, outcome, observed_only = TRUE) {
  anc <- capre_ancestors(dag, outcome, observed_only = FALSE)
  .check_flag(observed_only, "observed_only")
  pool <- setdiff(dag$nodes, c(outcome, anc))
  if (observed_only) pool <- setdiff(pool, dag$latent_nodes)
  .sort_chr(pool)
}

# Nodes reachable from `nodes` along `step`, a list of neighbors by node name.
# Nodes in `block` are never entered.
.reach <- function(step, nodes, block = character(0)) {
  seen <- unique(nodes)
  frontier <- seen
  while (length(frontier) > 0L) {
    frontier <- unique(unlist(step[frontier], use.names = FALSE))
    frontier <- frontier[!(frontier %in% seen) & !(frontier %in% block)]
    seen <- c(seen, frontier)
  }
  seen
}

.d_separated <- function(up, a, b, given) {
  keep <- .reach(up, c(a, b, given))
  parents <- up[names(up) %in% keep]
  if (!length(parents)) return(TRUE)
  married <- lapply(parents[lengths(parents) > 1L], function(ps) {
    cbind(rep(ps, each = length(ps)), rep(ps, times = length(ps)))
  })
  pairs <- rbind(cbind(unlist(parents, use.names = FALSE), rep(names(parents), lengths(parents))),
                 do.call(rbind, married))
  pairs <- pairs[!(pairs[, 1L] %in% given | pairs[, 2L] %in% given), , drop = FALSE]
  links <- split(c(pairs[, 1L], pairs[, 2L]), c(pairs[, 2L], pairs[, 1L]))
  !(b %in% .reach(links, a))
}

.has_adjustment_set <- function(up, down, latent_nodes, x, outcome, outcome_up) {
  causal <- .reach(down, x)
  causal <- causal[causal %in% outcome_up & causal != x]
  forbidden <- c(x, outcome, latent_nodes, .reach(down, causal))
  given <- .reach(up, c(x, outcome))
  given <- given[!(given %in% forbidden)]
  for (v in down[[x]][down[[x]] %in% causal]) up[[v]] <- up[[v]][up[[v]] != x]
  .d_separated(up, x, outcome, given)
}

capre_confounded_ancestors <- function(dag, outcome, rule = c("adjustment", "latent_path")) {
  rule <- match.arg(rule)
  obs_anc <- capre_ancestors(dag, outcome, observed_only = TRUE)
  if (!length(dag$latent_nodes) || !length(obs_anc)) return(character(0))
  up <- split(dag$edges$from, dag$edges$to)
  down <- split(dag$edges$to, dag$edges$from)
  outcome_up <- .reach(up, outcome)
  latent_down <- lapply(stats::setNames(dag$latent_nodes, dag$latent_nodes), function(u) .reach(down, u))
  flagged <- character(0)
  for (x in obs_anc) {
    x_lat <- dag$latent_nodes[vapply(latent_down, function(reached) x %in% reached, logical(1))]
    if (!length(x_lat)) next
    if (rule == "adjustment") {
      if (!.has_adjustment_set(up, down, dag$latent_nodes, x, outcome, outcome_up)) flagged <- c(flagged, x)
      next
    }
    if (any(x_lat %in% .reach(up, outcome, block = x))) flagged <- c(flagged, x)
  }
  .sort_chr(flagged)
}

capre_topological_order <- function(dag, observed_only = FALSE) {
  if (!inherits(dag, "capre_dag_spec")) stop("Expected a capre_dag_spec object.")
  .check_flag(observed_only, "observed_only")
  nodes <- dag$nodes
  in_deg <- stats::setNames(integer(length(nodes)), nodes)
  for (i in seq_len(nrow(dag$edges))) {
    v <- dag$edges$to[[i]]
    in_deg[[v]] <- in_deg[[v]] + 1L
  }
  ready <- .sort_chr(names(in_deg)[in_deg == 0L])
  order <- character(0)
  while (length(ready) > 0L) {
    u <- ready[[1L]]
    ready <- ready[-1L]
    order <- c(order, u)
    kids <- dag$edges$to[dag$edges$from == u]
    for (v in .sort_chr(kids)) {
      in_deg[[v]] <- in_deg[[v]] - 1L
      if (in_deg[[v]] == 0L) ready <- .sort_chr(unique(c(ready, v)))
    }
  }
  if (length(order) != length(nodes)) {
    stop("Graph contains a directed cycle; capre_dag_spec requires acyclicity.")
  }
  if (observed_only) order <- setdiff(order, dag$latent_nodes)
  order
}

capre_lever_spec <- function(
  feature,
  modifiable = TRUE,
  setup_cost = 0,
  cost_up = 1,
  cost_down = 1,
  convexity = 1,
  bounds = c(-Inf, Inf),
  step = NULL,
  domain = "general",
  rationale = ""
) {
  if (!is.character(feature) || length(feature) != 1L || is.na(feature) || !nzchar(trimws(feature))) {
    stop("feature must be a single non-empty character string.")
  }
  if (length(setup_cost) != 1L || length(cost_up) != 1L || length(cost_down) != 1L ||
      is.na(setup_cost) || is.na(cost_up) || is.na(cost_down) ||
      setup_cost < 0 || cost_up < 0 || cost_down < 0) {
    stop("Costs must be single non-negative numbers.")
  }
  if (is.infinite(setup_cost)) stop("setup_cost must be finite.")
  if (length(convexity) != 1L || !is.finite(convexity) || convexity <= 0) {
    stop("Convexity exponent must be finite and > 0.")
  }
  if (!is.numeric(bounds) || length(bounds) != 2L || anyNA(bounds) || bounds[[1L]] > bounds[[2L]]) {
    stop("Invalid bounds on capre_lever_spec.")
  }
  if (!is.null(step) && (!is.numeric(step) || length(step) != 1L || !is.finite(step) || step <= 0)) {
    stop("step must be NULL or a positive finite scalar.")
  }
  .check_flag(modifiable, "modifiable")
  structure(
    list(
      feature = trimws(feature),
      modifiable = modifiable,
      setup_cost = as.numeric(setup_cost),
      cost_up = as.numeric(cost_up),
      cost_down = as.numeric(cost_down),
      convexity = as.numeric(convexity),
      bounds = as.numeric(bounds),
      step = if (is.null(step)) NULL else as.numeric(step),
      domain = as.character(domain)[1L],
      rationale = as.character(rationale)[1L]
    ),
    class = "capre_lever_spec"
  )
}

capre_price_table <- function(lever_list, domain_setup_costs = list()) {
  if (!is.list(lever_list) || !all(vapply(lever_list, inherits, logical(1), "capre_lever_spec"))) {
    stop("lever_list must be a list of capre_lever_spec objects.")
  }
  feats <- vapply(lever_list, `[[`, character(1), "feature")
  if (anyDuplicated(feats)) stop("Duplicate feature specifications in capre_price_table.")
  if (length(domain_setup_costs) > 0L) {
    dc <- unlist(domain_setup_costs)
    nms_dc <- names(domain_setup_costs)
    if (is.null(nms_dc) || any(!nzchar(trimws(nms_dc))) || anyDuplicated(trimws(nms_dc)) ||
        anyNA(dc) || any(!is.finite(dc) | dc < 0)) {
      stop("domain_setup_costs must have unique non-empty names and finite non-negative values.")
    }
    names(domain_setup_costs) <- trimws(nms_dc)
  }
  names(lever_list) <- feats
  attr(lever_list, "domain_setup_costs") <- domain_setup_costs
  structure(lever_list, class = "capre_price_table")
}

print.capre_lever_spec <- function(x, ...) {
  status <- if (isTRUE(x$modifiable)) "modifiable" else "locked (modifiable = FALSE)"
  cat(sprintf("capre_lever_spec: %s [domain: %s, %s]\n", x$feature, x$domain, status))
  step_str <- if (is.null(x$step)) "quantile grid" else format(x$step, trim = TRUE)
  cat(sprintf("  setup = %s, cost_up = %s, cost_down = %s, convexity = %s\n",
              format(x$setup_cost, trim = TRUE),
              format(x$cost_up, trim = TRUE),
              format(x$cost_down, trim = TRUE),
              format(x$convexity, trim = TRUE)))
  cat(sprintf("  bounds = [%s, %s], step = %s\n",
              format(x$bounds[[1L]], trim = TRUE),
              format(x$bounds[[2L]], trim = TRUE),
              step_str))
  if (nzchar(x$rationale)) cat("  rationale:", x$rationale, "\n")
  invisible(x)
}

as.data.frame.capre_price_table <- function(x, row.names = NULL, optional = FALSE, ...) {
  if (!length(x)) {
    return(data.frame(
      feature = character(0), domain = character(0), modifiable = logical(0),
      setup_cost = numeric(0), cost_up = numeric(0), cost_down = numeric(0),
      convexity = numeric(0), lower = numeric(0), upper = numeric(0),
      step = numeric(0), stringsAsFactors = FALSE
    ))
  }
  dom_costs <- attr(x, "domain_setup_costs")
  shared_doms <- if (is.null(dom_costs)) character(0) else names(dom_costs)
  df <- data.frame(
    feature    = vapply(x, `[[`, character(1), "feature"),
    domain     = vapply(x, `[[`, character(1), "domain"),
    modifiable = vapply(x, `[[`, logical(1), "modifiable"),
    setup_cost = vapply(x, function(s) if (s$domain %in% shared_doms) 0 else s$setup_cost, numeric(1)),
    cost_up    = vapply(x, `[[`, numeric(1), "cost_up"),
    cost_down  = vapply(x, `[[`, numeric(1), "cost_down"),
    convexity  = vapply(x, `[[`, numeric(1), "convexity"),
    lower      = vapply(x, function(s) s$bounds[[1L]], numeric(1)),
    upper      = vapply(x, function(s) s$bounds[[2L]], numeric(1)),
    step       = vapply(x, function(s) if (is.null(s$step)) NA_real_ else s$step, numeric(1)),
    row.names  = row.names,
    stringsAsFactors = FALSE
  )
  df
}

print.capre_price_table <- function(x, ...) {
  df <- as.data.frame.capre_price_table(x)
  n_tot <- nrow(df)
  n_mod <- sum(df$modifiable)
  cat(sprintf("capre_price_table: %d %s (%d modifiable)\n",
              n_tot, if (n_tot == 1L) "feature" else "features", n_mod))
  dom_costs <- attr(x, "domain_setup_costs")
  if (length(dom_costs) > 0L) {
    pairs <- sprintf("%s = %s", names(dom_costs),
                     vapply(dom_costs, format, character(1), trim = TRUE))
    cat("Shared domain setup:", paste(pairs, collapse = ", "), "\n")
  }
  if (n_tot > 0L) {
    mod <- df$modifiable
    fmt_num <- function(v) ifelse(mod, format(v, trim = TRUE), "-")
    disp <- data.frame(
      feature = df$feature,
      domain  = df$domain,
      mod     = mod,
      setup   = fmt_num(df$setup_cost),
      up      = fmt_num(df$cost_up),
      down    = fmt_num(df$cost_down),
      conv    = fmt_num(df$convexity),
      bounds  = ifelse(
        mod,
        sprintf("[%s,%s]", format(df$lower, trim = TRUE), format(df$upper, trim = TRUE)),
        "-"
      ),
      step    = ifelse(!mod | is.na(df$step), "-", format(df$step, trim = TRUE)),
      stringsAsFactors = FALSE
    )
    print(disp, row.names = FALSE, right = TRUE)
  }
  invisible(x)
}

.resolve_scale_unit <- function(scale_by, feat) {
  if (is.null(scale_by) || !(feat %in% names(scale_by))) return(1)
  raw_u <- as.numeric(scale_by[[feat]])
  if (length(raw_u) != 1L || is.na(raw_u) || raw_u < 0 || is.infinite(raw_u)) {
    stop(sprintf("scale_by for '%s' must be a finite non-negative scalar.", feat))
  }
  if (raw_u <= 1e-12) 1 else raw_u
}

capre_total_cost <- function(price_table, factual, actions, scale_by = NULL) {
  if (!inherits(price_table, "capre_price_table")) stop("Expected a capre_price_table object.")
  if (length(actions) > 0L) {
    act_nms <- names(actions)
    if (is.null(act_nms) || any(!nzchar(act_nms)) || anyDuplicated(act_nms)) {
      stop("actions must have unique non-empty feature names.")
    }
  }
  total <- 0
  dom_costs <- attr(price_table, "domain_setup_costs")
  if (is.null(dom_costs)) dom_costs <- list()
  activated_doms <- character(0)
  for (feat in names(actions)) {
    if (!(feat %in% names(factual))) stop(sprintf("Feature '%s' is missing from factual.", feat))
    target <- as.numeric(actions[[feat]])
    orig <- as.numeric(factual[[feat]])
    if (length(target) != 1L || length(orig) != 1L || is.na(target) || is.na(orig)) {
      stop(sprintf("Non-missing scalar factual and target values are required for '%s'.", feat))
    }
    if (!is.finite(orig)) {
      stop(sprintf("Factual value for '%s' must be finite.", feat))
    }
    unit <- .resolve_scale_unit(scale_by, feat)
    if (!is.finite(target)) return(Inf)
    if (abs(target - orig) / unit <= 1e-7) next
    spec <- price_table[[feat]]
    if (is.null(spec) || !isTRUE(spec$modifiable)) return(Inf)
    if (target < spec$bounds[[1L]] - 1e-7 * unit || target > spec$bounds[[2L]] + 1e-7 * unit) return(Inf)
    delta <- (target - orig) / unit
    mag <- abs(delta) ^ spec$convexity
    shared <- spec$domain %in% names(dom_costs)
    kappa <- if (shared) 0 else spec$setup_cost
    if (delta > 0) {
      if (is.infinite(spec$cost_up)) return(Inf)
      total <- total + kappa + spec$cost_up * mag
    } else {
      if (is.infinite(spec$cost_down)) return(Inf)
      total <- total + kappa + spec$cost_down * mag
    }
    if (shared) activated_doms <- unique(c(activated_doms, spec$domain))
  }
  for (d in activated_doms) {
    total <- total + as.numeric(dom_costs[[d]])
  }
  total
}

capre_elastic_warp <- function(price_table, factual, candidate, scale_by = NULL, allowed_features = NULL) {
  if (!inherits(price_table, "capre_price_table")) stop("Expected a capre_price_table object.")
  nms <- names(factual)
  if (length(factual) > 0L && (is.null(nms) || any(!nzchar(nms)) || anyDuplicated(nms))) {
    stop("factual must have unique non-empty feature names.")
  }
  if (length(candidate) > 0L) {
    cand_nms <- names(candidate)
    if (is.null(cand_nms) || any(!nzchar(cand_nms)) || anyDuplicated(cand_nms)) {
      stop("candidate must have unique non-empty feature names.")
    }
    unknown <- setdiff(cand_nms, nms)
    if (!is.null(allowed_features)) unknown <- intersect(unknown, allowed_features)
    if (length(unknown) > 0L) {
      stop(sprintf("Feature '%s' in candidate is missing from factual.", unknown[[1L]]))
    }
  }
  out <- stats::setNames(numeric(length(nms)), nms)
  for (feat in nms) {
    if (!is.null(allowed_features) && !(feat %in% allowed_features)) {
      out[[feat]] <- 0
      next
    }
    orig <- as.numeric(factual[[feat]])
    targ <- if (feat %in% names(candidate)) as.numeric(candidate[[feat]]) else orig
    if (length(orig) != 1L || length(targ) != 1L || is.na(orig) || is.na(targ)) {
      stop(sprintf("Non-missing scalar factual and candidate values are required for '%s'.", feat))
    }
    if (!is.finite(orig)) {
      stop(sprintf("Factual value for '%s' must be finite.", feat))
    }
    unit <- .resolve_scale_unit(scale_by, feat)
    if (!is.finite(targ)) {
      out[[feat]] <- if (targ >= orig) Inf else -Inf
      next
    }
    if (abs(targ - orig) / unit <= 1e-7) {
      out[[feat]] <- 0
      next
    }
    spec <- price_table[[feat]]
    sgn <- if (targ >= orig) 1 else -1
    if (is.null(spec) || !isTRUE(spec$modifiable)) {
      out[[feat]] <- sgn * Inf
      next
    }
    if (targ < spec$bounds[[1L]] - 1e-7 * unit || targ > spec$bounds[[2L]] + 1e-7 * unit) {
      out[[feat]] <- sgn * Inf
      next
    }
    delta <- (targ - orig) / unit
    slope <- if (delta > 0) spec$cost_up else spec$cost_down
    if (is.infinite(slope)) {
      out[[feat]] <- sgn * Inf
    } else {
      out[[feat]] <- sgn * sqrt(slope * (abs(delta) ^ spec$convexity))
    }
  }
  out
}

capre_fit_scm <- function(dag, df, outcome, ridge_lambda = 1e-3, method = c("ridge", "spline")) {
  method <- match.arg(method)
  .check_scalar(ridge_lambda, "ridge_lambda")
  if (!is.data.frame(df) || !nrow(df)) stop("SCM fitting requires training rows.")
  topo <- intersect(setdiff(capre_topological_order(dag, observed_only = TRUE), outcome), names(df))
  clean_df <- df[, topo, drop = FALSE]
  means_map <- bounds_map <- parents_map <- coefs_map <- list()
  for (col in topo) {
    v <- .feature_matrix(clean_df, col)[, 1L]
    v[is.na(v)] <- if (all(is.na(v))) 0 else stats::median(v, na.rm = TRUE)
    clean_df[[col]] <- v
    means_map[[col]] <- mean(v)
    bounds_map[[col]] <- range(v)
  }

  for (col in topo) {
    pa <- intersect(capre_parents(dag, col, observed_only = TRUE), topo)
    parents_map[[col]] <- pa
    if (!length(pa)) next
    x <- as.matrix(clean_df[, pa, drop = FALSE])
    specs <- if (method == "spline") .spline_specs(x) else NULL
    x <- .spline_design(x, specs)
    center <- colMeans(x)
    xc <- sweep(x, 2L, center, "-")
    yc <- clean_df[[col]] - means_map[[col]]
    if (ridge_lambda == 0) {
      beta <- stats::lm.fit(xc, yc)$coefficients
      beta[is.na(beta)] <- 0
    } else {
      beta <- solve(crossprod(xc) + diag(ridge_lambda, ncol(xc)), crossprod(xc, yc))
    }
    coefs_map[[col]] <- list(intercept = means_map[[col]] - sum(center * beta),
                             beta = stats::setNames(as.numeric(beta), colnames(x)),
                             spline_specs = specs)
  }

  structure(list(dag = dag, outcome = outcome, method = method,
                 outcome_ancestors = capre_ancestors(dag, outcome, observed_only = TRUE),
                 feature_order = topo, coefs = coefs_map, parents = parents_map,
                 means = means_map, bounds = bounds_map), class = "capre_scm")
}

print.capre_scm <- function(x, ...) {
  fitted <- names(x$coefs)
  n_obs <- length(x$feature_order)
  cat(sprintf("capre_scm: %d observed %s, %d fitted %s (%s), outcome %s\n",
              n_obs, if (n_obs == 1L) "feature" else "features",
              length(fitted), if (length(fitted) == 1L) "equation" else "equations",
              x$method, x$outcome))
  for (col in fitted) {
    cat(sprintf("  %s ~ %s\n", col, paste(x$parents[[col]], collapse = " + ")))
  }
  roots <- setdiff(x$feature_order, fitted)
  if (length(roots) > 0L) cat("  No observed parents:", paste(roots, collapse = ", "), "\n")
  invisible(x)
}

capre_predict_node <- function(scm, col, state_list) {
  if (!col %in% scm$feature_order) stop("Unknown SCM feature: ", col)
  cf <- scm$coefs[[col]]
  if (is.null(cf)) {
    n <- if (is.data.frame(state_list)) nrow(state_list) else max(c(1L, lengths(as.list(state_list))))
    return(rep.int(scm$means[[col]], n))
  }
  pa <- scm$parents[[col]]
  x <- as.data.frame(as.list(state_list)[pa], optional = TRUE)
  design <- .spline_design(.feature_matrix(x, pa), cf$spline_specs)
  as.numeric(cf$intercept + design %*% cf$beta)
}

.scm_state <- function(scm, factual, n) {
  state <- as.list(factual)
  for (col in scm$feature_order) {
    v <- state[[col]]
    if (is.null(v)) v <- rep.int(NA_real_, n)
    if (length(v) != n) stop("Unexpected number of factual values for ", col, ".")
    v <- as.numeric(v)
    v[is.na(v)] <- scm$means[[col]]
    if (any(!is.finite(v))) stop("Nonfinite factual value for ", col, ".")
    state[[col]] <- v
  }
  state
}

.scm_residuals <- function(scm, state) {
  lapply(stats::setNames(scm$feature_order, scm$feature_order), function(col) {
    state[[col]] - capre_predict_node(scm, col, state)
  })
}

.scm_act <- function(scm, factual, residuals, actions, clip_to_observed, ancestors_only) {
  actions <- as.list(actions)
  if (length(actions) && (is.null(names(actions)) || anyDuplicated(names(actions)) ||
                          !all(names(actions) %in% scm$feature_order))) {
    stop("Actions must name distinct observed SCM features.")
  }
  affected <- list()
  for (col in names(actions)) {
    target <- actions[[col]]
    if (!(is.numeric(target) || is.logical(target)) || length(target) != 1L || !is.finite(target)) {
      stop("Each intervention must set one finite numeric value.")
    }
    changed <- target != factual[[col]]
    if (!any(changed)) next
    desc <- capre_descendants(scm$dag, col, observed_only = TRUE)
    if (ancestors_only) desc <- intersect(desc, scm$outcome_ancestors)
    for (child in desc) {
      affected[[child]] <- if (is.null(affected[[child]])) changed else affected[[child]] | changed
    }
  }

  state <- factual
  for (col in scm$feature_order) {
    if (col %in% names(actions)) {
      state[[col]][] <- actions[[col]]
    } else if (!is.null(affected[[col]])) {
      value <- capre_predict_node(scm, col, state) + residuals[[col]]
      if (clip_to_observed) {
        bounds <- scm$bounds[[col]]
        value <- pmin(bounds[2L], pmax(bounds[1L], value))
      }
      changed <- affected[[col]]
      state[[col]][changed] <- value[changed]
    }
  }
  state
}

capre_intervene <- function(scm, factual, actions, clip_to_observed = TRUE, ancestors_only = TRUE) {
  .check_flag(clip_to_observed, "clip_to_observed")
  .check_flag(ancestors_only, "ancestors_only")
  state <- .scm_state(scm, factual, 1L)
  .scm_act(scm, state, .scm_residuals(scm, state), actions, clip_to_observed, ancestors_only)
}

capre_causal_shap_local <- function(scm, factual, predict_fn, background_df, model_columns, n_orders = 20L, seed = 12345L) .with_seed(seed, {
  predict_fn <- capre_as_predictor(predict_fn)
  active_anc <- intersect(scm$feature_order, intersect(scm$outcome_ancestors, model_columns))
  attributions <- stats::setNames(numeric(length(model_columns)), model_columns)
  if (length(active_anc) == 0L || nrow(background_df) == 0L) return(attributions)
  factual <- .scm_state(scm, factual, 1L)

  n_take <- min(64L, nrow(background_df))
  bg_idx <- sample.int(nrow(background_df), size = n_take, replace = FALSE)
  bg <- .scm_state(scm, background_df[bg_idx, , drop = FALSE], n_take)
  residuals <- .scm_residuals(scm, bg)

  eval_coalition <- function(cols) {
    state <- .scm_act(scm, bg, residuals, factual[cols], TRUE, TRUE)
    mean(predict_fn(as.data.frame(state[model_columns], optional = TRUE)))
  }

  anc_parents <- lapply(stats::setNames(active_anc, active_anc), function(col) {
    intersect(capre_ancestors(scm$dag, col, observed_only = TRUE), active_anc)
  })
  anc_weights <- vapply(active_anc, function(col) {
    1 + length(intersect(capre_descendants(scm$dag, col, observed_only = TRUE), active_anc))
  }, numeric(1))

  cache <- new.env(parent = emptyenv())
  base_val <- eval_coalition(character(0))
  assign("__empty__", base_val, envir = cache)

  for (iter in seq_len(n_orders)) {
    rem <- active_anc
    ord <- character(0)
    while (length(rem) > 0L) {
      elig <- .sort_chr(rem[vapply(rem, function(col) all(anc_parents[[col]] %in% ord), logical(1))])
      pick <- if (length(elig) == 1L) elig else sample(elig, 1L, prob = anc_weights[elig])
      ord <- c(ord, pick)
      rem <- setdiff(rem, pick)
    }
    prev_val <- base_val
    cur_cols <- character(0)
    for (feat in ord) {
      cur_cols <- .sort_chr(c(cur_cols, feat))
      key <- paste(cur_cols, collapse = "|")
      if (!exists(key, envir = cache, inherits = FALSE)) {
        assign(key, eval_coalition(cur_cols), envir = cache)
      }
      cur_val <- get(key, envir = cache, inherits = FALSE)
      attributions[[feat]] <- attributions[[feat]] + (cur_val - prev_val) / n_orders
      prev_val <- cur_val
    }
  }
  attributions
})

capre_explain <- function(
  query_row,
  predict_fn,
  train_df,
  feature_columns,
  outcome,
  price_table = NULL,
  dag = NULL,
  scm = NULL,
  causal_predict_fn = NULL,
  threshold = 0.5,
  budget = 6.0,
  mode = c("auto", "causal_priced", "causal_unpriced", "flat_locked_priced", "flat_priced", "flat_unpriced"),
  total_cfs = 3L,
  max_bundle_size = 2L,
  max_anchor_levers = 8L,
  seed = 12345L,
  dispersion_fn = NULL,
  causal_dispersion_fn = NULL,
  lambda_md = 0,
  min_overlap_ess = 0
) {
  mode <- match.arg(mode)
  .check_scalar(threshold, "threshold", lower = -Inf)
  .check_scalar(lambda_md, "lambda_md")
  .check_scalar(min_overlap_ess, "min_overlap_ess")
  .check_scalar(total_cfs, "total_cfs", lower = 1, whole = TRUE)
  .check_scalar(max_bundle_size, "max_bundle_size", lower = 1, whole = TRUE)
  .check_scalar(max_anchor_levers, "max_anchor_levers", lower = 1, whole = TRUE)
  if (!is.null(price_table) && !inherits(price_table, "capre_price_table")) {
    stop("Expected a capre_price_table object.")
  }
  if (mode == "auto") {
    # Choose the search from what was supplied: a graph gates and propagates, a price table prices.
    mode <- if (!is.null(dag)) {
      if (!is.null(price_table)) "causal_priced" else "causal_unpriced"
    } else if (!is.null(price_table)) {
      "flat_priced"
    } else {
      "flat_unpriced"
    }
    if (mode != "causal_priced") {
      message(sprintf(
        "capre_explain: mode = \"%s\" (%s graph, %s price table).", mode,
        if (is.null(dag)) "no" else "with a", if (is.null(price_table)) "no" else "with a"
      ))
    }
  }
  if (mode %in% c("causal_priced", "flat_locked_priced", "flat_priced") && is.null(price_table)) {
    stop(sprintf("mode = '%s' requires a capre_price_table object. Leave mode unset to search without prices.", mode))
  }
  if (is.null(price_table)) price_table <- capre_price_table(list())
  unpriced <- mode %in% c("flat_unpriced", "causal_unpriced")
  propagates <- mode %in% c("causal_priced", "causal_unpriced")
  if (!unpriced) .check_scalar(budget, "budget")
  .feature_matrix(train_df, feature_columns)
  if (mode %in% c("causal_priced", "causal_unpriced", "flat_locked_priced") && is.null(dag)) {
    stop(sprintf("mode = '%s' requires a capre_dag_spec object.", mode))
  }
  if (propagates && is.null(scm)) {
    scm <- capre_fit_scm(dag, train_df, outcome)
  }
  uses_causal <- propagates || mode == "flat_locked_priced"
  causal_model <- uses_causal && !is.null(causal_predict_fn)
  model <- if (causal_model) causal_predict_fn else predict_fn
  eff_fn <- capre_as_predictor(model)
  ensemble <- inherits(model, "capre_superlearner")
  spread_fn <- if (uses_causal && !is.null(causal_dispersion_fn)) {
    causal_dispersion_fn
  } else if (causal_model && ensemble) {
    NULL
  } else {
    dispersion_fn
  }
  overlap_cols <- if (uses_causal && !is.null(dag)) {
    anc_in <- intersect(capre_ancestors(dag, outcome, observed_only = TRUE), feature_columns)
    if (length(anc_in)) anc_in else feature_columns
  } else {
    feature_columns
  }
  overlap_ref <- .overlap_reference(train_df, overlap_cols, ridge = 0.01)
  eff_budget <- if (unpriced) Inf else as.numeric(budget)

  stds <- stats::setNames(
    vapply(feature_columns, function(col) {
      s <- stats::sd(train_df[[col]], na.rm = TRUE)
      if (!is.finite(s) || s <= 1e-9) 1 else s
    }, numeric(1)),
    feature_columns
  )

  if (!all(feature_columns %in% names(query_row))) stop("query_row is missing a feature column.")
  factual <- lapply(stats::setNames(feature_columns, feature_columns), function(col) {
    v <- as.numeric(query_row[[col]])
    if (length(v) != 1L || is.infinite(v)) stop("query_row must supply one finite or missing value per feature.")
    if (is.na(v)) {
      tr_col <- train_df[[col]]
      if (all(is.na(tr_col))) 0 else stats::median(tr_col, na.rm = TRUE)
    } else {
      v
    }
  })

  if (propagates) {
    state <- as.list(query_row)[intersect(names(query_row), scm$feature_order)]
    state[feature_columns] <- factual
    state <- .scm_state(scm, state, 1L)
    residuals <- .scm_residuals(scm, state)
  }

  score_states <- function(states) {
    if (!length(states)) {
      return(data.frame(risk = numeric(), model_disagreement = numeric(), overlap_ess = numeric()))
    }
    rows <- lapply(stats::setNames(feature_columns, feature_columns), function(col) {
      vapply(states, `[[`, numeric(1), col)
    })
    rows <- as.data.frame(rows, optional = TRUE)
    if (ensemble) {
      prediction <- capre_predict_superlearner(model, rows)
      risk <- prediction$mean_risk
      spread <- prediction$model_disagreement
    } else {
      risk <- as.numeric(eff_fn(rows))
      spread <- 0
    }
    if (!is.null(spread_fn)) spread <- as.numeric(spread_fn(rows))
    if (!length(risk) %in% c(1L, nrow(rows)) ||
        any(!is.finite(risk) | risk < 0 | risk > 1)) {
      stop("The predictor must return finite probabilities for the supplied rows.")
    }
    if (!length(spread) %in% c(1L, nrow(rows)) || any(!is.finite(spread) | spread < 0)) {
      stop("Dispersion must be finite and non-negative for the supplied rows.")
    }
    data.frame(risk = as.numeric(risk), model_disagreement = as.numeric(spread),
               overlap_ess = .overlap_score(overlap_ref, as.matrix(rows[overlap_cols])))
  }
  adjusted_risk <- function(scores) scores$risk + lambda_md * scores$model_disagreement
  passes <- function(scores) {
    adjusted_risk(scores) <= threshold & scores$overlap_ess >= min_overlap_ess
  }
  apply_act <- function(act) {
    if (propagates) {
      .scm_act(scm, state, residuals, act, TRUE, TRUE)
    } else {
      out <- factual
      for (nm in names(act)) out[[nm]] <- as.numeric(act[[nm]])
      out
    }
  }

  action_cost <- function(act) {
    if (unpriced) {
      sum(vapply(names(act), function(f) abs(as.numeric(act[[f]]) - factual[[f]]) / stds[[f]], numeric(1)))
    } else {
      capre_total_cost(price_table, factual, act, scale_by = stds)
    }
  }

  baseline <- score_states(list(factual))
  risk_before <- baseline$risk
  eligible <- function(scores) passes(scores) & scores$risk < risk_before - 1e-9

  make_option <- function(actions, state, cost, scores) {
    domains <- .sort_chr(unique(vapply(names(actions), function(f) {
      if (!is.null(price_table[[f]])) price_table[[f]]$domain else "general"
    }, character(1))))
    list(actions = actions, propagated_state = state, risk_before = risk_before,
         risk_after = scores$risk, total_cost = cost, domains = domains,
         model_disagreement = scores$model_disagreement, overlap_ess = scores$overlap_ess,
         icer = cost / (risk_before - scores$risk))
  }
  rejected_non_anc <- character(0)
  confounded_anc <- character(0)
  cshap <- stats::setNames(numeric(length(feature_columns)), feature_columns)

  if (uses_causal) {
    anc <- capre_ancestors(dag, outcome, observed_only = TRUE)
    rejected_non_anc <- .sort_chr(setdiff(feature_columns, anc))
    confounded_anc <- .sort_chr(intersect(capre_confounded_ancestors(dag, outcome), feature_columns))
    if (propagates) {
      cshap <- capre_causal_shap_local(scm, factual, eff_fn, train_df, feature_columns, n_orders = 20L, seed = seed)
    }
    pool <- intersect(feature_columns, anc)
    if (mode == "causal_unpriced") {
      # No price table says which causes are levers, so act on the upstream ones:
      # causes with no observed cause of their own among the features. The rest move by propagation.
      upstream <- vapply(pool, function(f) !length(intersect(capre_parents(dag, f), pool)), logical(1))
      pool <- pool[upstream]
    } else {
      pool <- pool[vapply(pool, function(f) !is.null(price_table[[f]]) && isTRUE(price_table[[f]]$modifiable), logical(1))]
    }
  } else {
    pool <- feature_columns[vapply(feature_columns, function(f) {
      mode == "flat_unpriced" || (!is.null(price_table[[f]]) && isTRUE(price_table[[f]]$modifiable))
    }, logical(1))]
  }

  if (!length(pool)) {
    warning(sprintf(
      "No input can move in mode '%s'. %s", mode,
      if (unpriced) "The graph leaves no observed cause of the outcome among feature_columns."
      else "The price table lists no modifiable input that this mode can use. Add lever specs, or leave price_table unset to search without prices."
    ), call. = FALSE)
  }

  lever_grids <- list()
  admissible <- character(0)
  for (feat in pool) {
    spec <- price_table[[feat]]
    lo <- if (!is.null(spec)) spec$bounds[[1L]] else -Inf
    hi <- if (!is.null(spec)) spec$bounds[[2L]] else Inf
    q_vals <- unique(as.numeric(stats::quantile(train_df[[feat]], probs = seq(0.02, 0.98, length.out = 17L), na.rm = TRUE)))
    if (!is.null(spec) && !is.null(spec$step) && spec$step > 0) {
      lo_eff <- max(lo, min(q_vals))
      hi_eff <- min(hi, max(q_vals))
      if (hi_eff >= lo_eff) {
        n_st <- min(25L, max(2L, as.integer(round((hi_eff - lo_eff) / spec$step)) + 1L))
        q_vals <- sort(unique(round(seq(lo_eff, hi_eff, length.out = n_st) / spec$step) * spec$step))
      }
    }
    tol <- 1e-6 * stds[[feat]]
    valid <- numeric(0)
    for (v in q_vals) {
      if (abs(v - factual[[feat]]) <= tol) next
      if (v < lo - tol || v > hi + tol) next
      cost <- action_cost(stats::setNames(list(v), feat))
      if (is.finite(cost) && cost <= eff_budget) {
        valid <- c(valid, v)
      }
    }
    if (length(valid) > 0L) {
      admissible <- c(admissible, feat)
      lever_grids[[feat]] <- valid
    }
  }

  result <- structure(list(
    mode = mode, threshold = threshold, budget = if (is.infinite(eff_budget)) NULL else eff_budget,
    risk_before = risk_before, model_disagreement_before = baseline$model_disagreement,
    overlap_ess_before = baseline$overlap_ess, lambda_md = lambda_md, min_overlap_ess = min_overlap_ess,
    already_below_threshold = passes(baseline), admissible_levers = admissible,
    rejected_non_ancestors = rejected_non_anc, confounded_ancestors = confounded_anc,
    causal_shap_attributions = as.list(cshap), options = list()
  ), class = "capre_recourse_result")
  if (result$already_below_threshold) return(result)

  single_acts <- list()
  single_states <- list()
  single_costs <- numeric(0)
  single_feats <- character(0)
  for (feat in admissible) {
    for (v in lever_grids[[feat]]) {
      act <- stats::setNames(list(v), feat)
      single_acts[[length(single_acts) + 1L]] <- act
      single_states[[length(single_states) + 1L]] <- apply_act(act)
      single_costs <- c(single_costs, action_cost(act))
      single_feats <- c(single_feats, feat)
    }
  }
  single_scores <- score_states(single_states)
  single_pass <- eligible(single_scores) & single_costs <= eff_budget
  single_adjusted <- adjusted_risk(single_scores)

  candidates <- list()
  best_eff <- stats::setNames(numeric(length(admissible)), admissible)
  best_vals <- list()
  for (feat in admissible) {
    idx <- which(single_feats == feat)
    r_sub <- single_adjusted[idx]
    c_sub <- single_costs[idx]
    v_sub <- vapply(single_acts[idx], `[[`, numeric(1), 1L)
    drops <- pmax(0, adjusted_risk(baseline) - r_sub)
    effs <- drops / pmax(0.2, c_sub)
    best_eff[[feat]] <- max(effs)
    ord_r <- order(r_sub, c_sub)
    ord_e <- order(-effs, c_sub)
    u_cand <- unique(c(v_sub[ord_r[1L]], v_sub[ord_e[1L]], v_sub[ord_r]))
    best_vals[[feat]] <- u_cand[seq_len(min(2L, length(u_cand)))]
    for (j in idx[single_pass[idx]]) {
      candidates[[length(candidates) + 1L]] <- make_option(
        single_acts[[j]], single_states[[j]], single_costs[[j]], single_scores[j, ])
    }
  }

  priority <- vapply(admissible, function(f) {
    if (mode == "causal_priced") {
      spec <- price_table[[f]]
      min_d <- min(spec$cost_up, spec$cost_down)
      den <- max(0.25, spec$setup_cost + (if (is.infinite(min_d)) 1 else min_d))
      best_eff[[f]] + 0.5 * max(0, cshap[[f]]) / den
    } else if (mode == "causal_unpriced") {
      best_eff[[f]] + 0.5 * max(0, cshap[[f]])
    } else {
      best_eff[[f]]
    }
  }, numeric(1))
  anchors <- admissible[order(-priority)][seq_len(min(as.integer(max_anchor_levers), length(admissible)))]

  minimize_bundle <- function(act) {
    cur <- act
    if (length(cur) <= 1L) return(cur)
    sc <- vapply(names(cur), function(f) action_cost(cur[f]), numeric(1))
    for (f in names(sort(sc, decreasing = TRUE))) {
      if (length(cur) <= 1L) break
      trial <- cur[setdiff(names(cur), f)]
      st <- apply_act(trial)
      if (eligible(score_states(list(st))) && action_cost(trial) <= eff_budget) cur <- trial
    }
    cur
  }

  if (max_bundle_size >= 2L && length(anchors) >= 2L) {
    multi_acts <- list()
    multi_states <- list()
    multi_costs <- numeric(0)
    for (k in seq(2L, min(as.integer(max_bundle_size), length(anchors)))) {
      combos <- utils::combn(anchors, k, simplify = FALSE)
      for (cmb in combos) {
        grid_df <- expand.grid(best_vals[cmb], KEEP.OUT.ATTRS = FALSE, stringsAsFactors = FALSE)
        for (ri in seq_len(nrow(grid_df))) {
          act <- as.list(grid_df[ri, , drop = FALSE])
          c_raw <- action_cost(act)
          if (is.finite(c_raw) && c_raw <= eff_budget) {
            multi_acts[[length(multi_acts) + 1L]] <- act
            multi_states[[length(multi_states) + 1L]] <- apply_act(act)
            multi_costs <- c(multi_costs, c_raw)
          }
        }
      }
    }
    if (length(multi_states) > 0L) {
      multi_scores <- score_states(multi_states)
      pass_idx <- which(eligible(multi_scores))
      if (length(pass_idx) > 0L) {
        pass_idx <- pass_idx[order(multi_costs[pass_idx], multi_scores$risk[pass_idx])][seq_len(min(20L, length(pass_idx)))]
        for (idx_p in pass_idx) {
          pruned <- minimize_bundle(multi_acts[[idx_p]])
          st <- apply_act(pruned)
          scores <- score_states(list(st))
          cost <- action_cost(pruned)
          if (eligible(scores) && cost <= eff_budget) {
            candidates[[length(candidates) + 1L]] <- make_option(pruned, st, cost, scores)
          }
        }
      }
    }
  }

  descent_curve <- function(final_st, steps = 11L) {
    ts <- seq(0, 1, length.out = steps)
    base_v <- vapply(feature_columns, function(col) factual[[col]], numeric(1))
    targ_v <- vapply(feature_columns, function(col) final_st[[col]], numeric(1))
    rows <- lapply(ts, function(t) {
      as.data.frame(as.list(base_v + t * (targ_v - base_v)), optional = TRUE)
    })
    as.numeric(eff_fn(do.call(rbind, rows)))
  }

  selected <- list()
  if (length(candidates) > 0L) {
    ord <- order(
      vapply(candidates, `[[`, numeric(1), "total_cost"),
      vapply(candidates, function(o) length(o$actions), integer(1)),
      vapply(candidates, `[[`, numeric(1), "risk_after")
    )
    ranked <- candidates[ord]
    seen_keys <- character(0)
    dedup <- list()
    for (opt in ranked) {
      nms <- .sort_chr(names(opt$actions))
      key <- paste(paste0(nms, "=", round(vapply(nms, function(k) opt$actions[[k]] / stds[[k]], numeric(1)), 5)), collapse = "&")
      if (!(key %in% seen_keys)) {
        seen_keys <- c(seen_keys, key)
        dedup[[length(dedup) + 1L]] <- opt
      }
    }

    used_doms <- character(0)
    for (opt in dedup) {
      if (length(selected) >= total_cfs) break
      dkey <- paste(opt$domains, collapse = "+")
      if (!(dkey %in% used_doms)) {
        opt$descent_curve <- descent_curve(opt$propagated_state)
        selected[[length(selected) + 1L]] <- opt
        used_doms <- c(used_doms, dkey)
      }
    }
    used_lsets <- vapply(selected, function(o) paste(.sort_chr(names(o$actions)), collapse = "+"), character(1))
    for (opt in dedup) {
      if (length(selected) >= total_cfs) break
      lkey <- paste(sort(names(opt$actions)), collapse = "+")
      if (!(lkey %in% used_lsets)) {
        opt$descent_curve <- descent_curve(opt$propagated_state)
        selected[[length(selected) + 1L]] <- opt
        used_lsets <- c(used_lsets, lkey)
      }
    }
  }

  result$options <- selected
  result
}

print.capre_recourse_result <- function(x, ...) {
  num <- function(v) format(round(v, 4), trim = TRUE)
  cat(sprintf("capre_recourse_result: mode %s, threshold %s, %s\n", x$mode, num(x$threshold),
              if (is.null(x$budget)) "no budget" else paste("budget", num(x$budget))))
  cat(sprintf("  Risk before: %s%s\n", num(x$risk_before),
              if (isTRUE(x$already_below_threshold)) " (already passes)" else ""))
  n_opt <- length(x$options)
  cat(sprintf("  Options: %d\n", n_opt))
  for (i in seq_len(n_opt)) {
    opt <- x$options[[i]]
    acts <- sprintf("%s = %s", names(opt$actions), vapply(opt$actions, num, character(1)))
    cat(sprintf("  %d. cost %s, risk after %s: %s\n", i, num(opt$total_cost), num(opt$risk_after),
                paste(acts, collapse = ", ")))
  }
  if (length(x$rejected_non_ancestors) > 0L) {
    cat("  Left out as non-causes:", paste(x$rejected_non_ancestors, collapse = ", "), "\n")
  }
  invisible(x)
}

capre_to_json <- function(result) {
  out <- unclass(result)
  out$admissible_levers <- I(as.character(out$admissible_levers))
  out$rejected_non_ancestors <- I(as.character(out$rejected_non_ancestors))
  out$confounded_ancestors <- I(as.character(out$confounded_ancestors))
  out$options <- lapply(out$options, function(opt) {
    opt$domains <- I(as.character(opt$domains))
    opt$descent_curve <- I(round(as.numeric(opt$descent_curve), 5))
    opt
  })
  jsonlite::toJSON(out, auto_unbox = TRUE, digits = 6, pretty = TRUE, null = "null")
}
