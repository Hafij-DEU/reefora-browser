#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Copies the YouTube part of another Chromium browser's history to Reefora.

usage: import-youtube-history.py [--try] [FROM [TO]]

FROM and TO are History files. Opera's is only read, from a copy. Reefora must
be closed, and its file is saved next to it first. Running it again adds
nothing twice. --try shows what would be added, on a copy.
"""
import os, shutil, sqlite3, sys, tempfile, time
from pathlib import Path

HOME = Path.home()
YOUTUBE = "(" + " or ".join(f"u.url like 'https://{h}/%'" for h in ("www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com")) + ")"
CORE = 0xFF
# The browser's own import, on its setup page, keeps times only roughly.
SECOND = 1_000_000


def copy(path, folder, name):
    for end in ("", "-journal", "-wal"):
        if os.path.exists(f"{path}{end}"):
            shutil.copy2(f"{path}{end}", folder / f"{name}{end}")
    return folder / name


def running(profile):
    try:
        os.kill(int(os.readlink(profile / "SingletonLock").rsplit("-", 1)[1]), 0)
        return True
    except (OSError, ValueError):
        return False


def main():
    args = [a for a in sys.argv[1:] if a != "--try"]
    trial = "--try" in sys.argv
    found = [*HOME.glob("snap/opera/[0-9]*/.config/opera/Default/History"), *HOME.glob(".config/opera/Default/History"), *HOME.glob(".config/opera/History")]
    source = Path(args[0]) if args else max(found, key=lambda p: p.stat().st_mtime, default=None)
    target = Path(args[1]) if len(args) > 1 else HOME / ".config/astra-browser/Default/History"
    if not source or not source.exists() or not target.exists():
        sys.exit("No history file found.")
    if not trial and running(target.parent.parent):
        sys.exit("Reefora is open. Close all its windows first, then run this again. Nothing was changed.")
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        folder = Path(folder)
        old = sqlite3.connect(copy(source, folder, "from"))
        rows = old.execute(f"select u.url, u.title, u.typed_count, v.visit_time, v.transition, v.visit_duration "
                           f"from visits v join urls u on u.id = v.url where {YOUTUBE} and u.hidden = 0 order by v.visit_time").fetchall()
        old.close()
        backup = None
        if trial:
            target = copy(target, folder, "to")
        else:
            backup = target.with_name(f"History.before-import-{time.strftime('%Y%m%d-%H%M%S')}")
            c = sqlite3.connect(target)
            b = sqlite3.connect(backup)
            c.backup(b)
            b.close()
            c.close()
            backup.chmod(0o600)
        db = sqlite3.connect(target)
        pages = visits = 0
        with db:
            for url, title, typed, when, transition, duration in rows:
                row = db.execute("select id from urls where url = ?", (url,)).fetchone()
                if row:
                    page = row[0]
                    if db.execute("select 1 from visits where url = ? and visit_time between ? and ?", (page, when - SECOND, when + SECOND)).fetchone():
                        continue
                else:
                    page = db.execute("insert into urls (url, title, visit_count, typed_count, last_visit_time, hidden) values (?, ?, 0, 0, 0, 0)", (url, title)).lastrowid
                    pages += 1
                # Only the kind of visit, as start and end of a chain of its own.
                db.execute("insert into visits (url, visit_time, from_visit, transition, segment_id, visit_duration) values (?, ?, 0, ?, 0, ?)",
                           (page, when, (transition & CORE) | 0x30000000, duration))
                visits += 1
                db.execute("update urls set visit_count = visit_count + 1, last_visit_time = max(last_visit_time, ?) where id = ?", (when, page))
        good = db.execute("pragma integrity_check").fetchone()[0]
        db.close()
    print(f"{len(rows)} YouTube visits in the other browser. {'Would add' if trial else 'Added'} {visits} visits to {pages} new pages. File check: {good}")
    if backup:
        print(f"The history as it was: {backup}")


main()
