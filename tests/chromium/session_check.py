import sys; sys.dont_write_bytecode=True
from try_ import *
import http.server, threading, functools, re
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):  # With ranges, or the browser cannot seek.
        f=Path(s.directory)/(s.path.split("?")[0].strip("/") or "index.html")
        if not f.is_file(): return s.send_error(404)
        d=f.read_bytes(); m=re.match(r"bytes=(\d+)-(\d*)",s.headers.get("Range","")); a,z=(int(m[1]),int(m[2] or len(d)-1)) if m else (0,len(d)-1)
        s.send_response(206 if m else 200); s.send_header("Content-Type","video/webm" if f.suffix==".webm" else "text/html"); s.send_header("Accept-Ranges","bytes")
        if m: s.send_header("Content-Range",f"bytes {a}-{z}/{len(d)}")
        s.send_header("Content-Length",str(z-a+1)); s.end_headers()
        try: s.wfile.write(d[a:z+1])
        except OSError: pass
srv=http.server.ThreadingHTTPServer(("127.0.0.1",9555),functools.partial(H,directory=str(Path.home()/"astra-base/www"))); threading.Thread(target=srv.serve_forever,daemon=True).start()
b=Browser(2); V="document.querySelector('video')"
def ok(n,v,extra=""): print("PASS" if v else "FAIL",n,extra,flush=True)
def close_setup():
    s=b.find("chrome://setup",3)
    if s: urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{s['id']}")
try:
    b.start("http://127.0.0.1:9555/"); time.sleep(4); close_setup(); p=b.find(":9555"); b.js(p,"location.reload()"); time.sleep(3)
    b.js(p,f"{V}.muted=true;{V}.play();{V}.currentTime=60;0"); time.sleep(7); t0=b.js(p,f"{V}.currentTime")
    b.new("https://en.wikipedia.org/wiki/Linux"); time.sleep(4)
    w=b.find("wikipedia"); b.js(w,"scrollTo(0,3000)"); time.sleep(8); print("scrolled",b.js(w,"[scrollY,document.visibilityState]")); print("stored",b.js(b.find("background.js",2) or b.find("whatsnew",1),"chrome.storage.local.get(null)") if b.find("background.js",1) else "worker asleep"); b.quit(); time.sleep(1); print("left at",t0)
    b.start(); time.sleep(6); close_setup(); p=b.find(":9555",5); w=b.find("wikipedia",2); ok("both tabs are back",p and w)
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{w['id']}"); time.sleep(4)
    ok("scroll position is back",b.js(w,"scrollY")>2500,b.js(w,"[scrollY,document.visibilityState,history.scrollRestoration]"))
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{p['id']}"); time.sleep(1)
    b.new("chrome-extension://iplihfgjokgfigjalagdboabmgjhbbfj/whatsnew.html"); time.sleep(2); print("stored later",b.js(b.find("whatsnew"),"chrome.storage.local.get(null)"))
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{p['id']}"); time.sleep(1); b.js(p,f"{V}.muted=true;{V}.play();0"); time.sleep(4); t=b.js(p,f"{V}.currentTime"); ok("video continues",t0-6<t<t0+12,t)
    b.act("key:alt+p"); time.sleep(2); ok("Alt+P pops it out",b.js(p,"!!document.pictureInPictureElement")); b.shot("pip")
    b.act("key:alt+tab"); time.sleep(1); b.act("key:alt+p"); time.sleep(2); ok("Alt+P puts it back",not b.js(p,"!!document.pictureInPictureElement"))
    b.quit(); time.sleep(1)
    # An app starts alone, without the tabs of last time
    b.start("--app=http://127.0.0.1:9555/"); time.sleep(5)
    ts=[t["url"] for t in b.targets() if t["type"]=="page"]; ok("an app opens alone",ts==["http://127.0.0.1:9555/"],ts); b.shot("app")
    r=subprocess.run(["gdbus","call","--address",c.session.bus(b.d) if isinstance(c.session.bus(b.d),str) else "x","--dest","org.gnome.Shell","--object-path","/org/gnome/Shell/Introspect","--method","org.gnome.Shell.Introspect.GetWindows"],capture_output=True,text=True); print(r.stdout[:600],r.stderr[:200])
    b.quit(); time.sleep(1); b.start(); time.sleep(6)
    ts=[t["url"] for t in b.targets() if t["type"]=="page"]; ok("the tabs are still there after using an app",any("wikipedia" in t for t in ts),ts)
finally: b.end()
