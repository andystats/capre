"""Paired sensitivity exercises for the synthetic credit-underwriting workshop."""

import pandas as pd

from class_design import DATA, SEED, simulate
from class_lab import audit, fit_workshop, predict_cases


def run_capre_exercise(seed=SEED, proxy_cost=0.08, gamma_u=1.0, price_noise_sd=0.0, lambda_md=0.5):
    """Return the summary, proposed plans, and fixed contrasts for one scenario."""
    frozen = seed == SEED and gamma_u == 1
    if frozen:
        cohort = pd.read_csv(DATA / "credit-underwriting-cohort.csv")
    else:
        cohort, key = simulate(seed, gamma_u)
    fit = fit_workshop(cohort, seed)
    plans, fixed = predict_cases(fit, proxy_cost, price_noise_sd, lambda_md, seed)
    if frozen:
        key = pd.read_csv(DATA / "oracle-answer-key.csv")
    summary, plans, fixed = audit(fit, plans, fixed, key)
    return {"summary": summary, "plans": plans, "fixed": fixed}


# 1. Inspect the held-out IDs and compare the full and ancestor feature sets.
# 2. Try proxy_cost=2.40. Which selected actions change under cost-only search?
# 3. Try price_noise_sd=0.35. Compare estimated and true budget-bundle costs.
# 4. Try lambda_md=0 and lambda_md=1. Inspect disagreement and overlap for one applicant.
# 5. Try gamma_u=0 and gamma_u=1 at the same seed. Compare each run to its own key.
if __name__ == "__main__":
    print(run_capre_exercise()["summary"].to_string(index=False))
