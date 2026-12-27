"""2.5.0: bookmarks bar on an old profile, window view and picture-in-picture button on YouTube."""
import subprocess,time,json,os
from pathlib import Path
H=Path.home()/"astra-base"; T=H/"lib7"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(7); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
b.env["ASTRA_LIB"]=str(T); LAUNCHER=str(H/"t23/usr/bin/astra-browser")
d=b.d/"profile/Default"; d.mkdir(parents=True); (d/"Preferences").write_text(json.dumps({"bookmark_bar":{"show_on_all_tabs":False}})); (b.d/"profile/astra-setup-1").write_text("")
def mouse(p,x,y,click=False):
    w=WS(p["webSocketDebuggerUrl"]); i=0
    for t in ["mouseMoved"]+(["mousePressed","mouseReleased"] if click else []):
        i+=1; w.send(json.dumps({"id":i,"method":"Input.dispatchMouseEvent","params":dict(type=t,x=x,y=y,button="left" if i>1 else "none",clickCount=int(i>1))}))
        while json.loads(w.recv()).get("id")!=i: pass
    w.close()
G="""(()=>{const r=e=>{e=document.querySelector(e)?.getBoundingClientRect();return e&&[e.x,e.y,e.width,e.height].map(Math.round)};
return {win:[innerWidth,innerHeight],player:r('#movie_player'),video:r('#movie_player video'),head:r('#masthead-container'),btn:r('.reefora-fill-button'),full:r('.ytp-fullscreen-button'),fill:document.documentElement.classList.contains('reefora-fill'),theater:!!document.querySelector('ytd-watch-flexy[theater]'),scroll:scrollY,h:document.documentElement.scrollHeight,paused:document.querySelector('video')?.paused}})()"""
import http.server,threading
class Q(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.send_header("Content-Type","text/html"); s.end_headers(); s.wfile.write(b"<title>My shop</title><h1>test</h1>")
    def log_message(s,*a): pass
W=http.server.ThreadingHTTPServer(("127.0.0.1",0),Q); threading.Thread(target=W.serve_forever,daemon=True).start(); U=f"http://127.0.0.1:{W.server_port}/"
def marks():
    try: return [c.get("url") for c in json.loads((d/"Bookmarks").read_text())["roots"]["bookmark_bar"]["children"]]
    except OSError: return []
try:
    b.start(U); time.sleep(7); p=b.find(U); sw=b.find("/background.js")
    n=b.new("chrome://newtab/"); time.sleep(2); L="[...document.querySelectorAll('#sites .name')].map(e=>e.textContent)"; print("start page before",b.js(n,L))
    tid=b.js(sw,"chrome.tabs.query({}).then(t=>t.find(x=>x.url.startsWith('"+U+"')).id)")
    q=b.new(f"chrome-extension://blockjmkbacgjkknlgpkjjiijinjdanf/popup-fenix.html?tabId={tid}"); time.sleep(3)
    sw=next(t for t in b.targets() if t["url"].endswith("/background.js") and b.js(t,"chrome.runtime.getManifest().name")=="Reefora")
    ST="[astraSaveBookmarks.checked,astraSaveStart.checked,astraMessage.textContent]"
    
    for _ in range(40):
        if isinstance(b.js(q,ST),list) and not b.js(q,"astra.hidden"): break
        time.sleep(.3)
    time.sleep(1); ok("panel offers both, off",b.js(q,ST)[:2]==[False,False],b.js(q,ST)); b.js(q,"astraSaveBookmarks.click()"); time.sleep(1); b.js(q,"astraSaveStart.click()"); time.sleep(1.5); ok("panel saves",b.js(q,ST)[2].startswith("Saved"),b.js(q,ST)); 
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{q['id']}"); time.sleep(.6); b.shot("s1")
    ok("open start page shows it at once","My shop" in b.js(n,L) or "127.0.0.1" in str(b.js(n,L)),b.js(n,L)); time.sleep(3); ok("in the bookmarks bar",U in marks(),marks())
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{n['id']}"); time.sleep(1); b.shot("s2")
    b.js(q,"astraSaveBookmarks.click()"); time.sleep(1); b.js(q,"astraSaveStart.click()"); time.sleep(3.5); ok("and removes both",U not in marks() and "My shop" not in b.js(n,L),marks())
    urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{p['id']}"); time.sleep(.6)
    print("click",b.js(sw,f"chrome.tabs.get({tid}).then(t=>{{chrome.contextMenus.onClicked.dispatch({{menuItemId:'save'}},t);return 'sent'}})")); time.sleep(1.5); b.shot("s3")
    iw=b.js(p,"innerWidth"); hit=None
    for y in range(80,240,14):
        mouse(p,iw-16-18-25,y,True); time.sleep(.25)
        if b.js(n,L).count("My shop") or "127.0.0.1" in str(b.js(n,L)): hit=y; break
    time.sleep(3); ok("Both in the card saves twice",hit and U in marks(),[hit,marks()]); b.shot("s4")
    print("menu",b.js(sw,"new Promise(r=>chrome.contextMenus.update('save',{},()=>r(chrome.runtime.lastError?.message??'there')))"))
finally: b.end(); W.shutdown(); subprocess.run(["rm","-rf",str(T)])
