"""Bundles the Overleaf-ready manuscript directory into manuscript/overleaf-upload.zip."""

from pathlib import Path
import zipfile

MANUSCRIPT_DIR = Path(__file__).resolve().parent
OUT_ZIP = MANUSCRIPT_DIR / "overleaf-upload.zip"

INCLUDE_FILES = [
    "main.tex",
    "references.bib",
    "sections/introduction.tex",
    "sections/methods.tex",
    "sections/results.tex",
    "sections/discussion.tex",
    "sections/appendix.tex",
]


def main() -> None:
    fig_dir = MANUSCRIPT_DIR / "figures"
    fig_rels = sorted([f"figures/{p.name}" for p in fig_dir.glob("*.pdf")]) if fig_dir.exists() else []
    fig_src_dir = MANUSCRIPT_DIR / "figures_src"
    fig_src_rels = sorted([f"figures_src/{p.name}" for p in fig_src_dir.glob("*.tex")]) if fig_src_dir.exists() else []
    all_files = INCLUDE_FILES + fig_rels + fig_src_rels

    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in all_files:
            src = MANUSCRIPT_DIR / rel
            if not src.exists():
                raise FileNotFoundError(f"Missing manuscript source file: {src}")
            zf.write(src, arcname=rel)
    print(
        f"Created {OUT_ZIP} ({OUT_ZIP.stat().st_size} bytes; "
        f"{len(fig_rels)} vector PDFs and {len(fig_src_rels)} TikZ/pgfplots sources included)"
    )


if __name__ == "__main__":
    main()
