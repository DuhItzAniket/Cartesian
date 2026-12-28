#!/usr/bin/env bash
# Copies finished files into one folder, with underscores for spaces, and adds their checksums.
#   scripts/collect.sh FOLDER FILE...
set -euo pipefail
folder=$1
shift
mkdir -p "$folder"
for file in "$@"; do
  test -f "$file" || { echo "missing: $file" >&2; exit 1; }
  name=$(basename "$file")
  cp "$file" "$folder/${name// /_}"
done
list=$(mktemp)
cd "$folder"
rm -f SHA256SUMS.txt
if command -v sha256sum >/dev/null; then sum=(sha256sum); else sum=(shasum -a 256); fi
"${sum[@]}" -- * | tee "$list"
mv "$list" SHA256SUMS.txt
