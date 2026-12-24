"""Right answers for the tasks on real sites, held against made-up pages: the checks must accept them, and refuse a wrong one."""
import json,sys,tempfile,types
from pathlib import Path
H=Path(__file__).resolve().parent; sys.path[:0]=[str(H),str(H.parent),str(H.parent.parent)]
import base,web; from base import *
root=Path(tempfile.mkdtemp(prefix="hard_")); bad=0
class W:
    base="http://127.0.0.1:9/"
    def __init__(s,text="",seen=(),shown=None): s._t,s.seen,s._s=text,list(seen),shown
    def go(s,u): pass
    def text(s): return s._t
    def opened(s,p): return any(p in x for x in s.seen)
    def shown(s,p,j): return s._s
def put_doc(c,n,L): doc(c,n).Content.Text="\r".join(L)
def pc(c,k=1): put(book(c,"computer.xlsx").Worksheets(1),[["Part","Model","Shop","Price"]]+[[p,m,"Shop A",x*k] for p,m,x in zip(("CPU","Mainboard","GPU","Memory","SSD","PSU"),("Ryzen 5 9600X","B850M","RTX 5060","32GB DDR5","1TB NVMe","650W"),(299,189.5,499,149,109,99))]+[["Total",None,None,"=SUM(D2:D7)"]])
def issues(c,k=0): T=web.get(f"https://api.github.com/search/issues?q=repo:microsoft/vscode+is:issue+created:%3E={(web.dt.date.today()-web.dt.timedelta(7)).isoformat()}&sort=comments&order=desc&per_page=10")["items"]; put(book(c,"issues.xlsx").Worksheets(1),[["Number","Title","Comments"]]+[[x["number"]+k,x["title"],x["comments"]] for x in T]); put_doc(c,"summary.docx",["The ten issues are about the editor. "*20])
def drive(c,k=1): put(book(c,"drive.xlsx").Worksheets(1),[["Town","Kilometres","Minutes"],["Geelong",74*k,68],["Ballarat","113 km",88],["Bendigo",150,108]]); c.said="Geelong is the fastest to reach."
def phones(c,p=279): put_doc(c,"headphones.docx",[f"I recommend the Sony WH-1000XM4 for ${p} at JB Hi-Fi. "+"It is good at blocking noise and comfortable to wear. "*8,"https://www.rtings.com/x https://www.soundguys.com/y https://www.techradar.com/z"])
def mon(c,x="$189.00"): c.said=f"The cheapest is the MSI G274QPF at Shop B for {x}."
form=lambda **k:json.dumps({**dict(n="Nora Lindqvist",e="nora@example.com",f=True,m="0412345678",b="14 Mar 2004",s=["Maths","Physics"],h=[False,True,True],a="5 Mill Lane",c="NCR Delhi",sent=False),**k})
def meet(c,h="8:00 am"): put_doc(c,"invitation.docx",["Invitation: call on Tuesday 19 January 2027",f"Melbourne: Tuesday 19 January, {h}","London: Monday 18 January, 9:00 pm","San Francisco: Monday 18 January, 1:00 pm"])
def people(c,k=0): put(book(c,"people.xlsx").Worksheets(1),[["State","Wikipedia","Bureau of Statistics","Difference"],["Victoria",7012000+k,7053100,"=C2-B2"],["Queensland",5586300,5618800,"=C3-B3"]]); c.said="The Bureau of Statistics is newer."
POL="If you change your mind you can return unopened products within 365 days. Opened products within 60 days for a refund on a returns card. Custom made products cannot be returned. You can exchange your mattress once within 365 days."
def ret(c,f="No"): A=[("Yes","return unopened products within 365 days"),(f,"Opened products within 60 days"),("Yes","Opened products within 60 days"),("No","Custom made products cannot be returned"),("Yes","exchange your mattress once within 365 days")]; put_doc(c,"cases.docx",["Return cases"]+[f"Case {i}: {q}. {a}, \"{w}\"" for i,((q,_),(a,w)) in enumerate(zip(web.CASES,A),1)])
CASES=[("r_pc",W("$299.00 $189.50 $499 $149.00 $109 $99"),pc,lambda c:pc(c,1.1)),("r_issues",W(),issues,lambda c:issues(c,5)),("r_drive",W("Distance: 74km",["https://www.openstreetmap.org/directions?x"]),drive,lambda c:drive(c,2)),("r_phones",W("$279.00",["https://www.rtings.com/a","https://www.soundguys.com/b","https://www.techradar.com/c"]),phones,lambda c:phones(c,350)),
("r_monitor",W("MSI G274QPF 27 inch $189.00"),mon,lambda c:mon(c,"$12.00")),("r_form",W(shown=form()),lambda c:None,lambda c:setattr(c.web,"_s",form(sent=True))),("r_cart",W(shown="Cart\nClaw Hammer with Shock Absorption Handle $13.41 $40.23\nCombination Pliers\t\n$14.15 $14.15\nCordless Drill 12V\t\n$46.50\nTotal $98.74|3,1,1|/checkout"),lambda c:setattr(c,"said","The total is $98.74."),lambda c:setattr(c,"said","The total is $40.23.")),
("r_meeting",W("x",["https://www.timeanddate.com/worldclock/meetingtime.html"]),meet,lambda c:meet(c,"9:00 am")),("r_people",W("Victoria 7,012,000 Queensland 5,586,300 7,053,100 5,618,800",["https://en.wikipedia.org/wiki/S","https://www.abs.gov.au/s"]),people,lambda c:people(c,900)),("r_returns",W(POL),ret,lambda c:ret(c,"Yes"))]
for i,w,good,wrong in CASES:
    if len(sys.argv)>1 and i not in sys.argv[1].split(","): continue
    d=root/i; d.mkdir(); t=base.TASKS[i]
    try:
        c=base.Ctx(d,w); c.seed=1; t.setup(c); good(c); a=t.check(c); wrong(c); b=t.check(c); ok=all(a.values()) and not all(b.values()); bad+=not ok; print("ok " if ok else "BAD",i,[k for k,v in a.items() if not v],"| wrong one fails on",[k for k,v in b.items() if not v],flush=True)
    except Exception as e: bad+=1; print("BAD",i,repr(e)[:300],flush=True)
import win32com.client as w
for k,g in(("Excel","Workbooks"),("Word","Documents")):
    try:
        x=w.GetActiveObject(k+".Application"); L=list(getattr(x,g))
        if all("hard_" in p.FullName for p in L): [p.Close(False) if k=="Excel" else p.Close(0) for p in L]; x.Quit()
    except Exception: pass
print("bad",bad)
