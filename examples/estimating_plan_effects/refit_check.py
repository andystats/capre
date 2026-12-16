"""Part 3: why does the model promise too much? Scores the same plans with the same kind of model, refitted.

The promise comes from the forest that chose the plans. Here a forest of the same kind is fitted to the new stays,
cross-fitted in five folds, so it had no part in choosing the plans. If selection is the problem, the refitted forest
should come closer to the truth when severity does not affect the levers.

Usage: python refit_check.py <folder of plan CSVs> <output CSV>
"""
import re
import sys
from pathlib import Path

from joblib import Parallel, delayed
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import KFold

LEVERS = ["braden_mobility", "repositioning_q2h", "nutrition_kcal_pct"]
BASE = ["bmi", "serum_albumin"]
RECORDS = ["lab_count_48h", "lactate_draws_48h"]


def one(path):
    d = pd.read_csv(path)
    moved = d.copy()
    moved[LEVERS] = d[[f + "_plan" for f in LEVERS]].to_numpy()
    p = (d.has_plan == 1).to_numpy()
    gamma, seed = re.search(r"_g([\d.]+)_s(\d+)", path.name).groups()
    row = {"gamma_u": float(gamma), "seed": int(seed), "truth": (d.true_after - d.true_before)[p].mean(),
           "promise": (d.model_after - d.model_before)[p].mean(),
           "promise_error_before": (d.model_before - d.true_before)[p].mean(),
           "promise_error_after": (d.model_after - d.true_after)[p].mean()}
    for name, cols in (("refit_baseline", BASE + LEVERS), ("refit_records", BASE + RECORDS + LEVERS)):
        change = np.zeros(len(d))
        for fit, test in KFold(5, shuffle=True, random_state=1).split(d):
            m = RandomForestClassifier(250, min_samples_leaf=10, n_jobs=1, random_state=1).fit(d[cols].iloc[fit], d.hapri.iloc[fit])
            change[test] = m.predict_proba(moved[cols].iloc[test])[:, 1] - m.predict_proba(d[cols].iloc[test])[:, 1]
        row[name] = change[p].mean()
    return row


if __name__ == "__main__":
    files = sorted(Path(sys.argv[1]).glob("plans_*.csv"))
    r = pd.DataFrame(Parallel(n_jobs=-2)(delayed(one)(f) for f in files)).sort_values(["gamma_u", "seed"])
    r.to_csv(sys.argv[2], index=False)
    g = r.groupby("gamma_u")
    out = 100 * g.mean().drop(columns="seed")
    for c in ("promise", "refit_baseline", "refit_records"):
        e = 100 * (r[c] - r.truth)
        out[c + "_err"] = e.groupby(r.gamma_u).mean()
        out[c + "_err_se"] = e.groupby(r.gamma_u).std() / np.sqrt(g.size())
    print(out.round(2).T.to_string())
