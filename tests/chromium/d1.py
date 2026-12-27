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
    print("mediaCapabilities",b.js(t,"""(async()=>{let o={};for(const [n,c,w,h] of [['av1 720','av01.0.05M.08',1280,720],['av1 1080','av01.0.08M.08',1920,1080],['av1 360','av01.0.01M.08',640,360],['vp9 1080','vp09.00.40.08',1920,1080],['vp9 360','vp09.00.21.08',640,360],['h264 1080','avc1.640028',1920,1080]]){const r=await navigator.mediaCapabilities.decodingInfo({type:'media-source',video:{contentType:`video/${n[0]=='h'?'mp4':'webm'};codecs="${c}"`,width:w,height:h,bitrate:2e6,framerate:30}});o[n]=(r.supported?'':'no ')+(r.powerEfficient?'chip':'processor')}return JSON.stringify(o)})()"""))
    for f in ("a360","a720","a1080","a1080_10","v1080"):
        s=WS(t["webSocketDebuggerUrl"]); s.send(json.dumps({"id":1,"method":"Media.enable"})); s.send(json.dumps({"id":2,"method":"Runtime.evaluate","params":{"expression":f"v.src='{f}.webm';v.play()","userGesture":True}}))
        end=time.time()+3; got={}; s.s.settimeout(1) if hasattr(s,"s") else None
        while time.time()<end:
            try: r=json.loads(s.recv())
            except Exception: break
            for p in r.get("params",{}).get("properties",[]) if r.get("method")=="Media.playerPropertiesChanged" else []:
                if "ideoDecoder" in p["name"]: got[p["name"]]=p["value"]
        s.close(); print(f,got)
finally: b.end()
