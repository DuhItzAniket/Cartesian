#!/usr/bin/env bash
# Build cartesian_paper.pdf and a source bundle for arXiv, cartesian_arxiv_src.tar.gz.
#
#   paper/build_pdf.sh [--out-dir DIR] [--figures DIR]
#
#   --out-dir DIR   where the two files are written (default /tmp/cartesian_paper_dist)
#   --figures DIR   directory with fig*.svg (default paper/figures)
#
# Needs pdflatex, bibtex, rsvg-convert and pdfinfo. The build runs in a temporary directory and does not
# change the source tree. It fails if a figure, citation or reference is missing or if a line is overfull
# by more than 5 pt.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PAPER_DIR="$REPO_ROOT/paper"
OUT_DIR="/tmp/cartesian_paper_dist"
FIG_DIR="$PAPER_DIR/figures"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out-dir) OUT_DIR="${2:?--out-dir needs a directory}"; shift 2 ;;
    --figures) FIG_DIR="${2:?--figures needs a directory}"; shift 2 ;;
    *) echo "Usage: $0 [--out-dir DIR] [--figures DIR]" >&2; exit 2 ;;
  esac
done

for tool in pdflatex bibtex rsvg-convert pdfinfo; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "ERROR: required tool '$tool' not found on PATH." >&2
    exit 1
  fi
done

WORK_DIR="$(mktemp -d -t cartesian_pdf_build.XXXXXX)"
trap 'rm -rf "$WORK_DIR"' EXIT

mkdir -p "$WORK_DIR/figures" "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
cp "$PAPER_DIR/cartesian_paper.tex" "$PAPER_DIR/references.bib" "$WORK_DIR/"

svg_count=0
for svg in "$FIG_DIR"/fig*.svg; do
  [[ -f "$svg" ]] || { echo "ERROR: no figures in $FIG_DIR" >&2; exit 1; }
  rsvg-convert -f pdf -o "$WORK_DIR/figures/$(basename "$svg" .svg).pdf" "$svg"
  svg_count=$((svg_count + 1))
done
echo "Converted ${svg_count} SVG figures to PDF."

cd "$WORK_DIR"
run() {
  "$@" > run.log 2>&1 || { tail -n 40 run.log; echo "ERROR: $1 failed." >&2; exit 1; }
}
run pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex
run bibtex cartesian_paper
run pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex
run pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex
run pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex

if grep -E "undefined (references|citations)|(Citation|Reference) .* undefined|multiply defined|Rerun to get" cartesian_paper.log; then
  echo "ERROR: undefined or unstable references." >&2
  exit 1
fi
if grep -E "^Overfull .hbox \(([5-9]|[0-9]{2,})\.[0-9]+pt" cartesian_paper.log; then
  echo "ERROR: overfull lines, see above." >&2
  exit 1
fi

cp cartesian_paper.pdf "$OUT_DIR/cartesian_paper.pdf"
mkdir -p arxiv_src/figures
cp cartesian_paper.tex cartesian_paper.bbl references.bib arxiv_src/
cp figures/fig*.pdf arxiv_src/figures/
tar -czf "$OUT_DIR/cartesian_arxiv_src.tar.gz" -C arxiv_src .

echo "Built PDF: $OUT_DIR/cartesian_paper.pdf"
echo "Built arXiv bundle: $OUT_DIR/cartesian_arxiv_src.tar.gz"
pdfinfo "$OUT_DIR/cartesian_paper.pdf" | grep -E "^(Title|Pages|Page size|File size|PDF version):" || true
