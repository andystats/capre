"""Fit, search, and reveal the fixed credit-underwriting classroom exercise. Run with python class_lab.py."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits  # installed with scikit-learn

from capre import CapreExplainer, CapreSuperLearner, LinearStructuralModel
from class_design import (ANCESTORS, DAG, DATA, DESIGN, FEATURES, MODES, PROXIES, SEED,
                          fixed_actions, oracle_after, prices, split_cohort)
from plot_counts import comparison_plot

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "1")


class ClassroomSuperLearner(CapreSuperLearner):
    """Keep the four CAPRE learner families, with a smaller forest and boosting run."""

    def _build_library(self, cols):
        library = super()._build_library(cols)
        for name, model in library:
            if name == "regularized_rf":
                model.set_params(clf__n_estimators=24, clf__max_features=0.85, clf__min_samples_leaf=8)
            if name == "hist_gbdt":
                model.set_params(clf__max_iter=36)
        return library


class ScoreCache:
    """Reuse risk and dispersion when the solver revisits the same feature vector."""

    def __init__(self, model):
        self.model = model
        self.scores = {}

    def values(self, rows):
        keys = list(map(tuple, rows[self.model.feature_columns].to_numpy(dtype=float)))
        missing = list(dict.fromkeys(k for k in keys if k not in self.scores))
        if missing:
            frame = pd.DataFrame(missing, columns=self.model.feature_columns)
            pred = self.model.predict_with_dispersion(frame)
            self.scores.update(zip(missing, zip(pred.mean_risk, pred.model_disagreement)))
        return np.asarray([self.scores[k] for k in keys])

    def risk(self, rows):
        return self.values(rows)[:, 0]

    def spread(self, rows):
        return self.values(rows)[:, 1]


@dataclass
class WorkshopFit:
    train: pd.DataFrame
    cases: pd.DataFrame
    full: CapreSuperLearner
    ancestor: CapreSuperLearner
    scm: LinearStructuralModel
    scales: dict


@threadpool_limits.wrap(limits=1)
def fit_workshop(cohort, seed=SEED):
    train, cases = split_cohort(cohort)
    full, ancestor = [ClassroomSuperLearner(cols, cv_folds=3, seed=seed).fit(train, train.loan_default)
                      for cols in (FEATURES, ANCESTORS)]
    scm = LinearStructuralModel(DAG, "loan_default").fit(train)
    return WorkshopFit(train, cases, full, ancestor, scm, train[FEATURES].std().to_dict())


@threadpool_limits.wrap(limits=1)
def predict_cases(fit, proxy_cost=0.08, price_noise_sd=0, lambda_md=0.5, seed=SEED):
    """Record all model decisions before the key is opened."""
    if not np.isfinite(lambda_md) or lambda_md < 0:
        raise ValueError("lambda_md must be finite and nonnegative.")
    estimated = prices(proxy_cost, price_noise_sd, seed)
    full, ancestor = ScoreCache(fit.full), ScoreCache(fit.ancestor)
    solver = CapreExplainer(full.risk, fit.train, FEATURES, "loan_default", estimated, DAG, fit.scm,
                            ancestor.risk, full.spread, ancestor.spread)
    threshold, budget = DESIGN["threshold"], DESIGN["budget"]
    plans, fixed = [], []
    for _, row in fit.cases.iterrows():
        factual = row[FEATURES].astype(float).to_dict()
        for mode in MODES:
            result = solver.explain(factual, threshold=threshold, budget=budget, mode=mode,
                                    total_cfs=1, max_bundle_size=2, max_anchor_levers=3,
                                    lambda_md=lambda_md, seed=seed)
            below = bool(result.risk_before <= threshold)
            opt = result.options[0] if (not below and result.options) else None
            status = "already_below" if below else ("flip" if opt else "no_option")
            actions = opt.actions if opt else {}
            plans.append(dict(applicant_id=row.applicant_id, mode=mode, status=status,
                              actions=json.dumps(actions, sort_keys=True), model_before=result.risk_before,
                              model_after=opt.risk_after if opt else np.nan,
                              search_cost=opt.total_cost if opt else np.nan,
                              model_disagreement=opt.model_disagreement if opt else np.nan,
                              overlap_ess=opt.overlap_ess if opt else np.nan))
        for plan, actions in fixed_actions(factual).items():
            if plan == "proxy_cut":
                state, model, predictor = {**factual, **actions}, full, "all_eight"
            else:
                state, model, predictor = fit.scm.intervene(factual, actions), ancestor, "six_ancestors"
            scores = model.values(pd.DataFrame([factual, state]))
            after, spread = scores[1]
            fixed.append(dict(applicant_id=row.applicant_id, plan=plan, predictor=predictor,
                              model_before=scores[0, 0], model_after=after, model_disagreement=spread,
                              model_flip=bool(scores[0, 0] > threshold and after + lambda_md * spread <= threshold),
                              estimated_cost=estimated.total_cost(factual, actions, fit.scales)))
    return pd.DataFrame(plans), pd.DataFrame(fixed)


def audit(fit, plans, fixed, key):
    """Grade the actual selected actions as well as the two prespecified contrasts."""
    if not key.applicant_id.is_unique or set(key.applicant_id) != set(fit.cases.applicant_id):
        raise ValueError("The key must match the flagged IDs for this scenario.")
    by_id = key.set_index("applicant_id")
    cases = fit.cases.set_index("applicant_id")
    true_prices = prices()
    threshold, budget = DESIGN["threshold"], DESIGN["budget"]
    records = []
    for plan in plans.itertuples():
        row = cases.loc[plan.applicant_id]
        actions = json.loads(plan.actions)
        before = by_id.at[plan.applicant_id, "oracle_risk_factual"]
        cost = true_prices.total_cost(row, actions, fit.scales) if actions else np.nan
        feasible = bool(np.isfinite(cost))
        after = oracle_after(row, actions, before) if feasible else np.nan
        records.append(dict(oracle_before=before, oracle_after=after, true_cost=cost,
                            proxy_edit=bool(set(actions) & set(PROXIES)),
                            infeasible_edit=bool(actions) and not feasible,
                            oracle_recourse=bool(feasible and before > threshold >= after and cost <= budget)))
    plans = pd.concat([plans.reset_index(drop=True), pd.DataFrame(records)], axis=1)
    fixed = fixed.merge(key, on="applicant_id", how="left", validate="many_to_one")
    is_bundle = fixed.plan == "budget_bundle"
    key_after = np.where(is_bundle, fixed.oracle_risk_budget_bundle, fixed.oracle_risk_proxy_cut)
    replayed_after = np.asarray([
        oracle_after(cases.loc[r.applicant_id], fixed_actions(cases.loc[r.applicant_id])[r.plan], r.oracle_risk_factual)
        for r in fixed.itertuples()
    ], dtype=float)
    if not np.allclose(replayed_after, key_after):
        raise ValueError("Independent oracle replay disagreed with the answer key.")
    fixed["oracle_after"] = replayed_after
    fixed["true_cost"] = [true_prices.total_cost(cases.loc[r.applicant_id],
                         fixed_actions(cases.loc[r.applicant_id])[r.plan], fit.scales) for r in fixed.itertuples()]
    if not np.allclose(fixed.loc[is_bundle, "true_cost"], fixed.loc[is_bundle, "oracle_true_cost_budget_bundle"]):
        raise ValueError("Training scales or budget-bundle targets disagree with the key.")
    fixed["oracle_recourse"] = ((fixed.oracle_risk_factual > threshold) & (fixed.oracle_after <= threshold)
                                & (fixed.true_cost <= budget))
    summary = plans.groupby("mode", sort=False).agg(
        n_flagged=("applicant_id", "size"), model_flips=("status", lambda s: sum(s == "flip")),
        already_below=("status", lambda s: sum(s == "already_below")),
        no_option=("status", lambda s: sum(s == "no_option")), proxy_plans=("proxy_edit", "sum"),
        infeasible_plans=("infeasible_edit", "sum"), oracle_recourse=("oracle_recourse", "sum"),
        median_md=("model_disagreement", "median"), median_ess=("overlap_ess", "median")).reset_index()
    return summary, plans, fixed


def save_results(result, output_dir):
    summary, plans, fixed = result
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, table in (("summary", summary), ("plans", plans), ("fixed-plans", fixed)):
        table.to_csv(output / f"{name}.csv", index=False)
    comparison_plot(summary, output / "comparison.png")
    return summary


def run_class_lab(output_dir="output"):
    fit = fit_workshop(pd.read_csv(DATA / "credit-underwriting-cohort.csv"))
    plans, fixed = predict_cases(fit)
    key = pd.read_csv(DATA / "oracle-answer-key.csv")
    return save_results(audit(fit, plans, fixed, key), output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="output")
    args = parser.parse_args()
    print(run_class_lab(args.output_dir).to_string(index=False))
