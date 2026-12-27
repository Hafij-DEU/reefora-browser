"""English: own English versions, translation, the switch, and real websites."""
N=7; exec(open("pre.py").read())
TR="<p>Bugün hava çok güzel, bu yüzden çocuklar parkta oynuyor ve anneleri onları izliyor. Akşam yemeği için eve dönecekler ve birlikte çorba içecekler. Yarın okula gidecekler ve öğretmenleri onlara yeni bir hikâye okuyacak.</p><button>Hesap oluştur</button>"
pages={"/tr/a":f"<html lang=tr><link rel=alternate hreflang=en href=/en/a><title>a</title>{TR}","/en/a":"<html lang=en><link rel=alternate hreflang=tr href=/tr/a><title>a</title><p>English page",
 "/tr/b":f"<html lang=tr><title>b</title><a href=/en/b>English</a>{TR}","/en/b":"<html lang=en><title>b</title><p>English page b",
 "/tr/c":f"<html lang=tr><title>c</title>{TR}","/en/c":"<html lang=en><title>c</title><p>English page c","/only":f"<html lang=tr><title>only</title>{TR}","/plain":"<html lang=en><title>p</title><p id=x>This page is in English.</p>"+TR}
U=serve(lambda p:pages.get(p.split("?")[0]))
def go(u,s=2.5):
    t=b.new(u); time.sleep(s); return next((x for x in b.targets() if x["id"]==t["id"]),t)
switch="const t=(await chrome.tabs.query({})).find(t=>t.url.includes('/only'));await chrome.tabs.sendMessage(t.id,{switchLanguage:true},{frameId:0})"
text=lambda t:b.js(t,"document.body.innerText")
try:
    b.start("about:blank"); time.sleep(7); b.act("key:escape")
    r=json.load(open(b.d/"profile/Default/Preferences")) if (b.d/"profile/Default/Preferences").exists() else {}
    go(U+"/plain?1")
    t=go(U+"/tr/a"); ok("page that names its English version",t["url"].endswith("/en/a"),t["url"])
    t=go(U+"/tr/b"); ok("page with a link 'English'",t["url"].endswith("/en/b"),t["url"])
    t=go(U+"/tr/c",4); ok("page with only an /en/ address",t["url"].endswith("/en/c"),t["url"])
    t=go(U+"/plain"); ok("English page is left alone","Bugün" in text(t))
    t=go(U+"/only",3.5); ok("nothing is translated unasked","Bugün" in text(t)); urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{t['id']}"); time.sleep(1); b.shot("e1")
    X(switch); time.sleep(3); r=text(t); ok("translated","Bugün" not in r and "weather" in r.lower(),r[:90]); b.shot("e2")
    b.js(t,"document.body.insertAdjacentHTML('beforeend','<p id=late>Yeni mesajınız var</p>')"); time.sleep(3); r=b.js(t,"late.textContent"); ok("text that comes later too","mesaj" not in r,r)
    X(switch); time.sleep(1); ok("back to the original","Bugün" in text(t) and "Hesap oluştur" in text(t))
    X("await chrome.storage.local.set({english:{'127.0.0.1':'original'}})"); t=go(U+"/tr/a?2"); ok("'original' is kept for the website",t["url"].endswith("/tr/a?2"),t["url"])
    X("await chrome.storage.local.set({english:{}})")
    real=["https://workspace.google.com/intl/tr/gmail/","https://mail.google.com/","https://accounts.google.com/","https://support.google.com/mail/?hl=tr","https://www.google.com/intl/tr/chrome/","https://www.google.com.tr/","https://play.google.com/store","https://maps.google.com/","https://tr.wikipedia.org/wiki/Mercan","https://www.trendyol.com/","https://www.hurriyet.com.tr/","https://www.metu.edu.tr/tr","https://www.turkishairlines.com/tr-tr/"]
    ids=[(u,b.new(u)["id"]) for u in real]; time.sleep(9); now={t["id"]:t for t in b.targets()}
    for u,i in ids:
        x=now.get(i)
        try: r=b.js(x,"[document.documentElement.lang,location.href.slice(0,90),document.title.slice(0,50)].join(' | ')")
        except Exception as e: r=repr(e)
        ok("real "+u,str(r).lower().startswith("en"),r)
    g=now[ids[0][1]]; urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/activate/{g['id']}"); time.sleep(1.5); b.shot("e3")
finally: b.end()
