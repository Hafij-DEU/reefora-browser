#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Builds Astra Browser and its .deb from a patched source tree.
#
# usage: build.sh [SOURCE_TREE]      (default: $ASTRA_SRC or ~/astra-build/src)
#
# The first build downloads Mozilla's compilers into ~/.mozbuild, needs about
# 40 GB of disk and 8 GB of RAM, and takes one to several hours.
set -euo pipefail

project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
src=$(cd "${1:-${ASTRA_SRC:-$HOME/astra-build/src}}" && pwd)

die() { echo "build: $*" >&2; exit 1; }

[ "$(id -u)" != 0 ] || die "do not build as root"
[ -x "$src/mach" ] || die "$src is not a source tree; run scripts/prepare-source.sh"
[ -f "$src/mozconfig" ] || die "$src/mozconfig is missing"
[ -d "$src/browser/components/astra" ] || die "$src does not have our patches"
case $src in *[[:space:]]*) die "the source path must not contain spaces" ;; esac
case $(stat -f -c %T "$src") in
  fuseblk | ntfs* | msdos | exfat) die "$src is on a file system without Unix permissions" ;;
esac
free=$(df --output=avail -BG "$src" | tail -n1 | tr -dc 0-9)
[ -d "$src/obj-astra/dist" ] || [ "$free" -ge 40 ] || die "only $free GB free, 40 needed"

python3 "$project/scripts/changelog.py" \
  "$src/browser/components/astra/content/changelog.json" check

export MOZCONFIG=$src/mozconfig
cd "$src"
./mach --no-interactive build
./mach --no-interactive package

"$BASH" "$project/scripts/export-patches.sh" "$src"
"$BASH" "$project/packaging/build-deb.sh" --source "$src"
