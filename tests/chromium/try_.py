"""Starts Astra on an invisible desktop with a debugging port, for checks."""
import sys, os, time, json, types, shutil, subprocess, urllib.request
from pathlib import Path
sys.dont_write_bytecode = True
P = Path("/mnt/BA8EBF6B8EBF1EB7/software by me/app generated folder/Released apps/browser")
c = types.ModuleType("c"); c.__file__ = str(P / "scripts/compare-four.py")
exec((P / "scripts/compare-four.py").read_text().rstrip().removesuffix("main()"), c.__dict__)
LIB = Path(os.environ.get("ASTRA_LIB", Path.home() / "astra-base/app"))
LAUNCHER = os.environ.get("ASTRA_LAUNCHER", str(P / "packaging/astra-browser"))

class WS:
    def __init__(self, url):
        import socket
        host, path = url[5:].split("/", 1); h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), 12)
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.f = self.s.makefile("rb")
        while self.f.readline().strip(): pass
    def send(self, t):
        b = t.encode(); n = len(b)
        l = bytes([128 | n]) if n < 126 else b"\xfe" + n.to_bytes(2, "big") if n < 65536 else b"\xff" + n.to_bytes(8, "big")
        self.s.sendall(b"\x81" + l + b"\0\0\0\0" + b)
    def recv(self):
        out = b""
        while True:
            a, n = self.f.read(2); n &= 127
            if n == 126: n = int.from_bytes(self.f.read(2), "big")
            elif n == 127: n = int.from_bytes(self.f.read(8), "big")
            out += self.f.read(n)
            if a & 128: return out.decode()
    def close(self): self.s.close()

class Browser:
    def __init__(self, n, keep=False):
        self.n, self.port, self.d = n, 9400 + n, Path.home()/f"astra-base/prof/at{n}"
        c.session.DISPLAY = f"wayland-8{n}"
        if not keep: shutil.rmtree(self.d, ignore_errors=True)
        (self.d / "home").mkdir(parents=True, exist_ok=True)
        c.start_desktop(self.d)
        self.env = dict(os.environ, WAYLAND_DISPLAY=c.session.DISPLAY, ASTRA_LIB=str(LIB), ASTRA_PROFILE=str(self.d / "profile"),
                        XDG_DATA_HOME=str(self.d / "data"), HOME=str(self.d / "home"), XDG_CONFIG_HOME=str(self.d / "config"),
                        ASTRA_BROWSER_COMMAND="/bin/true")
        self.env.pop("DISPLAY", None)
        self.log = (self.d / "b.log").open("ab")
    def start(self, *args):
        self.p = subprocess.Popen(["sh", LAUNCHER, "--ozone-platform=wayland", "--password-store=basic",
            f"--remote-debugging-port={self.port}", "--remote-allow-origins=*", *args], env=self.env, stdout=self.log, stderr=self.log, stdin=subprocess.DEVNULL)
        for _ in range(100):
            if self.targets(): break
            time.sleep(0.1)
        return self
    def targets(self):
        try: return json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json", timeout=3))
        except OSError: return []
    def find(self, part, seconds=10):
        for _ in range(int(seconds * 5)):
            for t in self.targets():
                if part in t.get("url", ""): return t
            time.sleep(0.2)
    def new(self, url):
        return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?{url}", method="PUT")))
    def js(self, target, code, method="Runtime.evaluate", **more):
        w = WS(target["webSocketDebuggerUrl"])
        params = dict(expression=code, awaitPromise=True, returnByValue=True, userGesture=True) if method == "Runtime.evaluate" else more
        w.send(json.dumps({"id": 1, "method": method, "params": params}))
        while True:
            r = json.loads(w.recv())
            if r.get("id") == 1: break
        w.close(); r = r.get("result", r)
        if "exceptionDetails" in r: return {"ERROR": r["exceptionDetails"].get("exception", {}).get("description")}
        return r.get("result", {}).get("value", r) if method == "Runtime.evaluate" else r
    def shot(self, name):
        out = str(Path.home() / f"astra-base/results/{name}.png"); c.session.shot(c.session.bus(self.d), out); return out
    def act(self, *a): c.session.act(self.d, list(a))
    def quit(self):
        self.p.terminate()
        try: self.p.wait(15)
        except subprocess.TimeoutExpired: self.p.kill()
    def end(self):
        self.quit(); c.stop_desktop(self.d)
