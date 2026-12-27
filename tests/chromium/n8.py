"""Data of an extension stays when it is added from the same folder again."""
N=8; exec(open("pre.py").read()); D=str(Path.home()/"Documents/Inkwell PDF Browser Extension"); I="obnjolopihoilnemnlcekpnbokjfcmdb"
def inst(): return X("return JSON.stringify(1)")
def st(code):
    t=next((t for t in b.targets() if I in t["url"]),None) or b.new(f"chrome-extension://{I}/manifest.json"); time.sleep(1); return b.js(t,"(async()=>{"+code+"})()")
try:
    b.start("--load-extension="+D,"about:blank"); time.sleep(6); r=st("await chrome.storage.local.set({zz:'kept'});return 'saved'"); ok("saved",r=="saved",r); time.sleep(2); b.quit(); time.sleep(1)
    b.start("about:blank"); time.sleep(5); ok("gone without it",not any(I in t["url"] for t in b.targets())); b.quit(); time.sleep(1)
    b.start("--load-extension="+D,"about:blank"); time.sleep(6); r=st("return (await chrome.storage.local.get('zz')).zz"); ok("data is still there",r=="kept",r)
finally: b.end()
