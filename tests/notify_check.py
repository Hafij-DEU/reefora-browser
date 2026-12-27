#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Checks astra-notify with the real push service and a pretended desktop.

usage: dbus-run-session -- notify_check.py ASTRA_NOTIFY
Only made-up data is sent. Needs python3-gi, python3-cryptography and network.
"""
import base64, json, os, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

import gi
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from gi.repository import Gio, GLib

program = os.path.abspath(sys.argv[1])
tmp = Path(tempfile.mkdtemp(prefix="astra-notify-"))
(tmp / "run").mkdir(mode=0o700)
opened = tmp / "opened"
browser = tmp / "browser"
browser.write_text(f'#!/bin/sh\necho "$1" >>"{opened}"\n')
browser.chmod(0o755)
env = dict(os.environ, HOME=str(tmp), XDG_CONFIG_HOME=str(tmp / "config"), XDG_DATA_HOME=str(tmp / "data"),
           XDG_RUNTIME_DIR=str(tmp / "run"), ASTRA_BROWSER_COMMAND=str(browser))

SPEC = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal></interface></node>"""
seen, closed = [], []

def call(_bus, _who, _path, _iface, method, args, reply):
    if method == "Notify":
        seen.append(args.unpack())
        reply.return_value(GLib.Variant("(u)", (args.unpack()[1] or len(seen),)))
    else:
        closed.append(args.unpack()[0])
        reply.return_value(None)

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.register_object("/org/freedesktop/Notifications", Gio.DBusNodeInfo.new_for_xml(SPEC).interfaces[0], call, None, None)
Gio.bus_own_name_on_connection(bus, "org.freedesktop.Notifications", 0, None, None)

def until(what, seconds=20):
    end = time.time() + seconds
    while not what() and time.time() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.01)
    return bool(what())

def ask(request):
    data = json.dumps(request).encode()
    out = subprocess.run([program, "chrome-extension://test/"], input=struct.pack("=I", len(data)) + data,
                         stdout=subprocess.PIPE, env=env, timeout=40).stdout
    assert struct.unpack("=I", out[:4])[0] == len(out) - 4
    return json.loads(out[4:])

unb = lambda t: base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))

def push(site, data):
    headers = {"TTL": "60"}
    body = b""
    if data is not None:
        ua, auth, salt = unb(site["p256dh"]), unb(site["auth"]), os.urandom(16)
        mine = ec.generate_private_key(ec.SECP256R1())
        pub = mine.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        shared = mine.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua))
        kdf = lambda n, s, i, k: HKDF(hashes.SHA256(), n, s, i).derive(k)
        ikm = kdf(32, auth, b"WebPush: info\0" + ua + pub, shared)
        key, nonce = kdf(16, salt, b"Content-Encoding: aes128gcm\0", ikm), kdf(12, salt, b"Content-Encoding: nonce\0", ikm)
        body = salt + struct.pack(">IB", 4096, 65) + pub + AESGCM(key).encrypt(nonce, json.dumps(data).encode() + b"\2", None)
        headers["Content-Encoding"] = "aes128gcm"
    return urllib.request.urlopen(urllib.request.Request(site["endpoint"], body, headers, method="POST"), timeout=20).status

bad = 0
def check(name, ok):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, flush=True)

state = tmp / "config/astra-notify/state.json"
auto = tmp / "config/autostart/astra-notify.desktop"
try:
    r = ask({"cmd": "subscribe", "url": "https://chat.example/app", "name": "Example Chat", "key": ""})
    check("a website gets an address", r.get("ok") and r["site"]["endpoint"].startswith("https://"))
    site = r["site"]
    check("the browser never sees the private key", "secret" not in json.dumps(r))
    check("state is private", state.stat().st_mode & 0o777 == 0o600)
    check("starts at login", auto.exists())
    check("asking again gives the same address",
          ask({"cmd": "subscribe", "url": "https://chat.example/", "name": "x", "key": ""})["site"]["endpoint"] == site["endpoint"])
    push(site, {"title": "Ada", "body": "Hi <b>"})
    check("a message is shown", until(lambda: seen) and seen[0][3] == "Ada" and seen[0][4] == "Hi &lt;b&gt;")
    push(site, None)
    check("an empty push names the website", until(lambda: len(seen) > 1) and seen[1][3] == "Example Chat")
    push(site, {"nt": "voip_call_offer_1on1", "call_id": "7", "from_username": "Ada", "video_call": "0"})
    check("a call is shown and stays", until(lambda: len(seen) > 2) and seen[2][3] == "Ada is calling"
          and seen[2][6]["urgency"] == 2 and seen[2][7] == 0 and "Answer" in seen[2][5])
    bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked", GLib.Variant("(us)", (3, "default")))
    check("a click opens the website", until(opened.exists) and until(opened.read_text) and opened.read_text() == "--app=https://chat.example/app\n")
    push(site, {"nt": "call_terminate", "call_id": "7"})
    check("an ended call goes away", until(lambda: closed) and closed == [3])
    lock = tmp / "config/astra-browser/SingletonLock"
    lock.parent.mkdir()
    lock.symlink_to(f"host-{os.getpid()}")
    ask({"cmd": "open", "origins": ["https://chat.example"]})
    push(site, {"title": "no"})
    check("quiet while the website is open", not until(lambda: len(seen) > 3, 3))
    lock.unlink()
    push(site, {"title": "yes"})
    check("and not after the browser is closed", until(lambda: len(seen) > 3) and seen[3][3] == "yes")
    pid = subprocess.run(["pgrep", "-f", f"^{program} daemon"], capture_output=True, text=True).stdout.split()
    info = {p: Path(f"/proc/{p}/smaps_rollup").read_text() for p in pid if str(tmp) in Path(f"/proc/{p}/environ").read_text()}
    for p, t in info.items():
        mb = {l.split(":")[0]: int(l.split()[1]) / 1024 for l in t.splitlines()[1:]}
        print(f"memory: {mb['Pss']:.1f} MB, of which private {mb['Private_Dirty']:.1f} MB")
        check("uses less than 15 MB", mb["Pss"] < 15)
    os.kill(int(next(iter(info))), 15)
    time.sleep(0.5)
    push(site, {"title": "stored"})
    n = len(seen)
    d = subprocess.Popen([program, "daemon"], env=env)
    check("after a restart it gets what it missed", until(lambda: len(seen) > n) and seen[-1][3] == "stored")
    ask({"cmd": "unsubscribe", "origin": "https://chat.example"})
    check("no website left: nothing starts at login", not auto.exists())
    r = ask({"cmd": "app-add", "url": "https://chat.example/", "name": "Chat"})
    check("a website becomes an app", r["ok"] and r["apps"] == ["https://chat.example/"])
    f = list((tmp / "data/applications").iterdir())
    check("its launcher entry is valid", len(f) == 1 and subprocess.run(["desktop-file-validate", f[0]]).returncode == 0)
    check("and can be removed", ask({"cmd": "app-remove", "url": "https://chat.example/"})["apps"] == [])
    d.wait(40)
    check("it ends when no website is left", d.returncode == 0)
finally:
    for p in subprocess.run(["pgrep", "-f", f"^{program} daemon"], capture_output=True, text=True).stdout.split():
        try:
            if str(tmp) in Path(f"/proc/{p}/environ").read_text(): os.kill(int(p), 15)
        except OSError: pass
sys.exit(bad > 0)
