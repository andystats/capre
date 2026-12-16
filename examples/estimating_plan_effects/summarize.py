"""Part 5: compare what CAPRE's model promised, what TMLE estimated, and the truth. Reads both estimate files."""
from pathlib import Path

import numpy as np
import pandas as pd

here = Path(__file__).resolve().parent / "results"
d = pd.concat([pd.read_csv(here / f) for f in ("tmle_estimates.csv", "tmle_estimates_noisy_records.csv")])
d["gamma_u"] = d.file.str.extract(r"_g([\d.]+)_s")[0].astype(float)
rows = []
for (g, a), x in d.groupby(["gamma_u", "adjust"]):
    err, perr = 100 * (x.tmle - x.truth), 100 * (x.promised - x.truth)
    rows.append({
        "gamma_u": g, "adjust": a, "cohorts": len(x), "planned": int(x.n_planned.mean()),
        "truth": 100 * x.truth.mean(), "promised": 100 * x.promised.mean(), "tmle": 100 * x.tmle.mean(),
        "promise_error": perr.mean(), "tmle_error": err.mean(), "tmle_error_mc_se": err.std(ddof=1) / np.sqrt(len(x)),
        "covers": int(((x.low <= x.truth) & (x.high >= x.truth)).sum()),
        "promise_in_interval": int(((x.low <= x.promised) & (x.high >= x.promised)).sum()),
        "closer_than_promise": int((err.abs() < perr.abs()).sum()),
        "half_width": 196 * x.se.mean(), "max_weight": x.max_weight.max(), "weight_ess": x.weight_ess.mean(),
    })
out = pd.DataFrame(rows).round(2)
out.to_csv(here / "summary.csv", index=False)
print(out.to_string(index=False))
