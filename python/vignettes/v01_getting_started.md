# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a cash-flow credit underwriting (`loan_default`, ~9% cohort default rate) study using `make_credit_default_demo()`, separating **structural causal validity** from **borrower effort disutility**.

## 1. DAG Ancestor Gating vs. Bureau Inquiry and Overdraft Alert Proxies

- **Outcome:** `loan_default` (OOB Youden lending cutoff $`\tau^* = 0.139`$, monthly effort budget $`B = 5.0`$)
- **Causal ancestors ($`\mathrm{Anc}_G(Y)`$):** `auto_paydown_usd, credit_history_years, cushion_months, extra_work_hours, revolving_util_pct, savings_transfer_usd`
- **Excluded non-ancestor proxies ($`\mathcal{D}_G`$):** `hard_inquiries_12m, overdraft_alerts_12m`
- **Flagged confounded ancestors ($`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$):** `cushion_months, revolving_util_pct`

## 2. Single-Applicant Four-Mode Comparison

Factual applicant profile (`test_df.iloc[17]`): `auto_paydown_usd = 173` USD, `savings_transfer_usd = 275` USD, `extra_work_hours = 3`, `revolving_util_pct = 75.1%`, `cushion_months = 0.98`, `hard_inquiries_12m = 11`, `overdraft_alerts_12m = 10`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `flat_unpriced` | 0.335 | 0.121 | 1.82 (L1) | 8.48 | 217.4 | `cushion_months -> 2.9`, `revolving_util_pct -> 68.2` |
| `flat_priced` | 0.335 | 0.118 | 0.35 | 1.59 | 34.8 | `hard_inquiries_12m -> 4.0`, `overdraft_alerts_12m -> 2.0` |
| `flat_locked_priced` | 0.269 | No flip | - | - | - | None within budget |
| `causal_priced` | 0.269 | 0.136 | 1.36 | 10.30 | 91.7 | `auto_paydown_usd -> 275.0` |

## 3. Effort-Isometric Coordinate Warp ($`z = \Psi_x(x')`$)

In `CAPRE`'s warped space, non-ancestor inquiry and overdraft-alert counts map identically to `0.0`, locked underwriting ratios (`revolving_util_pct`, `cushion_months`) stretch to `+/-inf` if directly overwritten, and household `budget` levers map onto an isotropic Euclidean ball satisfying $`\kappa_d + \|z\|_2^2 = C(x \to x'_S)`$:

```python
z_active = {'auto_paydown_usd': 0.9553}
```
