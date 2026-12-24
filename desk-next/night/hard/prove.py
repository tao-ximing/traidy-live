"""python prove.py ids|module: builds every task out of sight, checks that it fails untouched and passes when solved."""
import sys,shutil,time,tempfile,traceback,os
from pathlib import Path
H=Path(__file__).resolve().parent; sys.path[:0]=[str(H),str(H.parent),str(H.parent.parent)]
import base,importlib
for m in sys.argv[1].split(","): importlib.import_module(m)
class NoWeb:
    base="http://127.0.0.1:9/"; seen=[]
    def go(s,u): pass
    def text(s): return ""
    def opened(s,p): return False
    def shown(s,p,j): return None
    def probe(s,u,j): return None
base.Ctx.now=lambda s:0; base.Ctx.on=lambda s,e:False; base.Ctx.sides=lambda s:{}; base.Ctx.calc=lambda s:None
root=Path(tempfile.mkdtemp(prefix="hard_")); bad=0
for t in sorted(base.TASKS.values(),key=lambda t:t.no):
    if len(sys.argv)>2 and t.id not in sys.argv[2].split(","): continue
    d=root/t.id; d.mkdir(); c=base.Ctx(d,NoWeb()); c.seed=1; a=time.time()
    try:
        t.setup(c); x=t.check(c); assert x and not any(x.values()) or "allow" in t.kind, f"untouched already right: {[k for k,v in x.items() if v]}"
        if t.solve: t.solve(c); y=t.check(c); assert all(y.values()),f"solved but not right: {[k for k,v in y.items() if not v]}"; print("ok ",t.no,t.id,len(y),"checks",round(time.time()-a,1),"s",flush=True)
        else: print("-- ",t.no,t.id,"no solver",flush=True)
    except Exception as e: bad+=1; print("BAD",t.no,t.id,repr(e)[:400],flush=True); traceback.print_exc(limit=-2) if not isinstance(e,AssertionError) else None
for k in("Excel","Word","PowerPoint"):   # only what this run opened: everything it opened lies in its own folder
    try:
        import win32com.client as w; x=w.GetActiveObject(k+".Application"); L=list({"Excel":lambda:x.Workbooks,"Word":lambda:x.Documents,"PowerPoint":lambda:x.Presentations}[k]())
        if all(str(root).lower() in p.FullName.lower() or 'temp' in p.FullName.lower() or not p.Path for p in L):
            for p in L: p.Close(False) if k=="Excel" else p.Close(0) if k=="Word" else (setattr(p,"Saved",True),p.Close())
            x.Quit()
    except Exception as e: pass
print("bad",bad)
