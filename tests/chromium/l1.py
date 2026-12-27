"""Low memory mode: the switch, the next start, and back. Tab sleeping is on."""
import re
H=Path=None
from pathlib import Path
H=Path.home()/"astra-base"; import subprocess; T=H/"lib8"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(5); LAUNCHER=str(H/"t23/usr/bin/astra-browser"); b.env["ASTRA_LIB"]=str(T)
ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True); F=b.d/"profile/astra-low-memory"
def flag():
    for p in filter(str.isdigit,os.listdir("/proc")):
        try: c=open(f"/proc/{p}/cmdline").read()
        except OSError: continue
        if str(b.d)+"/profile" in c and "--type=" not in c and c.startswith(str(T)+"/astra-browser"): return "--enable-low-end-device-mode" in c
def panel(click=False):
    p=b.new("chrome://newtab"); time.sleep(2)
    q=next((t for t in b.targets() if t["id"]==p["id"]),p); b.js(q,"document.getElementById('customize').click()"); time.sleep(1.2)
    if click: b.js(q,"document.getElementById('lowMemory').click()"); time.sleep(1.2)
    return q,b.js(q,"[lowMemory.checked,lowMemory.disabled,lowMemoryNote.textContent].join('|')")
try:
    b.start("about:blank"); time.sleep(8)
    ok("starts without low memory mode",flag() is False)
    s=b.new("chrome://settings/performance"); time.sleep(3)
    r=b.js(s,"new Promise(r=>chrome.settingsPrivate.getPref('performance_tuning.high_efficiency_mode.state',p=>r(p&&p.value)))"); ok("tab sleeping on",r==2,r)
    q,t=panel(); ok("switch is there, off",t.startswith("false|false|Uses"),t)
    q,t=panel(True); ok("turned on, says to reopen",t.startswith("true|false|Close Reefora") and F.exists(),t); b.shot("l1")
    b.quit(); time.sleep(1); b.start("https://www.youtube.com/watch?v=aqz-KE-bpKQ"); time.sleep(6)
    ok("next start is in low memory mode",flag() is True); q,t=panel(); ok("switch on and active",t.startswith("true|false|Uses"),t); b.js(q,"location.href='about:blank'")
    i=b.new("https://example.com/"); time.sleep(2); b.js(i,"document.body.insertAdjacentHTML('beforeend','<iframe src=\"https://www.wikipedia.org/\"></iframe>')"); time.sleep(3)
    ok("websites still kept apart in own processes",any(x["type"]=="iframe" and "wikipedia" in x["url"] for x in b.targets()))
    y=b.find("youtube.com/watch"); b.js(y,"document.querySelector('video').muted=true;document.querySelector('video').play()"); time.sleep(4); v=b.js(y,"document.querySelector('video').currentTime"); ok("video plays",isinstance(v,(int,float)) and v>1,v)
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{y['id']}"); time.sleep(2); b.shot("l2")
    q,t=panel(True); ok("turned off again",t.startswith("false|false|Close Reefora") and not F.exists(),t)
    b.quit(); time.sleep(1); b.start("about:blank"); time.sleep(3); ok("back to normal",flag() is False)
finally: b.end()
