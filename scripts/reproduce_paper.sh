#!/usr/bin/env bash
set -euo pipefail

# Single-command reproducibility driver for Project Cartesian (Paper v0.7.0, v0.7.0-alpha).
# Executes C++23, Lean 4 (38/38 Lake jobs, 0 sorry), Rust (31/31), Wave 10-15 benchmarks,
# Python Implicate + AI Feynman-30 + Lean Proof Factory, 8/8 XML-valid SVGs, and Studio server.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

TMP_REPRO="$(mktemp -d /tmp/cartesian_repro.XXXXXX)"
trap 'rm -rf "$TMP_REPRO"' EXIT

export PATH="$HOME/.elan/bin:$HOME/.cargo/bin:$PATH"

echo "=== [1/5] C++23 Physics, Relativity, Navier-Stokes & Implicate-RT (Release + CTest) ==="
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON
cmake --build build -j"$(nproc)"
ctest --test-dir build --output-on-failure

echo "=== [2/5] Lean 4 Formal Kernel (Axioma: 38/38 Lake jobs, 0 sorry) ==="
(cd engines/axioma && lake build)
python3 - <<'PY'
import pathlib, re, sys

def strip_lean_comments(src: str) -> str:
    out, i, n, depth = [], 0, len(src), 0
    while i < n:
        if depth == 0 and src[i:i+2] == "--":
            while i < n and src[i] != "\n":
                i += 1
        elif src[i:i+2] == "/-":
            depth += 1
            i += 2
        elif depth > 0 and src[i:i+2] == "-/":
            depth -= 1
            i += 2
        else:
            if depth == 0:
                out.append(src[i])
            i += 1
    return "".join(out)

files = sorted(pathlib.Path("engines/axioma/Axioma").rglob("*.lean"))
main_lean = pathlib.Path("engines/axioma/Main.lean")
if main_lean.exists():
    files.append(main_lean)
for p in files:
    code = strip_lean_comments(p.read_text(encoding="utf-8"))
    for lineno, line in enumerate(code.splitlines(), 1):
        if re.search(r"\b(sorry|admit)\b", line):
            print(f"ERROR: forbidden sorry/admit in {p}:{lineno}", file=sys.stderr)
            sys.exit(1)
print(f"Verified zero sorry/admit across {len(files)} Lean 4 files.")
PY

echo "=== [3/5] Rust Engines (31/31), 6-Axis CLI, Implicit-1K, GR & PDE Benchmarks ==="
cargo test --workspace
cargo run -p cartesian-cli
cargo run --release -p ordinate --bin bench_affine > "$TMP_REPRO/affine.json"
cargo run --release -p ordinate --bin bench_implicit1k -- "$TMP_REPRO/implicit1k.json"
./build/engines/applicate/bench_wave10 "$TMP_REPRO/wave10.json"
./build/engines/applicate/bench_wave12 "$TMP_REPRO/wave12.json" --affine-json "$TMP_REPRO/affine.json"
./build/engines/applicate/bench_pdebench_ood "$TMP_REPRO/wave13_pde.json" --implicit1k-json "$TMP_REPRO/implicit1k.json"
./build/engines/spissitude/bench_wave15_gr "$TMP_REPRO/wave15_gr.json"
python3 -m json.tool "$TMP_REPRO/wave10.json" > /dev/null
python3 -m json.tool "$TMP_REPRO/wave12.json" > /dev/null
python3 -m json.tool "$TMP_REPRO/wave13_pde.json" > /dev/null
python3 -m json.tool "$TMP_REPRO/wave15_gr.json" > /dev/null

echo "=== [4/5] Python Implicate, AI Feynman-30, Lean Proof Factory & 8/8 SVG Figures ==="
python3 -m py_compile research-ai/cartesian_ai/*.py studio/server.py
python3 research-ai/cartesian_ai/tokenizer.py
python3 research-ai/cartesian_ai/data_factory.py --smoke-test
python3 research-ai/cartesian_ai/pde_data.py --smoke-test
python3 research-ai/cartesian_ai/export_native.py --self-test
python3 research-ai/cartesian_ai/eval_closed_loop.py --out "$TMP_REPRO/closed_loop_eval.json"
python3 research-ai/cartesian_ai/feynman_bench.py --out "$TMP_REPRO/feynman.json"
python3 research-ai/cartesian_ai/lean_proof_factory.py --smoke-test
python3 benchmarks/generate_figures.py
python3 - <<'PY'
import pathlib, xml.etree.ElementTree as ET
svgs = sorted(pathlib.Path("paper/figures").glob("*.svg"))
assert len(svgs) == 8, f"Expected 8 SVGs, found {len(svgs)}"
for p in svgs:
    ET.parse(p)
print(f"Validated {len(svgs)}/8 XML-clean publication SVG figures.")
PY

echo "=== [5/5] Interactive 6-Lab Studio Syntax & Unified Workstation Server Self-Test ==="
node --check studio/app.js
python3 studio/server.py --self-test

echo "PASS: Project Cartesian Paper v0.7.0 reproducibility verification complete."
