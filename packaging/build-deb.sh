#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
#
# Makes dist/reefora-browser_<version>_amd64.deb out of a Helium release. The
# version is the first entry of extension/changelog.json.
#
# usage: build-deb.sh HELIUM_DIR [OUT_DIR]
#   HELIUM_DIR  the unpacked helium-<packaging/HELIUM_VERSION>-x86_64_linux.tar.xz
set -euo pipefail
umask 022

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
project=$(dirname "$here")
[ $# -ge 1 ] || { sed -n '4,8s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit 2; }
helium=$1
out=${2:-$project/dist}
homepage=${ASTRA_HOMEPAGE:-}
maintainer=${ASTRA_MAINTAINER:-Reefora Browser project <astra-browser@localhost>}
# The name of the package. Programs, folders and the profile keep the first
# name, so that an update finds what is there.
package=reefora-browser
app=astra-browser
libdir=usr/lib/$app

die() { echo "build-deb: $*" >&2; exit 1; }
for tool in cargo dpkg-deb dpkg-shlibdeps python3 openssl file tar xz gzip; do
  command -v "$tool" >/dev/null || die "$tool is not installed"
done
changelog=$project/extension/changelog.json
python3 -B "$project/scripts/changelog.py" "$changelog" check
version=$(python3 -B "$project/scripts/changelog.py" "$changelog" version)
upstream=$(cat "$here/HELIUM_VERSION")

# NTFS and FAT drop Unix permissions, so assemble on a real file system.
work=$(mktemp -d "${TMPDIR:-/tmp}/astra-deb.XXXXXX")
trap 'rm -rf "$work"' EXIT
root=$work/root
mkdir -m 755 "$root"

export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-$work/target}
# Separated by a character that no path has.
export CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=$HOME=/build"$'\x1f'"--remap-path-prefix=$project=/build"
for helper in memory-helper notify-helper; do
  (cd "$project/$helper" && cargo test --quiet --offline >/dev/null && cargo build --quiet --release --offline)
done

mkdir -p "$root/usr/lib"
env -u ASTRA_LIB python3 -B "$project/scripts/build.py" "$helium" "$root/$libdir" "$CARGO_TARGET_DIR/release"
if grep -rlaF "$HOME" "$root"; then die "these files contain your home folder"; fi

install -Dm755 "$here/$app" "$root/usr/bin/$app"
install -Dm644 "$here/$app.desktop" "$root/usr/share/applications/$app.desktop"
install -Dm644 "$here/io.github.astrabrowser.Profiles.desktop" "$root/usr/share/applications/io.github.astrabrowser.Profiles.desktop"
install -Dm644 "$here/apparmor-profile" "$root/etc/apparmor.d/$app"
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dm644 "$project/branding/$size.png" "$root/usr/share/icons/hicolor/${size}x${size}/apps/$app.png"
done

install -d "$root/usr/share/metainfo" "$root/usr/share/man/man1"
python3 -B "$project/scripts/changelog.py" "$changelog" appstream >"$work/releases.xml"
sed -e "/@RELEASES@/{r $work/releases.xml
d}" -e "s|@HOMEPAGE@|${homepage:+<url type=\"homepage\">$homepage</url>}|;/^ *\$/d" \
  "$here/io.github.astrabrowser.metainfo.xml.in" >"$root/usr/share/metainfo/io.github.astrabrowser.metainfo.xml"
gzip -9nc "$here/$app.1" >"$root/usr/share/man/man1/$app.1.gz"

doc=$root/usr/share/doc/$package
install -d "$doc"
sed -e "s/@HELIUM@/$upstream/g" -e "s/@VERSION@/$version/g" "$here/copyright.in" >"$doc/copyright"
python3 -B "$project/scripts/changelog.py" "$changelog" debian "$maintainer" | gzip -9nc >"$doc/changelog.gz"

# Our side of the source code, as promised in the copyright file. The key only
# proves that the extension is ours, so it stays here.
tar -C "$project" --transform "s,^,$package-$version-source/," \
  --exclude=__pycache__ --exclude=target --exclude='*.pem' --owner=0 --group=0 --numeric-owner --sort=name \
  --mode='u=rwX,go=rX' -cJf "$doc/$package-$version-source.tar.xz" \
  README.md LICENSE branding extension extension-start ring memory-helper notify-helper packaging shields \
  scripts/backgrounds.py scripts/build.py scripts/changelog.py scripts/pak.py scripts/shield-icons.py tests/notify_check.py

find "$root" -type d -exec chmod 755 {} +
find "$root" -type f -exec chmod u+rw,go-w,a+r {} +

mapfile -d '' elves < <(
  find "$root/$libdir" -type f -print0 |
    while IFS= read -r -d '' f; do
      case $(file -b "$f") in ELF*dynamically\ linked*) printf '%s\0' "$f" ;; esac
    done
)
# The Qt parts are only loaded where Qt is there.
for i in "${!elves[@]}"; do case ${elves[i]} in *libqt?_shim.so) unset "elves[i]" ;; esac; done
[ "${#elves[@]}" -gt 0 ] || die "no programs in the package"
mkdir "$work/debian"
printf 'Source: %s\n\nPackage: %s\nArchitecture: amd64\n' $package $package >"$work/debian/control"
(cd "$work" && dpkg-shlibdeps -O --ignore-missing-info "-l$root/$libdir" "${elves[@]}" >substvars 2>shlibdeps.log) ||
  { cat "$work/shlibdeps.log" >&2; die "dpkg-shlibdeps failed"; }
shlibs=$(sed -n 's/^shlibs:Depends=//p' "$work/substvars")
[ -n "$shlibs" ] || die "no library dependencies found"
# Accept the names these libraries had before the 64-bit time_t transition.
shlibs=$(sed -E 's/(^|, )([a-z0-9.+-]+)t64( \([^)]*\))?/\1\2t64\3 | \2\3/g' <<<"$shlibs")

mkdir "$root/DEBIAN"
install -m755 "$here/postinst" "$here/prerm" "$root/DEBIAN/"
echo "/etc/apparmor.d/$app" >"$root/DEBIAN/conffiles"
(cd "$root" && find etc usr -type f -print0 | sort -z | xargs -0 md5sum) >"$root/DEBIAN/md5sums"
cat >"$root/DEBIAN/control" <<CONTROL
Package: $package
Version: $version
Architecture: amd64
Maintainer: $maintainer
Installed-Size: $(du -k --apparent-size -s "$root" | cut -f1)
Depends: $shlibs, fonts-liberation, xdg-utils, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1
Recommends: systemd (>= 247), libgl1, libvulkan1
Breaks: apparmor (<< 4.0~)
Conflicts: astra-browser
Replaces: astra-browser
Provides: astra-browser (= $version), www-browser, gnome-www-browser
Section: web
Priority: optional${homepage:+
Homepage: $homepage}
Description: fast web browser that uses less memory
 Reefora Browser is a desktop web browser based on Helium $upstream and Chromium.
 It compresses memory that is not in use, and blocks ads and trackers with
 uBlock Origin. Websites can be added as apps, and can notify while the browser
 is closed.
 .
 Compressing memory needs cgroup v2 and compressed swap (zram).
 .
 Reefora Browser is not made by or affiliated with the makers of Helium.
CONTROL
chmod 644 "$root/DEBIAN/control" "$root/DEBIAN/conffiles" "$root/DEBIAN/md5sums"

desktop-file-validate "$root/usr/share/applications/$app.desktop" || true
if command -v appstreamcli >/dev/null; then
  appstreamcli validate --no-net "$root/usr/share/metainfo/io.github.astrabrowser.metainfo.xml" ||
    echo "build-deb: AppStream remarks above" >&2
fi

deb=${package}_${version}_amd64.deb
dpkg-deb --root-owner-group -Zxz -b "$root" "$work/$deb" >/dev/null
mkdir -p "$out"
cp "$work/$deb" "$out/$deb.part"
mv -f "$out/$deb.part" "$out/$deb"
(cd "$out" && sha256sum "$deb" >"$deb.sha256")
echo "Depends: $shlibs"
ls -l "$out/$deb"
