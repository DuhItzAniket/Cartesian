#!/usr/bin/env bash
# Self-contained Project Cartesian Native Workstation Release Packager (Issue #18).
# Packages compiled Rust (`cartesian-cli`), Lean 4 (`axioma-check`), and C++23 (`test_implicate_rt`)
# binaries alongside the 6-Lab Studio UI, Python workstation server, and SHA-256 CHECKSUMS.txt
# into `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` inside `--out-dir`.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="/tmp/cartesian_workstation_dist"
VERSION="v0.7.0"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out-dir)
            OUT_DIR="$2"
            shift 2
            ;;
        --version)
            VERSION="$2"
            shift 2
            ;;
        -h|--help)
            echo "Usage: $0 [--out-dir <dir>] [--version <v0.7.0>]"
            exit 0
            ;;
        *)
            echo "Unknown argument: $1" >&2
            exit 1
            ;;
    esac
done

mkdir -p "${OUT_DIR}"
OUT_DIR="$(cd "${OUT_DIR}" && pwd)"
PKG_NAME="cartesian-workstation-${VERSION}-linux-x86_64"
TARBALL="${OUT_DIR}/${PKG_NAME}.tar.gz"

export PATH="${HOME}/.elan/bin:${HOME}/.cargo/bin:${PATH}"

# 1. Ensure release binaries are built
RUST_CLI_BIN="${REPO_ROOT}/target/release/cartesian-cli"
if [[ ! -x "${RUST_CLI_BIN}" ]]; then
    echo "[package_workstation] Building Rust cartesian-cli (release)..."
    (cd "${REPO_ROOT}" && cargo build --release -p cartesian-cli)
fi

if [[ ! -x "${REPO_ROOT}/engines/axioma/.lake/build/bin/axioma-check" ]]; then
    echo "[package_workstation] Building Lean 4 axioma-check..."
    (cd "${REPO_ROOT}/engines/axioma" && lake build axioma-check)
fi

if [[ ! -x "${REPO_ROOT}/build/engines/implicate-rt/test_implicate_rt" ]]; then
    echo "[package_workstation] Building C++23 test_implicate_rt (Release)..."
    cmake -S "${REPO_ROOT}" -B "${REPO_ROOT}/build" -DCMAKE_BUILD_TYPE=Release >/dev/null
    cmake --build "${REPO_ROOT}/build" --target test_implicate_rt -j"$(nproc)" >/dev/null
fi

STAGE_ROOT="$(mktemp -d -t cartesian_pkg_XXXXXX)"
trap 'rm -rf "${STAGE_ROOT}"' EXIT

BUNDLE="${STAGE_ROOT}/${PKG_NAME}"
mkdir -p "${BUNDLE}/bin" "${BUNDLE}/studio" "${BUNDLE}/research-ai/cartesian_ai"

# 2. Copy native compiled binaries
cp -p "${RUST_CLI_BIN}" "${BUNDLE}/bin/cartesian-cli"
cp -p "${REPO_ROOT}/engines/axioma/.lake/build/bin/axioma-check" "${BUNDLE}/bin/axioma-check"
cp -p "${REPO_ROOT}/build/engines/implicate-rt/test_implicate_rt" "${BUNDLE}/bin/test_implicate_rt"

# 3. Copy 6-Lab Studio UI, server, and minimal Python runtime modules required by server.py
cp -p "${REPO_ROOT}/studio/index.html" "${BUNDLE}/studio/"
cp -p "${REPO_ROOT}/studio/styles.css" "${BUNDLE}/studio/"
cp -p "${REPO_ROOT}/studio/app.js" "${BUNDLE}/studio/"
cp -p "${REPO_ROOT}/studio/server.py" "${BUNDLE}/studio/"

for mod in __init__.py tokenizer.py data_factory.py drive_vault.py pde_data.py eval_closed_loop.py; do
    cp -p "${REPO_ROOT}/research-ai/cartesian_ai/${mod}" "${BUNDLE}/research-ai/cartesian_ai/${mod}"
done

# 4. Copy top-level documentation & citation metadata
cp -p "${REPO_ROOT}/README.md" "${BUNDLE}/README.md"
cp -p "${REPO_ROOT}/LICENSE" "${BUNDLE}/LICENSE"
cp -p "${REPO_ROOT}/CITATION.cff" "${BUNDLE}/CITATION.cff"

# 5. Create standalone launcher `bin/cartesian-studio` wired to bundled paths
cat > "${BUNDLE}/bin/cartesian-studio" << 'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
BUNDLE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export CARTESIAN_BUNDLE_ROOT="${BUNDLE_ROOT}"
exec python3 "${BUNDLE_ROOT}/studio/server.py" "$@"
LAUNCHER
chmod 0755 "${BUNDLE}/bin/cartesian-studio"

# 6. Patch server.py inside bundle so bundled bin/ paths are detected automatically when run standalone
python3 - "${BUNDLE}/studio/server.py" << 'PATCH'
import sys
from pathlib import Path

p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
old = '''def _detect_binaries() -> Dict[str, Dict[str, Any]]:
    rust_rel = _REPO_ROOT / "engines" / "target" / "release" / "cartesian-cli"
    rust_dbg = _REPO_ROOT / "engines" / "target" / "debug" / "cartesian-cli"
    rust_bin = rust_rel if rust_rel.exists() else rust_dbg
    cpp_bin = _REPO_ROOT / "build" / "engines" / "implicate-rt" / "test_implicate_rt"
    lean_bin = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"'''
new = '''def _resolve_bin(bundled_name: str, fallback: Path) -> Path:
    bundled = _REPO_ROOT / "bin" / bundled_name
    return bundled if bundled.exists() else fallback


def _detect_binaries() -> Dict[str, Dict[str, Any]]:
    rust_rel = _REPO_ROOT / "engines" / "target" / "release" / "cartesian-cli"
    rust_dbg = _REPO_ROOT / "engines" / "target" / "debug" / "cartesian-cli"
    rust_bin = _resolve_bin("cartesian-cli", rust_rel if rust_rel.exists() else rust_dbg)
    cpp_bin = _resolve_bin("test_implicate_rt", _REPO_ROOT / "build" / "engines" / "implicate-rt" / "test_implicate_rt")
    lean_bin = _resolve_bin("axioma-check", _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check")'''
assert old in txt, "Expected _detect_binaries block in studio/server.py"
txt = txt.replace(old, new, 1)
txt = txt.replace(
    'lean_bin = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"',
    'lean_bin = _resolve_bin("axioma-check", _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check")',
)
p.write_text(txt, encoding="utf-8")
PATCH

# 7. Emit deterministic SHA-256 CHECKSUMS.txt covering every bundled file
(
    cd "${BUNDLE}"
    find . -type f ! -name CHECKSUMS.txt | sort | sed 's|^\./||' | xargs sha256sum > CHECKSUMS.txt
)

# 8. Build tarball
tar -C "${STAGE_ROOT}" -czf "${TARBALL}" "${PKG_NAME}"
TAR_SHA="$(sha256sum "${TARBALL}" | awk '{print $1}')"
TAR_BYTES="$(stat -c '%s' "${TARBALL}")"
FILE_COUNT="$(wc -l < "${BUNDLE}/CHECKSUMS.txt")"
echo "[package_workstation] Built ${TARBALL} (${TAR_BYTES} bytes, ${FILE_COUNT} files + CHECKSUMS.txt, sha256=${TAR_SHA})"
