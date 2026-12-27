"""An outdated service is replaced when the new one is asked."""
import subprocess,os,json,struct,time,shutil
from pathlib import Path
B=Path.home()/"astra-base/t23/usr/lib/astra-browser/astra-notify"; d=Path("/tmp/atu"); shutil.rmtree(d,ignore_errors=True); (d/"c/astra-notify").mkdir(parents=True); d.chmod(0o700)
(d/"c/astra-notify/state.json").write_text('{"uaid":"","sites":[],"ring":"signin"}')
e=dict(os.environ,XDG_RUNTIME_DIR=str(d),XDG_CONFIG_HOME=str(d/"c"),DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent"); old=d/"astra-notify"; shutil.copy("/usr/lib/astra-browser/astra-notify",old)
p=subprocess.Popen([str(old),"daemon"],env=e); time.sleep(1); old.unlink()
m=json.dumps({"cmd":"sites"}).encode(); r=subprocess.run([str(B),"chrome-extension://iplihfgjokgfigjalagdboabmgjhbbfj/"],input=struct.pack("<I",len(m))+m,capture_output=True,env=e).stdout; print(r[4:300])
time.sleep(.5); print("PASS" if p.poll() is not None else "FAIL","old 2.2.0 service ended")
n=[int(q.name) for q in Path("/proc").glob("[0-9]*") if (q/"cmdline").exists() and q.stat().st_uid==os.getuid() and (q/"cmdline").read_bytes().startswith(str(B).encode()+b"\0daemon")]; print("PASS" if len(n)==1 else "FAIL","new one runs",n)
m=json.dumps({"cmd":"ring-show","title":"x"}).encode(); r=subprocess.run([str(B),"chrome-extension://iplihfgjokgfigjalagdboabmgjhbbfj/"],input=struct.pack("<I",len(m))+m,capture_output=True,env=e).stdout; print("PASS" if b"not allowed" in r else "FAIL","commands kept apart")
for q in n: os.kill(q,15)
if p.poll() is None: p.kill()
