import sys; sys.dont_write_bytecode=True
from try_ import *
import http.server, threading
b=Browser(1)
def ok(n,v,extra=""): print("PASS" if v else "FAIL",n,extra,flush=True)
UB="chrome-extension://blockjmkbacgjkknlgpkjjiijinjdanf/"
G="document.getElementById"
try:
    b.start("https://www.bbc.com/news"); time.sleep(7)
    sw=b.find("background.js"); page=b.find("bbc.com"); b.js(page,"location.reload()"); time.sleep(6)
    ok("renamed setup","Meet Astra" in str(b.js(b.find("chrome://setup"),"document.body.innerText")))
    tid=b.js(sw,"chrome.tabs.query({url:'*://*.bbc.com/*'}).then(t=>t[0].id)")
    info=b.js(sw,"chrome.runtime.sendNativeMessage('io.github.astrabrowser.notify',{cmd:'info'})"); ok("helper answers",info.get("ok"),info)
    b.new(UB+f"popup-fenix.html?tabId={tid}"); time.sleep(3); p=b.find("popup-fenix")
    n=b.js(p,f"{G}('astraBlocked').textContent"); ok("blocked count",int(n)>0,n)
    ok("rows for app and notifications",b.js(p,f"!{G}('astraAppRow').hidden&&!{G}('astraNotifyRow').hidden")); b.shot("panel")
    b.js(p,f"{G}('astraDark').click()"); time.sleep(2); f="getComputedStyle(document.documentElement).filter"
    ok("dark on","invert" in b.js(page,f)); b.shot("dark")
    b.js(page,"location.reload()"); time.sleep(5); ok("dark after reload","invert" in b.js(page,f))
    b.js(p,f"{G}('astraDark').click()"); time.sleep(2); ok("dark off",b.js(page,f)=="none")
    b.js(p,f"{G}('astraApp').click()"); time.sleep(5)
    files=list((b.d/"data/applications").glob("astra-app*")); ok("app entry",len(files)==1,b.js(p,f"{G}('astraMessage').textContent"))
    if files: print(files[0].read_text())
    b.js(p,f"{G}('astraPower').click()"); time.sleep(5)
    ok("shields down",b.js(p,f"{G}('astraState').textContent")=="Shields are down",b.js(p,f"{G}('astraBlocked').textContent"))
    b.js(p,f"{G}('astraPower').click()"); time.sleep(4); ok("shields up",b.js(p,f"{G}('astraState').textContent")=="Shields are up")
    D="[...document.querySelectorAll('#astraDomains li span:first-child')].map(l=>l.textContent).join()"; d0=set(b.js(p,D).split(","))
    b.js(p,f"{G}('astraMode').value='aggressive';{G}('astraMode').dispatchEvent(new Event('change'))"); time.sleep(5)
    n2=b.js(p,f"{G}('astraBlocked').textContent"); d=set(b.js(p,D).split(","))-d0; ok("aggressive blocks more websites",d,d)
    b.js(p,"location.reload()"); time.sleep(2); ok("aggressive is remembered",b.js(b.find("popup-fenix"),f"{G}('astraMode').value")=="aggressive")
finally: b.end()
