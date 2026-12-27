import os,subprocess
from pathlib import Path
T=Path.home()/"astra-base/lib4"; SRC=Path.home()/"astra-base/t23/usr/lib/astra-browser"
subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(SRC),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
os.environ["ASTRA_LIB"]=str(T); os.environ["ASTRA_LAUNCHER"]=str(Path.home()/"astra-base/t23/usr/bin/astra-browser")
exec(open("pwbase.py").read().replace("Browser(6)","Browser(4)").replace("9565","9585"))
import subprocess
A="chrome-extension://iplihfgjokgfigjalagdboabmgjhbbfj/"; O="https://example.com"
def click(t,dx,dy):
    w=b.js(t,"innerWidth")
    for k in ("mousePressed","mouseReleased"): b.js(t,"",method="Input.dispatchMouseEvent",type=k,x=w-dx,y=dy,button="left",clickCount=1)
def loaded(t):
    for _ in range(40):
        if b.js(t,"document.readyState+location.protocol")=="completehttps:": break
        time.sleep(.4)
    time.sleep(1)
def daemon(): 
    r=[]
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if b"astra-notify\0daemon" in (p/"cmdline").read_bytes() and str(b.d).encode() in (p/"environ").read_bytes(): r.append(p.name)
        except OSError: pass
    return r
def seal(text,keys):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import hashes, serialization as z
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    import base64
    d=lambda t: base64.urlsafe_b64decode(t+"="*(-len(t)%4)); pub,auth=d(keys["p256dh"]),d(keys["auth"])
    me=ec.generate_private_key(ec.SECP256R1()); mine=me.public_key().public_bytes(z.Encoding.X962,z.PublicFormat.UncompressedPoint)
    k=lambda secret,salt,info,n: HKDF(hashes.SHA256(),n,salt,info).derive(secret)
    ikm=k(me.exchange(ec.ECDH(),ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),pub)),auth,b"WebPush: info\0"+pub+mine,32); salt=os.urandom(16)
    return salt+(4096).to_bytes(4,"big")+bytes([65])+mine+AESGCM(k(ikm,salt,b"Content-Encoding: aes128gcm\0",16)).encrypt(k(ikm,salt,b"Content-Encoding: nonce\0",12),text+b"\2",None)
run=b.d/"xdg"; run.mkdir(mode=0o700)
b.env["WAYLAND_DISPLAY"]=os.environ["XDG_RUNTIME_DIR"]+"/"+b.env["WAYLAND_DISPLAY"]; b.env["XDG_RUNTIME_DIR"]=str(run)
try:
    (b.d/"open.sh").write_text(f'#!/bin/sh\necho "$@" >>{b.d}/opened\n'); (b.d/"open.sh").chmod(0o755); b.env["ASTRA_BROWSER_COMMAND"]=str(b.d/"open.sh"); fake=subprocess.Popen(["python3","fake_notify.py",f"unix:path={b.d}/run/bus"]); b.env["DBUS_SESSION_BUS_ADDRESS"]=f"unix:path={b.d}/run/bus"; b.start("about:blank"); time.sleep(8); tidy()
    n=b.new("chrome://newtab/"); time.sleep(1.5); b.js(n,"document.getElementById('notifications').click()"); time.sleep(1.5); m=b.find("notifications.html",3); ok("bell opens the page",m is not None); b.shot("no1")
    b.js(m,"address.value='example.com';document.querySelector('.main').click()"); time.sleep(1); t=b.find("example.com",5); loaded(t); b.shot("no2")
    ok("listed as not finished","Not finished" in str(b.js(m,"list.innerText")))
    b.act("key:escape"); time.sleep(.6); click(t,75,115); time.sleep(1.5); b.shot("no2");
    ok("asks for leave",b.js(t,"Notification.permission")=="default"); x=b.new("chrome://settings/content/notifications"); time.sleep(1.5); print("set:",b.js(x,"chrome.send('setCategoryPermissionForPattern',['https://example.com:443','','notifications','allow',false]);1")); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{t['id']}")
    time.sleep(3); print("permission now:",b.js(t,"Notification.permission"))
    print("list:",b.js(m,"list.innerText"))
    r=b.js(t,"PushManager.prototype.subscribe.call({},{userVisibleOnly:true}).then(s=>s.toJSON(),e=>String(e))"); ok("site subscribes",isinstance(r,dict),str(r)[:80])
    b.shot("no3"); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{m['id']}"); time.sleep(1.2); ok("listed as on","also while" in str(b.js(m,"list.innerText"))); b.shot("no3")
    b.quit(); time.sleep(2); d=daemon(); ok("service lives on without the browser",len(d)==1,d); assert d
    s=open(f"/proc/{d[0]}/smaps_rollup").read(); print("service memory:",[l for l in s.splitlines() if l.startswith(("Rss","Pss:","Private_Dirty"))])
    def push(body=b"",h={}):
        q=urllib.request.Request(r["endpoint"],data=body,headers={"TTL":"60",**h},method="POST"); return urllib.request.urlopen(q,timeout=10).status
    push(); time.sleep(3); o=(b.d/"opened").read_text().split(); ok("no app made: opens a tab",o==["https://example.com/"],o)
    (b.d/"data/applications").mkdir(parents=True,exist_ok=True); (b.d/"data/applications/astra-app-x.desktop").write_text("[Desktop Entry]\nX-Astra-Url=https://example.com/\n")
    push(seal(json.dumps({"nt":"voip_call_offer_1on1","call_id":"A","from_username":"Ada Test"}).encode(),r["keys"]),{"Content-Encoding":"aes128gcm"}); time.sleep(3); o=(b.d/"opened").read_text().split(); ok("app made: opens the app",o[1:]==["--app=https://example.com/"],o)
    fake.kill()
    print("starts at login:",[ (str(f.relative_to(b.d)),[l for l in f.read_text().splitlines() if l.startswith("Exec")]) for f in b.d.rglob("autostart/astra*")])
finally:
    for p in daemon(): os.kill(int(p),15)
    b.end()
