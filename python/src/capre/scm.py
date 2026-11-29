"""Structural equation fitting, Abduct-Act-Predict propagation, and local
Interventional Causal Shapley attribution for CAPRE."""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Set
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import SplineTransformer

from .spec import DAGSpec


class LinearStructuralModel:
    """Additive structural equations X_v = g_v(X_{Pa_obs(v)}) + U_v fitted on observed nodes.

    Supports `method='ridge'` (fast linear structural equations, default) or
    `method='spline'` (cubic B-spline additive structural equations capturing
    state-dependent physiological mediation while retaining exact residual abduction).
    """

    def __init__(self, dag: DAGSpec, outcome: str, alpha: float = 1e-3, method: str = "ridge") -> None:
        if method not in ("ridge", "spline"):
            raise ValueError(f"Unsupported SCM method {method!r}; expected 'ridge' or 'spline'.")
        if not math.isfinite(float(alpha)) or float(alpha) < 0:
            raise ValueError(f"Invalid alpha {alpha!r}; expected finite >= 0.")
        self.dag = dag
        self.outcome = outcome
        self.alpha = float(alpha)
        self.method = method
        self.feature_order: List[str] = [
            n for n in dag.topological_order(observed_only=True) if n != outcome
        ]
        self._outcome_ancestors: Set[str] = dag.ancestors(outcome, observed_only=True)
        self._models: Dict[str, Optional[object]] = {}
        self._parents: Dict[str, List[str]] = {}
        self._means: Dict[str, float] = {}
        self._medians: Dict[str, float] = {}
        self._bounds: Dict[str, tuple[float, float]] = {}

    def _make_node_estimator(self, X_pa: np.ndarray) -> object:
        if self.method == "spline" and len(X_pa) >= 30:
            max_unique = max(len(np.unique(X_pa[:, j])) for j in range(X_pa.shape[1]))
            if max_unique >= 5:
                return Pipeline(
                    [
                        ("spline", SplineTransformer(n_knots=4, degree=3, include_bias=False)),
                        ("ridge", Ridge(alpha=max(self.alpha, 0.1))),
                    ]
                )
        return Ridge(alpha=self.alpha)

    def fit(self, df: pd.DataFrame) -> "LinearStructuralModel":
        if not isinstance(df, pd.DataFrame) or len(df) == 0:
            raise ValueError("LinearStructuralModel.fit requires a non-empty DataFrame.")
        topo_all = [n for n in self.dag.topological_order(observed_only=True) if n != self.outcome]
        present = [c for c in topo_all if c in df.columns]
        self.feature_order = present
        clean_df = df[present].copy()
        for col in present:
            vals = clean_df[col].to_numpy(dtype=float)
            if np.any(np.isinf(vals)):
                raise ValueError(f"Column {col!r} contains infinite values in LinearStructuralModel.fit.")
            med = float(np.nanmedian(vals)) if not np.all(np.isnan(vals)) else 0.0
            self._medians[col] = med
            clean_df[col] = clean_df[col].fillna(med)
            filled = clean_df[col].to_numpy(dtype=float)
            self._means[col] = float(np.mean(filled))
            self._bounds[col] = (float(np.min(filled)), float(np.max(filled)))

        for col in self.feature_order:
            pa = [
                p for p in self.dag.parents(col, observed_only=True)
                if p in clean_df.columns and p != self.outcome
            ]
            self._parents[col] = pa
            if pa:
                X_pa = clean_df[pa].to_numpy(dtype=float)
                reg = self._make_node_estimator(X_pa)
                reg.fit(X_pa, clean_df[col].to_numpy(dtype=float))
                self._models[col] = reg
            else:
                self._models[col] = None
        return self

    def _clean_state(self, factual: Dict[str, float]) -> Dict[str, float]:
        state: Dict[str, float] = {}
        for k, v in factual.items():
            fv = np.nan if v is None else float(v)
            if math.isinf(fv):
                raise ValueError(f"Non-finite factual value for {k!r}.")
            state[k] = fv
        for col in self.feature_order:
            fv = state.get(col, np.nan)
            if math.isnan(fv):
                fv = self._means[col]
            state[col] = fv
        return state

    def _clean_batch(self, df_base: pd.DataFrame, extra_columns: Optional[List[str]] = None) -> pd.DataFrame:
        out = df_base.copy()
        for col in self.feature_order:
            if col not in out.columns:
                out[col] = self._means[col]
            else:
                vals = out[col].to_numpy(dtype=float)
                if np.any(np.isinf(vals)):
                    raise ValueError(f"Non-finite values in batch column {col!r}.")
                if np.any(np.isnan(vals)):
                    out[col] = np.where(np.isnan(vals), self._means[col], vals)
                else:
                    out[col] = vals
        for col in extra_columns or ():
            if col not in out.columns:
                raise KeyError(f"Required model column {col!r} is absent from background DataFrame.")
        return out

    def _predict_structural(self, col: str, state: Dict[str, float]) -> float:
        pa = self._parents.get(col, [])
        reg = self._models.get(col)
        if not pa or reg is None:
            return self._means[col]
        x_pa = np.array([[state[p] for p in pa]], dtype=float)
        return float(reg.predict(x_pa)[0])

    def abduct(self, factual: Dict[str, float]) -> Dict[str, float]:
        state = self._clean_state(factual)
        residuals: Dict[str, float] = {}
        for col in self.feature_order:
            residuals[col] = state[col] - self._predict_structural(col, state)
        return residuals

    def intervene(
        self,
        factual: Dict[str, float],
        actions: Dict[str, float],
        clip_to_observed: bool = True,
        ancestors_only: bool = True,
    ) -> Dict[str, float]:
        """Abduct-Act-Predict: apply do(X_S = actions) and propagate to descendants."""
        base_state = self._clean_state(factual)
        residuals = {col: base_state[col] - self._predict_structural(col, base_state) for col in self.feature_order}
        affected: Set[str] = set()
        for act_col, act_val in actions.items():
            target = float(act_val)
            if not math.isfinite(target):
                raise ValueError(f"Intervention target for {act_col!r} must be finite.")
            orig = base_state.get(act_col, np.nan)
            if math.isnan(orig) or abs(target - orig) > 1e-9:
                if act_col in self.dag.nodes:
                    desc = self.dag.descendants(act_col, observed_only=True)
                    if ancestors_only:
                        desc &= self._outcome_ancestors
                    affected |= desc

        state = dict(base_state)
        for col in self.feature_order:
            if col in actions:
                state[col] = float(actions[col])
            elif col in affected:
                val = self._predict_structural(col, state) + residuals[col]
                if clip_to_observed and col in self._bounds:
                    lo, hi = self._bounds[col]
                    val = float(np.clip(val, lo, hi))
                state[col] = val
        for act_col, act_val in actions.items():
            if act_col not in self.feature_order:
                state[act_col] = float(act_val)
        return state

    def intervene_batch(
        self,
        df_base: pd.DataFrame,
        actions: Dict[str, float],
        clip_to_observed: bool = True,
        ancestors_only: bool = True,
    ) -> pd.DataFrame:
        """Vectorized Abduct-Act-Predict across a batch of background rows."""
        if len(df_base) == 0:
            return df_base.copy()
        clean_base = self._clean_batch(df_base)
        out = clean_base.copy()
        residuals: Dict[str, np.ndarray] = {}
        for col in self.feature_order:
            pa = self._parents.get(col, [])
            reg = self._models.get(col)
            pred = reg.predict(clean_base[pa].to_numpy(dtype=float)) if (pa and reg is not None) else self._means[col]
            residuals[col] = clean_base[col].to_numpy(dtype=float) - pred

        affected_mask: Dict[str, np.ndarray] = {}
        for act_col, act_val in actions.items():
            target = float(act_val)
            if not math.isfinite(target):
                raise ValueError(f"Intervention target for {act_col!r} must be finite.")
            if act_col in clean_base.columns:
                changed = np.abs(target - clean_base[act_col].to_numpy(dtype=float)) > 1e-9
            else:
                changed = np.ones(len(clean_base), dtype=bool)
            if not np.any(changed) or act_col not in self.dag.nodes:
                continue
            desc = self.dag.descendants(act_col, observed_only=True)
            if ancestors_only:
                desc &= self._outcome_ancestors
            for child in desc:
                if child in affected_mask:
                    affected_mask[child] = affected_mask[child] | changed
                else:
                    affected_mask[child] = changed.copy()

        for col in self.feature_order:
            if col in actions:
                out[col] = float(actions[col])
            elif col in affected_mask:
                pa = self._parents.get(col, [])
                reg = self._models.get(col)
                pred = reg.predict(out[pa].to_numpy(dtype=float)) if (pa and reg is not None) else self._means[col]
                vals = pred + residuals[col]
                if clip_to_observed and col in self._bounds:
                    lo, hi = self._bounds[col]
                    vals = np.clip(vals, lo, hi)
                cur_vals = out[col].to_numpy(dtype=float)
                mask = affected_mask[col]
                out[col] = np.where(mask, vals, cur_vals)
        for act_col, act_val in actions.items():
            if act_col not in self.feature_order:
                out[act_col] = float(act_val)
        return out[list(df_base.columns)]

    def causal_shap_local(
        self,
        factual: Dict[str, float],
        predict_proba_fn: Callable[[pd.DataFrame], np.ndarray],
        background_df: pd.DataFrame,
        model_columns: List[str],
        n_orders: int = 20,
        max_bg: int = 64,
        seed: Optional[int] = 12345,
    ) -> Dict[str, float]:
        """Local Interventional Causal Shapley attributions over `Anc_G(outcome)`."""
        active_anc = [
            c for c in self.feature_order if c in self._outcome_ancestors and c in model_columns
        ]
        attributions: Dict[str, float] = {c: 0.0 for c in model_columns}
        if not active_anc or len(background_df) == 0:
            return attributions

        clean_fact = self._clean_state(factual)
        rng = np.random.default_rng(seed)
        n_take = min(int(max_bg), len(background_df))
        bg_idx = rng.choice(len(background_df), size=n_take, replace=False)
        bg = self._clean_batch(background_df.iloc[bg_idx].reset_index(drop=True), extra_columns=model_columns)
        n_bg = len(bg)

        bg_residuals: Dict[str, np.ndarray] = {}
        for col in self.feature_order:
            pa = self._parents.get(col, [])
            reg = self._models.get(col)
            pred = reg.predict(bg[pa].to_numpy(dtype=float)) if (pa and reg is not None) else self._means[col]
            bg_residuals[col] = bg[col].to_numpy(dtype=float) - pred

        def build_coalition_frame(coalition_cols: tuple[str, ...]) -> pd.DataFrame:
            if not coalition_cols:
                return bg[model_columns]
            act = {c: clean_fact[c] for c in coalition_cols}
            out = bg.copy()
            affected_mask: Dict[str, np.ndarray] = {}
            for act_col, target in act.items():
                changed = np.abs(target - bg[act_col].to_numpy(dtype=float)) > 1e-9
                if not np.any(changed):
                    continue
                desc = self.dag.descendants(act_col, observed_only=True) & self._outcome_ancestors
                for child in desc:
                    if child in affected_mask:
                        affected_mask[child] = affected_mask[child] | changed
                    else:
                        affected_mask[child] = changed.copy()
            for col in self.feature_order:
                if col in act:
                    out[col] = act[col]
                elif col in affected_mask:
                    pa = self._parents.get(col, [])
                    reg = self._models.get(col)
                    pred = reg.predict(out[pa].to_numpy(dtype=float)) if (pa and reg is not None) else self._means[col]
                    vals = pred + bg_residuals[col]
                    if col in self._bounds:
                        lo, hi = self._bounds[col]
                        vals = np.clip(vals, lo, hi)
                    cur_vals = out[col].to_numpy(dtype=float)
                    out[col] = np.where(affected_mask[col], vals, cur_vals)
            return out[model_columns]

        anc_parents = {
            c: sorted([p for p in self.dag.ancestors(c, observed_only=True) if p in active_anc])
            for c in active_anc
        }
        anc_desc_weight = {
            c: 1 + len(self.dag.descendants(c, observed_only=True) & set(active_anc))
            for c in active_anc
        }

        def sample_valid_order() -> List[str]:
            remaining = set(active_anc)
            order: List[str] = []
            while remaining:
                eligible = sorted([c for c in remaining if all(p in order for p in anc_parents[c])])
                weights = np.array([anc_desc_weight[c] for c in eligible], dtype=float)
                probs = weights / np.sum(weights)
                pick = str(rng.choice(eligible, p=probs))
                order.append(pick)
                remaining.remove(pick)
            return order

        orders: List[List[str]] = [sample_valid_order() for _ in range(int(max(1, n_orders)))]
        unique_keys: List[frozenset[str]] = [frozenset()]
        seen_keys: set[frozenset[str]] = {frozenset()}
        for order in orders:
            cur_set: set[str] = set()
            for feat in order:
                cur_set = cur_set | {feat}
                key = frozenset(cur_set)
                if key not in seen_keys:
                    seen_keys.add(key)
                    unique_keys.append(key)

        stacked = pd.concat([build_coalition_frame(tuple(sorted(k))) for k in unique_keys], ignore_index=True)
        raw_probs = np.asarray(predict_proba_fn(stacked), dtype=float)
        if raw_probs.ndim == 2 and raw_probs.shape[1] == 2:
            raw_probs = raw_probs[:, 1]
        all_probs = raw_probs.reshape(len(unique_keys), n_bg)
        cache: Dict[frozenset[str], float] = {
            k: float(np.mean(all_probs[idx])) for idx, k in enumerate(unique_keys)
        }

        denom_orders = float(len(orders))
        for order in orders:
            cur_set = set()
            prev_val = cache[frozenset()]
            for feat in order:
                cur_set = cur_set | {feat}
                cur_val = cache[frozenset(cur_set)]
                attributions[feat] += (cur_val - prev_val) / denom_orders
                prev_val = cur_val

        return attributions
