"""The hidden WhatsApp, end to end, with a pretended sign-in. arg: number, part."""
import sys,os; sys.dont_write_bytecode=True
N=int(sys.argv[1]); PART=sys.argv[2]
from pathlib import Path
T=Path.home()/f"astra-base/lib{N}"; SRC=Path.home()/"astra-base/t23/usr/lib/astra-browser"
os.environ["ASTRA_LIB"]=str(T); os.environ["ASTRA_LAUNCHER"]=str(Path.home()/"astra-base/t23/usr/bin/astra-browser")
import subprocess
subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(SRC),str(T)],check=True)
j=T/"extensions/external_extensions.json"; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
j=T/"native-messaging.json"; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
(T/"astra-browser").rename(T/"astra-real")
(T/"astra-browser").write_text(f'''#!/bin/sh
echo "$(date +%T) $$ $*" >>/tmp/at{N}/starts
case "$*" in *headless*) exec 2>>/tmp/at{N}/hidden.log;; esac
case "$*" in *astra-notify/whatsapp*) set -- --remote-debugging-port={9500+N} "--remote-allow-origins=*" "$@";; esac
exec {T}/astra-real "$@"
'''); (T/"astra-browser").chmod(0o755)
exec(open("try_.py").read()); b=Browser(N); b.p=subprocess.Popen(["true"]); run=b.d/"xdg"; run.mkdir(mode=0o700)
b.env["WAYLAND_DISPLAY"]=os.environ["XDG_RUNTIME_DIR"]+"/"+b.env["WAYLAND_DISPLAY"]; b.env["XDG_RUNTIME_DIR"]=str(run); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
R=types.SimpleNamespace(port=9500+N); rt=lambda: Browser.targets(R)
def rp(sec=20,part="web.whatsapp.com"):
    for _ in range(sec*4):
        for t in rt():
            if t["type"]=="page" and part in t["url"]: return t
        time.sleep(.25)
def procs(word):
    r=[]
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if word in (p/"cmdline").read_bytes().replace(b"\0",b" ") and str(b.d).encode() in (p/"environ").read_bytes(): r.append(int(p.name))
        except OSError: pass
    return r
def cmds(word):
    r=[]
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if word in (p/"cmdline").read_bytes().replace(b"\0",b" "): r.append(int(p.name))
        except OSError: pass
    return r
mains=lambda: [p for p in cmds(f"user-data-dir=/tmp/at{N}/config/astra-notify/whatsapp --load-ext".encode()) if b"--type=" not in Path(f"/proc/{p}/cmdline").read_bytes()]
hidden=lambda: [p for p in mains() if b"ozone-platform=headless" in Path(f"/proc/{p}/cmdline").read_bytes()]
def wait(f,s=15):
    for _ in range(s*4):
        v=f()
        if v: return v
        time.sleep(.25)
    return f()
state=lambda: json.loads((b.d/"config/astra-notify/state.json").read_text()).get("ring")
SIDE="const e=document.createElement('div');e.id='side';document.documentElement.append(e);1"
shown=lambda: (b.d/"fake").read_text()
A="chrome-extension://iplihfgjokgfigjalagdboabmgjhbbfj/"
def native():
    src=next(x for x in (Path.home()/"astra-base/t23").rglob("io.github.astrabrowser.notify.json")); o=b.d/"profile/NativeMessagingHosts"; o.mkdir(parents=True,exist_ok=True)
    (o/src.name).write_text(src.read_text().replace("/usr/lib/astra-browser",str(T)))
def login():
    for _ in range(40):
        t=rp(1)
        if t and b.js(t,"location.pathname.startsWith('/login')||!!document.querySelector('canvas')") is True: break
        time.sleep(.5)
    time.sleep(2); return rp()
def page():
    time.sleep(8)
    for t in b.targets():
        if t["type"]=="page" and "setup" in t["url"]: urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{t[chr(105)+chr(100)]}")
    n=b.new("chrome://newtab/"); time.sleep(1.5); b.js(n,"document.getElementById('notifications').click()"); time.sleep(1.5); r=b.find("notifications.html",5); print([t["url"][:80] for t in b.targets()]) if not r else 0; return r
try:
    bus=f"unix:path={b.d}/run/bus"; (b.d/"open.sh").write_text(f'#!/bin/sh\necho "$@" >>{b.d}/opened\n'); (b.d/"open.sh").chmod(0o755)
    b.env["ASTRA_BROWSER_COMMAND"]=str(b.d/"open.sh"); b.env["DBUS_SESSION_BUS_ADDRESS"]=bus
    fake=subprocess.Popen(["python3","fake_notify.py",bus],stdout=open(b.d/"fake","w"))
    if PART=="link":
        b.start("about:blank"); m=page(); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{m['id']}")
        txt=lambda q: str(b.js(m,f"document.querySelector('{q}').innerText"))
        ok("switch offered","Turn on" in txt("#calls-turn")); time.sleep(.5); b.shot("r1")
        b.js(m,"document.querySelector('#calls-turn button').click()"); w=rp(); ok("sign-in window opens",w and mains() and not hidden()); time.sleep(6); b.shot("r2")
        ok("page says not finished","Not finished" in txt("#calls-state")); ok("no ad blocker in it",not [t for t in rt() if "blockjm" in t["url"]])
        w=login(); b.js(w,SIDE); ok("sign-in noticed",wait(lambda: state()=="on")); time.sleep(3); ok("page says on",txt("#calls-state").startswith("On")); b.shot("r3")
        os.kill(mains()[0],15); ok("closing the window starts the hidden one",wait(hidden,20))
        t=b.new("https://web.whatsapp.com/"); ok("open in Astra: hidden one stops",wait(lambda: not hidden(),20))
        b.quit(); ok("Astra closed: it starts again",wait(hidden,20))
        b.start("about:blank"); m=page(); b.js(m,"[...document.querySelectorAll('#calls-turn button')].at(-1).click()"); ok("turn off stops it",wait(lambda: not mains(),10)); time.sleep(3); ok("and forgets the sign-in",not (b.d/"config/astra-notify/whatsapp").exists() and state() is None)
    else:
        f=b.d/"config/astra-notify"; f.mkdir(parents=True); (f/"state.json").write_text('{"sites":[],"ring":"on"}')
        d=subprocess.Popen([str(T/"astra-notify"),"daemon"],env=b.env,stdout=b.log,stderr=b.log); ok("starts with the service",wait(hidden,10)); w=login(); b.js(w,SIDE)
        print("page:",b.js(w,"[document.hidden,Notification.permission,sessionStorage.astraHidden,location.href]"))
        b.js(w,"new Notification('Ada Test',{body:'Incoming voice call',tag:'c1',requireInteraction:true});1"); ok("a call is shown",wait(lambda:"Ada Test | Incoming voice call" in shown(),6),shown())
        b.js(w,"navigator.serviceWorker.ready.then(r=>r.showNotification('Bob',{body:'hello',tag:'m1'}))"); ok("a message is shown",wait(lambda:"Bob | hello" in shown(),6)); ok("click opens WhatsApp",wait(lambda:(b.d/"opened").exists() and "https://web.whatsapp.com/" in (b.d/"opened").read_text(),4))
        def mem():
            todo=[hidden()[0]]; Rm=Z=0
            kids={}
            for q in Path("/proc").glob("[0-9]*"):
                try: kids.setdefault(int((q/"stat").read_text().rsplit(")",1)[1].split()[1]),[]).append(int(q.name))
                except OSError: pass
            while todo:
                x=todo.pop(); todo+=kids.get(x,[])
                try: s=Path(f"/proc/{x}/smaps_rollup").read_text()
                except OSError: continue
                g=lambda k:int(next((l.split()[1] for l in s.splitlines() if l.startswith(k+":")),0))/1024
                Rm+=g("Pss"); Z+=g("SwapPss")
            return f"RAM {Rm:.0f} + zram {Z:.0f}/3.2 = {Rm+Z/3.2:.0f} MB"
        for k in range(2): time.sleep(15); print("memory",mem(),flush=True)
        w=rp(); b.js(w,"document.getElementById('side').remove()"); ok("signed out is told",wait(lambda:"calls are off" in shown(),45)); ok("and it stops",not hidden() and state()=="signin")
        d.terminate(); d.wait(5)
finally:
    for p in mains()+procs(b"astra-notify daemon"):
        try: os.kill(p,15)
        except OSError: pass
    fake.kill(); b.end(); subprocess.run(["rm","-rf",str(T)])
