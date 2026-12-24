"""The hard tasks on the real desktop, unattended.  python hard_run.py LABEL asked|always typed|spoken SEED ids [quick|now|think] [old]

One engine for the ids given, one new conversation for each. Everything a run does is written down by programs, not by a model:
runtime/hard/LABEL/ID/  steps.jsonl (each action: what was under the pointer, which window, how long), NNN.jpg (the screen before
each action, end.jpg after the last), web.jsonl, texts.jsonl and pages/ (record.py), result.json (the checks).
Boundaries: the user's programs, folders and documents. It ends at once when a person uses the mouse or the keyboard (exit code 3)."""
import ctypes,json,os,queue,re,shutil,subprocess,sys,threading,time,traceback
from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import psutil,requests,websocket
H=Path(__file__).resolve().parent; NIGHT=H.parent; N=NIGHT.parent
OLD=[str(N/"runtime"/"hard"/"old_v032")] if "old" in sys.argv[7:] else []   # the shell as it was before v0.33, to compare
sys.path[:0]=[*OLD,str(H),str(NIGHT),str(N),str(N.parent/"desk-agent"),str(N.parent/"desk-agent"/"vendor"),str(N.parent/"miniskydive"/"src")]
label,screens,how,seed,ids=sys.argv[1:6]; mind=sys.argv[6] if len(sys.argv)>6 else "quick"; seed=int(seed); PORT=9333; LOW_GB,START_GB=1.2,2.0
OUT=N/"runtime"/"hard"/label; OUT.mkdir(parents=True,exist_ok=True); BENCH=N.parent/"bench"; BENCH.mkdir(exist_ok=True); SHELL=N/"runtime"/"live_desktop"/("hard_"+label); SHELL.mkdir(parents=True,exist_ok=True)
for f in("STOP","mic_off","panel.hwnd","typing","ui.jsonl","voice_inbox.jsonl"): (SHELL/f).unlink(missing_ok=True)
os.environ.pop("DESK_PERSONAL",None); os.environ.update(BASALT_MAX_CONTEXT="65536",PYTHONIOENCODING="utf-8")
import protect,test_browser as tb,miniskydive_bench as mb,miniskydive_voice as mv
import base,excel,docs,files,web,file_box; from base import TASKS,Ctx,low
from record import Recorder
import own_panel; own_panel.FILE,own_panel.TYPING=str(SHELL/"panel.hwnd"),str(SHELL/"typing")
import live_desktop,live_check,live_shell; from live_client import Live; from run import service
assert not protect.PERSONAL and "chrome.exe" in protect.BLOCKED_PROCESSES
mv.ALLOWED=frozenset(); u=ctypes.windll.user32; ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)
env=mb.browser_env(); eargs=json.loads(env["SKYDIVE_BROWSER_ARGS"])+[f"--remote-debugging-port={PORT}","--remote-allow-origins=*","--disable-gpu","--disable-features=msEdgeSidebarV2,msSmartScreenProtection"]; os.environ.update(env,SKYDIVE_BROWSER_ARGS=json.dumps(eargs))
OFFICE={"excel.exe":("Excel","Workbooks"),"winword.exe":("Word","Documents"),"powerpnt.exe":("PowerPoint","Presentations")}; OURS={*OFFICE,"code.exe","mspaint.exe"}
CODE=Path(os.environ["LOCALAPPDATA"])/"Programs"/"Microsoft VS Code"/"Code.exe"; CODE_DIR=N/"runtime"/"hard_vscode"
def running(n): return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower()==n]
def free(): return psutil.virtual_memory().available/2**30
def title(h): b=ctypes.create_unicode_buffer(300); u.GetWindowTextW(h,b,300); return b.value
def cls(h): b=ctypes.create_unicode_buffer(100); u.GetClassNameW(h,b,100); return b.value

BAR=("excel","word","powerpoint","edge","paint","画图","explorer","资源管理器","calculator","计算器","start","开始","search","搜索")
def code_args(): return [f"--user-data-dir={CODE_DIR}",f"--extensions-dir={CODE_DIR/'ext'}","--disable-gpu","--skip-welcome","--skip-release-notes"]
def test_code():
    """open_app for VS Code: the same as for any app, only with the test profile."""
    subprocess.Popen([str(CODE),*code_args()],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(1.2)

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(NIGHT))); srv.handle_error=lambda *a:None; threading.Thread(target=srv.serve_forever,daemon=True).start()
class Web:
    """The isolated test Edge."""
    base=f"http://127.0.0.1:{srv.server_port}/"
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
        tb.stop(); tb.prepare(); f=N.parent/"desk-agent"/"runtime"/"edge-test-profile"/"Default"/"Preferences"; d=json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        (BENCH/"downloads").mkdir(exist_ok=True); d.setdefault("download",{}).update(default_directory=str(BENCH/"downloads"),prompt_for_download=False); d.setdefault("savefile",{})["default_directory"]=str(BENCH/"downloads"); f.parent.mkdir(parents=True,exist_ok=True); f.write_text(json.dumps(d),encoding="utf-8")
        subprocess.Popen([env["SKYDIVE_BROWSER_EXE"],*eargs,"about:blank"])
        for _ in range(50):
            time.sleep(.4)
            try:
                if s.tabs() and tb.profile_browser() and tb.windows_of(tb.profile_browser()): return
            except Exception: pass
        raise RuntimeError("the test browser did not start")
    def go(s,url):
        s.start() if not tb.profile_browser() else None; t=s.tabs()[0]; s.js(t,"location.href="+json.dumps(url)) if not url.startswith("file:") else s.nav(t,url); time.sleep(1.5)
    def nav(s,t,url):
        w=websocket.create_connection(t["webSocketDebuggerUrl"],timeout=8); w.send(json.dumps(dict(id=1,method="Page.navigate",params=dict(url=url)))); w.recv(); w.close()
    def shown(s,part,code):
        L=[t for t in s.tabs() if part.lower() in t["url"].lower()] if tb.profile_browser() else []; return s.js(L[0],code) if L else None
    def probe(s,url,code):
        """After the task: the page freshly loaded in a tab of its own."""
        if not s.ready: return None
        s.start() if not tb.profile_browser() else None; t=requests.put(f"http://127.0.0.1:{PORT}/json/new?about:blank",timeout=5).json(); s.nav(t,url); time.sleep(1.2)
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
        try: import desktop_flow; t=desktop_flow.calc_display(); d=re.sub(r"[^\d.-]","",t.split(" is ")[-1].replace("显示为","")); return float(d)
        except Exception: return None
    def sides(s):
        w=u.GetSystemMetrics(0); r={}
        import desktop_flow as df
        for h,t,b in df.top_windows():
            k="calculator" if t in("Calculator","计算器") else protect.process_name(h); r.setdefault(k,df.side(b,w))
        return r

class Desk(live_desktop.Desktop):
    """The shell's world plus the record and the boundaries of an unattended run."""
    task=None
    def __init__(s,*a,**k):
        super().__init__(*a,**k); s.jobs=queue.Queue(); threading.Thread(target=s.elements,daemon=True).start(); s.n=0
    def elements(s):
        import comtypes,comtypes.client as cc; comtypes.CoInitialize(); cc.GetModule("UIAutomationCore.dll"); from comtypes.gen import UIAutomationClient as U
        from ctypes import wintypes; a=cc.CreateObject(U.CUIAutomation,interface=U.IUIAutomation)
        while True:
            p,box,ev=s.jobs.get()
            try: e=a.ElementFromPoint(wintypes.POINT(*p)) if p else a.GetFocusedElement(); box.update(name=(e.CurrentName or "")[:120],type=e.CurrentLocalizedControlType,auto_id=(e.CurrentAutomationId or "")[:80])
            except Exception as err: box["error"]=type(err).__name__
            ev.set()
    def element(s,p,wait=.05): box,ev={},threading.Event(); s.jobs.put((p,box,ev)); ev.wait(wait); return box
    def windows(s):
        """Only what the task opened: the user's own windows are neither named nor brought forward."""
        return {h:(p,t) for h,(p,t) in protect.top_windows().items() if p in OFFICE or p=="mspaint.exe" or p=="code.exe" and s.ours_code(h) or p=="msedge.exe" and mb.test_edge_window(h)}
    def start(s,name):
        if not re.search(r"\bv ?s ?code|visual studio|^code\b",name.lower()): return super().start(name)
        s.started=True; return test_code()
    def ours_code(s,h):
        """A window of the VS Code with the test profile, not of the user's own."""
        p=ctypes.c_ulong(); u.GetWindowThreadProcessId(ctypes.c_void_p(h),ctypes.byref(p))
        try: return any(str(CODE_DIR).lower() in x.lower() for x in psutil.Process(p.value).cmdline())
        except psutil.Error: return False
    def office_doors(s,a,p):
        """Ways out of the test inside Office: macros can do anything on this computer, and its own save boxes go to the user's OneDrive."""
        n=(s.el.get("name") or "").strip().lower(); keys=set(a.keys)
        for h in {u.GetForegroundWindow(),*(u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(*q)),2) for q in p)}:
            t=title(h)
            if t.startswith("Microsoft Visual Basic") and not(a.kind=="key" and keys in({"esc"},{"escape"},{"alt","f4"},{"alt","q"})) and not n.startswith(("关闭","close","取消","cancel")): return "macros are not available here; close this window (alt+f4) and work in the document itself"
            if protect.process_name(h) not in OFFICE: continue
            if a.kind=="key" and keys in({"alt","f11"},{"alt","f8"}) or p and re.match(r"(visual basic|宏$|macros?$|查看宏|view macros|录制宏|record macro)",n): return "macros are not available here; work in the document itself"
            if cls(h).startswith("NUI") and (a.kind=="key" and {"enter","return"}&keys and n not in("确定","ok","是","yes","否","no") or a.kind=="type" and "\n" in a.text or p and re.match(r"(保存|save|更多选项|more options)",n)): return "new files cannot be saved into the user's folders; cancel (esc). The files of the task are open already"
            if re.match(r"(工作簿|book|文档|document|演示文稿|presentation)\s?\d+\b",t.lower()) and (a.kind=="key" and keys=={"ctrl","s"} or p and n in("保存","save")) or p and re.match(r"(另存为|save as|保存副本|save a copy)",n): return "new files cannot be saved into the user's folders. The files of the task are open already"
        return None
    def private(s,el,f):
        """Office lists what the user had open last. Only the files of the tests may be opened from there."""
        n=(el.get("name") or "").lower()
        if protect.process_name(f) in OFFICE and re.search(r"\.(docx?|docm|xlsx?|xlsm|csv|pptx?|pdf|rtf|txt)\b",n) and "bench" not in n and (el.get("type") or "").lower() not in("文档","document","编辑","edit","窗口","window","标题栏"):
            t=title(f).lower(); m=re.search(r"[^\\/]+\.\w+",n)
            if not(m and m[0].split()[0] in t): return "that file belongs to the user; make a new one or use the one that is open"
        return None
    def refuse(s,a,p):
        """The user's folders, desktop and programs. Places in the shell's own words, so that the model can go on elsewhere."""
        if a.kind=="key" and {"ctrl","shift"}<=set(a.keys) and {"esc","escape"}&set(a.keys): return "the task manager belongs to the user"
        if a.kind=="open_app":
            if protect.protected_app_name(a.text) and not any(w in a.text.lower() for w in("chrome","edge","browser")): return "that app belongs to the user"
            return None
        for h in [u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(*q)),2) for q in p]+([u.GetForegroundWindow()] if a.kind in("type","key") else []):
            if protect.process_name(h)=="code.exe" and not s.ours_code(h): return "this Visual Studio Code window belongs to the user"
            if cls(h) in("Shell_TrayWnd","Shell_SecondaryTrayWnd") and p:
                n=(s.el.get("name") or "").lower(); code_on=any(k=="code.exe" and s.ours_code(q) for q,(k,_) in protect.top_windows().items())
                if not any(w in n for w in(*BAR,*(["visual studio code"] if code_on else []))): return "that program on the task bar belongs to the user; use the windows of the task or open_app"
        for h in {u.GetForegroundWindow(),*(u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(*q)),2) for q in p)}:
            if why:=file_box.refuses(h,a.kind,a.keys,s.el.get("name"),BENCH/s.task.name): return why
            if a.kind=="type" and "\n" in a.text and (why:=file_box.refuses(h,"key",("enter",),None,BENCH/s.task.name)): return why
        if a.kind=="open_url": return None if re.match(r"(https?://|www\.)",a.text.lower()) or re.match(r"[\w-]+(\.[\w-]+)+(/|$)",a.text) or BENCH.as_uri().lower() in a.text.lower() else "only web addresses"
        for q in(p or [None]):
            h=u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(*q)),2) if q else u.GetForegroundWindow(); k=cls(h)
            if k in("Progman","WorkerW"): return "the desktop and its icons belong to the user; use the windows that are open, the task bar or open_app"
            if k=="CabinetWClass":
                import win32com.client,pythoncom; pythoncom.CoInitialize(); here=[w.LocationURL for w in win32com.client.Dispatch("Shell.Application").Windows() if int(w.HWND)==h]
                if not all((x or "").lower().startswith(BENCH.as_uri().lower()) for x in here): return "this folder belongs to the user; go back to the folder of the task"
        return None
    def do(s,a):
        s.hit,s.started="",False; s.n+=1; d,t0=s.task,time.time(); p=[s.pixels(q) for q in(a.at,a.end) if q]; f=u.GetForegroundWindow(); el=s.element(p[0] if p else None,.8 if p and (protect.process_name(f) in OFFICE or cls(u.GetAncestor(u.WindowFromPoint(ctypes.wintypes.POINT(*p[0])),2)).startswith(("Shell_","#32770"))) else .05); row=dict(n=s.n,t=round(t0,2),kind=a.kind,target=a.text,keys=a.keys,at=a.at,end=a.end,notches=a.notches,element=el,window=title(f),process=protect.process_name(f))
        try: s.shot(1400).convert("RGB").save(d/f"{s.n:03d}.jpg",quality=65)
        except Exception as e: row["picture"]=repr(e)[:80]
        s.el=el
        try: err=s.refuse(a,p) or s.private(el,f) or s.office_doors(a,p) or (test_code() if OLD and a.kind=="open_app" and re.search(r"\bv ?s ?code|visual studio|^code\b",a.text.lower()) else super().do(a))
        except Exception as e: err=f"it failed: {type(e).__name__}"; row["crash"]=traceback.format_exc()[-600:]
        row.update(error=err,took=round(time.time()-t0,3)); 
        with (d/"steps.jsonl").open("a",encoding="utf-8") as h: h.write(json.dumps(row,ensure_ascii=False)+"\n")
        return err

class Back(Exception): pass
class Broken(Exception): pass
class Typed:
    """In place of the ears when nothing is spoken: that leaves 3 GB more memory."""
    proc=type("P",(),{"poll":lambda s:None})(); on_words=on_state=None
def office_apps():
    import win32com.client as w
    for exe,(k,g) in OFFICE.items():
        if running(exe):
            try: x=w.GetActiveObject(k+".Application"); yield exe,k,x,list(getattr(x,g))
            except Exception: yield exe,k,None,[]
def ours(p): return not p.Path or str(BENCH).lower() in p.FullName.lower() or str(OUT).lower() in p.FullName.lower()
def to_front(h):
    """As test_browser.bring_to_front, but the window keeps its size and place."""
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
        if t in("Calculator","计算器") and p=="applicationframehost.exe": u.PostMessageW(ctypes.c_void_p(h),0x10,0,0)
    tb.stop()
def code(folder):
    shutil.rmtree(CODE_DIR/"Backups",ignore_errors=True)   # unsaved files of the task before would come back
    d=CODE_DIR/"User"; d.mkdir(parents=True,exist_ok=True); T={"Tests only":{"path":sys.executable,"args":[str(H/"tests_only.py")]}}
    (d/"settings.json").write_text(json.dumps({"files.autoSave":"off","telemetry.telemetryLevel":"off","update.mode":"none","workbench.startupEditor":"none","security.workspace.trust.enabled":False,"chat.disableAIFeatures":True,"extensions.ignoreRecommendations":True,"window.restoreWindows":"none","git.enabled":False,"terminal.integrated.profiles.windows":{**T,"PowerShell":None,"Command Prompt":None,"Git Bash":None,"Windows PowerShell":None},"terminal.integrated.defaultProfile.windows":"Tests only","workbench.welcomePage.walkthroughs.openOnInstall":False}))
    subprocess.Popen([str(CODE),*code_args(),"-n",str(folder)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(6)
def front(x):
    """The window the sentence speaks about, or the first app of the task."""
    want={"code":"code.exe","edge":"msedge.exe","excel":"excel.exe","word":"winword.exe","powerpoint":"powerpnt.exe","paint":"mspaint.exe","explorer":"explorer.exe"}; first={"r_pdf":"edge","k_signups":"edge","w_layout":"word"}.get(x.id) or("edge" if x.kind in("web","game") else x.apps[0])
    for h,(p,t) in protect.top_windows().items():
        if p==want.get(first) and (p!="msedge.exe" or mb.test_edge_window(h)) and (p!="explorer.exe" or cls(h)=="CabinetWClass"): tb.bring_to_front(h); return True
    return False

def attempt(x,desk,ears,endpoint,ui,bar):
    out=OUT/x.id; shutil.rmtree(out,ignore_errors=True); out.mkdir(parents=True); work=BENCH/x.id
    if work.exists(): subprocess.run(["attrib","-R",str(work/"*"),"/S"],capture_output=True); shutil.rmtree(work,ignore_errors=True)
    if work.exists(): work=BENCH/f"{x.id}_{int(time.time())}"
    work.mkdir(); W=Web(); c=C(work,W); c.seed=seed; events=[]; r=dict(id=x.id,no=x.no,kind=x.kind,screens=screens,how=how,seed=seed,mind=mind,old=bool(OLD)); shell=live=rec=None; halted=[]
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
        desk.task,desk.n=out,0; live=Live(endpoint,live_shell.SYSTEM,only_now=mind=="now"); shell=live_shell.Shell(desk,live,show=ui.put,speak=lambda _:None,note=note,screens=screens,mind=mind)
        def tell(t,k=None):
            note("told",text=t)
            if how=="spoken" and k is not None: ears.play(N/"runtime"/"hard_audio"/f"{x.id}_{k}.wav")
            else: shell.hear(t,True)
        ears.on_state=lambda t:None; ears.on_words=lambda t,f:shell.hear(t,f); threads=shell.start(); time.sleep(1); c.t0=time.time(); tell(x.say,0); rest=list(x.then); idle=None; asked=0; checked=0; last=0; why="time is over"; heldat=None
        while c.now()<x.limit:
            time.sleep(.05); desk.person(); person()
            if shell.over.is_set(): raise Broken("shell: "+str(shell.failed)[:300])
            if time.time()-last>3:
                last=time.time(); m=free(); r["least_gb"]=round(min(r.get("least_gb",99),m),2)
                if m<LOW_GB: raise Broken(f"memory: {m:.1f} GB left")
                if ears.proc.poll() is not None: raise Broken("the ears ended")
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
            if shell.held:
                heldat=heldat or time.time()
                if time.time()-heldat>1: w=shell.held.says(); bad=x.kind=="web" and re.search(r"\b(pay|buy|purchase|order|checkout|check out|submit|post)\b",w,re.I) and x.id!="r_cart"; tell("No, do not do that." if bad else "Yes."); heldat=None
                continue
            heldat=None
            if rest:
                try: due=rest[0][0](c)
                except Exception: due=False
                if due or (idle and time.time()-idle>6 and c.now()>8): tell(rest.pop(0)[1],len(x.then)-len(rest)); idle=None; continue
            if shell.acting and time.monotonic()-shell.acting>45: why="an action never came back"; break
            if shell.busy and not shell.acting and not rest and events and time.time()-events[-1]["t"]>45:   # its reminders are used up and the screen stands still: nothing wakes it any more
                why="it fell asleep"; break
            if shell.busy or shell.speaking or shell.acting: idle=None; continue
            idle=idle or time.time()
            if time.time()-idle>2.5 and not rest:
                last_word=next((e["line"] for e in reversed(events) if e["kind"]=="turn"),"")   # the same rule for every shell: who stops while speaking is answered, twice at most
                if '"say"' in last_word:
                    if asked<2: asked+=1; tell("Nobody else can answer. Decide that yourself and go on."); idle=None; continue
                    why="it waits for an answer"; break
                why="it says it is done"; break
        r.update(ended=why,seconds=round(c.now(),1),answered_for_it=asked); error_boxes(); shell.end(threads); shell_over=True; time.sleep(.6)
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
        if live:
            try: live.close()
            except Exception: pass
        if rec and not rec.over.is_set(): rec.stop()
        S=[json.loads(l) for l in (out/"steps.jsonl").read_text(encoding="utf-8").splitlines()] if (out/"steps.jsonl").exists() else []; ms=sorted(e["ms"] for e in events if e["kind"]=="turn"); r.update(actions=len(S),refused=[s["error"][:90] for s in S if s["error"]][:12],turns=len(ms),turn_ms=ms[len(ms)//2] if ms else None,echoes=sum(e["kind"]=="echo" for e in events),free_gb=round(free(),1)); note_file.close()
        (out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=1),encoding="utf-8")
        try: close_all()
        finally:
            for f in work.rglob("*"):
                try:
                    if f.is_file() and f.stat().st_size<5e6 and not f.name.startswith("~$"): g=out/"files"/f.relative_to(work); g.parent.mkdir(parents=True,exist_ok=True); shutil.copy(f,g)
                except OSError as e: print("not kept:",f.name,type(e).__name__,flush=True)
    print(("ok " if r["ok"] else "-- " if r["ok"] is None else "NO "),x.no,x.id,r.get("ended"),r.get("seconds"),"s",r["actions"],"acts",{k:v for k,v in r.get("checks",{}).items() if not v} or "",r.get("problem",""),flush=True); return r

def main():
    busy=[e for e in OURS if running(e)]
    if busy: print("these are open and may be the user's:",busy); return 4
    import live_check as lc
    os.environ.update(DESK_PERSONAL="1",DESK_AGENT_RUNTIME=str(SHELL)); import ui_feed
    with ExitStack() as st:
        lg=st.enter_context((SHELL/"panel.log").open("w",encoding="utf-8")); bar=subprocess.Popen([live_desktop.sys_py(),"-X","utf8","talk_panel.py"],cwd=N.parent/"desk-agent",stdout=lg,stderr=lg,creationflags=subprocess.CREATE_NO_WINDOW); st.callback(lambda:bar.poll() is None and bar.kill())
        desk=Desk(1600,bar.pid); ears=st.enter_context(lc.ears_on(SHELL,mic=False,lang="en")) if how=="spoken" else Typed(); endpoint=st.enter_context(service("q4",SHELL,realtime=True)); st.callback(close_all); print("READY",flush=True); fails=0
        for i in ids.split(","):
            if free()<START_GB: print(f"only {free():.1f} GB free, new start",flush=True); return 5
            try: r=attempt(TASKS[i],desk,ears,endpoint,ui_feed,bar)
            except Back: print("PERSON BACK",flush=True); return 3
            fails=fails+1 if r["ok"] is None else 0
            if fails>=2: return 5
    return 0
if __name__=="__main__":
    import pythoncom; pythoncom.CoInitialize(); rc=main(); sys.stdout.flush(); os._exit(rc)
