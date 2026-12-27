#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Tests scripts/measure-ram.py on a made-up /proc and on a real process."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

script = Path(__file__).resolve().parent.parent / "scripts" / "measure-ram.py"
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("measure_ram", script)
mr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mr)

KB = 1024


class FakeProc(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = self.root / "proc"
        self.sys = self.root / "sys"
        self.proc.mkdir()
        self.sys.mkdir()

    def add(self, pid, ppid, comm, args, pss=None, swap=0, anon=0, state="S"):
        d = self.proc / str(pid)
        d.mkdir()
        (d / "stat").write_text(f"{pid} ({comm}) {state} {ppid} 1 1 0\n")
        (d / "cmdline").write_text("\0".join(args) + "\0")
        (d / "status").write_text(f"Name:\t{comm}\nRssAnon:\t{anon} kB\nVmSwap:\t{swap} kB\n")
        if pss is not None:
            (d / "smaps_rollup").write_text(
                "55d0-7ffe ---p 00000000 00:00 0  [rollup]\n"
                f"Rss:  999999 kB\nPss:  {pss} kB\nPss_Anon:  1 kB\nSwap:  {swap * 2} kB\nSwapPss:  {swap} kB\n"
            )

    def zram(self, name, orig, used):
        d = self.sys / "block" / name
        d.mkdir(parents=True)
        (d / "mm_stat").write_text(f"  {orig} 1 {used} 0 9 0 0 0 0\n")

    def measure(self, **kw):
        return mr.measure(self.proc, self.sys, **kw)

    def test_gecko_tree(self):
        exe = "/usr/lib/astra-browser/astra-browser"
        self.add(10, 1, "astra-browser", [exe], 300)
        self.add(11, 10, "forkserver", [exe, "-contentproc", "1", "forkserver"], 5)
        # Children of the fork server; one with its title joined by spaces.
        self.add(12, 11, "Isolated Web Co", [f"{exe} -contentproc -isForBrowser 3 tab"], 40, 160)
        self.add(13, 11, "Isolated Web Co", [exe, "-contentproc", "4", "tab"], 60, 40)
        self.add(14, 11, "WebExtensions", [exe, "-contentproc", "5", "tab"], 50)
        self.add(15, 10, "Socket Process", [exe, "-contentproc", "6", "socket"], 7)
        self.add(16, 10, "odd (name) x", ["/usr/bin/viewer"], 1000)
        self.add(17, 10, "gone", [], 1, state="Z")
        self.add(99, 1, "firefox", ["/usr/lib/firefox/firefox"], 5000)
        self.zram("zram0", 4000, 1000)
        r = self.measure(name="astra-browser")
        self.assertEqual(r["roots"], [10])
        self.assertEqual(r["groups"]["web pages"]["count"], 2)
        self.assertEqual(r["groups"]["web pages"]["ram"], 100 * KB)
        self.assertEqual(r["groups"]["extensions"]["ram"], 50 * KB)
        self.assertEqual(r["groups"]["socket"]["count"], 1)
        self.assertEqual(r["not_counted"], ["other program: odd (name) x"])
        self.assertEqual(r["ram"], 462 * KB)
        self.assertEqual(r["swap"], 200 * KB)
        self.assertEqual(r["zram_cost"], 50 * KB)
        self.assertTrue(r["exact"])
        self.assertIn("total", mr.report(r))

    def test_chromium_with_unreadable_renderer(self):
        exe = "/opt/brave.com/brave/brave"
        self.add(20, 1, "brave", [exe], 200)
        self.add(21, 20, "brave", [exe, "--type=zygote"], 5)
        self.add(22, 21, "brave", [exe, "--type=renderer"], None, 10, anon=80)
        self.add(23, 21, "brave", [exe, "--type=renderer", "--extension-process"], 30)
        self.add(24, 20, "brave", [exe, "--type=gpu-process"], 90)
        r = self.measure(name="brave")
        self.assertEqual(r["roots"], [20])
        self.assertEqual(r["ram"], (200 + 5 + 80 + 30 + 90) * KB)
        self.assertEqual(r["swap"], 10 * KB)
        self.assertFalse(r["exact"])
        self.assertIsNone(r["zram_cost"])
        text = mr.report(r)
        self.assertIn("(at least)", text)
        self.assertIn("on disk", text)

    def test_two_instances_and_disk_swap(self):
        self.add(30, 1, "astra-browser", ["a"], 1)
        self.add(31, 1, "astra-browser", ["a"], 2)
        self.zram("zram0", 100, 50)
        self.zram("zram1", 300, 50)
        (self.proc / "swaps").write_text(
            "Filename Type Size Used Priority\n/dev/zram0 partition 9 5 100\n/swap.img file 9 7 -1\n"
        )
        r = self.measure(name="astra-browser")
        self.assertEqual(r["roots"], [30, 31])
        self.assertEqual(r["ram"], 3 * KB)
        self.assertEqual(r["zram"], {"orig": 400, "used": 100, "other_swap_used": 7 * KB})
        self.assertEqual(self.measure(pids=[31])["ram"], 2 * KB)

    def test_nothing_running(self):
        self.assertIsNone(self.measure(name="astra-browser"))


class RealProc(unittest.TestCase):
    def test_child_of_ours(self):
        code = "b = bytearray(b'x') * (50 << 20); print(flush=True); input()"
        with subprocess.Popen(
            [sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as p:
            p.stdout.readline()
            r = mr.measure("/proc", "/sys", pids=[p.pid])
            p.communicate(b"\n")
        self.assertEqual(r["processes"], 1)
        self.assertGreater(r["ram"] + r["swap"], 50 << 20)
        self.assertLess(r["ram"] + r["swap"], 80 << 20)


if __name__ == "__main__":
    unittest.main()
