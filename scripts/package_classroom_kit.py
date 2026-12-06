"""Rebuild the CAPRE classroom kit from the repository, test the two offline labs, and publish the ZIP."""

import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BUILDER = "scripts/package_classroom_kit.py"
KIT = ROOT / "docs/classroom"
DOWNLOADS = KIT.parent / "downloads"
ARCHIVE = DOWNLOADS / "capre-classroom-kit.zip"
MIBIN = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/MiKTeX/miktex/bin/x64"
R_CANDIDATES = (
    Path(r"C:\Program Files\R\R-4.6.1\bin\x64\Rscript.exe"),
    Path(r"C:\Program Files\R\R-4.5.3\bin\x64\Rscript.exe"),
    Path(r"C:\PROGRA~1\R\R-45~1.2\bin\x64\Rscript.EXE"),
)
R_MODULES = ("capre.R", "superlearner.R", "datasets.R", "plot.R")
PY_MODULES = ("__init__.py", "credence.py", "datasets.py", "navigator.py", "scm.py",
              "solver.py", "spec.py", "superlearner.py")
AUTHORED = (
    "README.md", "index.html", "slides.tex", "concept-sheet.tex",
    "figures/teaching-dag.tex", "figures/teaching-dag-standalone.tex", "figures/six-cases.tex",
    "data/workshop-design.json",
    "r-workshop/class-lab.R", "r-workshop/capre-exercise.R", "r-workshop/design.R",
    "r-workshop/student-worksheet.Rmd",
    "python-workshop/class_lab.py", "python-workshop/capre_exercise.py", "python-workshop/class_design.py",
    "python-workshop/plot_counts.py", "python-workshop/student_workshop.ipynb",
    "instructor/educator-guide.tex", "instructor/references.bib",
    "instructor/r-solutions.Rmd", "instructor/python_solutions.ipynb",
)
DOCUMENTS = ("slides", "concept-sheet", "instructor/educator-guide")
FIGURE = "figures/teaching-dag"
NUMBERS = "figures/lab-numbers.tex"
COHORT, KEY = "data/credit-underwriting-cohort.csv", "data/oracle-answer-key.csv"
GENERATED = (COHORT, KEY, NUMBERS, FIGURE + ".pdf", FIGURE + ".svg", *(name + ".pdf" for name in DOCUMENTS))
WORKSHEETS = ("r-workshop/student-worksheet.Rmd", "instructor/r-solutions.Rmd",
              "python-workshop/student_workshop.ipynb", "instructor/python_solutions.ipynb")
ORIGINS = {"LICENSE": "LICENSE",
           **{f"r-workshop/R/{n}": f"r/R/{n}" for n in R_MODULES},
           **{f"python-workshop/capre/{n}": f"python/src/capre/{n}" for n in PY_MODULES}}
PAYLOAD = sorted((*AUTHORED, *GENERATED, *ORIGINS))
# The builder states the modes and the recording counts itself, so a rename in the labs fails the build.
MODES = ("flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced")
RECORDING_COUNTS = {"hard_inquiries_12m", "overdraft_alerts_12m"}
# The two searches the worksheets compare: label in the case table, then (tag in lab-numbers.tex, search mode).
SEARCHES = {"prices only": ("prices", "flat_priced"), "prices and graph": ("graph", "causal_priced")}
# The lesson is written around these three files. Both languages must agree on them.
CROSSERS = {"APP-0486", "APP-0517", "APP-0584"}
LEAD = "APP-0517"
# Seconds each command-line lab may take. The provenance note quotes it.
LAB_TIMEOUT = 45
# Exercise 2 shows the package's notice that it chose a search mode. Every worksheet run must print it.
NOTICE = re.compile(r"flat_priced.+no graph")
# Python echoes the calling line under the notice. Nothing else may reach stderr.
NOTICE_LINES = re.compile(NOTICE.pattern + r"|^\s+.*\.explain\(")
# A typed number ends here: no further digit, letter or decimal part follows.
NUMBER_END = r"(?!\w|\.\d)"


def executable(name, preferred):
    candidates = (preferred,) if isinstance(preferred, Path) else tuple(preferred)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Building the kit requires {name} on PATH.")
    return found


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def copy_sources(stage):
    for name in [*AUTHORED, *ORIGINS]:
        src = ROOT / ORIGINS[name] if name in ORIGINS else KIT / name
        dest = stage / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        # Every source is text. Ship LF whatever the checkout gave, so the digests hold on a clone with autocrlf.
        dest.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))
    if set(PY_MODULES) != {p.name for p in (ROOT / "python/src/capre").glob("*.py")}:
        raise ValueError("Update the classroom manifest to include every CAPRE Python module.")
    if set(R_MODULES) != {p.name for p in (ROOT / "r/R").glob("*.R")}:
        raise ValueError("Update the classroom manifest to include every CAPRE R module.")


def generate_data(stage):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(stage / "python-workshop"))
    from class_design import DESIGN, FEATURES, simulate, split_cohort
    cohort, key = simulate(seed=20261128, gamma_u=1.0)
    expected = ["applicant_id", "oracle_risk_factual", "oracle_risk_silence_alarm",
                "oracle_risk_budget_bundle", "oracle_true_cost_budget_bundle"]
    if (cohort.columns.tolist() != ["applicant_id", *FEATURES, "loan_default"] or len(FEATURES) != 8
            or len(cohort) != 600 or cohort.isna().any().any() or key.columns.tolist() != expected):
        raise ValueError("Unexpected teaching cohort or oracle schema.")
    train, cases = split_cohort(cohort)
    if (set(cases.applicant_id) != set(key.applicant_id) or len(key) != DESIGN["n_flags"]
            or set(key.applicant_id) & set(train.applicant_id)
            or not (key.oracle_risk_factual > DESIGN["threshold"]).all()
            or not key.oracle_risk_factual.equals(key.oracle_risk_silence_alarm)):
        raise ValueError("The oracle does not describe precisely the flagged test applicants.")
    for name, table in ((COHORT, cohort), (KEY, key)):
        table.to_csv(stage / name, index=False, float_format="%.15g", lineterminator="\n")
    return DESIGN


def run(command, cwd, env, timeout, quiet=False, allow=None, require=None):
    start = time.perf_counter()
    result = subprocess.run(command, cwd=cwd, env=env, timeout=timeout,
                            capture_output=True, text=True, errors="replace")
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    noise = [line for line in lines if not (allow and allow.search(line))]
    if result.returncode or (quiet and noise):
        raise RuntimeError(f"{Path(command[0]).name} in {cwd.name}\n{result.stdout[-3500:]}\n{result.stderr[-2000:]}")
    if require and not any(require.search(line) for line in lines):
        raise RuntimeError(f"{Path(command[0]).name} in {cwd.name} did not print a line matching {require.pattern!r}.")
    return time.perf_counter() - start


def check_graph(stage):
    """The drawing must show the arrows that the package reads from the DAGitty text."""
    from class_design import DAG
    text = set(DAG.edges)
    source = (stage / (FIGURE + ".tex")).read_text(encoding="utf-8")
    drawn = re.findall(r"^\\dagedge(?:\[[^\]]*\])?\{(\w+)\}\{(\w+)\}", source, re.M)
    if len(drawn) != len(set(drawn)) or set(drawn) != text:
        raise ValueError(f"{FIGURE}.tex and the DAGitty text differ: {sorted(set(drawn) ^ text)}")
    return len(DAG.nodes), len(text)


def check_page(stage, design):
    """The classroom page and the README type the cutoff, the budget and the cohort sizes by hand. They must match the design."""
    page = re.sub(r"<style>.*?</style>", "", (stage / "index.html").read_text(encoding="utf-8"), flags=re.S)
    typed = set(re.findall(r"(?<![\w.])\d+\.\d+" + NUMBER_END, page))
    if typed != {f"{design['threshold']:.2f}", f"{design['budget']:g}"} or f"{design['n_applicants']} simulated" not in page:
        raise ValueError(f"index.html and the design disagree on the cutoff, the budget or the cohort size: {sorted(typed)}")
    readme = (stage / "README.md").read_text(encoding="utf-8")
    stated = (f"cutoff of {design['threshold']:.2f}", f"cohort of {design['n_applicants']} files",
              f"first {design['n_train']} rows", f"last {design['n_applicants'] - design['n_train']}")
    # Each phrase must end where its number ends, so "last 1200" or "cutoff of 0.185" does not pass.
    missing = [phrase for phrase in stated if not re.search(re.escape(phrase) + NUMBER_END, readme)]
    if missing:
        raise ValueError(f"README.md and the design disagree. It should say: {missing}")


def compile_figure(stage, env):
    latex = executable("pdflatex", MIBIN / "pdflatex.exe")
    cairo = executable("pdftocairo", MIBIN / "pdftocairo.exe")
    folder, name = (stage / FIGURE).parent, Path(FIGURE).name
    run([latex, "-interaction=nonstopmode", "-halt-on-error", "-jobname=" + name, name + "-standalone.tex"],
        folder, env, 90)
    run([cairo, "-svg", name + ".pdf", name + ".svg"], folder, env, 60)
    print(f"{name}.pdf and {name}.svg: one drawing, checked against the DAGitty text.", flush=True)


def compile_pdfs(stage, env):
    latex = executable("pdflatex", MIBIN / "pdflatex.exe")
    bibtex = executable("bibtex", MIBIN / "bibtex.exe")
    for document in DOCUMENTS:
        folder, name = (stage / document).parent, Path(document).name
        if (folder / "references.bib").is_file():
            # Prepare the readings before the two LaTeX passes. Both read the final bibliography.
            (folder / (name + ".aux")).write_text(
                "\\relax\n\\citation{*}\n\\bibstyle{plain}\n\\bibdata{references}\n", encoding="ascii")
            run([bibtex, name], folder, env, 45)
        for _ in range(2):
            run([latex, "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], folder, env, 90)
        log = (folder / (name + ".log")).read_text(encoding="utf-8", errors="replace")
        if re.search(r"Overfull \\[hv]box|undefined (references|citations)|"
                     r"(Citation|Reference) .+ undefined|Rerun to get", log, re.IGNORECASE):
            lines = [s for s in log.splitlines() if re.search(r"Overfull|undefined|Rerun to get", s, re.I)]
            raise ValueError(f"{name} did not pass typesetting checks:\n" + "\n".join(lines))
        pages = re.search(r"\((\d+) pages?,", log)
        if not pages:
            raise ValueError(f"{name}.pdf was not written.")
        print(f"{name}.pdf: {pages.group(1)} pages, two passes, clean references and boxes.", flush=True)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def read_flag(cell):
    """A true or false cell, as R or Python writes it. An empty or misspelled cell is an error, not a quiet false."""
    if cell.lower() not in ("true", "false"):
        raise ValueError(f"Expected true or false in a lab table, found {cell!r}.")
    return cell.lower() == "true"


def verify_labs(stage, work, design, env):
    rscript = executable("Rscript", R_CANDIDATES)
    jobs = [
        ("R", [rscript, "--vanilla", str(stage / "r-workshop/class-lab.R")], "comparison.png"),
        ("Python", [sys.executable, "-B", str(stage / "python-workshop/class_lab.py")], "comparison.png"),
    ]
    key = {row["applicant_id"]: row for row in read_csv(stage / KEY)}
    factual = {row["applicant_id"]: row for row in read_csv(stage / COHORT)}
    n = len(key)
    results = {}
    for language, command, plot in jobs:
        scratch = work / ("run-" + language)
        scratch.mkdir()
        elapsed = run(command, scratch, env, timeout=LAB_TIMEOUT, quiet=True)
        output = scratch / "output"
        table = read_csv(output / "summary.csv")
        details = read_csv(output / "plans.csv")
        fixed = read_csv(output / "fixed-plans.csv")
        cases = read_csv(output / "cases.csv")
        if ([row["mode"] for row in table] != list(MODES) or len(details) != n * len(MODES)
                or {(r["applicant_id"], r["mode"]) for r in details} != {(i, m) for i in key for m in MODES}
                or not (output / plot).stat().st_size):
            raise ValueError(f"Incomplete {language} workshop results.")
        by_mode = {row["mode"]: row for row in table}
        for row in table:
            counted = sum(int(row[k]) for k in ("model_flips", "already_below", "no_option"))
            if counted != n or int(row["n_flagged"]) != n or int(row["already_below"]) != 0:
                raise ValueError(f"Incorrect {language} denominator for {row['mode']}.")
        if (int(by_mode["flat_priced"]["recording_plans"]) < 1
                or int(by_mode["flat_priced"]["oracle_recourse"]) != 0
                or int(by_mode["causal_priced"]["oracle_recourse"]) < 1):
            raise ValueError(f"{language} did not separate silencing the alarm from budget-valid causal recourse.")
        recording_plans = dict.fromkeys(MODES, 0)
        for row in details:
            actions = json.loads(row["actions"])
            if bool(actions) != (row["status"] == "flip"):
                raise ValueError(f"{language} action and status disagree.")
            before = float(key[row["applicant_id"]]["oracle_risk_factual"])
            if abs(float(row["oracle_before"]) - before) > 1e-10:
                raise ValueError(f"{language} true risk before the plan differs from the answer key.")
            recording_edit = set(actions) & RECORDING_COUNTS
            if read_flag(row["recording_edit"]) != bool(recording_edit):
                raise ValueError(f"{language} mislabeled which plans edit a recording count.")
            recording_plans[row["mode"]] += bool(recording_edit)
            if not actions:
                if read_flag(row["oracle_recourse"]):
                    raise ValueError(f"{language} credited recourse to a file with no plan.")
                continue
            adjusted = float(row["model_after"]) + 0.5 * float(row["model_disagreement"])
            if (float(row["model_before"]) <= design["threshold"] or adjusted > design["threshold"] + 1e-10
                    or not 1 - 1e-9 <= float(row["overlap_ess"]) <= design["n_train"] + 1e-9):
                raise ValueError(f"{language} returned an invalid model flip or overlap score.")
            if recording_edit and row["mode"] in ("flat_locked_priced", "causal_priced"):
                raise ValueError(f"{language} searched outside the ancestor gate.")
            if row["mode"] != "flat_unpriced" and float(row["search_cost"]) > design["budget"] + 1e-9:
                raise ValueError(f"{language} exceeded the search budget.")
            after = float(row["oracle_after"] or "nan")
            true_cost = float(row["true_cost"])
            if len(recording_edit) == len(actions) and abs(after - before) > 1e-10:
                raise ValueError(f"{language} attributed a causal effect to a plan that only edits recording counts.")
            qualifies = math.isfinite(after) and before > design["threshold"] >= after and true_cost <= design["budget"]
            if read_flag(row["oracle_recourse"]) != qualifies:
                raise ValueError(f"{language} misgraded a selected plan.")
        if any(int(by_mode[mode]["recording_plans"]) != recording_plans[mode] for mode in MODES):
            raise ValueError(f"{language} summary miscounts the plans that edit a recording count.")
        if (len(fixed) != 2*n or {(r["applicant_id"], r["plan"]) for r in fixed} !=
                {(i, p) for i in key for p in ("budget_bundle", "silence_alarm")}):
            raise ValueError(f"Incomplete {language} fixed-plan audit.")
        for row in fixed:
            truth = key[row["applicant_id"]]
            expected = float(truth["oracle_risk_" + row["plan"]])
            if abs(float(row["oracle_after"]) - expected) > 1e-10:
                raise ValueError(f"{language} oracle action mismatch.")
            if row["plan"] == "budget_bundle":
                cost = float(truth["oracle_true_cost_budget_bundle"])
                qualifies = (float(truth["oracle_risk_factual"]) > design["threshold"] >= expected
                             and cost <= design["budget"])
                if (abs(float(row["true_cost"]) - cost) > 1e-9
                        or read_flag(row["oracle_recourse"]) != qualifies):
                    raise ValueError(f"{language} failed the matched budget-bundle audit.")
            elif read_flag(row["oracle_recourse"]):
                raise ValueError(f"{language} credited recourse to the plan that only silences the alarm.")
        check_lesson(language, cases, details, design, factual)
        results[language] = {"summary": table, "plans": details, "fixed": fixed, "cases": cases}
        print(f"{language}: {elapsed:.2f} s from a fresh working directory, {len(details)} decisions.", flush=True)
        for row in cases:
            after = "" if row["verdict"] == "no plan found" else f"{float(row['true_after']):.3f}"
            print(f"  {row['applicant_id']}  {row['search']:<17}{row['plan']:<52}"
                  f"true {float(row['true_before']):.3f} to {after:<6} {row['verdict']}", flush=True)
    return results


def describe_plan(file, actions):
    """Word a plan as the case tables do. The builder words it on its own, as a check on both labs."""
    parts = []
    for name, target in actions.items():
        column = re.sub(r"_(usd|12m)$", "", name).replace("_", " ")
        unit = " USD" if name.endswith("_usd") else ""
        parts.append(f"{column} {float(file[name]):g} to {float(target):g}{unit}")
    return " and ".join(parts)


def check_lesson(language, cases, plans, design, factual):
    """Each language must show, on its own run, the facts the slides and guides state."""
    cutoff, ids = design["threshold"], {row["applicant_id"] for row in plans}
    if {(r["applicant_id"], r["search"]) for r in cases} != {(i, s) for i in ids for s in SEARCHES} or len(cases) != 2 * len(ids):
        raise ValueError(f"{language} case table does not hold one row per file and search.")
    by_plan = {(r["applicant_id"], r["mode"]): r for r in plans}
    for row in cases:
        mode = SEARCHES[row["search"]][1]
        plan = by_plan[row["applicant_id"], mode]
        found = plan["status"] == "flip"
        if found != (row["verdict"] != "no plan found"):
            raise ValueError(f"{language} case table and plans disagree on {row['applicant_id']}.")
        # A row with no plan still shows the score and the true risk before, so those are checked for every row.
        pairs = [("score_before", "model_before"), ("true_before", "oracle_before")]
        if found:
            pairs += [("score_after", "model_after"), ("true_after", "oracle_after")]
        if any(abs(float(row[a]) - float(plan[b])) > 1e-12 for a, b in pairs):
            raise ValueError(f"{language} case table does not grade the selected plan for {row['applicant_id']}.")
        if not found:
            continue
        file = factual[row["applicant_id"]]
        text = describe_plan(file, json.loads(plan["actions"]))
        # Only the search with the graph has equations, so only its plans move a balance.
        moved = any(abs(float(row[a]) - float(file[b])) > 1e-9
                    for a, b in (("util_after", "revolving_util_pct"), ("cushion_after", "cushion_months")))
        if row["plan"] != text or moved != (mode == "causal_priced"):
            raise ValueError(f"{language} case table misstates the plan or the balances for {row['applicant_id']}.")
        before, after = float(row["true_before"]), float(row["true_after"])
        if after == before:
            verdict = "no change"
        elif after > cutoff:
            verdict = "lower, still above the cutoff"
        else:
            verdict = "truly under the cutoff"
        if row["verdict"] != verdict or after > before:
            raise ValueError(f"{language} verdict is wrong for {row['applicant_id']}.")
    cheap = [r for r in cases if r["search"] == "prices only" and r["verdict"] != "no plan found"]
    graph = [r for r in cases if r["search"] == "prices and graph"]
    def number(rows, name):
        return [float(r[name]) for r in rows]

    if not cheap or any(r["verdict"] != "no change" for r in cheap):
        raise ValueError(f"{language}: a plan from the search without the graph changed true risk.")
    if any(r["verdict"] == "no plan found" for r in graph) or len(graph) != len(ids):
        raise ValueError(f"{language}: the graph-aware search did not flip every score.")
    score_drop = [b - a for b, a in zip(number(graph, "score_before"), number(graph, "score_after"))]
    true_drop = [b - a for b, a in zip(number(graph, "true_before"), number(graph, "true_after"))]
    crossed = {r["applicant_id"] for r in graph if float(r["true_after"]) <= cutoff}
    started_low = {r["applicant_id"] for r in graph if float(r["score_before"]) < float(r["true_before"])}
    if min(true_drop) <= 0 or crossed != CROSSERS:
        raise ValueError(f"{language}: true risk did not fall for all six, or {sorted(crossed)} crossed.")
    if any(s <= t for s, t in zip(score_drop, true_drop)) or started_low != ids - crossed:
        raise ValueError(f"{language}: the account of why three plans fall short does not hold.")


def write_numbers(stage, design, results, graph_size):
    """Write every number the TeX documents quote. Nothing in them is typed by hand."""
    import pandas as pd
    from class_design import split_cohort

    def two(value):
        return f"{float(value):.2f}"

    def rate(rows):
        return f"{100 * sum(int(r['loan_default']) for r in rows) / len(rows):.1f}"

    def band(low, high):
        return rate([r for r in train if low <= int(r["overdraft_alerts_12m"]) <= high])

    cohort = read_csv(stage / COHORT)
    # The labs' own split says which files train the models.
    train_ids = set(split_cohort(pd.read_csv(stage / COHORT))[0].applicant_id)
    train = [row for row in cohort if row["applicant_id"] in train_ids]
    values = {"files": len(cohort), "train": len(train), "flagged": design["n_flags"],
              "cutoff": two(design["threshold"]), "budget": f"{design['budget']:g}",
              "setup": two(design["budget_setup"]), "default-rate": rate(cohort),
              "alerts-low": band(0, 5), "alerts-mid": band(6, 9), "alerts-high": band(10, 99),
              "nodes": graph_size[0], "arrows": graph_size[1], "lead": LEAD}
    ids = sorted({row["applicant_id"] for row in results["R"]["cases"]})
    factual = {row["applicant_id"]: row for row in cohort}
    for language, tag in (("R", "R"), ("Python", "Py")):
        plans = {(r["applicant_id"], r["mode"]): r for r in results[language]["plans"]}
        values[f"{tag}:locked:flips"] = next(int(r["model_flips"]) for r in results[language]["summary"]
                                             if r["mode"] == "flat_locked_priced")
        for search, (short, mode) in SEARCHES.items():
            rows = [r for r in results[language]["cases"] if r["search"] == search]
            found = [r for r in rows if r["verdict"] != "no plan found"]
            values.update({
                f"{tag}:{short}:flips": len(found), f"{tag}:{short}:no-plan": len(rows) - len(found),
                f"{tag}:{short}:lower": sum(float(r["true_after"]) < float(r["true_before"]) for r in found),
                f"{tag}:{short}:under": sum(r["verdict"] == "truly under the cutoff" for r in found),
                f"{tag}:{short}:recording": sum(read_flag(plans[r["applicant_id"], mode]["recording_edit"])
                                                for r in found)})
            for row in rows:
                key = f"{tag}:{short}:{row['applicant_id']}:"
                has_plan = row["verdict"] != "no plan found"
                values.update({key + "plan": row["plan"], key + "verdict": row["verdict"], key + "has-plan": int(has_plan),
                               key + "under": int(row["verdict"] == "truly under the cutoff"),
                               key + "moved": int(has_plan and row["verdict"] != "no change"),
                               key + "score-before": two(row["score_before"]), key + "true-before": two(row["true_before"])})
                if has_plan:
                    values.update({key + "score-after": two(row["score_after"]), key + "true-after": two(row["true_after"]),
                                   key + "cost": two(plans[row["applicant_id"], mode]["search_cost"]),
                                   key + "cushion-after": two(row["cushion_after"]), key + "util-after": two(row["util_after"])})
    for applicant in ids:
        for name in (c for c in factual[applicant] if c not in ("applicant_id", "loan_default")):
            values[f"file:{applicant}:{name}"] = f"{float(factual[applicant][name]):.2f}".rstrip("0").rstrip(".")
    bundle = [r for r in results["R"]["fixed"] if r["plan"] == "budget_bundle"]
    for row in bundle:
        key = f"bundle:{row['applicant_id']}:"
        values.update({key + "true-after": two(row["oracle_after"]), key + "cost": two(row["true_cost"]),
                       key + "fits": int(read_flag(row["oracle_recourse"]))})
    values["bundle:fit-count"] = sum(read_flag(row["oracle_recourse"]) for row in bundle)
    values["bundle:worst"] = two(max(float(row["oracle_after"]) for row in bundle))
    first = float(bundle[0]["true_cost"])
    values.update({"session:file": bundle[0]["applicant_id"], "session:together": two(first),
                   "session:separately": two(first + design["budget_setup"]),
                   "session:variable": two(first - design["budget_setup"]),
                   "bundle:paydown-goal": design["fixed"]["paydown_goal"],
                   "bundle:savings-goal": design["fixed"]["savings_goal"]})
    lines = ["% Written by scripts/package_classroom_kit.py from the audited lab runs. Do not edit: rebuild the kit.",
             "\\providecommand{\\lab}[1]{\\ifcsname lab:#1\\endcsname\\csname lab:#1\\endcsname"
             "\\else\\errmessage{No lab number named #1}\\fi}",
             "\\def\\labids{" + ",".join(ids) + "}"]
    lines += [f"\\expandafter\\def\\csname lab:{key}\\endcsname{{{value}}}" for key, value in sorted(values.items())]
    (stage / NUMBERS).write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    print(f"{Path(NUMBERS).name}: {len(values)} values from the lab runs.", flush=True)


def run_documents(stage, work, env):
    """Run the code of each worksheet and solutions file from its own folder, in a copy of what the ZIP ships."""
    rscript = executable("Rscript", R_CANDIDATES)
    jobs = []
    for name in WORKSHEETS:
        copy = work / ("document-" + re.sub(r"\W", "-", name))
        for item in PAYLOAD:
            (copy / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage / item, copy / item)
        source = copy / name
        text = source.read_text(encoding="utf-8")
        if source.suffix == ".Rmd":
            chunks = re.findall(r"^```\{r[^}]*\}[ \t]*\n(.*?)^```", text, re.S | re.M)
            if len(chunks) != len(re.findall(r"^```\{r", text, re.M)):
                raise ValueError(f"{name} has a code chunk that the builder could not read.")
            code = "\n".join(chunks)
            script, command = source.with_name("run-document.R"), [rscript, "--vanilla", "run-document.R"]
        else:
            cells = json.loads(text)["cells"]
            code = "\n\n".join("".join(cell["source"]) for cell in cells if cell["cell_type"] == "code")
            script, command = source.with_name("run_document.py"), [sys.executable, "-B", "run_document.py"]
        if not code.strip():
            raise ValueError(f"{name} holds no code to run.")
        script.write_text(code + "\n", encoding="utf-8")
        jobs.append((command, source.parent))
    # Each run has its own copy of the kit, so the four run side by side. The report keeps the order of WORKSHEETS.
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        timings = list(pool.map(lambda job: run(*job, env, timeout=240, quiet=True, allow=NOTICE_LINES,
                                                require=NOTICE), jobs))
    for name, elapsed in zip(WORKSHEETS, timings):
        print(f"{name}: all code ran in {elapsed:.1f} s from its own folder.", flush=True)


def write_archive(stage, target, design):
    hashes = {name: sha256(stage / name) for name in PAYLOAD}
    manifest = {
        "title": "CAPRE for the Classroom", "license": "MIT", "source": "https://github.com/andystats/capre",
        "upstream_files": ORIGINS, "builder": BUILDER, "seed": design["seed"], "gamma_u": 1,
        "cohort_rows": design["n_applicants"], "training_rows": design["n_train"], "flagged_test_rows": design["n_flags"],
        "cutoff": design["threshold"], "budget": design["budget"], "lambda_md": 0.5,
        "verification": "Two PDF passes. Four modes and matched audits in both labs, "
                        f"each within a {LAB_TIMEOUT} second limit. "
                        "Both worksheets and both solution files run top to bottom from their own folders.",
        "hash_algorithm": "SHA-256", "files": hashes,
        "manifest_digest_location": "ZIP comment, calculated over the exact bytes of provenance.json.",
    }
    write_json(stage / "provenance.json", manifest)
    digest = sha256(stage / "provenance.json")
    names = sorted([*PAYLOAD, "provenance.json"])
    # Entries sit at the ZIP root, so "Extract All" on Windows gives one folder named after the archive.
    with zipfile.ZipFile(target, "w") as archive:
        for name in names:
            info = zipfile.ZipInfo(name, (2026, 11, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (stage / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        archive.comment = f"SHA-256 provenance.json {digest}".encode("ascii")
    with zipfile.ZipFile(target) as archive:
        expected = {**hashes, "provenance.json": digest}
        actual = {p: hashlib.sha256(archive.read(p)).hexdigest() for p in archive.namelist()}
        if actual != expected or archive.comment.decode().split()[-1] != digest:
            raise ValueError("ZIP contents did not verify.")


@contextmanager
def build_directory():
    # Inherit the workspace ACL on Windows so R and MiKTeX can enter the staged kit.
    work = KIT / (".build-" + uuid.uuid4().hex)
    work.mkdir()
    try:
        yield work
    finally:
        if work.resolve().parent != KIT.resolve():
            raise RuntimeError("Unexpected staging directory.")
        shutil.rmtree(work)


def main():
    # A first run after a matplotlib install builds its font cache and says so on stderr. Build it here, before
    # the environment is copied, so the labs and worksheets (whose stderr is checked) find it ready.
    import matplotlib.font_manager  # noqa: F401
    env = {**os.environ, "LC_ALL": "C", "LC_CTYPE": "C", "LANG": "C", "PYTHONDONTWRITEBYTECODE": "1",
           "SOURCE_DATE_EPOCH": "1795824000", "FORCE_SOURCE_DATE": "1", "TZ": "UTC", "PYTHONHASHSEED": "0",
           "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "LOKY_MAX_CPU_COUNT": "1",
           "MPLBACKEND": "Agg"}
    # With this set, Python drops every assert in the solutions and they would pass unchecked.
    env.pop("PYTHONOPTIMIZE", None)
    # A caller's warning filter could hide the notice that every worksheet run must print.
    env.pop("PYTHONWARNINGS", None)
    # Run the shipped entry points against a staged, standalone copy. The published kit gets no build debris.
    with build_directory() as work:
        stage = work / ARCHIVE.stem
        copy_sources(stage)
        design = generate_data(stage)
        check_page(stage, design)
        graph_size = check_graph(stage)
        results = verify_labs(stage, work, design, env)
        write_numbers(stage, design, results, graph_size)
        compile_figure(stage, env)
        compile_pdfs(stage, env)
        run_documents(stage, work, env)
        zipped = work / ARCHIVE.name
        write_archive(stage, zipped, design)
        for name in [*GENERATED, *ORIGINS, "provenance.json"]:
            source, dest = stage / name, KIT / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists() or source.read_bytes() != dest.read_bytes():
                os.replace(source, dest)
        DOWNLOADS.mkdir(exist_ok=True)
        os.replace(zipped, ARCHIVE)
    print(f"{ARCHIVE.name}: {len(PAYLOAD) + 1} files, SHA-256 {sha256(ARCHIVE)}")


if __name__ == "__main__":
    main()
