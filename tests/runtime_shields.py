#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Check blocking, dark pages and reopening of tabs in a built Astra Browser.

usage: runtime_shields.py BROWSER [--display NAME] [--part PART] [--screenshots DIR] [--launcher FILE]

Like runtime_check.py: a throwaway profile, local pages only. The names of real
sites, such as doubleclick.net and youtube.com, lead to this computer.
"""

# Use one display per running check: a window that is covered by another one is
# not drawn, and then Gecko does not note its scroll position.

import argparse
import contextlib
import http.server
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import runtime_check as rc
from runtime_check import wait_for

PROJECT = Path(__file__).resolve().parent.parent
SITE, AD, TUBE = "www.site.test", "ad.doubleclick.net", "www.youtube.com"
AD_CLASS, AD_ID = "ADFooter", "Ad-Content"

HEAD = "<!doctype html><meta charset=utf-8><title>%s</title>"
PAGES = {
    "/news": HEAD % "news" + """
<style>body{background:#fff;color:#111;font:16px sans-serif}</style>
<h1 style="position:fixed;top:0;left:0">Fixed</h1><p>Some text</p>
<div class="%(cls)s" id=byclass>ad</div><div id="%(id)s">ad</div><p id=plain class=article>text</p>
<img src="http://%(ad)s:%(port)d/ad.png"><script src="http://%(ad)s:%(port)d/ad.js"></script>
<img src="/own.png" id=own><div style="height:4000px"></div>
<script>setTimeout(() => { const d = document.createElement("div"); d.id = "late";
d.innerHTML = '<span class="%(cls)s" id=lateinner>late ad</span>'; document.body.append(d); }, 1500);</script>""",
    "/dark": HEAD % "dark" + "<style>body{background:#111;color:#eee}</style><p>Dark by itself</p>",
    "/scheme": HEAD % "scheme" + """<style>:root{color-scheme:light dark}
@media (prefers-color-scheme:dark){body{background:#101010;color:#eee}}</style><p>Follows</p>""",
    "/video": HEAD % "video" + """<video id=v src="/v.webm" preload=auto muted controls></video>
<video id=w src="/v.webm" preload=auto loop muted></video>""",
    "/watch": HEAD % "watch" + """
<script>var ytInitialPlayerResponse = {"adPlacements":[1],"playerAds":[1],"adSlots":[1],"videoDetails":{"title":"v"}};</script>
<script>window.first = JSON.stringify(ytInitialPlayerResponse);
window.parsed = JSON.stringify(JSON.parse('{"playerResponse":{"adPlacements":[1],"ok":1}}'));
fetch("/api").then(r => r.json()).then(j => { window.fetched = JSON.stringify(j); });
window.native = JSON.parse.toString();</script><p>video</p>""",
}


class Handler(http.server.BaseHTTPRequestHandler):
    seen = []
    values = {}
    video = b""

    def do_GET(self):
        path = self.path.split("?")[0]
        host = self.headers["Host"].split(":")[0]
        self.seen.append((host, path))
        kind, body = "text/html", None
        if path in PAGES:
            body = PAGES[path]
            if path == "/news":
                body = body % self.values
        elif path == "/api":
            kind, body = "application/json", '{"adPlacements":[1],"adSlots":[],"streamingData":{"a":1}}'
        elif path in ("/easylist.txt", "/easyprivacy.txt"):
            kind = "text/plain"
            body = "[Adblock Plus 2.0]\n! Version: 209901010000\n||newads.test^$third-party\n" + "! filler\n" * 2000
        elif path == "/v.webm":
            return self.send_video()
        elif path.endswith((".png", ".js")):
            kind, body = "text/javascript", "window.adRan = true;"
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write((body or "").encode())

    def send_video(self):
        size = len(self.video)
        first, last = 0, size - 1
        asked = self.headers.get("Range")
        if asked:
            a, _, z = asked.removeprefix("bytes=").partition("-")
            first, last = int(a), int(z or last)
        self.send_response(206 if asked else 200)
        self.send_header("Content-Type", "video/webm")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(last - first + 1))
        if asked:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(self.video[first : last + 1])

    def log_message(self, *args):
        pass


class Shields(rc.Check):
    def visit(self, host, path):
        url = f"http://{host}:{self.port}{path}"
        self.m.chrome("gBrowser.selectedTab = gBrowser.addTrustedTab(args[0]);", url)
        self.loaded(path)

    def loaded(self, path):
        time.sleep(0.5)
        ok = wait_for(lambda: self.m.chrome(
            "return gBrowser.currentURI.filePath == args[0] && !gBrowser.selectedTab.hasAttribute('busy');",
            path), 30)  # fmt: skip
        if not ok:
            raise rc.MarionetteError(f"{path} did not load")
        self.m.send("WebDriver:SwitchToWindow", handle=self.m.chrome(rc.HANDLE), focus=True)

    def shields(self, script, *args):
        return self.m.chrome(
            "const { AstraShields } = ChromeUtils.importESModule('resource:///modules/AstraShields.sys.mjs');"
            "const browser = gBrowser.selectedBrowser;" + script, *args)  # fmt: skip

    def shown(self, element):
        return self.m.content(
            f"const e = document.getElementById({json.dumps(element)}); return !!e && getComputedStyle(e).display != 'none';"
        )

    def inverted(self):
        return self.m.content("return getComputedStyle(document.documentElement).filter != 'none';")

    def ready(self):
        start = time.monotonic()
        ok = wait_for(lambda: self.shields("return !!AstraShields.service?.adListsReady;"), 60, 0.1)
        self.r.add("the block lists are loaded", ok, f"{time.monotonic() - start:.1f} s after the driver was ready")

    def blocks(self):
        self.visit(SITE, "/news")
        time.sleep(3)
        asked = [p for h, p in Handler.seen if h == AD]
        self.r.add("requests to an ad host are blocked", not asked, asked or "")
        self.r.add("the site's own files are not", (SITE, "/own.png") in Handler.seen)
        hidden = {e: self.shown(e) for e in ("byclass", AD_ID, "lateinner")}
        self.r.add("ad boxes are hidden, late ones too", not any(hidden.values()), hidden)
        self.r.add("the page itself is not hidden", self.shown("plain"))
        count = self.shields(
            "const { countBlocked } = ChromeUtils.importESModule('resource:///modules/AstraShields.sys.mjs');"
            "return countBlocked(browser.getContentBlockingLog());")  # fmt: skip
        self.r.add("the blocked host is counted", count == 1, count)

    def panel(self):
        self.m.chrome("document.getElementById('astra-shields-button').click();")
        time.sleep(1.5)
        state = self.m.chrome("""
            const get = id => document.getElementById("astra-shields-" + id);
            return { site: get("site")?.textContent, count: get("count")?.textContent,
              ads: get("ads")?.pressed, dark: get("dark")?.pressed, open: !!get("site")?.getClientRects().length };""")
        self.r.add("the shield button opens its panel",
                   state["open"] and state["ads"] and not state["dark"] and state["site"] == SITE, state)  # fmt: skip
        self.screenshot("shields-panel")
        self.m.chrome("document.getElementById('astra-shields-button').closest('window, html')"
                      ".ownerDocument.querySelector('#customizationui-widget-panel')?.hidePopup();")  # fmt: skip

    def site_off(self):
        Handler.seen.clear()
        self.shields("AstraShields.setBlocking(browser, false);")
        self.loaded("/news")
        time.sleep(3)
        self.r.add("blocking can be turned off for a site",
                   (AD, "/ad.js") in Handler.seen and self.shown("byclass"))  # fmt: skip
        Handler.seen.clear()
        self.shields("AstraShields.setBlocking(browser, true);")
        self.loaded("/news")
        time.sleep(3)
        self.r.add("and on again", not any(h == AD for h, _ in Handler.seen) and not self.shown("byclass"))

    def youtube(self):
        self.visit(TUBE, "/watch")
        got = wait_for(lambda: self.m.content(
            "const w = window.wrappedJSObject ?? window;"
            "return w.fetched ? [w.first, w.parsed, w.fetched, w.native] : null;"), 20)  # fmt: skip
        self.r.add("ad data is taken out of YouTube's answers",
                   got and not any("ad" in json.dumps(json.loads(t)).replace("loaded", "") and
                                   any(k in t for k in ("adPlacements", "adSlots", "playerAds")) for t in got[:3])
                   and "videoDetails" in got[0] and "streamingData" in got[2], got)  # fmt: skip

    def dark(self):
        self.visit(SITE, "/news")
        self.shields("AstraShields.setDark(browser, true);")
        time.sleep(0.5)
        self.r.add("a light page turns dark at once", self.inverted())
        top = self.m.content("scrollTo(0, 500); return document.querySelector('h1').getBoundingClientRect().top;")
        self.r.add("fixed elements stay in place", abs(top) < 40, top)
        self.screenshot("dark-page")
        self.m.chrome("gBrowser.selectedBrowser.reload();")
        self.loaded("/news")
        self.r.add("and stays dark after a reload", self.inverted())
        self.shields("AstraShields.setDark(browser, false);")
        time.sleep(0.5)
        self.r.add("and light again", not self.inverted())
        self.shields("AstraShields.setDarkEverywhere(true);")
        for path, name in (("/dark", "a page that is dark by itself"), ("/scheme", "a page with its own dark look")):
            self.visit(SITE, path)
            background = self.m.content("return getComputedStyle(document.body).backgroundColor;")
            self.r.add(f"{name} is left as it is", not self.inverted() and background.startswith("rgb(1"), background)
        self.shields("AstraShields.setDarkEverywhere(false);")

    def video(self):
        now = "return Math.round(document.getElementById('v').currentTime);"
        self.visit(SITE, "/video")
        self.m.content("document.getElementById('v').play(); document.getElementById('w').play();")
        time.sleep(1)
        self.m.content("document.getElementById('v').currentTime = 70; document.getElementById('w').currentTime = 40;")
        time.sleep(2)
        self.m.content("document.getElementById('v').pause();")
        time.sleep(1)
        left = self.m.content(now)
        self.m.chrome("""
            const tab = gBrowser.selectedTab;
            gBrowser.selectedTab = gBrowser.addTrustedTab("about:blank");
            await new Promise(r => setTimeout(r, 1000));
            await gBrowser.prepareDiscardBrowser(tab);
            gBrowser.discardBrowser(tab, true);
            await new Promise(r => setTimeout(r, 500));
            if (tab.linkedPanel) throw new Error("not unloaded");
            gBrowser.selectedTab = tab;""")
        self.loaded("/video")
        time.sleep(2)
        got = self.m.content(now)
        self.r.add("a video continues in an unloaded tab", left >= 70 and abs(got - left) <= 2, [left, got])
        looped = self.m.content("return document.getElementById('w').currentTime;")
        self.r.add("looping videos are left alone", looped < 5, looped)

        self.m.content("document.getElementById('w').remove(); document.getElementById('v').play();")
        time.sleep(1)
        self.main = self.windows()[0]
        self.r.add("Alt+P pops the video out", self.press_alt_p(self.main) == 1)
        floating = [w for w in self.windows() if w != self.main]
        self.r.add("and brings it back", bool(floating) and self.press_alt_p(floating[0]) == 0)
        self.m.send("Marionette:SetContext", value="content")

    def windows(self):
        self.m.send("Marionette:SetContext", value="chrome")
        handles = self.m.send("WebDriver:GetWindowHandles")
        return handles["value"] if isinstance(handles, dict) else handles

    def press_alt_p(self, handle):
        """Press it in the given window; returns the number of floating windows."""
        self.m.send("Marionette:SetContext", value="chrome")
        self.m.send("WebDriver:SwitchToWindow", handle=handle, focus=True)
        keys = [{"type": t, "value": k} for t, k in
                (("keyDown", "\ue00a"), ("keyDown", "p"), ("keyUp", "p"), ("keyUp", "\ue00a"))]  # fmt: skip
        with contextlib.suppress(rc.MarionetteError):  # The window may close on the way.
            self.m.send("WebDriver:PerformActions", actions=[{"type": "key", "id": "keys", "actions": keys}])
        time.sleep(2)
        with contextlib.suppress(rc.MarionetteError):
            self.m.send("WebDriver:SwitchToWindow", handle=self.main, focus=False)
        return self.m.chrome("return [...Services.wm.getEnumerator('Toolkit:PictureInPicture')].filter(w => !w.closed).length;")

    def update(self):
        self.m.chrome("Services.prefs.setStringPref('astra.blocklists.baseURL', args[0]);", f"http://{SITE}:{self.port}/")
        ok = self.m.chrome("""
            const { AstraBlockLists } = ChromeUtils.importESModule("resource:///modules/AstraBlockLists.sys.mjs");
            return AstraBlockLists.update();""")
        time.sleep(4)
        Handler.seen.clear()
        self.m.chrome("gBrowser.selectedTab = gBrowser.addTrustedTab(args[0]);", f"http://{SITE}:{self.port}/dark")
        self.loaded("/dark")
        self.m.content(f"const i = new Image(); i.src = 'http://x.newads.test:{self.port}/a.png'; document.body.append(i);"
                       f"const o = new Image(); o.src = 'http://{AD}:{self.port}/a.png'; document.body.append(o);")  # fmt: skip
        time.sleep(2)
        hosts = {h for h, p in Handler.seen if p == "/a.png"}
        self.r.add("newer lists replace the old ones", ok and hosts == {AD}, hosts)

    def before_restart(self):
        self.m.chrome("while (gBrowser.tabs.length > 1) { gBrowser.removeTab(gBrowser.tabs[0]); }")
        for path in ("/news", "/dark", "/scheme"):
            self.visit(SITE, path)
        self.m.chrome("gBrowser.selectedTab = gBrowser.tabs.find(t => t.label == 'news');")
        self.loaded("/news")
        self.m.content("scrollTo(0, 1234);")
        self.m.chrome("""const { TabStateFlusher } = ChromeUtils.importESModule(
            "resource:///modules/sessionstore/TabStateFlusher.sys.mjs");
            await TabStateFlusher.flushWindow(window);""")
        # Saved every 2 s here.
        time.sleep(8)

    def after_restart(self, how):
        def state():
            return self.m.chrome("return gBrowser.tabs.map(t => [t.label, !!t.linkedPanel, t.selected]);")

        wait_for(lambda: len(state()) >= 4, 30)
        self.loaded("/news")
        time.sleep(1)
        tabs = state()
        self.r.add(f"all tabs come back after {how}", [t[0] for t in tabs[1:]] == ["news", "dark", "scheme"], tabs)
        self.r.add("only the selected one is loaded", [t[0] for t in tabs if t[1]] == ["news"])
        wait_for(lambda: self.m.content("return scrollY;"), 10)
        time.sleep(1)
        y = self.m.content("return scrollY;")
        self.r.add("at the place where it was left", y == 1234, y)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("browser", type=Path)
    ap.add_argument("--display")
    ap.add_argument("--part", choices=("pages", "quit", "crash"), help="only this part; they can run side by side")
    ap.add_argument("--screenshots", type=Path, default=Path("screenshots"))
    ap.add_argument("--launcher", type=Path, default=PROJECT / "packaging/astra-browser")
    a = ap.parse_args()
    if a.part in (None, "pages"):
        Handler.video = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=5:d=120", "-c:v", "libvpx",
             "-deadline", "realtime", "-g", "10", "-f", "webm", "-cues_to_front", "1", "-"],
            stdout=subprocess.PIPE, check=True).stdout  # fmt: skip
    a.screenshots.mkdir(parents=True, exist_ok=True)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.values = {"cls": AD_CLASS, "id": AD_ID, "ad": AD, "port": server.server_port}
    rc.PREFS.pop("browser.startup.page")
    rc.PREFS.update({
        "astra.whatsnew.lastVersion": "1.1.1",
        "astra.blocklists.autoUpdate": False,
        "network.dns.localDomains": ",".join((SITE, AD, TUBE, "x.newads.test")),
        "network.stricttransportsecurity.preloadlist": False,
        "dom.security.https_first": False,
        "browser.sessionstore.interval": 2000,
    })  # fmt: skip
    work = Path(tempfile.mkdtemp(prefix="astra-check-"))
    results = rc.Results()
    b = rc.Browser(a.browser.resolve(), work, a.launcher.resolve(), a.display)

    def check():
        return Shields(b, results, server.server_port, a.screenshots.resolve())

    try:
        b.start()
        c = check()
        names = ("ready", "blocks", "panel", "site_off", "youtube", "dark", "video", "update")
        for name in names if a.part in (None, "pages") else ():
            with results.section(name):
                getattr(c, name)()
        for how in {"pages": (), "quit": ("quitting",), "crash": ("a crash",)}.get(a.part, ("quitting", "a crash")):
            with results.section(f"restart after {how}"):
                c.before_restart()
                if how == "quitting":
                    b.m.send("Marionette:Quit", flags=["eAttemptQuit"])
                else:
                    os.kill(b.process.pid, signal.SIGKILL)
                b.m.close()
                b.process.wait(60)
                time.sleep(3)
                (b.profile / "MarionetteActivePort").unlink(missing_ok=True)
                b.start(())
                c = check()
                c.after_restart(how)
        with results.section("crashes"):
            results.add("nothing alarming in the output", "MOZ_CRASH" not in b.log.read_text(errors="replace"))
    finally:
        b.cleanup()
        server.shutdown()
        if results.failed:
            print(f"\nProfile and output kept in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    print(f"\n{sum(r['ok'] is True for r in results.rows)} passed, {len(results.failed)} failed")
    return 1 if results.failed else 0


if __name__ == "__main__":
    sys.exit(main())
