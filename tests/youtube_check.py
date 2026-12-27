#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Look for ads on the real YouTube, with blocking on and off.

usage: youtube_check.py BROWSER --display NAME [--screenshots DIR] [--launcher FILE] [VIDEO_ID ...]

Needs the internet. Uses a throwaway profile and no account. YouTube does not
show an ad every time, so "sent" says whether its page offered any.
"""

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import runtime_check as rc

PROJECT = Path(__file__).resolve().parent.parent
STATE = """
const w = window.wrappedJSObject ?? window;
const v = document.querySelector("video");
const shown = s => [...document.querySelectorAll(s)].filter(e => e.getClientRects().length).length;
return {
  adPlaying: !!document.querySelector(".html5-video-player.ad-showing"),
  time: v && Math.round(v.currentTime * 10) / 10, length: v && Math.round(v.duration), paused: v && v.paused,
  adKeys: Object.keys(w.ytInitialPlayerResponse ?? {}).filter(k => /^ad|playerAds/.test(k)),
  status: w.ytInitialPlayerResponse?.playabilityStatus?.status ?? null,
  boxes: shown("ytd-ad-slot-renderer, #masthead-ad, #player-ads > *, ytd-in-feed-ad-layout-renderer"),
  title: document.title, address: location.href.slice(0, 80),
};"""
SENT = """return fetch(location.href).then(r => r.text()).then(t =>
  ["adPlacements", "adSlots", "playerAds"].filter(k => t.includes('"' + k + '"')));"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("browser", type=Path)
    ap.add_argument("videos", nargs="*", default=["9bZkp7q19f0", "kJQP7kiw5Fk", "JGwWNGJdvx8"])
    ap.add_argument("--display", required=True)
    ap.add_argument("--screenshots", type=Path, default=Path("screenshots"))
    ap.add_argument("--launcher", type=Path, default=PROJECT / "packaging/astra-browser")
    a = ap.parse_args()
    a.screenshots.mkdir(parents=True, exist_ok=True)
    rc.PREFS.update({"astra.whatsnew.lastVersion": "1.1.1", "astra.blocklists.autoUpdate": False})
    work = Path(tempfile.mkdtemp(prefix="astra-check-"))
    b = rc.Browser(a.browser.resolve(), work, a.launcher.resolve(), a.display)
    try:
        b.start()
        m = b.m
        time.sleep(8)
        for on in (True, False):
            m.chrome("Services.prefs.setBoolPref('privacy.trackingprotection.content.protection.enabled', args[0]);", on)
            for video in a.videos:
                m.chrome("gBrowser.selectedTab = gBrowser.addTrustedTab(args[0]);"
                         "if (gBrowser.tabs.length > 2) gBrowser.removeTab(gBrowser.tabs[1]);",
                         f"https://www.youtube.com/watch?v={video}")  # fmt: skip
                time.sleep(3)
                seen = []
                m.send("WebDriver:SwitchToWindow", handle=m.chrome(rc.HANDLE), focus=True)
                for _ in range(10):
                    time.sleep(1.5)
                    try:
                        seen.append(m.content(STATE))
                    except rc.MarionetteError as e:
                        seen.append({"adPlaying": None, "error": str(e)[:100]})
                last = seen[-1]
                try:
                    sent = m.content(SENT)
                except rc.MarionetteError as e:
                    sent = str(e)[:100]
                print("blocking", "on " if on else "off", video, "ad playing in",
                      sum(bool(s["adPlaying"]) for s in seen), "of", len(seen), "looks; sent:", sent,
                      json.dumps(last), flush=True)  # fmt: skip
                m.send("Marionette:SetContext", value="chrome")
                shot = a.screenshots / f"youtube-{'on' if on else 'off'}-{video}.png"
                shot.write_bytes(rc.base64.b64decode(m.send("WebDriver:TakeScreenshot", full=True)))
    finally:
        b.cleanup()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
