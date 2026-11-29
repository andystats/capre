"""Shared classroom design, paired simulation, and the post-search oracle."""

import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from capre import DAGSpec, LeverSpec, PriceTable


DATA = Path(__file__).resolve().parents[1] / "data"
DESIGN = json.loads((DATA / "workshop-design.json").read_text(encoding="utf-8"))
SEED = DESIGN["seed"]
FEATURES = list(DESIGN["levers"])
PROXIES = ["lab_count_48h", "lactate_draws_48h"]
DAG = DAGSpec.from_dagitty(DESIGN["dag"])
ANCESTORS = [f for f in FEATURES if f in DAG.ancestors("hapri", observed_only=True)]
MODES = ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced")


def uniforms(seed, count):
    """Park-Miller uniforms. R uses the same integer recurrence for paired runs."""
    if isinstance(seed, bool) or int(seed) != seed or not 0 <= seed < 2147483646:
        raise ValueError("Use an integer seed between 0 and 2147483645.")
    state = int(seed) + 1
    values = np.empty(count)
    for i in range(count):
        state = (48271 * state) % 2147483647
        values[i] = state / 2147483647
    return values


def normal_scores(values):
    return np.fromiter(map(NormalDist().inv_cdf, values), dtype=float, count=len(values))


def prices(proxy_cost=0.08, price_noise_sd=0.0, seed=SEED):
    if not np.isfinite([proxy_cost, price_noise_sd]).all() or min(proxy_cost, price_noise_sd) < 0:
        raise ValueError("Prices and their log-scale SD must be finite and nonnegative.")
    # Separate stream; all scenarios use identical shocks when the seed is held fixed.
    noise_seed = (int(seed) + 7919) % 2147483646
    shocks = iter(np.exp(price_noise_sd * normal_scores(uniforms(noise_seed, 32))))
    specs = []
    for name, settings in DESIGN["levers"].items():
        kwargs = dict(settings)
        if kwargs.get("modifiable", True):
            up = proxy_cost if name in PROXIES else kwargs["cost_up"]
            down = proxy_cost if name in PROXIES else math.inf
            kwargs.update(cost_up=up * next(shocks), cost_down=down * next(shocks),
                          setup_cost=kwargs.get("setup_cost", 0.0) * next(shocks))
        specs.append(LeverSpec(name, **kwargs))
    return PriceTable.from_list(specs, {"mobility": DESIGN["mobility_setup"] * next(shocks)})


def split_cohort(cohort):
    ordered = cohort.sort_values("patient_id")
    if len(ordered) != DESIGN["n_stays"] or not ordered.patient_id.is_unique:
        raise ValueError("Expected 600 distinct classroom stays.")
    train, test = ordered.iloc[:DESIGN["n_train"]], ordered.iloc[DESIGN["n_train"]:]
    rule = DESIGN["flag"]
    flagged = test.loc[(test.braden_mobility <= rule["max_mobility"]) &
                       (test.turning_q2h_pct <= rule["max_turning"]) &
                       (test.lab_count_48h >= rule["min_labs"])].head(DESIGN["n_flags"])
    if flagged.empty:
        raise ValueError("No test stay meets the classroom flag for this scenario.")
    return train, flagged


def fixed_actions(row):
    targets = DESIGN["fixed"]
    return {
        "proxy_cut": {f: max(0, row[f] - targets[k]) for f, k in
                      zip(PROXIES, ("lab_cut", "lactate_cut"))},
        "turn_bundle": {"braden_mobility": max(row["braden_mobility"], targets["mobility_goal"]),
                        "turning_q2h_pct": max(row["turning_q2h_pct"], targets["turning_goal"])},
    }


def oracle_after(row, actions, factual_risk):
    """Replay a feasible action on the simulator's log odds, holding this stay's shocks fixed."""
    c = DESIGN["structural"]
    delta = {f: target - row[f] for f, target in actions.items()}
    mobility = delta.get("braden_mobility", 0)
    albumin = c["nutrition_albumin"] * delta.get("enteral_nutrition_pct", 0)
    tissue = (c["mobility_tissue"] * mobility + c["turning_tissue"] * delta.get("turning_q2h_pct", 0)
              + c["albumin_tissue"] * albumin)
    shift = c["tissue_logit"] * tissue + c["mobility_logit"] * mobility
    if shift == 0:
        return factual_risk
    return 1 / (1 + math.exp(-(math.log(factual_risk / (1 - factual_risk)) + shift)))


def simulate(seed=SEED, gamma_u=1.0):
    """Produce observations and a separate key. Severity exists only during generation."""
    if not math.isfinite(gamma_u) or gamma_u < 0:
        raise ValueError("gamma_u must be finite and nonnegative.")
    n = DESIGN["n_stays"]
    streams = uniforms(seed, 10 * n).reshape(10, n)
    u, e_bmi, e_mob, e_turn, e_food, e_alb, e_tis, e_lab, e_lac = map(normal_scores, streams[:9])
    c = DESIGN["structural"]
    bmi = np.round(np.clip(28.5 + 5.2 * e_bmi, 16.5, 52), 1)
    mob = np.clip(np.rint(2.65 - 0.45 * gamma_u * u + 0.75 * e_mob), 1, 4).astype(int)
    turn = np.clip(np.rint(65 - 8 * gamma_u * u + 16 * e_turn), 0, 100).astype(int)
    food = np.clip(np.rint(64 - 7 * gamma_u * u + 16 * e_food), 0, 100).astype(int)
    albumin = 3.25 + c["nutrition_albumin"] * (food - 65) - 0.20 * gamma_u * u + 0.25 * e_alb
    tissue = (c["mobility_tissue"] * (mob - 2.5) + c["turning_tissue"] * (turn - 65)
              + c["albumin_tissue"] * (albumin - 3.2) + c["bmi_tissue"] * (bmi - 28)
              - 0.18 * gamma_u * u + 0.45 * e_tis)
    labs = np.clip(np.rint(35 + 8 * u + 4 * e_lab), 0, 120).astype(int)
    lactates = np.clip(np.rint(5 + 2 * u + 1.4 * e_lac), 0, 24).astype(int)
    eta = (-0.95 + c["tissue_logit"] * tissue + c["mobility_logit"] * (mob - 2.5)
           + c["bmi_logit"] * (bmi - 28) + 1.25 * u)
    p = 1 / (1 + np.exp(-eta))
    cohort = pd.DataFrame(dict(zip(FEATURES, (bmi, mob, turn, food, albumin, tissue, labs, lactates))))
    cohort.insert(0, "patient_id", [f"ICU-{i:04d}" for i in range(1, n + 1)])
    cohort["hapri"] = (streams[9] < p).astype(int)
    train, flagged = split_cohort(cohort)
    scales = train[FEATURES].std().to_dict()
    true_prices = prices()
    key = []
    for i, row in flagged.iterrows():
        actions = fixed_actions(row)
        key.append(dict(patient_id=row.patient_id, oracle_risk_factual=p[i],
                        oracle_risk_proxy_cut=p[i],
                        oracle_risk_turn_bundle=oracle_after(row, actions["turn_bundle"], p[i]),
                        oracle_true_cost_turn_bundle=true_prices.total_cost(row, actions["turn_bundle"], scales)))
    return cohort, pd.DataFrame(key)
