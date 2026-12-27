#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Replace the builder's home folder in packaged files.

usage: scrub-paths.py DIR HOME

Rust's precompiled standard library and a few generated files keep the full
path, which --enable-path-remapping does not cover. The replacement has the same
length, so nothing moves. In omni.ja, a zip file with uncompressed entries, the
checksums of the changed entries are updated too.
"""

import io
import struct
import sys
import zipfile
import zlib
from pathlib import Path


def scrub(data, old, new):
    return data.replace(old, new)


def scrub_zip(data, old, new):
    out = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            content = archive.read(info)
            if old not in content:
                continue
            if info.compress_type != zipfile.ZIP_STORED:
                raise SystemExit(f"scrub-paths: {info.filename} is compressed")
            name = info.filename.encode()
            head = info.header_offset
            if out[head : head + 4] != b"PK\3\4":
                raise SystemExit(f"scrub-paths: no local header for {info.filename}")
            name_len, extra_len = struct.unpack_from("<HH", out, head + 26)
            start = head + 30 + name_len + extra_len
            fixed = scrub(content, old, new)
            out[start : start + len(fixed)] = fixed
            crc = struct.pack("<I", zlib.crc32(fixed))
            out[head + 14 : head + 18] = crc
            # The central directory entry of this file: offset at 42, name at 46.
            at = -1
            while True:
                at = out.find(b"PK\1\2", at + 1)
                if at < 0:
                    raise SystemExit(f"scrub-paths: no entry for {info.filename}")
                if (
                    struct.unpack_from("<I", out, at + 42)[0] == head
                    and out[at + 46 : at + 46 + len(name)] == name
                ):
                    break
            out[at + 16 : at + 20] = crc
    result = bytes(out)
    with zipfile.ZipFile(io.BytesIO(result)) as archive:
        if archive.testzip():
            raise SystemExit("scrub-paths: checksum error after the change")
    return result


def main():
    root, home = Path(sys.argv[1]), sys.argv[2].rstrip("/").encode()
    if len(home) < 2:
        return
    old = home + b"/"
    new = b"/" + (b"build" + b"_" * len(home))[: len(home) - 1] + b"/"
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        data = path.read_bytes()
        is_zip = path.suffix == ".ja"
        fixed = (scrub_zip if is_zip else scrub)(data, old, new)
        if fixed != data:
            path.write_bytes(fixed)
            print(f"Removed home folder paths from {path.relative_to(root)}")
        if old in fixed:
            raise SystemExit(f"scrub-paths: {path} still has the path")


main()
