"""Shared classroom design, paired credit simulation, and the answer key that grades each plan."""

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
RECORDING_COUNTS = ["hard_inquiries_12m", "overdraft_alerts_12m"]
DAG = DAGSpec.from_dagitty(DESIGN["dag"])
ANCESTORS = [f for f in FEATURES if f in DAG.ancestors("loan_default", observed_only=True)]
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


def prices(recording_price=0.08, price_noise_sd=0.0, seed=SEED):
    if not np.isfinite([recording_price, price_noise_sd]).all() or min(recording_price, price_noise_sd) < 0:
        raise ValueError("Prices and their log-scale SD must be finite and nonnegative.")
    # Separate stream; all scenarios use identical shocks when the seed is held fixed.
    noise_seed = (int(seed) + 7919) % 2147483646
    shocks = iter(np.exp(price_noise_sd * normal_scores(uniforms(noise_seed, 32))))
    specs = []
    for name, settings in DESIGN["levers"].items():
        kwargs = dict(settings)
        if kwargs.get("modifiable", True):
            up = recording_price if name in RECORDING_COUNTS else kwargs["cost_up"]
            down = recording_price if name in RECORDING_COUNTS else math.inf
            kwargs.update(cost_up=up * next(shocks), cost_down=down * next(shocks),
                          setup_cost=kwargs.get("setup_cost", 0.0) * next(shocks))
        specs.append(LeverSpec(name, **kwargs))
    return PriceTable.from_list(specs, {"budget": DESIGN["budget_setup"] * next(shocks)})


def split_cohort(cohort):
    ordered = cohort.sort_values("applicant_id")
    if len(ordered) != DESIGN["n_applicants"] or not ordered.applicant_id.is_unique:
        raise ValueError("Expected 600 distinct classroom applicants.")
    train, test = ordered.iloc[:DESIGN["n_train"]], ordered.iloc[DESIGN["n_train"]:]
    rule = DESIGN["flag"]
    flagged = test.loc[(test.auto_paydown_usd <= rule["max_paydown"]) &
                       (test.savings_transfer_usd <= rule["max_savings"]) &
                       (test.extra_work_hours <= rule["max_hours"]) &
                       (test.overdraft_alerts_12m >= rule["min_alerts"])].head(DESIGN["n_flags"])
    if flagged.empty:
        raise ValueError("No test applicant meets the classroom flag for this scenario.")
    return train, flagged


def fixed_actions(row):
    targets = DESIGN["fixed"]
    return {
        "silence_alarm": {f: max(0, row[f] - targets[k]) for f, k in
                          zip(RECORDING_COUNTS, ("inquiry_cut", "alert_cut"))},
        "budget_bundle": {"auto_paydown_usd": max(row["auto_paydown_usd"], targets["paydown_goal"]),
                          "savings_transfer_usd": max(row["savings_transfer_usd"], targets["savings_goal"])},
    }


def oracle_after(row, actions, factual_risk):
    """Replay a feasible action on the simulator's log odds, holding this applicant's shocks fixed."""
    c = DESIGN["structural"]
    delta = {f: target - row[f] for f, target in actions.items()}
    paydown = delta.get("auto_paydown_usd", 0)
    savings = delta.get("savings_transfer_usd", 0)
    hours = delta.get("extra_work_hours", 0)
    util = c["paydown_util"] * paydown + c["hours_util"] * hours
    cushion = c["savings_cushion"] * savings + c["hours_cushion"] * hours + c["util_cushion"] * util
    shift = c["util_logit"] * util + c["cushion_logit"] * cushion + c["paydown_logit"] * paydown
    if shift == 0:
        return factual_risk
    return 1 / (1 + math.exp(-(math.log(factual_risk / (1 - factual_risk)) + shift)))


def simulate(seed=SEED, gamma_u=1.0):
    """Produce observations and a separate key. Latent distress exists only during generation."""
    if not math.isfinite(gamma_u) or gamma_u < 0:
        raise ValueError("gamma_u must be finite and nonnegative.")
    n = DESIGN["n_applicants"]
    streams = uniforms(seed, 10 * n).reshape(10, n)
    u, e_hist, e_pay, e_sav, e_hrs, e_util, e_cush, e_inq, e_alt = map(normal_scores, streams[:9])
    c = DESIGN["structural"]
    history = np.round(np.clip(8.0 + 4.2 * e_hist, 1.0, 28.0), 1)
    paydown = np.clip(25 * np.rint((260 - 42 * gamma_u * u + 130 * e_pay) / 25), 0, 600).astype(int)
    savings = np.clip(25 * np.rint((215 - 35 * gamma_u * u + 110 * e_sav) / 25), 0, 500).astype(int)
    hours = np.clip(np.rint(6.0 - 1.1 * gamma_u * u + 3.2 * e_hrs), 0, 16).astype(int)
    util = (52.0 + c["paydown_util"] * (paydown - 260) + c["hours_util"] * (hours - 6.0)
            + c["history_util"] * (history - 8.0) + 1.5 * gamma_u * u + 5.2 * e_util)
    cushion = (4.40 + c["savings_cushion"] * (savings - 215) + c["hours_cushion"] * (hours - 6.0)
               + c["util_cushion"] * (util - 52.0) - 0.10 * gamma_u * u + 0.36 * e_cush)
    inquiries = np.clip(np.rint(4.0 + 1.2 * u + 1.8 * e_inq), 0, 30).astype(int)
    alerts = np.clip(np.rint(6.5 + 4.2 * u + 0.5 * e_alt), 0, 24).astype(int)
    eta = (-4.75 + c["util_logit"] * (util - 52.0) + c["cushion_logit"] * (cushion - 4.40)
           + c["paydown_logit"] * (paydown - 260) + c["history_logit"] * (history - 8.0) + 1.75 * u)
    p = 1 / (1 + np.exp(-eta))
    cohort = pd.DataFrame(dict(zip(FEATURES, (history, paydown, savings, hours, util, cushion, inquiries, alerts))))
    cohort.insert(0, "applicant_id", [f"APP-{i:04d}" for i in range(1, n + 1)])
    cohort["loan_default"] = (streams[9] < p).astype(int)
    train, flagged = split_cohort(cohort)
    scales = train[FEATURES].std().to_dict()
    true_prices = prices()
    key = []
    for i, row in flagged.iterrows():
        actions = fixed_actions(row)
        key.append(dict(applicant_id=row.applicant_id, oracle_risk_factual=p[i],
                        oracle_risk_silence_alarm=p[i],
                        oracle_risk_budget_bundle=oracle_after(row, actions["budget_bundle"], p[i]),
                        oracle_true_cost_budget_bundle=true_prices.total_cost(row, actions["budget_bundle"], scales)))
    return cohort, pd.DataFrame(key)
