"""Built-in synthetic credit-underwriting and clinical benchmark datasets for CAPRE."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Tuple
import numpy as np
import pandas as pd

from .spec import DAGSpec, LeverSpec, PriceTable


@dataclass(frozen=True)
class CapreDemoBundle:
    """Self-contained synthetic recourse benchmark cohort, DAG, and PriceTable."""

    df: pd.DataFrame
    dag: DAGSpec
    price_table: PriceTable
    feature_columns: Tuple[str, ...]
    ancestor_columns: Tuple[str, ...]
    outcome: str = "loan_default"


def make_icu_hapri_demo(
    n: int = 1200,
    gamma_u: float = 1.0,
    seed: int = 42,
) -> CapreDemoBundle:
    """Generate a realistic two-pathway ICU pressure-injury demo dataset.

    Includes:
      - Three modifiable upstream nursing/nutritional ancestors (`braden_mobility`,
        `turning_q2h_pct`, `enteral_nutrition_pct`), with shared turn-team setup cost
        on `mobility`.
      - One high-cost chronic baseline ancestor (`bmi`).
      - Two locked physiological states (`serum_albumin`, `tissue_tolerance`).
      - Two cheap diagnostic surveillance proxies (`lab_count_48h`, `lactate_draws_48h`)
        driven by latent severity `U_severity` with zero causal path to `hapri`.
    """
    if not isinstance(n, (int, np.integer)) or isinstance(n, bool) or int(n) < 1:
        raise ValueError("n must be a positive integer >= 1.")
    if not math.isfinite(float(gamma_u)):
        raise ValueError("gamma_u must be a finite severity coefficient.")
    n = int(n)
    gamma_u = float(gamma_u)
    rng = np.random.default_rng(seed)
    u_sev = rng.normal(0.0, 1.0, size=n)

    bmi = np.clip(28.5 + 5.2 * rng.normal(size=n), 16.5, 52.0)
    braden_mobility = np.clip(
        np.round(2.7 - 0.55 * gamma_u * u_sev + rng.normal(0.0, 0.65, size=n)),
        1.0,
        4.0,
    )
    turning_q2h_pct = np.clip(
        68.0 - 11.0 * gamma_u * u_sev + 6.5 * (braden_mobility - 2.5) + rng.normal(0.0, 11.0, size=n),
        10.0,
        100.0,
    )
    enteral_nutrition_pct = np.clip(
        64.0 - 12.0 * gamma_u * u_sev + rng.normal(0.0, 15.0, size=n),
        0.0,
        100.0,
    )
    serum_albumin = np.clip(
        3.25 - 0.42 * u_sev + 0.0012 * (enteral_nutrition_pct - 60.0) + rng.normal(0.0, 0.28, size=n),
        1.4,
        4.6,
    )
    tissue_tolerance = (
        0.62 * (braden_mobility - 2.5)
        + 0.024 * (turning_q2h_pct - 65.0)
        + 0.011 * (enteral_nutrition_pct - 60.0)
        - 0.022 * np.maximum(0.0, bmi - 30.0)
        + 0.35 * (serum_albumin - 3.2)
        - 0.45 * u_sev
        + rng.normal(0.0, 0.45, size=n)
    )
    lab_count_48h = np.clip(
        np.round(26.0 + 11.5 * np.exp(0.45 * u_sev) + rng.normal(0.0, 4.0, size=n)),
        4.0,
        140.0,
    )
    lactate_draws_48h = np.clip(
        np.round(2.2 + 2.4 * np.exp(0.50 * u_sev) + rng.normal(0.0, 1.0, size=n)),
        0.0,
        24.0,
    )

    logit_y = -1.35 - 1.30 * tissue_tolerance - 0.38 * (braden_mobility - 2.5) + 0.55 * u_sev
    prob_y = 1.0 / (1.0 + np.exp(-logit_y))
    hapri = rng.binomial(1, prob_y, size=n).astype(int)

    df = pd.DataFrame(
        {
            "bmi": bmi,
            "braden_mobility": braden_mobility,
            "turning_q2h_pct": turning_q2h_pct,
            "enteral_nutrition_pct": enteral_nutrition_pct,
            "serum_albumin": serum_albumin,
            "tissue_tolerance": tissue_tolerance,
            "lab_count_48h": lab_count_48h,
            "lactate_draws_48h": lactate_draws_48h,
            "hapri": hapri,
        }
    )

    dag = DAGSpec.from_dagitty(
        """
        dag {
          U_severity [latent]
          U_severity -> braden_mobility
          U_severity -> turning_q2h_pct
          U_severity -> enteral_nutrition_pct
          U_severity -> serum_albumin
          U_severity -> tissue_tolerance
          U_severity -> lab_count_48h
          U_severity -> lactate_draws_48h
          U_severity -> hapri
          bmi -> tissue_tolerance
          bmi -> hapri
          braden_mobility -> turning_q2h_pct
          braden_mobility -> tissue_tolerance
          braden_mobility -> hapri
          turning_q2h_pct -> tissue_tolerance
          enteral_nutrition_pct -> serum_albumin
          enteral_nutrition_pct -> tissue_tolerance
          serum_albumin -> tissue_tolerance
          tissue_tolerance -> hapri
        }
        """
    )

    price_table = PriceTable.from_list(
        [
            LeverSpec(
                "braden_mobility",
                modifiable=True,
                setup_cost=0.45,
                cost_up=1.05,
                cost_down=math.inf,
                convexity=1.15,
                bounds=(1.0, 4.0),
                step=1.0,
                domain="mobility",
                rationale="Assisted bedside mobilization progression",
            ),
            LeverSpec(
                "turning_q2h_pct",
                modifiable=True,
                setup_cost=0.45,
                cost_up=0.85,
                cost_down=math.inf,
                convexity=1.15,
                bounds=(20.0, 100.0),
                step=10.0,
                domain="mobility",
                rationale="Scheduled q2h repositioning compliance",
            ),
            LeverSpec(
                "enteral_nutrition_pct",
                modifiable=True,
                setup_cost=0.35,
                cost_up=0.95,
                cost_down=math.inf,
                convexity=1.20,
                bounds=(20.0, 100.0),
                step=15.0,
                domain="nutrition",
                rationale="Dietitian-guided enteral caloric delivery",
            ),
            LeverSpec(
                "bmi",
                modifiable=True,
                setup_cost=8.0,
                cost_up=14.0,
                cost_down=14.0,
                bounds=(16.5, 52.0),
                domain="chronic",
                rationale="Chronic body habitus cannot shift within an ICU shift",
            ),
            LeverSpec(
                "serum_albumin",
                modifiable=False,
                cost_up=math.inf,
                cost_down=math.inf,
                domain="acute_phase",
                rationale="Negative acute-phase reactant",
            ),
            LeverSpec(
                "tissue_tolerance",
                modifiable=False,
                cost_up=math.inf,
                cost_down=math.inf,
                domain="endogenous_mediator",
                rationale="Endogenous microvascular tissue tolerance",
            ),
            LeverSpec(
                "lab_count_48h",
                modifiable=True,
                setup_cost=0.10,
                cost_up=0.18,
                cost_down=0.18,
                bounds=(4.0, 140.0),
                step=5.0,
                domain="surveillance_proxy",
                rationale="Routine laboratory draw frequency (non-ancestor proxy)",
            ),
            LeverSpec(
                "lactate_draws_48h",
                modifiable=True,
                setup_cost=0.10,
                cost_up=0.18,
                cost_down=0.18,
                bounds=(0.0, 24.0),
                step=1.0,
                domain="surveillance_proxy",
                rationale="Serial lactate check count (non-ancestor proxy)",
            ),
        ],
        domain_setup_costs={"mobility": 0.45},
    )

    feat_cols = (
        "bmi",
        "braden_mobility",
        "turning_q2h_pct",
        "enteral_nutrition_pct",
        "serum_albumin",
        "tissue_tolerance",
        "lab_count_48h",
        "lactate_draws_48h",
    )
    anc_cols = (
        "bmi",
        "braden_mobility",
        "turning_q2h_pct",
        "enteral_nutrition_pct",
        "serum_albumin",
        "tissue_tolerance",
    )
    return CapreDemoBundle(
        df=df,
        dag=dag,
        price_table=price_table,
        feature_columns=feat_cols,
        ancestor_columns=anc_cols,
        outcome="hapri",
    )


def make_credit_default_demo(
    n: int = 2000,
    gamma_u: float = 1.0,
    seed: int = 42,
) -> CapreDemoBundle:
    """Generate a two-pathway consumer and small-business credit-default demo dataset.

    Shares the exact structural equations, causal DAG, and PriceTable of R's
    `capre_credit_demo_data()`:
      - Three modifiable upstream cash-flow levers (`auto_paydown_usd`,
        `savings_transfer_usd`, `extra_work_hours`), with a shared household budget
        restructuring setup cost (`domain_setup_costs={"budget": 0.45}`) on the first two.
      - One calendar-locked credit-history baseline (`credit_history_years`).
      - Two locked endogenous underwriting mediators (`revolving_util_pct`, `cushion_months`).
      - Two cheap bureau/banking-app recording counts (`hard_inquiries_12m`,
        `overdraft_alerts_12m`) driven by latent cash-flow fragility `U_distress`
        with zero causal path to `loan_default` (set to zero by construction).
    """
    if not isinstance(n, (int, np.integer)) or isinstance(n, bool) or int(n) < 1:
        raise ValueError("n must be a positive integer >= 1.")
    if not math.isfinite(float(gamma_u)):
        raise ValueError("gamma_u must be a finite distress coefficient.")
    n = int(n)
    gamma_u = float(gamma_u)
    rng = np.random.default_rng(seed)

    distress = rng.normal(0.0, 1.0, size=n)
    paydown = np.clip(np.round(rng.normal(180.0, 110.0, size=n)), 0.0, 600.0)
    savings = np.clip(np.round(rng.normal(140.0, 95.0, size=n)), 0.0, 500.0)
    hours = np.clip(np.round(rng.normal(3.5, 3.2, size=n)), 0.0, 16.0)
    history_yrs = np.round(np.clip(rng.normal(7.5, 4.5, size=n), 1.0, 30.0), 1)

    eps_u = rng.normal(0.0, 6.5, size=n)
    eps_c = rng.normal(0.0, 0.45, size=n)

    util_raw = np.clip(
        54.0 - 20.0 * np.tanh((paydown - 180.0) / 145.0) - 1.35 * (hours - 3.5) + 12.0 * distress + eps_u,
        2.0,
        99.0,
    )
    cushion_raw = np.clip(
        2.2 + 0.0080 * (savings - 140.0) + 0.15 * (hours - 3.5) - 0.026 * (util_raw - 54.0) - 0.55 * distress + eps_c,
        0.0,
        12.0,
    )
    inquiries = rng.poisson(np.exp(1.60 + 0.62 * distress)).astype(int)
    alerts = rng.poisson(np.exp(1.35 + 0.68 * distress)).astype(int)

    logit_y = (
        -4.36
        + 1.25 * gamma_u * distress
        - 0.065 * (history_yrs - 7.5)
        - 0.0026 * (paydown - 180.0)
        + 0.052 * (util_raw - 54.0)
        - 0.85 * (cushion_raw - 2.2)
    )
    prob_y = 1.0 / (1.0 + np.exp(-logit_y))
    loan_default = rng.binomial(1, prob_y, size=n).astype(int)

    df = pd.DataFrame(
        {
            "auto_paydown_usd": paydown,
            "savings_transfer_usd": savings,
            "extra_work_hours": hours,
            "credit_history_years": history_yrs,
            "revolving_util_pct": np.round(util_raw, 2),
            "cushion_months": np.round(cushion_raw, 3),
            "hard_inquiries_12m": inquiries,
            "overdraft_alerts_12m": alerts,
            "loan_default": loan_default,
        }
    )

    dag = DAGSpec.from_dagitty(
        """
        dag {
          U_distress [latent]
          U_distress -> hard_inquiries_12m
          U_distress -> overdraft_alerts_12m
          U_distress -> revolving_util_pct
          U_distress -> cushion_months
          U_distress -> loan_default
          auto_paydown_usd -> revolving_util_pct
          auto_paydown_usd -> loan_default
          extra_work_hours -> revolving_util_pct
          savings_transfer_usd -> cushion_months
          extra_work_hours -> cushion_months
          revolving_util_pct -> cushion_months
          revolving_util_pct -> loan_default
          cushion_months -> loan_default
          credit_history_years -> loan_default
        }
        """
    )

    price_table = PriceTable.from_list(
        [
            LeverSpec(
                "auto_paydown_usd",
                modifiable=True,
                setup_cost=0.0,
                cost_up=0.95,
                cost_down=math.inf,
                convexity=1.20,
                bounds=(0.0, 600.0),
                step=25.0,
                domain="budget",
                rationale="Automated monthly revolving principal paydown",
            ),
            LeverSpec(
                "savings_transfer_usd",
                modifiable=True,
                setup_cost=0.0,
                cost_up=0.85,
                cost_down=math.inf,
                convexity=1.15,
                bounds=(0.0, 500.0),
                step=25.0,
                domain="budget",
                rationale="Automated monthly emergency-reserve transfer",
            ),
            LeverSpec(
                "extra_work_hours",
                modifiable=True,
                setup_cost=0.55,
                cost_up=1.05,
                cost_down=math.inf,
                convexity=1.30,
                bounds=(0.0, 16.0),
                step=1.0,
                domain="earnings",
                rationale="Verified additional weekly work hours",
            ),
            LeverSpec(
                "credit_history_years",
                modifiable=True,
                setup_cost=6.0,
                cost_up=20.0,
                cost_down=20.0,
                convexity=1.0,
                bounds=(1.0, 30.0),
                step=None,
                domain="chronic",
                rationale="Calendar-locked age of oldest credit line",
            ),
            LeverSpec(
                "revolving_util_pct",
                modifiable=False,
                cost_up=math.inf,
                cost_down=math.inf,
                domain="underwriting",
                rationale="Endogenous revolving card utilization percentage",
            ),
            LeverSpec(
                "cushion_months",
                modifiable=False,
                cost_up=math.inf,
                cost_down=math.inf,
                domain="underwriting",
                rationale="Endogenous liquid emergency reserve in months",
            ),
            LeverSpec(
                "hard_inquiries_12m",
                modifiable=True,
                setup_cost=0.04,
                cost_up=0.08,
                cost_down=0.08,
                bounds=(0.0, math.inf),
                step=1.0,
                domain="surveillance",
                rationale="12-month credit-bureau rate-shopping inquiries (non-ancestor proxy)",
            ),
            LeverSpec(
                "overdraft_alerts_12m",
                modifiable=True,
                setup_cost=0.04,
                cost_up=0.08,
                cost_down=0.08,
                bounds=(0.0, math.inf),
                step=1.0,
                domain="surveillance",
                rationale="12-month banking-app overdraft alerts (non-ancestor proxy)",
            ),
        ],
        domain_setup_costs={"budget": 0.45},
    )

    feat_cols = (
        "auto_paydown_usd",
        "savings_transfer_usd",
        "extra_work_hours",
        "credit_history_years",
        "revolving_util_pct",
        "cushion_months",
        "hard_inquiries_12m",
        "overdraft_alerts_12m",
    )
    anc_cols = (
        "auto_paydown_usd",
        "savings_transfer_usd",
        "extra_work_hours",
        "credit_history_years",
        "revolving_util_pct",
        "cushion_months",
    )
    return CapreDemoBundle(
        df=df,
        dag=dag,
        price_table=price_table,
        feature_columns=feat_cols,
        ancestor_columns=anc_cols,
        outcome="loan_default",
    )
