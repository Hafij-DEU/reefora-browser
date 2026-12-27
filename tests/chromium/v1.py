"""2.5.0: bookmarks bar on an old profile, window view and picture-in-picture button on YouTube."""
import subprocess,time,json,os
from pathlib import Path
H=Path.home()/"astra-base"; T=H/"lib6"; subprocess.run(["rm","-rf",str(T)]); subprocess.run(["cp","-al",str(H/"t23/usr/lib/astra-browser"),str(T)],check=True)
for n in ("extensions/external_extensions.json","native-messaging.json"): j=T/n; x=j.read_text(); j.unlink(); j.write_text(x.replace("/usr/lib/astra-browser",str(T)))
exec(open("try_.py").read()); b=Browser(6); ok=lambda n,v,x="": print("PASS" if v else "FAIL",n,x,flush=True)
b.env["ASTRA_LIB"]=str(T); LAUNCHER=str(H/"t23/usr/bin/astra-browser")
d=b.d/"profile/Default"; d.mkdir(parents=True); (d/"Preferences").write_text(json.dumps({"bookmark_bar":{"show_on_all_tabs":False}})); (b.d/"profile/astra-setup-1").write_text("")
def mouse(p,x,y,click=False):
    w=WS(p["webSocketDebuggerUrl"]); i=0
    for t in ["mouseMoved"]+(["mousePressed","mouseReleased"] if click else []):
        i+=1; w.send(json.dumps({"id":i,"method":"Input.dispatchMouseEvent","params":dict(type=t,x=x,y=y,button="left" if i>1 else "none",clickCount=int(i>1))}))
        while json.loads(w.recv()).get("id")!=i: pass
    w.close()
G="""(()=>{const r=e=>{e=document.querySelector(e)?.getBoundingClientRect();return e&&[e.x,e.y,e.width,e.height].map(Math.round)};
return {win:[innerWidth,innerHeight],player:r('#movie_player'),video:r('#movie_player video'),head:r('#masthead-container'),btn:r('.reefora-fill-button'),full:r('.ytp-fullscreen-button'),cls:document.documentElement.className,foc:document.activeElement?.id+'/'+document.activeElement?.tagName,fill:document.documentElement.classList.contains('reefora-fill'),theater:!!document.querySelector('ytd-watch-flexy[theater]'),scroll:scrollY,h:document.documentElement.scrollHeight,paused:document.querySelector('video')?.paused}})()"""
try:
    b.start("https://www.youtube.com/watch?v=aqz-KE-bpKQ"); p=b.find("watch?v=",15)
    for _ in range(90):
        time.sleep(.5); a=b.js(p,G)
        if isinstance(a,dict) and a.get("btn"): break
    ok("bookmarks bar on for an old profile",json.loads((d/"Preferences").read_text())["bookmark_bar"]["show_on_all_tabs"])
    time.sleep(3); a=b.js(p,G); ok("button in the player",bool(a.get("btn")),a); 
    x,y,w,h=a["player"]; mouse(p,x+w//2,y+h//2); time.sleep(.6); b.shot("v0")
    x,y,w,h=a["btn"]; mouse(p,x+w//2,y+h//2,True); t0=time.time()
    while time.time()-t0<12 and not b.js(p,G)["theater"]: time.sleep(.3)
    print("wide after",round(time.time()-t0,1),"s"); time.sleep(1); f=b.js(p,G); mouse(p,f["win"][0]//2,300); time.sleep(.5); b.shot("v1")
    ok("player as large as the page",f["fill"] and f["player"][:2]==[0,0] and abs(f["player"][3]-f["win"][1])<3 and f["player"][2]>=f["win"][0]-20 and f["head"][1]<0,f)
    b.js(p,"scrollTo(0,500)"); time.sleep(1.5); s=b.js(p,G); b.shot("v2"); ok("scrolling shows the page and YouTube's bar",s["scroll"]==500 and s["head"][1]==0,s)
    b.js(p,"scrollTo(0,0)"); time.sleep(.8)
    before=b.js(p,G)["paused"]; X=f["player"][2]//2; mouse(p,X,200); time.sleep(.3); mouse(p,X,26,True); time.sleep(1.5)
    q=b.js(p,"({pip:!!document.pictureInPictureElement,paused:document.querySelector('video').paused})"); ok("small button opens picture-in-picture",q["pip"] and q["paused"]==before,q); b.shot("v3")
    b.js(p,"location.reload()"); time.sleep(9); r=b.js(p,G); ok("remembered for the next video",r["fill"] and abs(r["player"][3]-r["win"][1])<3,r)
    b.js(p,"document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))"); time.sleep(2); r=b.js(p,G); ok("Esc goes back to the normal page",not r["fill"] and not r["theater"] and r["head"][1]==0,r)
finally: b.end(); subprocess.run(["rm","-rf",str(T)])
