"""Rebuild the CAPRE classroom kit, test the two offline labs, and publish the ZIP."""

import csv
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


BUILDER = Path(__file__).resolve()
IN_REPO = BUILDER.parent.name == "scripts" and (BUILDER.parents[1] / "python/src/capre").is_dir()
ROOT = BUILDER.parents[1] if IN_REPO else BUILDER.parent
KIT = ROOT / "docs/classroom" if IN_REPO else ROOT
DOWNLOADS = KIT.parent / "downloads"
ARCHIVE = DOWNLOADS / "capre-classroom-kit.zip"
PREFIX = "capre-classroom-kit"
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
    "README.md", "index.html", "study-guide.tex", "references.bib", "slides.tex", "concept-sheet.tex",
    "figures/proxy-paths.drawio", "figures/proxy-paths.pdf", "data/workshop-design.json",
    "r-workshop/class-lab.R", "r-workshop/capre-exercise.R", "r-workshop/design.R",
    "r-workshop/student-worksheet.Rmd", "r-workshop/instructor-solutions.Rmd",
    "python-workshop/class_lab.py", "python-workshop/capre_exercise.py", "python-workshop/class_design.py",
    "python-workshop/plot_counts.py", "python-workshop/student_workshop.ipynb", "python-workshop/instructor_solutions.ipynb",
)
GENERATED = ("data/credit-underwriting-cohort.csv", "data/oracle-answer-key.csv", "study-guide.pdf", "slides.pdf",
             "concept-sheet.pdf")
ORIGINS = {"LICENSE": "LICENSE",
           **{f"r-workshop/R/{n}": f"r/R/{n}" for n in R_MODULES},
           **{f"python-workshop/capre/{n}": f"python/src/capre/{n}" for n in PY_MODULES}}
PAYLOAD = sorted((*AUTHORED, *GENERATED, *ORIGINS, BUILDER.name))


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
    for name in [*AUTHORED, *ORIGINS, BUILDER.name]:
        src = KIT / name
        if name == BUILDER.name:
            src = BUILDER
        elif IN_REPO and name in ORIGINS:
            src = ROOT / ORIGINS[name]
        dest = stage / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(src, dest)
    if IN_REPO and set(PY_MODULES) != {p.name for p in (ROOT / "python/src/capre").glob("*.py")}:
        raise ValueError("Update the classroom manifest to include every CAPRE Python module.")
    if IN_REPO and set(R_MODULES) != {p.name for p in (ROOT / "r/R").glob("*.R")}:
        raise ValueError("Update the classroom manifest to include every CAPRE R module.")


def generate_data(stage):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(stage / "python-workshop"))
    from class_design import DESIGN, FEATURES, simulate, split_cohort
    cohort, key = simulate(seed=20261128, gamma_u=1.0)
    expected = ["applicant_id", "oracle_risk_factual", "oracle_risk_proxy_cut",
                "oracle_risk_budget_bundle", "oracle_true_cost_budget_bundle"]
    if (cohort.columns.tolist() != ["applicant_id", *FEATURES, "loan_default"] or len(FEATURES) != 8
            or len(cohort) != 600 or cohort.isna().any().any() or key.columns.tolist() != expected):
        raise ValueError("Unexpected teaching cohort or oracle schema.")
    train, cases = split_cohort(cohort)
    if (set(cases.applicant_id) != set(key.applicant_id) or len(key) != DESIGN["n_flags"]
            or set(key.applicant_id) & set(train.applicant_id)
            or not (key.oracle_risk_factual > DESIGN["threshold"]).all()
            or not key.oracle_risk_factual.equals(key.oracle_risk_proxy_cut)):
        raise ValueError("The oracle does not describe precisely the flagged test applicants.")
    for name, table in zip(GENERATED[:2], (cohort, key)):
        table.to_csv(stage / name, index=False, float_format="%.15g", lineterminator="\n")
    return DESIGN


def run(command, cwd, env, timeout, quiet=False):
    start = time.perf_counter()
    result = subprocess.run(command, cwd=cwd, env=env, timeout=timeout,
                            capture_output=True, text=True, errors="replace")
    if result.returncode or (quiet and result.stderr.strip()):
        raise RuntimeError(f"{Path(command[0]).name} in {cwd.name}\n{result.stdout[-3500:]}\n{result.stderr[-2000:]}")
    return time.perf_counter() - start


def compile_pdfs(stage, env):
    latex = executable("pdflatex", MIBIN / "pdflatex.exe")
    bibtex = executable("bibtex", MIBIN / "bibtex.exe")
    # Prepare the readings before the two LaTeX passes. Both read the final bibliography.
    (stage / "study-guide.aux").write_text(
        "\\relax\n\\citation{*}\n\\bibstyle{plain}\n\\bibdata{references}\n", encoding="ascii")
    run([bibtex, "study-guide"], stage, env, 45)
    for name in ("study-guide", "slides", "concept-sheet"):
        for _ in range(2):
            run([latex, "-interaction=nonstopmode", "-halt-on-error", name + ".tex"], stage, env, 90)
        log = (stage / (name + ".log")).read_text(encoding="utf-8", errors="replace")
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


def verify_labs(stage, work, design, env):
    rscript = executable("Rscript", R_CANDIDATES)
    jobs = [
        ("R", [rscript, "--vanilla", str(stage / "r-workshop/class-lab.R")], "comparison.png"),
        ("Python", [sys.executable, "-B", str(stage / "python-workshop/class_lab.py")], "comparison.png"),
    ]
    key = {row["applicant_id"]: row for row in read_csv(stage / GENERATED[1])}
    n = len(key)
    for language, command, plot in jobs:
        scratch = work / ("run-" + language)
        scratch.mkdir()
        elapsed = run(command, scratch, env, timeout=45, quiet=True)
        if elapsed >= 45:
            raise RuntimeError(f"{language} took {elapsed:.2f} seconds; limit is below 45.")
        output = scratch / "output"
        table = read_csv(output / "summary.csv")
        details = read_csv(output / "plans.csv")
        fixed = read_csv(output / "fixed-plans.csv")
        modes = ["flat_unpriced", "flat_priced", "flat_locked_priced", "causal_priced"]
        if ([row["mode"] for row in table] != modes or len(details) != n * len(modes)
                or {(r["applicant_id"], r["mode"]) for r in details} != {(i, m) for i in key for m in modes}
                or not (output / plot).stat().st_size):
            raise ValueError(f"Incomplete {language} workshop results.")
        by_mode = {row["mode"]: row for row in table}
        for row in table:
            counted = sum(int(row[k]) for k in ("model_flips", "already_below", "no_option"))
            if counted != n or int(row["n_flagged"]) != n or int(row["already_below"]) != 0:
                raise ValueError(f"Incorrect {language} denominator for {row['mode']}.")
        if (int(by_mode["flat_priced"]["proxy_plans"]) < 1
                or int(by_mode["flat_priced"]["oracle_recourse"]) != 0
                or int(by_mode["causal_priced"]["oracle_recourse"]) < 1):
            raise ValueError(f"{language} did not separate proxy-trap search from budget-valid causal recourse.")
        for row in details:
            actions = json.loads(row["actions"])
            if bool(actions) != (row["status"] == "flip"):
                raise ValueError(f"{language} action and status disagree.")
            if not actions:
                continue
            adjusted = float(row["model_after"]) + 0.5 * float(row["model_disagreement"])
            if (float(row["model_before"]) <= design["threshold"] or adjusted > design["threshold"] + 1e-10
                    or not 1 - 1e-9 <= float(row["overlap_ess"]) <= design["n_train"] + 1e-9):
                raise ValueError(f"{language} returned an invalid model flip or overlap score.")
            proxy_edit = set(actions) & {"hard_inquiries_12m", "overdraft_alerts_12m"}
            if proxy_edit and row["mode"] in ("flat_locked_priced", "causal_priced"):
                raise ValueError(f"{language} searched outside the ancestor gate.")
            if row["mode"] != "flat_unpriced" and float(row["search_cost"]) > design["budget"] + 1e-9:
                raise ValueError(f"{language} exceeded the search budget.")
            before = float(key[row["applicant_id"]]["oracle_risk_factual"])
            after = float(row["oracle_after"] or "nan")
            true_cost = float(row["true_cost"])
            if len(proxy_edit) == len(actions) and abs(after - before) > 1e-10:
                raise ValueError(f"{language} attributed a causal effect to a proxy-only plan.")
            qualifies = math.isfinite(after) and before > design["threshold"] >= after and true_cost <= design["budget"]
            if (row["oracle_recourse"].lower() == "true") != qualifies:
                raise ValueError(f"{language} misgraded a selected plan.")
        if (len(fixed) != 2*n or {(r["applicant_id"], r["plan"]) for r in fixed} !=
                {(i, p) for i in key for p in ("budget_bundle", "proxy_cut")}):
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
                        or (row["oracle_recourse"].lower() == "true") != qualifies):
                    raise ValueError(f"{language} failed the matched budget-bundle audit.")
        print(f"{language}: {elapsed:.2f} s from a fresh working directory, {len(details)} decisions.", flush=True)


def write_archive(stage, target, design):
    hashes = {name: sha256(stage / name) for name in PAYLOAD}
    manifest = {
        "title": "CAPRE for the Classroom", "license": "MIT", "source": "https://github.com/andystats/capre",
        "upstream_files": ORIGINS, "builder": BUILDER.name, "seed": design["seed"], "gamma_u": 1,
        "cohort_rows": design["n_applicants"], "training_rows": design["n_train"], "flagged_test_rows": design["n_flags"],
        "cutoff": design["threshold"], "budget": design["budget"], "lambda_md": 0.5,
        "verification": "Two PDF passes, four modes and matched oracle audits in both labs, each under 45 seconds.",
        "hash_algorithm": "SHA-256", "files": hashes,
        "manifest_digest_location": "ZIP comment, calculated over the exact bytes of provenance.json.",
    }
    write_json(stage / "provenance.json", manifest)
    digest = sha256(stage / "provenance.json")
    names = sorted([*PAYLOAD, "provenance.json"])
    with zipfile.ZipFile(target, "w") as archive:
        for name in names:
            info = zipfile.ZipInfo(f"{PREFIX}/{name}", (2026, 11, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (stage / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        archive.comment = f"SHA-256 provenance.json {digest}".encode("ascii")
    with zipfile.ZipFile(target) as archive:
        expected = {**hashes, "provenance.json": digest}
        actual = {p.removeprefix(PREFIX + "/"): hashlib.sha256(archive.read(p)).hexdigest() for p in archive.namelist()}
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
    env = {**os.environ, "LC_ALL": "C", "LC_CTYPE": "C", "LANG": "C", "PYTHONDONTWRITEBYTECODE": "1",
           "SOURCE_DATE_EPOCH": "1795824000", "FORCE_SOURCE_DATE": "1", "TZ": "UTC", "PYTHONHASHSEED": "0",
           "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "LOKY_MAX_CPU_COUNT": "1"}
    # Run the shipped entry points against a staged, standalone copy. The published kit gets no build debris.
    with build_directory() as work:
        stage = work / PREFIX
        copy_sources(stage)
        design = generate_data(stage)
        compile_pdfs(stage, env)
        verify_labs(stage, work, design, env)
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
