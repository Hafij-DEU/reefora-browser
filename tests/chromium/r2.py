"""Memory of the hidden WhatsApp as the service starts it, in the real session (no notification is shown)."""
s=open("r1.py").read(); i=s.index("try:\n    bus="); s=s[:i]
a=open("r1.py").read(); m=a[a.index("        def mem():"):a.index("        for k in range(2)")]
import textwrap
s+=textwrap.dedent(m)+'''
c.stop_desktop(b.d); f=b.d/"config/astra-notify"; f.mkdir(parents=True); (f/"state.json").write_text('{"sites":[],"ring":"on"}')
b.env["DBUS_SESSION_BUS_ADDRESS"]=os.environ["DBUS_SESSION_BUS_ADDRESS"]; b.env["WAYLAND_DISPLAY"]="none"
d=subprocess.Popen([str(T/"astra-notify"),"daemon"],env=b.env,stdout=b.log,stderr=b.log)
try:
    wait(hidden,10); w=login(); b.js(w,SIDE); print(Path(f"/proc/{hidden()[0]}/cgroup").read_text().strip()[-60:])
    for k in range(4): time.sleep(17); print("memory",mem(),flush=True)
    print("still the same page:",b.js(rp(),"!!document.getElementById('side')"),state())
finally:
    d.terminate(); d.wait(8); time.sleep(1); print("ends with the service:",not mains())
    for p in mains(): os.kill(p,15)
    subprocess.run(["rm","-rf",str(T)])
'''
s=s.replace("c.stop_desktop(b.d); f=","""
r=T/"astra-real"; subprocess.run(["cp",str(r),str(r)+"2"]); os.replace(str(r)+"2",r); os.sync()
for x in [r,*T.glob("*.pak"),*T.glob("*.dat"),*T.glob("*.bin")]:
    q=os.open(x,os.O_RDONLY); os.posix_fadvise(q,0,0,os.POSIX_FADV_DONTNEED); os.close(q)
def mem():
    pid=hidden()[0]; g=Path("/sys/fs/cgroup"+Path(f"/proc/{pid}/cgroup").read_text().strip()[3:]); k=dict.fromkeys(("Pss_Anon","Pss_File","Pss_Shmem","SwapPss"),0)
    for p in (g/"cgroup.procs").read_text().split():
        try:
            for l in Path(f"/proc/{p}/smaps_rollup").read_text().splitlines():
                n=l.split(":")[0]
                if n in k: k[n]+=int(l.split()[1])/1024
        except OSError: pass
    return {a:round(v) for a,v in k.items()}, "group RAM",int((g/"memory.current").read_text())>>20,"zram",int((g/"memory.swap.current").read_text())>>20,"service",[int((g.parent/"app-astra-notify-test.scope"/x).read_text())>>20 for x in ("memory.current","memory.swap.current")]
c.stop_desktop(b.d); f=""",1)
s=s.replace('subprocess.Popen([str(T/"astra-notify"),"daemon"]','subprocess.Popen(["env","XDG_RUNTIME_DIR="+os.environ["XDG_RUNTIME_DIR"],"systemd-run","--user","--scope","-q","--unit=app-astra-notify-test","env","XDG_RUNTIME_DIR="+str(run),str(T/"astra-notify"),"daemon"]')
exec(s)
