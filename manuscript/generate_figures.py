"""Compiles standalone LaTeX TikZ and pgfplots figures into vector PDFs:
  1. `manuscript/figures/fig1_dag_and_economics.pdf`
  2. `manuscript/figures/fig2_elastic_warping_duality.pdf`
  3. `manuscript/figures/fig3_ablation_and_sweeps.pdf`
  4. `manuscript/figures/fig4_mimic_recourse.pdf`

Pass `--preview-dir <dir>` to also rasterize high-DPI PNG previews via `pdftoppm`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess

MANUSCRIPT_DIR = Path(__file__).resolve().parent
SRC_DIR = MANUSCRIPT_DIR / "figures_src"
FIG_DIR = MANUSCRIPT_DIR / "figures"

MIKTEX_BIN = Path(r"C:\Users\wilso\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
FIGURE_STEMS = [
    "fig1_dag_and_economics",
    "fig2_elastic_warping_duality",
    "fig3_ablation_and_sweeps",
    "fig4_mimic_recourse",
]
LEGACY_STEMS = [
    "fig1_dag_and_taxonomy",
    "fig2_ablation_and_sweeps",
    "fig3_mimic_recourse",
]


def _find_tool(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    cand = MIKTEX_BIN / f"{name}.exe"
    if cand.exists():
        return str(cand)
    raise FileNotFoundError(f"Required TeX utility '{name}' not found on PATH or in {MIKTEX_BIN}.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-dir", type=str, default="")
    parser.add_argument("--dpi", type=int, default=260)
    args = parser.parse_args()

    pdflatex = _find_tool("pdflatex")
    pdftoppm = _find_tool("pdftoppm") if args.preview_dir else None

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for old_stem in LEGACY_STEMS:
        for d, ext in ((FIG_DIR, ".pdf"), (SRC_DIR, ".tex")):
            p = d / f"{old_stem}{ext}"
            if p.exists():
                p.unlink()

    preview_dir = Path(args.preview_dir) if args.preview_dir else None
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)

    for stem in FIGURE_STEMS:
        tex_file = SRC_DIR / f"{stem}.tex"
        if not tex_file.exists():
            raise FileNotFoundError(f"Missing standalone figure source: {tex_file}")

        proc = subprocess.run(
            [pdflatex, "-interaction=nonstopmode", "-halt-on-error", tex_file.name],
            cwd=str(SRC_DIR),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            log_tail = "\n".join(proc.stdout.splitlines()[-40:])
            raise RuntimeError(f"pdflatex failed on {tex_file.name}:\n{log_tail}")

        built_pdf = SRC_DIR / f"{stem}.pdf"
        dest_pdf = FIG_DIR / f"{stem}.pdf"
        shutil.copy2(built_pdf, dest_pdf)

        for ext in (".aux", ".log", ".pdf"):
            aux = SRC_DIR / f"{stem}{ext}"
            if aux.exists():
                aux.unlink()

        if preview_dir is not None and pdftoppm is not None:
            subprocess.run(
                [pdftoppm, "-png", "-r", str(args.dpi), "-singlefile", str(dest_pdf), str(preview_dir / stem)],
                check=True,
            )

        print(f"Compiled {dest_pdf}")


if __name__ == "__main__":
    main()
