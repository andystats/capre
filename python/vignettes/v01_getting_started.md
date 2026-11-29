# Vignette 1: Getting Started with `capre` (Causal Price-Elastic Recourse)

This vignette walks through a worked ICU hospital-acquired pressure injury (`hapri`) example using `make_icu_hapri_demo()`, separating **structural causal validity** from **bedside operational disutility**.

## 1. DAG Ancestor Gating vs. Surveillance Proxies

- **Outcome:** `hapri` (OOB Youden threshold `tau* = 0.270`, shift budget `B = 5.0`)
- **Causal ancestors (`Anc_G(Y)`):** `bmi, braden_mobility, enteral_nutrition_pct, serum_albumin, tissue_tolerance, turning_q2h_pct`
- **Excluded non-ancestor proxies (`D_G`):** `lab_count_48h, lactate_draws_48h`
- **Flagged confounded ancestors (`Anc_G^conf(Y)`):** `braden_mobility, enteral_nutrition_pct, serum_albumin, tissue_tolerance, turning_q2h_pct`

## 2. Single-Patient Four-Mode Comparison

Factual patient profile: `braden_mobility = 1`, `turning_q2h_pct = 33.5%`, `enteral_nutrition_pct = 64.8%`, `tissue_tolerance = -2.16`, `lab_count_48h = 46`.

| Solver Mode | Risk Before | Risk After | Effort Cost (`L1` if unpriced) | ICER | Overlap ESS | Top Recommended Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `flat_unpriced` | 0.856 | 0.251 | 5.91 (L1) | 9.78 | 12.2 | `tissue_tolerance -> 1.3`, `braden_mobility -> 3.0`, `serum_albumin -> 3.6` |
| `flat_priced` | 0.856 | No flip | - | - | - | None within budget |
| `flat_locked_priced` | 0.865 | No flip | - | - | - | None within budget |
| `causal_priced` | 0.865 | 0.197 | 3.22 | 4.82 | 103.6 | `braden_mobility -> 3.0` |

## 3. Effort-Isometric Coordinate Warp (`z = Psi_x(x')`)

In `CAPRE`'s warped space, non-ancestor proxies map identically to `0.0`, locked physiological states stretch to `+/-inf` if directly perturbed, and active nursing levers map onto an isotropic Euclidean ball where `kappa_d + ||z||_2^2 = C(x -> x'_S)`:

```python
z_active = {'braden_mobility': 1.6654}
```
