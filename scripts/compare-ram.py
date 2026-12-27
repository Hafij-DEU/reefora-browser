#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Compare the memory of Astra Browser and Astra Lite with the same pages.

usage: compare-ram.py WORKDIR ASTRA_LAUNCHER LITE_PROGRAM [KIND...]
       KIND: astra, lite, lite-software (default: all, one after the other)

Runs each browser with a new profile on a headless GNOME Shell, opens the pages
one by one as a person would, and measures three times: with all tabs loaded,
after the idle tabs were compressed, and after they were unloaded. Both get the
same idle times (4 and 8 minutes). It uses the network. WORKDIR must be a short
path.

Memory is what the kernel charges to the browser's cgroups: private and shared
memory including graphics buffers, without the page cache of files, plus the
part of zram that its swapped memory takes up.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
SESSION = PROJECT / "astra-lite/tests/headless/session.py"
MB = 1 << 20
COMPRESS, UNLOAD = 4, 8  # minutes
PAGES = [
    "https://en.wikipedia.org/wiki/Linux",
    "https://developer.mozilla.org/en-US/docs/Web/JavaScript",
    "https://www.bbc.com/news",
    "https://www.theguardian.com/international",
    "https://github.com/torvalds/linux",
    "https://www.youtube.com/",
    "https://www.openstreetmap.org/",
    "https://news.ycombinator.com/",
]


def scope_of(prefix, before):
    base = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice")
    for _ in range(100):
        new = {p for p in base.glob(prefix + "*.scope")} - before
        if new:
            return new.pop()
        time.sleep(0.2)
    raise SystemExit("the browser's scope did not appear")


def scopes(prefix):
    base = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice")
    return set(base.glob(prefix + "*.scope"))


def measure(scope):
    stat = dict(line.split() for line in (scope / "memory.stat").read_text().splitlines())
    cache = int(stat["file"]) - int(stat["shmem"])
    ram = int((scope / "memory.current").read_text()) - cache
    swap = int((scope / "memory.swap.current").read_text())
    original, compressed = map(int, Path("/sys/block/zram0/mm_stat").read_text().split()[:2])
    zram = swap * compressed / original if original else 0
    groups = [p for p in scope.iterdir() if p.is_dir() and p.name != "main"]
    return {
        "total": round((ram + zram) / MB), "ram": round(ram / MB), "swapped": round(swap / MB),
        "zram": round(zram / MB), "anon": round(int(stat["anon"]) / MB),
        "shmem": round(int(stat["shmem"]) / MB), "tab_processes": len(groups),
    }  # fmt: skip


def run(kind, work, astra, lite):
    d = work / kind
    shutil.rmtree(d, ignore_errors=True)
    (d / "home").mkdir(parents=True)

    def session(*args, **kw):
        return subprocess.run([sys.executable, str(SESSION), str(d), *args], check=False, **kw)

    session("start", "1366x768")
    env = dict(os.environ, HOME=str(d / "home"))
    for name in ("DISPLAY", "MOZ_ENABLE_WAYLAND", "ASTRA_CGROUP"):
        env.pop(name, None)
    if kind == "astra":
        prefix = "app-astra-browser-"
        profile = d / "profile"
        profile.mkdir()
        prefs = {
            "astra.memory.compress.idleSeconds": COMPRESS * 60,
            "astra.memory.unload.idleSeconds": UNLOAD * 60,
            "astra.memory.budgetMB": 8192,
            "astra.whatsnew.lastVersion": "1.0.0",
            "browser.aboutwelcome.enabled": False,
            "browser.shell.checkDefaultBrowser": False,
        }
        (profile / "user.js").write_text(
            "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())
        )
        env.update(WAYLAND_DISPLAY=str(d / "run/astra-test"), MOZ_ENABLE_WAYLAND="1")
        command = [str(astra), "--profile", str(profile)]
    else:
        prefix = "astra-lite-"
        config = d / "home/.config/astra-lite"
        config.mkdir(parents=True)
        (config / "settings.ini").write_text(
            f"[settings]\ncompress-after-minutes={COMPRESS}\nunload-after-minutes={UNLOAD}\n"
            f"memory-budget-mb=8192\nsoftware-graphics={'true' if kind == 'lite-software' else 'false'}\n"
        )
        data = d / "home/.local/share/astra-lite"
        data.mkdir(parents=True)
        (data / "state.tsv").write_text("last-version\t1.0.0\n")
        command = [sys.executable, str(SESSION), str(d), "run", "--", str(lite)]

    before = scopes(prefix)
    log = (d / "browser.log").open("wb")
    browser = subprocess.Popen([*command, PAGES[0]], env=env, stdout=log, stderr=log,
                               stdin=subprocess.DEVNULL)  # fmt: skip
    scope = scope_of(prefix, before)
    result = {}
    try:
        time.sleep(12)
        session("shot", str(d / "page0.png"), stdout=subprocess.DEVNULL)
        for i, page in enumerate(PAGES[1:], 1):
            subprocess.run([*command, page], env=env, stdout=log, stderr=log, timeout=60, check=False)
            time.sleep(10)
            session("shot", str(d / f"page{i}.png"), stdout=subprocess.DEVNULL)
        last = time.monotonic()
        time.sleep(45)
        result["loaded"] = measure(scope)
        print(kind, "loaded", result["loaded"], flush=True)
        # The saver looks at the tabs only now and then, and needs time to work.
        time.sleep(max(0, last + COMPRESS * 60 + 120 - time.monotonic()))
        result["compressed"] = measure(scope)
        print(kind, "compressed", result["compressed"], flush=True)
        session("shot", str(d / "compressed.png"), stdout=subprocess.DEVNULL)
        time.sleep(max(0, last + UNLOAD * 60 + 120 - time.monotonic()))
        result["unloaded"] = measure(scope)
        print(kind, "unloaded", result["unloaded"], flush=True)
        session("shot", str(d / "unloaded.png"), stdout=subprocess.DEVNULL)
    finally:
        # Only this browser's own scope.
        subprocess.run(["systemctl", "--user", "stop", scope.name], check=False)
        browser.wait(30)
        session("stop")
    return result


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    work, astra, lite = (Path(p).resolve() for p in sys.argv[1:4])
    results = {k: run(k, work, astra, lite) for k in sys.argv[4:] or ("astra", "lite", "lite-software")}
    (work / "results.json").write_text(json.dumps(results, indent=2) + "\n")


main()
