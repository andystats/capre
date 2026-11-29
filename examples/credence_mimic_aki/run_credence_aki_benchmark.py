"""Credence + MIMIC-IV v3.1 Semi-Synthetic Benchmark: 48h ICU Acute Kidney Injury (AKI).

Adapts the Credence framework (Parikh, Varjao, Xu, & Tchetgen Tchetgen, ICML 2022)
to evaluate CAPRE in a second critical-care clinical domain beyond pressure injuries:
  1. REALISM (In-Memory MIMIC-IV v3.1 0-48h Renal & Hemodynamic Covariates):
     Streams strictly 0-48h ICU covariates (`age`, `bmi`, `vasopressor_48h`,
     `lactate_max_48h`, `nephrotoxin_orders_48h`, `crystalloid_l_48h`, `map_mean_48h`,
     `urine_out_l_48h`, `creatinine_max_48h`, `creatinine_draws_48h`, `lab_draws_48h`)
     in memory from BigQuery without touching any real clinical outcome or writing
     any patient-level record to disk. Fits `CredenceTabularVAE` on 70% of stays and
     audits generative fidelity against the 30% holdout via SMD, KS, and 5-fold
     real-vs.-synthetic discriminator AUROC.
  2. CAUSAL TRUTH (Seeded Renal-Hemodynamic Structural Causal Model):
     On Credence-sampled realistic ICU cohorts, seeds known structural equations for
     coupled mediators (`urine_out_l_48h`, `creatinine_max_48h`) and post-48h Stage 2/3
     AKI (`aki_stage2_3`), while `creatinine_draws_48h` and `lab_draws_48h` reflect
     acuity-driven surveillance with exact zero causal effect (`beta_D = 0`).
  3. DIFFICULTY TRUTH (Seeded Clinician Disutility + Subjective Elicitation Noise):
     Seeds ground-truth effort parameters `C_true` across pharmacist nephrotoxin
     stewardship (`nephrotoxin_orders_48h` down), balanced crystalloid resuscitation
     (`crystalloid_l_48h`), and MAP perfusion titration (`map_mean_48h`), and tests
     five regimes including `capre_noisy_prices` (+/-35% multiplicative subjective
     rating noise around `C_true`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score, roc_curve

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(REPO_ROOT / "python" / "src"))

from capre import (  # noqa: E402
    CapreExplainer,
    CredenceTabularVAE,
    DAGSpec,
    LeverSpec,
    PriceTable,
    credence_realism_diagnostics,
)

BILLING_PROJECT = os.environ.get("BQ_BILLING_PROJECT", "your-gcp-project")
SIBLING_ROOT = REPO_ROOT.parent
NAVIGATOR_KIT_BRIDGE = Path(
    os.environ.get(
        "NAVIGATOR_BQ_BRIDGE_R",
        str(SIBLING_ROOT / "mimic-navigator-kit" / "R" / "navigator_bq_bridge.R"),
    )
)

UPSTREAM_COLS = [
    "age",
    "bmi",
    "vasopressor_48h",
    "lactate_max_48h",
    "nephrotoxin_orders_48h",
    "crystalloid_l_48h",
    "map_mean_48h",
    "creatinine_draws_48h",
    "lab_draws_48h",
]
MEDIATOR_COLS = ["urine_out_l_48h", "creatinine_max_48h"]
ALL_FEATURES = [
    "age",
    "bmi",
    "vasopressor_48h",
    "lactate_max_48h",
    "nephrotoxin_orders_48h",
    "crystalloid_l_48h",
    "map_mean_48h",
    "urine_out_l_48h",
    "creatinine_max_48h",
    "creatinine_draws_48h",
    "lab_draws_48h",
]
ANC_FEATURES = [
    "age",
    "bmi",
    "vasopressor_48h",
    "lactate_max_48h",
    "nephrotoxin_orders_48h",
    "crystalloid_l_48h",
    "map_mean_48h",
    "urine_out_l_48h",
    "creatinine_max_48h",
]


def sigmoid(z: np.ndarray | float) -> np.ndarray | float:
    return 1.0 / (1.0 + np.exp(-z))


def fetch_mimic_renal_48h_covariates_in_memory() -> pd.DataFrame:
    """Stream strictly 0-48h adult ICU renal & hemodynamic covariates in memory (no outcome)."""
    sql = f"""
    WITH base_stays AS (
      SELECT
        subject_id,
        hadm_id,
        age,
        bmi,
        max_lactate_48h AS lactate_max_48h
      FROM `{BILLING_PROJECT}.haprI_repro.icu_analytic_v4`
      WHERE meets_ajcc_criteria = 1
      QUALIFY ROW_NUMBER() OVER (PARTITION BY subject_id ORDER BY icu_admission_rank DESC, hadm_id ASC) = 1
    ),
    p48 AS (
      SELECT
        hadm_id,
        stay_id,
        SUM(COALESCE(crystalloid_ml, 0)) / 1000.0 AS crystalloid_l_48h,
        SUM(COALESCE(fluid_out_ml, 0)) / 1000.0 AS urine_out_l_48h,
        AVG(map_mean) AS map_mean_48h,
        MAX(vaso_any) AS vasopressor_48h,
        SUM(COALESCE(lab_n_day, 0)) AS lab_draws_48h
      FROM `{BILLING_PROJECT}.haprI_repro.albumin_lg_person_day`
      WHERE day_number IN (1, 2)
      GROUP BY hadm_id, stay_id
      QUALIFY ROW_NUMBER() OVER (PARTITION BY hadm_id ORDER BY stay_id ASC) = 1
    ),
    icu_win AS (
      SELECT stay_id, hadm_id, intime, TIMESTAMP_ADD(intime, INTERVAL 48 HOUR) AS t48
      FROM `physionet-data.mimiciv_3_1_icu.icustays`
    ),
    cr48 AS (
      SELECT
        w.stay_id,
        MAX(le.valuenum) AS creatinine_max_48h,
        COUNT(le.valuenum) AS creatinine_draws_48h
      FROM icu_win w
      JOIN `physionet-data.mimiciv_3_1_hosp.labevents` le
        ON le.hadm_id = w.hadm_id
       AND le.itemid = 50912
       AND le.valuenum IS NOT NULL
       AND le.valuenum BETWEEN 0.2 AND 15.0
       AND le.charttime >= w.intime
       AND le.charttime <= w.t48
      GROUP BY w.stay_id
    ),
    neph48 AS (
      SELECT
        w.stay_id,
        LEAST(COUNT(*), 12) AS nephrotoxin_orders_48h
      FROM icu_win w
      JOIN `physionet-data.mimiciv_3_1_hosp.prescriptions` pr
        ON pr.hadm_id = w.hadm_id
       AND pr.starttime >= w.intime
       AND pr.starttime <= w.t48
       AND REGEXP_CONTAINS(
             LOWER(pr.drug),
             r'(vancomycin|gentamicin|tobramycin|amikacin|ketorolac|ibuprofen|naproxen|piperacillin|amphotericin|tacrolimus)'
           )
      GROUP BY w.stay_id
    )
    SELECT
      b.age,
      b.bmi,
      CAST(COALESCE(p.vasopressor_48h, 0) AS FLOAT64) AS vasopressor_48h,
      b.lactate_max_48h,
      CAST(COALESCE(n.nephrotoxin_orders_48h, 0) AS FLOAT64) AS nephrotoxin_orders_48h,
      LEAST(COALESCE(p.crystalloid_l_48h, 0.0), 18.0) AS crystalloid_l_48h,
      p.map_mean_48h,
      LEAST(COALESCE(p.urine_out_l_48h, 0.0), 14.0) AS urine_out_l_48h,
      c.creatinine_max_48h,
      CAST(COALESCE(c.creatinine_draws_48h, 0) AS FLOAT64) AS creatinine_draws_48h,
      CAST(LEAST(COALESCE(p.lab_draws_48h, 0), 250) AS FLOAT64) AS lab_draws_48h
    FROM base_stays b
    JOIN p48 p ON p.hadm_id = b.hadm_id
    LEFT JOIN cr48 c ON c.stay_id = p.stay_id
    LEFT JOIN neph48 n ON n.stay_id = p.stay_id
    ORDER BY b.hadm_id ASC
    """

    try:
        from google.cloud import bigquery  # type: ignore

        client = bigquery.Client(project=BILLING_PROJECT)
        return client.query(sql).to_dataframe()
    except ImportError:
        pass

    r_expr = "\n".join(
        [
            f"suppressPackageStartupMessages(source('{NAVIGATOR_KIT_BRIDGE.as_posix()}'))",
            f"sql <- {json.dumps(sql)}",
            f"df <- bq_fetch_frame('{BILLING_PROJECT}', sql)",
            "cat('__CSV_BEGIN__\\n')",
            "cat(readr::format_csv(df, na = ''))",
        ]
    )
    proc = subprocess.run(
        ["Rscript", "--vanilla", "-"],
        input=r_expr,
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Rscript BigQuery fetch failed (rc={proc.returncode}):\n{proc.stderr}")
    csv_text = proc.stdout.split("__CSV_BEGIN__\n", 1)[1]
    return pd.read_csv(io.StringIO(csv_text), low_memory=False)


def seed_aki_scm_on_credence_draws(
    synth_base: pd.DataFrame, seed: int = 20261128
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray, np.ndarray]:
    """Seed exact renal-hemodynamic structural equations on Credence-decoded ICU stays.

    Preserves empirical distributions of baseline/regimen covariates while generating
    coupled mediators (`urine_out_l_48h`, `creatinine_max_48h`), surveillance counts,
    and Stage 2/3 AKI (`aki_stage2_3`) from known unit-level exogenous disturbances.
    """
    rng = np.random.default_rng(seed)
    n = len(synth_base)
    out = synth_base.copy().reset_index(drop=True)

    out["age"] = np.clip(out["age"].to_numpy(dtype=float), 18.0, 91.0)
    out["bmi"] = np.clip(out["bmi"].to_numpy(dtype=float), 16.0, 55.0)
    out["vasopressor_48h"] = np.round(np.clip(out["vasopressor_48h"].to_numpy(dtype=float), 0.0, 1.0))
    out["lactate_max_48h"] = np.clip(out["lactate_max_48h"].to_numpy(dtype=float), 0.5, 16.0)
    out["nephrotoxin_orders_48h"] = np.round(np.clip(out["nephrotoxin_orders_48h"].to_numpy(dtype=float), 0.0, 10.0))
    out["crystalloid_l_48h"] = np.round(np.clip(out["crystalloid_l_48h"].to_numpy(dtype=float), 0.0, 14.0), 2)
    out["map_mean_48h"] = np.round(np.clip(out["map_mean_48h"].to_numpy(dtype=float), 52.0, 105.0), 1)

    # Latent septic/hemodynamic shock factor anchored to Credence-correlated shock covariates
    lac_z = (out["lactate_max_48h"].to_numpy() - 2.1) / 1.6
    vas_z = out["vasopressor_48h"].to_numpy() - 0.35
    map_z = (72.0 - out["map_mean_48h"].to_numpy()) / 9.0
    u_shock = 0.45 * lac_z + 0.55 * vas_z + 0.35 * map_z + rng.normal(0.0, 0.65, size=n)

    eps_uop = rng.normal(0.0, 0.75, size=n)
    eps_cr = rng.normal(0.0, 0.25, size=n)

    # Coupled physiological mediators: renal output & serum creatinine
    uop = np.clip(
        3.8
        + 0.075 * (out["map_mean_48h"].to_numpy() - 70.0)
        + 0.24 * np.minimum(out["crystalloid_l_48h"].to_numpy(), 6.0)
        - 0.28 * out["nephrotoxin_orders_48h"].to_numpy()
        - 0.015 * (out["age"].to_numpy() - 65.0)
        - 0.75 * u_shock
        + eps_uop,
        0.2,
        12.0,
    )
    cr = np.clip(
        1.15
        + 0.18 * out["nephrotoxin_orders_48h"].to_numpy()
        - 0.16 * (uop - 3.6)
        - 0.018 * (out["map_mean_48h"].to_numpy() - 70.0)
        + 0.008 * (out["age"].to_numpy() - 65.0)
        + 0.42 * u_shock
        + eps_cr,
        0.4,
        9.5,
    )
    out["urine_out_l_48h"] = np.round(uop, 2)
    out["creatinine_max_48h"] = np.round(cr, 2)

    # Surveillance counts combine Credence baseline ordering intensity + shock/creatinine re-checks (beta_D = 0!)
    out["creatinine_draws_48h"] = np.clip(
        np.round(
            0.55 * out["creatinine_draws_48h"].to_numpy()
            + 2.2 * np.maximum(0.0, u_shock + 0.3)
            + 1.3 * np.maximum(0.0, cr - 1.2)
            + rng.normal(0.0, 0.7, size=n)
        ),
        1.0,
        18.0,
    )
    out["lab_draws_48h"] = np.clip(
        np.round(
            0.65 * out["lab_draws_48h"].to_numpy()
            + 16.0 * np.maximum(0.0, u_shock + 0.3)
            + 6.0 * np.maximum(0.0, cr - 1.2)
            + rng.normal(0.0, 4.0, size=n)
        ),
        4.0,
        240.0,
    )

    logit_aki = (
        -1.55
        + 0.85 * u_shock
        + 0.016 * (out["age"].to_numpy() - 65.0)
        + 0.028 * (out["bmi"].to_numpy() - 28.0)
        + 0.32 * out["nephrotoxin_orders_48h"].to_numpy()
        - 0.042 * (out["map_mean_48h"].to_numpy() - 70.0)
        - 0.16 * np.minimum(out["crystalloid_l_48h"].to_numpy(), 6.0)
        - 0.42 * (uop - 3.6)
        + 0.78 * (cr - 1.2)
    )
    out["aki_stage2_3"] = rng.binomial(1, sigmoid(logit_aki))
    return out, u_shock, eps_uop, eps_cr


def oracle_aki_risk(
    factual_row: pd.Series,
    u_shock_i: float,
    eps_uop_i: float,
    eps_cr_i: float,
    actions: dict[str, float],
) -> float:
    """Exact unit-level P(AKI^{do(X_S = x'_S)} = 1 | x, u) under the seeded AKI SCM."""
    age = float(actions.get("age", factual_row["age"]))
    bmi = float(actions.get("bmi", factual_row["bmi"]))
    neph = float(actions.get("nephrotoxin_orders_48h", factual_row["nephrotoxin_orders_48h"]))
    cryst = float(actions.get("crystalloid_l_48h", factual_row["crystalloid_l_48h"]))
    map_v = float(actions.get("map_mean_48h", factual_row["map_mean_48h"]))

    uop = float(
        actions.get(
            "urine_out_l_48h",
            np.clip(
                3.8
                + 0.075 * (map_v - 70.0)
                + 0.24 * min(cryst, 6.0)
                - 0.28 * neph
                - 0.015 * (age - 65.0)
                - 0.75 * u_shock_i
                + eps_uop_i,
                0.2,
                12.0,
            ),
        )
    )
    cr = float(
        actions.get(
            "creatinine_max_48h",
            np.clip(
                1.15
                + 0.18 * neph
                - 0.16 * (uop - 3.6)
                - 0.018 * (map_v - 70.0)
                + 0.008 * (age - 65.0)
                + 0.42 * u_shock_i
                + eps_cr_i,
                0.4,
                9.5,
            ),
        )
    )
    logit_aki = (
        -1.55
        + 0.85 * u_shock_i
        + 0.016 * (age - 65.0)
        + 0.028 * (bmi - 28.0)
        + 0.32 * neph
        - 0.042 * (map_v - 70.0)
        - 0.16 * min(cryst, 6.0)
        - 0.42 * (uop - 3.6)
        + 0.78 * (cr - 1.2)
    )
    return float(sigmoid(logit_aki))


def build_aki_dag_and_seeded_prices() -> tuple[DAGSpec, PriceTable]:
    dag = DAGSpec.from_dagitty("""
    dag {
      U_shock [latent]
      age -> urine_out_l_48h
      age -> creatinine_max_48h
      age -> aki_stage2_3
      bmi -> aki_stage2_3

      U_shock -> vasopressor_48h
      U_shock -> lactate_max_48h
      U_shock -> map_mean_48h
      U_shock -> crystalloid_l_48h
      U_shock -> nephrotoxin_orders_48h
      U_shock -> urine_out_l_48h
      U_shock -> creatinine_max_48h
      U_shock -> creatinine_draws_48h
      U_shock -> lab_draws_48h
      U_shock -> aki_stage2_3

      vasopressor_48h -> map_mean_48h
      vasopressor_48h -> aki_stage2_3
      lactate_max_48h -> aki_stage2_3

      nephrotoxin_orders_48h -> urine_out_l_48h
      nephrotoxin_orders_48h -> creatinine_max_48h
      nephrotoxin_orders_48h -> aki_stage2_3

      crystalloid_l_48h -> urine_out_l_48h
      crystalloid_l_48h -> aki_stage2_3

      map_mean_48h -> urine_out_l_48h
      map_mean_48h -> creatinine_max_48h
      map_mean_48h -> aki_stage2_3

      urine_out_l_48h -> creatinine_max_48h
      urine_out_l_48h -> aki_stage2_3
      creatinine_max_48h -> aki_stage2_3
      creatinine_max_48h -> creatinine_draws_48h
      creatinine_max_48h -> lab_draws_48h
    }
    """)

    true_prices = PriceTable.from_list(
        [
            LeverSpec(
                "nephrotoxin_orders_48h",
                modifiable=True,
                setup_cost=0.25,
                cost_up=math.inf,
                cost_down=0.75,
                convexity=1.15,
                bounds=(0.0, 10.0),
                step=1.0,
                domain="pharmacy_stewardship",
                rationale="Pharmacist substitution/de-escalation of nephrotoxic orders",
            ),
            LeverSpec(
                "crystalloid_l_48h",
                modifiable=True,
                setup_cost=0.40,
                cost_up=1.05,
                cost_down=math.inf,
                convexity=1.40,
                bounds=(0.0, 8.0),
                step=0.5,
                domain="hemodynamic_resus",
                rationale="Targeted balanced crystalloid bolus (convex overload disutility)",
            ),
            LeverSpec(
                "map_mean_48h",
                modifiable=True,
                setup_cost=0.45,
                cost_up=1.35,
                cost_down=math.inf,
                convexity=1.30,
                bounds=(55.0, 85.0),
                step=3.0,
                domain="hemodynamic_resus",
                rationale="Hemodynamic perfusion target titration (55..85 mmHg)",
            ),
            LeverSpec("age", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="immutable"),
            LeverSpec("bmi", modifiable=True, setup_cost=8.0, cost_up=15.0, cost_down=15.0, bounds=(16.0, 55.0), domain="chronic"),
            LeverSpec("vasopressor_48h", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="life_support"),
            LeverSpec("lactate_max_48h", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="endogenous_shock"),
            LeverSpec("urine_out_l_48h", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="endogenous_mediator"),
            LeverSpec("creatinine_max_48h", modifiable=False, cost_up=math.inf, cost_down=math.inf, domain="endogenous_mediator"),
            LeverSpec("creatinine_draws_48h", modifiable=True, setup_cost=0.10, cost_up=0.18, cost_down=0.18, bounds=(1.0, 18.0), step=1.0, domain="surveillance_proxy"),
            LeverSpec("lab_draws_48h", modifiable=True, setup_cost=0.10, cost_up=0.18, cost_down=0.18, bounds=(4.0, 240.0), step=4.0, domain="surveillance_proxy"),
        ],
        domain_setup_costs={"hemodynamic_resus": 0.45},
    )
    return dag, true_prices


def perturb_price_table(true_pt: PriceTable, rel_sd: float = 0.35, seed: int = 99) -> PriceTable:
    """Simulate subjective clinician price-elicitation noise around seeded difficulty truth."""
    rng = np.random.default_rng(seed)
    noisy_specs = []
    for feat, sp in true_pt.levers.items():
        if not sp.modifiable:
            noisy_specs.append(sp)
            continue
        m_setup = float(np.exp(rng.normal(0.0, rel_sd)))
        m_up = float(np.exp(rng.normal(0.0, rel_sd)))
        m_dn = float(np.exp(rng.normal(0.0, rel_sd)))
        m_cv = float(np.clip(sp.convexity * np.exp(rng.normal(0.0, 0.12)), 1.0, 2.2))
        noisy_specs.append(
            LeverSpec(
                feature=sp.feature,
                modifiable=True,
                setup_cost=round(sp.setup_cost * m_setup, 4),
                cost_up=math.inf if math.isinf(sp.cost_up) else round(sp.cost_up * m_up, 4),
                cost_down=math.inf if math.isinf(sp.cost_down) else round(sp.cost_down * m_dn, 4),
                convexity=round(m_cv, 4),
                bounds=sp.bounds,
                step=sp.step,
                domain=sp.domain,
                rationale=sp.rationale,
            )
        )
    noisy_dom = {
        d: round(v * float(np.exp(rng.normal(0.0, rel_sd))), 4)
        for d, v in true_pt.domain_setup_costs.items()
    }
    return PriceTable.from_list(noisy_specs, domain_setup_costs=noisy_dom)


def main() -> None:
    print("[credence-aki] Streaming 0-48h MIMIC-IV v3.1 renal & hemodynamic covariates in memory...", flush=True)
    real_covs = fetch_mimic_renal_48h_covariates_in_memory()
    n_real = len(real_covs)
    rng_split = np.random.default_rng(20261128)
    perm = rng_split.permutation(n_real)
    n_vae_tr = int(0.70 * n_real)
    real_vae_tr = real_covs.iloc[perm[:n_vae_tr]].reset_index(drop=True)
    real_vae_ho = real_covs.iloc[perm[n_vae_tr:]].reset_index(drop=True)

    print(f"[credence-aki] Fitting CredenceTabularVAE on {len(real_vae_tr):,} stays (holdout={len(real_vae_ho):,})...", flush=True)
    vae = CredenceTabularVAE(
        latent_dim=10, hidden_dim=64, beta=0.35, lr=2e-3, epochs=80, batch_size=256, seed=20261128
    ).fit(
        real_vae_tr,
        binary_cols=["vasopressor_48h"],
        integer_cols=["nephrotoxin_orders_48h", "creatinine_draws_48h", "lab_draws_48h"],
    )

    synth_raw = vae.sample(5000, seed=20261129)
    realism = credence_realism_diagnostics(real_vae_ho, synth_raw, seed=20261128)
    print(
        f"[credence-aki] Credence realism vs MIMIC holdout: median_SMD={realism['median_smd']:.4f}, "
        f"max_SMD={realism['max_smd']:.4f}, median_KS={realism['median_ks']:.4f}, "
        f"discriminator_AUC={realism['discriminator_5fold_auc']:.4f}",
        flush=True,
    )

    # Free real_covs before downstream evaluation (strict privacy boundary)
    del real_covs, real_vae_tr, real_vae_ho

    aki_df, u_shock, eps_uop, eps_cr = seed_aki_scm_on_credence_draws(synth_raw, seed=20261130)
    train_df = aki_df.iloc[:3500].reset_index(drop=True)
    test_df = aki_df.iloc[3500:].reset_index(drop=True)
    u_test = u_shock[3500:]
    eu_test = eps_uop[3500:]
    ec_test = eps_cr[3500:]

    rf_all = RandomForestClassifier(
        n_estimators=250, min_samples_leaf=8, oob_score=True, n_jobs=-1, random_state=20261130
    ).fit(train_df[ALL_FEATURES], train_df["aki_stage2_3"])
    rf_anc = RandomForestClassifier(
        n_estimators=250, min_samples_leaf=8, oob_score=True, n_jobs=-1, random_state=20261130
    ).fit(train_df[ANC_FEATURES], train_df["aki_stage2_3"])

    oob_all = rf_all.oob_decision_function_[:, 1]
    fpr, tpr, thr = roc_curve(train_df["aki_stage2_3"], oob_all)
    tau_all = float(thr[np.argmax(tpr - fpr)])

    oob_anc = rf_anc.oob_decision_function_[:, 1]
    fpr_a, tpr_a, thr_a = roc_curve(train_df["aki_stage2_3"], oob_anc)
    tau_anc = float(thr_a[np.argmax(tpr_a - fpr_a)])
    tau_eval = round(0.5 * (tau_all + tau_anc), 4)

    rf_all.n_jobs = 1
    rf_anc.n_jobs = 1

    p_test_all = rf_all.predict_proba(test_df[ALL_FEATURES])[:, 1]
    p_test_anc = rf_anc.predict_proba(test_df[ANC_FEATURES])[:, 1]
    auc_all = float(roc_auc_score(test_df["aki_stage2_3"], p_test_all))
    auc_anc = float(roc_auc_score(test_df["aki_stage2_3"], p_test_anc))

    true_pre = np.array([
        oracle_aki_risk(test_df.iloc[i], float(u_test[i]), float(eu_test[i]), float(ec_test[i]), {})
        for i in range(len(test_df))
    ])
    flagged_idx = np.flatnonzero(
        (p_test_all >= tau_eval + 0.06)
        & (p_test_anc >= tau_eval + 0.06)
        & (true_pre >= tau_eval + 0.06)
    )[:80]

    dag, true_prices = build_aki_dag_and_seeded_prices()
    noisy_prices = perturb_price_table(true_prices, rel_sd=0.35, seed=20261201)

    expl_true = CapreExplainer(
        predict_proba_fn=lambda X: rf_all.predict_proba(X[ALL_FEATURES])[:, 1],
        causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[ANC_FEATURES])[:, 1],
        train_df=train_df,
        feature_columns=ALL_FEATURES,
        outcome="aki_stage2_3",
        price_table=true_prices,
        dag=dag,
    )
    expl_noisy = CapreExplainer(
        predict_proba_fn=lambda X: rf_all.predict_proba(X[ALL_FEATURES])[:, 1],
        causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[ANC_FEATURES])[:, 1],
        train_df=train_df,
        feature_columns=ALL_FEATURES,
        outcome="aki_stage2_3",
        price_table=noisy_prices,
        dag=dag,
    )

    stds = {c: float(train_df[c].std(ddof=1)) for c in ALL_FEATURES}
    budget = 4.5
    arms = [
        ("flat_unpriced", expl_true, "flat_unpriced"),
        ("flat_priced", expl_true, "flat_priced"),
        ("flat_locked_priced", expl_true, "flat_locked_priced"),
        ("capre_exact_prices", expl_true, "causal_priced"),
        ("capre_noisy_prices", expl_noisy, "causal_priced"),
    ]

    summary_by_arm = {}
    for arm_name, expl_obj, mode_str in arms:
        n_flipped = 0
        n_oracle = 0
        n_true_budget_valid = 0
        n_proxy = 0
        n_mediator_override = 0
        oracle_drops_all: list[float] = []
        true_costs_finite: list[float] = []
        lever_counts: dict[str, int] = {f: 0 for f in ALL_FEATURES}

        for idx in flagged_idx:
            q = test_df.iloc[idx]
            t_before = float(true_pre[idx])
            res = expl_obj.explain(
                q, threshold=tau_eval, budget=budget, mode=mode_str, total_cfs=3, max_bundle_size=2, seed=20261130
            )
            if not res.options:
                oracle_drops_all.append(0.0)
                continue

            top = res.options[0]
            acts = top.actions
            n_flipped += 1
            for f in acts:
                lever_counts[f] += 1
            if "creatinine_draws_48h" in acts or "lab_draws_48h" in acts:
                n_proxy += 1
            if any(m in acts for m in ("urine_out_l_48h", "creatinine_max_48h", "vasopressor_48h", "lactate_max_48h")):
                n_mediator_override += 1

            t_after = oracle_aki_risk(q, float(u_test[idx]), float(eu_test[idx]), float(ec_test[idx]), acts)
            oracle_drops_all.append(t_before - t_after)

            # Evaluate against TRUE seeded disutility C_true (even when planner used noisy elicited prices!)
            c_true = true_prices.total_cost({f: float(q[f]) for f in ALL_FEATURES}, acts, scale_by=stds)
            if math.isfinite(c_true):
                true_costs_finite.append(c_true)
            if t_after <= tau_eval:
                n_oracle += 1
                if c_true <= budget + 1e-6:
                    n_true_budget_valid += 1

        nq = len(flagged_idx)
        summary_by_arm[arm_name] = {
            "n_queries": int(nq),
            "n_flipped": int(n_flipped),
            "model_flip_rate": round(n_flipped / nq, 4),
            "oracle_causal_recourse_rate": round(n_oracle / nq, 4),
            "oracle_and_true_budget_valid_rate": round(n_true_budget_valid / nq, 4),
            "proxy_shortcut_share_among_flips": round(n_proxy / max(1, n_flipped), 4),
            "locked_state_override_share_among_flips": round(n_mediator_override / max(1, n_flipped), 4),
            "mean_oracle_risk_drop_unconditional": round(float(np.mean(oracle_drops_all)), 4),
            "median_true_seeded_cost_finite": (
                round(float(np.median(true_costs_finite)), 4) if true_costs_finite else None
            ),
            "top_option_lever_counts": {k: v for k, v in lever_counts.items() if v > 0},
        }

    payload = {
        "benchmark": "credence_mimic_iv_48h_aki_semisynthetic",
        "build_timestamp_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "privacy_invariant": "MIMIC-IV covariates streamed strictly in memory for VAE realism training; zero real patient rows saved.",
        "n_mimic_source_stays": int(n_real),
        "credence_realism_diagnostics": realism,
        "seeded_aki_cohort": {
            "n_synthetic": int(len(aki_df)),
            "aki_prevalence": round(float(aki_df["aki_stage2_3"].mean()), 4),
            "test_auc_all_11_features": round(auc_all, 4),
            "test_auc_9_causal_ancestors": round(auc_anc, 4),
            "oob_youden_tau": tau_eval,
            "budget": budget,
            "n_queries": int(len(flagged_idx)),
        },
        "arms": summary_by_arm,
    }

    out_dir = HERE / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "credence_aki_summary.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[credence-aki] Saved summary to {out_file}", flush=True)
    for k, v in summary_by_arm.items():
        print(
            f"  {k:22s}: flip={v['model_flip_rate']:.3f}, oracle={v['oracle_causal_recourse_rate']:.3f}, "
            f"oracle_within_true_B={v['oracle_and_true_budget_valid_rate']:.3f}, proxy={v['proxy_shortcut_share_among_flips']:.3f}, "
            f"drop={100*v['mean_oracle_risk_drop_unconditional']:.1f}pp",
            flush=True,
        )


if __name__ == "__main__":
    main()
