"""Integration helpers connecting `capre` to Causal Navigator DAGs and the
MIMIC-IV `haprI_repro` landmark feature schema.

Row-level clinical records never enter committed summaries: `build_safe_recourse_summary`
enforces small-cell suppression (`min_cell = 11` distinct patient IDs when `patient_ids`
are supplied, or `min_cell = 11` distinct query records otherwise, alongside
complementary-cell suppression `n_denom - count < min_cell`) and checks that
no top-level array has length >= `n_queries` when `n_queries >= min_cell`.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import urllib.request
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import pandas as pd

from .spec import DAGSpec, LeverSpec, PriceTable, RecourseResult

DEFAULT_NAVIGATOR_MCP_URL = "https://api.tao-rwd.com/api/copilot/mcp"

AJCC_DEMO = ["age", "gender"]
AJCC_LABS_48H = [
    "max_lactate_48h",
    "max_wbc_48h",
    "min_hemoglobin_48h",
    "min_albumin_48h",
    "min_pao2_48h",
    "min_pH_48h",
    "max_pCO2_48h",
    "min_hba1c_48h",
]
AJCC_INTENSITY = ["rx_count_48h", "lab_count_48h", "vasopressors"]
AJCC_VITALS_48H = [
    "min_systolic_48h",
    "min_diastolic_48h",
    "min_mean_bp_48h",
    "max_HR_48h",
    "min_HR_48h",
    "max_temp_48h",
    "min_O2_sat_48h",
]
AJCC_OTHER = ["bmi", "previous_icu_stays", "max_peep"]
AJCC_BRADEN = [
    "min_Braden_Activity",
    "min_Braden_Friction_Shear",
    "min_Braden_Mobility",
    "min_Braden_Moisture",
    "min_Braden_Nutrition",
    "min_Braden_Sensory_Perception",
]
AJCC_MEASURE_COUNTS = [
    "count_lactate_48h",
    "count_wbc_48h",
    "count_hemoglobin_48h",
    "count_albumin_48h",
    "count_pao2_48h",
    "count_pH_48h",
    "count_pCO2_48h",
    "count_hba1c_48h",
    "count_systolic_48h",
    "count_diastolic_48h",
    "count_mean_bp_48h",
    "count_HR_48h",
    "count_temp_48h",
    "count_O2_sat_48h",
]

HAPRI_AJCC_FEATURES: List[str] = (
    AJCC_DEMO
    + AJCC_LABS_48H
    + AJCC_INTENSITY
    + AJCC_VITALS_48H
    + AJCC_OTHER
    + AJCC_BRADEN
    + AJCC_MEASURE_COUNTS
)

BRADEN_PRE_20261017_RENAME: Dict[str, str] = {
    "min_Braden_Activity": "min_Braden_Sensory_Perception",
    "min_Braden_Friction_Shear": "min_Braden_Moisture",
    "min_Braden_Mobility": "min_Braden_Activity",
    "min_Braden_Moisture": "min_Braden_Mobility",
    "min_Braden_Nutrition": "min_Braden_Nutrition",
    "min_Braden_Sensory_Perception": "min_Braden_Friction_Shear",
}

NAVIGATOR_CONCEPT_MAP: Dict[str, List[str]] = {
    "alb_low_48h": ["min_albumin_48h"],
    "hapri_384h": ["hapri"],
    "age": ["age"],
    "braden_pressure_proxies": [
        "min_Braden_Mobility",
        "min_Braden_Activity",
        "min_Braden_Moisture",
        "min_Braden_Friction_Shear",
        "min_Braden_Nutrition",
        "min_Braden_Sensory_Perception",
    ],
    "hgb_hct": ["min_hemoglobin_48h"],
    "map_vasopressors": ["vasopressors", "min_mean_bp_48h", "min_systolic_48h", "min_diastolic_48h"],
    "lab_ordering": [
        "lab_count_48h",
        "rx_count_48h",
        "count_lactate_48h",
        "count_albumin_48h",
        "count_hemoglobin_48h",
        "count_pao2_48h",
        "count_pCO2_48h",
        "count_wbc_48h",
    ],
}


def remap_pre20261017_braden_feature(feature_name: str) -> str:
    """Map a pre-2026-10-17 alphabetical Braden column name to its `d_items` label."""
    return BRADEN_PRE_20261017_RENAME.get(feature_name, feature_name)


def ensure_braden_d_items_labels(df: pd.DataFrame) -> Tuple[pd.DataFrame, bool]:
    """Idempotently align Braden subscale headers with `mimiciv_icu.d_items` (224054..224059)."""
    required = {"min_Braden_Sensory_Perception", "min_Braden_Friction_Shear"}
    if not required.issubset(df.columns):
        return df, False

    s_vals = df["min_Braden_Sensory_Perception"].dropna()
    f_vals = df["min_Braden_Friction_Shear"].dropna()
    if len(s_vals) == 0 or len(f_vals) == 0:
        return df, False

    s_max = float(s_vals.max())
    f_max = float(f_vals.max())
    if s_max <= 3.0 and f_max > 3.0:
        out = df.rename(columns=BRADEN_PRE_20261017_RENAME)
        if float(out["min_Braden_Friction_Shear"].dropna().max()) > 3.0:
            raise ValueError("Braden `d_items` header realignment failed range verification.")
        return out, True

    if f_max > 3.0:
        raise ValueError(
            f"Unexpected `min_Braden_Friction_Shear` maximum ({f_max} > 3.0) with "
            f"`min_Braden_Sensory_Perception` maximum ({s_max})."
        )
    return df, False


def _mcp_rpc(url: str, token: str, method: str, params: dict, req_id: int) -> dict:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": f"Bearer {token}",
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = resp.read().decode("utf-8")
    if raw.lstrip().startswith("event:") or "\ndata:" in raw or raw.startswith("data:"):
        raw = "".join(line[5:] for line in raw.splitlines() if line.startswith("data:"))
    out = json.loads(raw)
    if "error" in out:
        raise RuntimeError(f"Causal Navigator MCP error on {method}: {out['error']}")
    return out["result"]


def fetch_navigator_study_dag(
    study_id: str,
    mcp_url: Optional[str] = None,
    pat: Optional[str] = None,
    ref_index: int = 0,
) -> dict:
    """Fetch a saved study's DAGitty specification from Causal Navigator MCP."""
    url = mcp_url or os.environ.get("NAVIGATOR_MCP_URL", DEFAULT_NAVIGATOR_MCP_URL)
    token = pat or os.environ.get("NAVIGATOR_PAT", "")
    if not token:
        raise ValueError(
            "Missing Navigator personal access token; pass `pat` or set NAVIGATOR_PAT."
        )
    _mcp_rpc(
        url,
        token,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "capre", "version": "0.3.0"},
        },
        1,
    )
    res = _mcp_rpc(
        url,
        token,
        "tools/call",
        {"name": "get_dag", "arguments": {"study_id": study_id}},
        2,
    )
    text = "".join(c.get("text", "") for c in res.get("content", []))
    payload = json.loads(text)
    refs = payload.get("dagReferences", [])
    if not refs:
        raise ValueError(f"Study {study_id} has no attached DAGitty references.")
    chosen = refs[ref_index]
    dag_spec = DAGSpec.from_dagitty(chosen["dagittyText"])
    return {
        "study_id": payload.get("studyId", study_id),
        "name": chosen.get("name", "Navigator DAG"),
        "exposure_label": chosen.get("exposureLabel"),
        "outcome_label": chosen.get("outcomeLabel"),
        "dagitty_text": chosen["dagittyText"],
        "dag_spec": dag_spec,
        "updated_at": chosen.get("updatedAt"),
    }


def expand_conceptual_dag(
    dagitty_text: str,
    concept_to_columns: Optional[Dict[str, Sequence[str]]] = None,
    extra_edges: Optional[Iterable[Tuple[str, str]]] = None,
    extra_latents: Optional[Iterable[str]] = None,
) -> DAGSpec:
    """Expand a domain-level Causal Navigator DAGitty graph into column-level nodes."""
    cmap = concept_to_columns or {}
    base = DAGSpec.from_dagitty(dagitty_text)

    def resolve(node: str) -> List[str]:
        if node in base.latent_nodes:
            return [node]
        mapped = cmap.get(node)
        return list(mapped) if mapped else [node]

    edges: List[Tuple[str, str]] = []
    nodes: Set[str] = set()
    latents: Set[str] = set(base.latent_nodes) | set(extra_latents or ())

    for n in base.nodes:
        for col in resolve(n):
            nodes.add(col)

    for u, v in base.edges:
        for col_u in resolve(u):
            for col_v in resolve(v):
                if col_u != col_v:
                    edges.append((col_u, col_v))

    for u, v in extra_edges or ():
        edges.append((str(u), str(v)))
        nodes.add(str(u))
        nodes.add(str(v))

    return DAGSpec.from_edges(edges=edges, nodes=nodes, latent_nodes=latents)


def hapri_ajcc_price_table(
    features: Optional[Sequence[str]] = None,
    allow_antipyretic: bool = False,
) -> PriceTable:
    """Clinical feasibility and directional cost table for the 48h HAPrI schema."""
    specs: List[LeverSpec] = [
        LeverSpec(
            feature="min_Braden_Moisture",
            modifiable=True,
            setup_cost=0.35,
            cost_up=0.95,
            cost_down=math.inf,
            convexity=1.15,
            bounds=(1.0, 4.0),
            step=1.0,
            domain="surface_skin",
            rationale="Moisture-barrier skin care and microclimate management (itemid 224055, 1..4)",
        ),
        LeverSpec(
            feature="min_Braden_Friction_Shear",
            modifiable=True,
            setup_cost=0.35,
            cost_up=1.00,
            cost_down=math.inf,
            convexity=1.20,
            bounds=(1.0, 3.0),
            step=1.0,
            domain="surface_skin",
            rationale="Low-friction draw sheets, heel offloading, lift aids (itemid 224059, 1..3)",
        ),
        LeverSpec(
            feature="min_Braden_Mobility",
            modifiable=True,
            setup_cost=0.40,
            cost_up=1.05,
            cost_down=math.inf,
            convexity=1.20,
            bounds=(1.0, 4.0),
            step=1.0,
            domain="nursing_mobility",
            rationale="Scheduled turn-team repositioning and pressure redistribution (itemid 224057, 1..4)",
        ),
        LeverSpec(
            feature="min_Braden_Activity",
            modifiable=True,
            setup_cost=0.40,
            cost_up=1.25,
            cost_down=math.inf,
            convexity=1.30,
            bounds=(1.0, 4.0),
            step=1.0,
            domain="nursing_mobility",
            rationale="Assisted chair/upright progressive mobilization (itemid 224056, 1..4)",
        ),
        LeverSpec(
            feature="min_Braden_Nutrition",
            modifiable=True,
            setup_cost=0.55,
            cost_up=1.65,
            cost_down=math.inf,
            convexity=1.25,
            bounds=(1.0, 4.0),
            step=1.0,
            domain="nutrition",
            rationale="Critical-care dietetics consult and enteral feeding advancement (itemid 224058, 1..4)",
        ),
        LeverSpec(
            feature="lab_count_48h",
            modifiable=True,
            setup_cost=0.25,
            cost_up=1.8,
            cost_down=1.8,
            bounds=(0.0, 600.0),
            step=1.0,
            domain="surveillance_proxy",
            rationale="Aggregate 48h lab draw count (diagnostic surveillance proxy)",
        ),
        LeverSpec(
            feature="rx_count_48h",
            modifiable=True,
            setup_cost=0.3,
            cost_up=2.0,
            cost_down=2.0,
            bounds=(0.0, 250.0),
            step=1.0,
            domain="surveillance_proxy",
            rationale="Aggregate 48h medication order count (care-intensity proxy)",
        ),
    ]

    if allow_antipyretic:
        specs.append(
            LeverSpec(
                feature="max_temp_48h",
                modifiable=True,
                setup_cost=0.6,
                cost_up=math.inf,
                cost_down=2.4,
                convexity=1.25,
                bounds=(36.0, 39.5),
                domain="fever_control",
                rationale="Optional sensitivity: antipyretic and surface cooling fever control",
            )
        )

    for c_feat in AJCC_MEASURE_COUNTS:
        specs.append(
            LeverSpec(
                feature=c_feat,
                modifiable=True,
                setup_cost=0.15,
                cost_up=1.0,
                cost_down=1.0,
                bounds=(0.0, 200.0),
                step=1.0,
                domain="surveillance_proxy",
                rationale="Per-channel 48h measurement frequency (cost 1 in app_prices.py)",
            )
        )

    non_modifiable = [
        ("age", "immutable_demographics", "Chronological age"),
        ("gender", "immutable_demographics", "Recorded sex"),
        ("previous_icu_stays", "immutable_history", "Prior ICU admission count"),
        ("bmi", "chronic_baseline", "Body mass index not acutely modifiable in 48h"),
        ("min_hba1c_48h", "chronic_baseline", "90-day glycemic marker"),
        ("max_wbc_48h", "endogenous_acuity", "Acute leukocytosis / infection state"),
        ("max_peep", "ventilator_necessity", "Lung-protective PEEP dictated by respiratory failure"),
        ("vasopressors", "hemodynamic_necessity", "Life-sustaining vasopressor requirement"),
        ("min_hemoglobin_48h", "hematologic_state", "Restrictive RBC transfusion threshold state"),
        ("min_albumin_48h", "endogenous_mediator", "Negative acute-phase / capillary-leak albumin state"),
        ("min_pao2_48h", "endogenous_mediator", "Arterial oxygenation physiological state"),
        ("max_pCO2_48h", "endogenous_mediator", "Arterial ventilation physiological state"),
        ("min_O2_sat_48h", "endogenous_mediator", "Peripheral oxygen saturation state"),
        ("max_lactate_48h", "endogenous_mediator", "Endogenous tissue hypoperfusion marker"),
        ("min_pH_48h", "endogenous_mediator", "Endogenous acid-base state"),
        ("min_systolic_48h", "endogenous_mediator", "Endogenous arterial systolic pressure"),
        ("min_diastolic_48h", "endogenous_mediator", "Endogenous arterial diastolic pressure"),
        ("min_mean_bp_48h", "endogenous_mediator", "Endogenous mean arterial pressure"),
        ("max_HR_48h", "endogenous_mediator", "Endogenous peak heart rate"),
        ("min_HR_48h", "endogenous_mediator", "Endogenous trough heart rate"),
        ("min_Braden_Sensory_Perception", "endogenous_neuro_sedation", "Neurologic/sedation sensory state (itemid 224054)"),
    ]
    if not allow_antipyretic:
        non_modifiable.append(
            ("max_temp_48h", "endogenous_acuity", "Acute febrile / thermoregulatory host-response state")
        )

    for feat, dom, rat in non_modifiable:
        specs.append(
            LeverSpec(
                feature=feat,
                modifiable=False,
                cost_up=math.inf,
                cost_down=math.inf,
                domain=dom,
                rationale=rat,
            )
        )

    if features is not None:
        keep = set(features)
        specs = [s for s in specs if s.feature in keep]
        known = {s.feature for s in specs}
        for extra in features:
            if extra not in known:
                specs.append(
                    LeverSpec(
                        feature=extra,
                        modifiable=False,
                        cost_up=math.inf,
                        cost_down=math.inf,
                        domain="unspecified",
                        rationale="Default locked feature",
                    )
                )
    return PriceTable.from_list(
        specs,
        domain_setup_costs={
            "nursing_mobility": 0.40,
            "surface_skin": 0.35,
        },
    )


def _safe_count_and_rate(count: int, denom: int, min_cell: int) -> Tuple[Optional[int], Optional[float], Optional[str]]:
    if denom == 0:
        return 0, 0.0, None
    if count == 0:
        return 0, 0.0, None
    if count < min_cell:
        return None, None, f"<{min_cell} patients"
    if 0 < (denom - count) < min_cell:
        return None, None, f">{denom - min_cell}/{denom} patients (complementary cell <{min_cell})"
    return int(count), round(count / denom, 4), None


def build_safe_recourse_summary(
    results: Sequence[RecourseResult],
    mode_label: str,
    min_cell: int = 11,
    proxy_features: Optional[Set[str]] = None,
    chronic_features: Optional[Set[str]] = None,
    patient_ids: Optional[Sequence[object]] = None,
) -> dict:
    """Aggregate per-query RecourseResults enforcing small-cell suppression.

    Pass `patient_ids` (one hashable subject identifier per entry in `results`) to
    enforce distinct-patient counting when multiple stays or repeated queries could
    belong to the same patient; when omitted, each result is treated as a distinct
    record (`distinct_patient_ids_supplied = False`).
    """
    if int(min_cell) < 1:
        raise ValueError("min_cell must be a positive integer >= 1.")
    min_cell = int(min_cell)
    if patient_ids is not None and len(patient_ids) != len(results):
        raise ValueError("Length of patient_ids must match len(results).")
    pids = list(patient_ids) if patient_ids is not None else list(range(len(results)))

    proxies = proxy_features or (
        {"lab_count_48h", "rx_count_48h"} | set(AJCC_MEASURE_COUNTS)
    )
    chronics = chronic_features or {
        "bmi",
        "min_hba1c_48h",
        "age",
        "gender",
        "previous_icu_stays",
        "max_wbc_48h",
    }

    n_queries = len(set(pids))
    flipped_pairs = [(pid, r) for pid, r in zip(pids, results) if r.options]
    flipped_pids = {pid for pid, _ in flipped_pairs}
    n_flipped = len(flipped_pids)

    costs: List[float] = []
    risk_drops: List[float] = []
    proxy_pids: Set[object] = set()
    chronic_pids: Set[object] = set()

    feat_targets_all_options: Dict[str, List[float]] = {}
    feat_patient_sets: Dict[str, Set[object]] = {}

    for pid, res in flipped_pairs:
        best = res.options[0]
        costs.append(float(best.total_cost))
        risk_drops.append(float(res.risk_before - best.risk_after))
        changed_best = set(best.actions.keys())
        if changed_best & proxies:
            proxy_pids.add(pid)
        if changed_best & chronics:
            chronic_pids.add(pid)

        for opt in res.options:
            for feat, target in opt.actions.items():
                feat_targets_all_options.setdefault(feat, []).append(float(target))
                feat_patient_sets.setdefault(feat, set()).add(pid)

    feat_patient_hits = {feat: len(pset) for feat, pset in feat_patient_sets.items()}
    per_feature = []
    suppressed_feature_count = 0
    for feat in sorted(feat_patient_hits.keys(), key=lambda f: (-feat_patient_hits[f], f)):
        n_pat = feat_patient_hits[feat]
        if n_pat < min_cell:
            suppressed_feature_count += 1
            continue
        c_val, r_val, note = _safe_count_and_rate(n_pat, n_flipped, min_cell)
        per_feature.append(
            {
                "feature": feat,
                "n_patients_across_options": c_val,
                "share_of_flipped_patients_across_options": r_val,
                "suppression_note": note,
                "n_option_edits": int(len(feat_targets_all_options[feat])) if c_val is not None else None,
                "median_target": round(float(statistics.median(feat_targets_all_options[feat])), 4),
            }
        )

    flip_cnt, flip_rate, flip_note = _safe_count_and_rate(n_flipped, n_queries, min_cell)
    prox_cnt, prox_rate, prox_note = _safe_count_and_rate(len(proxy_pids), n_flipped, min_cell)
    chro_cnt, chro_rate, chro_note = _safe_count_and_rate(len(chronic_pids), n_flipped, min_cell)

    summary = {
        "mode": mode_label,
        "n_queries": int(n_queries),
        "n_with_recourse": flip_cnt,
        "classifier_flip_rate": flip_rate,
        "flip_suppression_note": flip_note,
        "primary_option_proxy_patients": prox_cnt,
        "primary_option_proxy_share_among_flipped": prox_rate,
        "proxy_suppression_note": prox_note,
        "primary_option_chronic_or_immutable_patients": chro_cnt,
        "primary_option_chronic_or_immutable_share_among_flipped": chro_rate,
        "chronic_suppression_note": chro_note,
        "mean_predicted_risk_drop_among_flipped": (
            round(float(statistics.mean(risk_drops)), 4) if n_flipped >= min_cell else None
        ),
        "median_cost_among_flipped": (
            round(float(statistics.median(costs)), 4) if n_flipped >= min_cell else None
        ),
        "rejected_non_ancestors_count": (
            len(results[0].rejected_non_ancestors) if results else 0
        ),
        "confounded_ancestors_count": (
            len(results[0].confounded_ancestors) if results else 0
        ),
        "suppression": {
            "min_distinct_patients": int(min_cell),
            "distinct_patient_ids_supplied": patient_ids is not None,
            "suppressed_features_below_min_cell": int(suppressed_feature_count),
        },
        "per_feature_summary_across_top_options": per_feature,
    }

    if len(results) >= min_cell:
        for k, val in summary.items():
            if isinstance(val, list) and len(val) >= max(n_queries, min_cell):
                raise ValueError(f"Row-level leak guard tripped on field '{k}' (len={len(val)}).")

    return summary
