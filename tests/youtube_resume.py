#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Check on the real YouTube that a video continues after a restart.

usage: youtube_resume.py BROWSER quit|crash|unload DISPLAY [LAUNCHER]

Needs the internet. Uses a throwaway profile and no account.
"""

import os
import shutil
import signal
import sys
import tempfile
import time
from pathlib import Path

import runtime_check as rc

PROJECT = Path(__file__).resolve().parent.parent
VERSION = sys.argv[5] if len(sys.argv) > 5 else "1.1.1"
VIDEO = "https://www.youtube.com/watch?v=9bZkp7q19f0"
TIME = "const v = document.querySelector('video'); return v && v.duration ? [v.currentTime, v.paused, v.duration] : null;"


def look(m):
    m.send("WebDriver:SwitchToWindow", handle=m.chrome(rc.HANDLE), focus=True)
    try:
        return m.content(TIME)
    except rc.MarionetteError:
        return None


def main():
    binary, how, display = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3]
    launcher = Path(sys.argv[4]).resolve() if len(sys.argv) > 4 else PROJECT / "packaging/astra-browser"
    rc.PREFS.pop("browser.startup.page")
    rc.PREFS.update({"astra.whatsnew.lastVersion": VERSION, "astra.blocklists.autoUpdate": False})
    work = Path(tempfile.mkdtemp(prefix="astra-check-"))
    b = rc.Browser(binary, work, launcher, display)
    ok = False
    try:
        b.start(())
        m = b.m
        m.chrome("gBrowser.selectedTab = gBrowser.addTrustedTab(args[0]);", VIDEO)
        rc.wait_for(lambda: (look(m) or [0])[0] > 1, 40)
        m.content("(window.wrappedJSObject ?? window).document.getElementById('movie_player').seekTo(35, true);")
        # YouTube serves a browser under remote control only the first minute.
        # The position is noted every 5 s and the session saved every 15 s.
        time.sleep(22 if how == "crash" else 8)
        left = look(m)[0]
        saved = m.chrome("""const { SessionStore } = ChromeUtils.importESModule("resource:///modules/sessionstore/SessionStore.sys.mjs");
            return SessionStore.getCustomTabValue(gBrowser.selectedTab, "astra-video");""")
        if how == "unload":
            m.chrome("""window.t = gBrowser.selectedTab; gBrowser.selectedTab = gBrowser.addTrustedTab("about:blank");
                await new Promise(r => setTimeout(r, 1500)); await gBrowser.prepareDiscardBrowser(t); gBrowser.discardBrowser(t, true);
                await new Promise(r => setTimeout(r, 1000)); if (t.linkedPanel) throw new Error("not unloaded"); gBrowser.selectedTab = t;""")
        else:
            if how == "quit":
                m.send("Marionette:Quit", flags=["eAttemptQuit"])
            else:
                os.kill(b.process.pid, signal.SIGKILL)
            m.close()
            b.process.wait(60)
            time.sleep(2)
            (b.profile / "MarionetteActivePort").unlink(missing_ok=True)
            b.start(())
            m = b.m
        seen = []
        for _ in range(16):
            time.sleep(1)
            seen.append(look(m))
        found = [round(s[0]) for s in seen if s]
        if os.environ.get("SHOT"):
            m.send("Marionette:SetContext", value="chrome")
            Path(os.environ["SHOT"]).write_bytes(rc.base64.b64decode(m.send("WebDriver:TakeScreenshot", full=True)))
            print(m.chrome("return [gBrowser.tabs.map(t => [t.label, t.selected]), Services.console.getMessageArray().map(String).filter(s => /[Aa]stra/.test(s)).slice(-8)];"))
        ok = bool(found) and left - 8 <= found[-1] <= left + 40
        print("PASS" if ok else "FAIL", how, "left at", round(left), "saved", saved, "seen", found, "paused" if seen[-1] and seen[-1][1] else "playing")
    finally:
        b.cleanup()
        shutil.rmtree(work, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
