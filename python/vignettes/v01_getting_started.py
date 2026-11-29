"""Vignette 01: Getting Started with CAPRE (Causal Price-Elastic Recourse).

Runs the four-mode diagnostic-proxy ablation on the built-in two-pathway ICU
demo cohort and writes a rendered Markdown vignette alongside this script.
"""

from __future__ import annotations

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_curve

from capre import CapreExplainer, make_icu_hapri_demo


def main() -> None:
    demo = make_icu_hapri_demo(n=1200, gamma_u=1.0, seed=42)
    train_df = demo.df.iloc[:850].reset_index(drop=True)
    test_df = demo.df.iloc[850:].reset_index(drop=True)

    rf_full = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.feature_columns)], train_df[demo.outcome])
    rf_anc = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.ancestor_columns)], train_df[demo.outcome])

    fpr, tpr, thr = roc_curve(train_df[demo.outcome], rf_anc.oob_decision_function_[:, 1])
    tau = float(thr[(tpr - fpr).argmax()])

    explainer = CapreExplainer(
        predict_proba_fn=lambda X: rf_full.predict_proba(X[list(demo.feature_columns)])[:, 1],
        causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1],
        train_df=train_df,
        feature_columns=demo.feature_columns,
        outcome=demo.outcome,
        price_table=demo.price_table,
        dag=demo.dag,
    )

    # Pick a high-risk ICU patient with frequent surveillance draws and low mobility
    p_anc = rf_anc.predict_proba(test_df[list(demo.ancestor_columns)])[:, 1]
    p_full = rf_full.predict_proba(test_df[list(demo.feature_columns)])[:, 1]
    cand_mask = (p_anc > tau + 0.15) & (p_full > tau + 0.15) & (test_df["braden_mobility"] <= 2.0)
    patient = test_df.loc[cand_mask].iloc[0]

    modes = ["flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]
    rows_md = []
    for m in modes:
        res = explainer.explain(patient, threshold=tau, budget=5.0, mode=m)
        if res.options:
            top = res.options[0]
            act_str = ", ".join(f"`{k} -> {v:.1f}`" for k, v in top.actions.items())
            c_lbl = f"{top.total_cost:.2f} (L1)" if m == "flat_unpriced" else f"{top.total_cost:.2f}"
            rows_md.append(
                f"| `{m}` | {top.risk_before:.3f} | {top.risk_after:.3f} | {c_lbl} | "
                f"{top.icer:.2f} | {top.overlap_ess:.1f} | {act_str} |"
            )
        else:
            rows_md.append(f"| `{m}` | {res.risk_before:.3f} | No flip | - | - | - | None within budget |")

    res_capre = explainer.explain(patient, threshold=tau, budget=5.0, mode="causal_priced")
    z_vec = demo.price_table.elastic_warp_vector(
        {c: float(patient[c]) for c in demo.feature_columns},
        res_capre.options[0].propagated_state if res_capre.options else {c: float(patient[c]) for c in demo.feature_columns},
        scale_by=explainer._stds,
        allowed_features=set(demo.ancestor_columns),
    )

    md = f"""# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a worked ICU hospital-acquired pressure injury (`hapri`) example using `make_icu_hapri_demo()`, separating **structural causal validity** from **bedside operational disutility**.

## 1. DAG Ancestor Gating vs. Surveillance Proxies

- **Outcome:** `{demo.outcome}` (OOB Youden threshold `tau* = {tau:.3f}`, shift budget `B = 5.0`)
- **Causal ancestors (`Anc_G(Y)`):** `{", ".join(sorted(demo.dag.ancestors(demo.outcome, observed_only=True)))}`
- **Excluded non-ancestor proxies (`D_G`):** `{", ".join(sorted(demo.dag.non_ancestors(demo.outcome, observed_only=True)))}`
- **Flagged confounded ancestors (`Anc_G^conf(Y)`):** `{", ".join(sorted(demo.dag.confounded_ancestors(demo.outcome)))}`

## 2. Single-Patient Four-Mode Comparison

Factual patient profile: `braden_mobility = {patient['braden_mobility']:.0f}`, `turning_q2h_pct = {patient['turning_q2h_pct']:.1f}%`, `enteral_nutrition_pct = {patient['enteral_nutrition_pct']:.1f}%`, `tissue_tolerance = {patient['tissue_tolerance']:.2f}`, `lab_count_48h = {patient['lab_count_48h']:.0f}`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
{chr(10).join(rows_md)}

## 3. Effort-Isometric Coordinate Warp (`z = Psi_x(x')`)

In `CAPRE`'s warped space, non-ancestor proxies map identically to `0.0`, locked physiological states stretch to `+/-inf` if directly perturbed, and active nursing levers map onto an isotropic Euclidean ball where `kappa_d + ||z||_2^2 = C(x -> x'_S)`:

```python
z_active = {{{", ".join(f"{k!r}: {round(v, 4)}" for k, v in z_vec.items() if abs(v) > 1e-6 and k in res_capre.options[0].actions) if res_capre.options else ""}}}
```
"""
    out_path = HERE / "v01_getting_started.md"
    out_path.write_text(md, encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
