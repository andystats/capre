# Numeric designs shared by the predictive and structural models.
.feature_matrix <- function(df, columns) {
  if (!is.data.frame(df) || !is.character(columns) || !length(columns) ||
      anyNA(columns) || anyDuplicated(columns) || !all(columns %in% names(df))) {
    stop("Supply a data frame with all requested, uniquely named feature columns.")
  }
  selected <- df[, columns, drop = FALSE]
  if (!all(vapply(selected, function(x) is.numeric(x) || is.logical(x), logical(1)))) {
    stop("Feature columns must be numeric or logical.")
  }
  x <- as.matrix(selected)
  storage.mode(x) <- "double"
  rownames(x) <- NULL
  if (any(is.infinite(x))) stop("Feature values must be finite or missing.")
  x
}

.check_scalar <- function(x, name, lower = 0, whole = FALSE) {
  if (!is.numeric(x) || length(x) != 1L || !is.finite(x) || x < lower ||
      (whole && x != floor(x))) {
    stop(sprintf("%s must be a single finite %s%s.", name,
                 if (whole) "whole number" else "number",
                 if (is.finite(lower)) sprintf(" of at least %s", format(lower)) else ""),
         call. = FALSE)
  }
}

.with_seed <- function(seed, expr) {
  if (is.null(seed)) return(force(expr))
  .check_scalar(seed, "seed", lower = -Inf, whole = TRUE)
  old <- globalenv()[[".Random.seed"]]
  on.exit({
    if (is.null(old)) {
      rm(".Random.seed", envir = globalenv())
    } else {
      assign(".Random.seed", old, envir = globalenv())
    }
  })
  set.seed(seed)
  force(expr)
}

.spline_specs <- function(x) {
  lapply(seq_len(ncol(x)), function(j) {
    v <- x[, j]
    support <- sort(unique(v))
    if (length(support) < 5L) return(NULL)
    bounds <- range(support)
    interior <- stats::quantile(v, c(1/3, 2/3), names = FALSE)
    # Ties at a boundary or between knots can make the default basis singular.
    if (length(unique(c(bounds, interior))) == 4L) {
      b <- splines::ns(v, df = 3L)
    } else {
      interior <- stats::quantile(support, c(1/3, 2/3), names = FALSE)
      b <- splines::ns(v, knots = interior, Boundary.knots = bounds)
    }
    list(knots = attr(b, "knots"), bounds = attr(b, "Boundary.knots"))
  })
}

.spline_design <- function(x, specs) {
  if (is.null(specs)) return(x)
  pieces <- lapply(seq_len(ncol(x)), function(j) {
    spec <- specs[[j]]
    if (is.null(spec)) return(x[, j, drop = FALSE])
    b <- splines::ns(x[, j], knots = spec$knots, Boundary.knots = spec$bounds)
    colnames(b) <- paste0(colnames(x)[j], ".", seq_len(ncol(b)))
    b
  })
  do.call(cbind, pieces)
}

.impute_matrix <- function(x, medians) {
  missing <- which(is.na(x), arr.ind = TRUE)
  x[missing] <- medians[missing[, 2L]]
  x
}

.standardize <- function(x, fit) {
  x <- .impute_matrix(x, fit$medians)
  sweep(sweep(x, 2L, fit$center, "-"), 2L, fit$scale, "/")
}

.interaction_design <- function(x) {
  pairs <- which(upper.tri(matrix(FALSE, ncol(x), ncol(x))), arr.ind = TRUE)
  products <- x[, pairs[, 1L], drop = FALSE] * x[, pairs[, 2L], drop = FALSE]
  cbind(1, x, products)
}

.ridge_logit <- function(x, y, penalty) {
  # The intercept is free. The log-sum-exp expression stays finite at large logits.
  objective <- function(beta) {
    eta <- drop(x %*% beta)
    sum(pmax(eta, 0) - y * eta + log1p(exp(-abs(eta)))) +
      penalty * sum(beta[-1L]^2) / 2
  }
  gradient <- function(beta) {
    drop(crossprod(x, stats::plogis(x %*% beta) - y)) + penalty * c(0, beta[-1L])
  }
  opt <- stats::optim(c(stats::qlogis(mean(y)), numeric(ncol(x) - 1L)),
                      objective, gradient, method = "BFGS",
                      control = list(maxit = 2000L, reltol = 1e-10))
  if (opt$convergence != 0L) {
    warning("Penalized logistic fit reached iteration limit; returning best iterate.", call. = FALSE)
  }
  opt$par
}

.glm_logit <- function(x, y) {
  fit <- suppressWarnings(stats::glm.fit(x, y, family = stats::binomial()))
  eps <- 10 * .Machine$double.eps
  if (!fit$converged || fit$boundary || any(fit$fitted.values < eps |
                                               fit$fitted.values > 1 - eps)) {
    return(.ridge_logit(x, y, penalty = 0.1))
  }
  beta <- fit$coefficients
  beta[is.na(beta)] <- 0
  beta
}

.quantile_bins <- function(x, cuts) {
  bins <- matrix(0, nrow(x), ncol(x))
  for (j in seq_len(ncol(x))) {
    bins[, j] <- findInterval(x[, j], cuts[[j]], left.open = TRUE)
  }
  bins
}

.fit_learners <- function(x, y) {
  medians <- apply(x, 2L, function(v) {
    if (all(is.na(v))) 0 else stats::median(v, na.rm = TRUE)
  })
  x <- .impute_matrix(x, medians)
  scales <- apply(x, 2L, stats::sd)
  scales[!is.finite(scales) | scales == 0] <- 1
  fit <- list(medians = medians, center = colMeans(x), scale = scales)
  x <- .standardize(x, fit)

  fit$main <- .glm_logit(cbind(1, x), y)
  fit$interactions <- .ridge_logit(.interaction_design(x), y, penalty = 1)
  fit$spline_specs <- .spline_specs(x)
  fit$spline <- .glm_logit(cbind(1, .spline_design(x, fit$spline_specs)), y)

  fit$cuts <- lapply(seq_len(ncol(x)), function(j) {
    v <- x[, j]
    cuts <- unique(stats::quantile(v, c(0.25, 0.5, 0.75), type = 1, names = FALSE))
    cuts[cuts < max(v)]
  })
  fit$bins <- .quantile_bins(x, fit$cuts)
  fit$bin_norm <- rowSums(fit$bins^2)
  fit$y <- y
  fit
}

.smooth_risk <- function(fit, x) {
  bins <- .quantile_bins(x, fit$cuts)
  risk <- numeric(nrow(bins))
  # Limit the size of the query-by-training distance matrix.
  block <- max(1L, floor(1e6 / nrow(fit$bins)))
  for (first in seq.int(1L, nrow(bins), by = block)) {
    idx <- seq.int(first, min(first + block - 1L, nrow(bins)))
    q <- bins[idx, , drop = FALSE]
    d2 <- outer(rowSums(q^2), fit$bin_norm, "+") - 2 * tcrossprod(q, fit$bins)
    w <- exp(-0.5 * d2)
    risk[idx] <- (drop(w %*% fit$y) + mean(fit$y)) / (rowSums(w) + 1)
  }
  risk
}

.learner_risks <- function(fit, x) {
  x <- .standardize(x, fit)
  p <- cbind(
    glm_main = stats::plogis(drop(cbind(1, x) %*% fit$main)),
    ridge_interactions = stats::plogis(drop(.interaction_design(x) %*% fit$interactions)),
    spline_glm = stats::plogis(drop(cbind(1, .spline_design(x, fit$spline_specs)) %*% fit$spline)),
    quantile_smoother = .smooth_risk(fit, x)
  )
  p[] <- pmin(1 - 1e-8, pmax(1e-8, p))
  p
}

.simplex_weights <- function(p, y) {
  # Each column gives the probability its learner assigned to the observed class.
  q <- p
  q[y == 0, ] <- 1 - p[y == 0, , drop = FALSE]
  w <- numeric(ncol(q))
  w[which.max(colMeans(log(q)))] <- 1
  for (iter in seq_len(2000L)) {
    mix <- drop(q %*% w)
    gradient <- -colMeans(q / mix)
    active <- which(w > 0)
    give <- active[which.max(gradient[active])]
    take <- which.min(gradient)
    if (gradient[give] - gradient[take] <= 1e-8) break

    # Minimize the convex loss along a feasible transfer between two learners.
    direction <- q[, take] - q[, give]
    slope <- function(step) -mean(direction / (mix + step * direction))
    limit <- w[give]
    step <- if (slope(limit) <= 0) limit else {
      stats::uniroot(slope, c(0, limit), tol = 1e-13)$root
    }
    w[give] <- w[give] - step
    w[take] <- w[take] + step
  }
  stats::setNames(w / sum(w), colnames(p))
}

.youden_threshold <- function(risk, y) {
  ord <- order(risk, decreasing = TRUE)
  ends <- !duplicated(risk[ord], fromLast = TRUE)
  cases <- sum(y)
  controls <- length(y) - cases
  # This integer-valued numerator also resolves exact ties reproducibly.
  j <- cumsum(y[ord]) * controls - cumsum(1 - y[ord]) * cases
  risk[ord][ends][which.max(j[ends])]
}

capre_superlearner <- function(df, feature_columns, outcome, cv_folds = 5, seed = 42) {
  x <- .feature_matrix(df, feature_columns)
  if (length(outcome) != 1L || !outcome %in% names(df) || outcome %in% feature_columns) {
    stop("Supply one outcome column distinct from the features.")
  }
  y <- df[[outcome]]
  if (!(is.numeric(y) || is.logical(y)) || anyNA(y) || !all(y %in% c(0, 1)) ||
      min(sum(y == 0), sum(y == 1)) < 2L) {
    stop("The binary outcome needs at least two observations of each class (0 and 1).")
  }
  y <- as.numeric(y)
  .check_scalar(cv_folds, "cv_folds", lower = 2, whole = TRUE)
  if (cv_folds > nrow(x)) stop("cv_folds exceeds the number of rows.")
  shuffled <- .with_seed(seed, c(sample(which(y == 0)), sample(which(y == 1))))
  folds <- integer(nrow(x))
  folds[shuffled] <- rep_len(seq_len(cv_folds), nrow(x))

  oof <- matrix(NA_real_, nrow(x), 4L)
  for (fold in seq_len(cv_folds)) {
    test <- folds == fold
    learners <- .fit_learners(x[!test, , drop = FALSE], y[!test])
    pred <- .learner_risks(learners, x[test, , drop = FALSE])
    oof[test, ] <- pred
  }
  colnames(oof) <- colnames(pred)
  weights <- .simplex_weights(oof, y)
  risk <- drop(oof %*% weights)
  structure(list(feature_columns = feature_columns, outcome = outcome,
                 learners = .fit_learners(x, y), weights = weights, fold_id = folds,
                 oof_predictions = oof, oof_risk = risk,
                 oof_log_loss = -mean(ifelse(y == 1, log(risk), log1p(-risk))),
                 oof_youden_threshold = .youden_threshold(risk, y)),
            class = "capre_superlearner")
}

capre_predict_superlearner <- function(sl, newdata) {
  if (!inherits(sl, "capre_superlearner")) stop("Expected a capre_superlearner fit.")
  x <- .feature_matrix(newdata, sl$feature_columns)
  if (!nrow(x)) {
    p <- matrix(numeric(), 0L, length(sl$weights), dimnames = list(NULL, names(sl$weights)))
    return(list(mean_risk = numeric(), model_disagreement = numeric(),
                min_risk = numeric(), max_risk = numeric(), per_learner = p))
  }
  p <- .learner_risks(sl$learners, x)
  risk <- drop(p %*% sl$weights)
  w_disp <- 0.5 * sl$weights + 0.5 / ncol(p)
  mu_disp <- drop(p %*% w_disp)
  disagreement <- sqrt(drop(((p - mu_disp)^2) %*% w_disp))
  list(mean_risk = risk, model_disagreement = disagreement,
       min_risk = apply(p, 1L, min), max_risk = apply(p, 1L, max), per_learner = p)
}

predict.capre_superlearner <- function(object, newdata, ...) {
  capre_predict_superlearner(object, newdata)$mean_risk
}

print.capre_superlearner <- function(x, ...) {
  n_feat <- length(x$feature_columns)
  cat(sprintf("capre_superlearner: %d learners on %d %s, outcome %s\n",
              length(x$weights), n_feat, if (n_feat == 1L) "feature" else "features", x$outcome))
  cat("  Weights:", paste(sprintf("%s = %s", names(x$weights), format(round(x$weights, 3), trim = TRUE)),
                          collapse = ", "), "\n")
  cat(sprintf("  Out-of-fold log loss = %s, Youden cutoff = %s (%d folds)\n",
              format(round(x$oof_log_loss, 4), trim = TRUE),
              format(round(x$oof_youden_threshold, 4), trim = TRUE),
              length(unique(x$fold_id))))
  invisible(x)
}

capre_as_predictor <- function(obj) {
  if (is.function(obj)) return(obj)
  if (inherits(obj, "capre_superlearner")) {
    return(function(newdata) capre_predict_superlearner(obj, newdata)$mean_risk)
  }
  if (inherits(obj, "SuperLearner")) {
    if (!requireNamespace("SuperLearner", quietly = TRUE)) {
      stop("Install SuperLearner to predict from this fitted object.")
    }
    return(function(newdata) {
      if (length(obj$varNames)) newdata <- newdata[, obj$varNames, drop = FALSE]
      as.numeric(stats::predict(obj, newdata = newdata, onlySL = TRUE)$pred)
    })
  }
  stop("Expected a function, capre_superlearner or SuperLearner object.")
}

.overlap_reference <- function(train_df, columns, ridge) {
  .check_scalar(ridge, "ridge")
  x <- .feature_matrix(train_df, columns)
  x <- x[stats::complete.cases(x), , drop = FALSE]
  if (!nrow(x)) stop("Overlap requires a complete training row.")
  center <- colMeans(x)
  x <- sweep(x, 2L, center, "-")
  cov <- crossprod(x) / max(1, nrow(x) - 1)
  diag(cov) <- diag(cov) + ridge
  factor <- tryCatch(chol(cov), error = function(e) {
    stop("Singular overlap covariance. Use a positive ridge.")
  })
  z <- t(backsolve(factor, t(x), transpose = TRUE))
  list(center = center, factor = factor, z = z, half_norm = rowSums(z^2) / 2)
}

.overlap_score <- function(ref, x, bandwidth_scale = 1) {
  z <- t(backsolve(ref$factor, t(sweep(x, 2L, ref$center, "-")), transpose = TRUE))
  vapply(seq_len(nrow(x)), function(i) {
    if (anyNA(z[i, ])) return(NA_real_)
    # The query-only term cancels. Shifting the largest log weight to zero
    # keeps the Kish ratio defined even for queries far beyond the sample.
    log_w <- drop(ref$z %*% z[i, ]) - ref$half_norm
    w <- exp(((log_w - max(log_w)) / bandwidth_scale) / bandwidth_scale)
    sum(w)^2 / sum(w^2)
  }, numeric(1))
}

capre_overlap_ess <- function(train_df, columns, query_df, ridge = 0.01, bandwidth_scale = 1.0) {
  .check_scalar(bandwidth_scale, "bandwidth_scale")
  if (bandwidth_scale == 0) stop("bandwidth_scale must be positive.")
  ref <- .overlap_reference(train_df, columns, ridge)
  .overlap_score(ref, .feature_matrix(query_df, columns), bandwidth_scale)
}
