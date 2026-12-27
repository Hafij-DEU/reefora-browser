#!/usr/bin/env python3
"""Private headless GNOME Shell for testing Astra Lite. Nothing appears on the real desktop.

  session.py DIR start [WxH]       bus + gnome-shell --headless, both private to DIR
  session.py DIR run [VAR=x ...] -- CMD...   run CMD inside it (foreground)
  session.py DIR shot FILE.png     screenshot of the virtual monitor
  session.py DIR do ACTION...      input, in order, in one connection:
         click:X,Y  rclick:X,Y  move:X,Y  scroll:N  key:ctrl+t  text:hello  sleep:0.5  shot:FILE
  session.py DIR action NAME       activate an app action of Astra Lite, such as debug-report
  session.py DIR call METHOD ...   gdbus call on the private session bus
  session.py DIR stop              stop only what start launched

DIR must be a short path (unix sockets are limited to 107 characters).
"""
import os, signal, subprocess, sys, time

BUS_CONF = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><keep_umask/><listen>unix:path=%s</listen>
<policy context="default"><allow send_destination="*" eavesdrop="true"/>
<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>
"""
DISPLAY = "astra-test"


def env(d):
    e = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": f"{d}/home",
        "USER": os.environ.get("USER", "user"),
        "LANG": "C.UTF-8",
        "XDG_RUNTIME_DIR": f"{d}/run",
        "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={d}/run/bus",
        # The system bus is replaced too, so the test shell cannot touch logind.
        "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={d}/run/bus",
        "GSETTINGS_BACKEND": "memory",
    }
    return e


def start(d, size):
    for sub in ("home", "run", "logs"):
        os.makedirs(f"{d}/{sub}", exist_ok=True)
    os.chmod(f"{d}/run", 0o700)
    link = f"{d}/run/systemd"
    if not os.path.islink(link):
        # Lets systemd-run --user reach the user manager from the private runtime dir.
        os.symlink(f"/run/user/{os.getuid()}/systemd", link)
    with open(f"{d}/size", "w") as f:
        f.write(size)
    with open(f"{d}/bus.conf", "w") as f:
        f.write(BUS_CONF % f"{d}/run/bus")
    spawn(d, "bus", ["dbus-daemon", f"--config-file={d}/bus.conf", "--nofork"])
    wait_for(f"{d}/run/bus")
    spawn(d, "shell", ["gnome-shell", "--headless", "--no-x11", f"--wayland-display={DISPLAY}",
                       "--virtual-monitor", size])
    wait_for(f"{d}/run/{DISPLAY}")
    time.sleep(4)


def spawn(d, name, cmd):
    log = open(f"{d}/logs/{name}.log", "w")
    p = subprocess.Popen(cmd, env=env(d), stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    with open(f"{d}/{name}.pid", "w") as f:
        f.write(str(p.pid))


def wait_for(path, timeout=30):
    end = time.time() + timeout
    while not os.path.exists(path):
        if time.time() > end:
            sys.exit(f"timed out waiting for {path}")
        time.sleep(0.1)


def stop(d):
    for name, expect in (("shell", "gnome-shell"), ("bus", "dbus-daemon")):
        try:
            pid = int(open(f"{d}/{name}.pid").read())
            if expect in open(f"/proc/{pid}/cmdline").read():
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
    time.sleep(1)
    for p in (f"{d}/run/bus", f"{d}/run/{DISPLAY}", f"{d}/run/{DISPLAY}.lock"):
        try:
            os.unlink(p)
        except OSError:
            pass


def bus(d):
    from gi.repository import Gio
    return Gio.DBusConnection.new_for_address_sync(
        f"unix:path={d}/run/bus",
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)


def call(c, name, path, iface, method, args=None):
    from gi.repository import Gio
    return c.call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NONE, 30000, None)


def shot(c, path):
    from gi.repository import GLib
    # The shell only serves screenshots to a few well-known names; on this private bus we take one.
    call(c, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
         GLib.Variant("(su)", ("org.gnome.SettingsDaemon.MediaKeys", 4)))
    r = call(c, "org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot",
             "Screenshot", GLib.Variant("(bbs)", (True, False, os.path.abspath(path))))
    print(r.unpack())


KEYS = {"ctrl": 0xffe3, "shift": 0xffe1, "alt": 0xffe9, "super": 0xffeb, "enter": 0xff0d, "return": 0xff0d,
        "escape": 0xff1b, "esc": 0xff1b, "tab": 0xff09, "backspace": 0xff08, "delete": 0xffff, "space": 0x20,
        "up": 0xff52, "down": 0xff54, "left": 0xff51, "right": 0xff53, "home": 0xff50, "end": 0xff57,
        "pageup": 0xff55, "pagedown": 0xff56, "plus": 0x2b, "minus": 0x2d, "comma": 0x2c}
KEYS.update({f"f{i}": 0xffbd + i for i in range(1, 13)})


def act(d, actions):
    from gi.repository import GLib
    c = bus(d)
    height = float(open(f"{d}/size").read().split("x")[1])
    rd = "org.gnome.Mutter.RemoteDesktop"
    sess = call(c, rd, "/org/gnome/Mutter/RemoteDesktop", rd, "CreateSession").unpack()[0]
    s = lambda m, sig, *a: call(c, rd, sess, rd + ".Session", m, GLib.Variant(sig, a) if sig else None)
    s("Start", None)
    # Without windows the shell shows its overview, which would swallow the input.
    prop = lambda m, sig, *a: call(c, "org.gnome.Shell", "/org/gnome/Shell",
                                   "org.freedesktop.DBus.Properties", m, GLib.Variant(sig, a))
    for _ in range(10):
        if not prop("Get", "(ss)", "org.gnome.Shell", "OverviewActive").unpack()[0]:
            break
        prop("Set", "(ssv)", "org.gnome.Shell", "OverviewActive", GLib.Variant("b", False))
        time.sleep(0.6)
    # Apps need a moment to notice the new keyboard and pointer.
    time.sleep(0.8)

    def key(sym, down):
        s("NotifyKeyboardKeysym", "(ub)", sym, down)
        time.sleep(0.01)

    def move(xy):
        x, y = xy.split(",")
        # Absolute motion would need PipeWire: go to a corner, then move relative to it. Not the top
        # left one, that opens the overview.
        s("NotifyPointerMotionRelative", "(dd)", -9000.0, 9000.0)
        s("NotifyPointerMotionRelative", "(dd)", float(x), float(y) - height + 1)
        # Pages need time to notice what is under the pointer, or they ignore the click.
        time.sleep(0.4)

    for a in actions:
        kind, _, arg = a.partition(":")
        if kind == "sleep":
            time.sleep(float(arg))
        elif kind == "shot":
            shot(c, arg)
        elif kind == "text":
            for ch in arg:
                sym = ord(ch) if ord(ch) < 0x100 else 0x01000000 + ord(ch)
                key(sym, True)
                key(sym, False)
        elif kind == "key":
            syms = [KEYS.get(k.lower(), ord(k) if len(k) == 1 else 0) for k in arg.split("+")]
            for k in syms:
                key(k, True)
            for k in reversed(syms):
                key(k, False)
        elif kind == "move":
            move(arg)
        elif kind in ("click", "rclick", "mclick"):
            move(arg)
            b = {"click": 0x110, "rclick": 0x111, "mclick": 0x112}[kind]
            s("NotifyPointerButton", "(ib)", b, True)
            time.sleep(0.05)
            s("NotifyPointerButton", "(ib)", b, False)
        elif kind == "scroll":
            n = int(arg)
            for _ in range(abs(n)):
                s("NotifyPointerAxisDiscrete", "(ui)", 0, 1 if n > 0 else -1)
                time.sleep(0.03)
        else:
            sys.exit(f"unknown action {a}")
    s("Stop", None)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    d, cmd, rest = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3:]
    if cmd == "start":
        start(d, rest[0] if rest else "1280x800")
    elif cmd == "stop":
        stop(d)
    elif cmd == "run":
        i = rest.index("--")
        e = env(d)
        e["WAYLAND_DISPLAY"] = DISPLAY
        e["GDK_BACKEND"] = "wayland"
        e.update(v.split("=", 1) for v in rest[:i])
        os.execvpe(rest[i + 1], rest[i + 1:], e)
    elif cmd == "shot":
        shot(bus(d), rest[0])
    elif cmd == "do":
        act(d, rest)
    elif cmd == "action":
        from gi.repository import GLib
        call(bus(d), "io.github.astrabrowser.AstraLite", "/io/github/astrabrowser/AstraLite",
             "org.gtk.Actions", "Activate", GLib.Variant("(sava{sv})", (rest[0], [], {})))
    elif cmd == "call":
        os.execvpe("gdbus", ["gdbus", "call", "--session"] + rest, env(d))
    else:
        sys.exit(__doc__)


main()
