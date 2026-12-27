#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Saves everything we changed in the source tree into patches/:
#
#   UPSTREAM_VERSION   the ESR release the patches apply to
#   mozconfig          build options
#   series             patch files in the order they are applied
#   <path>.patch       one patch per changed or deleted upstream file
#   overlay/           files that do not exist upstream, as they are
#   overlay.manifest   "<mode> <sha256> <path>" for each of them
#
# The source tree is only read: a temporary index and object store are used, so
# its git index, objects, branches and files stay as they are.
#
# usage: export-patches.sh [SOURCE_TREE] [OUTPUT_DIR]
set -euo pipefail
export LC_ALL=C

project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
src=$(cd "${1:-${ASTRA_SRC:-$HOME/astra-build/src}}" && pwd)
out=${2:-$project/patches}
base=${ASTRA_BASE_REF:-upstream}

die() { echo "export-patches: $*" >&2; exit 1; }

export GIT_OPTIONAL_LOCKS=0
g() { git -C "$src" -c core.quotePath=false -c core.fsmonitor=false "$@"; }

commit=$(g rev-parse --verify --quiet "$base^{commit}") ||
  die "$src has no '$base' tag to compare with"
[ -f "$src/mozconfig" ] || die "$src/mozconfig is missing"

work=$(mktemp -d "${TMPDIR:-/tmp}/astra-patches.XXXXXX")
trap 'rm -rf "$work"' EXIT
new=$work/patches
mkdir -p "$new/overlay" "$work/objects"

git_dir=$(g rev-parse --absolute-git-dir)
objects=$(g rev-parse --path-format=absolute --git-path objects)
# Starting from a copy keeps the cached file times, so unchanged files are not
# read again.
cp "$git_dir/index" "$work/index"
export GIT_INDEX_FILE=$work/index
export GIT_OBJECT_DIRECTORY=$work/objects
export GIT_ALTERNATE_OBJECT_DIRECTORIES=$objects
g -c core.safecrlf=false add -A

# usage: changes [diff options] -- [path]
changes() {
  local opts=()
  while [ "$1" != -- ]; do opts+=("$1"); shift; done
  g diff --cached --no-renames --no-ext-diff --no-textconv --no-color \
    "${opts[@]}" "$commit" "$@"
}

: >"$new/series"
: >"$new/overlay.manifest"
changed=0 added=0
while IFS= read -r -d '' info && IFS= read -r -d '' path; do
  read -r _ mode _ blob status <<<"$info"
  case $path in
    *[\\:\*\?\"\<\>\|]* | *$'\n'*) die "file name not portable: $path" ;;
  esac
  if [ "$status" = A ]; then
    case $mode in
      100644 | 100755) ;;
      *) die "$path: only plain files can be added (mode $mode)" ;;
    esac
    mkdir -p "$new/overlay/$(dirname "$path")"
    g cat-file blob "$blob" >"$new/overlay/$path"
    sum=$(sha256sum <"$new/overlay/$path")
    printf '%s %s %s\n' "${mode#100}" "${sum%% *}" "$path" >>"$new/overlay.manifest"
    added=$((added + 1))
  else
    name=${path//\//__}.patch
    changes --binary --full-index -- ":(top,literal)$path" >"$new/$name"
    [ -s "$new/$name" ] || die "empty patch for $path"
    echo "$name" >>"$new/series"
    changed=$((changed + 1))
  fi
done < <(changes --raw --abbrev=40 -z --)
wait $! || die "git diff failed"

ignored=$(g ls-files --others --ignored --exclude-standard -- ':(top,glob)browser/**/astra/**')
[ -z "$ignored" ] ||
  echo "export-patches: warning: not exported, .gitignore matches: $ignored" >&2

g show "$commit:browser/config/version_display.txt" | tr -d ' \n' >"$new/UPSTREAM_VERSION"
echo >>"$new/UPSTREAM_VERSION"
cp "$src/mozconfig" "$new/mozconfig"

# Replace the old export only now that the new one is complete.
mkdir -p "$(dirname "$out")"
if [ -e "$out" ] && [ -n "$(ls -A "$out")" ] && [ ! -f "$out/UPSTREAM_VERSION" ]; then
  die "$out has files that are not an earlier export; not replacing it"
fi
rm -rf "$out.new"
cp -r "$new" "$out.new"
rm -rf "$out"
mv "$out.new" "$out"
echo "$out: $changed changed and $added new file(s) on $(cat "$out/UPSTREAM_VERSION")"
