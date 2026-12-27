#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.
"""Check a built Astra Browser from the outside.

Starts the browser headless, through the launcher, with a throwaway profile and
home directory, serves some local pages to it and drives it over Marionette.
Uses no network and does not touch other browsers or your own profile.

usage: runtime_check.py BROWSER [--screenshots DIR] [--json FILE] [--display NAME] [--keep]

With --display it uses that Wayland display and also checks that a second start
hands its link over, which Gecko cannot do when headless. An invisible one:
gnome-shell --headless --no-x11 --virtual-monitor 1366x768 --wayland-display NAME

BROWSER is the program itself, for example obj-astra/dist/bin/astra-browser or
/usr/lib/astra-browser/astra-browser. Before a release check the packaged one,
obj-astra/dist/astra-browser/astra-browser: files that are missing from
package-manifest.in are only missing there. Takes about five minutes, because the
memory saver looks at the tabs once in 45 seconds. Exit status 0: all passed.
"""

import argparse
import base64
import contextlib
import http.server
import io
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import wave
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
MB = 1 << 20
PAGE_MB = 96
TYPED = "typed by a person, must survive"
# Two rounds of the memory saver's timer, plus time to do the work.
ROUND = 150

PREFS = {
    "marionette.port": 0,
    "astra.memory.enabled": True,
    "astra.memory.compress.enabled": True,
    # Long at first; the checks lower them when the tabs are ready.
    "astra.memory.compress.idleSeconds": 3600,
    "astra.memory.unload.enabled": True,
    "astra.memory.unload.idleSeconds": 7200,
    # High enough that the budget never unloads anything here.
    "astra.memory.budgetMB": 65536,
    # As if an older version had run before.
    "astra.whatsnew.lastVersion": "0.0.1",
    "browser.startup.page": 0,
    "browser.aboutwelcome.enabled": False,
    "media.autoplay.default": 0,
    # Play for real, but silently.
    "media.volume_scale": "0.0",
    # The audio tab is opened in the background.
    "media.block-autoplay-until-in-foreground": False,
    # Marionette turns the new tab page's parts off unless a value is set.
    "browser.newtabpage.activity-stream.testing.shouldInitializeFeeds": True,
}


# Marionette: "<length in bytes>:<JSON>" both ways. The server greets first,
# commands are [0, id, name, params], answers [1, id, error, result].


class MarionetteError(Exception):
    pass


class Marionette:
    def __init__(self, port, timeout=240):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.buffer = b""
        self.last_id = 0
        hello = self._receive()
        if hello.get("marionetteProtocol") != 3:
            raise MarionetteError(f"unexpected greeting {hello}")

    def _receive(self):
        while b":" not in self.buffer:
            self._more()
        length, self.buffer = self.buffer.split(b":", 1)
        length = int(length)
        while len(self.buffer) < length:
            self._more()
        body, self.buffer = self.buffer[:length], self.buffer[length:]
        return json.loads(body)

    def _more(self):
        data = self.sock.recv(1 << 16)
        if not data:
            raise MarionetteError("the browser closed the connection")
        self.buffer += data

    def send(self, name, **params):
        self.last_id += 1
        body = json.dumps([0, self.last_id, name, params]).encode()
        self.sock.sendall(b"%d:%s" % (len(body), body))
        kind, answer_id, error, result = self._receive()
        if kind != 1 or answer_id != self.last_id:
            raise MarionetteError(f"answer {kind}/{answer_id} to command {self.last_id}")
        if error:
            raise MarionetteError(f"{name}: {error['error']}: {error['message']}")
        # Most results are wrapped in {"value": ...}, a few older ones are not.
        if isinstance(result, dict) and set(result) == {"value"}:
            return result["value"]
        return result

    def close(self):
        self.sock.close()

    def _run(self, context, script, args):
        self.send("Marionette:SetContext", value=context)
        return self.send(
            "WebDriver:ExecuteScript",
            script=script,
            args=list(args),
            filename=f"runtime_check-{context}",
        )

    def chrome(self, script, *args):
        """Runs an async function body in the browser window."""
        return self._run("chrome", CHROME_HELPERS % script, args)

    def content(self, script, *args):
        return self._run("content", script, args)


CHROME_HELPERS = """
const args = arguments;
const findTab = title => gBrowser.tabs.find(t => t.label == title);
const { AstraMemory } = ChromeUtils.importESModule(
  "resource:///modules/AstraMemory.sys.mjs"
);
return (async () => {
%s
})();
"""

WATCH_CRASHES = """
window.astraCheckCrashes = [];
window.astraCheckObserver = (subject, topic, childID) => {
  const props = subject.QueryInterface(Ci.nsIPropertyBag2);
  if (props.hasKey("abnormal")) {
    window.astraCheckCrashes.push(childID);
  }
};
Services.obs.addObserver(window.astraCheckObserver, "ipc:content-shutdown");
"""

# linkedPanel is empty while a tab is unloaded; asking such a tab's browser for
# more would load it.
LIST_TABS = """
return Array.from(gBrowser.tabs, tab => {
  const loaded = !!tab.linkedPanel;
  const browser = loaded ? tab.linkedBrowser : null;
  return {
    title: tab.label,
    loaded,
    busy: tab.hasAttribute("busy"),
    crashed: tab.hasAttribute("crashed"),
    selected: tab.selected,
    playing: !!tab.soundPlaying,
    mark: tab.getAttribute("astra-state") ?? "",
    url: browser?.currentURI.spec ?? "",
    pid: browser?.browsingContext?.currentWindowGlobal?.osPid ?? 0,
  };
});
"""

HANDLE = """
const { NavigableManager } = ChromeUtils.importESModule(
  "chrome://remote/content/shared/NavigableManager.sys.mjs"
);
return NavigableManager.getIdForBrowser(gBrowser.selectedBrowser);
"""

# Script errors, and console.error() calls of our own pages and modules.
CONSOLE_ERRORS = """
const errors = [];
for (const message of Services.console.getMessageArray()) {
  if (!(message instanceof Ci.nsIScriptError)) {
    continue;
  }
  if (!(message.flags & (Ci.nsIScriptError.warningFlag | Ci.nsIScriptError.infoFlag))) {
    errors.push(`${message.sourceName}:${message.lineNumber}: ${message.errorMessage}`);
  }
}
const storage = Cc["@mozilla.org/consoleAPI-storage;1"].getService(
  Ci.nsIConsoleAPIStorage
);
for (const event of storage.getEvents()) {
  if (["error", "assert", "exception"].includes(event.level)) {
    errors.push(`${event.filename}:${event.lineNumber}: ${event.arguments.map(String)}`);
  }
}
return errors;
"""


# Local pages

PAGE = """<!doctype html><meta charset=utf-8><title>%(title)s</title>
<h1>%(title)s</h1><p id=info></p>
<form><input id=line><textarea id=area></textarea></form>
<script>
// Memory like a real page has: part repeats itself, part does not.
const size = %(mb)d << 20;
window.ballast = new Uint8Array(size);
let x = 12345;
for (let at = 0; at < size; at += 4096) {
  for (let i = 0; i < 1024; i++) {
    x = (Math.imul(x, 1103515245) + 12345) >>> 0;
    ballast[at + i] = x >>> 16;
  }
  ballast.fill(at >> 12, at + 1024, at + 4096);
}
window.checksum = () => {
  let sum = 0;
  for (let i = 0; i < size; i += 512) {
    sum = (Math.imul(sum, 31) + ballast[i]) >>> 0;
  }
  return sum;
};
window.sumAtLoad = checksum();
window.loadId = Math.random().toString(36);
info.textContent = `${size >> 20} MB`;
</script>%(extra)s"""


def tone():
    rate = 8000
    samples = [int(9000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate)]
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(struct.pack(f"<{rate}h", *samples))
    return out.getvalue()


class Handler(http.server.BaseHTTPRequestHandler):
    sound = tone()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/tone.wav":
            kind, body = "audio/wav", self.sound
        elif url.path == "/page":
            title = re.sub(r"[^\w-]", "", query.get("title", "page"))
            extra = "<audio src=/tone.wav loop autoplay></audio>" if "audio" in query else ""
            values = {"title": title, "mb": int(query.get("mb", PAGE_MB)), "extra": extra}
            kind, body = "text/html", (PAGE % values).encode()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(body)

    def log_message(self, *args):
        pass


# Processes and cgroups


def cgroup_of(pid):
    """Absolute path of a process's cgroup v2, or None."""
    try:
        text = Path(f"/proc/{pid}/cgroup").read_text()
    except OSError:
        return None
    m = re.search(r"^0::(/.*)$", text, re.M)
    return Path("/sys/fs/cgroup" + m[1]) if m else None


def counter(cgroup, name):
    try:
        return int((cgroup / name).read_text())
    except (OSError, ValueError, TypeError):
        return 0


def wait_for(test, timeout, every=0.5):
    """The first true value of test(), or its last value after the timeout."""
    end = time.monotonic() + timeout
    while True:
        value = test()
        if value or time.monotonic() >= end:
            return value
        time.sleep(every)


class Skipped(Exception):
    """An earlier failure makes this check meaningless."""


class Results:
    def __init__(self):
        self.rows = []

    def add(self, name, ok, detail=""):
        self.rows.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail != "" else ""), flush=True)
        return bool(ok)

    def note(self, text):
        self.rows.append({"name": text, "ok": None, "detail": ""})
        print(f"note  {text}", flush=True)

    @contextlib.contextmanager
    def section(self, name):
        """An exception fails this section only, not the ones after it."""
        try:
            yield
        except Skipped as e:
            self.add(name, False, f"skipped: {e}")
        except (MarionetteError, OSError, KeyError, TypeError, ValueError) as e:
            self.add(name, False, f"{type(e).__name__}: {e}")

    @property
    def failed(self):
        return [r["name"] for r in self.rows if r["ok"] is False]


class Browser:
    def __init__(self, binary, work, launcher, display=None):
        self.work = work
        self.profile = work / "profile"
        self.home = work / "home"
        self.log = work / "browser.log"
        self.profile.mkdir()
        self.home.mkdir()
        (self.profile / "user.js").write_text(
            "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in PREFS.items())
        )
        # XDG_RUNTIME_DIR and the session bus stay: the launcher needs them.
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("MOZ_", "XPCOM_", "ASTRA_")) and k != "SSLKEYLOGFILE"
        }
        self.env.update(
            HOME=str(self.home),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_CACHE_HOME=str(self.home / ".cache"),
            XDG_DATA_HOME=str(self.home / ".local/share"),
            ASTRA_BROWSER_BIN=str(binary),
            ASTRA_LAUNCHER_DEBUG="1",
        )
        self.display = display
        self.command = ["sh", str(launcher), "--profile", str(self.profile)]
        if display:
            self.env.pop("DISPLAY", None)
            self.env.update(WAYLAND_DISPLAY=display, MOZ_ENABLE_WAYLAND="1")
        else:
            self.command.append("--headless")
        self.process = None
        self.scope = None
        self.m = None

    def start(self, urls=("about:blank",)):
        with self.log.open("wb") as log:
            self.process = subprocess.Popen(
                [*self.command, "--marionette", "--remote-allow-system-access", *urls],
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        port_file = self.profile / "MarionetteActivePort"

        def port():
            if self.process.poll() is not None:
                raise MarionetteError(
                    f"the browser ended with status {self.process.returncode}:\n{self.log_tail()}"
                )
            with contextlib.suppress(OSError, ValueError):
                return int(port_file.read_text())
            return None

        number = wait_for(port, 90, 0.2)
        if not number:
            raise MarionetteError(f"Marionette did not start:\n{self.log_tail()}")
        self.m = Marionette(number)
        capabilities = self.m.send("WebDriver:NewSession")["capabilities"]
        self.m.send("WebDriver:SetTimeouts", script=180000, pageLoad=60000, implicit=0)
        group = cgroup_of(self.process.pid)
        if group and group.name == "main" and group.parent.name.startswith("app-astra-browser-"):
            self.scope = group.parent
        return capabilities

    def log_tail(self, lines=30):
        with contextlib.suppress(OSError):
            return "\n".join(self.log.read_text(errors="replace").splitlines()[-lines:])
        return ""

    def cleanup(self):
        """Ends only what this script started."""
        if self.m:
            self.m.close()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.scope and self.scope.exists():
            subprocess.run(
                ["systemctl", "--user", "stop", self.scope.name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )


class Check:
    def __init__(self, browser, results, port, shots):
        self.b = browser
        self.m = browser.m
        self.r = results
        self.port = port
        self.shots = shots

    # Helpers

    def tabs(self):
        return {t["title"]: t for t in self.m.chrome(LIST_TABS)}

    def status(self):
        s = self.m.chrome("return AstraMemory.getStatus();")
        s["byTitle"] = {t["title"]: t for t in s["tabs"]}
        return s

    def set_pref(self, name, value):
        self.m.chrome("Services.prefs.setIntPref(args[0], args[1]);", name, value)

    def open(self, title, host, extra=""):
        """Opens a tab in the background and waits until it is loaded."""
        url = f"http://{host}:{self.port}/page?title={title}{extra}"
        self.m.chrome("gBrowser.addTrustedTab(args[0], { inBackground: true });", url)
        ready = wait_for(
            lambda: (t := self.tabs().get(title)) and not t["busy"] and t["pid"], 60
        )
        if not ready:
            raise MarionetteError(f"{url} did not load: {self.tabs()}")

    def select(self, title):
        """Selects a tab and lets content() run in it."""
        found = self.m.chrome(
            "const tab = findTab(args[0]); if (tab) { gBrowser.selectedTab = tab; } return !!tab;",
            title,
        )
        if not found:
            raise MarionetteError(f"no tab {title}")
        self.m.send("WebDriver:SwitchToWindow", handle=self.m.chrome(HANDLE), focus=True)
        self.m.send("Marionette:SetContext", value="content")

    def group(self, title):
        """The tab's own cgroup, or None if it is still with the browser."""
        pid = self.tabs().get(title, {}).get("pid")
        path = cgroup_of(pid) if pid else None
        if path and self.b.scope and path.parent == self.b.scope and path.name != "main":
            return path
        return None

    def swapped(self, title):
        return counter(self.group(title), "memory.swap.current")

    def screenshot(self, name):
        self.m.send("Marionette:SetContext", value="chrome")
        png = base64.b64decode(self.m.send("WebDriver:TakeScreenshot", full=True))
        path = self.shots / f"{name}.png"
        path.write_bytes(png)
        return path

    def ram(self, label):
        """Notes the browser's memory, measured from the outside."""
        done = subprocess.run(
            [sys.executable, str(PROJECT / "scripts/measure-ram.py"), "--json",
             "--pid", str(self.b.process.pid)],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        if done.returncode == 0:
            r = json.loads(done.stdout)
            zram = r["zram_cost"] or 0
            self.r.note(
                f"RAM {label}: {(r['ram'] + zram) / MB:.0f} MB in all "
                f"({r['ram'] / MB:.0f} MB plain, {r['swap'] / MB:.0f} MB swapped, "
                f"which takes about {zram / MB:.0f} MB in zram)"
            )

    # Checks, in this order

    def launch(self, capabilities):
        r = self.r
        r.note(f"{capabilities.get('browserName')} {capabilities.get('browserVersion')}, profile {capabilities.get('moz:profile')}")
        r.add(
            "launcher becomes the browser process",
            capabilities.get("moz:processID") == self.b.process.pid,
            capabilities.get("moz:processID"),
        )
        r.add(
            "browser runs in <scope>/main in app.slice",
            self.b.scope and self.b.scope.parent.name == "app.slice",
            cgroup_of(self.b.process.pid),
        )
        if self.b.scope:
            r.add(
                "memory controller is on for tab cgroups",
                "memory" in (self.b.scope / "cgroup.subtree_control").read_text().split(),
            )
        info = self.m.chrome("return { ua: navigator.userAgent, name: Services.appinfo.name };")
        r.add(
            "user agent is the standard Firefox one",
            re.fullmatch(
                r"Mozilla/5\.0 \(X11; [^)]*; rv:\d+\.0\) Gecko/20100101 Firefox/\d+\.0", info["ua"]
            ),
            info["ua"],
        )
        # Without astra-prefs.js the module works, but the settings show zeros.
        default = self.m.chrome(
            "return Services.prefs.getDefaultBranch('')"
            ".getIntPref('astra.memory.unload.idleSeconds', -1);"
        )
        r.add("our default preferences are there", default == 3600, default)
        r.add("own profile only", not (self.b.home / ".mozilla").exists())
        self.m.chrome(WATCH_CRASHES)

    def whats_new_opens(self):
        page = "about:whatsnew-astra"

        def opened():
            return [t for t in self.tabs().values() if t["url"] == page]

        wait_for(opened, 60)
        time.sleep(2)
        self.r.add("What's new opens once after an update", len(opened()) == 1, len(opened()))
        stored = self.m.chrome(
            "return ['lastVersion', 'firstSeen'].map(p =>"
            " Services.prefs.getStringPref('astra.whatsnew.' + p, ''));"
        )
        version = json.loads(self.m.chrome(
            "return (await fetch('chrome://browser/content/astra/changelog.json')).text();"
        ))["releases"][0]["version"]  # fmt: skip
        self.r.add("the new version is stored", stored[0] == version, stored)
        age = time.time() - float(stored[1] or 0) / 1000
        self.r.add("the time it was first seen is stored", 0 <= age < 600, stored[1])

    def about_page(self, url, name, expectations):
        """Opens a built-in page; expectations are JS expressions that must be true."""
        self.m.chrome("Services.console.reset();")
        self.m.chrome(
            "gBrowser.selectedTab = gBrowser.tabs.find(t => t.linkedPanel &&"
            " t.linkedBrowser.currentURI.spec == args[0]) ??"
            " gBrowser.addTrustedTab(args[0]);",
            url,
        )
        wait_for(lambda: self.m.chrome(
            "return gBrowser.currentURI.spec == args[0] &&"
            " !gBrowser.selectedTab.hasAttribute('busy');", url), 30)  # fmt: skip
        # These pages run in the parent process, so the window can look inside.
        for text, expression in expectations.items():
            look = f"const document = gBrowser.contentDocument; return !!({expression});"
            ok = wait_for(lambda script=look: self.m.chrome(script), 20)
            self.r.add(f"{url} {text}", ok)
        for scheme, value in (("light", 1), ("dark", 0)):
            self.set_pref("layout.css.prefers-color-scheme.content-override", value)
            time.sleep(1)
            path = self.screenshot(f"{name}-{scheme}")
            self.r.add(f"{url} screenshot, {scheme}", path.stat().st_size > 5000, path)
        self.m.chrome(
            "Services.prefs.clearUserPref('layout.css.prefers-color-scheme.content-override');"
        )
        errors = self.m.chrome(CONSOLE_ERRORS)
        ours = [e for e in errors if re.search(r"astra|memory-saver|whatsnew", e, re.I)]
        self.r.add(f"{url} has no console errors", not ours, "; ".join(ours))
        for e in errors:
            if e not in ours:
                self.r.note(f"unrelated console error: {e}")

    def new_tab_page(self):
        """It stays blank when a part that it waits for never starts."""
        for url in ("about:home", "about:newtab"):
            self.m.chrome("gBrowser.selectedTab = gBrowser.addTrustedTab(args[0]);", url)
            wait_for(lambda: self.m.chrome(
                "return gBrowser.currentURI.spec == args[0] &&"
                " !gBrowser.selectedTab.hasAttribute('busy');", url), 30)  # fmt: skip
            self.m.send("WebDriver:SwitchToWindow", handle=self.m.chrome(HANDLE), focus=True)
            drawn = wait_for(lambda: self.m.content(
                "return !!document.getElementById('root')?.childElementCount;"), 30)  # fmt: skip
            self.r.add(f"{url} is not blank", drawn)
            self.screenshot(url.replace(":", "-"))
            self.m.chrome("gBrowser.removeTab(gBrowser.selectedTab);")

    def open_pages(self):
        self.open("alpha", "127.0.0.1")
        self.open("beta", "localhost")
        self.open("gamma", "gamma.localhost")
        self.open("audio", "audio.localhost", "&audio=1")
        self.open("delta", "delta.localhost")
        playing = wait_for(lambda: self.tabs()["audio"]["playing"], 30)
        self.r.add("the audio tab plays", playing)

        self.select("gamma")
        for field in ("line", "area"):
            element = self.m.send("WebDriver:FindElement", using="css selector", value=f"#{field}")
            element_id = next(iter(element.values()))
            self.m.send("WebDriver:ElementClick", id=element_id)
            self.m.send("WebDriver:ElementSendKeys", id=element_id, text=TYPED)
        self.r.add("typing works", self.typed_text() == [TYPED, TYPED])

        self.load_ids = {}
        for title in ("alpha", "beta", "gamma", "delta"):
            self.select(title)
            self.load_ids[title] = self.m.content("return window.loadId;")
        # delta stays selected.

    def typed_text(self):
        return self.m.content(
            "return ['line', 'area'].map(id => document.getElementById(id).value);"
        )

    def own_cgroups(self):
        titles = ("alpha", "beta", "gamma", "audio", "delta")
        groups = {t: self.group(t) for t in titles}
        names = {t: g.name if g else None for t, g in groups.items()}
        self.r.add("every site has its own cgroup", all(groups.values()) and len(set(groups.values())) == 5, names)
        small = {
            t: counter(g, "memory.current") // MB
            for t, g in groups.items()
            if counter(g, "memory.current") < PAGE_MB * 0.8 * MB
        }
        self.r.add("their memory is charged there", not small, small)
        self.r.add("nothing is in the scope's top cgroup",
                   self.b.scope and not (self.b.scope / "cgroup.procs").read_text().strip())  # fmt: skip

    def compress(self):
        status = self.status()
        if not self.r.add("compression is available", status["compressionAvailable"], status["reason"]):
            raise Skipped("compression is not available here")
        idle = ("alpha", "beta", "gamma")
        self.ram("before compression")
        before = {t: self.swapped(t) for t in idle}
        self.set_pref("astra.memory.compress.idleSeconds", 5)

        def grown():
            return all(self.swapped(t) - before[t] > PAGE_MB * 0.6 * MB for t in idle)

        wait_for(grown, ROUND, 2)
        # The last chunk may still be on its way.
        wait_for(lambda: all(self.status()["byTitle"][t]["state"] == "compressed" for t in idle), 30, 2)
        for t in idle:
            grew = self.swapped(t) - before[t]
            left = counter(self.group(t), "memory.current")
            self.r.add(f"idle tab {t} is compressed", grew > PAGE_MB * 0.6 * MB,
                       f"{grew // MB} MB swapped, {left // MB} MB left")  # fmt: skip
        status = self.status()
        states = {t: status["byTitle"][t]["state"] for t in (*idle, "audio", "delta")}
        self.r.add("getStatus() calls them compressed", all(states[t] == "compressed" for t in idle), states)
        marks = {t: self.tabs()[t]["mark"] for t in states}
        self.r.add("only compressed tabs are dimmed",
                   all((marks[t] == "compressed") == (t in idle) for t in marks), marks)  # fmt: skip
        self.r.add("the playing tab is protected", states["audio"] == "protected", states["audio"])
        self.r.add("the selected tab is active", states["delta"] == "active", states["delta"])
        for t in ("audio", "delta"):
            self.r.add(f"tab {t} is not compressed", self.swapped(t) < 16 * MB, f"{self.swapped(t) // MB} MB swapped")
        self.r.add("the savings are reported", status["savedBytes"] > 0 and status["zram"],
                   f"{status['savedBytes'] // MB} MB")  # fmt: skip
        self.ram("after compression")

    def wake(self):
        # Keep the memory saver from compressing it again while we look.
        self.set_pref("astra.memory.compress.idleSeconds", 3600)
        swapped = self.swapped("alpha")
        if swapped < PAGE_MB * 0.5 * MB:
            raise Skipped("the tab is not compressed")
        start = time.monotonic()
        self.select("alpha")
        intact = self.m.content("return !!window.checksum && window.checksum() == window.sumAtLoad;")
        took = time.monotonic() - start
        self.r.add("a compressed tab wakes with its memory intact", intact, f"{took:.2f} s to read all of it")
        self.r.add("without reloading", self.m.content("return window.loadId;") == self.load_ids["alpha"])
        self.r.add("its memory is back in RAM", self.swapped("alpha") < swapped / 2,
                   f"{swapped // MB} MB, now {self.swapped('alpha') // MB} MB swapped")  # fmt: skip
        self.r.add("and it is active", self.status()["byTitle"]["alpha"]["state"] == "active")
        self.select("delta")

    def unload_tab(self, title):
        return self.m.chrome("return AstraMemory.unloadTab(args[0]);", self.status()["byTitle"][title]["id"])

    def unload(self):
        self.set_pref("astra.memory.compress.idleSeconds", 3600)
        self.select("delta")
        self.r.add("a tab with typed text is not unloaded",
                   self.unload_tab("gamma") is False and self.tabs()["gamma"]["loaded"])  # fmt: skip
        self.r.add("the playing tab is not unloaded",
                   self.unload_tab("audio") is False and self.tabs()["audio"]["loaded"])  # fmt: skip
        self.r.add("the selected tab is not unloaded",
                   self.unload_tab("delta") is False and self.tabs()["delta"]["loaded"])  # fmt: skip

        pid, group = self.tabs()["beta"]["pid"], self.group("beta")
        self.r.add("an idle tab can be unloaded",
                   self.unload_tab("beta") is True and not self.tabs()["beta"]["loaded"])  # fmt: skip
        gone = wait_for(lambda: not Path(f"/proc/{pid}").exists(), 60)
        self.r.add("its process ends", gone, pid)
        if group:
            # Whatever is left goes with the next round of the timer.
            self.r.add("its cgroup is removed", wait_for(lambda: not group.exists(), ROUND, 2), group.name)
        self.r.add("getStatus() calls it unloaded", self.status()["byTitle"]["beta"]["state"] == "unloaded")

        self.set_pref("astra.memory.unload.idleSeconds", 5)
        done = wait_for(lambda: not self.tabs()["alpha"]["loaded"], ROUND, 2)
        self.r.add("old tabs are unloaded by themselves", done)
        # Give the same round time to do anything wrong.
        time.sleep(15)
        tabs = self.tabs()
        kept = {t: tabs[t]["loaded"] for t in ("gamma", "audio", "delta")}
        self.r.add("typed text, sound and the selected tab are spared", all(kept.values()), kept)
        self.set_pref("astra.memory.unload.idleSeconds", 7200)
        self.ram("after unloading two tabs")

        self.select("beta")
        back = wait_for(lambda: self.m.content("return window.loadId;"), 60)
        self.r.add("an unloaded tab loads again", back and back != self.load_ids["beta"])
        self.select("gamma")
        self.r.add("the typed text is still there",
                   self.typed_text() == [TYPED, TYPED]
                   and self.m.content("return window.loadId;") == self.load_ids["gamma"])  # fmt: skip

    def second_start(self):
        """A link opened from outside goes to the running browser."""
        if not self.b.display:
            self.r.note("not checked without --display: a second start hands its link over")
            return
        url = f"http://second.localhost:{self.port}/page?title=second&mb=1"
        start = time.monotonic()
        done = subprocess.run(
            [*self.b.command, url], env=self.b.env, timeout=60, check=False,
            stdin=subprocess.DEVNULL, capture_output=True,
        )  # fmt: skip
        took = time.monotonic() - start
        arrived = wait_for(lambda: "second" in self.tabs(), 30)
        self.r.add("a second start hands its link over", done.returncode == 0 and arrived,
                   f"status {done.returncode}, {took:.2f} s")  # fmt: skip

    def nothing_crashed(self):
        crashed = [t["title"] for t in self.tabs().values() if t["crashed"]]
        abnormal = self.m.chrome("return window.astraCheckCrashes;")
        self.r.add("no tab crashed", not crashed and not abnormal, crashed + abnormal or "")

    def quit(self):
        with contextlib.suppress(MarionetteError):
            self.m.send("Marionette:Quit", flags=["eAttemptQuit"])
        self.m.close()
        try:
            status = self.b.process.wait(90)
        except subprocess.TimeoutExpired:
            status = "still running after 90 s"
        self.r.add("the browser quits cleanly", status == 0, status)
        if self.b.scope:
            gone = wait_for(lambda: not self.b.scope.exists(), 20)
            left = [] if gone else [p.name for p in self.b.scope.iterdir() if p.is_dir()]
            self.r.add("no cgroup is left behind", gone, " ".join(left))
        bad = [
            line
            for line in self.b.log.read_text(errors="replace").splitlines()
            if re.search(r"MOZ_CRASH|Assertion failure|Segmentation|Sandbox: .*(violation|denied)|panicked at", line)
        ]
        self.r.add("nothing alarming in the output", not bad, "; ".join(bad[:5]))


def run(browser, results, shots):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        try:
            capabilities = browser.start()
        except (MarionetteError, OSError) as e:
            results.add("the browser starts", False, e)
            return
        results.add("the browser starts", True)
        c = Check(browser, results, server.server_port, shots)
        steps = [
            ("launch", lambda: c.launch(capabilities)),
            ("What's new after an update", c.whats_new_opens),
            ("What's new page", lambda: c.about_page("about:whatsnew-astra", "whatsnew", {
                "shows the releases": "document.querySelectorAll('#releases details').length",
                "shows NEW tags": "document.querySelectorAll('.new-tag').length",
                "opens the latest": "document.querySelector('#releases details').open",
            })),
            ("new tab page", c.new_tab_page),
            ("test pages", c.open_pages),
            ("own cgroups", c.own_cgroups),
            ("compress idle tabs", c.compress),
            ("Memory saver page", lambda: c.about_page("about:memory-saver", "memory-saver", {
                "lists the tabs": "document.querySelectorAll('#tabs li').length >= 6",
                "shows the memory in use": "/\\d/.test(document.getElementById('used').textContent)",
            })),
            ("wake a tab", c.wake),
            ("unload tabs", c.unload),
            ("second start", c.second_start),
            ("crashes", c.nothing_crashed),
            ("quit", c.quit),
        ]  # fmt: skip
        for name, step in steps:
            if browser.process.poll() is not None and name != "quit":
                results.add(name, False, f"the browser is gone, status {browser.process.returncode}")
                continue
            with results.section(name):
                step()
    finally:
        browser.cleanup()
        server.shutdown()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("browser", type=Path)
    ap.add_argument("--screenshots", type=Path, default=Path("screenshots"))
    ap.add_argument("--json", type=Path, help="also write the results to this file")
    ap.add_argument("--launcher", type=Path, default=PROJECT / "packaging/astra-browser")
    ap.add_argument("--display", help="name of a Wayland display to use instead of running headless")
    ap.add_argument("--keep", action="store_true", help="keep the profile and the browser's output")
    a = ap.parse_args()
    binary = a.browser.resolve()
    if not os.access(binary, os.X_OK) or binary.is_dir():
        ap.error(f"{binary} is not a program")
    a.screenshots.mkdir(parents=True, exist_ok=True)

    work = Path(tempfile.mkdtemp(prefix="astra-check-"))
    results = Results()
    browser = Browser(binary, work, a.launcher.resolve(), a.display)
    try:
        run(browser, results, a.screenshots.resolve())
    finally:
        if a.json:
            a.json.write_text(json.dumps(results.rows, indent=2) + "\n")
        if a.keep or results.failed:
            print(f"\nProfile and output kept in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    passed = sum(r["ok"] is True for r in results.rows)
    print(f"\n{passed} passed, {len(results.failed)} failed")
    for name in results.failed:
        print(f"  {name}")
    return 1 if results.failed else 0


if __name__ == "__main__":
    sys.exit(main())
