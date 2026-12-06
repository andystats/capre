# CAPRE for the Classroom

The search lowered the score. Did it lower the risk?

The workshop follows six loan files that a lender's model scores above its cutoff of 0.18. Students run a search for a cheap way back under the cutoff: once with prices only, and once with the lender's causal graph. They open an answer key last and see what each plan did to the applicant's true risk. The cohort of 600 files is simulated, which is why an answer key exists. The workshop takes about 90 minutes at the keyboard, in R or Python.

## Start here

1. Extract the whole ZIP. Windows "Extract All" makes one folder named after the ZIP. With `unzip`, name the folder yourself: `unzip capre-classroom-kit.zip -d capre-classroom-kit`.
2. Open `index.html` for a one-page overview.
3. Project [slides.pdf](slides.pdf) and print [concept-sheet.pdf](concept-sheet.pdf) for each student.
4. Have students open one worksheet and run it from top to bottom.

| Track | Worksheet | Needs |
| :-- | :-- | :-- |
| R | `r-workshop/student-worksheet.Rmd`, opened in RStudio | R with the `jsonlite` package |
| Python | `python-workshop/student_workshop.ipynb`, opened in Jupyter | Python 3.10 or newer with NumPy, pandas, scikit-learn 1.3 or newer, threadpoolctl 3 or newer and matplotlib 3.5 or newer |

To install what a fresh machine lacks:

```r
install.packages("jsonlite")
```

```sh
python -m pip install numpy pandas "scikit-learn>=1.3" "threadpoolctl>=3" "matplotlib>=3.5" jupyter
```

The kit carries its own copy of the CAPRE source for both languages, so there is no package to install. The Python command-line lab runs without matplotlib and Jupyter. Only the notebooks need them.

## The three exercises

| Exercise | Students do | Students see |
| :-- | :-- | :-- |
| 1. Read the graph | Read the graph into the package and ask which columns have a path of arrows to default. | Overdraft alerts predict default and cannot change it. |
| 2. Search twice | Run the package's search with a price table. Run it again with the graph added. | Without the graph the plan mutes alerts. With it the plan moves a cause and a balance responds. |
| 3. Open the key | Compare each plan with the applicant's true risk. | Which plans lowered true risk, and why some still fall short of the cutoff. |

Every code chunk runs as written. Each exercise starts with a prediction and ends with questions. Four optional extensions follow: (A) a higher price for the recording counts, (B) a shared banking session, (C) model disagreement and local support, (D) a cohort without confounded levers.

## For instructors

The folder `instructor/` holds the [educator guide](instructor/educator-guide.pdf) and the worked solutions for both languages. The guide has the lesson plan, the results for both tracks, and answer notes. The solutions check every number they quote.

To make a copy for students who should not see the answers, delete `instructor/`, `slides.pdf`, `slides.tex` and `figures/lab-numbers.tex`. Slides 10 to 12 and the numbers file show the results of exercise 3. `concept-sheet.tex` reads the numbers file, so it does not compile in that copy: hand out `concept-sheet.pdf` as it is. The answer key, `data/oracle-answer-key.csv`, stays in `data/` because exercise 3 opens it. Ask students to leave it closed until then.

## Command-line labs

Each track has a lab that runs every search for the six files, grades the plans against the answer key, and writes the results to a folder.

```sh
cd r-workshop
Rscript class-lab.R output
```

```sh
cd python-workshop
python class_lab.py --output-dir output
```

| File | What it holds |
| :-- | :-- |
| `summary.csv` | One row for each of the four search modes: how many scores crossed the cutoff, how many plans changed a recording count, and how many gave real recourse. |
| `plans.csv` | One row for each file and search mode: the plan, its cost, the score before and after, and the true risk before and after. |
| `cases.csv` | The six-case table from exercise 3: one row for each file and for each of the two searches the worksheet compares. |
| `fixed-plans.csv` | The two plans the lender wrote down in advance, graded for each file. |
| `comparison.png` | A chart of score crossings and real recourse by search mode. |

`run_capre_exercise()` in `capre-exercise.R` and `capre_exercise.py` reruns the whole analysis under other settings. It leaves the packaged data untouched.

| Argument | What it changes |
| :-- | :-- |
| `recording_price` | The price the search pays to change a recording count (extension A). |
| `gamma_u` | How strongly hidden distress reaches the levers and the balances. Any value other than 1 builds a new cohort with its own answer key (extension D). |
| `price_noise_sd` | Noise in the prices the search is quoted. The grading keeps the reference prices. |
| `lambda_md` | The penalty for disagreement among the learners. |
| `seed` | The cohort, the cross-validation folds and the price noise. |

## The data

`data/credit-underwriting-cohort.csv` has one row for each applicant. The first 480 rows train the models. The six files the workshop follows are the first six of the last 120 with low paydown, low savings, few extra work hours and many overdraft alerts (the `flag` rule in `data/workshop-design.json`). The models score all six above the cutoff.

| Column | Meaning | Role |
| :-- | :-- | :-- |
| `applicant_id` | File identifier, `APP-0001` to `APP-0600` | |
| `credit_history_years` | Age of the oldest credit line | Locked history |
| `auto_paydown_usd` | Automatic monthly card paydown | Lever |
| `savings_transfer_usd` | Automatic monthly transfer to savings | Lever |
| `extra_work_hours` | Extra weekly work hours | Lever |
| `revolving_util_pct` | Card utilization, in percent | Locked balance |
| `cushion_months` | Cash cushion, in months of expenses | Locked balance |
| `hard_inquiries_12m` | Hard credit inquiries in the last 12 months | Recording count |
| `overdraft_alerts_12m` | Overdraft alerts in the last 12 months | Recording count |
| `loan_default` | 1 if the loan defaulted within 12 months | Outcome |

Hidden distress is not in the file. It drives the levers, the balances, the recording counts and default. In this simulator the two recording counts have no effect on default by construction. Real overdraft alerts are not inert: a [UK Financial Conduct Authority field study](https://www.fca.org.uk/publications/occasional-papers/occasional-paper-no-36-sending-out-sms-impact-automatically-enrolling-consumers-overdraft-alerts) found that automatic text alerts cut overdraft charges.

`data/oracle-answer-key.csv` gives each flagged applicant's true risk as recorded, after each of the lender's two fixed plans, and the true cost of the larger plan. `data/workshop-design.json` holds the graph as DAGitty text, the prices, the simulator's coefficients, the cutoff and the budget.

## File map

- `index.html`: a one-page overview. It is also the classroom page of the CAPRE site.
- `slides.tex`, `slides.pdf`: the lecture deck. Discussion prompts are in the source as speaker notes.
- `concept-sheet.tex`, `concept-sheet.pdf`: the student guide, with the graph, the core ideas and the formulas for the extensions.
- `figures/teaching-dag.tex`: the drawing of the graph. `teaching-dag-standalone.tex` wraps it for export to `teaching-dag.pdf` and `teaching-dag.svg`.
- `figures/six-cases.tex`: the chart of the six cases used on the slides and in the educator guide.
- `figures/lab-numbers.tex`: every number the three TeX documents quote, written by the kit builder from the lab runs. Do not edit it by hand.
- `data/`: the cohort, the answer key and the design file described above.
- `r-workshop/`: `student-worksheet.Rmd`, the lab (`class-lab.R`), the scenario function (`capre-exercise.R`), the simulator (`design.R`) and a copy of the CAPRE R source in `R/`.
- `python-workshop/`: `student_workshop.ipynb`, the lab (`class_lab.py`), the scenario function (`capre_exercise.py`), the simulator (`class_design.py`), a chart writer (`plot_counts.py`) and a copy of the CAPRE Python source in `capre/`.
- `instructor/`: `educator-guide.tex` and its PDF, `references.bib`, `r-solutions.Rmd` and `python_solutions.ipynb`.
- `LICENSE`: the MIT terms. `provenance.json` lists the SHA-256 digest of every file in the kit and the sources of the copied CAPRE code.

## Rebuild

The kit is built by one script in the [CAPRE repository](https://github.com/andystats/capre), `scripts/package_classroom_kit.py`. The script is not part of the kit. From the repository root:

```sh
python scripts/package_classroom_kit.py
```

It needs R, Python with the packages listed above, pdfLaTeX, BibTeX and `pdftocairo`. It regenerates the data, runs both labs and every worksheet, checks the drawing against the graph text, writes `figures/lab-numbers.tex`, compiles the PDFs and writes the ZIP. It stops if a lab, a worksheet or one of the lesson's facts fails.

To change a slide or a page, edit the `.tex` file and rerun the builder. To compile one document by hand from the kit folder:

```sh
pdflatex slides.tex
pdflatex slides.tex
pdflatex concept-sheet.tex
pdflatex concept-sheet.tex

cd instructor
pdflatex educator-guide.tex
bibtex educator-guide
pdflatex educator-guide.tex
pdflatex educator-guide.tex

cd ../figures
pdflatex -jobname=teaching-dag teaching-dag-standalone.tex
pdftocairo -svg teaching-dag.pdf teaching-dag.svg
```
