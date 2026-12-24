#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.elan/bin:$PATH"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=== [1/4] Building & Testing C++23 Engines (Applicate & Spissitude) ==="
cmake -S "$ROOT_DIR" -B "$ROOT_DIR/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$ROOT_DIR/build" -j"$(nproc)"
ctest --test-dir "$ROOT_DIR/build" --output-on-failure

echo ""
echo "=== [2/4] Building & Kernel-Checking Lean 4 Formal Engine (Axioma) ==="
(cd "$ROOT_DIR/engines/axioma" && lake build)

echo ""
echo "=== [3/4] Building & Testing Rust Engines (Abscissa, Ordinate) + Polyglot CLI ==="
(cd "$ROOT_DIR" && cargo test --workspace)
(cd "$ROOT_DIR" && cargo run -p cartesian-cli)

echo ""
echo "=== [4/4] Verifying Implicate AI Tokenizer (Zero Pretrained Weights) ==="
python3 "$ROOT_DIR/research-ai/cartesian_ai/tokenizer.py"

echo ""
echo "=== ALL 6 AXES BUILT & VERIFIED ==="
