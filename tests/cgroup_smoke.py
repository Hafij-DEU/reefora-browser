#!/usr/bin/env python3
"""Exercises the cgroup file protocol that AstraMemory.sys.mjs relies on.

Runs itself in a throwaway delegated systemd user scope, so it needs no root and
touches nothing else. Exit status: 0 passed, 1 failed, 77 not supported here.
"""

import errno
import os
import signal
import subprocess
import sys
import time

MB = 1024 * 1024
HOG_MB = 160
CHUNK = 32 * MB
CHILD = r"""
import random, sys
line = random.Random(1).randbytes(1024) + bytes(3072)
data = bytearray(line * (256 * int(sys.argv[1])))
print("ready", flush=True)
for _ in sys.stdin:
    print(sum(data[::4096]) >= 0, flush=True)
"""

failures = 0


def check(ok, what):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", what, flush=True)


def skip(why):
    print("SKIP", why)
    sys.exit(77)


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text):
    """One plain write(), like the worker. Returns the errno, 0 if it worked."""
    fd = os.open(path, os.O_WRONLY)
    try:
        os.write(fd, text.encode())
        return 0
    except OSError as e:
        return e.errno
    finally:
        os.close(fd)


def counters(path):
    rows = (line.split() for line in read(path).splitlines())
    return {
        row[0].rstrip(":"): int(row[1])
        for row in rows
        if len(row) > 1 and row[1].isdigit()
    }


def anon(cgroup):
    return counters(f"{cgroup}/memory.stat")["anon"]


def zram_is_preferred():
    rows = [line.split() for line in read("/proc/swaps").splitlines()[1:]]
    if not rows:
        return False
    best = max(rows, key=lambda r: int(r[4]))
    return best[0].startswith("/dev/zram") and int(best[2]) - int(best[3]) > 512 * 1024


def inside():
    own = read("/proc/self/cgroup").strip().split("::", 1)[1]
    root = "/sys/fs/cgroup" + own
    print("scope", root)

    # What the launcher does.
    os.mkdir(f"{root}/main")
    check(write(f"{root}/main/cgroup.procs", str(os.getpid())) == 0, "move the launcher to main")
    check(write(f"{root}/cgroup.subtree_control", "+memory") == 0, "enable the memory controller")
    check(read("/proc/self/cgroup").strip() == f"0::{own}/main", "main is visible in /proc/self/cgroup")
    check("memory" in read(f"{root}/cgroup.subtree_control").split(), "memory is in subtree_control")

    # What AstraMemory does with a new process.
    child = subprocess.Popen(
        [sys.executable, "-c", CHILD, str(HOG_MB)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    group = f"{root}/content-{child.pid}"
    os.mkdir(group)
    check(write(f"{group}/cgroup.procs", str(child.pid)) == 0, "move the process right at creation")
    child.stdout.readline()
    before = anon(group)
    check(before > 0.95 * HOG_MB * MB, f"its memory is charged to its own cgroup ({before // MB} MB)")

    if zram_is_preferred():
        syntax = None
        for arg in (" swappiness=max", " swappiness=200", ""):
            if write(f"{group}/memory.reclaim", f"4096{arg}") != errno.EINVAL:
                syntax = arg
                break
        check(syntax is not None, f"memory.reclaim syntax: bytes{syntax!r}")
        results = []
        slowest = 0.0
        while (left := anon(group)) > 8 * MB and len(results) < 50:
            start = time.monotonic()
            code = write(f"{group}/memory.reclaim", f"{min(CHUNK, left)}{syntax}")
            slowest = max(slowest, time.monotonic() - start)
            results.append(code)
            if code and (code != errno.EAGAIN or left - anon(group) < CHUNK // 4):
                break
        after = anon(group)
        check(set(results) <= {0, errno.EAGAIN}, f"{len(results)} chunks, slowest {slowest:.2f} s")
        check(after < before / 4, f"compressed {before // MB} MB to {after // MB} MB")
        check(
            write(f"{group}/memory.reclaim", f"{4096 * MB}{syntax}") == errno.EAGAIN,
            "asking for more than there is gives EAGAIN",
        )
        status = counters(f"/proc/{child.pid}/status")
        check(status["VmSwap"] * 1024 > before / 2, "VmSwap shows what was moved")
        start = time.monotonic()
        child.stdin.write("touch\n")
        child.stdin.flush()
        check(child.stdout.readline() == "True\n", f"it still works, woke up in {time.monotonic() - start:.2f} s")
        check(anon(group) > before / 2, "its memory came back")
    else:
        print("SKIP compression: no preferred zram swap with free space")

    # What AstraMemory does when a process ends.
    try:
        os.rmdir(group)
        check(False, "a populated cgroup cannot be removed")
    except OSError as e:
        check(e.errno == errno.EBUSY, "a populated cgroup cannot be removed")
    child.send_signal(signal.SIGKILL)
    child.wait()
    for _ in range(50):
        try:
            os.rmdir(group)
            break
        except OSError:
            time.sleep(0.05)
    check(not os.path.exists(group), "plain rmdir removes the empty cgroup")
    os.mkdir(group)
    check(write(f"{group}/cgroup.procs", str(child.pid)) == errno.ESRCH, "moving a dead process gives ESRCH")
    os.rmdir(group)
    sys.exit(1 if failures else 0)


def main():
    if not os.path.exists("/sys/fs/cgroup/cgroup.controllers"):
        skip("no cgroup v2")
    command = ["systemd-run", "--user", "--scope", "--quiet", "-p", "Delegate=yes"]
    try:
        probe = subprocess.run([*command, "true"], capture_output=True, text=True)
    except FileNotFoundError:
        skip("no systemd-run")
    if probe.returncode:
        skip(f"no delegated scope: {probe.stderr.strip()}")
    sys.exit(
        subprocess.run([*command, sys.executable, os.path.abspath(__file__), "--inside"]).returncode
    )


if __name__ == "__main__":
    inside() if sys.argv[1:] == ["--inside"] else main()
