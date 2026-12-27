import sys; sys.dont_write_bytecode=True
exec(open("try_.py").read())
import http.server,threading,functools
http.server.SimpleHTTPRequestHandler.do_POST=lambda self:(self.rfile.read(int(self.headers["Content-Length"])),self.do_GET())
H=functools.partial(http.server.SimpleHTTPRequestHandler,directory="www"); H.log_message=lambda *a:None
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1",9565),H).serve_forever,daemon=True).start()
b=Browser(6); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x); L="http://127.0.0.1:9565/login.html"
def tidy():
    for t in b.targets():
        if t["type"]=="page" and "setup" in t["url"]: urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{t['id']}")
G="chrome.passwordsPrivate.getSavedPasswordList().then(l=>l.map(e=>[e.username,e.storedIn]))"
