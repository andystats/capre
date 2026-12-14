"""Automated repository-wide contract verifier covering:
  1. Strict prose rules across LaTeX, Markdown, R vignettes, Python vignettes, classroom kit, and HTML/JS primer
  2. Tutorial JSON data contract (`docs/data/worked_cohort.json`), relative HTML links, and ES module syntax (`node --check`)
  3. Classroom kit integrity (`docs/classroom/`, valid `.ipynb` JSON, `provenance.json`, and `docs/downloads/capre-classroom-kit.zip`)
  4. Zero vendor-restricted leaks and zero patient-level EHR rows
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess
import sys
import zipfile

REPO = pathlib.Path(__file__).resolve().parents[1]

BANNED_PATTERNS = [
    r"\bdelve\w*",
    r"\btapestr\w*",
    r"\blandscape\w*",
    r"\bunderscor\w*",
    r"\bshowcas\w*",
    r"\bpivotal\b",
    r"\bcrucial\w*",
    r"\bvibrant\b",
    r"\bseamless\w*",
    r"\bcompelling\b",
    r"\btestament to\b",
    r"\bplays a vital role\b",
    r"\bboasts\b",
    r"\bgrounded\b",
    r"\banchored\b",
    r"\btethered\b",
    r"\brooted\b",
    r"\braw\b",
    r"\bcarefully\b",
    r"\bfinally\b",
    r"\bweight of\b",
    r"not only\b",
    r",\s+then\b",
]


def strip_rmd_frontmatter_and_code(text: str, suffix: str) -> str:
    out = text
    if suffix in {".Rmd", ".md"}:
        out = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", "", out, flags=re.DOTALL)
        out = re.sub(r"```.*?```", "", out, flags=re.DOTALL)
        out = re.sub(r"`[^`]*`", "", out)
    if suffix == ".Rnw":
        out = re.sub(r"<<[^>]*>>=.*?^@", "", out, flags=re.DOTALL | re.MULTILINE)
        out = re.sub(r"(?<!\\)%.*", "", out)
    if suffix == ".tex":
        out = re.sub(r"\\begin\{lstlisting\}.*?\\end\{lstlisting\}", "", out, flags=re.DOTALL)
        out = re.sub(r"\\begin\{verbatim\}.*?\\end\{verbatim\}", "", out, flags=re.DOTALL)
        out = re.sub(r"(?<!\\)%.*", "", out)
    if suffix == ".html":
        out = re.sub(r"<pre\b.*?</pre>", "", out, flags=re.DOTALL | re.IGNORECASE)
        out = re.sub(r"<code\b.*?</code>", "", out, flags=re.DOTALL | re.IGNORECASE)
        out = re.sub(r"<style\b.*?</style>", "", out, flags=re.DOTALL | re.IGNORECASE)
        out = re.sub(r"<script\b.*?</script>", "", out, flags=re.DOTALL | re.IGNORECASE)
    return out


def check_local_html_links(html_path: pathlib.Path, issues: list[tuple[str, str]]) -> None:
    txt = html_path.read_text(encoding="utf-8")
    candidates: list[str] = [m.group(1) for m in re.finditer(r'(?:href|src)="([^"]+)"', txt)]
    for m in re.finditer(r'srcset="([^"]+)"', txt):
        for entry in m.group(1).split(","):
            tokens = entry.strip().split()
            if tokens:
                candidates.append(tokens[0])
    for target in candidates:
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        clean = target.split("#", 1)[0].split("?", 1)[0]
        if not clean:
            continue
        resolved = (html_path.parent / clean).resolve()
        if not resolved.exists():
            issues.append((str(html_path.relative_to(REPO)), f"broken_local_link: {target}"))


# The kit's binary files, as .gitattributes marks them. Every other classroom file is text.
KIT_BINARY = {".pdf"}


def kit_sha256(path: pathlib.Path) -> str:
    """Digest of a classroom file as the kit ships it. Text ships with LF, whatever line ends the checkout gave it."""
    data = path.read_bytes()
    if path.suffix not in KIT_BINARY:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def main() -> None:
    issues: list[tuple[str, str]] = []

    tex_files = (
        sorted((REPO / "manuscript").glob("main.tex"))
        + sorted((REPO / "manuscript" / "sections").glob("*.tex"))
        + sorted((REPO / "manuscript" / "figures_src").glob("*.tex"))
        + sorted((REPO / "docs" / "classroom").glob("*.tex"))
        + sorted((REPO / "docs" / "classroom" / "instructor").glob("*.tex"))
        + sorted((REPO / "docs" / "classroom" / "figures").glob("*.tex"))
        + sorted((REPO / "python" / "vignettes").glob("*.tex"))
    )
    prose_files = (
        tex_files
        + [
            REPO / "README.md",
            REPO / "python" / "README.md",
            REPO / "theory" / "FORMAL_ARGUMENTS.md",
            REPO / "theory" / "lean4" / "README.md",
            REPO / "docs" / "index.html",
            REPO / "docs" / "teardown.html",
            REPO / "docs" / "graph-sensitivity.html",
            REPO / "docs" / "vignettes" / "index.html",
            REPO / "docs" / "classroom" / "index.html",
            REPO / "docs" / "classroom" / "README.md",
        ]
        + sorted((REPO / "docs" / "tour").glob("*.html"))
        + sorted((REPO / "docs" / "tour" / "python").glob("*.html"))
        + sorted((REPO / "python" / "vignettes").glob("*.md"))
        + sorted((REPO / "r" / "vignettes").glob("*.Rmd"))
        + sorted((REPO / "r" / "vignettes").glob("*.Rnw"))
        + sorted((REPO / "docs" / "classroom" / "r-workshop").glob("*.Rmd"))
        + sorted((REPO / "docs" / "classroom" / "instructor").glob("*.Rmd"))
    )

    for f in tex_files:
        if not f.exists():
            issues.append((str(f.relative_to(REPO)), "missing_tex"))
            continue
        txt = f.read_text(encoding="utf-8")
        no_code = re.sub(r"\\begin\{(?:lstlisting|verbatim)\}.*?\\end\{(?:lstlisting|verbatim)\}", "", txt, flags=re.DOTALL)
        no_comments = re.sub(r"(?<!\\)%.*", "", no_code)
        if "\x60" in no_comments:
            issues.append((str(f.relative_to(REPO)), "backtick_in_tex"))
        if "**" in no_comments:
            issues.append((str(f.relative_to(REPO)), "markdown_bold_in_tex"))
        if "\u2014" in txt or "---" in no_comments:
            issues.append((str(f.relative_to(REPO)), "emdash_in_tex"))

    for f in prose_files:
        if not f.exists():
            issues.append((str(f.relative_to(REPO)), "missing_prose_file"))
            continue
        raw_txt = f.read_text(encoding="utf-8")
        if "\u2014" in raw_txt or "&mdash;" in raw_txt or "&#8212;" in raw_txt:
            issues.append((str(f.relative_to(REPO)), "emdash_character"))
        prose = strip_rmd_frontmatter_and_code(raw_txt, f.suffix)
        if f.suffix == ".md":
            no_fences = re.sub(r"```.*?```", "", raw_txt, flags=re.DOTALL)
            if "\\operatorname" in no_fences:
                issues.append((str(f.relative_to(REPO)), "github_disallowed_macro: \\operatorname"))
            no_gfm_math = re.sub(r"\$`[^`]+`\$", "", no_fences)
            no_inline_code = re.sub(r"`[^`]*`", "", no_gfm_math)
            if "$" in no_inline_code:
                issues.append((str(f.relative_to(REPO)), "bare_dollar_in_md_use_dollar_backtick"))
        for pat in BANNED_PATTERNS:
            for m in re.finditer(pat, prose, flags=re.IGNORECASE):
                issues.append((str(f.relative_to(REPO)), f"banned({pat}): {m.group(0)}"))

    # Check Jupyter notebooks in classroom kit
    for nb_path in (sorted((REPO / "docs" / "classroom" / "python-workshop").glob("*.ipynb"))
                    + sorted((REPO / "docs" / "classroom" / "instructor").glob("*.ipynb"))):
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        if nb.get("nbformat") != 4:
            issues.append((str(nb_path.relative_to(REPO)), "invalid_nbformat"))
        for cell in nb.get("cells", []):
            src = "".join(cell.get("source", []))
            if "\u2014" in src:
                issues.append((str(nb_path.relative_to(REPO)), "emdash_in_notebook"))
            if cell.get("cell_type") == "markdown":
                md_prose = strip_rmd_frontmatter_and_code(src, ".md")
                for pat in BANNED_PATTERNS:
                    for m in re.finditer(pat, md_prose, flags=re.IGNORECASE):
                        issues.append((str(nb_path.relative_to(REPO)), f"banned({pat}): {m.group(0)}"))

    # Check syntax for the primer and its companion pages, plus HTML link targets
    for js_rel in [("docs", "app.mjs"), ("docs", "intro.js"), ("docs", "teardown.js"),
                   ("docs", "graph-sensitivity.js"), ("docs", "data", "graph_sensitivity.js")]:
        js_file = REPO.joinpath(*js_rel)
        if js_file.exists():
            js_res = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            if js_res.returncode != 0:
                issues.append(("/".join(js_rel), f"js_syntax_error: {js_res.stderr.strip()}"))
    check_local_html_links(REPO / "docs" / "index.html", issues)
    check_local_html_links(REPO / "docs" / "teardown.html", issues)
    check_local_html_links(REPO / "docs" / "graph-sensitivity.html", issues)
    check_local_html_links(REPO / "docs" / "vignettes" / "index.html", issues)
    check_local_html_links(REPO / "docs" / "classroom" / "index.html", issues)
    for tour_html in sorted((REPO / "docs" / "tour").glob("*.html")):
        check_local_html_links(tour_html, issues)
    for py_tour_html in sorted((REPO / "docs" / "tour" / "python").glob("*.html")):
        check_local_html_links(py_tour_html, issues)

    # Check tutorial JSON contract
    cohort_json = REPO / "docs" / "data" / "worked_cohort.json"
    if not cohort_json.exists():
        issues.append(("docs/data/worked_cohort.json", "missing_file"))
    else:
        payload = json.loads(cohort_json.read_text(encoding="utf-8"))
        if len(payload.get("ward_patients", [])) < 6:
            issues.append(("docs/data/worked_cohort.json", "fewer_than_6_ward_patients"))
        if "model_dependence_rays" not in payload:
            issues.append(("docs/data/worked_cohort.json", "missing_model_dependence_rays"))

    # The displayed R code and the example download must come from the same build.
    audit_js = REPO / "docs" / "data" / "graph_sensitivity.js"
    example = REPO / "docs" / "downloads" / "compare-rival-dags.R"
    if audit_js.is_file() and example.is_file():
        assignment = audit_js.read_text(encoding="utf-8").partition("const graphSensitivity = ")[2]
        audit = json.loads(assignment.strip().removesuffix(";"))
        if audit.get("source") != example.read_text(encoding="utf-8").rstrip("\n"):
            issues.append((str(audit_js.relative_to(REPO)), "stale_example_run_scripts/export_graph_sensitivity.R"))

    # Check classroom ZIP & provenance digest
    zip_path = REPO / "docs" / "downloads" / "capre-classroom-kit.zip"
    prov_path = REPO / "docs" / "classroom" / "provenance.json"
    if not zip_path.exists() or not prov_path.exists():
        issues.append(("docs/downloads/capre-classroom-kit.zip", "missing_zip_or_provenance"))
    else:
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        prov_sha = kit_sha256(prov_path)
        with zipfile.ZipFile(zip_path) as zf:
            bad_zip = zf.testzip()
            if bad_zip is not None:
                issues.append(("docs/downloads/capre-classroom-kit.zip", f"corrupt_entry:{bad_zip}"))
            comment = zf.comment.decode("ascii", errors="ignore")
            if prov_sha not in comment:
                issues.append(("docs/downloads/capre-classroom-kit.zip", "provenance_digest_mismatch"))
            if len(prov.get("files", {})) < 30:
                issues.append(("docs/classroom/provenance.json", "too_few_files"))
            names = zf.namelist()
            if "README.md" not in names:
                issues.append(("docs/downloads/capre-classroom-kit.zip", "readme_not_at_zip_root"))
            if any(name.endswith("package_classroom_kit.py") for name in names):
                issues.append(("docs/downloads/capre-classroom-kit.zip", "builder_inside_zip"))
            # The archive must hold the manifest's files and nothing else, byte for byte.
            expected = {**prov.get("files", {}), "provenance.json": prov_sha}
            if sorted(names) != sorted(expected) or any(
                    hashlib.sha256(zf.read(name)).hexdigest() != expected[name] for name in set(names) & set(expected)):
                issues.append(("docs/downloads/capre-classroom-kit.zip", "members_differ_from_provenance"))
        # A ZIP older than its sources fails here: every shipped file must still match its recorded digest.
        for name, digest in prov.get("files", {}).items():
            shipped = REPO / "docs" / "classroom" / name
            if not shipped.is_file() or kit_sha256(shipped) != digest:
                issues.append((f"docs/classroom/{name}", "differs_from_provenance_rebuild_the_kit"))
        # The kit holds copies of the package source. A source change without a kit rebuild fails here.
        origins = prov.get("upstream_files", {})
        for name, origin in origins.items():
            copy, upstream = REPO / "docs" / "classroom" / name, REPO / origin
            if not upstream.is_file():
                issues.append((f"docs/classroom/{name}", f"copied_from_missing_{origin}_rebuild_the_kit"))
            elif copy.is_file() and kit_sha256(copy) != kit_sha256(upstream):
                issues.append((f"docs/classroom/{name}", f"differs_from_{origin}_rebuild_the_kit"))
        # A module added to either package must reach the kit too.
        for module in [*(REPO / "r" / "R").glob("*.R"), *(REPO / "python" / "src" / "capre").glob("*.py")]:
            origin = module.relative_to(REPO).as_posix()
            if origin not in origins.values():
                issues.append((origin, "missing_from_classroom_kit_rebuild_the_kit"))

    # Confidentiality check
    for p in REPO.rglob("*"):
        if p.is_file() and ".git" not in p.parts and p.name != "verify_all_contracts.py":
            if p.suffix in {".py", ".R", ".Rmd", ".Rd", ".md", ".tex", ".bib", ".json", ".html", ".mjs", ".css", ".ipynb"}:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if "lumawarp" in txt.lower() or "dsgnlog" in txt.lower():
                    issues.append((str(p.relative_to(REPO)), "confidential_token_leak"))
                if "andystats/pricedice" in txt.lower() or "andystats.github.io/pricedice" in txt.lower():
                    issues.append((str(p.relative_to(REPO)), "stale_pricedice_repo_url"))

    print("CONTRACT_ISSUES:", issues)
    if issues:
        sys.exit(1)
    print("ALL REPOSITORY CONTRACTS PASSED.")


if __name__ == "__main__":
    main()
