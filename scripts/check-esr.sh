#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
#
# Asks Mozilla which Firefox ESR releases are current and compares them with
# the one our patches are for. Run it by hand; nothing runs it for you.
# Exit status: 0 up to date, 10 a newer release exists, 1 error.
set -euo pipefail

url=${1:-https://product-details.mozilla.org/1.0/firefox_versions.json}
project=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ours=$(cat "$project/patches/UPSTREAM_VERSION")

json=$(curl --fail --silent --show-error --location --max-time 30 "$url")
python3 - "$ours" "$json" <<'PY'
import json
import sys


def key(version):
    return tuple(int(n) for n in version.removesuffix("esr").split("."))


ours = sys.argv[1]
data = json.loads(sys.argv[2])
# During a changeover there are two ESR branches; FIREFOX_ESR_NEXT is the newer.
current = [data[k] for k in ("FIREFOX_ESR", "FIREFOX_ESR_NEXT") if data.get(k)]
if not current:
    sys.exit("check-esr: no ESR version in the answer")
same = [v for v in current if key(v)[0] == key(ours)[0]]
newer = [v for v in current if key(v) > key(ours)]

print(f"Ours: {ours}\nMozilla: {', '.join(current)}")
if not newer:
    print("Up to date.")
    sys.exit(0)
if same and same[0] in newer:
    print(f"SECURITY UPDATE NEEDED: scripts/prepare-source.sh {same[0]}")
elif not same:
    print(
        f"OUR ESR BRANCH IS NOT CURRENT; it may get no more fixes. "
        f"Move to {min(newer, key=key)}: scripts/prepare-source.sh {min(newer, key=key)}"
    )
else:
    print(f"A newer branch exists: {newer[-1]}. Plan the move; ours is still current.")
sys.exit(10)
PY
