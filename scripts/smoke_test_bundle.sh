#!/usr/bin/env bash
# Test a workstation bundle as a user of another machine would see it.
#
#   scripts/smoke_test_bundle.sh TARBALL [--hide DIR]...
#
# The archive is extracted to a new directory and every bundled program is run inside a mount namespace
# in which the source tree (and each --hide directory) is covered by an empty file system, with a minimal
# environment. A program that still depends on the build machine's files fails here. Needs permission to
# create a mount namespace: root, passwordless sudo, or unprivileged user namespaces.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ "${1:-}" == "--inside" ]]; then
    BUNDLE="$2"
    WORK="$3"
    shift 3
    for dir in "$@"; do
        mount -t tmpfs -o ro,size=4k tmpfs "${dir}"
    done
    cd "${WORK}"
    if [[ -e "${REPO_ROOT}/Cargo.toml" ]]; then
        echo "The source tree is still visible" >&2
        exit 1
    fi
    PYTHON_DIR="$(dirname "$(readlink -f "$(command -v python3)")")"
    clean() { env -i HOME="${WORK}" TMPDIR="${WORK}" LANG=C.UTF-8 PATH="${PYTHON_DIR}:/usr/bin:/bin" "$@"; }

    echo "--- bin/cartesian-cli (runs the bundled Lean checker)"
    clean "${BUNDLE}/bin/cartesian-cli"
    echo "--- bin/cartesian-cli export-dataset"
    clean "${BUNDLE}/bin/cartesian-cli" export-dataset --num-samples 50 --out "${WORK}/samples.jsonl"
    [[ "$(wc -l < "${WORK}/samples.jsonl")" -eq 50 ]]
    echo "--- bin/test_implicate_rt"
    clean "${BUNDLE}/bin/test_implicate_rt"
    echo "--- bin/cartesian-studio --self-test"
    clean "${BUNDLE}/bin/cartesian-studio" --self-test --require-rust-eval
    echo "--- bin/cartesian-studio --self-test --ctsn (untrained weights, native decoder)"
    clean "${BUNDLE}/bin/cartesian-studio" --self-test --require-rust-eval --ctsn "${WORK}/untrained.ctsn"
    exit 0
fi

if [[ $# -lt 1 || ! -f "$1" ]]; then
    echo "usage: $0 TARBALL [--hide DIR]..." >&2
    exit 2
fi
TARBALL="$(readlink -f "$1")"
shift
HIDE=("${REPO_ROOT}")
while [[ $# -gt 0 ]]; do
    [[ "$1" == "--hide" && $# -ge 2 ]] || { echo "usage: $0 TARBALL [--hide DIR]..." >&2; exit 2; }
    HIDE+=("$(readlink -f "$2")")
    shift 2
done

WORK="$(mktemp -d -t cartesian_smoke_XXXXXX)"
trap 'rm -rf "${WORK}"' EXIT
for dir in "${HIDE[@]}"; do
    case "${WORK}/" in "${dir}"/*) echo "Temporary directory lies inside ${dir}; set TMPDIR elsewhere" >&2; exit 2 ;; esac
done

tar -C "${WORK}" -xzf "${TARBALL}"
BUNDLE="$(find "${WORK}" -mindepth 1 -maxdepth 1 -type d)"
(cd "${BUNDLE}" && sha256sum --quiet -c CHECKSUMS.txt)
# No file may be missing from the checksum list.
diff <(cd "${BUNDLE}" && find . -type f ! -name CHECKSUMS.txt -printf '%P\n' | LC_ALL=C sort) \
     <(cut -c 67- "${BUNDLE}/CHECKSUMS.txt")
echo "Checksums verified: $(wc -l < "${BUNDLE}/CHECKSUMS.txt") files"
PYTHONDONTWRITEBYTECODE=1 python3 "${REPO_ROOT}/research-ai/cartesian_ai/export_native.py" \
    --generate-test --out "${WORK}/untrained.ctsn" >/dev/null

cp "${BASH_SOURCE[0]}" "${WORK}/smoke.sh"
# The copy computes REPO_ROOT from its own location, so pass the real one on.
sed -i "s|^REPO_ROOT=.*|REPO_ROOT=$(printf '%q' "${REPO_ROOT}")|" "${WORK}/smoke.sh"

if [[ "$(id -u)" -eq 0 ]]; then
    ENTER=(unshare --mount)
elif unshare --mount --map-root-user mount -t tmpfs tmpfs /mnt 2>/dev/null; then
    ENTER=(unshare --mount --map-root-user)
elif sudo -n true 2>/dev/null; then
    ENTER=(sudo -n env "PATH=${PATH}" unshare --mount)
else
    echo "Cannot create a mount namespace; the source tree cannot be hidden" >&2
    exit 1
fi
"${ENTER[@]}" bash "${WORK}/smoke.sh" --inside "${BUNDLE}" "${WORK}" "${HIDE[@]}"
echo "PASS: every bundled program works without the source tree"
