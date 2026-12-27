import sys,os,re,collections; sys.dont_write_bytecode=True
exec(open("try_.py").read())
n,mode=int(sys.argv[1]),sys.argv[2]; b=Browser(n)
W="https://web.whatsapp.com/"
def mem(show=False):
    tot=collections.Counter(); rows=[]
    kids=collections.defaultdict(list)
    for p in Path("/proc").glob("[0-9]*"):
        try: kids[int((p/"stat").read_text().rsplit(")",1)[1].split()[1])].append(int(p.name))
        except OSError: pass
    todo=[b.p.pid]; pids=[]
    while todo: x=todo.pop(); pids.append(x); todo+=kids[x]
    for x in pids:
        p=Path(f"/proc/{x}")
        try: c=(p/"cmdline").read_bytes().decode(errors="replace"); s=(p/"smaps_rollup").read_text()
        except OSError: continue
        if "Pss" not in s: continue
        g=lambda k: int(re.search(rf"^{k}:\s+(\d+)",s,re.M)[1])/1024
        t=re.search(r"--type=(\S+)",c); k=t[1] if t else Path(c.split("\0")[0]).name
        if "--extension-process" in c: k="extension"
        if "utility-sub-type" in c: k=re.search(r"sub-type=([\w.]+)",c)[1].split(".")[-1]
        tot["ram"]+=g("Pss"); tot["zram"]+=g("SwapPss"); rows.append((round(g("Pss")),round(g("SwapPss")),k))
    if show: print("   ",sorted(rows,reverse=True)[:14])
    return f"{tot['ram']:.0f} MB RAM + {tot['zram']:.0f} MB compressed swap"
try:
    b.start("about:blank"); time.sleep(12)      # first start sets the profile up
    for x in b.targets():
        if x["url"].startswith("chrome://setup"): urllib.request.urlopen(f"http://127.0.0.1:{b.port}/json/close/{x['id']}")
    if mode=="alone":
        b.quit(); time.sleep(1); b.start(f"--app={W}",*sys.argv[3:])
        for k in (20,30,30): time.sleep(k); print("WhatsApp app alone:",mem(k==30))
        print("   group:",Path(f"/proc/{b.p.pid}/cgroup").read_text().strip()[-60:])
    else:
        time.sleep(45); print("Astra open, no websites:",mem()); q=subprocess.Popen(["sh",LAUNCHER,"--ozone-platform=wayland",f"--app={W}"],env=b.env,stdout=b.log,stderr=b.log); time.sleep(38); print("plus WhatsApp app:",mem(True))
finally: b.end()
