"""Upgrade 2.1.0 to 2.2.0 with one profile."""
import sys; sys.dont_write_bytecode=True
exec(open("try_.py").read())
P=Path.home()/"astra-base/old21"; L=P/"usr/lib/astra-browser"; b=Browser(3)
Q="chrome.developerPrivate.getExtensionsInfo().then(l=>l.filter(e=>/^Astra/.test(e.name)).map(e=>[e.name,e.version,e.state]))"
def info():
    x=b.new("chrome://extensions/"); time.sleep(1.5); return b.js(x,Q)
try:
    new,LN=b.env["ASTRA_LIB"],LAUNCHER
    b.env["ASTRA_LIB"]=str(L); LAUNCHER=str(P/"usr/bin/astra-browser"); b.start("about:blank"); time.sleep(8); print("2.1.0:",info()); b.quit(); time.sleep(1)
    b.env["ASTRA_LIB"]=new; LAUNCHER=LN; b.start("about:blank")
    for k in range(3): time.sleep(5); print(k,info(),"whatsnew",bool(b.find("whatsnew.html",1)))
    x=b.new("chrome://password-manager/settings"); time.sleep(2); print("saving on:",b.js(x,"chrome.settingsPrivate.getPref('credentials_enable_service').then(p=>p.value)"))
    n=b.new("chrome://newtab/"); time.sleep(2); print("start page:",b.js(n,"location.href")); b.shot("upgrade"); print("density:",json.loads((b.d/"profile/Local State").read_text())["helium"])
finally: b.end()
