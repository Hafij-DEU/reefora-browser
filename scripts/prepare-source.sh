#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Gets one Firefox ESR source release from Mozilla, checks its signature and
# checksum, unpacks it and applies our patches.
#
# usage: prepare-source.sh VERSION [DEST]
#        prepare-source.sh --apply-only TREE
#
#   VERSION   for example 153.9.0
#   DEST      new source tree (default ~/astra-build/src-VERSION); must not exist
#
# Downloads are kept next to DEST in dl/ and used again. The new tree is a git
# repository whose tag "upstream" is Mozilla's source without our changes.
# If a patch does not apply, the parts that fit are applied, *.rej files show
# the rest, and the script ends with status 3.
set -euo pipefail

fingerprint=14F26682D0916CDD81E37B6D61B7B526D98F0353
base_url=https://archive.mozilla.org/pub/firefox/releases

project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
patches=${ASTRA_PATCHES:-$project/patches}

die() { echo "prepare-source: $*" >&2; exit 1; }

# Only for testing this script with files made and signed locally.
if [ -n "${ASTRA_TEST_BASE_URL:-}" ]; then
  [[ $ASTRA_TEST_BASE_URL == file://* ]] || die "ASTRA_TEST_BASE_URL must be file://"
  base_url=$ASTRA_TEST_BASE_URL
  fingerprint=${ASTRA_TEST_FINGERPRINT:?}
  echo "prepare-source: TEST MODE, not verifying against Mozilla's key" >&2
fi

apply_patches() {
  local tree=$1 name mode sum path failed=()
  [ -f "$patches/series" ] || die "no patches in $patches"

  while IFS= read -r name; do
    [ -n "$name" ] || continue
    if git -C "$tree" apply --whitespace=nowarn "$patches/$name" 2>/dev/null; then
      echo "  $name"
    else
      echo "  $name DOES NOT APPLY" >&2
      git -C "$tree" apply --whitespace=nowarn --reject "$patches/$name" || true
      failed+=("$name")
    fi
  done <"$patches/series"

  while read -r mode sum path; do
    [ -n "$path" ] || continue
    [ "$(sha256sum <"$patches/overlay/$path")" = "$sum  -" ] ||
      die "overlay/$path does not match overlay.manifest"
    if [ -e "$tree/$path" ] && ! cmp -s "$tree/$path" "$patches/overlay/$path"; then
      echo "  overlay/$path now also EXISTS UPSTREAM; not overwritten" >&2
      failed+=("overlay/$path")
      continue
    fi
    install -Dm"$mode" "$patches/overlay/$path" "$tree/$path"
  done <"$patches/overlay.manifest"
  cp "$patches/mozconfig" "$tree/mozconfig"

  if [ ${#failed[@]} -gt 0 ]; then
    printf '\nThese need work by hand in %s:\n' "$tree" >&2
    printf '  %s\n' "${failed[@]}" >&2
    echo "Then run scripts/export-patches.sh to save the result." >&2
    exit 3
  fi
}

if [ "${1:-}" = --apply-only ]; then
  [ -d "${2:-}" ] || die "--apply-only needs a source tree"
  apply_patches "$(cd "$2" && pwd)"
  exit
fi

version=${1:-}
version=${version%esr}
[[ $version =~ ^[0-9]+(\.[0-9]+){1,2}$ ]] || {
  sed -n '6,20s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"
  exit 2
}
dest=${2:-$HOME/astra-build/src-$version}
[ ! -e "$dest" ] || die "$dest already exists"
for tool in curl gpg git tar xz sha256sum; do
  command -v "$tool" >/dev/null || die "$tool is not installed"
done

release=${version}esr
archive=firefox-$release.source.tar.xz
mkdir -p "$(dirname "$dest")/dl/$release"
dl=$(cd "$(dirname "$dest")/dl/$release" && pwd)

for f in KEY SHA256SUMS SHA256SUMS.asc "source/$archive"; do
  name=${f##*/}
  [ ! -s "$dl/$name" ] || continue
  echo "Downloading $name"
  curl --fail --location --proto '=https,file' --proto-redir '=https' --retry 3 \
    --output "$dl/$name.part" "$base_url/$release/$f"
  mv "$dl/$name.part" "$dl/$name"
done

keys=$(mktemp -d "${TMPDIR:-/tmp}/astra-gpg.XXXXXX")
trap 'gpgconf --homedir "$keys" --kill all 2>/dev/null || true; rm -rf "$keys"' EXIT
gpg --homedir "$keys" --batch --quiet --import "$dl/KEY" 2>/dev/null ||
  die "cannot read the key in $dl/KEY"

# The last field of VALIDSIG is the primary key, whichever subkey signed.
status=$(gpg --homedir "$keys" --batch --status-fd 1 \
  --verify "$dl/SHA256SUMS.asc" "$dl/SHA256SUMS" 2>/dev/null) || true
grep -q '^\[GNUPG:\] GOODSIG ' <<<"$status" &&
  grep -Eq "^\[GNUPG:\] VALIDSIG .* $fingerprint\$" <<<"$status" ||
  die "BAD SIGNATURE on SHA256SUMS; delete $dl and try again"
echo "Good signature: SHA256SUMS"

want=$(awk -v f="source/$archive" '$2 == f { print $1 }' "$dl/SHA256SUMS")
[[ $want =~ ^[0-9a-f]{64}$ ]] || die "SHA256SUMS does not list source/$archive"
read -r have _ < <(sha256sum "$dl/$archive")
[ "$have" = "$want" ] || die "BAD CHECKSUM on $archive; delete $dl and try again"
echo "Good checksum: $archive"

echo "Unpacking into $dest"
mkdir "$dest"
tar -C "$dest" --strip-components=1 --no-same-owner -xf "$dl/$archive"
[ "$(tr -d ' \n' <"$dest/browser/config/version_display.txt")" = "$release" ] ||
  die "the archive is not release $release"

echo "Recording the unchanged source as git tag 'upstream'"
git -C "$dest" init -q -b astra
git -C "$dest" -c core.safecrlf=false add -A -f
git -C "$dest" -c user.name=astra -c user.email=astra@localhost -c commit.gpgsign=false \
  commit -q --no-verify -m "Upstream $release baseline"
git -C "$dest" tag upstream

echo "Applying patches made for $(cat "$patches/UPSTREAM_VERSION")"
apply_patches "$(cd "$dest" && pwd)"
echo "Ready: $dest"
