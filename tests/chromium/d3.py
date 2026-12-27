"""Which videos the graphics chip decodes."""
import sys; N=9; exec(open("pre.py").read()); V=H/"vid"
class S(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*a): super().__init__(*a,directory=str(V))
    def log_message(s,*a): pass
    def end_headers(s): s.send_header("Access-Control-Allow-Origin","*"); super().end_headers()
w=http.server.ThreadingHTTPServer(("127.0.0.1",0),S); threading.Thread(target=w.serve_forever,daemon=True).start(); U=f"http://127.0.0.1:{w.server_port}"
(V/"p.html").write_text("<body><video id=v muted loop></video>")
try:
    b.start(*sys.argv[1:],"about:blank"); time.sleep(5)
    t=b.new(U+"/p.html"); time.sleep(1); b.act("key:escape")
    def cpu():
        n=0
        for p in filter(str.isdigit,os.listdir("/proc")):
            try:
                if "prof/at9/" in open(f"/proc/{p}/cmdline").read(): f=open(f"/proc/{p}/stat").read().rsplit(")",1)[1].split(); n+=int(f[11])+int(f[12])
            except OSError: pass
        return n
    for f in ("c_av1","c_vp9"):
        b.js(t,f"v.src='{f}.webm';v.play()"); time.sleep(3); x=cpu(); time.sleep(8); print(f,"CPU % of one core, whole browser:",(cpu()-x)/8,b.js(t,"v.paused+' '+v.videoHeight+' dropped '+v.getVideoPlaybackQuality().droppedVideoFrames"))
finally: b.end()
