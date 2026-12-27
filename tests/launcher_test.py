#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Tests packaging/astra-browser with a pretend browser. Needs no build.

Run: python3 tests/launcher_test.py
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parent.parent / "packaging/astra-browser"
BROWSER = """#!%s
import json, os, sys, time
print(json.dumps({
    "args": sys.argv[1:],
    "pid": os.getpid(),
    "env": dict(os.environ),
    "cgroup": open("/proc/self/cgroup").read().strip().removeprefix("0::"),
}), flush=True)
time.sleep(float(os.environ.get("TEST_SLEEP", 0)))
sys.exit(7)
""" % sys.executable
ODD_ARGS = ["https://a.test/?q=a b&c=1", "", "*", "$(id)", "it's \"quoted\"", "--new-tab", "a\nb"]


def scope_expected():
    """Whether this session has what the launcher needs for a scope."""
    try:
        state = subprocess.run(
            ["busctl", "--user", "--quiet", "status"], capture_output=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return state.returncode == 0 and Path("/sys/fs/cgroup/cgroup.controllers").exists()


class Launcher(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="astra launcher ")
        self.addCleanup(self.dir.cleanup)
        self.browser = Path(self.dir.name, "pretend browser")
        self.browser.write_text(BROWSER)
        self.browser.chmod(0o755)

    def command(self, args=(), shell="sh"):
        return [shell, str(LAUNCHER), *args]

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ASTRA_", "MOZ_"))}
        return env | {"ASTRA_BROWSER_BIN": str(self.browser), "ASTRA_LIB": self.dir.name, "ASTRA_PROFILE": self.dir.name + "/profile",
                      "HOME": self.dir.name} | extra

    def launch(self, args=(), env=None, shell="sh"):
        done = subprocess.run(
            self.command(args, shell),
            env=self.env() if env is None else env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertEqual(done.stderr, "")
        return json.loads(done.stdout)

    def test_arguments_and_exit_status(self):
        for shell in ("sh", "bash"):
            with self.subTest(shell):
                self.assertEqual(self.launch(ODD_ARGS, shell=shell)["args"], ODD_ARGS)

    def test_own_scope(self):
        if not scope_expected():
            self.skipTest("no systemd user session with cgroup v2")
        seen = self.launch(env=self.env(ASTRA_CGROUP="/sys/fs/cgroup/bogus"))
        root = seen["env"]["ASTRA_CGROUP"]
        self.assertRegex(root, r"^/sys/fs/cgroup/.*/app\.slice/app-astra-browser-[0-9a-f]{8}\.scope$")
        self.assertEqual("/sys/fs/cgroup" + seen["cgroup"], root + "/main")
        end = time.monotonic() + 10
        while Path(root).exists() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(Path(root).exists(), "the scope is left behind")

    def test_becomes_the_browser(self):
        process = subprocess.Popen(
            self.command(), env=self.env(TEST_SLEEP="20"), stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        seen = json.loads(process.stdout.readline())
        self.assertEqual(seen["pid"], process.pid)
        root = seen["env"].get("ASTRA_CGROUP")
        if root:
            controllers = Path(root, "cgroup.subtree_control").read_text().split()
            self.assertIn("memory", controllers)
        process.terminate()
        self.assertEqual(process.wait(10), -signal.SIGTERM)

    def test_starts_without_a_scope(self):
        nowhere = str(Path(self.dir.name, "missing"))
        cases = {
            "switched off": self.env(ASTRA_NO_CGROUP="1", ASTRA_CGROUP="/sys/fs/cgroup/bogus"),
            "no session bus": self.env(
                XDG_RUNTIME_DIR=nowhere,
                DBUS_SESSION_BUS_ADDRESS=f"unix:path={nowhere}",
                ASTRA_CGROUP="/sys/fs/cgroup/bogus",
            ),
            "empty environment": {"ASTRA_BROWSER_BIN": str(self.browser), "PATH": "/usr/bin:/bin",
                                  "ASTRA_NO_CGROUP": "1"},
        }  # fmt: skip
        for name, env in cases.items():
            with self.subTest(name):
                seen = self.launch(["about:blank"], env)
                self.assertEqual(seen["args"], ["about:blank"])
                self.assertNotIn("ASTRA_CGROUP", seen["env"])

    def test_names_itself_as_the_command(self):
        self.assertEqual(self.launch()["env"]["MOZ_APP_LAUNCHER"], str(LAUNCHER))

    def test_missing_browser(self):
        done = subprocess.run(
            self.command(), env=self.env(ASTRA_BROWSER_BIN="/nonexistent"),
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        self.assertEqual(done.returncode, 127)
        self.assertIn("/nonexistent", done.stderr)


if __name__ == "__main__":
    unittest.main()
