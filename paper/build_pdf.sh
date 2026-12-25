#!/usr/bin/env bash
set -euo pipefail

# Build Project Cartesian Paper v6 (cartesian_paper.pdf) and an arXiv-ready source bundle
# (cartesian_arxiv_v050.tar.gz) in an isolated temporary directory without polluting git.

OUT_DIR="/tmp/cartesian_paper_dist"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --out-dir)
      OUT_DIR="$2"
      shift 2
      ;;
    *)
      echo "Usage: $0 [--out-dir <dir>]" >&2
      exit 1
      ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PAPER_DIR="$REPO_ROOT/paper"

for tool in pdflatex bibtex rsvg-convert pdfinfo; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "ERROR: required tool '$tool' not found on PATH." >&2
    exit 1
  fi
done

WORK_DIR="$(mktemp -d /tmp/cartesian_pdf_build.XXXXXX)"
trap 'rm -rf "$WORK_DIR"' EXIT

mkdir -p "$WORK_DIR/figures" "$OUT_DIR"
cp "$PAPER_DIR/cartesian_paper.tex" "$WORK_DIR/"
cp "$PAPER_DIR/references.bib" "$WORK_DIR/"

svg_count=0
for svg in "$PAPER_DIR"/figures/fig*.svg; do
  base="$(basename "$svg" .svg)"
  rsvg-convert -f pdf -o "$WORK_DIR/figures/${base}.pdf" "$svg"
  svg_count=$((svg_count + 1))
done
echo "Converted ${svg_count} SVG figures to vector PDFs."

pushd "$WORK_DIR" >/dev/null
pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex >/dev/null
bibtex cartesian_paper >/dev/null
pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex >/dev/null
pdflatex -interaction=nonstopmode -halt-on-error cartesian_paper.tex > pdflatex_final.log

if grep -E "There were undefined references|There were undefined citations|Citation .* undefined|Reference .* undefined" pdflatex_final.log; then
  echo "ERROR: Undefined citations or references detected in pdflatex_final.log!" >&2
  exit 1
fi

cp cartesian_paper.pdf "$OUT_DIR/cartesian_paper.pdf"

ARXIV_DIR="$WORK_DIR/arxiv_src"
mkdir -p "$ARXIV_DIR/figures"
cp cartesian_paper.tex cartesian_paper.bbl references.bib "$ARXIV_DIR/"
cp figures/fig*.pdf "$ARXIV_DIR/figures/"
tar -czf "$OUT_DIR/cartesian_arxiv_v060.tar.gz" -C "$ARXIV_DIR" .
popd >/dev/null

echo "Built PDF: $OUT_DIR/cartesian_paper.pdf"
echo "Built arXiv bundle: $OUT_DIR/cartesian_arxiv_v060.tar.gz"
pdfinfo "$OUT_DIR/cartesian_paper.pdf" | grep -E "^(Title|Pages|Page size|File size|PDF version):" || true
