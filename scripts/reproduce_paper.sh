#!/usr/bin/env bash
# Rebuild everything, rerun the published benchmarks and compare the results with benchmarks/results.
#
#   scripts/reproduce_paper.sh [--out DIR] [--skip-verify] [--with-models] [--update [--force]]
#
#   --out DIR       keep the regenerated files and PROVENANCE.json (commit, compilers, processor, load, SHA-256)
#   --skip-verify   build, but do not run the test suites
#   --with-models   also run the programs that need NumPy and PyTorch: baselines on the physics-45m records,
#                   training and evaluation of the small CPU model, parity of the C++ runtime. About half an
#                   hour on four cores. TORCH_PYTHON names the interpreter (default python3); VAULT_ROOT keeps the
#                   generated data sets between runs.
#   --update        replace benchmarks/results, PROVENANCE.json, benchmarks/claims.json and paper/figures by
#                   the new results. Refused if the tree has uncommitted changes or other programs use more
#                   than 10 % of the processors, because timings are published too; --force overrides this
#                   and is recorded in PROVENANCE.json. Ledger, figures and texts are checked after the
#                   replacement. Quoted numbers that no longer agree are listed and do not undo it.
#
# Without --update no file of the source tree is changed, and the script fails if any test fails or if any
# compared value differs from the published one by more than the tolerance documented in
# scripts/compare_results.py. Times and rates are not compared. Results that need a GPU or weights that are
# not in the repository are listed at the end as not reproduced.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"
OUT=""
VERIFY=1
MODELS=0
UPDATE=0
FORCE=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --out) OUT="${2:?--out needs a directory}"; shift 2 ;;
        --skip-verify) VERIFY=0; shift ;;
        --with-models) MODELS=1; shift ;;
        --update) UPDATE=1; shift ;;
        --force) FORCE=1; shift ;;
        *) echo "usage: $0 [--out DIR] [--skip-verify] [--with-models] [--update [--force]]" >&2; exit 2 ;;
    esac
done
if [[ "${UPDATE}" -eq 1 && "${FORCE}" -eq 0 && -n "$(git status --porcelain)" ]]; then
    echo "FAIL: --update refused: the tree has uncommitted changes (--force overrides)" >&2
    exit 1
fi
TORCH_PYTHON="${TORCH_PYTHON:-python3}"
if ! python3 -c "import numpy"; then
    echo "FAIL: the structure search needs NumPy in python3" >&2
    exit 1
fi
if [[ "${MODELS}" -eq 1 ]] && ! "${TORCH_PYTHON}" -c "import numpy, torch"; then
    echo "FAIL: --with-models needs NumPy and PyTorch in ${TORCH_PYTHON} (set TORCH_PYTHON)" >&2
    exit 2
fi

export PATH="${HOME}/.elan/bin:${HOME}/.cargo/bin:${PATH}"
export PYTHONDONTWRITEBYTECODE=1
export CARTESIAN_BUILD_DIR="${CARTESIAN_BUILD_DIR:-${REPO_ROOT}/build}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${REPO_ROOT}/target}"
JOBS="${JOBS:-$(nproc)}"
export JOBS

if [[ -n "${OUT}" && -d "${OUT}" && -n "$(ls -A "${OUT}")" ]]; then
    echo "FAIL: ${OUT} is not empty; results of different runs must not be mixed" >&2
    exit 2
fi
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

# Checked again after the build; this saves the time for building and testing if the machine is not idle.
if [[ "${UPDATE}" -eq 1 && "${FORCE}" -eq 0 ]] && ! python3 scripts/provenance.py start --out "${WORK}/start.json" --max-busy 0.1; then
    echo "FAIL: --update refused (--force overrides)" >&2
    exit 1
fi

if [[ "${VERIFY}" -eq 1 ]]; then
    echo "=== [1/4] Build and test all engines ==="
    # During an update the texts may already quote the new values, so ledger and texts are checked in step 4.
    if [[ "${UPDATE}" -eq 1 ]]; then scripts/verify_all.sh --skip-ledger; else scripts/verify_all.sh; fi
else
    echo "=== [1/4] Build all engines (tests skipped on request) ==="
    cmake -S . -B "${CARTESIAN_BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON >/dev/null
    cmake --build "${CARTESIAN_BUILD_DIR}" -j "${JOBS}"
    (cd engines/axioma && lake build)
    cargo build --release --workspace --locked -j "${JOBS}"
fi

echo "=== [2/4] Rerun the benchmarks ==="
if [[ "${UPDATE}" -eq 1 ]]; then
    python3 scripts/provenance.py start --out "${WORK}/start.json" --torch-python "${TORCH_PYTHON}" --max-busy 0.1 || {
        [[ "${FORCE}" -eq 1 ]] || { echo "FAIL: --update refused (--force overrides)" >&2; exit 1; }
    }
else
    python3 scripts/provenance.py start --out "${WORK}/start.json" --torch-python "${TORCH_PYTHON}"
fi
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
run "${CPP}/applicate/bench_solver_sweep" "${GEN}/wave13_pde.json" --implicit1k-json "${GEN}/implicit1k.json"
run "${CPP}/spissitude/bench_wave15_gr" "${GEN}/wave15_gr.json"
run "${CPP}/applicate/bench_applicate_gates" "${GEN}/applicate_gates.json"
run "${RUST}/cartesian_bench" "${GEN}/rust_and_lean.json"
run python3 "${AI}/bench_ai.py" --out "${GEN}/implicate_ablation.json"
run python3 "${AI}/eval_closed_loop.py" --out "${GEN}/closed_loop_eval.json"
run python3 "${AI}/feynman_bench.py" --out "${GEN}/feynman.json"
run python3 "${AI}/feynman_bench.py" --mode search --out "${GEN}/feynman_structure_search.json"
run python3 "${AI}/lean_prover_bench.py" --out "${GEN}/prover.json"
run python3 "${AI}/lean_proof_factory.py" --dataset-id lean_proofs_smoke_100 --vault-root "${WORK}/vault"
cp "${WORK}/vault/datasets/lean_proofs_smoke_100/manifest.json" "${GEN}/proof_factory.json"
run "${RUST}/cartesian-cli" export-dataset --num-samples 50000 --out "${WORK}/dataset.jsonl" --json-summary
cp "${WORK}/log.txt" "${GEN}/exporter.json"
run "${RUST}/cartesian-cli" export-dataset --num-samples 100000 --shards 10 --out-dir "${WORK}/shards" --json-summary
cp "${WORK}/log.txt" "${GEN}/sharded_exporter.json"
run python3 scripts/check_export.py --shards "${WORK}/shards" --summary "${GEN}/sharded_exporter.json"
rm -rf "${WORK}/dataset.jsonl" "${WORK}/shards"
# The path of the checker is recorded in the output; a relative one does not depend on the machine.
run env CARTESIAN_AXIOMA_CHECK=engines/axioma/.lake/build/bin/axioma-check \
    "${RUST}/cartesian-cli" fuzz-certificates --json "${GEN}/certificate_fuzz.json"
run python3 studio/server.py --self-test --require-rust-eval --self-test-json "${GEN}/studio_self_test.json"

if [[ "${MODELS}" -eq 1 ]]; then
    VAULT="${VAULT_ROOT:-${WORK}/vault}"
    run "${TORCH_PYTHON}" scripts/physics45m_baselines.py --vault-root "${VAULT}" --out "${GEN}/l4_physics_45m_baselines.json"
    # The FP32 runtime must agree with PyTorch; INT8 is an approximation and is only reported.
    run "${TORCH_PYTHON}" research-ai/tests/test_native_parity.py --measure --train-steps 800 --prompts 1000 --decode 60
    cp "${WORK}/log.txt" "${GEN}/implicate_rt_parity.json"
    run python3 -c 'import json, sys; assert json.load(open(sys.argv[1]))["fp32"]["max_abs_dlogit"] < 1e-3' "${GEN}/implicate_rt_parity.json"
    # A run that was interrupted is continued if VAULT_ROOT is kept.
    [[ -f "${VAULT}/datasets/physics_v1_cpu/manifest.json" ]] || run "${TORCH_PYTHON}" "${AI}/physics_data.py" --dataset-id physics_v1_cpu \
        --num-samples 24000 --shard-size 2000 --seed 41 --vault-root "${VAULT}" --workers 2
    [[ -f "${VAULT}/datasets/math_v1_cpu/manifest.json" ]] || run "${TORCH_PYTHON}" "${AI}/data_factory.py" --dataset-id math_v1_cpu \
        --num-samples 12000 --shard-size 2000 --seed 42 --disambiguate-tasks --vault-root "${VAULT}"
    run "${TORCH_PYTHON}" "${AI}/train.py" --config research-ai/configs/implicate_v3_cpu_small.yaml --run-name cpu_small \
        --vault-root "${VAULT}" --eval-every 500
    run "${TORCH_PYTHON}" "${AI}/evaluate.py" --checkpoint "${VAULT}/runs/cpu_small/checkpoints/best.pt" --vault-root "${VAULT}" \
        --sr-bench benchmarks/cartesian_sr_bench.json --out "${WORK}/eval.json" \
        --require "test_unseen_constants/model/overall/recovered>=0.65"
    python3 -c 'import json, sys; json.dump(json.load(open(sys.argv[1])), open(sys.argv[2], "w"), indent=1)' \
        "${WORK}/eval.json" "${GEN}/implicate_cpu_small_eval.json"
fi
python3 scripts/provenance.py finish --start "${WORK}/start.json" --generated "${GEN}" --out "${GEN}/PROVENANCE.json"

echo "=== [3/4] Compare with the published results ==="
STATUS=0
TEXTS_DIFFER=0
# An update is prepared in a copy, which replaces the published files only if every step succeeds.
cp -a "${WORK}/published" "${WORK}/next"
cp benchmarks/claims.json "${WORK}/claims.json"
COMPARE=(python3 scripts/compare_results.py --generated "${GEN}" --published "${WORK}/next")
[[ "${MODELS}" -eq 0 ]] || COMPARE+=(--with-models)
[[ "${UPDATE}" -eq 0 ]] || COMPARE+=(--update)
"${COMPARE[@]}" || STATUS=1

echo "=== [4/4] Claims ledger and figures ==="
# Every entry of the ledger must have a value now, unless it needs a program that was not run.
COMPLETE=(--complete)
[[ "${MODELS}" -eq 1 ]] || COMPLETE+=(pytorch)
if [[ "${UPDATE}" -eq 1 && "${STATUS}" -eq 0 ]]; then
    python3 scripts/provenance.py publish --generated "${GEN}" --published "${WORK}/next"
    run python3 benchmarks/generate_figures.py --results "${WORK}/next" --out "${WORK}/figures_next"
    python3 scripts/check_claims.py --results "${WORK}/next" --ledger "${WORK}/claims.json" --update "${COMPLETE[@]}"
    rm -rf "${WORK:?}/published" "${WORK:?}/figures"
    cp "${WORK}/claims.json" benchmarks/claims.json
    mv "${WORK}/next" "${WORK}/published"
    mv "${WORK}/figures_next" "${WORK}/figures"
    cp -a "${WORK}/published/." benchmarks/results/
    cp -a "${WORK}/figures/." paper/figures/
    echo "Updated: benchmarks/results, benchmarks/claims.json, paper/figures. Review the differences with git diff."
    # What verify_all.sh left out. Texts can only be corrected now, so a difference there does not undo the update.
    for name in compare_results check_claims generate_figures; do run python3 "scripts/test_${name}.py"; done
    python3 scripts/check_claims.py --strict-text || TEXTS_DIFFER=1
else
    cp -a "${WORK}/published/." benchmarks/results/
    python3 scripts/check_claims.py --strict-text || STATUS=1
    run python3 benchmarks/generate_figures.py --out "${WORK}/figures_new"
    if diff -rq "${WORK}/figures" "${WORK}/figures_new"; then
        echo "ok    $(find "${WORK}/figures_new" -name '*.svg' | wc -l) figures are generated from the published JSON files, byte for byte"
    else
        echo "FAIL: committed figures differ from the output of benchmarks/generate_figures.py" >&2
        STATUS=1
    fi
    # The programs that draw and check must also accept the files just generated, whether or not they agree.
    if [[ "${UPDATE}" -eq 0 ]]; then
        python3 scripts/compare_results.py --generated "${GEN}" --published "${WORK}/next" --update >/dev/null
        run python3 benchmarks/generate_figures.py --results "${WORK}/next" --out "${WORK}/figures_next"
        run python3 scripts/check_claims.py --results "${WORK}/next" --sources-only "${COMPLETE[@]}"
    fi
fi
[[ -z "${OUT}" ]] || echo "Regenerated files and PROVENANCE.json: ${GEN}"

if [[ "${STATUS}" -ne 0 ]]; then
    echo "FAIL: the published results were not reproduced or are inconsistent, see above." >&2
    exit 1
fi
if [[ "${TEXTS_DIFFER}" -eq 1 ]]; then
    echo "DONE: published results replaced. The texts do not agree with them yet: correct the lines marked FAIL above,"
    echo "      then run scripts/verify_all.sh."
elif [[ "${UPDATE}" -eq 1 ]]; then
    echo "PASS: published results replaced; ledger, figures and texts agree with them."
elif [[ "${VERIFY}" -eq 1 ]]; then
    echo "PASS: all tests passed and every compared result was reproduced."
else
    echo "PASS: every compared result was reproduced (test suites were skipped)."
fi
