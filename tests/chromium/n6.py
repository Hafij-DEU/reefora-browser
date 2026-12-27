"""Containers as profiles: password, own window, choice at the start."""
N=6; exec(open("pre.py").read()); U=serve(lambda p:"<html lang=en><title>page "+p+"</title><p>Hello"); R="chrome.runtime"
S="pbalcenkoacjbmecpkkpelhfllhbphcj"
def ask(r):
    t=b.new(f"chrome-extension://{S}/newtab.html"); time.sleep(1); v=b.js(t,"(async()=>JSON.stringify(await chrome.runtime.sendMessage('"+A+"',{cmd:'containers',..."+json.dumps(r)+"})))()"); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{t['id']}"); return json.loads(v) if isinstance(v,str) else v
def tabs(): return json.loads(X("return JSON.stringify((await chrome.tabs.query({})).map(t=>[t.windowId,(t.pendingUrl||t.url).slice(0,130),t.title]))"))
def T_(s): return next((t for t in b.targets() if s in t["url"]),None)
try:
    b.start("about:blank"); time.sleep(7); b.act("key:escape"); X("await chrome.storage.local.remove('welcome')")
    r=ask({"fresh":True}); W=next(c["id"] for c in r["list"] if c["name"]=="Work"); ok("list",r["askStart"] and r["locks"]==[])
    r=ask({"lock":{"id":W,"current":"","next":"2468"}}); ok("password set",r.get("ok") and r["locks"]==[W],r if not r.get("ok") else ""); 
    ask({"window":W}); time.sleep(3); t=[t for t in tabs() if "newtab" in t[1]]; w=json.loads(X("return JSON.stringify((await chrome.storage.session.get('windows')).windows)")); ok("Work has its own window",W in w,w)
    X(f"const [t]=await chrome.tabs.query({{windowId:{w[W]}}});await chrome.tabs.update(t.id,{{url:'{U}/work'}});await chrome.tabs.create({{url:'{U}/plain',windowId:(await chrome.windows.getAll()).find(x=>x.id!={w[W]}).id}})"); time.sleep(3)
    v=json.loads(X("return JSON.stringify(Object.values((await chrome.storage.session.get('where')).where))")); ok("tabs know their container",W in v and "none" in v,v); ok("open while unlocked",not T_("lock.html")); b.shot("z1")
    b.quit(); time.sleep(1); L=json.loads((b.d/"profile/astra-container-list.json").read_text()); ok("list for the start window",L["ask"] and any(c["locked"] for c in L["list"]),[c["name"] for c in L["list"]])
    b.p=subprocess.Popen(["sh",LAUNCHER,"--ozone-platform=wayland","--password-store=basic",f"--remote-debugging-port={b.port}","--remote-allow-origins=*"],env=b.env,stdout=b.log,stderr=b.log,stdin=subprocess.DEVNULL)
    time.sleep(3); b.shot("z2"); b.act("key:shift","sleep:0.8","key:tab","sleep:0.3","key:tab","sleep:0.3","key:enter"); time.sleep(12); b.shot("z3"); print(tabs())
    l=T_("lock.html"); ok("Work is locked after the restart",bool(l) and "/work" in l["url"]); ok("plain website is not",not any("lock.html" in x[1] and "/plain" in x[1] for x in tabs()))
    b.js(l,"secret.value='1111';form.requestSubmit()"); time.sleep(2); r=b.js(l,"error.textContent"); ok("wrong one refused",r=="That is not right.",r)
    b.js(l,"secret.value='2468';form.requestSubmit()"); time.sleep(3); ok("right one opens it",bool(T_("/work")) and not T_("lock.html"),[x[1] for x in tabs()])
    n=len({x[0] for x in tabs()}); ok("two windows, none twice",n==2,n)
finally: b.end()
