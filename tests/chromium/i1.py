"""The search engine menu of the start page: real icons, and searching still works."""
import os,subprocess
from pathlib import Path
H=Path.home()/"astra-base"; T=H/"lib6"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(6); run=b.d/"xdg"; run.mkdir(mode=0o700); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
b.env["WAYLAND_DISPLAY"]=os.environ["XDG_RUNTIME_DIR"]+"/"+b.env["WAYLAND_DISPLAY"]; b.env["XDG_RUNTIME_DIR"]=str(run); b.env["DBUS_SESSION_BUS_ADDRESS"]=f"unix:path={b.d}/run/bus"
try:
    b.env["ASTRA_LIB"]="/usr/lib/astra-browser"; LAUNCHER="/usr/bin/astra-browser"; b.start("about:blank"); time.sleep(10); b.quit(); time.sleep(1)
    b.env["ASTRA_LIB"]=str(T); LAUNCHER=str(H/"t23/usr/bin/astra-browser"); b.start("about:blank"); w=b.find("whatsnew",20); time.sleep(2); ok("updated from the installed version","2.3.1" in str(b.js(w,"document.body.innerText")) if w else False); b.shot("i0")
    n=b.new("chrome://newtab/"); time.sleep(3); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{n['id']}"); b.js(n,"document.getElementById('engine').click()"); time.sleep(1)
    r=b.js(n,"[...document.querySelectorAll('img.badge')].map(i=>[i.getAttribute('src'),i.complete&&i.naturalWidth>0])"); ok("all icons load",len(r)==10 and all(x[1] for x in r),r)
    b.act("key:escape"); b.js(n,"document.getElementById('engines').hidden&&document.getElementById('engine').click()"); time.sleep(.5); b.shot("i1")
    b.js(n,"document.querySelectorAll('#engines button')[2].click()"); time.sleep(1); ok("choice shown in the box","duckduckgo" in b.js(n,"document.querySelector('#engine img').src")); b.js(n,"query.value='hello';document.getElementById('go').click()"); t=b.find("duckduckgo.com",10); ok("searches there",t and "q=hello" in t["url"],t and t["url"])
finally: b.end(); subprocess.run(["rm","-rf",str(T)])
