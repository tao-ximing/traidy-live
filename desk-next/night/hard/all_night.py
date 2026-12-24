"""python all_night.py [first round]: all fifty tasks, round after round. Every round is complete before the next begins, a finished task is not run
again, and after a crash or for want of memory it goes on with a fresh engine. A person at the computer stops it; until 8 in the morning it
goes on by itself when nobody has touched anything for 30 minutes, later only when it is started again."""
import datetime as dt,json,subprocess,sys,time
from pathlib import Path
H=Path(__file__).resolve().parent; N=H.parent.parent; sys.path[:0]=[str(H),str(H.parent),str(N)]
import psutil,base,excel,docs,files,web
ROUNDS=[("r1","always","typed",1),("r2","asked","typed",2),("r3","always","spoken",3),("r4","asked","spoken",4)]
# kinds take turns, so that a night cut short has seen all of them
by={}
for t in sorted(base.TASKS.values(),key=lambda t:t.no): by.setdefault(t.kind,[]).append(t.id)
ORDER=[]
while any(by.values()):
    for k in list(by):
        if by[k]: ORDER.append(by[k].pop(0))
LOG=N/"runtime"/"hard"/"night.log"; STOP=N/"runtime"/"hard"/"STOP"
def say(*a):
    m=time.strftime("%H:%M:%S ")+" ".join(map(str,a)); print(m,flush=True)
    with LOG.open("a",encoding="utf-8") as f: f.write(m+"\n")
def engines(): return [p.info["name"] for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in("basalt.exe","llama-server.exe")]
def result(r,i):
    f=N/"runtime"/"hard"/r/i/"result.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
def untouched(minutes):
    """No key or mouse of anybody for so long; nothing of ours is running now that could count as a person."""
    import ctypes
    class L(ctypes.Structure): _fields_=[("s",ctypes.c_uint),("t",ctypes.c_uint)]
    l=L(8,0); ctypes.windll.user32.GetLastInputInfo(ctypes.byref(l)); return (ctypes.windll.kernel32.GetTickCount()-l.t)&0xffffffff>minutes*60000
def main():
    bad=0; tries={}
    for r,screens,how,seed in ROUNDS[int(sys.argv[1])-1 if len(sys.argv)>1 else 0:]:
        while not STOP.exists():
            todo=[i for i in ORDER if (x:=result(r,i)) is None or x.get("ended")=="person" or x.get("ok") is None and tries.get((r,i),0)<2]
            if not todo: break
            for _ in range(40):
                if not engines(): break
                time.sleep(1)
            else: say("an engine is still running",engines()); return
            part=todo[:7]; say(r,screens,how,len(todo),"left, now",",".join(part))
            for i in part: tries[(r,i)]=tries.get((r,i),0)+(result(r,i) is not None)
            with (N/"runtime"/"hard"/f"{r}.out").open("a",encoding="utf-8") as f:
                try: rc=subprocess.run([sys.executable,"-X","utf8",str(H/"hard_run.py"),r,screens,how,str(seed),",".join(part)],stdout=f,stderr=f,timeout=sum(base.TASKS[i].limit+90 for i in part)+240).returncode
                except subprocess.TimeoutExpired: rc=9; [p.kill() for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in("basalt.exe","llama-server.exe")]
            done=[result(r,i) for i in ORDER]; done=[x for x in done if x]; say("  ended with",rc,"| round so far:",sum(x.get("ok") is True for x in done),"right,",sum(x.get("ok") is False for x in done),"wrong,",sum(x.get("ok") is None for x in done),"environment")
            if rc==3:
                say("a person is at the computer")
                while not untouched(30) and dt.datetime.now().hour<8: time.sleep(30)
                if dt.datetime.now().hour>=8: say("stopped for the day"); return
                say("nobody there for 30 minutes, going on")
            elif rc==4: say("programs of the user are open, stopped"); return
            bad=bad+1 if rc not in(0,3) else 0
            if bad>=6: say("too many failures in a row, stopped"); return
            time.sleep(4)
    say("end")
if __name__=="__main__": main()
