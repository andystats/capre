"""Vignette 01: Getting Started with CAPRE (Causal Price-Elastic Recourse).

Runs the four-mode silenced-alarm comparison on the synthetic two-pathway credit
underwriting cohort (`n = 2000`, ~10% default rate) and writes a rendered Markdown
vignette alongside this script.
"""

from __future__ import annotations

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_curve

from capre import CapreExplainer, LinearStructuralModel, make_credit_default_demo


def main() -> None:
    demo = make_credit_default_demo(n=2000, gamma_u=1.0, seed=42)
    train_df = demo.df.iloc[:1500].reset_index(drop=True)
    test_df = demo.df.iloc[1500:].reset_index(drop=True)

    rf_full = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.feature_columns)], train_df[demo.outcome])
    rf_anc = RandomForestClassifier(
        n_estimators=200, min_samples_leaf=12, oob_score=True, random_state=42
    ).fit(train_df[list(demo.ancestor_columns)], train_df[demo.outcome])

    fpr, tpr, thr = roc_curve(train_df[demo.outcome], rf_anc.oob_decision_function_[:, 1])
    tau = float(thr[(tpr - fpr).argmax()])

    scm = LinearStructuralModel(demo.dag, outcome=demo.outcome, method="ridge").fit(train_df)
    explainer = CapreExplainer(
        predict_proba_fn=lambda X: rf_full.predict_proba(X[list(demo.feature_columns)])[:, 1],
        causal_predict_proba_fn=lambda X: rf_anc.predict_proba(X[list(demo.ancestor_columns)])[:, 1],
        train_df=train_df,
        feature_columns=demo.feature_columns,
        outcome=demo.outcome,
        price_table=demo.price_table,
        dag=demo.dag,
        scm=scm,
    )

    # Select a flagged held-out applicant demonstrating all four solver regimes
    applicant = test_df.iloc[17]

    modes = ["flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]
    rows_md = []
    for m in modes:
        res = explainer.explain(applicant, threshold=tau, budget=5.0, mode=m)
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

    res_capre = explainer.explain(applicant, threshold=tau, budget=5.0)  # mode="auto" -> "causal_priced"
    z_vec = demo.price_table.elastic_warp_vector(
        {c: float(applicant[c]) for c in demo.feature_columns},
        res_capre.options[0].propagated_state
        if res_capre.options
        else {c: float(applicant[c]) for c in demo.feature_columns},
        scale_by=explainer._stds,
        allowed_features=set(demo.ancestor_columns),
    )

    md = f"""# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a synthetic cash-flow credit underwriting (`loan_default`, ~9% sample default rate) study using `make_credit_default_demo()`, separating **causal graph constraints** from **borrower effort disutility**.

Only a predictor and training data are required by `CapreExplainer`. Supplying `dag`, `price_table`, or both lets `explain(mode="auto")` choose among `flat_unpriced` (plain search), `flat_priced`, `causal_unpriced`, and `causal_priced` (`CAPRE`), with `flat_locked_priced` available to isolate mediator locking without propagation.

## 1. DAG Ancestor Gating vs. Silencing the Alarm

- **Outcome:** `{demo.outcome}` (OOB Youden lending cutoff $`\\tau^* = {tau:.3f}`$, monthly effort budget $`B = 5.0`$)
- **Causal ancestors ($`\\mathrm{{Anc}}_G(Y)`$):** `{", ".join(sorted(demo.dag.ancestors(demo.outcome, observed_only=True)))}`
- **Excluded recording counts ($`\\mathcal{{D}}_G`$):** `{", ".join(sorted(demo.dag.non_ancestors(demo.outcome, observed_only=True)))}`
- **Confounded ancestors ($`\\mathrm{{Anc}}_G^{{\\mathrm{{conf}}}}(Y)`$, no adjustment possible):** `{", ".join(sorted(demo.dag.confounded_ancestors(demo.outcome)))}`

In the synthetic generator, bureau inquiry and overdraft-alert counts lie downstream of latent cash-flow distress and have zero causal effect on default by construction. Pricing actions without a causal graph (`flat_priced`) lowers the default risk score by *silencing the alarm* (muting those recording counts) while leaving true default risk unchanged.

## 2. Single-Applicant Four-Mode Comparison

Observed applicant profile (`test_df.iloc[17]`): `auto_paydown_usd = {applicant['auto_paydown_usd']:.0f}` USD, `savings_transfer_usd = {applicant['savings_transfer_usd']:.0f}` USD, `extra_work_hours = {applicant['extra_work_hours']:.0f}`, `revolving_util_pct = {applicant['revolving_util_pct']:.1f}%`, `cushion_months = {applicant['cushion_months']:.2f}`, `hard_inquiries_12m = {int(applicant['hard_inquiries_12m'])}`, `overdraft_alerts_12m = {int(applicant['overdraft_alerts_12m'])}`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
{chr(10).join(rows_md)}

## 3. Effort-Isometric Coordinate Warp ($`z = \\Psi_x(x')`$)

In `CAPRE`'s warped space, excluded inquiry and overdraft-alert recording counts map to `0.0`, locked underwriting ratios (`revolving_util_pct`, `cushion_months`) map to `+/-inf` if directly overwritten, and household `budget` levers map onto a Euclidean ball satisfying $`\\kappa_d + \\|z\\|_2^2 = C(x \\to x'_S)`$:

```python
z_active = {{{", ".join(f"{k!r}: {round(v, 4)}" for k, v in z_vec.items() if abs(v) > 1e-6 and k in res_capre.options[0].actions) if res_capre.options else ""}}}
```

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting that we test each recommended action across a small set of rival causal graphs supplied by domain experts. The [model dependence vignette](v02_superlearner_model_dependence.md) demonstrates this check with `CapreExplainer.graph_sensitivity()`. CAPRE performs no causal discovery.
"""
    out_path = HERE / "v01_getting_started.md"
    out_path.write_text(md, encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
