exec(open("pwbase.py").read().replace("Browser(6)","Browser(4)").replace("9565","9585"))
try:
    b.env["LANG"]="tr_TR.UTF-8"; b.env["LANGUAGE"]="tr"; b.start("about:blank"); time.sleep(10); tidy()
    x=b.new("chrome://settings/languages"); time.sleep(2); print("menus:",b.js(x,"[document.title,navigator.languages.join()]"))
    for u in ("https://www.google.com/","https://www.youtube.com/"):
        t=b.new(u); [time.sleep(1) for _ in range(20) if b.js(t,"document.readyState+location.href.slice(0,5)")!="completehttps"]; time.sleep(1); print(b.js(t,"[location.href.slice(0,90),document.documentElement.lang,document.title]"))
    print("pinned:",b.js(b.new("chrome://extensions/"),"new Promise(r=>setTimeout(r,1500)).then(()=>chrome.developerPrivate.getExtensionsInfo()).then(l=>l.map(e=>[e.name,e.pinnedToToolbar]))")); b.shot("lang")
finally: b.end()
