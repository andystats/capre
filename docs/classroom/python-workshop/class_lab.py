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
from class_design import (ANCESTORS, DAG, DATA, DESIGN, FEATURES, MODES, RECORDING_COUNTS, SEED,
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


def graph_roles(dag, price_table, outcome="loan_default"):
    """Read each column's role from the graph and the price table."""
    causes = dag.ancestors(outcome)
    confounded = dag.confounded_ancestors(outcome)
    order = ("lever", "locked balance", "locked history", "recording count", "hidden", "outcome")
    rows = []
    for column in dag.nodes:
        spec = price_table.get(column)
        if column in dag.latent_nodes:
            role = "hidden"
        elif column == outcome:
            role = "outcome"
        elif column not in causes:
            role = "recording count"
        elif spec.modifiable and (np.isfinite(spec.cost_up) or np.isfinite(spec.cost_down)):
            role = "lever"
        elif dag.parents(column, observed_only=True):
            role = "locked balance"
        else:
            role = "locked history"
        rows.append((column, role, column in causes, column in confounded))
    rows.sort(key=lambda row: (order.index(row[1]), row[0]))
    return pd.DataFrame(rows, columns=["column", "role", "reaches_default", "confounded"])


def show(result):
    """Print the score and options for one search."""
    def number(value):
        return f"{value:.4f}".rstrip("0").rstrip(".")

    budget = "no budget" if result.budget is None or np.isinf(result.budget) else f"budget {number(result.budget)}"
    print(f"capre_recourse_result: mode {result.mode}, threshold {number(result.threshold)}, {budget}")
    passes = " (already passes)" if result.already_below_threshold else ""
    print(f"  Risk before: {number(result.risk_before)}{passes}")
    print(f"  Options: {len(result.options)}")
    for i, option in enumerate(result.options, 1):
        changes = ", ".join(f"{name} = {number(value)}" for name, value in option.actions.items())
        print(f"  {i}. cost {number(option.total_cost)}, risk after {number(option.risk_after)}: {changes}")
    if result.rejected_non_ancestors:
        print("  Left out as non-causes:", ", ".join(result.rejected_non_ancestors))


def show_prices(table):
    """Print the price table with the columns the R package prints: the setup charge a whole domain shares, then
    for each column its own setup charge, the price of a move of one training standard deviation up or down, the
    exponent that makes a bigger move cost more than its share, and the values the column may take."""
    shared = table.domain_setup_costs
    if shared:
        print("Shared domain setup:", ", ".join(f"{domain} = {cost:g}" for domain, cost in shared.items()))
    rows = []
    for name in FEATURES:
        spec = table.get(name)
        row = dict(feature=name, domain=spec.domain, mod=spec.modifiable)
        if spec.modifiable:
            # A shared domain charge replaces the column's own setup charge, so that column shows 0.
            row.update(setup=0.0 if spec.domain in shared else spec.setup_cost, up=spec.cost_up, down=spec.cost_down,
                       conv=spec.convexity, bounds="[{:g},{:g}]".format(*spec.bounds),
                       step="-" if spec.step is None else f"{spec.step:g}")
        rows.append(row)
    print(pd.DataFrame(rows).to_string(index=False, na_rep="-"))


def show_graph():
    """Display the teaching graph in a notebook or print its path."""
    path = DATA.parent / "figures" / "teaching-dag.svg"
    try:
        from IPython import get_ipython
        shell = get_ipython()
    except ImportError:
        shell = None
    if getattr(shell, "kernel", None) is not None and path.is_file():
        from IPython.display import SVG, display
        display(SVG(filename=str(path)))
    else:
        print(path)


@threadpool_limits.wrap(limits=1)
def fit_workshop(cohort, seed=SEED):
    train, cases = split_cohort(cohort)
    full, ancestor = [ClassroomSuperLearner(cols, cv_folds=3, seed=seed).fit(train, train.loan_default)
                      for cols in (FEATURES, ANCESTORS)]
    scm = LinearStructuralModel(DAG, "loan_default").fit(train)
    return WorkshopFit(train, cases, full, ancestor, scm, train[FEATURES].std().to_dict())


@threadpool_limits.wrap(limits=1)
def predict_cases(fit, recording_price=0.08, price_noise_sd=0, lambda_md=0.5, seed=SEED):
    """Record all model decisions before the key is opened."""
    if not np.isfinite(lambda_md) or lambda_md < 0:
        raise ValueError("lambda_md must be finite and nonnegative.")
    estimated = prices(recording_price, price_noise_sd, seed)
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
            if plan == "silence_alarm":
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
                            recording_edit=bool(set(actions) & set(RECORDING_COUNTS)),
                            infeasible_edit=bool(actions) and not feasible,
                            oracle_recourse=bool(feasible and before > threshold >= after and cost <= budget)))
    plans = pd.concat([plans.reset_index(drop=True), pd.DataFrame(records)], axis=1)
    fixed = fixed.merge(key, on="applicant_id", how="left", validate="many_to_one")
    is_bundle = fixed.plan == "budget_bundle"
    key_after = np.where(is_bundle, fixed.oracle_risk_budget_bundle, fixed.oracle_risk_silence_alarm)
    replayed_after = np.asarray([
        oracle_after(cases.loc[r.applicant_id], fixed_actions(cases.loc[r.applicant_id])[r.plan], r.oracle_risk_factual)
        for r in fixed.itertuples()
    ], dtype=float)
    if not np.allclose(replayed_after, key_after):
        raise ValueError("The replayed true risk disagreed with the answer key.")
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
        no_option=("status", lambda s: sum(s == "no_option")), recording_plans=("recording_edit", "sum"),
        infeasible_plans=("infeasible_edit", "sum"), oracle_recourse=("oracle_recourse", "sum"),
        median_md=("model_disagreement", "median"), median_ess=("overlap_ess", "median")).reset_index()
    return summary, plans, fixed


def plan_text(row, actions):
    """Name the starting and ending values for each change."""
    if not actions:
        return "no plan found"
    parts = []
    for field, target in actions.items():
        name = field.removesuffix("_usd").removesuffix("_12m").replace("_", " ")
        unit = " USD" if field.endswith("_usd") else ""
        parts.append(f"{name} {row[field]:g} to {target:g}{unit}")
    return " and ".join(parts)


def case_table(fit, plans):
    """Compare each search with the answer key, one row per file and search."""
    searches = {"flat_priced": "prices only", "causal_priced": "prices and graph"}
    files = fit.cases.set_index("applicant_id")[FEATURES]
    rows = []
    for plan in plans.loc[plans["mode"].isin(searches)].itertuples():
        row = files.loc[plan.applicant_id]
        actions = json.loads(plan.actions)
        state = fit.scm.intervene(row.to_dict(), actions) if plan.mode == "causal_priced" and actions else row
        passes = plan.status == "already_below"
        if passes:
            verdict = "score already under the cutoff"
        elif not actions:
            verdict = "no plan found"
        elif plan.oracle_after == plan.oracle_before:
            verdict = "no change"
        elif plan.oracle_after > DESIGN["threshold"]:
            verdict = "lower, still above the cutoff"
        else:
            verdict = "truly under the cutoff"
        rows.append((plan.applicant_id, searches[plan.mode], "none needed" if passes else plan_text(row, actions),
                     state["revolving_util_pct"], state["cushion_months"], plan.model_before, plan.model_after,
                     plan.oracle_before, plan.oracle_after, verdict))
    return pd.DataFrame(rows, columns=["applicant_id", "search", "plan", "util_after", "cushion_after",
                                       "score_before", "score_after", "true_before", "true_after", "verdict"])


def show_cases(cases):
    """Print the case table in blocks that fit an 80-column console, with every number at two decimals."""
    def change(before, after):
        return [f"{b:.2f}" if pd.isna(a) else f"{b:.2f} to {a:.2f}" for b, a in zip(before, after)]

    print(cases[["applicant_id", "search", "plan"]].to_string(index=False))
    for search, x in cases.groupby("search", sort=False):
        print(f"\nSearch with {search}")
        print(pd.DataFrame({"applicant_id": x.applicant_id, "score": change(x.score_before, x.score_after),
                            "true_risk": change(x.true_before, x.true_after),
                            "verdict": x.verdict}).to_string(index=False))


def plot_cases(fit, plans):
    """Plot the change in score and true risk for each file."""
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    tab = case_table(fit, plans)
    ids = tab.applicant_id.drop_duplicates().tolist()
    positions = {name: i for i, name in enumerate(ids)}
    score, truth, ink = "#00929B", "#B4531A", "#193D42"
    cutoff = DESIGN["threshold"]
    fig, axes = plt.subplots(1, 2, figsize=(12, max(3.4, 0.65 * len(ids) + 1.6)))
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.19, top=0.86, wspace=0.27)
    for ax, search in zip(axes, ("prices only", "prices and graph")):
        ax.set_title(f"Search with {search}", color=ink, pad=18)
        ax.set_xlabel("Chance of default", color=ink)
        ax.set_xlim(0, 1)
        ax.set_ylim(len(ids) - 0.5, -0.5)
        ax.set_yticks(range(len(ids)), labels=ids)
        ax.tick_params(colors=ink)
        ax.tick_params(axis="y", length=0)
        ax.spines[["left", "right", "top"]].set_visible(False)
        ax.spines["bottom"].set_color("#C9D3D1")
        ax.axvline(cutoff, linestyle="--", color="#53696A", linewidth=1, zorder=0)
        ax.annotate(f"cutoff {cutoff:.2f}", (cutoff, 1), xycoords=ax.get_xaxis_transform(),
                    xytext=(3, 2), textcoords="offset points", fontsize=9, color=ink)
        for row in tab.loc[tab.search == search].itertuples():
            y = positions[row.applicant_id]
            if pd.isna(row.true_after):  # no plan to draw: none was found, or none was needed
                ax.text(0.5, y, row.verdict, ha="center", va="center", color=ink)
                continue
            for before, after, level, color in ((row.score_before, row.score_after, y - 0.17, score),
                                                (row.true_before, row.true_after, y + 0.17, truth)):
                if after != before:
                    ax.annotate("", (after, level), (before, level),
                                arrowprops=dict(arrowstyle="->", color=color, lw=1.7, shrinkA=0, shrinkB=0))
                ax.plot(before, level, "o", color=color, markersize=5)
            # The label sits right of an unchanged risk and left of a lowered one, and stays inside the axes near 0 and 1.
            dx = 6 if row.verdict == "no change" and row.true_after <= 0.92 else -5
            dy = 0
            if row.true_after < 0.08:
                dx, dy = 3, -8
            ax.annotate(f"{row.true_after:.2f}", (row.true_after, y + 0.17), xytext=(dx, dy),
                        textcoords="offset points", ha="left" if dx > 0 else "right", va="center",
                        fontsize=9, color=ink)
    labels = ("Default risk score (the model)", "True risk (the answer key)")
    lines = [Line2D([], [], color=color, marker="o", markersize=5, label=label)
             for color, label in zip((score, truth), labels)]
    fig.legend(handles=lines, loc="lower center", ncol=2, frameon=False, labelcolor=ink)
    return fig


def save_results(result, output_dir):
    summary, plans, fixed, cases = result
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    for name, table in (("summary", summary), ("plans", plans), ("fixed-plans", fixed), ("cases", cases)):
        table.to_csv(output / f"{name}.csv", index=False)
    comparison_plot(summary, output / "comparison.png")
    return summary


def run_class_lab(output_dir="output"):
    fit = fit_workshop(pd.read_csv(DATA / "credit-underwriting-cohort.csv"))
    plans, fixed = predict_cases(fit)
    key = pd.read_csv(DATA / "oracle-answer-key.csv")
    summary, plans, fixed = audit(fit, plans, fixed, key)
    return save_results((summary, plans, fixed, case_table(fit, plans)), output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="output")
    args = parser.parse_args()
    print(run_class_lab(args.output_dir).to_string(index=False))
