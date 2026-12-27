# Own copy of the built package, so that its new helper is used and checks can run side by side.
import subprocess; from pathlib import Path
H=Path.home()/"astra-base"; T=H/f"lib{N}"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(N); LAUNCHER=str(H/"t23/usr/bin/astra-browser"); b.env["ASTRA_LIB"]=str(T)
ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
A="iplihfgjokgfigjalagdboabmgjhbbfj"
import http.server,threading
def serve(pages):
    class S(http.server.BaseHTTPRequestHandler):
        def do_GET(s):
            t=pages(s.path); s.send_response(200 if t else 404); s.send_header("Content-Type","text/html; charset=utf-8"); s.end_headers(); s.wfile.write((t or "").encode())
        def log_message(s,*a): pass
    w=http.server.ThreadingHTTPServer(("127.0.0.1",0),S); threading.Thread(target=w.serve_forever,daemon=True).start(); return f"http://127.0.0.1:{w.server_port}"
def X(code):
    t=next((t for t in b.targets() if A+"/background.js" in t["url"]),None)
    if not t:  # asleep: any of its pages wakes it
        t=b.new(f"chrome-extension://{A}/whatsnew.html"); time.sleep(1.5); r=b.js(t,"(async()=>{"+code+"})()"); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{t['id']}"); return r
    return b.js(t,"(async()=>{"+code+"})()")
# The window that asks at the start would wait for an answer.
_start=b.start
def start(*a):
    (b.d/"profile/astra-container-list.json").unlink(missing_ok=True); return _start(*a)
b.start=start
