# ==============================================================================
# Causal graph layout, DAGitty export, and plotting for capre_dag_spec
# ==============================================================================

capre_dag_layout <- function(
  dag,
  outcome = NULL,
  price_table = NULL,
  budget = Inf,
  labels = NULL,
  x_gap = 3.5,
  y_gap = 1.30
) {
  if (!inherits(dag, "capre_dag_spec")) stop("Expected a capre_dag_spec object.")
  if (!is.null(outcome)) capre_require_node(dag, outcome)
  if (!is.null(price_table) && !inherits(price_table, "capre_price_table")) {
    stop("price_table must be NULL or a capre_price_table object.")
  }
  if (!is.numeric(budget) || length(budget) != 1L || is.na(budget) || budget < 0) {
    stop("budget must be a single non-negative number (or Inf).")
  }
  .check_scalar(x_gap, "x_gap", lower = 0.5)
  .check_scalar(y_gap, "y_gap", lower = 0.3)

  nodes <- dag$nodes
  n <- length(nodes)
  is_lat <- nodes %in% dag$latent_nodes
  non_anc <- if (!is.null(outcome)) {
    capre_non_ancestors(dag, outcome, observed_only = TRUE)
  } else {
    character(0)
  }
  conf_anc <- if (!is.null(outcome)) {
    capre_confounded_ancestors(dag, outcome)
  } else {
    character(0)
  }

  roles <- character(n)
  modifiable <- rep(NA, n)
  for (i in seq_len(n)) {
    nd <- nodes[[i]]
    if (is_lat[[i]]) {
      roles[[i]] <- "latent"
    } else if (!is.null(outcome) && identical(nd, outcome)) {
      roles[[i]] <- "outcome"
    } else if (nd %in% non_anc) {
      roles[[i]] <- "sink"
    } else {
      obs_pa <- capre_parents(dag, nd, observed_only = TRUE)
      if (!is.null(price_table) && nd %in% names(price_table)) {
        sp <- price_table[[nd]]
        can_move <- isTRUE(sp$modifiable) &&
          (is.finite(sp$cost_up) || is.finite(sp$cost_down)) &&
          (sp$setup_cost <= budget)
        modifiable[[i]] <- can_move
        if (!can_move) {
          roles[[i]] <- if (length(obs_pa) > 0L) "mediator" else "locked"
        } else if (sp$domain %in% c("chronic", "baseline", "demographic")) {
          roles[[i]] <- "baseline"
        } else {
          roles[[i]] <- "lever"
        }
      } else {
        roles[[i]] <- if (length(obs_pa) > 0L) "mediator" else "lever"
      }
    }
  }

  disp <- nodes
  if (!is.null(labels)) {
    if (isTRUE(labels)) {
      disp <- gsub("_", " ", nodes, fixed = TRUE)
    } else if (is.character(labels) && !is.null(names(labels))) {
      hit <- match(nodes, names(labels))
      disp[!is.na(hit)] <- as.character(labels[hit[!is.na(hit)]])
    } else if (!identical(labels, FALSE)) {
      stop("labels must be NULL, TRUE, FALSE, or a named character vector.")
    }
  }

  info <- data.frame(
    node = nodes,
    label = disp,
    role = roles,
    confounded = nodes %in% conf_anc,
    latent = is_lat,
    modifiable = modifiable,
    stringsAsFactors = FALSE
  )

  if (n == 0L) {
    info$x <- numeric(0)
    info$y <- numeric(0)
    return(info)
  }

  topo_obs <- capre_topological_order(dag, observed_only = TRUE)
  obs_main <- setdiff(topo_obs, info$node[info$role %in% c("sink", "outcome")])

  rank_map <- stats::setNames(integer(n), nodes)
  for (nd in obs_main) {
    pa <- intersect(capre_parents(dag, nd, observed_only = TRUE), obs_main)
    rank_map[[nd]] <- if (length(pa)) max(rank_map[pa]) + 1L else 0L
  }
  max_main <- if (length(obs_main)) max(rank_map[obs_main]) else 0L
  out_rank <- if (length(obs_main)) max_main + 1L else 1L

  if (!is.null(outcome)) {
    rank_map[[outcome]] <- out_rank
    for (nd in obs_main) {
      pa_obs <- capre_parents(dag, nd, observed_only = TRUE)
      ch_obs <- capre_children(dag, nd, observed_only = TRUE)
      if (!length(pa_obs) && identical(ch_obs, outcome) &&
          info$role[info$node == nd] %in% c("baseline", "locked")) {
        rank_map[[nd]] <- max(0L, out_rank - 1L)
      }
    }
  }

  sinks <- info$node[info$role == "sink"]
  for (sk in sinks) rank_map[[sk]] <- out_rank

  x_coord <- stats::setNames(numeric(n), nodes)
  y_coord <- stats::setNames(numeric(n), nodes)

  obs_non_sink <- info$node[!info$latent & info$role != "sink"]
  cols <- sort(unique(rank_map[obs_non_sink]))

  for (rk in cols) {
    members <- obs_non_sink[rank_map[obs_non_sink] == rk]
    role_pri <- match(info$role[match(members, info$node)],
                      c("lever", "mediator", "outcome", "baseline", "locked"), nomatch = 9L)
    members <- members[order(role_pri, members)]
    k <- length(members)
    ys <- if (k == 1L) 0 else rev(seq(-(k - 1) / 2, (k - 1) / 2, length.out = k)) * y_gap
    for (j in seq_along(members)) {
      x_coord[[members[[j]]]] <- rk * x_gap
      y_coord[[members[[j]]]] <- ys[[j]]
    }
  }

  if (length(cols) > 1L) {
    for (iter in 1:4) {
      sweep_cols <- if (iter %% 2L == 1L) cols else rev(cols)
      for (rk in sweep_cols) {
        members <- obs_non_sink[rank_map[obs_non_sink] == rk]
        if (rk == 0L && iter == 1L) next
        bary <- vapply(members, function(nd) {
          pa <- intersect(capre_parents(dag, nd, observed_only = TRUE), obs_non_sink)
          ch <- intersect(capre_children(dag, nd, observed_only = TRUE), obs_non_sink)
          if (length(pa) && length(ch)) {
            0.65 * mean(y_coord[pa]) + 0.35 * mean(y_coord[ch])
          } else if (length(pa)) {
            mean(y_coord[pa])
          } else if (length(ch)) {
            mean(y_coord[ch])
          } else {
            y_coord[[nd]]
          }
        }, numeric(1))

        role_pri <- match(info$role[match(members, info$node)],
                          c("lever", "mediator", "outcome", "baseline", "locked"), nomatch = 9L)
        is_base <- info$role[match(members, info$node)] %in% c("baseline", "locked")
        bary[is_base] <- bary[is_base] - y_gap * 1.15

        ord <- order(-bary, role_pri, members)
        members <- members[ord]
        bary <- bary[ord]
        k <- length(members)
        if (k == 1L) {
          y_coord[[members[[1L]]]] <- bary[[1L]]
        } else {
          ys <- bary
          for (j in 2:k) {
            if (ys[[j - 1L]] - ys[[j]] < y_gap) ys[[j]] <- ys[[j - 1L]] - y_gap
          }
          ys <- ys - mean(ys) + mean(bary)
          for (j in seq_along(members)) y_coord[[members[[j]]]] <- ys[[j]]
        }
      }
    }
  }

  if (length(obs_non_sink)) {
    mid_y <- mean(range(y_coord[obs_non_sink]))
    y_coord[obs_non_sink] <- y_coord[obs_non_sink] - mid_y
  }

  top_obs_y <- if (length(obs_non_sink)) max(y_coord[obs_non_sink]) else 0

  if (length(sinks) > 0L) {
    out_y <- if (!is.null(outcome)) y_coord[[outcome]] else 0
    sink_low_y <- max(top_obs_y + y_gap * 0.55, out_y + y_gap * 1.35)
    for (j in seq_along(sinks)) {
      sk <- sinks[[j]]
      x_coord[[sk]] <- out_rank * x_gap
      y_coord[[sk]] <- sink_low_y + (length(sinks) - j) * (y_gap * 0.85)
    }
  }

  latents <- info$node[info$latent]
  if (length(latents) > 0L) {
    lat_top_y <- max(c(top_obs_y + y_gap * 1.45,
                       if (length(sinks)) max(y_coord[sinks]) + y_gap * 0.15 else -Inf))
    lat_xs <- vapply(latents, function(u) {
      ch <- setdiff(capre_children(dag, u, observed_only = FALSE), latents)
      if (length(ch)) mean(x_coord[ch]) else (out_rank * x_gap) / 2
    }, numeric(1))
    # Keep comfortable horizontal span before rightmost sink/outcome column
    if (length(sinks) > 0L && out_rank >= 1L) {
      lat_xs <- pmin(lat_xs, (out_rank - 0.92) * x_gap)
    }
    ord_l <- order(lat_xs, latents)
    latents <- latents[ord_l]
    lat_xs <- lat_xs[ord_l]
    if (length(latents) > 1L) {
      for (j in 2:length(lat_xs)) {
        if (lat_xs[[j]] - lat_xs[[j - 1L]] < x_gap * 0.85) {
          lat_xs[[j]] <- lat_xs[[j - 1L]] + x_gap * 0.85
        }
      }
    }
    for (j in seq_along(latents)) {
      x_coord[[latents[[j]]]] <- lat_xs[[j]]
      y_coord[[latents[[j]]]] <- lat_top_y + ((j - 1L) %% 2L) * (y_gap * 0.55)
    }
  }

  info$x <- as.numeric(x_coord[info$node])
  info$y <- as.numeric(y_coord[info$node])
  info
}

capre_to_dagitty <- function(
  dag,
  outcome = NULL,
  exposure = NULL,
  price_table = NULL,
  coords = TRUE,
  as_dagitty = FALSE
) {
  if (!inherits(dag, "capre_dag_spec")) stop("Expected a capre_dag_spec object.")
  if (!is.null(outcome)) capre_require_node(dag, outcome)
  if (!is.null(exposure)) {
    for (ex in exposure) capre_require_node(dag, ex)
  }
  lay <- if (isTRUE(coords)) {
    capre_dag_layout(dag, outcome = outcome, price_table = price_table)
  } else {
    NULL
  }
  q_node <- function(nm) {
    if (grepl("^[A-Za-z0-9_.-]+$", nm)) nm else paste0("\"", gsub("\"", "\\\\\"", nm), "\"")
  }
  lines <- "dag {"
  for (nd in dag$nodes) {
    attrs <- character(0)
    if (nd %in% dag$latent_nodes) attrs <- c(attrs, "latent")
    if (!is.null(outcome) && identical(nd, outcome)) attrs <- c(attrs, "outcome")
    if (!is.null(exposure) && nd %in% exposure) attrs <- c(attrs, "exposure")
    if (!is.null(lay)) {
      i <- match(nd, lay$node)
      attrs <- c(attrs, sprintf("pos=\"%.3f,%.3f\"", lay$x[[i]], lay$y[[i]]))
    }
    attr_str <- if (length(attrs)) paste0(" [", paste(attrs, collapse = " "), "]") else ""
    lines <- c(lines, paste0("  ", q_node(nd), attr_str))
  }
  for (i in seq_len(nrow(dag$edges))) {
    lines <- c(lines, paste0("  ", q_node(dag$edges$from[[i]]), " -> ", q_node(dag$edges$to[[i]])))
  }
  lines <- c(lines, "}")
  txt <- paste(lines, collapse = "\n")
  if (isTRUE(as_dagitty)) {
    if (!requireNamespace("dagitty", quietly = TRUE)) {
      stop("Package 'dagitty' is required when as_dagitty = TRUE.")
    }
    return(dagitty::dagitty(txt))
  }
  txt
}

.clip_boundary_pt <- function(x0, y0, dx, dy, hw, hh, is_ellipse = FALSE) {
  if (abs(dx) < 1e-9 && abs(dy) < 1e-9) return(c(x0, y0))
  if (isTRUE(is_ellipse)) {
    t <- 1 / sqrt((dx / hw)^2 + (dy / hh)^2)
  } else {
    tx <- if (abs(dx) > 1e-9) hw / abs(dx) else Inf
    ty <- if (abs(dy) > 1e-9) hh / abs(dy) else Inf
    t <- min(tx, ty)
  }
  c(x0 + dx * t, y0 + dy * t)
}

.curve_box_clearance <- function(px, py, cx, cy, hw, hh) {
  dx <- pmax(0, abs(px - cx) - hw)
  dy <- pmax(0, abs(py - cy) - hh)
  inside <- (abs(px - cx) < hw) & (abs(py - cy) < hh)
  d <- sqrt(dx^2 + dy^2)
  if (any(inside)) {
    pen <- pmin(hw - abs(px[inside] - cx), hh - abs(py[inside] - cy))
    d[inside] <- -pen
  }
  min(d)
}

.pt_polyline_dist <- function(px, py, xs, ys) {
  best <- Inf
  for (k in seq_len(length(xs) - 1L)) {
    vx <- xs[[k + 1L]] - xs[[k]]
    vy <- ys[[k + 1L]] - ys[[k]]
    wx <- px - xs[[k]]
    wy <- py - ys[[k]]
    c1 <- wx * vx + wy * vy
    c2 <- vx * vx + vy * vy
    d <- if (c1 <= 0) {
      sqrt((px - xs[[k]])^2 + (py - ys[[k]])^2)
    } else if (c2 <= c1) {
      sqrt((px - xs[[k + 1L]])^2 + (py - ys[[k + 1L]])^2)
    } else {
      b <- c1 / c2
      sqrt((px - (xs[[k]] + b * vx))^2 + (py - (ys[[k]] + b * vy))^2)
    }
    if (d < best) best <- d
  }
  best
}

.route_dag_edge <- function(iu, iv, lay, prior_routes = list(),
                            pad_start = 0.06, pad_end = 0.10, n_pts = 36L) {
  ux <- lay$x[[iu]]; uy <- lay$y[[iu]]
  vx <- lay$x[[iv]]; vy <- lay$y[[iv]]
  dx <- vx - ux; dy <- vy - uy
  len <- sqrt(dx^2 + dy^2)
  if (len < 1e-9) return(data.frame(x = c(ux, vx), y = c(uy, vy)))
  nx <- -dy / len; ny <- dx / len

  others <- setdiff(seq_len(nrow(lay)), c(iu, iv))
  cand_bend <- c(0, 0.30, -0.30, 0.60, -0.60, 1.00, -1.00, 1.45, -1.45, 1.95, -1.95, 2.50, -2.50)
  ts <- seq(0, 1, length.out = n_pts)

  best_pts <- NULL
  best_score <- -Inf
  for (b in cand_bend) {
    cx_mid <- (ux + vx) / 2 + b * nx
    cy_mid <- (uy + vy) / 2 + b * ny
    p1 <- .clip_boundary_pt(ux, uy, cx_mid - ux, cy_mid - uy,
                            lay$hw[[iu]] + pad_start, lay$hh[[iu]] + pad_start, lay$latent[[iu]])
    p2 <- .clip_boundary_pt(vx, vy, cx_mid - vx, cy_mid - vy,
                            lay$hw[[iv]] + pad_end, lay$hh[[iv]] + pad_end, lay$latent[[iv]])
    bx <- (1 - ts)^2 * p1[[1L]] + 2 * (1 - ts) * ts * cx_mid + ts^2 * p2[[1L]]
    by <- (1 - ts)^2 * p1[[2L]] + 2 * (1 - ts) * ts * cy_mid + ts^2 * p2[[2L]]

    min_c <- Inf
    for (k in others) {
      ck <- .curve_box_clearance(bx, by, lay$x[[k]], lay$y[[k]],
                                 lay$hw[[k]] + 0.12, lay$hh[[k]] + 0.12)
      if (ck < min_c) min_c <- ck
    }
    if (b == 0 && min_c >= 0) {
      return(data.frame(x = c(p1[[1L]], p2[[1L]]), y = c(p1[[2L]], p2[[2L]])))
    }
    # Slightly separate curved arcs from previously routed curved arcs
    sep_pen <- 0
    if (b != 0 && length(prior_routes) > 0L) {
      mid_x <- bx[[18L]]; mid_y <- by[[18L]]
      d_pr <- min(vapply(prior_routes, function(pr) {
        .pt_polyline_dist(mid_x, mid_y, pr$x, pr$y)
      }, numeric(1)))
      if (d_pr < 0.25) sep_pen <- 0.15 * (0.25 - d_pr)
    }
    score <- min_c - 0.06 * abs(b) - sep_pen
    if (score > best_score) {
      best_score <- score
      best_pts <- if (b == 0) {
        data.frame(x = c(p1[[1L]], p2[[1L]]), y = c(p1[[2L]], p2[[2L]]))
      } else {
        data.frame(x = bx, y = by)
      }
      if (min_c >= 0.08 && sep_pen == 0) break
    }
  }
  best_pts
}

capre_plot_dag <- function(
  dag,
  outcome = NULL,
  price_table = NULL,
  scm = NULL,
  edge_labels = NULL,
  labels = NULL,
  budget = Inf,
  show_legend = TRUE,
  text_size = 3.4,
  engine = c("auto", "ggplot2", "grid")
) {
  engine <- match.arg(engine)
  use_gg <- if (engine == "auto") {
    requireNamespace("ggplot2", quietly = TRUE)
  } else if (engine == "ggplot2") {
    if (!requireNamespace("ggplot2", quietly = TRUE)) {
      stop("Package 'ggplot2' is required when engine = 'ggplot2'.")
    }
    TRUE
  } else {
    FALSE
  }

  lay <- capre_dag_layout(
    dag,
    outcome = outcome,
    price_table = price_table,
    budget = budget,
    labels = labels
  )
  if (!nrow(lay)) stop("Cannot plot an empty capre_dag_spec.")

  char_w <- 0.090 * (text_size / 3.4)
  lay$hw <- pmax(0.76, 0.30 + nchar(lay$label) * char_w / 2)
  lay$hh <- rep(0.28 * (text_size / 3.4), nrow(lay))

  ed <- dag$edges
  ed$key <- paste0(ed$from, "->", ed$to)
  ed$edge_label <- rep(NA_character_, nrow(ed))

  if (!is.null(scm)) {
    if (!inherits(scm, "capre_scm")) stop("scm must be NULL or a capre_scm object.")
    for (i in seq_len(nrow(ed))) {
      u <- ed$from[[i]]; v <- ed$to[[i]]
      cf <- scm$coefs[[v]]
      if (!is.null(cf)) {
        if (identical(scm$method, "ridge") && u %in% names(cf$beta)) {
          ed$edge_label[[i]] <- sprintf("%+.2f", cf$beta[[u]])
        } else if (identical(scm$method, "spline")) {
          cols_u <- grep(paste0("^\\Q", u, "\\E($|__sp)"), names(cf$beta), perl = TRUE)
          if (length(cols_u) == 1L) {
            ed$edge_label[[i]] <- sprintf("%+.2f", cf$beta[[cols_u]])
          } else if (length(cols_u) > 1L) {
            ed$edge_label[[i]] <- "spline"
          }
        }
      }
    }
  }

  if (!is.null(edge_labels)) {
    if (is.character(edge_labels) && !is.null(names(edge_labels))) {
      nm_clean <- gsub("\\s+", "", names(edge_labels))
      hit <- match(ed$key, nm_clean)
      ed$edge_label[!is.na(hit)] <- as.character(edge_labels[hit[!is.na(hit)]])
    } else if (is.data.frame(edge_labels) && all(c("from", "to", "label") %in% names(edge_labels))) {
      k2 <- paste0(trimws(edge_labels$from), "->", trimws(edge_labels$to))
      hit <- match(ed$key, k2)
      ed$edge_label[!is.na(hit)] <- as.character(edge_labels$label[hit[!is.na(hit)]])
    } else {
      stop("edge_labels must be NULL, a named character vector ('from->to'), or a data.frame(from, to, label).")
    }
  }

  idx_u <- match(ed$from, lay$node)
  idx_v <- match(ed$to, lay$node)
  ed$is_latent_edge <- lay$latent[idx_u] | lay$latent[idx_v]
  ed$to_sink <- lay$role[idx_v] == "sink"
  ed$edge_col <- ifelse(ed$is_latent_edge, "#7f8682",
                        ifelse(ed$to_sink, "#a83a10", "#075d65"))

  routes <- vector("list", nrow(ed))
  for (i in seq_len(nrow(ed))) {
    pts <- .route_dag_edge(idx_u[[i]], idx_v[[i]], lay, prior_routes = routes[seq_len(i - 1L)])
    pts$edge_id <- i
    routes[[i]] <- pts
  }
  paths_df <- if (length(routes)) do.call(rbind, routes) else data.frame(x = numeric(0), y = numeric(0))

  has_lbl <- which(!is.na(ed$edge_label) & nzchar(ed$edge_label))
  ed$lx <- numeric(nrow(ed))
  ed$ly <- numeric(nrow(ed))
  placed_pts <- matrix(numeric(0), ncol = 2L)
  t_grid <- c(0.50, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74)

  for (i in has_lbl) {
    pts_i <- routes[[i]]
    m <- nrow(pts_i)
    lbl_hw <- 0.10 + nchar(ed$edge_label[[i]]) * (0.072 * text_size / 3.4) / 2
    lbl_hh <- 0.16 * (text_size / 3.4)
    best_score <- -Inf
    best_xy <- c(mean(pts_i$x), mean(pts_i$y))
    for (tt in t_grid) {
      if (m == 2L) {
        px <- pts_i$x[[1L]] + tt * (pts_i$x[[2L]] - pts_i$x[[1L]])
        py <- pts_i$y[[1L]] + tt * (pts_i$y[[2L]] - pts_i$y[[1L]])
      } else {
        idx_t <- max(1L, min(m, round(1 + tt * (m - 1))))
        px <- pts_i$x[[idx_t]]
        py <- pts_i$y[[idx_t]]
      }
      d_other <- Inf
      for (j in seq_len(nrow(ed))) {
        if (j == i) next
        dj <- .pt_polyline_dist(px, py, routes[[j]]$x, routes[[j]]$y) - 0.12
        if (dj < d_other) d_other <- dj
      }
      dx_n <- pmax(0, abs(px - lay$x) - (lay$hw + lbl_hw + 0.05))
      dy_n <- pmax(0, abs(py - lay$y) - (lay$hh + lbl_hh + 0.05))
      overlap_n <- (abs(px - lay$x) < (lay$hw + lbl_hw + 0.05)) &
                   (abs(py - lay$y) < (lay$hh + lbl_hh + 0.05))
      d_nodes <- min(ifelse(overlap_n, -1.0, sqrt(dx_n^2 + dy_n^2)))
      d_placed <- if (nrow(placed_pts) > 0L) {
        min(sqrt((px - placed_pts[, 1L])^2 + (py - placed_pts[, 2L])^2)) - 0.35
      } else {
        Inf
      }
      score <- min(d_other, d_nodes * 1.5, d_placed) - 0.14 * abs(tt - 0.50)
      if (score > best_score) {
        best_score <- score
        best_xy <- c(px, py)
      }
    }
    ed$lx[[i]] <- best_xy[[1L]]
    ed$ly[[i]] <- best_xy[[2L]]
    placed_pts <- rbind(placed_pts, best_xy)
  }

  role_labels <- c(
    lever    = "Actionable lever",
    mediator = "Confounded / endogenous mediator",
    baseline = "Baseline / chronic",
    locked   = "Locked ancestor",
    sink     = "Excluded sink (non-ancestor)",
    latent   = "Unmeasured (latent)",
    outcome  = "Outcome"
  )
  if (any(lay$role == "mediator") && all(lay$confounded[lay$role == "mediator"])) {
    role_labels[["mediator"]] <- "Confounded mediator"
  } else if (any(lay$role == "mediator") && !any(lay$confounded[lay$role == "mediator"])) {
    role_labels[["mediator"]] <- "Mediator"
  }

  role_stroke <- c(
    lever    = "#075d65",
    mediator = "#17365d",
    baseline = "#5b6461",
    locked   = "#5b6461",
    sink     = "#a83a10",
    latent   = "#7f8682",
    outcome  = "#242a29"
  )
  role_fill <- c(
    lever    = "#eef7f7",
    mediator = "#eef2f8",
    baseline = "#f5f6f5",
    locked   = "#f5f6f5",
    sink     = "#fbefe8",
    latent   = "#ffffff",
    outcome  = "#242a29"
  )
  role_text <- c(
    lever    = "#074349",
    mediator = "#17365d",
    baseline = "#2f3634",
    locked   = "#2f3634",
    sink     = "#8f2f0b",
    latent   = "#5d6460",
    outcome  = "#ffffff"
  )

  present_roles <- intersect(names(role_labels), unique(lay$role))
  lay$role_f <- factor(lay$role, levels = present_roles, labels = role_labels[present_roles])

  poly_list <- lapply(seq_len(nrow(lay)), function(i) {
    cx <- lay$x[[i]]; cy <- lay$y[[i]]
    hw <- lay$hw[[i]]; hh <- lay$hh[[i]]
    if (lay$latent[[i]]) {
      th <- seq(0, 2 * pi, length.out = 64L)
      px <- cx + hw * cos(th)
      py <- cy + hh * sin(th)
    } else {
      r <- min(0.08, hw * 0.25, hh * 0.35)
      angles <- list(seq(0, pi / 2, length.out = 8L),
                     seq(pi / 2, pi, length.out = 8L),
                     seq(pi, 3 * pi / 2, length.out = 8L),
                     seq(3 * pi / 2, 2 * pi, length.out = 8L))
      centers <- list(c(cx + hw - r, cy + hh - r),
                      c(cx - hw + r, cy + hh - r),
                      c(cx - hw + r, cy - hh + r),
                      c(cx + hw - r, cy - hh + r))
      px <- unlist(Map(function(cc, ang) cc[[1L]] + r * cos(ang), centers, angles))
      py <- unlist(Map(function(cc, ang) cc[[2L]] + r * sin(ang), centers, angles))
    }
    data.frame(
      id = lay$node[[i]],
      role = lay$role[[i]],
      role_f = lay$role_f[[i]],
      latent = lay$latent[[i]],
      px = px,
      py = py,
      stringsAsFactors = FALSE
    )
  })
  polys <- do.call(rbind, poly_list)

  all_x <- c(lay$x - lay$hw, lay$x + lay$hw, paths_df$x)
  all_y <- c(lay$y - lay$hh, lay$y + lay$hh, paths_df$y)
  xlim <- range(all_x) + c(-0.25, 0.25)
  ylim <- range(all_y) + c(-0.25, 0.25)

  if (!use_gg) {
    grid::grid.newpage()
    vp <- grid::viewport(
      width = grid::unit(0.94, "npc"),
      height = grid::unit(0.90, "npc"),
      xscale = xlim,
      yscale = ylim
    )
    grid::pushViewport(vp)
    for (i in seq_len(nrow(ed))) {
      pts_i <- routes[[i]]
      grid::grid.lines(
        x = grid::unit(pts_i$x, "native"),
        y = grid::unit(pts_i$y, "native"),
        gp = grid::gpar(
          col = ed$edge_col[[i]],
          lwd = if (ed$is_latent_edge[[i]]) 1.3 else 1.6,
          lty = if (ed$is_latent_edge[[i]]) "dashed" else "solid"
        ),
        arrow = grid::arrow(type = "closed", length = grid::unit(2.1, "mm"), angle = 22)
      )
    }
    for (i in has_lbl) {
      grid::grid.rect(
        x = grid::unit(ed$lx[[i]], "native"),
        y = grid::unit(ed$ly[[i]], "native"),
        width = grid::unit(nchar(ed$edge_label[[i]]) * 2.0 + 2.5, "mm"),
        height = grid::unit(4.2, "mm"),
        gp = grid::gpar(fill = "#ffffff", col = NA)
      )
      grid::grid.text(
        label = ed$edge_label[[i]],
        x = grid::unit(ed$lx[[i]], "native"),
        y = grid::unit(ed$ly[[i]], "native"),
        gp = grid::gpar(
          col = if (ed$is_latent_edge[[i]]) "#5d6460" else "#075d65",
          fontsize = text_size * 2.5,
          fontface = "bold",
          fontfamily = "mono"
        )
      )
    }
    for (i in seq_len(nrow(lay))) {
      sub_p <- polys[polys$id == lay$node[[i]], , drop = FALSE]
      rk <- lay$role[[i]]
      grid::grid.polygon(
        x = grid::unit(sub_p$px, "native"),
        y = grid::unit(sub_p$py, "native"),
        gp = grid::gpar(
          fill = role_fill[[rk]],
          col = role_stroke[[rk]],
          lwd = 1.5,
          lty = if (lay$latent[[i]]) "dashed" else "solid"
        )
      )
      grid::grid.text(
        label = lay$label[[i]],
        x = grid::unit(lay$x[[i]], "native"),
        y = grid::unit(lay$y[[i]], "native"),
        gp = grid::gpar(col = role_text[[rk]], fontsize = text_size * 2.8, fontface = "bold")
      )
    }
    grid::popViewport()
    return(invisible(lay))
  }

  .data <- ggplot2::.data
  p <- ggplot2::ggplot()

  for (i in seq_len(nrow(ed))) {
    pts_i <- routes[[i]]
    p <- p + ggplot2::geom_path(
      data = pts_i,
      ggplot2::aes(x = .data$x, y = .data$y),
      colour = ed$edge_col[[i]],
      linewidth = if (ed$is_latent_edge[[i]]) 0.52 else 0.62,
      linetype = if (ed$is_latent_edge[[i]]) "22" else "solid",
      arrow = grid::arrow(
        type = "closed",
        length = grid::unit(if (ed$is_latent_edge[[i]]) 2.0 else 2.25, "mm"),
        angle = 22
      )
    )
  }

  if (length(has_lbl) > 0L) {
    ed_lbl <- ed[has_lbl, , drop = FALSE]
    lbl_args <- list(
      data = ed_lbl,
      mapping = ggplot2::aes(x = .data$lx, y = .data$ly, label = .data$edge_label),
      fill = "#ffffff",
      colour = ifelse(ed_lbl$is_latent_edge, "#5d6460", "#075d65"),
      label.padding = grid::unit(0.14, "lines"),
      size = text_size * 0.84,
      fontface = "bold",
      family = "mono",
      show.legend = FALSE
    )
    if (utils::packageVersion("ggplot2") >= "3.5.0") {
      lbl_args$linewidth <- 0
    } else {
      lbl_args$label.size <- 0
    }
    p <- p + do.call(ggplot2::geom_label, lbl_args)
  }

  polys_solid <- polys[!polys$latent, , drop = FALSE]
  polys_dash  <- polys[polys$latent, , drop = FALSE]
  if (nrow(polys_solid) > 0L) {
    p <- p + ggplot2::geom_polygon(
      data = polys_solid,
      ggplot2::aes(x = .data$px, y = .data$py, group = .data$id,
                   fill = .data$role_f, colour = .data$role_f),
      linewidth = 0.65
    )
  }
  if (nrow(polys_dash) > 0L) {
    p <- p + ggplot2::geom_polygon(
      data = polys_dash,
      ggplot2::aes(x = .data$px, y = .data$py, group = .data$id,
                   fill = .data$role_f, colour = .data$role_f),
      linewidth = 0.60,
      linetype = "22"
    )
  }

  lay$txt_col <- unname(role_text[lay$role])
  p +
    ggplot2::geom_text(
      data = lay,
      ggplot2::aes(x = .data$x, y = .data$y, label = .data$label),
      colour = lay$txt_col,
      size = text_size,
      fontface = "bold",
      show.legend = FALSE
    ) +
    ggplot2::scale_fill_manual(
      name = NULL,
      values = stats::setNames(role_fill[present_roles], role_labels[present_roles]),
      drop = FALSE
    ) +
    ggplot2::scale_colour_manual(
      name = NULL,
      values = stats::setNames(role_stroke[present_roles], role_labels[present_roles]),
      drop = FALSE
    ) +
    ggplot2::coord_fixed(ratio = 1, xlim = xlim, ylim = ylim, clip = "off") +
    ggplot2::theme_void(base_size = 11) +
    ggplot2::theme(
      plot.background = ggplot2::element_rect(fill = "#ffffff", colour = NA),
      panel.background = ggplot2::element_rect(fill = "#ffffff", colour = NA),
      legend.position = if (isTRUE(show_legend)) "bottom" else "none",
      legend.direction = "horizontal",
      legend.text = ggplot2::element_text(size = 9.5, colour = "#2f3634"),
      legend.key.size = grid::unit(4.2, "mm"),
      plot.margin = ggplot2::margin(10, 12, 10, 12)
    ) +
    ggplot2::guides(
      fill = ggplot2::guide_legend(nrow = 2, byrow = TRUE),
      colour = ggplot2::guide_legend(nrow = 2, byrow = TRUE)
    )
}

plot.capre_dag_spec <- function(x, ...) {
  capre_plot_dag(x, ...)
}
