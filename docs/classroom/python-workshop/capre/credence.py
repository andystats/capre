"""Credence semi-synthetic covariate generator and realism diagnostics for CAPRE.

Adapts the Credence framework (Parikh, Varjao, Xu, & Tchetgen Tchetgen, ICML 2022)
to validate counterfactual recourse algorithms on realistic clinical covariates
with user-seeded causal structural equations and user-seeded modification costs:
  1. Realism half (`CredenceTabularVAE`): Fits a minibatch Tabular Variational
     Autoencoder in pure NumPy (zero GPU/PyTorch dependency) on observed clinical
     covariates without ever seeing outcomes, restoring residual decoder dispersion
     and respecting empirical support bounds and integer/binary types.
  2. Realism verification (`credence_realism_diagnostics`): Evaluates generated vs.
     held-out source covariates via Standardized Mean Differences (SMD), two-sample
     Kolmogorov-Smirnov (KS) distances, and 5-fold cross-validated real-vs.-synthetic
     discriminator AUROC.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler


def _relu(x: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, x)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    z = np.clip(x, -500.0, 500.0)
    return 1.0 / (1.0 + np.exp(-z))


class CredenceTabularVAE:
    """Minibatch Tabular Variational Autoencoder for mixed clinical covariates."""

    def __init__(
        self,
        latent_dim: int = 10,
        hidden_dim: int = 64,
        beta: float = 0.45,
        lr: float = 2e-3,
        epochs: int = 75,
        batch_size: int = 256,
        seed: int = 20261128,
    ) -> None:
        if int(batch_size) < 1 or int(latent_dim) < 1 or int(hidden_dim) < 1 or int(epochs) < 1:
            raise ValueError("latent_dim, hidden_dim, epochs, and batch_size must be positive integers.")
        self.latent_dim = int(latent_dim)
        self.hidden_dim = int(hidden_dim)
        self.beta = float(beta)
        self.lr = float(lr)
        self.epochs = int(epochs)
        self.batch_size = int(batch_size)
        self.seed = int(seed)

        self.columns_: List[str] = []
        self.binary_cols_: List[str] = []
        self.cont_cols_: List[str] = []
        self.integer_cols_: set[str] = set()
        self.cont_bounds_: Dict[str, tuple[float, float]] = {}
        self.cont_mean_: Optional[np.ndarray] = None
        self.cont_sd_: Optional[np.ndarray] = None
        self.cont_resid_sd_: Optional[np.ndarray] = None
        self.params_: Dict[str, np.ndarray] = {}
        self.history_: List[Dict[str, float]] = []

    def fit(
        self,
        df: pd.DataFrame,
        binary_cols: Optional[Sequence[str]] = None,
        integer_cols: Optional[Sequence[str]] = None,
    ) -> "CredenceTabularVAE":
        if not isinstance(df, pd.DataFrame) or len(df) < 2 or len(df.columns) == 0:
            raise ValueError("CredenceTabularVAE.fit requires a DataFrame with >= 2 rows and >= 1 column.")
        rng = np.random.default_rng(self.seed)
        clean = df.copy()
        self.columns_ = list(clean.columns)
        for c in self.columns_:
            vals = clean[c].to_numpy(dtype=float)
            if np.any(np.isinf(vals)):
                raise ValueError(f"Column {c!r} contains infinite values in CredenceTabularVAE.fit.")
            med = float(np.nanmedian(vals)) if not np.all(np.isnan(vals)) else 0.0
            clean[c] = clean[c].fillna(med)

        if binary_cols is None:
            detected_bin = []
            for c in self.columns_:
                u = np.unique(clean[c].to_numpy(dtype=float))
                if len(u) <= 2 and set(u).issubset({0.0, 1.0}):
                    detected_bin.append(c)
            self.binary_cols_ = detected_bin
        else:
            self.binary_cols_ = [c for c in binary_cols if c in clean.columns]

        self.cont_cols_ = [c for c in self.columns_ if c not in set(self.binary_cols_)]
        if integer_cols is None:
            self.integer_cols_ = {
                c for c in self.cont_cols_
                if np.all(np.isclose(clean[c].to_numpy(dtype=float), np.round(clean[c].to_numpy(dtype=float))))
            }
        else:
            self.integer_cols_ = set(integer_cols)

        X_bin = (
            clean[self.binary_cols_].to_numpy(dtype=float)
            if self.binary_cols_
            else np.zeros((len(clean), 0), dtype=float)
        )
        X_cont_raw = (
            clean[self.cont_cols_].to_numpy(dtype=float)
            if self.cont_cols_
            else np.zeros((len(clean), 0), dtype=float)
        )
        for idx, c in enumerate(self.cont_cols_):
            col_v = X_cont_raw[:, idx]
            self.cont_bounds_[c] = (float(np.min(col_v)), float(np.max(col_v)))

        if X_cont_raw.shape[1] > 0:
            self.cont_mean_ = X_cont_raw.mean(axis=0)
            sd = X_cont_raw.std(axis=0, ddof=0)
            self.cont_sd_ = np.where(sd > 1e-9, sd, 1.0)
            Z_cont = (X_cont_raw - self.cont_mean_) / self.cont_sd_
        else:
            self.cont_mean_ = np.zeros(0, dtype=float)
            self.cont_sd_ = np.ones(0, dtype=float)
            Z_cont = X_cont_raw

        XZ = np.hstack([X_bin, Z_cont])
        n_rows, in_dim = XZ.shape
        b_dim = X_bin.shape[1]
        c_dim = Z_cont.shape[1]
        h_dim = self.hidden_dim
        l_dim = self.latent_dim

        def he_init(fan_in: int, fan_out: int) -> np.ndarray:
            return rng.normal(0.0, np.sqrt(2.0 / max(1, fan_in)), size=(fan_in, fan_out))

        params: Dict[str, np.ndarray] = {
            "W_e1": he_init(in_dim, h_dim),
            "b_e1": np.zeros(h_dim),
            "W_mu": he_init(h_dim, l_dim) * 0.5,
            "b_mu": np.zeros(l_dim),
            "W_lv": he_init(h_dim, l_dim) * 0.2,
            "b_lv": np.zeros(l_dim),
            "W_d1": he_init(l_dim, h_dim),
            "b_d1": np.zeros(h_dim),
            "W_out": he_init(h_dim, in_dim) * 0.5,
            "b_out": np.zeros(in_dim),
        }
        m_adam = {k: np.zeros_like(v) for k, v in params.items()}
        v_adam = {k: np.zeros_like(v) for k, v in params.items()}
        step_t = 0
        self.history_ = []

        for ep in range(self.epochs):
            perm = rng.permutation(n_rows)
            ep_recon, ep_kl, n_seen = 0.0, 0.0, 0

            for start in range(0, n_rows, self.batch_size):
                batch = XZ[perm[start : start + self.batch_size]]
                bs = len(batch)
                if bs == 0:
                    continue
                step_t += 1

                # Forward pass
                pre_e1 = batch @ params["W_e1"] + params["b_e1"]
                h_e = _relu(pre_e1)
                mu = h_e @ params["W_mu"] + params["b_mu"]
                logvar = np.clip(h_e @ params["W_lv"] + params["b_lv"], -8.0, 6.0)
                std = np.exp(0.5 * logvar)
                eps = rng.normal(0.0, 1.0, size=mu.shape)
                u = mu + std * eps

                pre_d1 = u @ params["W_d1"] + params["b_d1"]
                h_d = _relu(pre_d1)
                out = h_d @ params["W_out"] + params["b_out"]

                # Losses and output gradients (averaged over batch)
                g_out = np.zeros_like(out)
                recon_loss = 0.0
                if b_dim > 0:
                    logits_b = out[:, :b_dim]
                    target_b = batch[:, :b_dim]
                    probs_b = _sigmoid(logits_b)
                    bce = np.maximum(logits_b, 0.0) - logits_b * target_b + np.log1p(np.exp(-np.abs(logits_b)))
                    recon_loss += float(np.sum(bce)) / bs
                    g_out[:, :b_dim] = (probs_b - target_b) / bs
                if c_dim > 0:
                    pred_c = out[:, b_dim:]
                    target_c = batch[:, b_dim:]
                    diff_c = pred_c - target_c
                    recon_loss += float(np.sum(diff_c ** 2)) / bs
                    g_out[:, b_dim:] = (2.0 * diff_c) / bs

                kl_loss = float(-0.5 * np.sum(1.0 + logvar - mu ** 2 - np.exp(logvar))) / bs
                ep_recon += recon_loss * bs
                ep_kl += kl_loss * bs
                n_seen += bs

                # Backward pass
                grads: Dict[str, np.ndarray] = {}
                grads["W_out"] = h_d.T @ g_out
                grads["b_out"] = np.sum(g_out, axis=0)

                g_hd = g_out @ params["W_out"].T
                g_pre_d1 = g_hd * (pre_d1 > 0.0)
                grads["W_d1"] = u.T @ g_pre_d1
                grads["b_d1"] = np.sum(g_pre_d1, axis=0)

                g_u = g_pre_d1 @ params["W_d1"].T
                g_mu = g_u + (self.beta * mu) / bs
                g_lv = g_u * (0.5 * std * eps) + (0.5 * self.beta * (np.exp(logvar) - 1.0)) / bs

                grads["W_mu"] = h_e.T @ g_mu
                grads["b_mu"] = np.sum(g_mu, axis=0)
                grads["W_lv"] = h_e.T @ g_lv
                grads["b_lv"] = np.sum(g_lv, axis=0)

                g_he = g_mu @ params["W_mu"].T + g_lv @ params["W_lv"].T
                g_pre_e1 = g_he * (pre_e1 > 0.0)
                grads["W_e1"] = batch.T @ g_pre_e1
                grads["b_e1"] = np.sum(g_pre_e1, axis=0)

                # Minibatch Adam step
                b1, b2, eps_a = 0.9, 0.999, 1e-8
                bc1 = 1.0 - b1 ** step_t
                bc2 = 1.0 - b2 ** step_t
                for k in params:
                    g_clip = np.clip(grads[k], -5.0, 5.0)
                    m_adam[k] = b1 * m_adam[k] + (1.0 - b1) * g_clip
                    v_adam[k] = b2 * v_adam[k] + (1.0 - b2) * (g_clip ** 2)
                    m_hat = m_adam[k] / bc1
                    v_hat = v_adam[k] / bc2
                    params[k] -= self.lr * m_hat / (np.sqrt(v_hat) + eps_a)

            self.history_.append({
                "epoch": ep + 1,
                "recon_loss": round(ep_recon / max(1, n_seen), 4),
                "kl_loss": round(ep_kl / max(1, n_seen), 4),
            })

        # Estimate continuous observation residual dispersion from posterior means (Credence fidelity step)
        h_e_all = _relu(XZ @ params["W_e1"] + params["b_e1"])
        mu_all = h_e_all @ params["W_mu"] + params["b_mu"]
        out_all = _relu(mu_all @ params["W_d1"] + params["b_d1"]) @ params["W_out"] + params["b_out"]
        if c_dim > 0:
            resid = Z_cont - out_all[:, b_dim:]
            self.cont_resid_sd_ = np.std(resid, axis=0, ddof=0)
        else:
            self.cont_resid_sd_ = np.zeros(0, dtype=float)

        self.params_ = params
        return self

    def sample(self, n: int, seed: Optional[int] = None) -> pd.DataFrame:
        if not self.params_:
            raise RuntimeError("Call `fit()` before `sample()` on CredenceTabularVAE.")
        if int(n) < 1:
            raise ValueError("n must be >= 1 in CredenceTabularVAE.sample.")
        rng = np.random.default_rng(self.seed + 99 if seed is None else int(seed))
        u = rng.normal(0.0, 1.0, size=(int(n), self.latent_dim))
        h_d = _relu(u @ self.params_["W_d1"] + self.params_["b_d1"])
        out = h_d @ self.params_["W_out"] + self.params_["b_out"]

        b_dim = len(self.binary_cols_)
        c_dim = len(self.cont_cols_)
        cols_out: Dict[str, np.ndarray] = {}

        if b_dim > 0:
            probs = _sigmoid(out[:, :b_dim])
            draws_b = rng.binomial(1, probs).astype(float)
            for idx, col in enumerate(self.binary_cols_):
                cols_out[col] = draws_b[:, idx]

        if c_dim > 0 and self.cont_mean_ is not None and self.cont_sd_ is not None and self.cont_resid_sd_ is not None:
            z_dec = out[:, b_dim:] + rng.normal(0.0, 1.0, size=(int(n), c_dim)) * self.cont_resid_sd_
            x_raw = z_dec * self.cont_sd_ + self.cont_mean_
            for idx, col in enumerate(self.cont_cols_):
                lo, hi = self.cont_bounds_[col]
                vals = np.clip(x_raw[:, idx], lo, hi)
                if col in self.integer_cols_:
                    vals = np.round(vals)
                cols_out[col] = vals

        return pd.DataFrame({c: cols_out[c] for c in self.columns_})


def _ks_two_sample(a: np.ndarray, b: np.ndarray) -> float:
    a_s = np.sort(a)
    b_s = np.sort(b)
    grid = np.unique(np.concatenate([a_s, b_s]))
    cdf_a = np.searchsorted(a_s, grid, side="right") / max(1, len(a_s))
    cdf_b = np.searchsorted(b_s, grid, side="right") / max(1, len(b_s))
    return float(np.max(np.abs(cdf_a - cdf_b)))


def credence_realism_diagnostics(
    real_df: pd.DataFrame, synth_df: pd.DataFrame, seed: int = 20261128
) -> Dict[str, object]:
    """Compare held-out real covariates against Credence-generated covariates (SMD, KS, Discriminator AUC)."""
    cols = [c for c in real_df.columns if c in synth_df.columns]
    if not cols:
        raise ValueError("real_df and synth_df share no common columns.")
    if len(real_df) < 2 or len(synth_df) < 2:
        raise ValueError("real_df and synth_df must each contain at least 2 rows.")
    smds: Dict[str, float] = {}
    ks_map: Dict[str, float] = {}

    r_clean = real_df[cols].copy()
    s_clean = synth_df[cols].copy()
    for c in cols:
        r_raw = r_clean[c].to_numpy(dtype=float)
        s_raw = s_clean[c].to_numpy(dtype=float)
        if np.any(np.isinf(r_raw)) or np.any(np.isinf(s_raw)):
            raise ValueError(f"Column {c!r} contains infinite values in credence_realism_diagnostics.")
        med = float(np.nanmedian(r_raw)) if not np.all(np.isnan(r_raw)) else 0.0
        r_v = r_clean[c].fillna(med).to_numpy(dtype=float)
        s_v = s_clean[c].fillna(med).to_numpy(dtype=float)
        r_clean[c] = r_v
        s_clean[c] = s_v
        pooled_sd = math.sqrt(0.5 * (float(np.var(r_v, ddof=1)) + float(np.var(s_v, ddof=1))))
        smds[c] = round(abs(float(np.mean(r_v)) - float(np.mean(s_v))) / max(1e-9, pooled_sd), 4)
        ks_map[c] = round(_ks_two_sample(r_v, s_v), 4)

    X_disc = np.vstack([r_clean.to_numpy(dtype=float), s_clean.to_numpy(dtype=float)])
    y_disc = np.concatenate([np.zeros(len(r_clean), dtype=int), np.ones(len(s_clean), dtype=int)])

    n_splits = min(5, len(r_clean), len(s_clean))
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    aucs: List[float] = []
    for tr_idx, te_idx in skf.split(X_disc, y_disc):
        scaler = StandardScaler().fit(X_disc[tr_idx])
        clf = LogisticRegression(max_iter=500).fit(scaler.transform(X_disc[tr_idx]), y_disc[tr_idx])
        probs = clf.predict_proba(scaler.transform(X_disc[te_idx]))[:, 1]
        aucs.append(float(roc_auc_score(y_disc[te_idx], probs)))

    smd_vals = list(smds.values())
    ks_vals = list(ks_map.values())
    return {
        "n_real_holdout": int(len(r_clean)),
        "n_synthetic": int(len(s_clean)),
        "median_smd": round(float(np.median(smd_vals)), 4),
        "max_smd": round(float(np.max(smd_vals)), 4),
        "median_ks": round(float(np.median(ks_vals)), 4),
        "max_ks": round(float(np.max(ks_vals)), 4),
        "discriminator_5fold_auc": round(float(np.mean(aucs)), 4),
        "per_feature_smd": smds,
        "per_feature_ks": ks_map,
    }
