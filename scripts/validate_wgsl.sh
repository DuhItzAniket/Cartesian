#!/usr/bin/env bash
# Validate the WGSL written by Abscissa with an independent WGSL front end, naga.
#
#   scripts/validate_wgsl.sh [--count N]      (N shader pairs, default 200)
#
# Needs the naga command, for example from `cargo install naga-cli --version 31.0.1 --locked`. naga is a tool
# of this check only: it is not a dependency of the workspace. The small program that writes the shaders is
# built in a temporary directory against engines/abscissa.
#
# naga checks syntax, types and constant expressions. It does not run the shader and says nothing about the
# accuracy of the interval bounds; engines/ordinate/tests/wgsl.rs tests those by interpretation.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COUNT=200
while [[ $# -gt 0 ]]; do
    case "$1" in
        --count) COUNT="${2:?--count needs a number}"; shift 2 ;;
        *) echo "usage: $0 [--count N]" >&2; exit 2 ;;
    esac
done
NAGA="${NAGA:-naga}"
command -v "${NAGA}" >/dev/null || { echo "FAIL: ${NAGA} not found; see the head of this script" >&2; exit 2; }

WORK="$(mktemp -d -t cartesian_wgsl_XXXXXX)"
trap 'rm -rf "${WORK:?}"' EXIT
mkdir -p "${WORK}/src" "${WORK}/out"
cat > "${WORK}/Cargo.toml" <<TOML
[package]
name = "write-shaders"
version = "0.0.0"
edition = "2021"

[dependencies]
abscissa = { path = "${ROOT_DIR}/engines/abscissa" }

[workspace]
TOML
cat > "${WORK}/src/main.rs" <<'RUST'
use abscissa::dataset_gen::{DatasetGenConfig, DatasetGenerator};
use abscissa::parser::parse_expr;
use abscissa::tape::Tape;

fn main() {
    let mut args = std::env::args().skip(1);
    let out = std::path::PathBuf::from(args.next().unwrap());
    let count: usize = args.next().unwrap().parse().unwrap();
    let vars = ["x", "y", "z", "q", "p", "t", "u"];
    // Every operation, powers of negative bases, large exponents and constants outside the range of f32.
    let fixed = [
        "sin(x) + cos(y) * exp(x) - ln(y)", "sqrt(x) / abs(y)", "min(x, max(y, 0.5))", "(0 - x)^3 + x^(0 - 2)",
        "x^1100", "x^0.5 + y^x", "x * 1e300", "1e-300 + y", "(x + 10000000000000000) - 10000000000000000 - y", "3.25",
    ];
    let mut exprs: Vec<_> = fixed.iter().map(|s| parse_expr(s).unwrap_or_else(|e| panic!("{s}: {e:?}"))).collect();
    let mut gen = DatasetGenerator::new(DatasetGenConfig { seed: 2026, ..Default::default() });
    exprs.extend(gen.gen_batch(count.saturating_sub(fixed.len())).into_iter().map(|s| s.expr));
    let mut refused = 0;
    for (i, e) in exprs.iter().take(count).enumerate() {
        let tape = Tape::compile(e, &vars);
        for (kind, text) in [("value", tape.try_emit_wgsl("field")), ("interval", tape.try_emit_wgsl_interval("field"))] {
            match text {
                Ok(s) => std::fs::write(out.join(format!("{i:05}_{kind}.wgsl")), s).unwrap(),
                Err(why) => {
                    refused += 1;
                    println!("not written, {kind} of {e}: {why:?}");
                }
            }
        }
    }
    println!("{refused} shaders refused by the emitter");
}
RUST
CARGO_TARGET_DIR="${WORK}/target" cargo run --quiet --offline --release --manifest-path "${WORK}/Cargo.toml" -- "${WORK}/out" "${COUNT}"

# The check must be able to fail.
printf 'fn field(x: f32) -> f32 { return x + 1; }\nfn g() -> f32 { return field(true); }\n' > "${WORK}/bad.wgsl"
if "${NAGA}" "${WORK}/bad.wgsl" >/dev/null 2>&1; then
    echo "FAIL: ${NAGA} accepted a shader with a type error" >&2
    exit 1
fi

BAD=0
TOTAL=0
for f in "${WORK}/out"/*.wgsl; do
    TOTAL=$((TOTAL + 1))
    "${NAGA}" "$f" > "${WORK}/log" 2>&1 || { BAD=$((BAD + 1)); echo "--- $(basename "$f")"; head -20 "${WORK}/log"; }
done
echo "${TOTAL} shaders, ${BAD} refused by $("${NAGA}" --version | head -1)"
[[ "${BAD}" -eq 0 && "${TOTAL}" -gt 0 ]]
