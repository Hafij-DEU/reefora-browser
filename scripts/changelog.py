#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Read changelog.json, the only place where releases are described.

usage: changelog.py FILE version|check|appstream|debian|markdown [MAINTAINER]
"""

import datetime
import email.utils
import json
import re
import sys
from xml.sax.saxutils import escape

LABELS = {"new": "New", "improved": "Improved", "fixed": "Fixed", "removed": "Removed"}


def load(path):
    with open(path, encoding="utf-8") as f:
        releases = json.load(f)["releases"]
    if not releases:
        raise ValueError("no releases")
    previous = None
    for r in releases:
        if not re.fullmatch(r"\d+(\.\d+)+", r["version"]):
            raise ValueError(f"bad version {r['version']!r}")
        datetime.date.fromisoformat(r["date"])
        if not r["changes"]:
            raise ValueError(f"{r['version']} has no changes")
        for c in r["changes"]:
            if c["type"] not in LABELS or not c["text"].strip():
                raise ValueError(f"{r['version']}: bad change {c!r}")
        key = tuple(int(n) for n in r["version"].split("."))
        if previous is not None and key >= previous:
            raise ValueError(f"{r['version']} is not older than the entry above it")
        previous = key
    return releases


def line(change):
    return f"{LABELS[change['type']]}: {change['text']}"


def appstream(releases):
    out = ["  <releases>"]
    for r in releases:
        out.append(f'    <release version="{r["version"]}" date="{r["date"]}">')
        out.append("      <description>\n        <ul>")
        out += [f"          <li>{escape(line(c))}</li>" for c in r["changes"]]
        out.append("        </ul>\n      </description>\n    </release>")
    out.append("  </releases>")
    return "\n".join(out)


def debian(releases, maintainer):
    out = []
    for r in releases:
        day = datetime.datetime.fromisoformat(r["date"] + "T12:00:00+00:00")
        out.append(f"reefora-browser ({r['version']}) stable; urgency=medium\n")
        out += [f"  * {line(c)}" for c in r["changes"]]
        out.append(f"\n -- {maintainer}  {email.utils.format_datetime(day)}\n")
    return "\n".join(out)


def markdown(releases):
    out = []
    for r in releases:
        out.append(f"## {r['version']} ({r['date']})\n")
        out += [f"- {line(c)}" for c in r["changes"]] + [""]
    return "\n".join(out)


def main(argv):
    if len(argv) < 3:
        sys.exit(__doc__)
    path, what = argv[1:3]
    try:
        releases = load(path)
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"{path}: {type(e).__name__}: {e}")
    if what == "version":
        print(releases[0]["version"])
    elif what == "check":
        print(f"ok: {len(releases)} release(s), latest {releases[0]['version']}")
    elif what == "appstream":
        print(appstream(releases))
    elif what == "debian":
        print(debian(releases, argv[3] if len(argv) > 3 else "nobody <nobody@localhost>"))
    elif what == "markdown":
        print(markdown(releases))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
