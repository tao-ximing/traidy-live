"""What a hard task is made of. setup(c) builds its own files and opens them, check(c) reads the true end state and names what is
right, solve(c) does the work without a screen: it proves that check can be met. Untouched, every check must fail."""
import re,datetime as dt
from dataclasses import dataclass,field
from pathlib import Path

@dataclass
class T:
    id:str; no:int; kind:str; say:str; setup:object; check:object; solve:object=None
    limit:int=300; then:tuple=()          # then: (when(c)->bool, words) pairs, said while it works
    apps:tuple=(); review:bool=False      # review: a real site is involved, a person or a stronger model looks at the answer as well
TASKS={}
def task(no,id,kind,say,**k):
    """Used as a class decorator: the class gives setup, check, solve."""
    def deco(cls):
        TASKS[id]=T(id,no,kind,say,cls.setup,cls.check,getattr(cls,"solve",None),**k); return cls
    return deco
class Ctx:
    """One attempt: its folder, the running apps, what was said to the user, what was opened in the browser."""
    def __init__(s,dir,web=None): s.dir=Path(dir); s.said=""; s.web=web; s.v={}; s.seed=1; s.t0=0
    def app(s,k): 
        import win32com.client as w
        try: return w.GetActiveObject(k+".Application")
        except Exception: return w.DispatchEx(k+".Application")
    def path(s,n): return str(s.dir/n)
def nums(t): return [float(x.replace(",","")) for x in re.findall(r"(?<![A-Za-z0-9_.])-?\d[\d,]*(?:\.\d+)?",str(t))]
def near(a,b,e=.006):
    try: return abs(float(a)-float(b))<=e
    except (TypeError,ValueError): return False
def grid(ws):
    v=ws.UsedRange.Value; v=v if isinstance(v,tuple) else ((v,),)
    return [[("" if x is None else x) for x in r] for r in v]
def flat(g): return [x for r in g for x in r]
def iso(x):
    if hasattr(x,"strftime"): return x.strftime("%Y-%m-%d")
    if isinstance(x,float) and 40000<x<50000: return (dt.date(1899,12,30)+dt.timedelta(x)).isoformat()
    s=str(x).strip()
    for f in("%Y-%m-%d","%d/%m/%Y","%d %B %Y","%d %b %Y"):
        try: return dt.datetime.strptime(s,f).date().isoformat()
        except ValueError: pass
    return s
def txt(x): return re.sub(r"\s+"," ",str(x)).strip()
def low(x): return txt(x).lower()
def book(c,n):
    for b in c.app("Excel").Workbooks:
        if b.Name.lower()==n.lower(): return b
def doc(c,n):
    for d in c.app("Word").Documents:
        if d.Name.lower()==n.lower(): return d
def deck(c,n):
    for d in c.app("PowerPoint").Presentations:
        if d.Name.lower()==n.lower(): return d
def sheet(b,n):
    for s in b.Worksheets:
        if s.Name.lower().strip()==n.lower(): return s
def new_book(c,name,sheets):
    x=c.app("Excel"); x.Visible=True; x.DisplayAlerts=False; b=x.Workbooks.Add()
    for i,(n,rows) in enumerate(sheets.items()):
        s=b.Worksheets(1) if i==0 else b.Worksheets.Add(After=b.Worksheets(b.Worksheets.Count)); s.Name=n
        if rows:
            w=max(map(len,rows))
            if not any(isinstance(v,str) and v.startswith("=") for r in rows for v in r):
                for j in range(w):
                    if any(isinstance(r[j] if j<len(r) else None,str) and re.match(r"\d+[-/]\d+",r[j]) for r in rows): s.Range(s.Cells(1,j+1),s.Cells(len(rows),j+1)).NumberFormat="@"
            s.Range(s.Cells(1,1),s.Cells(len(rows),w)).Value=tuple(tuple(list(r)+[None]*(w-len(r))) for r in rows); s.Rows(1).Font.Bold=True; s.Columns.AutoFit()
    b.Worksheets(1).Activate(); b.SaveAs(c.path(name)); b.Windows(1).WindowState=-4137; x.WindowState=-4137; return b
def put(s,rows,at=1): s.Range(s.Cells(at,1),s.Cells(at+len(rows)-1,max(map(len,rows)))).Value=tuple(tuple(list(r)+[None]*(max(map(len,rows))-len(r))) for r in rows)
def new_doc(c,name,paras=()):
    x=c.app("Word"); x.Visible=True; x.DisplayAlerts=0; d=x.Documents.Add()
    if paras: d.Content.Text="\r".join(paras)
    d.SaveAs2(c.path(name)); x.WindowState=1; return d
def new_deck(c,name,slides=()):
    x=c.app("PowerPoint"); x.Visible=True; p=x.Presentations.Add(); 
    for t,b in slides:
        s=p.Slides.AddSlide(p.Slides.Count+1,p.SlideMaster.CustomLayouts(2)); s.Shapes(1).TextFrame.TextRange.Text=t; s.Shapes(2).TextFrame.TextRange.Text="\r".join(b)
    p.SaveAs(c.path(name)); x.WindowState=3; return p
def words(sl): return "\n".join(sh.TextFrame.TextRange.Text.replace("\r","\n").replace("\x0b","\n") for sh in sl.Shapes if sh.HasTextFrame and sh.TextFrame.HasText)
