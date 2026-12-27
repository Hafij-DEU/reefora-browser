"""Private tabs and windows: place, sign-ins, history, restart."""
ALLOW=['sleep:1','move:855,300','sleep:1.5','click:855,315','sleep:1.5','click:855,317']
import sys; N=int(sys.argv[1]) if len(sys.argv)>1 else 6; exec(open("pre.py").read())
def HX(c):
    t=b.new('chrome-extension://pbalcenkoacjbmecpkkpelhfllhbphcj/newtab.html'); time.sleep(1.5); r=b.js(t,'(async()=>{'+c+'})()'); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{t['id']}"); return r
U=serve(lambda p:"<html lang=en><title>page "+p+"</title><p>Hello there")
def outside(u): subprocess.run(["sh",LAUNCHER,"--ozone-platform=wayland","--password-store=basic",u],env=b.env,stdout=b.log,stderr=b.log,stdin=subprocess.DEVNULL,timeout=15)
def jar(path,mark=None):
    t=next((t for _ in range(30) for t in [next((t for t in b.targets() if t["url"].startswith(U+path) and t["type"]=="page"),None) or time.sleep(.2)] if t),None)
    if not t: return "NO TAB"
    time.sleep(.5); v=b.js(t,"document.cookie")
    if mark: b.js(t,f"document.cookie='who={mark};path=/;max-age=99999'")
    return v
import sqlite3
def cook(w):
    for f in sorted((b.d/"profile/Default").rglob("Cookies")):
        try: print("  ",w,str(f.parent)[-12:],sqlite3.connect(f"file:{f}?mode=ro",uri=True).execute("select count(*) from cookies where host_key='127.0.0.1'").fetchone(),flush=True)
        except Exception as e: print("  ",w,e)
def ctrl_t(path):
    b.act("key:ctrl+t"); time.sleep(1.5); X(f"const [t]=await chrome.tabs.query({{active:true,lastFocusedWindow:true}});await chrome.tabs.update(t.id,{{url:'{U}{path}'}})"); time.sleep(1)
import socket
_cc=socket.create_connection
def front():
    socket.create_connection=lambda a,t=None,*r,**k:_cc(a,1.0)  # Tabs that are not loaded yet do not answer.
    try: return front_()
    finally: socket.create_connection=_cc
def front_():
    for _ in range(25):
        for t in b.targets():
            if "newtab" in t["url"] and t["type"]=="page":
                try:
                    if b.js(t,"document.visibilityState==='visible' && !!document.getElementById('container')") is True: return t
                except Exception: pass
        time.sleep(.2)
def button(): time.sleep(.6); return b.js(front(),"containerName.textContent")
def switch(name,shot=None):
    q=front(); b.js(q,"document.getElementById('container').click()"); time.sleep(1.5)
    if shot: b.shot(shot)
    r=b.js(q,f"{{const i=[...containerMenu.children].find(i=>i.textContent=='{name}');i?.click();i?'':[...containerMenu.children].map(i=>i.textContent).join()}}"); t0=time.time()
    for _ in range(40):
        if q["id"] not in [t["id"] for t in b.targets()]: break
        time.sleep(.1)
    return round(time.time()-t0,1)
def pick(sel,name):
    q=front(); b.js(q,"document.getElementById('container').click()"); time.sleep(1.2); b.js(q,"containerMenu.lastChild.click()"); time.sleep(2)
    b.js(q,f"{{const s=document.getElementById('{sel}');s.value=[...s.options].find(o=>o.text=='{name}').value;s.dispatchEvent(new Event('change'))}}"); time.sleep(2.5)
    r=b.js(q,f"[document.getElementById('{sel}').selectedOptions[0]?.text,containersNote.textContent].join('|')"); b.js(q,"containers_close=0;document.getElementById('containers').close()"); return r
def hist(part): return HX(f"return (await chrome.history.search({{text:'',startTime:0,maxResults:200}})).filter(h=>h.url.includes('{part}')).length")
try:
    b.start("about:blank"); time.sleep(7); b.act("key:escape")
    z=b.new(U+"/none"); time.sleep(1); b.js(z,"document.cookie='who=none;path=/;max-age=99999'")
    b.act("key:ctrl+t"); time.sleep(2); b.js(front(),"document.getElementById('privateTab').click()"); time.sleep(1.5); b.shot("p0"); b.act(*ALLOW); time.sleep(2.5); r=button(); ok("private tab opens",r=="Private tabs",r); b.shot("p1")
    r=X("const [t]=await chrome.tabs.query({active:true,lastFocusedWindow:true});return t.index"); ok("first tab from the left",r==0,r)
    b.js(front(),f"location.href='{U}/secret'"); r=jar("/secret","priv"); ok("signed out of everything",r=="",r)
    t=b.find("/secret"); b.js(t,f"document.body.insertAdjacentHTML('beforeend','<a id=k href=/secret-link target=_blank>k</a>');k.click()"); time.sleep(1.5); r=jar("/secret-link"); ok("its link stays in it",r=="who=priv",r)
    b.new(U+"/usual"); b.new(U+"/secret?normal"); time.sleep(7.5)
    ok("not in the history",hist("/secret")==1 and hist("/secret-link")==0,[hist("/secret"),hist("/secret-link")]); ok("others are",hist("/usual")==1 and hist("/none")==1 and hist("normal")==1,[hist("/usual"),hist("/none"),hist("normal")])
    b.act("key:ctrl+t"); time.sleep(1.5); r=button(); ok("new tabs are as before",r=="No container",r)
    n=len(b.targets()); b.js(front(),"document.getElementById('privateWindow').click()"); time.sleep(2.5); r=X("return (await chrome.windows.getAll()).length"); print("  windows the extension sees",r,"targets",n,len(b.targets())); b.shot("p2")
    b.quit(); time.sleep(1); b.start(); time.sleep(7); r=X("return (await chrome.tabs.query({})).map(t=>(t.url||t.pendingUrl).slice(-13)).join(' ')"); ok("gone after a restart, others stay","/secret " not in r and "secret-link" not in r and "/none" in r and "normal" in r,r); b.shot("p3")
    b.quit(); time.sleep(1); b.start(); time.sleep(6); b.quit(); r=[str(p.name) for p in (b.d/"profile/Default/Storage/ext").glob("containers/*")] if (b.d/"profile/Default/Storage/ext").exists() else []; ok("its storage is deleted",not r,r)
finally: b.end()
