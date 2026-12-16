# From a CAPRE plan to an effect estimate

CAPRE searches for plans that should bring a risk score under a cutoff. It is a tool for recourse. If your goal is to estimate an effect, such as how far injury rates would fall if the plans were followed, we suggest following the causal roadmap (Petersen and van der Laan, 2014) and estimating with targeted minimum loss-based estimation (TMLE). The graph you stated for CAPRE carries over.

| Step of the roadmap | What to use |
| :--- | :--- |
| State what you know | `capre_dag_from_daglettes()`, `capre_dag_from_tiers()` or a `dagitty` graph |
| State the question | The plan, who would follow it, and the outcome |
| Check whether the data can answer it | `capre_confounded_ancestors()` and `dagitty::adjustmentSets()` |
| Estimate | [`lmtp`](https://cran.r-project.org/package=lmtp) for plans that move a treatment from its current value, at one time point or several. [`tmle`](https://cran.r-project.org/package=tmle) and [`ltmle`](https://cran.r-project.org/package=ltmle) for treatments set to fixed values |
| Interpret | Report the interval, the overlap, and what stays unmeasured. `capre_graph_sensitivity()` compares rival graphs |

## A small example in R

Severity affects turning and injury. Turning improves tissue, and healthier tissue means fewer injuries. The question is how injury risk would change with one more turn per day.

```r
library(capre)   # development version, for capre_dag_from_daglettes()
library(lmtp)

set.seed(1)
n <- 4000
severity <- rnorm(n)
turning  <- 6 - severity + rnorm(n)
tissue   <- 0.6 * (turning - 6) + rnorm(n)
injury   <- rbinom(n, 1, plogis(-1 - 0.8 * tissue + 0.8 * severity))
icu <- data.frame(severity, turning, tissue, injury)

g <- capre_dag_from_daglettes("injury", c("severity", "turning", "tissue"),
                              c("severity -> turning", "turning -> tissue"))

capre_confounded_ancestors(g, "injury")   # nothing flagged
dagitty::adjustmentSets(capre_to_dagitty(g, as_dagitty = TRUE),
                        "turning", "injury", effect = "total")   # { severity }

one_more <- lmtp_tmle(icu, trt = "turning", outcome = "injury", baseline = "severity",
                      shift = function(data, trt) data[[trt]] + 1, mtp = TRUE, folds = 5)
as_is    <- lmtp_tmle(icu, trt = "turning", outcome = "injury", baseline = "severity",
                      shift = NULL, folds = 5)
lmtp_contrast(one_more, ref = as_is)
```

The estimate is a drop of 7.3 points (95% interval 6.1 to 8.5). The true drop in these simulated data is 7.1.

If severity were not measured, `capre_confounded_ancestors()` would flag turning and `adjustmentSets()` would return nothing. TMLE does not remove confounding by an unmeasured cause.

## Do CAPRE's plans deliver what the model promises?

The scripts here check this in the synthetic ICU benchmark, where the true effect is known. The risk model and the plans were learned on 2,800 stays and applied to 4,000 new ones. The question is how far average injury risk would fall if every new stay with a plan followed it. There were 20 cohorts at each level of confounding by severity.

| Drop in injury risk, in points | No confounding | Moderate | Strong |
| :--- | ---: | ---: | ---: |
| Truth | 15.0 | 20.0 | 24.2 |
| Model that chose the plans | 18.4 | 25.3 | 29.1 |
| TMLE, adjusting for BMI and albumin | 14.9 (19) | 23.1 (15) | 29.3 (10) |
| TMLE, adjusting for BMI, albumin and the record counts | 14.9 (19) | 20.1 (18) | 24.4 (20) |

Parentheses give the number of cohorts, out of 20, whose 95% interval covered the truth.

- **Estimate on data that did not choose the plan.** The search favors plans the model scores well, so it also favors the model's errors. Refitting the same kind of model to the new stays cut the promised drop by about 5 points on average.
- **What you adjust for matters most.** Lab and lactate counts are not levers, and they carry information about severity. Most of the gain came from adjusting for them and from the choice of learners. A plain plug-in estimate with the same learners was about as accurate as TMLE.
- **TMLE adds a confidence interval and some protection against a weaker outcome model.** With a random forest alone, it cut the plug-in's average error from 3.0, 4.5 and 5.5 points to 1.7, 1.9 and 2.4.

**Limits.** All data are simulated. The record counts explain 78% of the variation in severity, which is generous. With noise added until they explained 22%, the error under strong confounding grew from 0.2 to 4.2 points. In practice the counts would also have to be taken before the levers were set. The plans here leave out tissue tolerance, because it responds to the levers and one snapshot cannot evaluate a plan that depends on it by standard adjustment. The estimates are averages. A plan can still fail for one stay.

## Run it

| Script | What it does |
| :--- | :--- |
| `make_plans.py <plans> [cohorts]` | Simulates the cohorts, finds the plans and records their true effects |
| `estimate_effects.R <plans> <csv> [blur]` | Cross-fitted TMLE. `blur` adds noise to the record counts |
| `refit_check.py <plans> <csv>` | Scores the same plans with the same kind of model, refitted to the new stays |
| `learner_check.R <plans> <csv>` | Separates the TMLE correction from the choice of learners |
| `summarize.py` | Builds `results/summary.csv` from the two TMLE files |

`<plans>` is a folder of your choice for the simulated cohorts, which are not stored here. Each of the first, second and fourth scripts takes about 20 minutes on 30 cores. Set `R_RANGER_NUM_THREADS=1` before running the R scripts. The results here used `lmtp` 1.5.4.

## References

- Díaz, Williams, Hoffman and Schenck (2023). Nonparametric causal effects based on longitudinal modified treatment policies. *Journal of the American Statistical Association*, 118(542), 846-857. [doi:10.1080/01621459.2021.1955691](https://doi.org/10.1080/01621459.2021.1955691)
- Petersen and van der Laan (2014). Causal models and learning from data: integrating causal modeling and statistical estimation. *Epidemiology*, 25(3), 418-426. [doi:10.1097/EDE.0000000000000078](https://doi.org/10.1097/EDE.0000000000000078)
- van der Laan and Rubin (2006). Targeted maximum likelihood learning. *The International Journal of Biostatistics*, 2(1). [doi:10.2202/1557-4679.1043](https://doi.org/10.2202/1557-4679.1043)
