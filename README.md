# CAPRE (`capre`): Causal Price-Elastic Recourse

**CAPRE** (*Causal Price-Elastic Recourse*): Structural Graph Gating, Effort-Isometric Surface Warping, `SuperLearner` Model-Dependence Bounds, and Microeconomic Disutility for Counterfactual Recourse.

This repository houses the formal mathematical arguments (with Lean 4 mechanization in `CapreFormal.lean`), Python (`PyPI`) and R (`CRAN`) `capre` packages with vignettes, a matched R and Python credit-default generator (`capre_credit_demo_data()` / `make_credit_default_demo()`), a two-pathway synthetic ICU pressure-injury benchmark, an in-memory `Credence` + MIMIC-IV v3.1 semi-synthetic 48-hour Acute Kidney Injury (AKI) benchmark with seeded causal and difficulty truths, an empirical MIMIC-IV v3.1 + Causal Navigator HAPrI evaluation, an interactive visual primer (`docs/index.html`), standalone `TikZ` and `pgfplots` vector figures, and an Overleaf-ready LaTeX manuscript with full appendices.

## Core Idea

**CAPRE** builds on counterfactual explanations (Mothilal, Sharma & Tan, 2020) and microeconomic cost theory, adding the **causal structural constraints** and **effort elasticity** needed when observational records mix true risk drivers with administrative or distress-driven tallies. Without an explicit causal graph, adding operational cost weights on an associative prediction surface $`\hat{f}(x')`$ creates a Goodhart trap, here called **silencing the alarm**: in credit underwriting, muting banking-app overdraft alerts (`overdraft_alerts_12m`) or freezing credit-shopping inquiries (`hard_inquiries_12m`), and in electronic health records, withholding a routine laboratory draw (`lab_count_48h`), carries tiny effort cost and flips observational risk scores by mimicking stability on paper, while changing true interventional outcome risk $`P(Y^{\mathrm{do}(X_S = x'_S)} = 1 \mid X = x)`$ by **identically zero**.

`capre` integrates three pillars:
1. **Partial-Knowledge Ancestor Gate (`DAGSpec.from_tiers` / `capre_dag_from_tiers`), Extrema-Collider Protection, and Abduct-Act-Predict Propagation:** Accepts either a domain `dagitty` graph or coarse partial knowledge (knowing solely that recording counts are downstream `sinks`, or partitioning `(baseline, levers, mediators, sinks)` without internal mediator wiring via Frisch-Waugh-Lovell reduced-form invariance), excludes non-ancestor recording counts ($`\mathcal{D}_G = V \setminus \mathrm{Anc}_G(Y)`$), prioritizes levers via marginal-residual Interventional Causal Shapley efficiency, propagates interventions through ridge or cubic-spline mediator equations, and reports `confounded_ancestors` ($`\mathrm{Anc}_G^{\mathrm{conf}}(Y)`$).
2. **Microeconomic Disutility & Effort-Isometric Surface Warping ($`z = \Psi_x(x')`$):** Evaluates shared domain initiation costs $`\kappa_d`$ (economies of scope across household budget autopay or bedside turn teams), directional convex marginal effort $`(c_j^+, c_j^-, \gamma_j)`$, Incremental Cost-Effectiveness Ratios (`icer`), and Net Benefit (`net_benefit`). Mapping ancestors to effort-isometric coordinates $`z_j = \mathrm{sign}(x'_j - x_j)\sqrt{c_j^\pm (|x'_j - x_j|/\sigma_j)^{\gamma_j}}`$ satisfies $`\kappa_d + \|z\|_2^2 = C(x \to x'_S)`$ within shared domains, turning anisotropic convex budgets into symmetric Euclidean balls where plans of comparable effort sit at comparable radius while `capre` selects variety across distinct effort domains and lever sets.
3. **`SuperLearner` Stacking, Counterfactual Model Dependence, and Overlap `ESS`:** Pairs cross-validated log-loss ensemble predictions (`CapreSuperLearner` / `capre_superlearner`) with King & Zeng (2006) inter-learner dispersion $`\sigma_{\mathrm{MD}}(x')`$ (supporting conservative gating $`\hat{f}_{\mathrm{SL}}(x') + \lambda_{\mathrm{MD}}\sigma_{\mathrm{MD}}(x') \le \tau^*`$) and Mahalanobis Gaussian-kernel Kish Effective Sample Size (`overlap_ess`) counterfactual support diagnostics.

## Repository Structure

| Directory | Contents |
| :--- | :--- |
| `docs/` | Progressive-disclosure visual primer ([`docs/index.html`](docs/index.html), `intro.js`, `style.css`, `app.mjs`, `data/worked_cohort.json`), exploded-view search teardown ([`docs/teardown.html`](docs/teardown.html)), runnable R and Python package tours ([`docs/tour/`](docs/tour/index.html) and [`docs/tour/python/`](docs/tour/python/index.html)), LaTeX package vignettes hub ([`docs/vignettes/`](docs/vignettes/index.html)), and companion **CAPRE for the Classroom** R and Python credit-cohort workshop kit ([`docs/classroom/`](docs/classroom/README.md) and `docs/downloads/capre-classroom-kit.zip`) |
| `theory/` | [`FORMAL_ARGUMENTS.md`](theory/FORMAL_ARGUMENTS.md) and [`lean4/CapreFormal.lean`](theory/lean4/CapreFormal.lean) (kernel-checked on `leanprover/lean4:v4.36.0`) |
| `python/` | PyPI Python package `capre` (`DAGSpec`, `LeverSpec`, `PriceTable`, `LinearStructuralModel`, `CapreSuperLearner`, `MahalanobisOverlapIndex`, `CapreExplainer`, `CredenceTabularVAE`, `make_credit_default_demo`, `make_icu_hapri_demo`), `unittest` suite, and executed Markdown + LaTeX PDF vignettes in `python/vignettes/` |
| `r/` | CRAN-structured R package `capre` (`capre_dag_from_dagitty`, `capre_price_table`, `capre_elastic_warp`, `capre_fit_scm`, `capre_superlearner`, `capre_overlap_ess`, `capre_explain`, `capre_credit_demo_data`, `capre_icu_demo_data`), `.Rd` documentation, `testthat` suite, and `knitr::knitr` `.Rnw` LaTeX PDF vignettes in `r/vignettes/` |
| `examples/icu_hapri_synthetic/` | Two-pathway ICU pressure-injury structural causal model benchmark (`run_benchmark.py`, 3 seeds, price-ratio curve, and $`\gamma_U`$ confounding sweep) |
| `examples/credence_mimic_aki/` | In-memory `Credence` Tabular VAE + MIMIC-IV v3.1 48h Acute Kidney Injury semi-synthetic benchmark (`run_credence_aki_benchmark.py`, seeded causal + difficulty truths, log-SD $`0.35`$ noisy price sensitivity, zero patient rows written) |
| `examples/mimic_hapri_navigator/` | In-memory BigQuery (`<gcp-project>.haprI_repro.icu_analytic_v4`, $`n = 31{,}751`$) + Coleman/Alderden two-pathway `hapri_icu_dag.dagitty` evaluation (`min_cell = 11` suppression) |
| `manuscript/` | Overleaf-ready LaTeX manuscript (`main.tex`, `sections/*.tex` including Appendices A-C), standalone `TikZ`/`pgfplots` sources (`figures_src/*.tex`), compiled vector PDFs (`figures/*.pdf`), [`references.bib`](manuscript/references.bib), and `overleaf-upload.zip` |

## Roadmap

- **`v0.3.0` (Initial release: published on PyPI, under initial review at CRAN):** Point-in-time causal ancestor and partial-tier gating (`DAGSpec.from_tiers` / `capre_dag_from_tiers`), directional convex and shared-domain effort pricing, additive ridge and natural-spline structural propagation, Interventional Causal Shapley lever ranking, `SuperLearner` disagreement bounds, and Mahalanobis Kish `ESS` support diagnostics.
- **`v0.4.0` (`0.4.0` in Python; in development on `main` as `0.3.0.9000` in R):**
  - Optional `price_table`, `dag`, and `scm` inputs on `CapreExplainer` / `capre_explain()` with `mode="auto"` and `causal_unpriced`, plus adjustment-criterion confounding checks in `DAGSpec.confounded_ancestors()` / `capre_confounded_ancestors()`,
  - Matched R and Python credit-default generator (`capre_credit_demo_data()` and `make_credit_default_demo()`) powering the interactive visual primer, vignettes, and classroom kit alongside `capre_icu_demo_data()` / `make_icu_hapri_demo()`,
  - Native labeled causal recourse graph plotting and `dagitty` / `ggdag` export (`plot(dag, ...)`, `capre_plot_dag()`, `capre_dag_layout()`, and `capre_to_dagitty()`),
  - Compact console `print()` methods for causal graphs, price tables, fitted structural models, ensembles and search results, and a `predict()` method for the ensemble,
  - Complete five-part runnable package tours in R ([`docs/tour/`](docs/tour/index.html)) and Python ([`docs/tour/python/`](docs/tour/python/index.html)) covering every exported function and class family.
- **In development (`v0.5.0.dev0` in Python; `0.4.0.9000` in R):**
  - **Cross-graph structural sensitivity (`CapreExplainer.graph_sensitivity`, `capre_graph_sensitivity()`):** Tests each recommended action across rival causal graphs supplied by domain experts (`rival_dags`, with optional consensus filtering `require_all_graphs = TRUE`) while keeping per-graph ancestor/confounding identification separate from ancestor-matched estimation, disagreement, and overlap `ESS` (suggested by [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/)).
- **Research horizons (`v0.5+`):**
  - **Longitudinal multi-decision recourse:** Extending single-period effort budgets across sequential decisions under treatment-confounder feedback, connecting recourse search with longitudinal modified treatment policies (`lmtp` and `ltmle`),
  - **Empirical disutility calibration:** Routines to estimate `setup_cost`, directional slopes, and effort convexity directly from Discrete Choice Experiments (DCEs) and activity-based costing logs,
  - **Mixed action types and counterfactual uncertainty:** Native categorical action bundles alongside doubly robust and conformal intervals around counterfactual risk reductions.

## Quick Verification

```powershell
# 1. Lean 4 formal proofs (leanprover/lean4:v4.36.0)
Set-Location theory/lean4
lake build
lake env leanchecker CapreFormal
Set-Location ../..

# 2. Python package tests, vignettes, and tutorial JSON export
$env:PYTHONPATH = "python/src"
python -m unittest discover -s python/tests -v
python python/vignettes/v01_getting_started.py
python python/vignettes/v02_superlearner_model_dependence.py
python python/vignettes/build_python_pdf_vignette.py
python scripts/export_tutorial_data.py

# 3. CRAN R package build & check (use R.exe in PowerShell)
R.exe CMD build r
R.exe CMD check --as-cran capre_0.3.0.9000.tar.gz

# 4. Rebuild classroom kit (PDFs, R/Python lab smoke tests, provenance & ZIP) and verify contracts
python scripts/package_classroom_kit.py
python scripts/verify_all_contracts.py

# 5. Preview interactive visual primer and classroom page locally
python -m http.server 8080 --directory docs
```

## Acknowledgments

We thank [Dr. Imran Sarmad](https://www.linkedin.com/in/dr-imran-sarmad/) for suggesting that we test whether each recommended action holds up across a small set of rival causal graphs supplied by domain experts. This check keeps causal identification separate from statistical estimation and involves no causal discovery. This site was built and maintained - by Alex Steele. 
