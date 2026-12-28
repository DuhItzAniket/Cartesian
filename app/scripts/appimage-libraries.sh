#!/usr/bin/env bash
# Lists the libraries of the build system that an AppImage contains, with package and version, and
# adds the licence notices that the AppImage lacks. Run on the Debian or Ubuntu system that built it.
#   scripts/appimage-libraries.sh FILE.AppImage > LIST
set -euo pipefail
image=$(realpath "$1")
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
cd "$folder"
"$image" --appimage-extract > /dev/null
cd squashfs-root

cat <<'TEXT'
Files of the Linux distribution inside the AppImage: file, package, version, place of the notice.
"inside": usr/share/doc/PACKAGE/copyright in the AppImage; unpack it with --appimage-extract.
"below": at the end of this list.
The source of a package: "apt-get source PACKAGE=VERSION" on the same system, or
https://packages.ubuntu.com.

TEXT
declare -A below=()
unknown=0
while read -r file; do
  package=$(dpkg-query --search "*/$(basename "$file")" 2> /dev/null | head -1 | cut -d: -f1 || true)
  if [ -z "$package" ]; then
    echo "$file | unknown"
    unknown=$((unknown + 1))
    continue
  fi
  version=$(dpkg-query --show --showformat='${Version}\n' "$package" | head -1)
  notice=inside
  if [ ! -e "usr/share/doc/$package/copyright" ]; then
    notice=below
    below[$package]=1
  fi
  echo "$file | $package | $version | $notice"
done < <(find usr -type f \( -name '*.so' -o -name '*.so.*' -o -name 'WebKit*Process' \) | LC_ALL=C sort)

for package in $(printf '%s\n' "${!below[@]}" | LC_ALL=C sort); do
  printf '\n%s\n%s\n%s\n\n' "$(printf '=%.0s' {1..72})" "$package" "$(printf '=%.0s' {1..72})"
  cat "/usr/share/doc/$package/copyright"
done
if [ "$unknown" -gt 0 ]; then echo "::warning::$unknown files of the AppImage belong to no package" >&2; fi
