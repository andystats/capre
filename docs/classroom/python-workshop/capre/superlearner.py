"""Cross-validated SuperLearner ensemble, counterfactual model-dependence
dispersion (in the spirit of King & Zeng, 2006), and Mahalanobis Kish Effective
Sample Size (ESS) covariate-support diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_curve
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import PolynomialFeatures, SplineTransformer, StandardScaler


@dataclass(frozen=True)
class SuperLearnerPrediction:
    """SuperLearner risk estimate paired with inter-learner dispersion."""

    mean_risk: np.ndarray
    model_disagreement: np.ndarray
    min_risk: np.ndarray
    max_risk: np.ndarray
    per_learner_risks: Dict[str, np.ndarray]


def _fit_simplex_logloss_weights(oof_preds: np.ndarray, y: np.ndarray, steps: int = 400) -> np.ndarray:
    """Fit non-negative simplex weights minimizing binary log-loss."""
    k = oof_preds.shape[1]
    eps = 1e-7
    P = np.clip(oof_preds, eps, 1.0 - eps)
    y_vec = y.astype(float)
    w = np.full(k, 1.0 / k, dtype=float)
    lr = 0.25
    for t in range(steps):
        mix = np.clip(P @ w, eps, 1.0 - eps)
        grad = P.T @ ((mix - y_vec) / (mix * (1.0 - mix))) / len(y_vec)
        step_lr = lr / (1.0 + 0.01 * t)
        w = w * np.exp(-step_lr * (grad - np.min(grad)))
        total = float(np.sum(w))
        w = w / total if total > 0 else np.full(k, 1.0 / k)
    return w


class CapreSuperLearner:
    """Cross-validated SuperLearner for smooth-plus-adaptive counterfactual recourse.

    Combines four diverse model families on a shared feature set:
      1. `elastic_glm`    : L2-penalized logistic regression with pairwise interactions
      2. `additive_gam`   : Cubic B-spline GAM (`SplineTransformer` + penalized logistic)
      3. `hist_gbdt`      : Depth-regularized gradient boosted trees (optional monotonicity)
      4. `regularized_rf` : Min-leaf regularized random forest

    Computes inter-learner dispersion `sigma_MD(x')` using a 50/50 blend of
    simplex weights and uniform weights `w_disp = 0.5 * w + 0.5 / M` around its
    own weighted center so `sigma_MD` never degenerates to zero when stacking
    concentrates on one learner, while satisfying Popoviciu's inequality
    `sigma_MD(x') <= 0.5 * (max_m f_m(x') - min_m f_m(x'))`.
    """

    def __init__(
        self,
        feature_columns: Optional[Sequence[str]] = None,
        cv_folds: int = 5,
        monotonic_cst: Optional[Dict[str, int]] = None,
        seed: int = 42,
    ) -> None:
        if int(cv_folds) < 2:
            raise ValueError("cv_folds must be an integer >= 2.")
        self.feature_columns: Optional[List[str]] = list(feature_columns) if feature_columns is not None else None
        self.cv_folds = int(cv_folds)
        self.monotonic_cst = dict(monotonic_cst or {})
        self.seed = int(seed)
        self.learner_names_: List[str] = []
        self.fitted_learners_: Dict[str, object] = {}
        self.weights_: np.ndarray = np.array([], dtype=float)
        self.dispersion_weights_: np.ndarray = np.array([], dtype=float)
        self.cv_logloss_: Dict[str, float] = {}
        self.oof_predictions_: np.ndarray = np.array([], dtype=float)
        self._y_train: np.ndarray = np.array([], dtype=int)

    def _build_library(self, cols: Sequence[str]) -> List[Tuple[str, object]]:
        unknown = set(self.monotonic_cst.keys()) - set(cols)
        if unknown:
            raise ValueError(f"Unknown monotonic_cst feature(s) {sorted(unknown)} not in feature_columns.")
        mono = [int(self.monotonic_cst.get(c, 0)) for c in cols] if self.monotonic_cst else None
        return [
            (
                "elastic_glm",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("scale", StandardScaler()),
                        ("inter", PolynomialFeatures(degree=2, interaction_only=True, include_bias=False)),
                        ("clf", LogisticRegression(C=0.5, max_iter=600, random_state=self.seed)),
                    ]
                ),
            ),
            (
                "additive_gam",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("spline", SplineTransformer(n_knots=4, degree=3, include_bias=False)),
                        ("scale", StandardScaler()),
                        ("clf", LogisticRegression(C=0.8, max_iter=600, random_state=self.seed)),
                    ]
                ),
            ),
            (
                "hist_gbdt",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        (
                            "clf",
                            HistGradientBoostingClassifier(
                                max_depth=3,
                                max_iter=120,
                                min_samples_leaf=20,
                                learning_rate=0.06,
                                monotonic_cst=mono,
                                random_state=self.seed,
                            ),
                        ),
                    ]
                ),
            ),
            (
                "regularized_rf",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        (
                            "clf",
                            RandomForestClassifier(
                                n_estimators=150,
                                min_samples_leaf=15,
                                n_jobs=1,
                                random_state=self.seed,
                            ),
                        ),
                    ]
                ),
            ),
        ]

    def fit(self, X: pd.DataFrame, y: Sequence[int] | pd.Series) -> "CapreSuperLearner":
        if not isinstance(X, pd.DataFrame) or len(X) == 0:
            raise ValueError("CapreSuperLearner.fit requires a non-empty feature DataFrame.")
        y_name = getattr(y, "name", None)
        if self.feature_columns is None:
            cols = [c for c in X.columns if c != y_name]
        else:
            cols = list(self.feature_columns)
            if y_name is not None and y_name in cols:
                raise ValueError(f"Outcome column {y_name!r} must be excluded from feature_columns.")
        if not cols or len(set(cols)) != len(cols) or any(c not in X.columns for c in cols):
            raise ValueError("Supply one or more distinct feature_columns present in X.")
        self.feature_columns = cols

        X_mat = X[cols].to_numpy(dtype=float)
        if np.any(np.isinf(X_mat)):
            raise ValueError("Feature matrix X must not contain infinite values.")

        y_raw = np.asarray(y, dtype=float).ravel()
        if len(y_raw) != len(X_mat):
            raise ValueError("Length of y must match len(X).")
        if np.any(~np.isfinite(y_raw)) or not np.all(np.isin(y_raw, [0.0, 1.0])):
            raise ValueError("Binary outcome y must contain only 0 and 1 without missing values.")
        y_arr = y_raw.astype(int).copy()
        n0 = int(np.sum(y_arr == 0))
        n1 = int(np.sum(y_arr == 1))
        if min(n0, n1) < 2:
            raise ValueError("Binary outcome y needs at least two observations in each class (0 and 1).")
        if min(n0, n1) < self.cv_folds:
            raise ValueError(
                f"cv_folds={self.cv_folds} exceeds minority class count ({min(n0, n1)})."
            )
        self._y_train = y_arr

        library = self._build_library(cols)
        self.learner_names_ = [name for name, _ in library]
        k = len(library)
        oof = np.zeros((len(y_arr), k), dtype=float)
        fold_ids = np.zeros(len(y_arr), dtype=int)

        skf = StratifiedKFold(n_splits=self.cv_folds, shuffle=True, random_state=self.seed)
        for f_id, (tr_idx, va_idx) in enumerate(skf.split(X_mat, y_arr)):
            fold_ids[va_idx] = f_id
            X_tr, y_tr = X_mat[tr_idx], y_arr[tr_idx]
            X_va = X_mat[va_idx]
            for j, (_, base_est) in enumerate(library):
                est = clone(base_est)
                est.fit(X_tr, y_tr)
                oof[va_idx, j] = est.predict_proba(X_va)[:, 1]

        self.weights_ = _fit_simplex_logloss_weights(oof, y_arr)
        self.dispersion_weights_ = 0.5 * self.weights_ + 0.5 / float(k)

        # Leave-one-fold-out simplex meta-weights evaluated on held-out base predictions
        meta_oof = np.zeros(len(y_arr), dtype=float)
        for f_id in range(self.cv_folds):
            tr_mask = fold_ids != f_id
            va_mask = fold_ids == f_id
            w_fold = _fit_simplex_logloss_weights(oof[tr_mask], y_arr[tr_mask], steps=250)
            meta_oof[va_mask] = oof[va_mask] @ w_fold

        self.oof_predictions_ = meta_oof
        self.cv_logloss_ = {
            name: float(log_loss(y_arr, np.clip(oof[:, j], 1e-7, 1.0 - 1e-7)))
            for j, name in enumerate(self.learner_names_)
        }
        self.cv_logloss_["superlearner"] = float(
            log_loss(y_arr, np.clip(self.oof_predictions_, 1e-7, 1.0 - 1e-7))
        )

        self.fitted_learners_ = {}
        for name, base_est in library:
            est = clone(base_est)
            est.fit(X_mat, y_arr)
            self.fitted_learners_[name] = est
        return self

    def predict_with_dispersion(self, X: pd.DataFrame) -> SuperLearnerPrediction:
        if not self.fitted_learners_ or self.feature_columns is None:
            raise RuntimeError("CapreSuperLearner must be fitted before calling predict_with_dispersion.")
        if len(X) == 0:
            empty = np.array([], dtype=float)
            return SuperLearnerPrediction(
                mean_risk=empty,
                model_disagreement=empty,
                min_risk=empty,
                max_risk=empty,
                per_learner_risks={name: empty.copy() for name in self.learner_names_},
            )
        X_mat = X[self.feature_columns].to_numpy(dtype=float)
        if np.any(np.isinf(X_mat)):
            raise ValueError("Query DataFrame X must not contain infinite values.")
        per_learner: Dict[str, np.ndarray] = {}
        cols_list: List[np.ndarray] = []
        for name in self.learner_names_:
            p = np.asarray(self.fitted_learners_[name].predict_proba(X_mat)[:, 1], dtype=float)
            per_learner[name] = p
            cols_list.append(p)
        P = np.column_stack(cols_list)
        mean_risk = P @ self.weights_
        disp_center = P @ self.dispersion_weights_
        diff_sq = (P - disp_center[:, None]) ** 2
        disagreement = np.sqrt(np.maximum(0.0, diff_sq @ self.dispersion_weights_))
        return SuperLearnerPrediction(
            mean_risk=mean_risk,
            model_disagreement=disagreement,
            min_risk=np.min(P, axis=1),
            max_risk=np.max(P, axis=1),
            per_learner_risks=per_learner,
        )

    def predict_risk(self, X: pd.DataFrame) -> np.ndarray:
        return self.predict_with_dispersion(X).mean_risk

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        p1 = self.predict_risk(X)
        return np.column_stack([1.0 - p1, p1])

    def oof_youden_threshold(self) -> float:
        """Return cross-fitted out-of-fold Youden J optimal risk threshold."""
        if self.oof_predictions_.size == 0:
            raise RuntimeError("Fit CapreSuperLearner before requesting oof_youden_threshold.")
        fpr, tpr, thr = roc_curve(self._y_train, self.oof_predictions_)
        finite_mask = np.isfinite(thr)
        if not np.any(finite_mask):
            return float(np.clip(np.mean(self._y_train), 1e-6, 1.0 - 1e-6))
        fpr_f, tpr_f, thr_f = fpr[finite_mask], tpr[finite_mask], thr[finite_mask]
        best_idx = int(np.argmax(tpr_f - fpr_f))
        return float(thr_f[best_idx])

    def summary_dict(self) -> Dict[str, object]:
        return {
            "weights": {
                name: round(float(w), 4)
                for name, w in zip(self.learner_names_, self.weights_)
            },
            "cv_logloss": {k: round(v, 5) for k, v in self.cv_logloss_.items()},
        }


class MahalanobisOverlapIndex:
    """Mahalanobis Gaussian-kernel Kish Effective Sample Size (ESS) covariate-support index."""

    def __init__(self, columns: Sequence[str], ridge: float = 1e-2, max_ref: int = 2500, seed: int = 42) -> None:
        if not columns:
            raise ValueError("MahalanobisOverlapIndex requires at least one column.")
        if not math.isfinite(float(ridge)) or float(ridge) < 0:
            raise ValueError("ridge must be finite and non-negative.")
        if int(max_ref) < 1:
            raise ValueError("max_ref must be >= 1.")
        self.columns = list(columns)
        self.ridge = float(ridge)
        self.max_ref = int(max_ref)
        self.seed = int(seed)
        self.n_ref_: int = 0
        self._medians: np.ndarray = np.array([], dtype=float)
        self._ref_white: np.ndarray = np.array([], dtype=float)
        self._ref_half_norm2: np.ndarray = np.array([], dtype=float)
        self._mean: np.ndarray = np.array([], dtype=float)
        self._whitener: np.ndarray = np.array([], dtype=float)
        self._dim: int = 1

    def fit(self, df: pd.DataFrame) -> "MahalanobisOverlapIndex":
        if not isinstance(df, pd.DataFrame) or len(df) == 0:
            raise ValueError("MahalanobisOverlapIndex.fit requires a non-empty DataFrame.")
        sub = df[self.columns].copy()
        meds: List[float] = []
        for c in self.columns:
            vals = sub[c].to_numpy(dtype=float)
            if np.any(np.isinf(vals)):
                raise ValueError(f"Column {c!r} contains infinite values in MahalanobisOverlapIndex.fit.")
            med = float(np.nanmedian(vals)) if not np.all(np.isnan(vals)) else 0.0
            meds.append(med)
            sub[c] = sub[c].fillna(med)
        self._medians = np.asarray(meds, dtype=float)
        X = sub.to_numpy(dtype=float)
        if len(X) > self.max_ref:
            rng = np.random.default_rng(self.seed)
            X = X[rng.choice(len(X), size=self.max_ref, replace=False)]
        self.n_ref_ = len(X)
        self._dim = max(1, X.shape[1])
        self._mean = np.mean(X, axis=0)
        Xc = X - self._mean
        cov = np.cov(Xc, rowvar=False) if len(X) > 1 else np.eye(self._dim)
        if cov.ndim == 0:
            cov = np.array([[float(cov)]], dtype=float)
        diag_scale = np.maximum(1e-6, np.diag(cov))
        cov_reg = cov + self.ridge * np.diag(diag_scale)
        eigvals, eigvecs = np.linalg.eigh(cov_reg)
        inv_sqrt = eigvecs @ np.diag(1.0 / np.sqrt(np.maximum(eigvals, 1e-8))) @ eigvecs.T
        self._whitener = inv_sqrt
        self._ref_white = Xc @ self._whitener
        self._ref_half_norm2 = 0.5 * np.sum(self._ref_white ** 2, axis=1)
        return self

    def ess_batch(self, query_df: pd.DataFrame, bandwidth_scale: float = 0.35) -> np.ndarray:
        """Compute numerically stabilized Kish ESS = (sum w_i)^2 / sum(w_i^2) in [1, n_ref]."""
        if self._ref_white.size == 0:
            raise RuntimeError("MahalanobisOverlapIndex must be fitted before calling ess_batch.")
        bw = float(bandwidth_scale)
        if not math.isfinite(bw) or bw <= 0:
            raise ValueError("bandwidth_scale must be finite and strictly positive.")
        if len(query_df) == 0:
            return np.array([], dtype=float)
        Q = query_df[self.columns].to_numpy(dtype=float).copy()
        if np.any(np.isinf(Q)):
            raise ValueError("Query DataFrame contains infinite values in ess_batch.")
        nan_mask = np.isnan(Q)
        if np.any(nan_mask):
            Q = np.where(nan_mask, self._medians[None, :], Q)
        Qw = (Q - self._mean) @ self._whitener
        # Cancel query-only ||Qw||^2 analytically before row-max subtraction to avoid float64 cancellation
        scale_denom = max(1e-12, float(self._dim) * (bw ** 2))
        ess_out = np.empty(len(Qw), dtype=float)
        block = max(1, int(500_000 // max(1, self.n_ref_)))
        for start in range(0, len(Qw), block):
            q_chunk = Qw[start : start + block]
            log_w = (q_chunk @ self._ref_white.T - self._ref_half_norm2[None, :]) / scale_denom
            log_w = log_w - np.max(log_w, axis=1, keepdims=True)
            W = np.exp(np.maximum(log_w, -500.0))
            sum_w = np.sum(W, axis=1)
            sum_w2 = np.sum(W ** 2, axis=1)
            ess_out[start : start + len(q_chunk)] = (sum_w ** 2) / np.maximum(sum_w2, 1e-18)
        return ess_out

    def ess_ratio_batch(self, query_df: pd.DataFrame, bandwidth_scale: float = 0.35) -> np.ndarray:
        """Return sample-size-portable ESS fraction ESS(x') / n_ref in (0, 1]."""
        ess = self.ess_batch(query_df, bandwidth_scale=bandwidth_scale)
        return ess / float(max(1, self.n_ref_))
