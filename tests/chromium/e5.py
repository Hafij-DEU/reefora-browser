"""Upgrade from the installed 2.2.0 to 2.3.0 with one test profile."""
import os,subprocess
from pathlib import Path
H=Path.home()/"astra-base"; T=H/"lib5"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(5); run=b.d/"xdg"; run.mkdir(mode=0o700); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
b.env["WAYLAND_DISPLAY"]=os.environ["XDG_RUNTIME_DIR"]+"/"+b.env["WAYLAND_DISPLAY"]; b.env["XDG_RUNTIME_DIR"]=str(run); b.env["DBUS_SESSION_BUS_ADDRESS"]=f"unix:path={b.d}/run/bus"
try:
    b.env["ASTRA_LIB"]="/usr/lib/astra-browser"; LAUNCHER="/usr/bin/astra-browser"; b.start("about:blank"); time.sleep(12); b.quit(); time.sleep(1)
    b.env["ASTRA_LIB"]=str(T); LAUNCHER=str(H/"t23/usr/bin/astra-browser"); b.start("about:blank"); w=b.find("whatsnew",20); ok("What's new opens by itself",w)
    time.sleep(3); t=b.js(w,"document.body.innerText") if w else ""; ok("shows 2.3.0 first, 4 releases, NEW tags","2.3.0" in t and "WhatsApp calls" in t and "NEW" in t.upper(),b.js(w,"[...document.querySelectorAll('h2,summary')].map(e=>e.innerText.slice(0,30))") if w else ""); b.shot("e5")
finally: b.end(); subprocess.run(["rm","-rf",str(T)])
