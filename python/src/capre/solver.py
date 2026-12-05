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

import itertools
import math
import warnings
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union
import numpy as np
import pandas as pd

from .scm import LinearStructuralModel
from .spec import CounterfactualOption, DAGSpec, PriceTable, RecourseResult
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
        if self.dag is not None and self.scm is None:
            self.scm = LinearStructuralModel(self.dag, outcome=outcome, method=scm_method).fit(self.train_df)

        ref_df = raw_train_df if raw_train_df is not None else self.train_df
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
            ):
                cur = trial
        return cur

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

        Raises ``ValueError`` when a named mode needs a price table or a graph
        that was not supplied.
        """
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

        # Preserve all SCM columns from query_row while median-imputing feature_columns
        factual: Dict[str, float] = {}
        if self.scm is not None:
            for col in self.scm.feature_order:
                if col in query_row and query_row[col] is not None:
                    fv = float(query_row[col])
                    if math.isinf(fv):
                        raise ValueError(f"query_row[{col!r}] must not be infinite.")
                    factual[col] = self.scm._medians.get(col, 0.0) if math.isnan(fv) else fv
        for c in self.feature_columns:
            if c not in query_row:
                raise KeyError(f"query_row is missing required feature column {c!r}.")
            raw_v = query_row[c]
            fv = np.nan if raw_v is None else float(raw_v)
            if math.isinf(fv):
                raise ValueError(f"query_row[{c!r}] must be finite or missing.")
            factual[c] = self._medians[c] if math.isnan(fv) else fv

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

        if not candidate_pool:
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

        feasible_candidates: List[CounterfactualOption] = []
        grouped_scores: Dict[str, List[tuple[float, float, float]]] = {f: [] for f in all_admissible_levers}
        best_efficiency: Dict[str, float] = {f: 0.0 for f in all_admissible_levers}

        for (feat, v, st, c_val), r_after, d_after, ess_after in zip(
            single_specs, single_risks, single_disps, single_ess
        ):
            r_val = float(r_after)
            d_val = float(d_after)
            e_val = float(ess_after)
            adj_val = r_val + lam * d_val
            grouped_scores[feat].append((adj_val, c_val, v))
            drop = max(0.0, baseline_adj - adj_val)
            eff = drop / max(0.2, c_val)
            if eff > best_efficiency[feat]:
                best_efficiency[feat] = eff
            if (
                adj_val <= thr
                and r_val < risk_before - 1e-9
                and e_val >= ess_floor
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
            improving = [t for t in grouped_scores[feat] if t[0] < baseline_adj - 1e-9]
            pool_vals = improving if improving else grouped_scores[feat]
            if not pool_vals:
                continue
            by_risk = sorted(pool_vals, key=lambda t: (t[0], t[1]))
            by_eff = sorted(pool_vals, key=lambda t: -((baseline_adj - t[0]) / max(0.2, t[1])))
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
        passing_multi = [
            (c_raw, float(r_raw), raw_act)
            for (raw_act, _, c_raw), r_raw, d_raw, e_raw in zip(
                multi_specs, multi_risks, multi_disps, multi_ess
            )
            if (
                float(r_raw) + lam * float(d_raw) <= thr
                and float(r_raw) < risk_before - 1e-9
                and float(e_raw) >= ess_floor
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
        )


# Backwards-compatible alias
PriceDiceExplainer = CapreExplainer
