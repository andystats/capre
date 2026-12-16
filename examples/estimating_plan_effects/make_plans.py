"""Part 1: CAPRE plans for new stays in the synthetic ICU benchmark, with their true effects.

The plans use only what precedes or sits beside the levers (bmi, 48-hour albumin and the levers' current values).
Tissue tolerance responds to the levers, so a plan that used it would not be estimable from one snapshot.
The risk model and the plan rule are learned on 2,800 stays and applied to 4,000 new ones.

Writes one CSV per cohort to the folder given on the command line. `estimate_effects.R` reads them.
Usage: python make_plans.py <folder for plan CSVs> [cohorts per level of confounding, default 20]
"""
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "python" / "src"), str(REPO / "examples" / "icu_hapri_synthetic")]

from joblib import Parallel, delayed  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.metrics import roc_curve  # noqa: E402

from capre import CapreExplainer, DAGSpec  # noqa: E402
import run_benchmark as rb  # noqa: E402

LEVERS = ["braden_mobility", "repositioning_q2h", "nutrition_kcal_pct"]
W = ["bmi", "serum_albumin"]
FEATS = W + LEVERS
SEEDS = range(20261127, 20261147)
GAMMAS = (0.0, 0.5, 1.0)
N_TRAIN, N_NEW, BUDGET = 2800, 4000, 5.5


def true_risk(df, u, levers):
    """Each stay's own risk with the levers set to `levers`, holding severity and its tissue residual fixed."""
    d = levers - df[LEVERS].to_numpy(float)
    tissue = df["tissue_tolerance"].to_numpy() + d @ np.array([0.55, 0.14, 0.016])
    logit = (
        -1.45 + 0.95 * u + 0.065 * (df["bmi"].to_numpy() - 28.0)
        - 0.62 * (levers[:, 0] - 2.0) - 0.22 * (levers[:, 1] - 8.0)
        - 0.72 * tissue - 0.42 * (df["serum_albumin"].to_numpy() - 3.0)
    )
    return 1.0 / (1.0 + np.exp(-logit))


def fast_forest(model):
    """The forest's own predicted risk, read straight from the trees. `predict_proba` is slow on tiny inputs."""
    trees = [t.tree_ for t in model.estimators_]

    def predict(X):
        x = X[FEATS].to_numpy(dtype=np.float32)
        value = np.array([t.predict(x).reshape(len(x), -1) for t in trees])
        return (value[:, :, 1] / value.sum(axis=2)).mean(axis=0)

    return predict


def one_cohort(seed, gamma, out_dir):
    start = time.time()
    train, _ = rb.generate_icu_scm_cohort(n=N_TRAIN, seed=seed, gamma_u=gamma)
    new, u = rb.generate_icu_scm_cohort(n=N_NEW, seed=seed + 500_000, gamma_u=gamma)
    model = RandomForestClassifier(
        n_estimators=250, min_samples_leaf=10, oob_score=True, n_jobs=1, random_state=seed
    ).fit(train[FEATS], train["hapri"])
    fpr, tpr, thr = roc_curve(train["hapri"], model.oob_decision_function_[:, 1])
    tau = float(thr[np.argmax(tpr - fpr)])
    predict = fast_forest(model)
    explainer = CapreExplainer(
        predict_proba_fn=predict, train_df=train, feature_columns=FEATS, outcome="hapri",
        price_table=rb.build_dag_and_prices()[1], dag=DAGSpec.from_daglettes("hapri", FEATS),
    )
    before = predict(new)
    plan = new[LEVERS].to_numpy(float).copy()
    for i in np.flatnonzero(before > tau):
        res = explainer.explain(new.iloc[i], threshold=tau, budget=BUDGET, mode="causal_priced", total_cfs=1, seed=seed)
        for f, v in (res.options[0].actions if res.options else {}).items():
            plan[i, LEVERS.index(f)] = v
    after = new[FEATS].copy()
    after[LEVERS] = plan
    out = new.copy()
    for j, f in enumerate(LEVERS):
        out[f + "_plan"] = plan[:, j]
    out["flagged"] = (before > tau).astype(int)
    out["has_plan"] = (plan != new[LEVERS].to_numpy(float)).any(axis=1).astype(int)
    out["model_before"], out["model_after"] = before, predict(after)
    out["true_before"], out["true_after"] = true_risk(new, u, new[LEVERS].to_numpy(float)), true_risk(new, u, plan)
    out.to_csv(Path(out_dir) / f"plans_g{gamma}_s{seed}.csv", index=False)
    p = out[out.has_plan == 1]
    return (f"gamma {gamma} seed {seed} tau {tau:.3f} flagged {out.flagged.sum()} planned {len(p)} "
            f"promised {100 * (p.model_after - p.model_before).mean():.1f} true {100 * (p.true_after - p.true_before).mean():.1f} "
            f"[{time.time() - start:.0f}s]")


if __name__ == "__main__":
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    seeds = list(SEEDS)[: int(sys.argv[2])] if len(sys.argv) > 2 else SEEDS
    for line in Parallel(n_jobs=-1, return_as="generator")(delayed(one_cohort)(s, g, out_dir) for g in GAMMAS for s in seeds):
        print(line, flush=True)
