#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Measure the memory of a running browser, fairly. Reads /proc and /sys only.

Adds up Pss and SwapPss of the browser and everything it started. Pss splits
memory that several processes share between them, so nothing is counted twice.
(Adding up "RES" from top counts shared memory once per process.)

Compressed memory is not free: pages in zram still take some RAM. The report
therefore shows what zram really costs, using the current system-wide ratio.

Works for Astra, Firefox and other Gecko browsers, and for Chromium browsers.
"""

import argparse
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

KB = 1024
GECKO_CONTENT = {
    "Isolated Web Co": "web pages",
    "Isolated Servic": "service workers",
    "Web Content": "web pages",
    "WebExtensions": "extensions",
    "Privileged Cont": "browser pages",
    "Privileged Mozi": "browser pages",
    "file:// Content": "local files",
    "Preallocated We": "spare web process",
}


def read(path):
    try:
        return Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return None


def fields(text):
    """'Name:   123 kB' lines as {name: bytes}."""
    return {
        m[1]: int(m[2]) * KB
        for m in re.finditer(r"^(\w+):\s+(\d+) kB$", text or "", re.M)
    }


class Proc:
    def __init__(self, root, pid):
        base = Path(root) / str(pid)
        stat = read(base / "stat")
        if not stat:
            raise ProcessLookupError(pid)
        # The name may contain spaces and brackets.
        self.pid = pid
        self.base = base
        self.comm = stat[stat.index("(") + 1 : stat.rindex(")")]
        rest = stat[stat.rindex(")") + 2 :].split()
        self.state, self.ppid = rest[0], int(rest[1])
        # A process that renames itself may join the arguments with spaces.
        self.args = (read(base / "cmdline") or "").replace("\0", " ").split()
        try:
            self.exe = os.readlink(base / "exe").removesuffix(" (deleted)")
        except OSError:
            self.exe = ""

    def names(self):
        first = self.args[0] if self.args else ""
        return {self.comm, os.path.basename(self.exe), os.path.basename(first)}

    def kind(self, is_root):
        """(process type, True if it is part of the browser itself)"""
        types = [a[7:] for a in self.args if a.startswith("--type=")]
        if "-contentproc" in self.args:
            last = self.args[-1]
            if last == "tab":
                return GECKO_CONTENT.get(self.comm, "web pages"), True
            return last, True
        if types:
            if types[0] == "renderer":
                ext = "--extension-process" in self.args
                return ("extensions" if ext else "web pages"), True
            return types[0], True
        if is_root:
            return "main", True
        return f"other program: {self.comm}", False

    def memory(self):
        """(ram, swap, exact) in bytes, or None if the process is gone."""
        rollup = fields(read(self.base / "smaps_rollup"))
        if "Pss" in rollup:
            return rollup["Pss"], rollup.get("SwapPss", 0), True
        status = fields(read(self.base / "status"))
        if "RssAnon" not in status:
            return None
        # Not readable for us, so leave out all shared memory: too low, not
        # too high.
        return status["RssAnon"], status.get("VmSwap", 0), False


def all_processes(root):
    procs = {}
    for name in os.listdir(root):
        if name.isdigit():
            try:
                p = Proc(root, int(name))
            except (ProcessLookupError, ValueError, IndexError):
                continue
            if p.state != "Z":
                procs[p.pid] = p
    return procs


def find_roots(procs, name):
    def is_child(p):
        seen = set()
        while p.ppid in procs and p.ppid not in seen:
            seen.add(p.ppid)
            p = procs[p.ppid]
            if name in p.names():
                return True
        return False

    return [p.pid for p in procs.values() if name in p.names() and not is_child(p)]


def tree(procs, roots):
    children = defaultdict(list)
    for p in procs.values():
        children[p.ppid].append(p.pid)
    found, todo = [], list(roots)
    while todo:
        pid = todo.pop()
        if pid not in found:
            found.append(pid)
            todo += children[pid]
    return found


def zram(sys_root, proc_root):
    """Totals over all zram devices, plus how much swap lies elsewhere."""
    orig = used = 0
    for stat in Path(sys_root).glob("block/zram*/mm_stat"):
        numbers = (read(stat) or "").split()
        if len(numbers) >= 3:
            orig += int(numbers[0])
            used += int(numbers[2])
    other = 0
    for row in (read(Path(proc_root) / "swaps") or "").splitlines()[1:]:
        cols = row.split()
        if len(cols) >= 4 and "zram" not in cols[0]:
            other += int(cols[3]) * KB
    return {"orig": orig, "used": used, "other_swap_used": other}


def measure(proc_root, sys_root, pids=None, name=None):
    procs = all_processes(proc_root)
    roots = [p for p in pids if p in procs] if pids else find_roots(procs, name)
    if not roots:
        return None
    groups = defaultdict(lambda: {"count": 0, "ram": 0, "swap": 0, "exact": True})
    foreign = set()
    for pid in tree(procs, roots):
        p = procs[pid]
        mem = p.memory()
        if mem is None:
            continue
        kind, ours = p.kind(pid in roots)
        if not ours:
            foreign.add(kind)
        g = groups[kind]
        g["count"] += 1
        g["ram"] += mem[0]
        g["swap"] += mem[1]
        g["exact"] &= mem[2]

    def total(key):
        return sum(g[key] for k, g in groups.items() if k not in foreign)

    z = zram(sys_root, proc_root)
    ram, swap = total("ram"), total("swap")
    ratio = z["used"] / z["orig"] if z["orig"] else None
    return {
        "roots": sorted(roots),
        "groups": dict(groups),
        "not_counted": sorted(foreign),
        "processes": total("count"),
        "ram": ram,
        "swap": swap,
        "zram": z,
        "zram_cost": round(swap * ratio) if ratio is not None else None,
        "exact": all(g["exact"] for k, g in groups.items() if k not in foreign),
    }


def report(r):
    def mb(n):
        return f"{n / KB / KB:,.1f}"

    rows = sorted(r["groups"].items(), key=lambda kv: -(kv[1]["ram"] + kv[1]["swap"]))
    width = max([len(k) for k, _ in rows] + [20]) + 2
    out = [f"{'process type':<{width}}{'count':>6}{'RAM MB':>12}{'swapped MB':>12}"]
    for kind, g in rows:
        mark = "" if g["exact"] else "  (at least)"
        if kind in r["not_counted"]:
            mark += "  (not counted)"
        out.append(
            f"{kind:<{width}}{g['count']:>6}{mb(g['ram']):>12}{mb(g['swap']):>12}{mark}"
        )
    out.append(
        f"{'total':<{width}}{r['processes']:>6}{mb(r['ram']):>12}{mb(r['swap']):>12}"
    )
    out.append("")
    z, cost = r["zram"], r["zram_cost"]
    if cost is None:
        out.append("No zram in use: swapped memory is on disk.")
        out.append(f"RAM used by the browser: {mb(r['ram'])} MB")
    else:
        out.append(
            f"zram, whole system: {mb(z['orig'])} MB of data takes {mb(z['used'])} MB of RAM"
        )
        out.append(f"The browser's swapped memory costs about {mb(cost)} MB of RAM there")
        out.append(f"RAM used by the browser in all: about {mb(r['ram'] + cost)} MB")
        if z["other_swap_used"]:
            out.append(
                f"Note: {mb(z['other_swap_used'])} MB of swap in use is on disk. Linux does "
                "not say whose it is,\nso the zram cost above may be too high."
            )
    if not r["exact"]:
        out.append(
            "Note: some processes did not let us read their shared memory. Their numbers\n"
            "are too low. Compare again as root for exact numbers."
        )
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    who = ap.add_mutually_exclusive_group()
    who.add_argument("--name", default="astra-browser", help="program name (default: %(default)s)")
    who.add_argument("--pid", type=int, action="append", help="main process; may be repeated")
    ap.add_argument("--json", action="store_true", help="numbers in bytes, one JSON object per line")
    ap.add_argument("--every", type=float, metavar="SECONDS", help="repeat until stopped")
    ap.add_argument("--proc", default="/proc", help=argparse.SUPPRESS)
    ap.add_argument("--sys", default="/sys", help=argparse.SUPPRESS)
    a = ap.parse_args()
    while True:
        result = measure(a.proc, a.sys, a.pid, a.name)
        if result is None:
            sys.exit(f"measure-ram: no running process found for {a.pid or a.name}")
        if a.json:
            print(json.dumps({"time": round(time.time(), 1), **result}), flush=True)
        else:
            print(report(result), flush=True)
        if not a.every:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
