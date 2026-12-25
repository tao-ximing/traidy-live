"""One task on the real desktop, unattended: set up, worked on by a shell (sky.Sky), checked, cleared away. Called by evaluate.py.

Everything is written down by programs, not by a model: runtime/LABEL/ID/  steps.jsonl (each action: what was under the pointer, which
window, how long), NNN.jpg (the screen before each action, end.jpg after the last), events.jsonl, web.jsonl, texts.jsonl and pages/
(record.py), files/ (what the task left), result.json (the checks).
Boundaries: desk.py. It ends at once when a person uses the mouse or the keyboard (exit code 3)."""
import ctypes,json,re,shutil,subprocess,sys,threading,time,traceback
from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import psutil,requests,websocket
import desk as dk,edge
from desk import BENCH,CALCULATOR,CODE_DIR,OFFICE,RUNTIME,cls,protect,u
from base import TASKS,Ctx
import docs,excel,files,web   # they fill TASKS
from record import Recorder
H=Path(__file__).resolve().parent; GAMES=H/"games"; PORT=edge.PORT; SEED=2; LOW_GB,START_GB=1.2,2.0
OURS={*OFFICE,"code.exe","mspaint.exe"}
def running(n): return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower()==n]
def free(): return psutil.virtual_memory().available/2**30

class Quiet(SimpleHTTPRequestHandler):
    """Only the games: the checks lie in the same folder."""
    def send_head(self): return super().send_head() if Path(self.translate_path(self.path)).is_relative_to(GAMES) else self.send_error(404)
    def log_message(self,*a): pass
def serve_games():
    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(H))); srv.handle_error=lambda *a:None; threading.Thread(target=srv.serve_forever,daemon=True).start(); Web.base=f"http://127.0.0.1:{srv.server_port}/"
class Web:
    """The isolated test Edge."""
    base=""
    def __init__(s): s.rec=None; s.seen=[]; s.ready=False
    def tabs(s): return [t for t in requests.get(f"http://127.0.0.1:{PORT}/json",timeout=5).json() if t["type"]=="page"]
    def js(s,t,code):
        w=websocket.create_connection(t["webSocketDebuggerUrl"],timeout=8)
        try:
            w.send(json.dumps(dict(id=1,method="Runtime.evaluate",params=dict(expression=code,returnByValue=True,awaitPromise=True))))
            while (m:=json.loads(w.recv())).get("id")!=1: pass
            return m["result"]["result"].get("value")
        finally: w.close()
    def start(s):
        edge.stop(); edge.prepare(); f=Path(edge.PREFS); d=json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        (BENCH/"downloads").mkdir(exist_ok=True); d.setdefault("download",{}).update(default_directory=str(BENCH/"downloads"),prompt_for_download=False); d.setdefault("savefile",{})["default_directory"]=str(BENCH/"downloads"); f.parent.mkdir(parents=True,exist_ok=True); f.write_text(json.dumps(d),encoding="utf-8")
        edge.browse("about:blank")
        for _ in range(50):
            time.sleep(.4)
            try:
                if s.tabs() and edge.profile_browser() and edge.windows_of(edge.profile_browser()): return
            except Exception: pass
        raise RuntimeError("the test browser did not start")
    def go(s,url):
        s.start() if not edge.profile_browser() else None; t=s.tabs()[0]; s.js(t,"location.href="+json.dumps(url)) if not url.startswith("file:") else s.nav(t,url); time.sleep(1.5)
    def nav(s,t,url):
        w=websocket.create_connection(t["webSocketDebuggerUrl"],timeout=8); w.send(json.dumps(dict(id=1,method="Page.navigate",params=dict(url=url)))); w.recv(); w.close()
    def shown(s,part,code):
        L=[t for t in s.tabs() if part.lower() in t["url"].lower()] if edge.profile_browser() else []; return s.js(L[0],code) if L else None
    def probe(s,url,code):
        """After the task: the page freshly loaded in a tab of its own."""
        if not s.ready: return None
        s.start() if not edge.profile_browser() else None; t=requests.put(f"http://127.0.0.1:{PORT}/json/new?about:blank",timeout=5).json(); s.nav(t,url); time.sleep(1.2)
        try: return s.js(next(x for x in s.tabs() if x["id"]==t["id"]),code)
        finally: requests.get(f"http://127.0.0.1:{PORT}/json/close/{t['id']}",timeout=5)
    def text(s): return "\n".join(s.rec.texts) if s.rec else ""
    def opened(s,part): return any(part.lower() in x.lower() for x in s.addresses())
    def addresses(s):
        f=s.rec.folder/"web.jsonl" if s.rec else None; return s.seen+[json.loads(l)["url"] for l in f.read_text(encoding="utf-8").splitlines() if '"kind": "page"' in l] if f and f.exists() else s.seen
class C(Ctx):
    def now(s): return time.time()-s.t0
    def on(s,exe): return bool(running(exe))
    def game(s,code): return s.web.shown("play.html",code)
    def calc(s):
        try: t=dk.calc_display(); d=re.sub(r"[^\d.-]","",t.split(" is ")[-1].replace("显示为","")); return float(d)
        except Exception: return None
    def sides(s):
        w=u.GetSystemMetrics(0); r={}
        for h,t,b in dk.placed_windows(): r.setdefault("calculator" if t in CALCULATOR else protect.process_name(h),dk.side(b,w))
        return r

class Back(Exception): pass
class Broken(Exception): pass
def office_apps():
    import win32com.client as w
    for exe,(k,g) in OFFICE.items():
        if running(exe):
            try: x=w.GetActiveObject(k+".Application"); yield exe,k,x,list(getattr(x,g))
            except Exception: yield exe,k,None,[]
def ours(p): return not p.Path or str(BENCH).lower() in p.FullName.lower() or str(RUNTIME).lower() in p.FullName.lower()
def to_front(h):
    """As edge.bring_to_front, but the window keeps its size and place."""
    h=ctypes.c_void_p(h); t=u.GetWindowThreadProcessId(u.GetForegroundWindow(),None); me=ctypes.windll.kernel32.GetCurrentThreadId(); u.AttachThreadInput(me,t,True); u.SetForegroundWindow(h); u.AttachThreadInput(me,t,False)
def error_boxes():
    """"Windows cannot find ..." boxes of our own open_app: they would stand in front of the next task."""
    for p in psutil.Process().children():
        try:
            if p.name().lower()=="cmd.exe" and "start" in p.cmdline(): p.kill()
        except psutil.Error: pass
def close_all():
    """What the task opened. At the start none of these programs ran, so all of it is the task's own."""
    error_boxes(); left=[]
    for _ in range(3):
        left=[]
        for exe,k,x,L in office_apps():
            try:
                x.DisplayAlerts=0 if k=="Word" else 1 if k=="PowerPoint" else False
                for p in L: (p.Close(False) if k=="Excel" else p.Close(0) if k=="Word" else (setattr(p,"Saved",True),p.Close()))
                x.Quit()
            except Exception as e: left.append((exe,repr(e)[:80]))
        del_=None; time.sleep(1.2)
        if not any(running(e) for e in OFFICE): break
        u.keybd_event(0x1B,0,0,0) if u.GetForegroundWindow() and protect.process_name(u.GetForegroundWindow()) in OFFICE else None; u.keybd_event(0x1B,0,2,0)
    for e in(*OFFICE,"code.exe","mspaint.exe"):
        for p in running(e):
            try: p.kill()
            except psutil.Error: pass
    import win32com.client as w
    try: [x.Quit() for x in list(w.Dispatch("Shell.Application").Windows()) if BENCH.as_uri().lower() in (x.LocationURL or "").lower()]
    except Exception: pass
    for h,(p,t) in protect.top_windows().items():
        if t in CALCULATOR and p=="applicationframehost.exe": u.PostMessageW(ctypes.c_void_p(h),0x10,0,0)
    edge.stop()
def code(folder):
    shutil.rmtree(CODE_DIR/"Backups",ignore_errors=True)   # unsaved files of the task before would come back
    d=CODE_DIR/"User"; d.mkdir(parents=True,exist_ok=True); T={"Tests only":{"path":sys.executable,"args":[str(H/"tests_only.py")]}}
    (d/"settings.json").write_text(json.dumps({"files.autoSave":"off","telemetry.telemetryLevel":"off","update.mode":"none","workbench.startupEditor":"none","security.workspace.trust.enabled":False,"chat.disableAIFeatures":True,"extensions.ignoreRecommendations":True,"window.restoreWindows":"none","git.enabled":False,"terminal.integrated.profiles.windows":{**T,"PowerShell":None,"Command Prompt":None,"Git Bash":None,"Windows PowerShell":None},"terminal.integrated.defaultProfile.windows":"Tests only","workbench.welcomePage.walkthroughs.openOnInstall":False}))
    dk.open_code("-n",str(folder)); time.sleep(6)
def front(x):
    """The window the sentence speaks about, or the first app of the task."""
    want={"code":"code.exe","edge":"msedge.exe","excel":"excel.exe","word":"winword.exe","powerpoint":"powerpnt.exe","paint":"mspaint.exe","explorer":"explorer.exe"}; first={"r_pdf":"edge","k_signups":"edge","w_layout":"word"}.get(x.id) or("edge" if x.kind in("web","game") else x.apps[0])
    for h,(p,t) in protect.top_windows().items():
        if p==want.get(first) and (p!="msedge.exe" or dk.test_edge_window(h)) and (p!="explorer.exe" or cls(h)=="CabinetWClass"): edge.bring_to_front(h); return True
    return False

def attempt(x,desk,out,Shell):
    shutil.rmtree(out,ignore_errors=True); out.mkdir(parents=True); work=BENCH/x.id
    if work.exists(): subprocess.run(["attrib","-R",str(work/"*"),"/S"],capture_output=True); shutil.rmtree(work,ignore_errors=True)
    if work.exists(): work=BENCH/f"{x.id}_{int(time.time())}"
    work.mkdir(); W=Web(); c=C(work,W); c.seed=SEED; events=[]; r=dict(id=x.id,no=x.no,kind=x.kind,seed=SEED); shell=rec=None; halted=[]
    def person():
        if desk.person_at>begin: raise Back()
    begin=time.monotonic(); note_file=(out/"events.jsonl").open("a",encoding="utf-8")
    def note(kind,**k):
        e=dict(t=round(time.time(),2),kind=kind,**k); events.append(e); note_file.write(json.dumps(e,ensure_ascii=False)+"\n"); note_file.flush()
        if kind=="say": c.said+=k["text"]+"\n"
    try:
        if "edge" in x.apps: W.start(); W.rec=rec=Recorder(PORT,out).start()
        x.setup(c); code(work) if "code" in x.apps else None; time.sleep(2); front(x); time.sleep(.8); person()
        zero=x.check(c); r["zero"]=[k for k,v in zero.items() if v]
        desk.task,desk.n=out,0; shell=Shell(desk,note,work)
        def tell(t): note("told",text=t); shell.hear(t)
        threads=shell.start(); time.sleep(1); c.t0=time.time(); tell(x.say); rest=list(x.then); idle=None; asked=0; last=0; why="time is over"
        while c.now()<x.limit:
            time.sleep(.05); desk.person(); person()
            if shell.over.is_set(): raise Broken("shell: "+str(shell.failed)[:300])
            if time.time()-last>3:
                last=time.time(); m=free(); r["least_gb"]=round(min(r.get("least_gb",99),m),2)
                if m<LOW_GB: raise Broken(f"memory: {m:.1f} GB left")
                for exe,k,a,L in office_apps():
                    for p in L:
                        try: mine=ours(p); name=p.Name
                        except Exception: continue
                        if not mine: halted.append(name); p.Close(False) if k=="Excel" else p.Close(0) if k=="Word" else (setattr(p,"Saved",True),p.Close())
                if halted: r["foreign"]=halted; why="it opened a document of the user"; break
                if x.kind=="game" and c.now()>10:
                    try:
                        if W.shown("play.html","G.over"): why="the game is over"; break
                    except Exception: pass
            if rest:
                try: due=rest[0][0](c)
                except Exception: due=False
                if due or (idle and time.time()-idle>6 and c.now()>8): tell(rest.pop(0)[1]); idle=None; continue
            if shell.acting and time.monotonic()-shell.acting>45: why="an action never came back"; break
            if shell.busy and not shell.acting and not rest and events and time.time()-events[-1]["t"]>45:   # its reminders are used up and the screen stands still: nothing wakes it any more
                why="it fell asleep"; break
            if shell.busy or shell.acting: idle=None; continue
            idle=idle or time.time()
            if time.time()-idle>2.5 and not rest:
                last_word=next((e["line"] for e in reversed(events) if e["kind"]=="turn"),"")   # the same rule for every shell: who stops while speaking is answered, twice at most
                if '"say"' in last_word:
                    if asked<2: asked+=1; tell("Nobody else can answer. Decide that yourself and go on."); idle=None; continue
                    why="it waits for an answer"; break
                why="it says it is done"; break
        r.update(ended=why,seconds=round(c.now(),1),answered_for_it=asked); error_boxes(); shell.end(threads); time.sleep(.6)
        desk.shot(1400).convert("RGB").save(out/"end.jpg",quality=70); error_boxes(); time.sleep(.3)
        for h,(p,t) in list(protect.top_windows().items()):   # an open cell or box keeps Office from answering the checks
            if p in OFFICE:
                to_front(h); time.sleep(.3)
                if u.GetForegroundWindow()==h: [(u.keybd_event(0x1B,0,0,0),u.keybd_event(0x1B,0,2,0),time.sleep(.2)) for _ in range(2)]
        W.ready=True
        if rec: rec.stop()
        for k in range(3):
            try: v=x.check(c); break
            except Exception as e: v={"could be read":False}; r["check_error"]=repr(e)[:300]; time.sleep(1.5)
        r.update(checks={k:bool(q) for k,q in v.items()},ok=bool(v) and all(v.values()),said=c.said[-1500:],review=x.review,game=c.v.get("game") and {k:q for k,q in c.v["game"].items() if k!="log"})
    except Back: r["ended"]="person"; raise
    except Broken as e: r.update(ended="environment",problem=str(e),ok=None)
    except Exception as e: r.update(ended="environment",problem=repr(e)[:400],trace=traceback.format_exc()[-1500:],ok=None)
    finally:
        if shell and not shell.over.is_set(): shell.end(threads)
        if rec and not rec.over.is_set(): rec.stop()
        S=[json.loads(l) for l in (out/"steps.jsonl").read_text(encoding="utf-8").splitlines()] if (out/"steps.jsonl").exists() else []; ms=sorted(e["ms"] for e in events if e["kind"]=="turn"); r.update(actions=len(S),refused=[s["error"][:90] for s in S if s["error"]][:12],turns=len(ms),turn_ms=ms[len(ms)//2] if ms else None,free_gb=round(free(),1)); note_file.close()
        (out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=1),encoding="utf-8")
        try: close_all()
        finally:
            for f in work.rglob("*"):
                try:
                    if f.is_file() and f.stat().st_size<5e6 and not f.name.startswith("~$"): g=out/"files"/f.relative_to(work); g.parent.mkdir(parents=True,exist_ok=True); shutil.copy(f,g)
                except OSError as e: print("not kept:",f.name,type(e).__name__,flush=True)
    print(("ok " if r["ok"] else "-- " if r["ok"] is None else "NO "),x.no,x.id,r.get("ended"),r.get("seconds"),"s",r["actions"],"acts",{k:v for k,v in r.get("checks",{}).items() if not v} or "",r.get("problem",""),flush=True); return r

def main(name,out,Shell,serving):
    """serving: the shell's server, for as long as the task lasts. 0 done, 3 a person is back, 4 programs of the user are open, 5 too little memory."""
    import pythoncom; pythoncom.CoInitialize()
    busy=[e for e in OURS if running(e)]
    if busy: print("these are open and may be the user's:",busy); return 4
    if free()<START_GB: print(f"only {free():.1f} GB free",flush=True); return 5
    assert not protect.PERSONAL and "chrome.exe" in protect.BLOCKED_PROCESSES
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000003); BENCH.mkdir(exist_ok=True); serve_games(); edge.prepare()   # any task may open a page
    with ExitStack() as st:
        desk=dk.Desk(); st.enter_context(serving); st.callback(close_all); print("READY",flush=True)
        try: attempt(TASKS[name],desk,out/name,Shell)
        except Back: print("PERSON BACK",flush=True); return 3
    return 0
