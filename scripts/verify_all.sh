#!/usr/bin/env bash
# Build every engine and run every test suite.
#
#   scripts/verify_all.sh [--skip-ledger]
#
#   --skip-ledger   leave out the checks of ledger, figures and texts. reproduce_paper.sh --update runs them
#                   after it has replaced the published values.
#
# Needs cargo, elan, CMake with a C++23 compiler, Python 3 (standard library) and Node.js. Tests that
# need PyTorch are skipped when it is not installed; CI runs them in a separate job. Build trees follow
# CARTESIAN_BUILD_DIR (default build/) and CARGO_TARGET_DIR (default target/); JOBS limits parallelism.

set -euo pipefail

LEDGER=1
case "${1:-}" in
    "") ;;
    --skip-ledger) LEDGER=0 ;;
    *) echo "usage: $0 [--skip-ledger]" >&2; exit 2 ;;
esac

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
export PATH="${HOME}/.elan/bin:${HOME}/.cargo/bin:${PATH}"
export PYTHONDONTWRITEBYTECODE=1
export CARTESIAN_BUILD_DIR="${CARTESIAN_BUILD_DIR:-${ROOT_DIR}/build}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${ROOT_DIR}/target}"
JOBS="${JOBS:-$(nproc)}"
WORK="$(mktemp -d -t cartesian_verify_XXXXXX)"
trap 'rm -rf "${WORK}"' EXIT

section() { printf '\n=== %s ===\n' "$1"; }

section "C++23 engines"
cmake -S . -B "${CARTESIAN_BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON -DCARTESIAN_WERROR=ON >/dev/null
cmake --build "${CARTESIAN_BUILD_DIR}" -j "${JOBS}"
ctest --test-dir "${CARTESIAN_BUILD_DIR}" --output-on-failure --no-tests=error

section "Lean 4 library: build, sources, axioms, checker"
(cd engines/axioma && lake build)
scripts/verify_lean.sh

section "Rust workspace"
cargo test --workspace --locked -j "${JOBS}"
cargo build --release --workspace --locked -j "${JOBS}"
"${CARGO_TARGET_DIR}/release/cartesian-cli"

section "Python: Implicate"
AI=research-ai/cartesian_ai
python3 "${AI}/tokenizer.py"
python3 "${AI}/data_factory.py" --smoke-test
python3 "${AI}/pde_data.py" --smoke-test
python3 "${AI}/export_native.py" --self-test
python3 "${AI}/native_bridge.py" --self-test
python3 "${AI}/lean_proof_factory.py" --smoke-test
python3 -m unittest discover -s research-ai/tests -t research-ai
python3 "${AI}/export_native.py" --generate-test --out "${WORK}/untrained.ctsn"
"${CARTESIAN_BUILD_DIR}/engines/implicate-rt/test_implicate_rt" --load "${WORK}/untrained.ctsn"

section "Studio"
CARTESIAN_REQUIRE_NATIVE=1 python3 -m unittest discover -s studio/tests
node --test studio/tests/test_app.cjs
python3 studio/server.py --self-test --require-rust-eval
python3 studio/server.py --self-test --ctsn "${WORK}/untrained.ctsn"

section "Tools"
python3 scripts/test_check_export.py
python3 scripts/test_reproduce_paper.py
if [[ "${LEDGER}" -eq 1 ]]; then
    python3 scripts/test_compare_results.py
    python3 scripts/test_check_claims.py
    python3 scripts/test_released_models_heldout.py
    python3 scripts/test_implicate_v3_heldout.py
    python3 scripts/test_external_baselines_heldout.py
    python3 scripts/test_hybrid_validation.py
    python3 scripts/test_generate_figures.py
    python3 scripts/check_claims.py --strict-text
else
    echo "Checks of ledger, figures and texts left out on request."
fi

printf '\nPASS: all engines built and all test suites passed.\n'
