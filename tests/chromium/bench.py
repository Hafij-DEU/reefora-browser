"""bench.py speed|ram N KIND[,KIND...]  - compares Chromium browsers. N: display digit.
KIND: helium, ungoogled, brave, or a path to a program. Throwaway profiles only.
RECLAIM=0.7 also moves that share of the memory to zram and measures again."""
import sys, os, time, json, types, shutil, subprocess, urllib.request
from pathlib import Path
sys.dont_write_bytecode = True
P = Path("/mnt/BA8EBF6B8EBF1EB7/software by me/app generated folder/Released apps/browser")
c = types.ModuleType("c"); c.__file__ = str(P / "scripts/compare-four.py")
exec((P / "scripts/compare-four.py").read_text().rstrip().removesuffix("main()"), c.__dict__)
mode, n, kinds = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
c.session.DISPLAY = "wayland-9" + n
HERE = Path(__file__).resolve().parent
OUT = HERE / "results"; OUT.mkdir(exist_ok=True)
BIN = {"helium": HERE / "helium/helium", "ungoogled": HERE / "ungoogled/chrome"}
port = 9330 + int(n)

def tabs():
    try: return json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3))
    except OSError: return []

def total(first, scope):
    """Chromium moves to a scope of its own; what it used before stays in the first."""
    g = Path("/sys/fs/cgroup" + Path(f"/proc/{first.pid}/cgroup").read_text().strip().removeprefix("0::"))
    parts = [c.measure(x) for x in {scope, g} if x.exists()]
    return {k: sum(p[k] for p in parts) for k in parts[0]} | {"groups": len(parts)}

def run(kind, tag):
    d = Path("/tmp/bn" + n); shutil.rmtree(d, ignore_errors=True); (d / "home").mkdir(parents=True)
    scope = extra = None; unit = f"astra-bench-{n}-{int(time.time())}.scope"
    env = dict(os.environ, WAYLAND_DISPLAY=c.session.DISPLAY); env.pop("DISPLAY", None)
    flags = ["--ozone-platform=wayland", "--no-first-run", "--no-default-browser-check", "--password-store=basic"]
    try:
        c.start_desktop(d)
        if kind == "brave":
            extra = Path.home() / "snap/brave/common/astra-compare-tmp"; extra.mkdir()
            cmd, prefix = ["snap", "run", "brave", f"--user-data-dir={extra}", *flags], "snap.brave."
        else:
            cmd, prefix = [str(BIN.get(kind, kind)), f"--user-data-dir={d}/profile", *flags], unit
        log = (d / "b.log").open("wb")
        def op(url, first=False):
            pre = ["systemd-run", "--user", "--scope", "--quiet", "--unit", unit] if first and kind != "brave" else []
            dbg = [f"--remote-debugging-port={port}"] if first and mode == "speed" else []
            return subprocess.Popen([*pre, *cmd, *dbg, url], env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        first = op(c.SPEED if mode == "speed" else c.PAGES[0], True)
        for _ in range(100):
            g = Path("/sys/fs/cgroup" + Path(f"/proc/{first.pid}/cgroup").read_text().strip().removeprefix("0::"))
            if g.name.startswith(prefix): scope = g; break
            time.sleep(0.1)
        else: raise SystemExit(f"{kind}: no scope")
        if h := os.environ.get("HELPER"): subprocess.Popen([h, str(first.pid)])  # Ends with the browser.
        time.sleep(5); c.session.act(d, ["key:super+up"]); time.sleep(3)
        if mode == "speed":
            if kind != "brave":  # The setup page came to the front.
                x = next(x for x in tabs() if "Speedometer" in x["url"])
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/activate/{x['id']}")
            t = time.time()
            while time.time() - t < 110 and not any("#summary" in x.get("url", "") for x in tabs()): time.sleep(2)
            print(kind, "finished after", round(time.time() - t), "s", flush=True); time.sleep(2)
        else:
            for u in c.PAGES[1:]: op(u); time.sleep(8)
            time.sleep(20); print(kind, "loaded", total(first, scope), flush=True)
            if w := float(os.environ.get("WAIT", 0)): time.sleep(w); print(kind, f"{w:.0f} s later", total(first, scope), flush=True)
            if r := float(os.environ.get("RECLAIM", 0)):
                for _ in range(int(c.measure(scope)["anon"] * r) // 32):
                    try: (scope / "memory.reclaim").write_text("32M swappiness=200")
                    except OSError: break
                time.sleep(40); print(kind, "compressed", total(first, scope), flush=True)
        c.session.shot(c.session.bus(d), str(OUT / f"{mode}-{kind.split('/')[-1]}-{tag}.png"))
    finally:
        if scope and kind != "brave" and first.poll() is None: first.terminate(); time.sleep(3)
        if scope: subprocess.run(["systemctl", "--user", "stop", scope.name], stderr=subprocess.DEVNULL); time.sleep(2)
        c.stop_desktop(d)
        if extra: shutil.rmtree(extra, ignore_errors=True)
for i in range(int(os.environ.get("ROUNDS", 1))):
    for k in kinds: run(k, i + 1)
