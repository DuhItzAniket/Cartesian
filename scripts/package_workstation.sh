#!/usr/bin/env bash
# Build the workstation bundle: the native programs, the Studio page and its server.
#
#   scripts/package_workstation.sh [--out-dir DIR] [--version NAME] [--jobs N]
#
# Every binary is rebuilt from the current sources (incrementally, by cargo, lake and cmake), so the
# bundle cannot contain a stale program. File order, owners and timestamps in the archive are fixed; the
# same commit, toolchains and checkout path give the same archive. BUILD_INFO.json records the commit.
#
# The bundle needs a Linux system with a glibc at least as new as the build machine's, and Python 3.10+
# (standard library only) for the Studio server. Test an archive with scripts/smoke_test_bundle.sh.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${REPO_ROOT}/build/dist"
VERSION=""
JOBS="$(nproc)"

usage() { sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out-dir) OUT_DIR="$2"; shift 2 ;;
        --version) VERSION="$2"; shift 2 ;;
        --jobs) JOBS="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
done

export PATH="${HOME}/.elan/bin:${HOME}/.cargo/bin:${PATH}"
export PYTHONDONTWRITEBYTECODE=1

COMMIT="$(git -C "${REPO_ROOT}" rev-parse HEAD)"
DIRTY=false
[[ -z "$(git -C "${REPO_ROOT}" status --porcelain)" ]] || DIRTY=true
SOURCE_DATE_EPOCH="$(git -C "${REPO_ROOT}" log -1 --format=%ct)"
export SOURCE_DATE_EPOCH
VERSION="${VERSION:-dev-${COMMIT:0:12}}"
if [[ ! "${VERSION}" =~ ^[A-Za-z0-9._+-]+$ ]]; then
    echo "Invalid version: ${VERSION}" >&2
    exit 2
fi

mkdir -p "${OUT_DIR}"
OUT_DIR="$(cd "${OUT_DIR}" && pwd)"
PKG_NAME="cartesian-workstation-${VERSION}-linux-$(uname -m)"
TARBALL="${OUT_DIR}/${PKG_NAME}.tar.gz"
BUILD_DIR="${CARTESIAN_BUILD_DIR:-${REPO_ROOT}/build}"
TARGET_DIR="${CARGO_TARGET_DIR:-${REPO_ROOT}/target}"

echo "[package] Lean: axioma-check"
(cd "${REPO_ROOT}/engines/axioma" && lake build axioma-check)
echo "[package] C++: implicate_infer, test_implicate_rt"
cmake -S "${REPO_ROOT}" -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON >/dev/null
cmake --build "${BUILD_DIR}" --target implicate_infer test_implicate_rt -j "${JOBS}"
echo "[package] Rust: cartesian-cli"
(cd "${REPO_ROOT}" && cargo build --release --locked -p cartesian-cli -j "${JOBS}")

STAGE_ROOT="$(mktemp -d -t cartesian_pkg_XXXXXX)"
trap 'rm -rf "${STAGE_ROOT}"' EXIT
BUNDLE="${STAGE_ROOT}/${PKG_NAME}"
mkdir -p "${BUNDLE}/bin" "${BUNDLE}/studio" "${BUNDLE}/research-ai/cartesian_ai"

cp "${TARGET_DIR}/release/cartesian-cli" \
   "${REPO_ROOT}/engines/axioma/.lake/build/bin/axioma-check" \
   "${BUILD_DIR}/studio/native/implicate_infer" \
   "${BUILD_DIR}/engines/implicate-rt/test_implicate_rt" \
   "${BUNDLE}/bin/"

cp "${REPO_ROOT}"/studio/{index.html,styles.css,app.js,server.py,expr_engine.py} "${BUNDLE}/studio/"

# Copy exactly the research-ai modules that the server imports, rather than a list kept by hand.
python3 - "${REPO_ROOT}" <<'PY' | while IFS= read -r module; do
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root / "studio"))
import server  # noqa: E402,F401

package = (root / "research-ai" / "cartesian_ai").resolve()
for mod in list(sys.modules.values()):
    origin = getattr(mod, "__file__", None)
    if origin and Path(origin).resolve().parent == package:
        print(Path(origin).resolve())
PY
    cp "${module}" "${BUNDLE}/research-ai/cartesian_ai/"
done
test -f "${BUNDLE}/research-ai/cartesian_ai/tokenizer.py"

cp "${REPO_ROOT}/README.md" "${REPO_ROOT}/LICENSE" "${REPO_ROOT}/CITATION.cff" "${BUNDLE}/"

cat > "${BUNDLE}/bin/cartesian-studio" <<'LAUNCHER'
#!/usr/bin/env bash
# Start the Studio server. Requires Python 3.10 or newer (standard library only).
set -euo pipefail
BUNDLE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
exec python3 "${BUNDLE_ROOT}/studio/server.py" "$@"
LAUNCHER

python3 - "${BUNDLE}/BUILD_INFO.json" "${VERSION}" "${COMMIT}" "${DIRTY}" "$(uname -m)" \
    "$(rustc --version)" "$(c++ --version | head -n 1)" \
    "$(cat "${REPO_ROOT}/engines/axioma/lean-toolchain")" "$(ldd --version | head -n 1)" <<'PY'
import json
import sys

out, version, commit, dirty, arch, rustc, cxx, lean, glibc = sys.argv[1:]
info = {
    "version": version,
    "git_commit": commit,
    "uncommitted_changes": dirty == "true",
    "platform": f"linux-{arch}",
    "requires": ["glibc at least as new as the build machine's", "Python 3.10+ (Studio server only)"],
    "toolchains": {"rustc": rustc, "c++": cxx, "lean": lean, "glibc": glibc},
}
with open(out, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(info, indent=2) + "\n")
PY

find "${BUNDLE}" -type d -exec chmod 0755 {} +
find "${BUNDLE}" -type f -exec chmod 0644 {} +
chmod 0755 "${BUNDLE}"/bin/*

(
    cd "${BUNDLE}"
    find . -type f ! -name CHECKSUMS.txt -printf '%P\0' | LC_ALL=C sort -z | xargs -0 sha256sum > CHECKSUMS.txt
)

tar -C "${STAGE_ROOT}" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@${SOURCE_DATE_EPOCH}" \
    --format=ustar -cf - "${PKG_NAME}" | gzip -n -9 > "${TARBALL}.tmp"
mv "${TARBALL}.tmp" "${TARBALL}"

echo "[package] $(wc -l < "${BUNDLE}/CHECKSUMS.txt") files, commit ${COMMIT}, uncommitted changes: ${DIRTY}"
(cd "${OUT_DIR}" && sha256sum "${PKG_NAME}.tar.gz")
