# CAPRE for the Classroom

Can a lower default risk score buy a safer loan for the same household? In this workshop of about 90 minutes, students compare a cut in banking-app overdraft alert and bureau inquiry counts with a joint household budget restructuring session. They fit cash-flow underwriting models to 600 synthetic loan files (9.8% default rate, 0.18 approval cutoff), save their predictions, and open a separate simulator answer key. All prices are in simulated borrower effort units. Most of the session is hands-on coding in R or Python, with a few short calculations.

## Before class

Extract the whole ZIP and start in the extracted folder. In the repository, the same starting folder is `docs/classroom/`. Use the [educator guide](study-guide.pdf) for the lesson plan and [slides](slides.pdf) for projection. Give students the [concept sheet](concept-sheet.pdf), which defines the terms and lists the formulas. During the first four exercises, give students the worksheet and cohort. Reveal the oracle key in exercise 5. The command-line labs perform the same sequence automatically and write their comparison at the end.

The session runs in this order: the flagged applicant, overdraft-alert and inquiry shortcuts, the graph and mediator response, shared setup effort, model dependence and overlap, paired coding, and the oracle audit. With less time, distribute the fitted summaries and work the first price example at the board.

## Key terms

- **Goodhart's law.** When a measure becomes a target, it ceases to be a good measure.
- **Silencing the alarm (the Goodhart trap).** A search lowers a fitted score by editing a recorded count that has no directed path to the outcome, such as muting overdraft alerts. The score falls and the risk under intervention does not. The cobra story is the familiar parallel: a bounty on dead cobras is said to have led people to breed them.
- **Classifier flip.** The fitted score crosses the cutoff.
- **Recourse.** The applicant's risk under intervention crosses the cutoff at a cost inside the budget.
- **Ancestor.** A feature with a directed path into the outcome. The causal modes allow only ancestors as levers.
- **Identifiable.** A causal quantity that can be written using only the distribution of measured variables. Hidden distress points into every lever and into default here, so no adjustment is possible and the oracle key supplies the comparison.

The concept sheet gives each definition with its formula: the adjustment formula, the effort cost $`C=K+\sum_j c_j^{\pm}|\delta_j|^{\gamma_j}`$, the decision rule $`\hat p+\lambda_{\mathrm{MD}}\sigma_{\mathrm{MD}}\le 0.18`$ and the Kish effective sample size.

## R quick start

From the kit folder, run the following in a terminal.

```sh
cd r-workshop
Rscript class-lab.R output
```

Use standard R with `stats`, `splines`, the base graphics device and `jsonlite`. CAPRE source is included. If this machine lacks `jsonlite`, install it once with `install.packages("jsonlite")`. In RStudio open `student-worksheet.Rmd` and run the chunks from the workshop directory. Knitting to HTML is optional and uses the usual R Markdown tools.

```r
source("class-lab.R")
summary_table <- run_class_lab(output_dir = "output")
print(summary_table)
source("capre-exercise.R")
higher_price <- run_capre_exercise(proxy_cost = 1.60)
higher_price$summary
```

## Python quick start

From the kit folder, run the following in a terminal.

```sh
cd python-workshop
python class_lab.py --output-dir output
```

Use Python 3.10 or newer with NumPy, pandas and scikit-learn 1.3 or newer. To supply them to a fresh environment, run `python -m pip install numpy pandas "scikit-learn>=1.3"`. These are the only analysis dependencies to install directly. The PNG writer uses NumPy and the standard library. In an existing Jupyter environment open `student_workshop.ipynb` with the workshop directory as the kernel working directory.

```python
from class_lab import run_class_lab
from capre_exercise import run_capre_exercise

summary_table = run_class_lab("output")
print(summary_table)
higher_price = run_capre_exercise(proxy_cost=1.60)
print(higher_price["summary"])
```

## What enters the analysis

The seed is 20261128. Sort by ID, train on the first 480 rows and reserve the last 120 for testing. Among those 120, take the first six by ID with automated paydown at most 125 USD, savings transfer at most 125 USD, extra work hours at most 6, and at least 7 overdraft alerts. This classroom flag uses cash-flow underwriting observations available before knowing 12-month loan performance. All six start above the 0.18 default risk score cutoff on both ensembles and on the oracle.

The columns of `data/credit-underwriting-cohort.csv` appear in this order.

- `applicant_id` is a loan-file identifier, `APP-0001` through `APP-0600`. It determines the split.
- `credit_history_years` is baseline age of the oldest credit line in years. It is calendar-locked over the short counseling horizon.
- `auto_paydown_usd` is automated monthly revolving principal paydown in USD, from 0 to 600 in 25 USD steps.
- `savings_transfer_usd` is automated monthly emergency-reserve transfer in USD, from 0 to 500 in 25 USD steps.
- `extra_work_hours` is verified additional weekly work hours, from 0 to 16 in 1-hour steps.
- `revolving_util_pct` is endogenous revolving card utilization percentage, an underwriting mediator of principal paydown, work hours and credit history.
- `cushion_months` is endogenous liquid reserve cushion in months of core expenses. Higher values lower default risk in the generator.
- `hard_inquiries_12m` counts 12-month credit-bureau rate-shopping inquiries.
- `overdraft_alerts_12m` counts 12-month banking-app overdraft alerts.
- `loan_default` is the observed binary 12-month loan default outcome, coded 1 for default and 0 otherwise (59 defaults across 600 files, or 9.8%).

The eight predictors run from `credit_history_years` through the two recording counts. The first six are observed causal ancestors in the supplied graph. Credit history, revolving utilization and reserve cushion enter prediction while locked against direct intervention. Latent cash-flow distress and unit-level default probabilities are absent from the cohort.

## Compare the four searches

Each lab fits two three-fold SuperLearners to the training rows and fits linear structural equations there. Each solver searches single actions and pairs with up to three prioritized levers for pairs. The output retains its first ranked proposal. A search that finds no acceptable proposal counts as `no_option`.

- `flat_unpriced` edits any predictive input. Its search cost is the sum of absolute changes in training SDs and it ignores the 3.5-unit effort budget. It can propose a direct change to a locked underwriting balance.
- `flat_priced` (cost-only search) locks credit history and both underwriting balances, charges directional prices, and scores all eight predictors. Muting cheap overdraft alerts or inquiries can imitate a liquid household on that fitted surface.
- `flat_locked_priced` excludes both overdraft alerts and inquiries and scores the six observed ancestors. It holds each unedited predictor at its factual value, starving upstream cash-flow levers of their mediated effect through utilization and cushion.
- `causal_priced` allows the same direct actions and recomputes affected descendants. It retains each applicant's fitted residual as parent levers change and clips propagated mediators to the training range.

In this simulator, hidden cash-flow distress drives overdraft alerts, bureau inquiries and default risk, while the causal effect of alerts and inquiries on default is set to zero by construction. (In real banking settings, automatic overdraft alerts are not inert: a [UK Financial Conduct Authority field study](https://www.fca.org.uk/publications/occasional-papers/occasional-paper-no-36-sending-out-sms-impact-automatically-enrolling-consumers-overdraft-alerts) found that automatic SMS overdraft alerts reduced overdraft charges incurred by roughly a quarter.) Under the simulated graph, raising `proxy_cost` from 0.08 to 1.60 eliminates recording-count edits from `flat_priced` while leaving their true causal effect at zero. At price 0.08, R selects overdraft-alert edits in all six cost-only flips and Python selects overdraft-alert edits in all five of its cost-only flips, with zero qualifying as oracle recourse. Under `causal_priced`, both R and Python flip all six files without touching proxies and achieve budget-valid oracle recourse on three of the six (`APP-0486`, `APP-0517` and `APP-0584`).

## Price, dispersion and support

For an allowed change, divide its magnitude by the feature's training SD. Variable effort is the directional price times that standardized magnitude raised to the effort exponent. Initiating automated budget transfers charges a shared banking-session setup of 0.45 once across the `budget` domain (`auto_paydown_usd` and `savings_transfer_usd`). The signed square root of each variable effort gives its warped coordinate $`z_j`$. The sum of squared coordinates plus active setups recovers total effort. For `APP-0486` the joint budget session costs 2.908 versus 3.358 for two separate sessions; on `APP-0559` sharing the setup lowers effort from 3.763 to 3.313, fitting inside the 3.5 budget.

The ensemble learns nonnegative weights summing to one using out-of-fold binary log loss. The fitted default risk score uses those weights. For dispersion, CAPRE averages each learned weight with an equal share and calculates the weighted SD of learner predictions about their blended center. With the factual score above 0.18, a candidate passes the model test when its mean score plus 0.5 times its dispersion is at most 0.18. A larger penalty makes the test stricter for a fixed candidate. This spread measures sensitivity to the chosen library and has no confidence level. King and Zeng explain why counterfactual predictions away from the data admit greater model dependence; see [King and Zeng (2006)](https://doi.org/10.1093/pan/mpj004) and [van der Laan, Polley and Hubbard (2007)](https://doi.org/10.2202/1544-6115.1309).

Kish effective sample size is `sum(w)^2 / sum(w^2)` for Gaussian kernel weights on regularized Mahalanobis distance from the candidate to the training profiles. Concentration on one applicant gives ESS near one. Uniform weights across all 480 training applicants give ESS 480. A common rescaling cancels, so a large value alone cannot establish proximity or unconfoundedness. Compare profiles within the same feature set and kernel settings. The default lab reports ESS without applying a minimum.

R uses a main-effects logistic model, ridge interactions, a spline model and a quantile smoother. Python uses penalized interactions, an additive spline model, boosted trees (36 iterations) and a regularized random forest (24 trees) for classroom speed. The implementations also use different covariance regularization and kernel bandwidth conventions. Compare actions, denominators and the shared truth. Numerical scores and ESS can differ by language or package version.

## Read the results

The output directory contains the following four files. Supplying a different directory keeps a previous run available.

- `summary.csv` gives the number of flags, model flips, initial scores at or below cutoff, searches with no proposal, plans with a proxy edit, infeasible plans and budget-valid oracle recourse. Median disagreement and ESS summarize returned proposals. An empty median means the mode returned none.
- `plans.csv` has one row per flagged applicant and mode (24 rows). It records the actual action targets as JSON, status, fitted default risk scores, search cost, spread and ESS. After reveal it adds factual and replayed oracle risks, reference cost, and audit indicators. A locked or forbidden edit has infinite true cost and a missing replay risk. A search with no action leaves post-action values empty.
- `fixed-plans.csv` has one row per applicant and prescribed plan (12 rows). It compares the flat eight-feature prediction for `proxy_cut` and the propagated six-feature prediction for `budget_bundle` with the corresponding key. The `model_flip` column tests the 0.18 score crossing. Check `estimated_cost` separately for these prescribed plans.
- `comparison.png` plots classifier flips and budget-valid oracle recourse by mode using all six flags. The R version uses base graphics.

### Match the action before grading it

The key contains `applicant_id`, `oracle_risk_factual`, `oracle_risk_proxy_cut`, `oracle_risk_budget_bundle`, and `oracle_true_cost_budget_bundle`. These are conditional default probabilities for that synthetic applicant and the reference effort for its prescribed bundle. The observed zero or one in `loan_default` is a single outcome realization.

The proxy cut subtracts 7 overdraft alerts and 7 hard inquiries, with a floor of zero. The budget bundle raises automated paydown to at least 300 USD and monthly reserve transfers to at least 250 USD. These values stay fixed across languages. The key is joined by ID only after prediction and search. For an optimized action, the audit takes that applicant's factual oracle log odds and adds the structural log-odds change for the action actually selected. Fixed balance disturbances and latent distress cancel in this difference. It prices this action at the reference rates.

A successful oracle crossing requires factual risk above 0.18, post-action risk at or below 0.18, and true cost at most 3.5. The prescribed budget bundle passes for four of the six flagged files (`APP-0486`, `APP-0517`, `APP-0559` and `APP-0584`). It lowers `APP-0556` and `APP-0589` below 0.06 at costs of 3.860 and 3.691, exceeding the 3.5-unit budget. Under optimized search, `causal_priced` achieves budget-valid oracle recourse on three of six files in both R and Python, whereas `flat_priced` achieves zero.

### Paired sensitivity exercises

Both exercise functions accept the same five arguments. They return the summary, optimized plan detail, and prescribed contrast detail under `summary`, `plans`, and `fixed`.

- `seed` selects the synthetic cohort, the folds and the random stream used for prices. The default with `gamma_u=1` uses the two supplied CSVs.
- `proxy_cost` changes each overdraft-alert and inquiry slope used during search. The reference audit retains 0.08; try 1.60 to see recording-count edits disappear from cost-only search.
- `gamma_u` scales how strongly latent distress influences upstream cash-flow choices and underwriting balances. A different value regenerates the cohort and its matching key in memory. At zero, distress still drives overdraft alerts, inquiries and default, leaving `APP-0584` and `APP-0589` as the two flagged test files.
- `price_noise_sd` multiplies each mutable slope or setup by its own log-normal factor with log-scale SD as specified. Hold the seed fixed to compare ratings using the same shocks. The reference budget uses unperturbed prices.
- `lambda_md` controls the margin for disagreement. Its default is 0.5. Try 0 and 1 on the same candidates.

## File map

- `index.html` is the classroom page of the CAPRE primer. Its material links also work in the extracted kit. The primer, shared site stylesheet and download navigation belong to the hosted site.
- `study-guide.tex` and `study-guide.pdf` are the editable educator guide and its printable version. `references.bib` supplies the five readings.
- `concept-sheet.tex` and `concept-sheet.pdf` are the editable student study guide: definitions and formulas for causal graphs, identifiability, Goodhart's law and the CAPRE equations.
- `slides.tex` and `slides.pdf` are the editable Beamer deck and its projection copy. Discussion prompts appear in the source as speaker notes.
- `figures/proxy-paths.drawio` is the editable teaching graph. `figures/proxy-paths.pdf` is its vector export, included by both TeX files. Open the source in diagrams.net to move boxes, edit labels or reconnect arrows.
- `data/workshop-design.json` specifies the graph, directional prices, structural coefficients, case flag, cutoffs and fixed action targets. `data/credit-underwriting-cohort.csv` and `data/oracle-answer-key.csv` hold the observations and the matched key described above.
- `r-workshop/class-lab.R` and `python-workshop/class_lab.py` run the fixed-cohort analyses. `r-workshop/design.R` and `python-workshop/class_design.py` read the shared design, generate paired simulations and replay the oracle. `python-workshop/plot_counts.py` renders the labeled count plot.
- `r-workshop/capre-exercise.R` and `python-workshop/capre_exercise.py` expose the five scenario controls. The function calls leave the packaged cohort untouched.
- `r-workshop/student-worksheet.Rmd` and `python-workshop/student_workshop.ipynb` contain the five exercises. `r-workshop/instructor-solutions.Rmd` and `python-workshop/instructor_solutions.ipynb` supply executable solutions and interpretation.
- `r-workshop/R/capre.R` implements graphs, pricing, structural propagation and search. `superlearner.R` fits the ensemble and scores overlap. `plot.R` provides graph layout and plotting helpers, and `datasets.R` contains the R package's standalone benchmark generators.
- In `python-workshop/capre/`, `__init__.py` exposes the API, `spec.py` defines graphs and prices, `scm.py` fits structural equations, `solver.py` searches for recourse, and `superlearner.py` fits ensembles and measures overlap. `datasets.py` contains standalone package benchmarks. `credence.py` and `navigator.py` are the upstream simulator and graph-import utilities.
- `LICENSE` supplies the MIT terms. `provenance.json` maps every payload file to its SHA-256 digest and identifies the upstream sources of the vendored code. The ZIP comment contains the SHA-256 of the complete manifest itself.
- The ZIP includes `package_classroom_kit.py` at its top level. In the repository the same builder lives in `scripts/`. Its inputs are the maintained teaching files and the original CAPRE sources in the [CAPRE repository](https://github.com/andystats/capre).

## Rebuild

To change the slides, the educator guide or the concept sheet, edit the `.tex` file and run the builder. It recompiles all three PDFs and writes a new ZIP, so there is no manual zipping. Frames and pages can be added or removed. From the repository root, run `python scripts/package_classroom_kit.py`. From the extracted kit folder, run `python package_classroom_kit.py`. R, the three Python analysis dependencies, pdfLaTeX and BibTeX must be available. The builder uses the specified Windows R and MiKTeX locations when present and otherwise looks on PATH.

The builder stages the sources, generates the two CSVs, compiles the three PDFs twice, checks the resulting logs, and runs both labs from fresh working directories with a 45-second limit per process. It checks each matched oracle comparison, hashes the explicit payload, and writes `capre-classroom-kit.zip` in the sibling `downloads/` folder. Sorted file names, fixed ZIP metadata and stable PDF metadata permit byte-for-byte rebuilds with the same toolchain. Edit the TeX, notebooks, or diagram source directly. The builder reads these files on each run. In the repository it refreshes vendored code from the upstream R and Python folders.

To compile the teaching documents by hand from the kit directory, use the following commands.

```sh
pdflatex -interaction=nonstopmode -halt-on-error study-guide.tex
bibtex study-guide
pdflatex -interaction=nonstopmode -halt-on-error study-guide.tex
pdflatex -interaction=nonstopmode -halt-on-error study-guide.tex
pdflatex -interaction=nonstopmode -halt-on-error slides.tex
pdflatex -interaction=nonstopmode -halt-on-error slides.tex
pdflatex -interaction=nonstopmode -halt-on-error concept-sheet.tex
pdflatex -interaction=nonstopmode -halt-on-error concept-sheet.tex
```
