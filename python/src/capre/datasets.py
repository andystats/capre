"""Built-in synthetic clinical benchmark datasets for CAPRE examples and vignettes."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Tuple
import numpy as np
import pandas as pd

from .spec import DAGSpec, LeverSpec, PriceTable


@dataclass(frozen=True)
class CapreDemoBundle:
    """Self-contained two-pathway ICU pressure-injury demo cohort, DAG, and PriceTable."""

    df: pd.DataFrame
    dag: DAGSpec
    price_table: PriceTable
    feature_columns: Tuple[str, ...]
    ancestor_columns: Tuple[str, ...]
    outcome: str = "hapri"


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
