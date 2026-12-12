"""CAPRE (Causal Price-Elastic Recourse) counterfactual solver supporting five modes:
  1. 'flat_unpriced'        : Unstructured counterfactual search on flat predictor.
  2. 'flat_priced'          : Action-priced search WITHOUT a DAG (exposes proxy trap).
  3. 'flat_locked_priced'   : Action-priced search with non-ancestors manually locked,
                              WITHOUT SCM mediator propagation (isolates mediator starvation).
  4. 'causal_unpriced'      : DAG ancestor gate + SCM propagation WITHOUT a price table.
                              Acts on upstream causes, cost in training standard deviations,
                              no budget.
  5. 'causal_priced'        : CAPRE: DAG ancestor gate + Causal-SHAP prioritization + SCM
                              Abduct-Act-Predict propagation + convex scope-subadditive budget
                              + optional SuperLearner model-dependence gating & overlap ESS.

The default mode='auto' chooses among these from the inputs given to CapreExplainer.
"""

from __future__ import annotations

from dataclasses import dataclass
import itertools
import math
import warnings
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .scm import LinearStructuralModel
from .spec import (
    CounterfactualOption,
    DAGSpec,
    GraphOptionEvaluation,
    GraphSensitivityResult,
    OptionGraphSensitivity,
    PriceTable,
    RecourseResult,
)
from .superlearner import CapreSuperLearner, MahalanobisOverlapIndex

VALID_MODES = ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_unpriced", "causal_priced")
UNPRICED_MODES = ("flat_unpriced", "causal_unpriced")
PROPAGATING_MODES = ("causal_unpriced", "causal_priced")
GATED_MODES = ("causal_unpriced", "causal_priced", "flat_locked_priced")
PredictorLike = Union[Callable[[pd.DataFrame], np.ndarray], CapreSuperLearner]


def _coerce_prob_vector(raw: object, expected_len: int) -> np.ndarray:
    arr = np.asarray(raw, dtype=float)
    if arr.ndim == 2 and arr.shape[1] == 2:
        arr = arr[:, 1]
    elif arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    elif arr.ndim == 0:
        arr = np.full(expected_len, float(arr), dtype=float)
    elif arr.ndim != 1:
        raise ValueError(f"Predictor returned unexpected shape {arr.shape}; expected (n,) or (n, 2).")
    if len(arr) != expected_len:
        if len(arr) == 1:
            arr = np.full(expected_len, float(arr[0]), dtype=float)
        else:
            raise ValueError(f"Predictor returned {len(arr)} values for {expected_len} query rows.")
    if np.any(~np.isfinite(arr)) or np.any(arr < -1e-9) or np.any(arr > 1.0 + 1e-9):
        raise ValueError("Predictor must return finite probabilities in [0, 1].")
    return np.clip(arr, 0.0, 1.0)


def _coerce_disp_vector(raw: object, expected_len: int) -> np.ndarray:
    arr = np.asarray(raw, dtype=float)
    if arr.ndim == 0:
        arr = np.full(expected_len, float(arr), dtype=float)
    elif arr.ndim == 2 and arr.shape[1] == 1:
        arr = arr[:, 0]
    elif arr.ndim != 1:
        raise ValueError(f"Dispersion callback returned unexpected shape {arr.shape}.")
    if len(arr) != expected_len:
        if len(arr) == 1:
            arr = np.full(expected_len, float(arr[0]), dtype=float)
        else:
            raise ValueError(f"Dispersion callback returned {len(arr)} values for {expected_len} query rows.")
    if np.any(~np.isfinite(arr)) or np.any(arr < 0.0):
        raise ValueError("Dispersion callback must return finite non-negative values.")
    return arr


def _as_prob_callable(pred: PredictorLike) -> Callable[[pd.DataFrame], np.ndarray]:
    if isinstance(pred, CapreSuperLearner):
        return pred.predict_risk
    if callable(pred):
        return pred
    raise TypeError("Expected a callable predictor or CapreSuperLearner instance.")


GraphsArg = Union[Mapping[str, DAGSpec], Sequence[Tuple[str, DAGSpec]]]


def _normalize_graphs_arg(graphs: GraphsArg) -> List[Tuple[str, DAGSpec]]:
    if isinstance(graphs, Mapping):
        raw_items = list(graphs.items())
    elif isinstance(graphs, Sequence) and not isinstance(graphs, (str, bytes)):
        raw_items = []
        for item in graphs:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError("Sequence entries in graphs must be (name, DAGSpec) pairs.")
            raw_items.append(item)
    else:
        raise TypeError("graphs must be a dict mapping names to DAGSpec instances or a sequence of (name, DAGSpec) pairs.")

    if not raw_items:
        raise ValueError("Supply at least one named DAGSpec in graphs.")

    cleaned: List[Tuple[str, DAGSpec]] = []
    seen: Set[str] = set()
    for raw_name, dag_obj in raw_items:
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError("Every graph in graphs must have a non-empty string name.")
        nm = raw_name.strip()
        if nm in seen:
            raise ValueError(f"Duplicate graph name {nm!r} in graphs.")
        if not isinstance(dag_obj, DAGSpec):
            raise TypeError(f"Graph {nm!r} must be a DAGSpec instance.")
        seen.add(nm)
        cleaned.append((nm, dag_obj))
    return cleaned


@dataclass
class _CompiledGraphContext:
    name: str
    dag: DAGSpec
    anc_set: Set[str]
    anc_cols: List[str]
    conf_set: Set[str]
    scm: LinearStructuralModel
    overlap: Optional[MahalanobisOverlapIndex]
    pred_fn: Callable[[pd.DataFrame], np.ndarray]
    disp_fn: Optional[Callable[[pd.DataFrame], np.ndarray]]
    sl_obj: Optional[CapreSuperLearner]


class CapreExplainer:
    """Search for recourse options for one flagged row.

    Only a predictor and training data are required. ``price_table``, ``dag``
    and ``scm`` are optional, and ``explain(mode="auto")`` chooses the search
    from what was supplied here.

    Parameters
    ----------
    predict_proba_fn
        Callable returning event probabilities by row, or a fitted
        ``CapreSuperLearner``.
    train_df
        Training data holding ``feature_columns``.
    feature_columns
        Columns the search may read and change.
    outcome
        Name of the outcome node in ``dag``.
    price_table
        Optional ``PriceTable``. Without one the search is unpriced: cost is
        absolute change in training standard deviations and no budget applies.
    dag
        Optional ``DAGSpec``, required for the ancestor-gated modes. A partial
        graph from ``DAGSpec.from_tiers`` is enough.
    scm
        Optional fitted structural equations. With a ``dag`` and no ``scm``,
        a model is fitted on ``train_df`` using ``scm_method``.
    causal_predict_proba_fn
        Optional predictor for the ancestor-gated modes, typically fitted on
        observed ancestors of the outcome.
    """

    def __init__(
        self,
        predict_proba_fn: PredictorLike,
        train_df: pd.DataFrame,
        feature_columns: Sequence[str],
        outcome: str,
        price_table: Optional[PriceTable] = None,
        dag: Optional[DAGSpec] = None,
        scm: Optional[LinearStructuralModel] = None,
        causal_predict_proba_fn: Optional[PredictorLike] = None,
        dispersion_fn: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_fn: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        raw_train_df: Optional[pd.DataFrame] = None,
        scm_method: str = "ridge",
    ) -> None:
        if not isinstance(train_df, pd.DataFrame) or len(train_df) == 0:
            raise ValueError("CapreExplainer requires a non-empty train_df DataFrame.")
        cols = list(feature_columns)
        if not cols or len(set(cols)) != len(cols) or any(c not in train_df.columns for c in cols):
            raise ValueError("Supply one or more distinct feature_columns present in train_df.")
        if price_table is not None and not isinstance(price_table, PriceTable):
            raise TypeError("Expected a PriceTable instance for price_table.")

        self._raw_flat_model = predict_proba_fn
        self._raw_causal_model = causal_predict_proba_fn if causal_predict_proba_fn is not None else predict_proba_fn
        self.predict_proba_fn = _as_prob_callable(self._raw_flat_model)
        self.causal_predict_proba_fn = _as_prob_callable(self._raw_causal_model)

        if dispersion_fn is not None:
            self.dispersion_fn = dispersion_fn
        elif isinstance(self._raw_flat_model, CapreSuperLearner):
            sl_f = self._raw_flat_model
            self.dispersion_fn = lambda X: sl_f.predict_with_dispersion(X).model_disagreement
        else:
            self.dispersion_fn = None

        if causal_dispersion_fn is not None:
            self.causal_dispersion_fn = causal_dispersion_fn
        elif isinstance(self._raw_causal_model, CapreSuperLearner):
            sl_c = self._raw_causal_model
            self.causal_dispersion_fn = lambda X: sl_c.predict_with_dispersion(X).model_disagreement
        else:
            self.causal_dispersion_fn = self.dispersion_fn

        self.train_df = train_df.copy()
        self.feature_columns = cols
        self.outcome = outcome
        # Only a predictor and training data are required. Without a price table the search is unpriced.
        self.has_price_table = price_table is not None
        self.price_table = price_table if price_table is not None else PriceTable(levers={})
        self.dag = dag
        self.scm = scm
        self._scm_method = scm_method
        if self.dag is not None and self.scm is None:
            self.scm = LinearStructuralModel(self.dag, outcome=outcome, method=scm_method).fit(self.train_df)

        ref_df = raw_train_df if raw_train_df is not None else self.train_df
        self._ref_df = ref_df
        self._stds: Dict[str, float] = {}
        self._medians: Dict[str, float] = {}
        self._quantiles: Dict[str, np.ndarray] = {}
        for c in self.feature_columns:
            raw_col = ref_df[c].to_numpy(dtype=float) if c in ref_df.columns else self.train_df[c].to_numpy(dtype=float)
            if np.any(np.isinf(raw_col)):
                raise ValueError(f"Training column {c!r} contains infinite values.")
            vals = raw_col[~np.isnan(raw_col)]
            if len(vals) == 0:
                self._medians[c] = 0.0
                self._stds[c] = 1.0
                self._quantiles[c] = np.array([0.0], dtype=float)
            else:
                self._medians[c] = float(np.median(vals))
                sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 1.0
                self._stds[c] = sd if (math.isfinite(sd) and sd > 1e-9) else 1.0
                self._quantiles[c] = np.unique(np.quantile(vals, np.linspace(0.02, 0.98, 17)))

        anc_cols = (
            sorted([c for c in self.dag.ancestors(outcome, observed_only=True) if c in self.feature_columns])
            if self.dag is not None
            else list(self.feature_columns)
        )
        self._overlap_anc = MahalanobisOverlapIndex(anc_cols).fit(ref_df) if anc_cols else None
        self._overlap_full = MahalanobisOverlapIndex(self.feature_columns).fit(ref_df)

    @classmethod
    def from_superlearner(
        cls,
        causal_superlearner: CapreSuperLearner,
        train_df: pd.DataFrame,
        feature_columns: Sequence[str],
        outcome: str,
        price_table: Optional[PriceTable] = None,
        dag: Optional[DAGSpec] = None,
        scm: Optional[LinearStructuralModel] = None,
        flat_superlearner: Optional[CapreSuperLearner] = None,
        raw_train_df: Optional[pd.DataFrame] = None,
        scm_method: str = "ridge",
    ) -> "CapreExplainer":
        """Construct a CapreExplainer wired to one or two fitted CapreSuperLearners."""
        flat_sl = flat_superlearner or causal_superlearner
        return cls(
            predict_proba_fn=flat_sl,
            causal_predict_proba_fn=causal_superlearner,
            train_df=train_df,
            feature_columns=feature_columns,
            outcome=outcome,
            price_table=price_table,
            dag=dag,
            scm=scm,
            raw_train_df=raw_train_df,
            scm_method=scm_method,
        )

    def _uses_causal_model(self, mode: str) -> bool:
        return mode in GATED_MODES

    def _active_overlap_index(self, mode: str) -> MahalanobisOverlapIndex:
        if self._uses_causal_model(mode) and self._overlap_anc is not None:
            return self._overlap_anc
        return self._overlap_full

    def _resolve_scorer(
        self,
        mode: str,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
    ) -> Tuple[Callable[[pd.DataFrame], np.ndarray], Optional[Callable[[pd.DataFrame], np.ndarray]], Optional[CapreSuperLearner]]:
        if self._uses_causal_model(mode):
            active_model = causal_predict_override if causal_predict_override is not None else self._raw_causal_model
            fn = _as_prob_callable(active_model)
            if causal_dispersion_override is not None:
                disp_fn = causal_dispersion_override
            elif causal_predict_override is not None:
                disp_fn = (
                    (lambda X: active_model.predict_with_dispersion(X).model_disagreement)
                    if isinstance(active_model, CapreSuperLearner)
                    else self.causal_dispersion_fn
                )
            else:
                disp_fn = self.causal_dispersion_fn
            sl_obj = active_model if isinstance(active_model, CapreSuperLearner) and causal_dispersion_override is None else None
            return fn, disp_fn, sl_obj

        active_model = predict_override if predict_override is not None else self._raw_flat_model
        fn = _as_prob_callable(active_model)
        if dispersion_override is not None:
            disp_fn = dispersion_override
        elif predict_override is not None:
            disp_fn = (
                (lambda X: active_model.predict_with_dispersion(X).model_disagreement)
                if isinstance(active_model, CapreSuperLearner)
                else self.dispersion_fn
            )
        else:
            disp_fn = self.dispersion_fn
        sl_obj = active_model if isinstance(active_model, CapreSuperLearner) and dispersion_override is None else None
        return fn, disp_fn, sl_obj

    def _score_states_batch(
        self,
        states: Sequence[Dict[str, float]],
        mode: str,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not states:
            empty = np.array([], dtype=float)
            return empty, empty, empty
        fn, disp_fn, sl_obj = self._resolve_scorer(
            mode=mode,
            predict_override=predict_override,
            causal_predict_override=causal_predict_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        mat = pd.DataFrame(
            [[s[c] for c in self.feature_columns] for s in states],
            columns=self.feature_columns,
        )
        n_rows = len(states)
        if sl_obj is not None:
            pred = sl_obj.predict_with_dispersion(mat)
            risks = _coerce_prob_vector(pred.mean_risk, n_rows)
            disps = _coerce_disp_vector(pred.model_disagreement, n_rows)
        else:
            risks = _coerce_prob_vector(fn(mat), n_rows)
            disps = (
                _coerce_disp_vector(disp_fn(mat), n_rows)
                if disp_fn is not None
                else np.zeros(n_rows, dtype=float)
            )
        ess = self._active_overlap_index(mode).ess_batch(mat)
        return risks, disps, ess

    def _score_state(
        self,
        state: Dict[str, float],
        mode: str,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
    ) -> Tuple[float, float, float]:
        r_arr, d_arr, e_arr = self._score_states_batch(
            [state],
            mode=mode,
            predict_override=predict_override,
            causal_predict_override=causal_predict_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        return float(r_arr[0]), float(d_arr[0]), float(e_arr[0])

    def _apply_actions(self, factual: Dict[str, float], actions: Dict[str, float], mode: str) -> Dict[str, float]:
        if mode in PROPAGATING_MODES and self.scm is not None:
            return self.scm.intervene(factual, actions, clip_to_observed=True, ancestors_only=True)
        out = dict(factual)
        for k, v in actions.items():
            out[k] = float(v)
        return out

    def _action_cost(self, factual: Dict[str, float], actions: Dict[str, float], mode: str) -> float:
        if mode in UNPRICED_MODES:
            return sum(abs(float(v) - float(factual[f])) / self._stds[f] for f, v in actions.items())
        return self.price_table.total_cost(factual, actions, scale_by=self._stds)

    def _candidate_grid_for_lever(self, feat: str, orig: float, mode: str, budget: float) -> List[float]:
        spec = self.price_table.get(feat)
        lo, hi = spec.bounds
        raw_grid = list(self._quantiles[feat])
        if spec.step is not None and spec.step > 0:
            lo_eff = max(lo, float(np.min(raw_grid)))
            hi_eff = min(hi, float(np.max(raw_grid)))
            if hi_eff >= lo_eff:
                n_steps = int(min(25, max(2, round((hi_eff - lo_eff) / spec.step) + 1)))
                raw_grid = sorted(set(np.round(np.linspace(lo_eff, hi_eff, n_steps) / spec.step) * spec.step))

        tol = 1e-6 * self._stds[feat]
        valid: List[float] = []
        for val in raw_grid:
            v = float(val)
            if abs(v - orig) <= tol:
                continue
            if v < lo - tol or v > hi + tol:
                continue
            if mode in UNPRICED_MODES:
                valid.append(v)
            else:
                cost = self.price_table.total_cost({feat: orig}, {feat: v}, scale_by=self._stds)
                if math.isfinite(cost) and cost <= budget:
                    valid.append(v)
        return valid

    def _minimize_actions(
        self,
        factual: Dict[str, float],
        actions: Dict[str, float],
        risk_before: float,
        threshold: float,
        lambda_md: float,
        min_overlap_ess: float,
        eff_budget: float,
        mode: str,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        extra_pass_fn: Optional[Callable[[Dict[str, float]], bool]] = None,
    ) -> Dict[str, float]:
        cur = dict(actions)
        if len(cur) <= 1:
            return cur

        def single_cost(feat: str) -> float:
            return self._action_cost(factual, {feat: cur[feat]}, mode=mode)

        for feat in sorted(list(cur.keys()), key=single_cost, reverse=True):
            if len(cur) <= 1:
                break
            trial = {k: v for k, v in cur.items() if k != feat}
            c_trial = self._action_cost(factual, trial, mode=mode)
            if not (math.isfinite(c_trial) and c_trial <= eff_budget):
                continue
            state = self._apply_actions(factual, trial, mode=mode)
            r_trial, d_trial, ess_trial = self._score_state(
                state,
                mode=mode,
                predict_override=predict_override,
                causal_predict_override=causal_predict_override,
                dispersion_override=dispersion_override,
                causal_dispersion_override=causal_dispersion_override,
            )
            if (
                r_trial + lambda_md * d_trial <= threshold
                and r_trial < risk_before - 1e-9
                and ess_trial >= min_overlap_ess
                and (extra_pass_fn is None or extra_pass_fn(trial))
            ):
                cur = trial
        return cur

    def _prepare_factual(
        self,
        query_row: pd.Series | Dict[str, float],
        extra_scms: Sequence[LinearStructuralModel] = (),
    ) -> Dict[str, float]:
        factual: Dict[str, float] = {}
        scms = ([self.scm] if self.scm is not None else []) + list(extra_scms)
        for scm_obj in scms:
            for col in scm_obj.feature_order:
                if col not in factual and col in query_row and query_row[col] is not None:
                    fv = float(query_row[col])
                    if math.isinf(fv):
                        raise ValueError(f"query_row[{col!r}] must not be infinite.")
                    factual[col] = scm_obj._medians.get(col, 0.0) if math.isnan(fv) else fv
        for c in self.feature_columns:
            if c not in query_row:
                raise KeyError(f"query_row is missing required feature column {c!r}.")
            raw_v = query_row[c]
            fv = np.nan if raw_v is None else float(raw_v)
            if math.isinf(fv):
                raise ValueError(f"query_row[{c!r}] must be finite or missing.")
            factual[c] = self._medians[c] if math.isnan(fv) else fv
        return factual

    def _compile_graph_contexts(
        self,
        graph_items: Sequence[Tuple[str, DAGSpec]],
        scm_method: Optional[str] = None,
        confounding_rule: str = "adjustment",
        graph_scms: Optional[Mapping[str, LinearStructuralModel]] = None,
        graph_predictors: Optional[Mapping[str, PredictorLike]] = None,
        predictor_factory: Optional[Callable[[pd.DataFrame, List[str], str], PredictorLike]] = None,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
    ) -> List[_CompiledGraphContext]:
        if confounding_rule not in ("adjustment", "latent_path"):
            raise ValueError(f"Unsupported confounding_rule {confounding_rule!r}; expected 'adjustment' or 'latent_path'.")
        eff_scm_method = (
            scm_method
            if scm_method is not None
            else (self.scm.method if self.scm is not None else self._scm_method)
        )
        if eff_scm_method not in ("ridge", "spline"):
            raise ValueError(f"Unsupported scm_method {eff_scm_method!r}; expected 'ridge' or 'spline'.")

        valid_names = {nm for nm, _ in graph_items}
        if graph_scms is not None:
            unknown_scms = set(graph_scms.keys()) - valid_names
            if unknown_scms:
                raise ValueError(f"graph_scms contains unknown graph name(s): {sorted(unknown_scms)}.")
        if graph_predictors is not None:
            unknown_preds = set(graph_predictors.keys()) - valid_names
            if unknown_preds:
                raise ValueError(f"graph_predictors contains unknown graph name(s): {sorted(unknown_preds)}.")

        active_causal = causal_predict_override if causal_predict_override is not None else self._raw_causal_model
        active_flat = predict_override if predict_override is not None else self._raw_flat_model
        causal_fn, causal_disp, causal_sl = self._resolve_scorer(
            mode="causal_priced",
            predict_override=predict_override,
            causal_predict_override=causal_predict_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        flat_fn, flat_disp, flat_sl = self._resolve_scorer(
            mode="flat_priced",
            predict_override=predict_override,
            causal_predict_override=causal_predict_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )

        if isinstance(active_causal, CapreSuperLearner) and active_causal.feature_columns is not None:
            primary_causal_cols: Optional[Tuple[str, ...]] = tuple(sorted(active_causal.feature_columns))
        elif self.dag is not None and self.outcome in self.dag.nodes:
            primary_causal_cols = tuple(
                sorted(c for c in self.dag.ancestors(self.outcome, observed_only=True) if c in self.feature_columns)
            )
        else:
            primary_causal_cols = None

        if isinstance(active_flat, CapreSuperLearner) and active_flat.feature_columns is not None:
            primary_flat_cols: Tuple[str, ...] = tuple(sorted(active_flat.feature_columns))
        else:
            primary_flat_cols = tuple(sorted(self.feature_columns))

        has_binary_outcome = False
        y_arr = np.array([], dtype=int)
        if self.outcome in self.train_df.columns:
            y_raw = pd.to_numeric(self.train_df[self.outcome], errors="coerce").to_numpy(dtype=float)
            if np.all(np.isfinite(y_raw)) and np.all(np.isin(y_raw, [0.0, 1.0])):
                y_int = y_raw.astype(int)
                if min(int(np.sum(y_int == 0)), int(np.sum(y_int == 1))) >= 2:
                    has_binary_outcome = True
                    y_arr = y_int

        overlap_cache: Dict[Tuple[str, ...], Optional[MahalanobisOverlapIndex]] = {}
        scorer_cache: Dict[
            Tuple[str, ...],
            Tuple[Callable[[pd.DataFrame], np.ndarray], Optional[Callable[[pd.DataFrame], np.ndarray]], Optional[CapreSuperLearner]],
        ] = {}

        def _wrap_predictor_obj(
            obj: PredictorLike,
        ) -> Tuple[Callable[[pd.DataFrame], np.ndarray], Optional[Callable[[pd.DataFrame], np.ndarray]], Optional[CapreSuperLearner]]:
            fn_obj = _as_prob_callable(obj)
            if isinstance(obj, CapreSuperLearner):
                return fn_obj, (lambda X, m=obj: m.predict_with_dispersion(X).model_disagreement), obj
            return fn_obj, self.causal_dispersion_fn, None

        def _resolve_graph_overlap(anc_key: Tuple[str, ...]) -> Optional[MahalanobisOverlapIndex]:
            if anc_key in overlap_cache:
                return overlap_cache[anc_key]
            if not anc_key:
                overlap_cache[anc_key] = None
                return None
            if self._overlap_anc is not None and tuple(sorted(self._overlap_anc.columns)) == anc_key:
                ov = self._overlap_anc
            elif tuple(sorted(self.feature_columns)) == anc_key:
                ov = self._overlap_full
            else:
                ov = MahalanobisOverlapIndex(list(anc_key)).fit(self._ref_df)
            overlap_cache[anc_key] = ov
            return ov

        def _resolve_graph_scorer(
            g_name: str,
            anc_cols: List[str],
        ) -> Tuple[Callable[[pd.DataFrame], np.ndarray], Optional[Callable[[pd.DataFrame], np.ndarray]], Optional[CapreSuperLearner]]:
            if graph_predictors is not None and g_name in graph_predictors:
                return _wrap_predictor_obj(graph_predictors[g_name])

            anc_key = tuple(anc_cols)
            if anc_key in scorer_cache:
                return scorer_cache[anc_key]

            if predictor_factory is not None:
                built = _wrap_predictor_obj(predictor_factory(self.train_df, list(anc_cols), self.outcome))
                scorer_cache[anc_key] = built
                return built

            if primary_causal_cols is not None and anc_key == primary_causal_cols:
                built = (causal_fn, causal_disp, causal_sl)
                scorer_cache[anc_key] = built
                return built

            if anc_key == primary_flat_cols:
                built = (flat_fn, flat_disp, flat_sl)
                scorer_cache[anc_key] = built
                return built

            if not anc_cols:
                if has_binary_outcome:
                    base_rate = float(np.mean(y_arr))
                    built = (lambda X, p=base_rate: np.full(len(X), p, dtype=float), None, None)
                else:
                    built = (causal_fn, causal_disp, causal_sl)
                scorer_cache[anc_key] = built
                return built

            if has_binary_outcome:
                base_sl = (
                    active_causal
                    if isinstance(active_causal, CapreSuperLearner)
                    else (active_flat if isinstance(active_flat, CapreSuperLearner) else None)
                )
                min_class = min(int(np.sum(y_arr == 0)), int(np.sum(y_arr == 1)))
                if base_sl is not None and min_class >= base_sl.cv_folds:
                    sub_mono = {k: v for k, v in base_sl.monotonic_cst.items() if k in anc_cols}
                    sl_new = CapreSuperLearner(
                        feature_columns=list(anc_cols),
                        cv_folds=base_sl.cv_folds,
                        monotonic_cst=sub_mono or None,
                        seed=base_sl.seed,
                    ).fit(self.train_df, y_arr)
                    built = _wrap_predictor_obj(sl_new)
                    scorer_cache[anc_key] = built
                    return built

                clf_pipe = Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
                        ("scale", StandardScaler()),
                        ("clf", LogisticRegression(C=1.0, max_iter=600, random_state=42)),
                    ]
                )
                clf_pipe.fit(self.train_df[list(anc_cols)].to_numpy(dtype=float), y_arr)
                fn_glm = lambda X, cols=list(anc_cols), m=clf_pipe: m.predict_proba(X[cols].to_numpy(dtype=float))[:, 1]
                built = (fn_glm, self.causal_dispersion_fn, None)
                scorer_cache[anc_key] = built
                return built

            built = (causal_fn, causal_disp, causal_sl)
            scorer_cache[anc_key] = built
            return built

        contexts: List[_CompiledGraphContext] = []
        for g_name, g_dag in graph_items:
            if self.outcome not in g_dag.nodes:
                raise ValueError(f"Outcome {self.outcome!r} is not present in graph {g_name!r}.")
            anc_set = g_dag.ancestors(self.outcome, observed_only=True)
            anc_cols = sorted(c for c in self.feature_columns if c in anc_set)
            conf_set = set(g_dag.confounded_ancestors(self.outcome, rule=confounding_rule)) & set(self.feature_columns)

            if graph_scms is not None and g_name in graph_scms:
                scm_obj = graph_scms[g_name]
                if not isinstance(scm_obj, LinearStructuralModel):
                    raise TypeError(f"graph_scms[{g_name!r}] must be a LinearStructuralModel instance.")
            elif (
                self.dag is not None
                and self.scm is not None
                and g_dag == self.dag
                and self.scm.method == eff_scm_method
            ):
                scm_obj = self.scm
            else:
                scm_obj = LinearStructuralModel(g_dag, outcome=self.outcome, method=eff_scm_method).fit(self.train_df)

            ov = _resolve_graph_overlap(tuple(anc_cols))
            pred_fn, disp_fn, sl_obj = _resolve_graph_scorer(g_name, anc_cols)
            contexts.append(
                _CompiledGraphContext(
                    name=g_name,
                    dag=g_dag,
                    anc_set=anc_set,
                    anc_cols=anc_cols,
                    conf_set=conf_set,
                    scm=scm_obj,
                    overlap=ov,
                    pred_fn=pred_fn,
                    disp_fn=disp_fn,
                    sl_obj=sl_obj,
                )
            )
        return contexts

    def _score_ctx_batch(
        self,
        ctx: _CompiledGraphContext,
        states: Sequence[Dict[str, float]],
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not states:
            empty = np.array([], dtype=float)
            return empty, empty, empty
        mat = pd.DataFrame(
            [[s[c] for c in self.feature_columns] for s in states],
            columns=self.feature_columns,
        )
        n_rows = len(states)
        if ctx.sl_obj is not None:
            pred = ctx.sl_obj.predict_with_dispersion(mat)
            risks = _coerce_prob_vector(pred.mean_risk, n_rows)
            disps = _coerce_disp_vector(pred.model_disagreement, n_rows)
        else:
            risks = _coerce_prob_vector(ctx.pred_fn(mat), n_rows)
            disps = (
                _coerce_disp_vector(ctx.disp_fn(mat), n_rows)
                if ctx.disp_fn is not None
                else np.zeros(n_rows, dtype=float)
            )
        if ctx.overlap is not None:
            ess = ctx.overlap.ess_batch(mat)
        else:
            ess = np.full(n_rows, float(self._overlap_full.n_ref_), dtype=float)
        return risks, disps, ess

    def _propagate_on_ctx(
        self,
        ctx: _CompiledGraphContext,
        factual: Dict[str, float],
        actions: Dict[str, float],
    ) -> Tuple[Dict[str, float], bool, Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]]:
        nontrivial: Dict[str, float] = {}
        for feat, raw_val in actions.items():
            if feat not in self.feature_columns:
                raise KeyError(f"Action feature {feat!r} is not in feature_columns.")
            target = float(raw_val)
            if not math.isfinite(target):
                raise ValueError(f"Action target for {feat!r} must be finite.")
            if abs(target - factual[feat]) / self._stds[feat] > 1e-7:
                nontrivial[feat] = target

        moved_keys = sorted(nontrivial.keys())
        non_anc = tuple(k for k in moved_keys if k not in ctx.anc_set)
        all_anc = bool(moved_keys) and (len(non_anc) == 0)
        anc_act = {k: nontrivial[k] for k in moved_keys if k in ctx.anc_set}
        conf_acts = tuple(k for k in sorted(anc_act.keys()) if k in ctx.conf_set)

        prop_anc_nodes: Set[str] = set()
        for k in anc_act:
            if k in ctx.dag.nodes:
                prop_anc_nodes |= (ctx.dag.descendants(k, observed_only=True) & ctx.anc_set)
        prop_anc_nodes = (prop_anc_nodes & set(self.feature_columns)) - set(moved_keys)
        conf_meds = tuple(sorted(m for m in prop_anc_nodes if m in ctx.conf_set))

        if anc_act:
            intervened = ctx.scm.intervene(factual, anc_act, clip_to_observed=True, ancestors_only=True)
            prop_state = {c: float(intervened.get(c, factual[c])) for c in self.feature_columns}
        else:
            prop_state = {c: float(factual[c]) for c in self.feature_columns}
        return prop_state, all_anc, non_anc, conf_acts, conf_meds

    def _evaluate_options_across_contexts(
        self,
        factual: Dict[str, float],
        option_specs: Sequence[Tuple[Dict[str, float], float]],
        contexts: Sequence[_CompiledGraphContext],
        threshold: float,
        lambda_md: float,
        min_overlap_ess: float,
        confounding_rule: str,
    ) -> GraphSensitivityResult:
        graph_names = tuple(ctx.name for ctx in contexts)
        if not option_specs:
            return GraphSensitivityResult(
                graph_names=graph_names,
                threshold=threshold,
                lambda_md=lambda_md,
                min_overlap_ess=min_overlap_ess,
                confounding_rule=confounding_rule,
                options=[],
            )

        n_opts = len(option_specs)
        per_opt_evals: List[Dict[str, GraphOptionEvaluation]] = [{} for _ in range(n_opts)]

        for ctx in contexts:
            prop_records = [self._propagate_on_ctx(ctx, factual, acts) for acts, _ in option_specs]
            batch_states = [factual] + [rec[0] for rec in prop_records]
            risks, disps, ess_arr = self._score_ctx_batch(ctx, batch_states)
            r_before = float(risks[0])

            for idx, (prop_state, all_anc, non_anc, conf_acts, conf_meds) in enumerate(prop_records):
                r_after = float(risks[idx + 1])
                d_after = float(disps[idx + 1])
                e_after = float(ess_arr[idx + 1])
                buf_risk = r_after + lambda_md * d_after
                clears = (
                    buf_risk <= threshold
                    and r_after < r_before - 1e-9
                    and e_after >= min_overlap_ess
                )
                per_opt_evals[idx][ctx.name] = GraphOptionEvaluation(
                    graph_name=ctx.name,
                    all_actions_ancestors=all_anc,
                    non_ancestor_actions=non_anc,
                    confounded_actions=conf_acts,
                    confounded_mediators=conf_meds,
                    propagated_state=prop_state,
                    risk_before=r_before,
                    risk_after=r_after,
                    model_disagreement=d_after,
                    buffered_risk=buf_risk,
                    overlap_ess=e_after,
                    clears_threshold=clears,
                    passes=bool(all_anc and clears),
                )

        n_g = len(contexts)
        summaries: List[OptionGraphSensitivity] = []
        for idx, (acts, cost) in enumerate(option_specs):
            ev_map = {ctx.name: per_opt_evals[idx][ctx.name] for ctx in contexts}
            evs = list(ev_map.values())
            n_anc_ok = sum(1 for e in evs if e.all_actions_ancestors)
            n_unconf_act = sum(1 for e in evs if e.all_actions_ancestors and not e.confounded_actions)
            n_unconf_path = sum(
                1 for e in evs if e.all_actions_ancestors and not e.confounded_actions and not e.confounded_mediators
            )
            n_pass = sum(1 for e in evs if e.passes)
            summaries.append(
                OptionGraphSensitivity(
                    option_index=idx + 1,
                    actions=dict(acts),
                    total_cost=float(cost),
                    evaluations=ev_map,
                    n_graphs=n_g,
                    n_ancestor_valid=n_anc_ok,
                    n_unconfounded_actions=n_unconf_act,
                    n_unconfounded_pathways=n_unconf_path,
                    n_passing=n_pass,
                    pass_rate=float(n_pass) / float(n_g),
                    all_graphs_pass=(n_pass == n_g),
                    min_risk_after=min(e.risk_after for e in evs),
                    max_risk_after=max(e.risk_after for e in evs),
                    max_buffered_risk=max(e.buffered_risk for e in evs),
                    min_overlap_ess=min(e.overlap_ess for e in evs),
                )
            )

        return GraphSensitivityResult(
            graph_names=graph_names,
            threshold=threshold,
            lambda_md=lambda_md,
            min_overlap_ess=min_overlap_ess,
            confounding_rule=confounding_rule,
            options=summaries,
        )

    def graph_sensitivity(
        self,
        query_row: pd.Series | Dict[str, float],
        options: Union[RecourseResult, CounterfactualOption, Dict[str, float], Sequence[Union[CounterfactualOption, Dict[str, float]]]],
        graphs: GraphsArg,
        *,
        threshold: Optional[float] = None,
        lambda_md: float = 0.0,
        min_overlap_ess: float = 0.0,
        scm_method: Optional[str] = None,
        confounding_rule: str = "adjustment",
        graph_scms: Optional[Mapping[str, LinearStructuralModel]] = None,
        graph_predictors: Optional[Mapping[str, PredictorLike]] = None,
        predictor_factory: Optional[Callable[[pd.DataFrame, List[str], str], PredictorLike]] = None,
    ) -> GraphSensitivityResult:
        """Audit recourse options across competing causal graphs supplied by domain experts.

        Keeps identification and estimation separate within each competing graph:
          1. Identifiability gate: checks whether every intervened feature is an
             observed outcome ancestor (`all_actions_ancestors`) and flags unadjustable
             intervened actions (`confounded_actions`) and propagated mediators
             (`confounded_mediators`) via `confounded_ancestors(rule=confounding_rule)`.
          2. Estimation pass: propagates ancestor actions through each graph's SCM,
             scores on an ancestor-matched outcome predictor (reusing or refitting on
             each graph's observed ancestor subset), and evaluates inter-learner
             disagreement and ancestor-space Mahalanobis Kish ESS.

        Notes
        -----
        Dr. Imran Sarmad suggested testing whether each recommendation holds
        across a small set of rival graphs supplied by domain experts.
        CAPRE evaluates the supplied graphs without performing causal discovery.
        """
        eff_thr = (
            float(threshold)
            if threshold is not None
            else (float(options.threshold) if isinstance(options, RecourseResult) else 0.5)
        )
        if not math.isfinite(eff_thr):
            raise ValueError("threshold must be a finite float.")
        lam = float(lambda_md)
        if not math.isfinite(lam) or lam < 0.0:
            raise ValueError("lambda_md must be finite and non-negative.")
        ess_floor = float(min_overlap_ess)
        if not math.isfinite(ess_floor) or ess_floor < 0.0:
            raise ValueError("min_overlap_ess must be finite and non-negative.")

        graph_items = _normalize_graphs_arg(graphs)
        contexts = self._compile_graph_contexts(
            graph_items,
            scm_method=scm_method,
            confounding_rule=confounding_rule,
            graph_scms=graph_scms,
            graph_predictors=graph_predictors,
            predictor_factory=predictor_factory,
        )
        factual = self._prepare_factual(query_row, extra_scms=[ctx.scm for ctx in contexts])
        cost_mode = "causal_priced" if self.has_price_table else "causal_unpriced"

        if isinstance(options, RecourseResult):
            raw_list: List[Union[CounterfactualOption, Dict[str, float]]] = list(options.options)
        elif isinstance(options, (CounterfactualOption, Mapping)):
            raw_list = [options]  # type: ignore[list-item]
        elif isinstance(options, Sequence) and not isinstance(options, (str, bytes)):
            raw_list = list(options)
        else:
            raise TypeError(
                "options must be a RecourseResult, CounterfactualOption, action dict, or sequence of options/dicts."
            )

        option_specs: List[Tuple[Dict[str, float], float]] = []
        for item in raw_list:
            if isinstance(item, CounterfactualOption):
                acts = {k: float(v) for k, v in item.actions.items()}
                c_val = float(item.total_cost)
            elif isinstance(item, Mapping):
                acts = {str(k): float(v) for k, v in item.items()}
                if not acts:
                    raise ValueError("Action dicts in options must not be empty.")
                c_val = self._action_cost(factual, acts, mode=cost_mode)
            else:
                raise TypeError("Each entry in options must be a CounterfactualOption or action dict.")
            option_specs.append((acts, c_val))

        return self._evaluate_options_across_contexts(
            factual=factual,
            option_specs=option_specs,
            contexts=contexts,
            threshold=eff_thr,
            lambda_md=lam,
            min_overlap_ess=ess_floor,
            confounding_rule=confounding_rule,
        )

    def _descent_curve(
        self,
        factual: Dict[str, float],
        final_state: Dict[str, float],
        mode: str,
        steps: int = 11,
        predict_override: Optional[PredictorLike] = None,
        causal_predict_override: Optional[PredictorLike] = None,
    ) -> List[float]:
        fn, _, _ = self._resolve_scorer(
            mode=mode,
            predict_override=predict_override,
            causal_predict_override=causal_predict_override,
        )
        ts = np.linspace(0.0, 1.0, steps)
        base = np.array([factual[c] for c in self.feature_columns], dtype=float)
        target = np.array([final_state[c] for c in self.feature_columns], dtype=float)
        mat = pd.DataFrame(base[None, :] + ts[:, None] * (target - base)[None, :], columns=self.feature_columns)
        return [float(p) for p in _coerce_prob_vector(fn(mat), len(ts))]

    def explain(
        self,
        query_row: pd.Series | Dict[str, float],
        threshold: float = 0.5,
        budget: float = 6.0,
        mode: str = "auto",
        total_cfs: int = 3,
        max_bundle_size: int = 3,
        max_anchor_levers: int = 8,
        lambda_md: float = 0.0,
        min_overlap_ess: float = 0.0,
        seed: Optional[int] = 12345,
        predict_proba_override: Optional[PredictorLike] = None,
        causal_predict_proba_override: Optional[PredictorLike] = None,
        dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        causal_dispersion_override: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
        rival_dags: Optional[GraphsArg] = None,
        require_all_graphs: bool = False,
    ) -> RecourseResult:
        """Return up to ``total_cfs`` options that bring ``query_row`` under ``threshold``.

        With ``mode="auto"`` (the default) the search follows the inputs given
        to the constructor: a graph and a price table give ``"causal_priced"``,
        a graph alone gives ``"causal_unpriced"``, a price table alone gives
        ``"flat_priced"``, and neither gives ``"flat_unpriced"``. A
        ``UserWarning`` names the mode whenever it is not ``"causal_priced"``.
        Naming a mode yourself turns that warning off.

        ``"causal_unpriced"`` keeps the graph and the propagation and drops the
        prices. Because no price table says which causes are levers, it acts on
        the upstream causes: observed ancestors of the outcome that have no
        observed cause of their own among ``feature_columns``. Downstream
        causes move through the structural equations.

        ``budget`` is the maximum cost in priced modes and is ignored in
        unpriced modes. In priced modes only inputs listed as modifiable in the
        price table can move. A ``UserWarning`` is given when no input can move.

        When ``rival_dags`` supplies named competing domain ``DAGSpec`` objects,
        ``result.graph_sensitivity`` attaches a cross-graph identifiability and
        estimation audit of each returned option. Setting ``require_all_graphs=True``
        additionally restricts selection and bundle pruning to plans that pass
        every supplied graph simultaneously.

        Raises ``ValueError`` when a named mode needs a price table or a graph
        that was not supplied.
        """
        if not isinstance(require_all_graphs, bool):
            raise TypeError("require_all_graphs must be True or False.")
        if require_all_graphs and rival_dags is None:
            raise ValueError("require_all_graphs=True requires rival_dags to be supplied.")

        if mode == "auto":
            # Choose the search from what was supplied: a graph gates and propagates, a price table prices.
            if self.dag is not None:
                mode = "causal_priced" if self.has_price_table else "causal_unpriced"
            else:
                mode = "flat_priced" if self.has_price_table else "flat_unpriced"
            if mode != "causal_priced":
                warnings.warn(
                    f"CapreExplainer.explain: mode={mode!r} "
                    f"({'with a' if self.dag is not None else 'no'} graph, "
                    f"{'with a' if self.has_price_table else 'no'} price table).",
                    stacklevel=2,
                )
        if mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode: {mode!r}; expected 'auto' or one of {VALID_MODES}.")
        if mode in ("causal_priced", "flat_locked_priced", "flat_priced") and not self.has_price_table:
            raise ValueError(f"mode={mode!r} requires a PriceTable. Leave mode unset to search without prices.")
        if mode in GATED_MODES and self.dag is None:
            raise ValueError(f"mode={mode!r} requires a DAGSpec.")

        thr = float(threshold)
        if not math.isfinite(thr):
            raise ValueError("threshold must be a finite float.")
        lam = float(lambda_md)
        if not math.isfinite(lam) or lam < 0.0:
            raise ValueError("lambda_md must be finite and non-negative.")
        ess_floor = float(min_overlap_ess)
        if not math.isfinite(ess_floor) or ess_floor < 0.0:
            raise ValueError("min_overlap_ess must be finite and non-negative.")
        if int(total_cfs) < 1 or int(max_bundle_size) < 1 or int(max_anchor_levers) < 1:
            raise ValueError("total_cfs, max_bundle_size, and max_anchor_levers must be >= 1.")
        total_cfs = int(total_cfs)
        max_bundle_size = int(max_bundle_size)
        max_anchor_levers = int(max_anchor_levers)

        if mode in UNPRICED_MODES:
            eff_budget = math.inf
        else:
            eff_budget = float(budget)
            if math.isnan(eff_budget) or eff_budget < 0.0:
                raise ValueError("budget must be non-negative and non-NaN.")

        audit_ctxs: List[_CompiledGraphContext] = []
        rival_ctxs: List[_CompiledGraphContext] = []
        if rival_dags is not None:
            rival_items = _normalize_graphs_arg(rival_dags)
            rival_names = {nm for nm, _ in rival_items}
            if (
                self.dag is not None
                and "primary" not in rival_names
                and all(g_obj != self.dag for _, g_obj in rival_items)
            ):
                audit_items = [("primary", self.dag), *rival_items]
            else:
                audit_items = list(rival_items)
            audit_ctxs = self._compile_graph_contexts(
                audit_items,
                predict_override=predict_proba_override,
                causal_predict_override=causal_predict_proba_override,
                dispersion_override=dispersion_override,
                causal_dispersion_override=causal_dispersion_override,
            )
            rival_ctxs = [ctx for ctx in audit_ctxs if ctx.name in rival_names]

        # Preserve all SCM columns from query_row while median-imputing feature_columns
        factual = self._prepare_factual(query_row, extra_scms=[ctx.scm for ctx in audit_ctxs])

        risk_before, disp_before, ess_before = self._score_state(
            factual,
            mode=mode,
            predict_override=predict_proba_override,
            causal_predict_override=causal_predict_proba_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        baseline_adj = risk_before + lam * disp_before
        already_ok = (baseline_adj <= thr) and (ess_before >= ess_floor)

        rejected_non_ancestors: List[str] = []
        confounded_ancestors: List[str] = []
        causal_shap: Dict[str, float] = {c: 0.0 for c in self.feature_columns}

        if mode in GATED_MODES and self.dag is not None:
            anc = self.dag.ancestors(self.outcome, observed_only=True)
            rejected_non_ancestors = sorted([c for c in self.feature_columns if c not in anc])
            confounded_ancestors = sorted(
                [c for c in self.dag.confounded_ancestors(self.outcome) if c in self.feature_columns]
            )
            if mode in PROPAGATING_MODES and self.scm is not None:
                shap_fn, _, _ = self._resolve_scorer(
                    mode=mode,
                    predict_override=predict_proba_override,
                    causal_predict_override=causal_predict_proba_override,
                )
                causal_shap = self.scm.causal_shap_local(
                    factual=factual,
                    predict_proba_fn=shap_fn,
                    background_df=self.train_df,
                    model_columns=self.feature_columns,
                    n_orders=20,
                    seed=seed,
                )
            if mode == "causal_unpriced":
                # No price table says which causes are levers, so act on the upstream ones:
                # causes with no observed cause of their own among the features. The rest move by propagation.
                anc_feats = [c for c in self.feature_columns if c in anc]
                candidate_pool = [c for c in anc_feats if not (set(self.dag.parents(c)) & set(anc_feats))]
            else:
                candidate_pool = [
                    c for c in self.feature_columns
                    if c in anc and self.price_table.get(c).modifiable
                ]
        else:
            candidate_pool = [
                c for c in self.feature_columns
                if (mode == "flat_unpriced" or self.price_table.get(c).modifiable)
            ]

        had_primary_candidates = bool(candidate_pool)
        if require_all_graphs and rival_ctxs:
            candidate_pool = [
                c for c in candidate_pool
                if all(c in ctx.anc_set for ctx in rival_ctxs)
            ]

        if not candidate_pool:
            if require_all_graphs and had_primary_candidates:
                warnings.warn(
                    "No modifiable input is an observed outcome ancestor across all supplied graphs.",
                    stacklevel=2,
                )
            else:
                warnings.warn(
                    f"No input can move in mode {mode!r}. "
                    + (
                        "The graph leaves no observed cause of the outcome among feature_columns."
                        if mode in UNPRICED_MODES
                        else "The price table lists no modifiable input that this mode can use. "
                        "Add LeverSpecs, or leave price_table unset to search without prices."
                    ),
                    stacklevel=2,
                )

        lever_grids: Dict[str, List[float]] = {}
        all_admissible_levers: List[str] = []
        for feat in candidate_pool:
            grid = self._candidate_grid_for_lever(feat, factual[feat], mode=mode, budget=eff_budget)
            if grid:
                all_admissible_levers.append(feat)
                lever_grids[feat] = grid

        if already_ok or not all_admissible_levers:
            empty_gs = (
                self._evaluate_options_across_contexts(
                    factual=factual,
                    option_specs=[],
                    contexts=audit_ctxs,
                    threshold=thr,
                    lambda_md=lam,
                    min_overlap_ess=ess_floor,
                    confounding_rule="adjustment",
                )
                if audit_ctxs
                else None
            )
            return RecourseResult(
                mode=mode,
                threshold=thr,
                budget=eff_budget,
                risk_before=risk_before,
                already_below_threshold=already_ok,
                admissible_levers=all_admissible_levers,
                rejected_non_ancestors=rejected_non_ancestors,
                confounded_ancestors=confounded_ancestors,
                causal_shap_attributions=causal_shap,
                options=[],
                graph_sensitivity=empty_gs,
            )

        rival_baselines: Dict[str, Tuple[float, float]] = {}
        if require_all_graphs and rival_ctxs:
            for ctx in rival_ctxs:
                r0_arr, d0_arr, _ = self._score_ctx_batch(ctx, [factual])
                rival_baselines[ctx.name] = (float(r0_arr[0]), float(r0_arr[0]) + lam * float(d0_arr[0]))

        def _batch_rival_status(actions_batch: Sequence[Dict[str, float]]) -> Tuple[np.ndarray, np.ndarray]:
            n_b = len(actions_batch)
            all_pass = np.ones(n_b, dtype=bool)
            max_adj = np.full(n_b, -math.inf, dtype=float)
            if not n_b or not (require_all_graphs and rival_ctxs):
                return all_pass, max_adj
            for ctx in rival_ctxs:
                recs = [self._propagate_on_ctx(ctx, factual, act_d) for act_d in actions_batch]
                r_arr, d_arr, e_arr = self._score_ctx_batch(ctx, [rec[0] for rec in recs])
                all_anc_arr = np.array([rec[1] for rec in recs], dtype=bool)
                r0_k, _ = rival_baselines[ctx.name]
                adj_arr = r_arr + lam * d_arr
                pass_arr = (
                    all_anc_arr
                    & (adj_arr <= thr)
                    & (r_arr < r0_k - 1e-9)
                    & (e_arr >= ess_floor)
                )
                all_pass &= pass_arr
                max_adj = np.maximum(max_adj, adj_arr)
            return all_pass, max_adj

        eff_baseline_adj = (
            max([baseline_adj, *(b_adj for _, b_adj in rival_baselines.values())])
            if (require_all_graphs and rival_baselines)
            else baseline_adj
        )

        single_specs: List[tuple[str, float, Dict[str, float], float]] = []
        for feat in all_admissible_levers:
            for v in lever_grids[feat]:
                act = {feat: v}
                c_val = self._action_cost(factual, act, mode=mode)
                if math.isfinite(c_val) and c_val <= eff_budget:
                    st = self._apply_actions(factual, act, mode=mode)
                    single_specs.append((feat, v, st, c_val))

        single_risks, single_disps, single_ess = self._score_states_batch(
            [t[2] for t in single_specs],
            mode=mode,
            predict_override=predict_proba_override,
            causal_predict_override=causal_predict_proba_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        rival_single_pass, rival_single_adj = _batch_rival_status(
            [{feat: v} for feat, v, _, _ in single_specs]
        )

        feasible_candidates: List[CounterfactualOption] = []
        grouped_scores: Dict[str, List[tuple[float, float, float]]] = {f: [] for f in all_admissible_levers}
        best_efficiency: Dict[str, float] = {f: 0.0 for f in all_admissible_levers}

        for idx_s, ((feat, v, st, c_val), r_after, d_after, ess_after) in enumerate(
            zip(single_specs, single_risks, single_disps, single_ess)
        ):
            r_val = float(r_after)
            d_val = float(d_after)
            e_val = float(ess_after)
            adj_val = r_val + lam * d_val
            rank_adj = max(adj_val, float(rival_single_adj[idx_s])) if (require_all_graphs and rival_ctxs) else adj_val
            grouped_scores[feat].append((rank_adj, c_val, v))
            drop = max(0.0, eff_baseline_adj - rank_adj)
            eff = drop / max(0.2, c_val)
            if eff > best_efficiency[feat]:
                best_efficiency[feat] = eff
            if (
                adj_val <= thr
                and r_val < risk_before - 1e-9
                and e_val >= ess_floor
                and bool(rival_single_pass[idx_s])
                and math.isfinite(c_val)
                and c_val <= eff_budget
            ):
                feasible_candidates.append(
                    CounterfactualOption(
                        actions={feat: v},
                        propagated_state=st,
                        risk_before=risk_before,
                        risk_after=r_val,
                        total_cost=c_val,
                        domains=(self.price_table.get(feat).domain,),
                        model_disagreement=d_val,
                        overlap_ess=e_val,
                    )
                )

        def anchor_priority(feat: str) -> float:
            if mode == "causal_priced":
                pos_shap = max(0.0, float(causal_shap.get(feat, 0.0)))
                spec = self.price_table.get(feat)
                min_dir = min(spec.cost_up, spec.cost_down)
                denom = max(0.25, float(spec.setup_cost) + (1.0 if math.isinf(min_dir) else float(min_dir)))
                return best_efficiency[feat] + 0.5 * (pos_shap / denom)
            if mode == "causal_unpriced":
                return best_efficiency[feat] + 0.5 * max(0.0, float(causal_shap.get(feat, 0.0)))
            return best_efficiency[feat]

        anchor_levers = sorted(all_admissible_levers, key=anchor_priority, reverse=True)[:max_anchor_levers]

        best_per_lever: Dict[str, List[float]] = {}
        for feat in anchor_levers:
            improving = [t for t in grouped_scores[feat] if t[0] < eff_baseline_adj - 1e-9]
            pool_vals = improving if improving else grouped_scores[feat]
            if not pool_vals:
                continue
            by_risk = sorted(pool_vals, key=lambda t: (t[0], t[1]))
            by_eff = sorted(pool_vals, key=lambda t: -((eff_baseline_adj - t[0]) / max(0.2, t[1])))
            chosen: List[float] = []
            for cand in by_risk[:1] + by_eff[:1] + by_risk[1:2]:
                if cand[2] not in chosen:
                    chosen.append(cand[2])
            best_per_lever[feat] = chosen[:2]

        anchor_levers = [f for f in anchor_levers if best_per_lever.get(f)]

        multi_specs: List[tuple[Dict[str, float], Dict[str, float], float]] = []
        for k in range(2, min(max_bundle_size, len(anchor_levers)) + 1):
            for combo in itertools.combinations(anchor_levers, k):
                value_lists = [best_per_lever[f] for f in combo]
                for vals in itertools.product(*value_lists):
                    raw_act = {combo[i]: vals[i] for i in range(k)}
                    c_raw = self._action_cost(factual, raw_act, mode=mode)
                    if math.isfinite(c_raw) and c_raw <= eff_budget:
                        multi_specs.append((raw_act, self._apply_actions(factual, raw_act, mode=mode), c_raw))

        multi_risks, multi_disps, multi_ess = self._score_states_batch(
            [t[1] for t in multi_specs],
            mode=mode,
            predict_override=predict_proba_override,
            causal_predict_override=causal_predict_proba_override,
            dispersion_override=dispersion_override,
            causal_dispersion_override=causal_dispersion_override,
        )
        rival_multi_pass, _ = _batch_rival_status([raw_act for raw_act, _, _ in multi_specs])
        passing_multi = [
            (c_raw, float(r_raw), raw_act)
            for idx_m, ((raw_act, _, c_raw), r_raw, d_raw, e_raw) in enumerate(
                zip(multi_specs, multi_risks, multi_disps, multi_ess)
            )
            if (
                float(r_raw) + lam * float(d_raw) <= thr
                and float(r_raw) < risk_before - 1e-9
                and float(e_raw) >= ess_floor
                and bool(rival_multi_pass[idx_m])
                and math.isfinite(c_raw)
                and c_raw <= eff_budget
            )
        ]
        passing_multi.sort(key=lambda t: (t[0], len(t[2]), t[1]))

        to_prune: List[Dict[str, float]] = []
        seen_doms: set[tuple[str, ...]] = set()
        for idx, (_, _, raw_act) in enumerate(passing_multi):
            doms = tuple(sorted({self.price_table.get(f).domain for f in raw_act}))
            if idx < 18 or doms not in seen_doms:
                to_prune.append(raw_act)
                seen_doms.add(doms)
            if len(to_prune) >= 28:
                break

        prune_extra_fn = (
            (lambda trial_act: bool(_batch_rival_status([trial_act])[0][0]))
            if (require_all_graphs and rival_ctxs)
            else None
        )

        for raw_act in to_prune:
            pruned_act = self._minimize_actions(
                factual,
                raw_act,
                risk_before=risk_before,
                threshold=thr,
                lambda_md=lam,
                min_overlap_ess=ess_floor,
                eff_budget=eff_budget,
                mode=mode,
                predict_override=predict_proba_override,
                causal_predict_override=causal_predict_proba_override,
                dispersion_override=dispersion_override,
                causal_dispersion_override=causal_dispersion_override,
                extra_pass_fn=prune_extra_fn,
            )
            st = self._apply_actions(factual, pruned_act, mode=mode)
            r_after, d_after, ess_after = self._score_state(
                st,
                mode=mode,
                predict_override=predict_proba_override,
                causal_predict_override=causal_predict_proba_override,
                dispersion_override=dispersion_override,
                causal_dispersion_override=causal_dispersion_override,
            )
            c_final = self._action_cost(factual, pruned_act, mode=mode)
            if (
                r_after + lam * d_after <= thr
                and r_after < risk_before - 1e-9
                and ess_after >= ess_floor
                and (prune_extra_fn is None or prune_extra_fn(pruned_act))
                and math.isfinite(c_final)
                and c_final <= eff_budget
            ):
                doms = tuple(sorted({self.price_table.get(f).domain for f in pruned_act}))
                feasible_candidates.append(
                    CounterfactualOption(
                        actions=pruned_act,
                        propagated_state=st,
                        risk_before=risk_before,
                        risk_after=r_after,
                        total_cost=c_final,
                        domains=doms,
                        model_disagreement=d_after,
                        overlap_ess=ess_after,
                    )
                )

        dedup: Dict[tuple, CounterfactualOption] = {}
        for opt in feasible_candidates:
            key = tuple(sorted((k, round(v / self._stds[k], 5)) for k, v in opt.actions.items()))
            if key not in dedup or opt.total_cost < dedup[key].total_cost:
                dedup[key] = opt

        ranked = sorted(dedup.values(), key=lambda o: (o.total_cost, len(o.actions), o.risk_after))
        selected: List[CounterfactualOption] = []
        used_domain_sets: set[tuple[str, ...]] = set()

        for opt in ranked:
            if len(selected) >= total_cfs:
                break
            if opt.domains not in used_domain_sets:
                opt.descent_curve = self._descent_curve(
                    factual,
                    opt.propagated_state,
                    mode=mode,
                    predict_override=predict_proba_override,
                    causal_predict_override=causal_predict_proba_override,
                )
                selected.append(opt)
                used_domain_sets.add(opt.domains)

        used_lever_sets = {frozenset(o.actions.keys()) for o in selected}
        for opt in ranked:
            if len(selected) >= total_cfs:
                break
            lset = frozenset(opt.actions.keys())
            if lset not in used_lever_sets:
                opt.descent_curve = self._descent_curve(
                    factual,
                    opt.propagated_state,
                    mode=mode,
                    predict_override=predict_proba_override,
                    causal_predict_override=causal_predict_proba_override,
                )
                selected.append(opt)
                used_lever_sets.add(lset)

        graph_sens = (
            self._evaluate_options_across_contexts(
                factual=factual,
                option_specs=[(o.actions, o.total_cost) for o in selected],
                contexts=audit_ctxs,
                threshold=thr,
                lambda_md=lam,
                min_overlap_ess=ess_floor,
                confounding_rule="adjustment",
            )
            if audit_ctxs
            else None
        )

        return RecourseResult(
            mode=mode,
            threshold=thr,
            budget=eff_budget,
            risk_before=risk_before,
            already_below_threshold=False,
            admissible_levers=all_admissible_levers,
            rejected_non_ancestors=rejected_non_ancestors,
            confounded_ancestors=confounded_ancestors,
            causal_shap_attributions=causal_shap,
            options=selected,
            graph_sensitivity=graph_sens,
        )


def capre_graph_sensitivity(
    query_row: pd.Series | Dict[str, float],
    options: Union[RecourseResult, CounterfactualOption, Dict[str, float], Sequence[Union[CounterfactualOption, Dict[str, float]]]],
    graphs: GraphsArg,
    train_df: pd.DataFrame,
    feature_columns: Sequence[str],
    outcome: str,
    predict_proba_fn: Optional[PredictorLike] = None,
    causal_predict_proba_fn: Optional[PredictorLike] = None,
    price_table: Optional[PriceTable] = None,
    primary_dag: Optional[DAGSpec] = None,
    *,
    threshold: Optional[float] = None,
    lambda_md: float = 0.0,
    min_overlap_ess: float = 0.0,
    scm_method: str = "ridge",
    confounding_rule: str = "adjustment",
    graph_scms: Optional[Mapping[str, LinearStructuralModel]] = None,
    graph_predictors: Optional[Mapping[str, PredictorLike]] = None,
    predictor_factory: Optional[Callable[[pd.DataFrame, List[str], str], PredictorLike]] = None,
    dispersion_fn: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
    causal_dispersion_fn: Optional[Callable[[pd.DataFrame], np.ndarray]] = None,
) -> GraphSensitivityResult:
    """Functional wrapper evaluating recourse options across competing domain DAGs.

    Mirrors R's ``capre_graph_sensitivity()``. When neither ``predict_proba_fn``
    nor ``causal_predict_proba_fn`` is supplied and ``outcome`` is a binary
    ``0/1`` column in ``train_df``, each distinct ancestor set across ``graphs``
    is scored with a standardized L2-regularized logistic model (or via
    ``predictor_factory`` / ``graph_predictors`` if supplied).
    """
    base_pred = causal_predict_proba_fn if causal_predict_proba_fn is not None else predict_proba_fn
    if base_pred is None:
        if outcome not in train_df.columns and graph_predictors is None and predictor_factory is None:
            raise ValueError(
                "Supply predict_proba_fn / causal_predict_proba_fn, graph_predictors, predictor_factory, "
                f"or include binary outcome {outcome!r} in train_df."
            )
        # Placeholder flat callable; each graph will resolve via graph_predictors, predictor_factory, or outcome refit.
        base_pred = lambda X: np.zeros(len(X), dtype=float)
        # Ensure primary_dag is None when no primary predictor was supplied so auto-refit triggers for every graph.
        eff_primary_dag = None
    else:
        eff_primary_dag = primary_dag

    explainer = CapreExplainer(
        predict_proba_fn=predict_proba_fn if predict_proba_fn is not None else base_pred,
        causal_predict_proba_fn=causal_predict_proba_fn if causal_predict_proba_fn is not None else base_pred,
        train_df=train_df,
        feature_columns=feature_columns,
        outcome=outcome,
        price_table=price_table,
        dag=eff_primary_dag,
        dispersion_fn=dispersion_fn,
        causal_dispersion_fn=causal_dispersion_fn,
        scm_method=scm_method,
    )
    return explainer.graph_sensitivity(
        query_row=query_row,
        options=options,
        graphs=graphs,
        threshold=threshold,
        lambda_md=lambda_md,
        min_overlap_ess=min_overlap_ess,
        scm_method=scm_method,
        confounding_rule=confounding_rule,
        graph_scms=graph_scms,
        graph_predictors=graph_predictors,
        predictor_factory=predictor_factory,
    )


# Backwards-compatible alias
PriceDiceExplainer = CapreExplainer
