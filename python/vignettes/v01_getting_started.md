# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a consumer and small-business credit underwriting (`loan_default`) study using `make_credit_default_demo()`, separating **structural causal validity** from **borrower effort disutility**.

## 1. DAG Ancestor Gating vs. Bureau and App Recording Proxies

- **Outcome:** `loan_default` (OOB Youden threshold $`\tau^* = 0.269`$, monthly effort budget $`B = 5.0`$)
- **Causal ancestors ($`\mathrm{Anc}_G(Y)`$):** `auto_paydown_usd, credit_history_years, cushion_months, extra_work_hours, revolving_util_pct, savings_transfer_usd`
- **Excluded non-ancestor proxies ($`\mathcal{D}_G`$):** `hard_inquiries_12m, overdraft_alerts_12m`
- **Flagged confounded ancestors ($`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$):** `cushion_months, revolving_util_pct`

## 2. Single-Applicant Four-Mode Comparison

Factual applicant profile (`test_df.iloc[135]`): `auto_paydown_usd = 182` USD, `savings_transfer_usd = 180` USD, `extra_work_hours = 5`, `revolving_util_pct = 61.9%`, `cushion_months = 1.65`, `hard_inquiries_12m = 4`, `overdraft_alerts_12m = 8`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `flat_unpriced` | 0.517 | 0.266 | 0.39 (L1) | 1.56 | 61.3 | `revolving_util_pct -> 60.0`, `cushion_months -> 2.0` |
| `flat_priced` | 0.517 | 0.260 | 0.25 | 0.97 | 58.6 | `overdraft_alerts_12m -> 1.0`, `hard_inquiries_12m -> 2.0` |
| `flat_locked_priced` | 0.451 | No flip | - | - | - | None within budget |
| `causal_priced` | 0.451 | 0.194 | 0.95 | 3.68 | 57.4 | `auto_paydown_usd -> 200.0`, `savings_transfer_usd -> 225.0` |

## 3. Effort-Isometric Coordinate Warp ($`z = \Psi_x(x')`$)

In `CAPRE`'s warped space, non-ancestor bureau and banking-app tallies map identically to `0.0`, locked underwriting ratios (`revolving_util_pct`, `cushion_months`) stretch to `+/-inf` if directly overwritten, and co-configured household `budget` levers map onto an isotropic Euclidean ball satisfying $`\kappa_d + \|z\|_2^2 = C(x \to x'_S)`$:

```python
z_active = {'auto_paydown_usd': 0.3373, 'savings_transfer_usd': 0.6182}
```
