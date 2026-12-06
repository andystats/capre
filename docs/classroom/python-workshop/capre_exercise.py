"""Paired sensitivity exercises for the synthetic credit-underwriting workshop."""

import pandas as pd

from class_design import DATA, SEED, simulate
from class_lab import audit, fit_workshop, predict_cases


def run_capre_exercise(seed=SEED, recording_price=0.08, gamma_u=1.0, price_noise_sd=0.0, lambda_md=0.5):
    """Return the summary, proposed plans, and fixed contrasts for one scenario."""
    frozen = seed == SEED and gamma_u == 1
    if frozen:
        cohort = pd.read_csv(DATA / "credit-underwriting-cohort.csv")
    else:
        cohort, key = simulate(seed, gamma_u)
    fit = fit_workshop(cohort, seed)
    plans, fixed = predict_cases(fit, recording_price, price_noise_sd, lambda_md, seed)
    if frozen:
        key = pd.read_csv(DATA / "oracle-answer-key.csv")
    summary, plans, fixed = audit(fit, plans, fixed, key)
    return {"summary": summary, "plans": plans, "fixed": fixed}


# Extension D of the student worksheet calls this function with gamma_u=0. Other settings to try
# are recording_price=1.60 or 6.00 (extension A), price_noise_sd=0.35 (noisy price quotes),
# lambda_md=0 or 1 (a smaller or larger penalty for model disagreement), or another seed.
if __name__ == "__main__":
    print(run_capre_exercise()["summary"].to_string(index=False))
