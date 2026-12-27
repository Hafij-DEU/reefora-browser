"""Containers: the button of the start page, new tabs, links from other programs, the next start."""
import sys; N=int(sys.argv[1]) if len(sys.argv)>1 else 6; exec(open("pre.py").read())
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
try:
    b.start("about:blank"); time.sleep(7); b.act("key:escape"); X("await chrome.storage.local.remove('welcome')")
    z=b.new(U+"/none"); time.sleep(1); b.js(z,"document.cookie='who=none;path=/;max-age=99999'")
    b.act("key:ctrl+t"); time.sleep(2); n=len(b.targets()); r=button(); ok("starts without a container",r=="No container",r)
    took=switch("Personal","n1"); r=button(); ok("one click: page is in Personal",r=="Personal",f"{r} {took}s"); b.shot("n4")
    ok("page was replaced, not added",len([t for t in b.targets() if t["type"]=="page"])<=n,n)
    b.js(front(),f"location.href='{U}/from-page'"); r=jar("/from-page","Personal"); ok("website opened from the page is in it too",r=="",r)
    b.act("key:ctrl+t"); time.sleep(1.5); r=button(); ok("next new tab is in Personal",r=="Personal",r)
    r=pick("cStart","Work"); ok("each start: Work",r=="Work|",r)
    r=pick("cLinks","School"); ok("links: School",r=="School|" and (b.d/"profile/astra-links").exists(),r)
    ctrl_t("/one"); r=jar("/one","Personal"); ok("new tab is in the same container",r=="who=Personal",r)
    t0=time.time(); outside(U+"/link?a=1&b=%20x#part"); r=jar("/link","School"); ok("link from outside is in another one",r=="",f"{r} {time.time()-t0:.1f}s")
    r=b.js(b.find("/link"),"location.href"); ok("address is unchanged",r==U+"/link?a=1&b=%20x#part",r); r=X("const [t]=await chrome.tabs.query({active:true,lastFocusedWindow:true});return t.url"); ok("it is in front",r and "/link" in r,r)
    outside(U+"/link2"); r=jar("/link2"); ok("second link shares the first one's sign-in",r=="who=School",r)
    ctrl_t("/two"); r=jar("/two"); ok("new tabs still open in Personal",r=="who=Personal",r)
    time.sleep(1); r=[t["url"] for t in b.targets() if t["type"]=="page"]; ok("no helper tabs left",not any("reefora=" in u or "open.html" in u for u in r),len(r)); b.shot("n2")
    cook("before closing"); t0=time.time(); b.quit(); print("  closed in",round(time.time()-t0,1),b.p.returncode); cook("after closing"); time.sleep(1); b.start(); time.sleep(6); b.shot("n3"); cook("reopened")
    b.act("key:ctrl+t"); time.sleep(2); r=button(); ok("new tab says Work after reopening",r=="Work",r); took=switch("No container"); r=button(); ok("back to no container",r=="No container",f"{r} {took}s"); b.js(front(),f"location.href='{U}/bare'"); r=jar("/bare"); ok("and website from it has the plain sign-in",r=="who=none",r); b.act("key:ctrl+t"); time.sleep(1.5); switch("Work")
    ctrl_t("/three"); r=jar("/three","Work"); ok("after reopening, new tabs are in Work",r=="",r)
    for path,want in (("/one","who=Personal"),("/link2","who=School"),("/none","who=none")):
        t=b.find(path,2); 
        if t: urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{t['id']}"); time.sleep(1)
        r=jar(path); ok("reopened tab kept its container "+path,r==want,r)
    s=b.new("chrome://settings/#reefora=%7B%22n%22%3A9%7D"); time.sleep(1)
    b.quit(); time.sleep(1); b.start(U+"/cold"); time.sleep(6); r=jar("/cold"); ok("link that starts the browser is in School",r=="who=School",r)
    r=X("const [t]=await chrome.tabs.query({active:true,lastFocusedWindow:true});return t.url"); ok("and in front",r and r.endswith("/cold"),r)
    r=[t["url"] for t in b.targets() if "reefora=" in t["url"] or "open.html" in t["url"]]; ok("helper tab from before is gone",not r,r); b.shot("n5")
finally: b.end()
