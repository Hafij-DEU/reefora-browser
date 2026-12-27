#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Compare memory and speed of Astra Browser, Astra Lite, Brave and Opera.

usage: compare-four.py WORKDIR ram|speed ASTRA_LAUNCHER LITE_PROGRAM [KIND...]
       KIND: astra, lite, brave, opera (default: all, one after the other)

Each browser gets a new profile and an invisible GNOME Shell of its own. Brave
and Opera are the installed snaps; their profiles are made next to the real ones
and deleted afterwards. Uses the network. WORKDIR must be a short path.

ram: opens the same pages, measures 20 s after the last one and again after the
tabs were idle. Astra and Lite get short idle times (1 and 2 minutes) so that
this takes minutes and not an hour. Memory is what the kernel charges to the
browser's cgroup without the page cache of files, plus its share of zram.
speed: runs Speedometer 3.1; the result is in the screenshots.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import types
from pathlib import Path

sys.dont_write_bytecode = True
PROJECT = Path(__file__).resolve().parent.parent
# The helper runs its main() when imported, so take it without the last line.
session = types.ModuleType("session")
exec((PROJECT / "astra-lite/tests/headless/session.py").read_text().removesuffix("main()\n"), session.__dict__)

MB = 1 << 20
COMPRESS, UNLOAD = 1, 2  # minutes
PAGES = [
    "https://en.wikipedia.org/wiki/Linux",
    "https://developer.mozilla.org/en-US/docs/Web/JavaScript",
    "https://www.bbc.com/news",
    "https://www.theguardian.com/international",
    "https://github.com/torvalds/linux",
    "https://www.youtube.com/",
    "https://www.openstreetmap.org/",
    "https://docs.python.org/3/library/stdtypes.html",
]
SPEED = "https://browserbench.org/Speedometer3.1/?startAutomatically=true"
UID = os.getuid()
RUN = Path(f"/run/user/{UID}")
APPS = Path(f"/sys/fs/cgroup/user.slice/user-{UID}.slice/user@{UID}.service/app.slice")
# Snaps may only use displays with a name like this, in the real runtime folder.
session.DISPLAY = "wayland-99"
private_env = session.env


def start_desktop(d):
    if (RUN / session.DISPLAY).exists():
        raise SystemExit(f"{RUN / session.DISPLAY} is in use")
    (d / "run").mkdir(mode=0o700)
    (d / "logs").mkdir()
    (d / "size").write_text("1366x768")
    (d / "bus.conf").write_text(session.BUS_CONF % f"{d}/run/bus")
    session.spawn(d, "bus", ["dbus-daemon", f"--config-file={d}/bus.conf", "--nofork"])
    session.wait_for(f"{d}/run/bus")
    session.env = lambda d: dict(private_env(d), XDG_RUNTIME_DIR=str(RUN))
    session.spawn(d, "shell", ["gnome-shell", "--headless", "--no-x11", "--virtual-monitor", "1366x768",
                               f"--wayland-display={session.DISPLAY}"])  # fmt: skip
    session.env = private_env
    session.wait_for(str(RUN / session.DISPLAY))
    time.sleep(4)


def stop_desktop(d):
    session.stop(d)
    for name in (session.DISPLAY, session.DISPLAY + ".lock"):
        (RUN / name).unlink(missing_ok=True)


def measure(scope):
    stat = dict(line.split() for line in (scope / "memory.stat").read_text().splitlines())
    ram = int((scope / "memory.current").read_text()) - int(stat["file"]) + int(stat["shmem"])
    swap = int((scope / "memory.swap.current").read_text())
    original, compressed = map(int, Path("/sys/block/zram0/mm_stat").read_text().split()[:2])
    zram = swap * compressed / original if original else 0
    return {"total": round((ram + zram) / MB), "ram": round(ram / MB), "zram": round(zram / MB),
            "anon": round(int(stat["anon"]) / MB), "shmem": round(int(stat["shmem"]) / MB)}  # fmt: skip


def prepare(kind, d, astra, lite):
    """Makes the profile. Returns the scope's prefix, command, environment and folder to delete."""
    home = d / "home"
    env = dict(os.environ, WAYLAND_DISPLAY=session.DISPLAY)
    for name in ("DISPLAY", "MOZ_ENABLE_WAYLAND", "ASTRA_CGROUP"):
        env.pop(name, None)
    if kind in ("brave", "opera"):
        profile = Path.home() / f"snap/{kind}/common/astra-compare-tmp"
        profile.mkdir()
        return f"snap.{kind}.", ["snap", "run", kind, f"--user-data-dir={profile}", "--ozone-platform=wayland",
                                 "--no-first-run", "--no-default-browser-check", "--password-store=basic"], env, profile  # fmt: skip
    env["HOME"] = str(home)
    if kind == "astra":
        profile = d / "profile"
        profile.mkdir()
        prefs = {
            "astra.memory.compress.idleSeconds": COMPRESS * 60,
            "astra.memory.unload.idleSeconds": UNLOAD * 60,
            "astra.memory.budgetMB": 8192,
            "astra.whatsnew.lastVersion": "1.1.1",
            "browser.aboutwelcome.enabled": False,
            "browser.shell.checkDefaultBrowser": False,
        }
        (profile / "user.js").write_text(
            "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())
        )
        env["MOZ_ENABLE_WAYLAND"] = "1"
        # The launcher starts the installed browser unless told otherwise.
        unpacked = astra.parent.parent / "lib/astra-browser/astra-browser"
        if not unpacked.exists():
            raise SystemExit(f"{unpacked} is missing")
        env["ASTRA_BROWSER_BIN"] = str(unpacked)
        return "app-astra-browser-", [str(astra), "--profile", str(profile)], env, None
    config, data = home / ".config/astra-lite", home / ".local/share/astra-lite"
    config.mkdir(parents=True)
    data.mkdir(parents=True)
    (config / "settings.ini").write_text(
        f"[settings]\ncompress-after-minutes={COMPRESS}\nunload-after-minutes={UNLOAD}\nmemory-budget-mb=8192\n"
    )
    (data / "state.tsv").write_text("last-version\t1.1.0\n")
    # Its own bus, or it would hand the pages to an Astra Lite that is already open.
    env.update(DBUS_SESSION_BUS_ADDRESS=f"unix:path={d}/run/bus")
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        env.pop(name, None)
    return "astra-lite-", [str(lite)], env, None


def run(mode, kind, work, astra, lite):
    d = work / f"{mode}-{kind}"
    shutil.rmtree(d, ignore_errors=True)
    (d / "home").mkdir(parents=True)
    result, scope, extra = {}, None, None
    log = (d / "browser.log").open("wb")

    def shot(name):
        session.shot(session.bus(d), str(d / f"{name}.png"))

    try:
        start_desktop(d)
        prefix, command, env, extra = prepare(kind, d, astra, lite)
        before = set(APPS.glob(prefix + "*.scope"))

        def open_page(url):
            return subprocess.Popen([*command, url], env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)

        open_page(PAGES[0] if mode == "ram" else SPEED)
        for _ in range(100):
            if new := set(APPS.glob(prefix + "*.scope")) - before:
                scope = new.pop()
                break
            time.sleep(0.1)
        else:
            raise SystemExit(f"{kind}: the browser's scope did not appear")
        time.sleep(5)
        # Closes the shell's overview and fills the screen, the same for all.
        session.act(d, ["key:super+up"])
        if mode == "ram":
            time.sleep(3)
            for i, page in enumerate(PAGES[1:], 1):
                open_page(page)
                time.sleep(8)
                shot(f"page{i}")
            last = time.monotonic()
            for name, wait in (("loaded", 20), ("idle", COMPRESS * 60 + 35), ("long", UNLOAD * 60 + 45)):
                time.sleep(max(0, last + wait - time.monotonic()))
                result[name] = measure(scope)
                print(kind, name, result[name], flush=True)
            shot("end")
        else:
            for seconds in range(30, 241, 30):
                time.sleep(30)
                shot(f"after{seconds}")
    finally:
        # Only what was started here.
        if scope:
            subprocess.run(["systemctl", "--user", "stop", scope.name], check=False, stderr=subprocess.DEVNULL)
            time.sleep(2)
        stop_desktop(d)
        if extra:
            shutil.rmtree(extra, ignore_errors=True)
    return result


def main():
    if len(sys.argv) < 5 or sys.argv[2] not in ("ram", "speed"):
        sys.exit(__doc__)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    work, mode = Path(sys.argv[1]).resolve(), sys.argv[2]
    astra, lite = (Path(p).resolve() for p in sys.argv[3:5])
    kinds = sys.argv[5:] or ("astra", "lite", "brave", "opera")
    results = {k: run(mode, k, work, astra, lite) for k in kinds}
    if mode == "ram":
        (work / "ram.json").write_text(json.dumps(results, indent=2) + "\n")


main()
