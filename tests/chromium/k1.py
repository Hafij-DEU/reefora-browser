"""The update from the installed version to the renamed one: name, icon, sign-ins kept."""
import http.server,os,re,subprocess,threading
from pathlib import Path
H=Path.home()/"astra-base"; T=H/"lib8"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(8); run=b.d/"xdg"; run.mkdir(mode=0o700); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
b.env["WAYLAND_DISPLAY"]=os.environ["XDG_RUNTIME_DIR"]+"/"+b.env["WAYLAND_DISPLAY"]; b.env["XDG_RUNTIME_DIR"]=str(run); b.env["DBUS_SESSION_BUS_ADDRESS"]=f"unix:path={b.d}/run/bus"
class Q(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.send_header("Content-Type","text/html"); s.end_headers(); s.wfile.write(b"<title>t</title>test")
    def log_message(s,*a): pass
W=http.server.ThreadingHTTPServer(("127.0.0.1",0),Q); threading.Thread(target=W.serve_forever,daemon=True).start(); U=f"http://127.0.0.1:{W.server_port}/"
OPEN="const o=indexedDB.open('a',1);o.onupgradeneeded=()=>o.result.createObjectStore('s');o.onsuccess=()=>"
SAVE="(()=>{document.cookie='a=c;max-age=99999';localStorage.a='l';"+OPEN+"{const t=o.result.transaction('s','readwrite');t.objectStore('s').put('d',1);t.oncomplete=()=>window.r='saved'}})()"
READ="(()=>{"+OPEN+"{const g=o.result.transaction('s').objectStore('s').get(1);g.onsuccess=()=>window.r=[document.cookie.split('=')[1],localStorage.a,g.result].join(' ')}})()"
TEXT="(function f(n){let s='';for(const e of n.querySelectorAll('*')){if(e.shadowRoot)s+=f(e.shadowRoot);if(!['STYLE','SCRIPT'].includes(e.tagName))for(const c of e.childNodes)if(c.nodeType==3)s+=c.data+' '}return s})(document)"
def data(code):
    p=b.new(U); end=time.time()+25
    while time.time()<end and b.js(p,"document.title+document.readyState")!="tcomplete": time.sleep(.5)
    b.js(p,code)
    while time.time()<end:
        r=b.js(p,"window.r||''")
        if isinstance(r,str) and r: return r
        time.sleep(.5)
    return b.js(p,"location.href+' '+document.readyState+' '+window.r")
try:
    b.env["ASTRA_LIB"]="/usr/lib/astra-browser"; LAUNCHER="/usr/bin/astra-browser"; b.start("about:blank"); time.sleep(8); r=data(SAVE); ok("sign-in made in the installed version",r=="saved",r); time.sleep(3); b.quit(); time.sleep(1)
    b.env["ASTRA_LIB"]=str(T); LAUNCHER=str(H/"t23/usr/bin/astra-browser"); b.start("about:blank"); w=b.find("whatsnew",20); time.sleep(2); x=str(b.js(w,"document.body.innerText")) if w else ""
    ok("What's new opens with the new name","2.8.3" in x and "What’s new in Reefora Browser" in x,x[:90].replace("\n"," ")); b.shot("k0")
    e=next((t for t in b.targets() if "whatsnew" in t["url"]),None); m=b.js(e,"chrome.runtime.getManifest().version+' '+chrome.runtime.getManifest().permissions.includes('contextMenus')") if e else None; ok("built-in extension updated and still on",m=="2.8.3 true",m)
    ok("bookmarks bar on after the update",json.loads((b.d/"profile/Default/Preferences").read_text())["bookmark_bar"]["show_on_all_tabs"])
    r=data(READ); ok("sign-in kept: cookie, local storage, database",r=="c l d",r)
    for u in ("chrome://settings/help","chrome://password-manager/settings","chrome://extensions"):
        q=b.new(u); time.sleep(3); t=str(b.js(q,TEXT)); f=re.findall(r".{0,25}\b(?:Astra|Reefora)\b.{0,25}",t); ok("name on "+u,not re.search(r"\bAstra\b",t),f[:4])
    n=b.new("chrome://newtab/"); time.sleep(3); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{n['id']}"); time.sleep(1); b.shot("k1")
finally: b.end(); W.shutdown(); subprocess.run(["rm","-rf",str(T)])
