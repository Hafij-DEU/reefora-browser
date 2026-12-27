"""Space at the left of the tabs."""
N=7; exec(open("pre.py").read())
try:
    b.start("about:blank"); time.sleep(6); b.act("key:escape"); time.sleep(1); b.shot("t1")
    b.act("move:300,400","sleep:0.5","rclick:20,56","sleep:1"); time.sleep(.5); b.shot("t2"); b.act("key:escape","key:f11"); ok("runs",len(b.targets())>0)
finally: b.end()
from PIL import Image
a=[Image.open(H/f"results/{n}.png").convert("RGB").crop((0,0,683,330)) for n in ("t1","t2")]; o=Image.new("RGB",(1366,330)); o.paste(a[0],(0,0)); o.paste(a[1],(683,0)); o.save(H/"results/t.png")
