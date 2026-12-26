#!/usr/bin/env bash
# Rebuild everything, rerun the published benchmarks and compare the results with benchmarks/results.
#
#   scripts/reproduce_paper.sh [--out DIR] [--skip-verify]
#
# The script fails if any test fails or if any compared value differs from the published one by more than
# the tolerance documented in scripts/compare_results.py. Times and rates are not compared. Results that
# need a GPU or trained weights are listed at the end as not reproduced.
#
# With --out the regenerated files are kept, together with PROVENANCE.json (commit, toolchains and the
# SHA-256 of every file). Published files in the source tree are never changed.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"
OUT=""
VERIFY=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --out) OUT="$2"; shift 2 ;;
        --skip-verify) VERIFY=0; shift ;;
        *) echo "usage: $0 [--out DIR] [--skip-verify]" >&2; exit 2 ;;
    esac
done

export PATH="${HOME}/.elan/bin:${HOME}/.cargo/bin:${PATH}"
export PYTHONDONTWRITEBYTECODE=1
export CARTESIAN_BUILD_DIR="${CARTESIAN_BUILD_DIR:-${REPO_ROOT}/build}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${REPO_ROOT}/target}"
JOBS="${JOBS:-$(nproc)}"
export JOBS

WORK="$(mktemp -d -t cartesian_repro_XXXXXX)"
if [[ -n "${OUT}" ]]; then
    mkdir -p "${OUT}"
    GEN="$(cd "${OUT}" && pwd)"
else
    GEN="${WORK}/results"
    mkdir "${GEN}"
fi

# Some programs write to their published location. Work from a snapshot and put it back on exit.
cp -a benchmarks/results "${WORK}/published"
cp -a paper/figures "${WORK}/figures"
restore() {
    cp -a "${WORK}/published/." benchmarks/results/
    cp -a "${WORK}/figures/." paper/figures/
    rm -rf "${WORK}"
}
trap restore EXIT

if [[ "${VERIFY}" -eq 1 ]]; then
    echo "=== [1/4] Build and test all engines ==="
    scripts/verify_all.sh
else
    echo "=== [1/4] Build all engines (tests skipped on request) ==="
    cmake -S . -B "${CARTESIAN_BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON >/dev/null
    cmake --build "${CARTESIAN_BUILD_DIR}" -j "${JOBS}"
    (cd engines/axioma && lake build)
    cargo build --release --workspace --locked -j "${JOBS}"
fi

echo "=== [2/4] Rerun the benchmarks ==="
CPP="${CARTESIAN_BUILD_DIR}/engines"
RUST="${CARGO_TARGET_DIR}/release"
AI=research-ai/cartesian_ai
run() {
    echo "--- $*"
    "$@" > "${WORK}/log.txt" 2> "${WORK}/err.txt" || { cat "${WORK}/log.txt" "${WORK}/err.txt"; echo "FAIL: $1" >&2; exit 1; }
}

run "${CPP}/applicate/bench_physics" "${GEN}/physics.json"
run "${RUST}/bench_affine" "${GEN}/affine.json"
run "${RUST}/bench_implicit1k" "${GEN}/implicit1k.json"
run "${CPP}/applicate/bench_wave10" "${GEN}/wave10.json"
run "${CPP}/applicate/bench_wave12" "${GEN}/wave12.json" --affine-json "${GEN}/affine.json"
run "${CPP}/applicate/bench_pdebench_ood" "${GEN}/wave13_pde.json" --implicit1k-json "${GEN}/implicit1k.json"
run "${CPP}/spissitude/bench_wave15_gr" "${GEN}/wave15_gr.json"
# cartesian_bench has no output option: it always writes to benchmarks/results.
rm benchmarks/results/rust_and_lean_benchmarks.json
run "${RUST}/cartesian_bench"
mv benchmarks/results/rust_and_lean_benchmarks.json "${GEN}/rust_and_lean.json"
run python3 "${AI}/bench_ai.py" --out "${GEN}/implicate_ablation.json"
run python3 "${AI}/eval_closed_loop.py" --out "${GEN}/closed_loop_eval.json"
run python3 "${AI}/feynman_bench.py" --out "${GEN}/feynman.json"
run python3 "${AI}/lean_prover_bench.py" --out "${GEN}/prover.json"
run python3 "${AI}/lean_proof_factory.py" --dataset-id lean_proofs_smoke_100 --vault-root "${WORK}/vault"
cp "${WORK}/vault/datasets/lean_proofs_smoke_100/manifest.json" "${GEN}/proof_factory.json"
run "${RUST}/cartesian-cli" export-dataset --num-samples 50000 --out "${WORK}/dataset.jsonl" --json-summary
cp "${WORK}/log.txt" "${GEN}/exporter.json"
run "${RUST}/cartesian-cli" export-dataset --num-samples 100000 --shards 10 --out-dir "${WORK}/shards" --json-summary
cp "${WORK}/log.txt" "${GEN}/sharded_exporter.json"
rm -rf "${WORK}/dataset.jsonl" "${WORK}/shards"

echo "=== [3/4] Compare with the published results ==="
STATUS=0
python3 scripts/compare_results.py --generated "${GEN}" --published "${WORK}/published" || STATUS=1

echo "=== [4/4] Figures ==="
cp -a "${WORK}/published/." benchmarks/results/
run python3 benchmarks/generate_figures.py
if diff -rq "${WORK}/figures" paper/figures; then
    echo "ok    $(find paper/figures -name '*.svg' | wc -l) figures are generated from the published JSON files, byte for byte"
else
    echo "FAIL: committed figures differ from the output of benchmarks/generate_figures.py" >&2
    STATUS=1
fi

python3 - "${GEN}" <<'PY'
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

out = Path(sys.argv[1])


def first_line(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines()[0]


record = {
    "git_commit": first_line("git", "rev-parse", "HEAD"),
    "uncommitted_changes": bool(subprocess.run(["git", "status", "--porcelain", "--", "engines", "research-ai", "scripts"],
                                               capture_output=True, text=True, check=True).stdout),
    "toolchains": {
        "rustc": first_line("rustc", "--version"),
        "c++": first_line("c++", "--version"),
        "lean": Path("engines/axioma/lean-toolchain").read_text().strip(),
        "python": platform.python_version(),
        "libc": " ".join(platform.libc_ver()),
    },
    "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob("*.json")) if p.name != "PROVENANCE.json"},
}
(out / "PROVENANCE.json").write_text(json.dumps(record, indent=2) + "\n")
PY
[[ -z "${OUT}" ]] || echo "Regenerated files and PROVENANCE.json: ${GEN}"

if [[ "${STATUS}" -ne 0 ]]; then
    echo "FAIL: the published results were not reproduced." >&2
    exit 1
fi
if [[ "${VERIFY}" -eq 1 ]]; then
    echo "PASS: all tests passed and every compared result was reproduced."
else
    echo "PASS: every compared result was reproduced (test suites were skipped)."
fi
