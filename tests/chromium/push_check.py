"""Notifications inside the browser: a page subscribes, the helper answers."""
import sys; sys.dont_write_bytecode=True
src=open("session_check.py").read(); head=src[:src.index("try:\n")].replace("Browser(2)","Browser(5)").replace("9555","9558"); exec(head)
UB="chrome-extension://blockjmkbacgjkknlgpkjjiijinjdanf/"; U="https://example.com/"
try:
    b.env["XDG_RUNTIME_DIR_ASTRA"]=""; b.start("about:blank"); time.sleep(9); close_setup(); p=b.new(U); time.sleep(3)
    b.js(p,"",method="Browser.grantPermissions",permissions=["notifications"],origin=U)
    kind="(async()=>{const r=Object.create(ServiceWorkerRegistration.prototype);return 0})()"
    # example.com has no service worker, so take the push manager's functions directly.
    get="PushManager.prototype.getSubscription.call({}).then(s=>s&&s.toJSON(),e=>String(e))"
    print("before:",b.js(p,get))
    tid=b.js(b.find("background.js"),"chrome.tabs.query({url:'https://example.com/*'}).then(t=>t[0].id)")
    q=b.new(UB+f"popup-fenix.html?tabId={tid}"); time.sleep(3); print("tab",tid,"panel text:",b.js(q,"document.getElementById('astra').innerText")[:120], "disabled/checked:",b.js(q,"[astraNotify.disabled,astraNotify.checked,astraNotifyRow.hidden]"))
    print("tabs:",b.js(b.find("background.js"),"chrome.tabs.query({}).then(t=>t.map(x=>[x.id,x.url,x.pendingUrl,x.status]))"))
    print("direct:",b.js(q,f"chrome.runtime.sendMessage('iplihfgjokgfigjalagdboabmgjhbbfj',{{cmd:'state',tabId:{tid}}}).catch(String)"))
    b.js(q,"document.getElementById('astraNotify').click()"); time.sleep(4)
    print("url",q.get("url"),"stored",b.js(b.find("background.js"),"chrome.storage.local.get()"))
    print("panel:",b.js(q,"document.getElementById('astraMessage').textContent"))
    ok("nothing before the site asks",b.js(p,get) in (None,{'result':{'type':'object','subtype':'null','value':None}}),b.js(p,get))
    key="BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
    r=b.js(p,f"PushManager.prototype.subscribe.call({{}},{{userVisibleOnly:true,applicationServerKey:'{key}'}}).then(s=>({{...s.toJSON(),real:s instanceof PushSubscription,p:s.getKey('p256dh').byteLength}}),e=>String(e))")
    ok("a site subscribes",isinstance(r,dict) and str(r.get("endpoint","")).startswith("https://") and r["p"]==65,str(r)[:200])
    g=b.js(p,get); ok("and finds it again",isinstance(g,dict) and g.get("endpoint")==r.get("endpoint"))
    b.js(q,"document.getElementById('astraNotify').click()"); time.sleep(4)
    print("sites left:",b.js(b.find("background.js"),"chrome.runtime.sendNativeMessage('io.github.astrabrowser.notify',{cmd:'sites'})"))
finally: b.end()
