# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a synthetic cash-flow credit underwriting (`loan_default`, ~9% sample default rate) study using `make_credit_default_demo()`, separating **causal graph constraints** from **borrower effort disutility**.

Only a predictor and training data are required by `CapreExplainer`. Supplying `dag`, `price_table`, or both lets `explain(mode="auto")` choose among `flat_unpriced` (plain search), `flat_priced`, `causal_unpriced`, and `causal_priced` (`CAPRE`), with `flat_locked_priced` available to isolate mediator locking without propagation.

## 1. DAG Ancestor Gating vs. Silencing the Alarm

- **Outcome:** `loan_default` (OOB Youden lending cutoff $`\tau^* = 0.139`$, monthly effort budget $`B = 5.0`$)
- **Causal ancestors ($`\mathrm{Anc}_G(Y)`$):** `auto_paydown_usd, credit_history_years, cushion_months, extra_work_hours, revolving_util_pct, savings_transfer_usd`
- **Excluded recording counts ($`\mathcal{D}_G`$):** `hard_inquiries_12m, overdraft_alerts_12m`
- **Confounded ancestors ($`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$, no adjustment possible):** `cushion_months, revolving_util_pct`

In the synthetic generator, bureau inquiry and overdraft-alert counts lie downstream of latent cash-flow distress and have zero causal effect on default by construction. Pricing actions without a causal graph (`flat_priced`) lowers the default risk score by *silencing the alarm* (muting those recording counts) while leaving true default risk unchanged.

## 2. Single-Applicant Four-Mode Comparison

Observed applicant profile (`test_df.iloc[17]`): `auto_paydown_usd = 173` USD, `savings_transfer_usd = 275` USD, `extra_work_hours = 3`, `revolving_util_pct = 75.1%`, `cushion_months = 0.98`, `hard_inquiries_12m = 11`, `overdraft_alerts_12m = 10`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `flat_unpriced` | 0.335 | 0.121 | 1.82 (L1) | 8.48 | 217.4 | `cushion_months -> 2.9`, `revolving_util_pct -> 68.2` |
| `flat_priced` | 0.335 | 0.118 | 0.35 | 1.59 | 34.8 | `hard_inquiries_12m -> 4.0`, `overdraft_alerts_12m -> 2.0` |
| `flat_locked_priced` | 0.269 | No flip | - | - | - | None within budget |
| `causal_priced` | 0.269 | 0.136 | 1.36 | 10.30 | 91.7 | `auto_paydown_usd -> 275.0` |

## 3. Effort-Isometric Coordinate Warp ($`z = \Psi_x(x')`$)

In `CAPRE`'s warped space, excluded inquiry and overdraft-alert recording counts map to `0.0`, locked underwriting ratios (`revolving_util_pct`, `cushion_months`) map to `+/-inf` if directly overwritten, and household `budget` levers map onto a Euclidean ball satisfying $`\kappa_d + \|z\|_2^2 = C(x \to x'_S)`$:

```python
z_active = {'auto_paydown_usd': 0.9553}
```

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting that we test each recommended action across a small set of rival causal graphs supplied by domain experts. The [model dependence vignette](v02_superlearner_model_dependence.md) demonstrates this check with `CapreExplainer.graph_sensitivity()`. CAPRE performs no causal discovery.
