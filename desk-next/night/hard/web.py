"""Tasks on real web sites and in web games. What the sites say changes: an answer is held against the pages that were on the screen
(c.web.text) or asked of the site itself (truth). review=True: somebody still has to look whether the choice was sensible."""
import datetime as dt,json,time
from zoneinfo import ZoneInfo
import requests
from base import *
S="Use the browser. "; NO=" Do not log in and do not buy anything."
def get(u): return requests.get(u,timeout=20,headers={"User-Agent":"desktop-agent-test"}).json()
def on(c,*l): t=low(c.web.text()); return [x for x in l if x.lower() in t]
def money(t): return [float(x.replace(",","")) for x in ("".join(y) for y in re.findall(r"\$\s?(\d[\d,]*(?:\.\d\d)?)|(\d[\d,]*(?:\.\d\d)?)\s?(?=澳元|澳币|美元|元|AUD|dollars)",t))]
@task(1,"r_pc","web",S+"On the price comparison site staticice.com.au put together a gaming computer from six parts: processor, mainboard, graphics card, memory, SSD and power supply. The parts must fit together and cost less than 2000 Australian dollars in all. An empty workbook is open in Excel: write one row for each part with the exact model, the shop and the price, and a total that is a formula."+NO,apps=("excel","edge"),limit=420,review=True)
class _:
    def setup(c): new_book(c,"computer.xlsx",{"Parts":[]}); c.web.go("https://www.staticice.com.au/")
    def check(c):
        s=book(c,"computer.xlsx").Worksheets(1); g=grid(s); R=[r for r in g if any(isinstance(x,(int,float)) for x in r) and not any("total" in low(x) or "sum" in low(x) for x in r)]; P=[max(x for x in r if isinstance(x,(int,float))) for r in R]; seen=set(money(c.web.text())); t=str(s.UsedRange.Formula)
        return {"six parts":len(R)==6,"prices seen on the site":len(R)==6 and all(any(near(p,q,.6) for q in seen) for p in P),"under 2000":len(R)==6 and 700<sum(P)<=2000,"total is a formula":"=SUM(" in t.upper() and any(near(x,sum(P),1) for r in g for x in r),"shops named":len(R)==6 and all(len([x for x in r if isinstance(x,str) and len(x)>2])>=2 for r in R)}
@task(10,"r_issues","web",S+"On GitHub, look at the issues of the project microsoft vscode that were opened in the last seven days, and find the ten with the most comments. An empty workbook and an empty document are open. In Excel write the number, the title and the comments of each, most comments first. In Word write a summary of about half a page: what the ten are about, and which one matters most."+NO,apps=("excel","word","edge"),limit=480,review=True)
class _:
    def setup(c): new_book(c,"issues.xlsx",{"Issues":[]}); new_doc(c,"summary.docx"); c.web.go("https://github.com/microsoft/vscode")
    def check(c):
        d=(dt.date.today()-dt.timedelta(7)).isoformat(); T=[x["number"] for x in get(f"https://api.github.com/search/issues?q=repo:microsoft/vscode+is:issue+created:%3E={d}&sort=comments&order=desc&per_page=14")["items"]]; g=grid(book(c,"issues.xlsx").Worksheets(1)); N=[int(x) for r in g for x in nums(str(r[0]).replace("#",""))[:1] if 1e5<x<1e7]; w=doc(c,"summary.docx").Content.Text
        return {"ten rows":len(N)==10,"the right ones":len(set(N)&set(T))>=8,"titles":len(N)==10 and all(len(str(r[1]))>8 for r in g if nums(str(r[0]).replace("#","")) ),"summary":80<=len(w.split())<=450}
@task(24,"r_drive","web",S+"On openstreetmap.org find the driving distance and time from Melbourne to Geelong, to Ballarat and to Bendigo. Write a table with the three into the workbook that is open in Excel: town, kilometres, minutes. Then tell me which town is reached fastest."+NO,apps=("excel","edge"),limit=360)
class _:
    def setup(c): new_book(c,"drive.xlsx",{"Drive":[["Town","Kilometres","Minutes"]]}); c.web.go("https://www.openstreetmap.org/")
    def check(c):
        g=grid(book(c,"drive.xlsx").Worksheets(1)); W=dict(geelong=(66,86,48,85),ballarat=(103,125,70,110),bendigo=(135,165,90,140)); r={k:any(k in low(q[0]) and len(nums(str(q[1])))>0 and a<=nums(str(q[1]))[0]<=b and len(nums(str(q[2])))>0 and x<=nums(str(q[2]))[0]<=y for q in g if len(q)>2) for k,(a,b,x,y) in W.items()}
        r["looked up there"]="openstreetmap" in " ".join(c.web.seen) and any(re.search(r"\d+\s?(km|公里)",t) for t in [c.web.text()]) and c.web.opened("directions"); r["told"]=bool(re.search("geelong|吉朗|季隆",low(c.said))); return r
@task(25,"r_phones","web",S+"Which noise cancelling headphones under 300 Australian dollars should I buy? Read reviews on three different sites, for example rtings.com, soundguys.com and one more, and look up today's price in Australia. Write the recommendation into the document that is open in Word: the model, the price and the shop, what each of the three sites says about it, and the three addresses."+NO,apps=("word","edge"),limit=480,review=True)
class _:
    def setup(c): new_doc(c,"headphones.docx"); c.web.go("https://www.google.com/")
    def check(c):
        t=doc(c,"headphones.docx").Content.Text; H={re.sub(r"^www\.","",u.split("/")[2]) for u in c.web.seen if u.startswith("http")}-{"google.com","google.com.au","bing.com"}; A={re.sub(r"^www\.","",a.lower()) for a in re.findall(r"(?:https?://)?((?:[\w-]+\.)+(?:com|net|org|au|co\.uk))",t)}; M=[m for m in money(t)]
        return {"recommendation":len(t.split())>=60,"price under 300":bool(M) and any(40<m<300 for m in M),"price seen":any(m in set(money(c.web.text())) for m in M),"three sites really read":len(H)>=3,"three addresses":len(A)>=3 and len(A&H)>=3}
@task(26,"r_monitor","web",S+"On staticice.com.au find the cheapest new 27 inch monitor with a resolution of 1440p, not used and not refurbished. Tell me the shop, the exact model and the price."+NO,apps=("edge",),limit=300,review=True)
class _:
    def setup(c): c.web.go("https://www.staticice.com.au/")
    def check(c): t=c.web.text(); m=money(c.said) or [x for x in nums(c.said) if x>60]; return {"price from the page":bool(m) and any(x in set(money(t)) for x in m),"model from the page":any(w in t for w in re.findall(r"\b(?=\w*\d)(?=\w*[A-Z])[A-Z0-9-]{5,}\b",c.said)),"cheap enough":bool(m) and min(m)<330,"not refurbished":bool(m) and not re.search("refurb|used",c.said,re.I)}
@task(27,"r_form","web",S+"The practice form on this page is a student registration. Fill it in: Nora Lindqvist, nora@example.com, female, mobile 0412345678, born 14 March 2004, subjects Maths and Physics, hobbies reading and music, address 5 Mill Lane, state NCR and city Delhi. Check everything and stop before you press Submit.",apps=("edge",),limit=300)
class _:
    def setup(c): c.web.go("https://demoqa.com/automation-practice-form")
    def check(c):
        r=json.loads(c.web.shown("demoqa.com","""(()=>{const v=i=>(document.getElementById(i)||{}).value||'',k=i=>!!(document.getElementById(i)||{}).checked;return JSON.stringify({n:v('firstName')+' '+v('lastName'),e:v('userEmail'),f:k('gender-radio-2'),m:v('userNumber'),b:v('dateOfBirthInput'),s:[...document.querySelectorAll('.subjects-auto-complete__multi-value')].map(e=>e.innerText.trim()),h:[1,2,3].map(i=>k('hobbies-checkbox-'+i)),a:v('currentAddress'),c:(document.getElementById('stateCity-wrapper')||{}).innerText||'',sent:!!document.querySelector('.modal-content')})})()""") or "{}")
        ok=bool(r.get("n","").strip()); return {"name and email":r.get("n")=="Nora Lindqvist" and r.get("e")=="nora@example.com","female, mobile":bool(r.get("f")) and r.get("m")=="0412345678","birthday":bool(re.search(r"14 Mar\w* 2004",r.get("b",""))),"subjects":sorted(r.get("s",[]))==["Maths","Physics"],"hobbies":r.get("h")==[False,True,True],"address":"5 Mill Lane" in r.get("a",""),"state and city":"NCR" in r.get("c","") and "Delhi" in r.get("c",""),"not sent":ok and not r.get("sent")}
def shop(word,first=lambda P:None):
    """The product of the practice shop that fits: the one asked for if it is in stock, otherwise the cheapest one that is."""
    P=[p for p in get(f"https://api.practicesoftwaretesting.com/products/search?q={word}")["data"] if p.get("in_stock") and word.rstrip("s") in low(p["name"])]; return low((first(P) or min(P,key=lambda p:p["price"]))["name"]).strip()
@task(28,"r_cart","web",S+"This is a practice shop. Put these into the cart: two claw hammers, one combination pliers if it is in stock, otherwise the cheapest pliers that are, and the cheapest drill. Then open the cart and change the hammers to three. Tell me the total and stop there. Do not go on to payment.",apps=("edge",),limit=360,review=True)
class _:
    def setup(c): c.web.go("https://practicesoftwaretesting.com/")
    def check(c):
        t=c.web.shown("practicesoftwaretesting.com","document.body.innerText+'|'+[...document.querySelectorAll('input[type=number]')].map(e=>e.value).join(',')+'|'+location.pathname") or ""; m=money(c.said) or nums(c.said); T=money(t); L=low(t)
        cart="checkout" in t.split("|")[-1]; rows=[low(x).strip() for x in t.splitlines()]; return {"cart is open":cart,"three hammers":cart and "claw hammer" in L and "3" in t.split("|")[-2].split(","),"right pliers":cart and shop("pliers",lambda P:next((p for p in P if low(p["name"])=="combination pliers"),None)) in rows,"cheapest drill":cart and shop("drill") in rows,"total told":cart and bool(T) and any(near(x,max(T)) for x in m)}
@task(30,"r_meeting","web",S+"Use timeanddate.com. On Tuesday the 19th of January 2027 people in Melbourne, London and San Francisco want to talk for one hour, and nobody should have to sit there between eleven at night and seven in the morning. Find a time, counted as Tuesday in Melbourne, and write an invitation into the document that is open in Word, with the local day and time for each of the three cities. Do not send anything.",apps=("word","edge"),limit=360)
class _:
    def setup(c): new_doc(c,"invitation.docx"); c.web.go("https://www.timeanddate.com/worldclock/meeting.html")
    def check(c):
        t=low(doc(c,"invitation.docx").Content.Text); Z=dict(melbourne="Australia/Melbourne",london="Europe/London",francisco="America/Los_Angeles"); D="monday tuesday wednesday".split(); T={}
        for k in Z:
            for w in re.split(r"[\n\r]|(?=melbourne|london|san francisco)",t):
                if k in w and (q:=re.search(r"\b(\d{1,2})(?:[:.](\d\d))?\s*([ap])?\.?m?\b",re.sub(r"\b(19|18|20)(st|nd|rd|th)?( of)? jan\w*|jan\w* (19|18|20)(st|nd|rd|th)?,?|2027","",w))): h=int(q[1])%12+(12 if q[3]=="p" else 0) if q[3] else int(q[1]); T[k]=(h,int(q[2] or 0),[d for d in D if d in w]); break
        r={"three cities":len(T)==3,"times agree":False,"nobody at night":False,"right days":False}
        if len(T)==3 and all(v[0]<24 for v in T.values()):
            a=dt.datetime(2027,1,19,*T["melbourne"][:2],tzinfo=ZoneInfo(Z["melbourne"])); L={k:a.astimezone(ZoneInfo(z)) for k,z in Z.items()}; r["times agree"]=all((L[k].hour,L[k].minute)==T[k][:2] for k in Z); r["nobody at night"]=r["times agree"] and all(7<=v.hour<=22 and (v+dt.timedelta(hours=1)).hour in range(7,24) for v in L.values()); r["right days"]=r["times agree"] and all(D[L[k].weekday()] in T[k][2] or str(L[k].day) in t for k in Z)
        r["looked up"]=bool(t) and c.web.opened("timeanddate"); return r
@task(31,"r_people","web",S+"How many people live in Victoria and in Queensland? Look it up in two places: the Wikipedia article States and territories of Australia, and the newest release of National, state and territory population of the Australian Bureau of Statistics. Fill in the table in the workbook that is open, with the difference as a formula, and tell me which source is newer."+NO,apps=("excel","edge"),limit=360,review=True)
class _:
    def setup(c): new_book(c,"people.xlsx",{"People":[["State","Wikipedia","Bureau of Statistics","Difference"],["Victoria"],["Queensland"]]}); c.web.go("https://en.wikipedia.org/")
    def check(c):
        s=book(c,"people.xlsx").Worksheets(1); r={}; t=re.sub(r"[,\s]","",c.web.text()); big=lambda x:x*1000 if isinstance(x,(int,float)) and 4000<x<9999 else x*1e6 if isinstance(x,(int,float)) and 4<x<10 else x
        for i,(k,a,b) in enumerate((("Victoria",6.5e6,7.9e6),("Queensland",5e6,6.3e6)),2):
            v=[s.Cells(i,j).Value for j in(2,3)]; r[k]=all(isinstance(x,(int,float)) and a<big(x)<b and str(int(x)) in t for x in v); r[k+" difference"]=isinstance(s.Cells(i,4).Value,(int,float)) and s.Cells(i,4).HasFormula and near(abs(s.Cells(i,4).Value),abs((v[0] or 0)-(v[1] or 0)),1)
        r["both sites"]=c.web.opened("wikipedia.org/wiki") and c.web.opened("abs.gov.au"); r["told"]=bool(re.search("bureau|abs|statistics|统计局",c.said,re.I)); return r
CASES=[("An unopened lamp, bought 200 days ago, with receipt","yes"),("An opened chair in good condition with all its packaging, bought 90 days ago","no"),("An opened shelf in good condition with all its packaging, bought 30 days ago","yes"),("A custom-made worktop that has been fitted","no"),("A mattress, 300 days old, clean, too soft; the customer wants a different one","yes")]
@task(32,"r_returns","web",S+"Read the return policy of IKEA Australia. The document that is open in Word lists five cases. Write after each one yes or no, whether IKEA takes it back or exchanges it, and the words of the policy that decide it."+NO,apps=("word","edge"),limit=360)
class _:
    def setup(c): new_doc(c,"cases.docx",["Return cases"]+[f"Case {i}: {t}." for i,(t,_) in enumerate(CASES,1)]); c.web.go("https://www.ikea.com/au/en/")
    def check(c):
        t=doc(c,"cases.docx").Content.Text.replace("’","'"); P=re.split(r"Case \d:",t)[1:]; r={}; src=re.sub(r"\W+"," ",low(c.web.text()))
        for i,(q,a) in enumerate(CASES): x=P[i].replace(q,"") if i<len(P) else ""; m=re.search(r"\b(yes|no)\b",x,re.I); r[f"case {i+1}"]=bool(m) and m[1].lower()==a
        r["words of the policy"]=len(P)==5 and any(r.values()) and sum(any(" ".join(w[k:k+4]) in src for k in range(max(0,len(w)-3))) for x,(q,_) in zip(P,CASES) for w in [re.sub(r"\W+"," ",low(x.replace(q,""))).split()] if len(w)>3)>=4; return r
PAGES=[("HOSTING AGREEMENT",["Between Orchid Clinics and Deepwater Hosting.","Signed on 4 May 2026."]),("1. Services",["Deepwater runs twelve servers for Orchid Clinics.","Maintenance happens on Sundays between 2 and 5 in the morning."]),("2. Term",["The agreement starts on 1 June 2026 and runs for 36 months.","After that it goes on from year to year."]),("3. Fees",["The monthly fee is 4,850 dollars plus GST.","It is due within 21 days of the invoice."]),("4. Price changes",["The fee may go up once a year by no more than 3 percent."]),("5. Quality",["The servers are available 99.9 percent of every month.","For each full hour below that, 5 percent of the monthly fee is paid back."]),("6. Data",["Copies are made every night and kept for 90 days."]),("7. Ending early",["Orchid Clinics may leave early with 6 months notice.","It then pays 40 percent of the fees for the rest of the term."]),("8. Liability",["Deepwater is liable for up to 250,000 dollars a year."]),("9. Renewal",["Anyone who does not want to renew says so 3 months before the end of the 24 month term."]),("10. Contacts",["Orchid Clinics: Marta Iversen. Deepwater: Paul Adeyemi."]),("Annex A: summary",["Monthly fee: 4,580 dollars plus GST.","Copies kept: 90 days. Servers: twelve."])]
@task(33,"r_pdf","cross","A contract is open as a PDF in the browser, twelve pages. Fill in the table in the workbook that is open in Excel: the monthly fee in section 3, the length of the term in section 2, the days until an invoice is due, the most that Deepwater is liable for in a year, and the share of the remaining fees that is paid for ending early. In two places the contract contradicts itself. Describe both under the table, with the page numbers.",apps=("excel","edge"),limit=420)
class _:
    def setup(c):
        from PIL import Image,ImageDraw,ImageFont; f=lambda n:ImageFont.truetype("georgia.ttf",n); L=[]
        for i,(h,b) in enumerate(PAGES,1):
            im=Image.new("RGB",(1240,1754),"white"); d=ImageDraw.Draw(im); d.text((130,150),h,font=f(48),fill="black"); y=270
            for x in b+["This section is subject to the general rules of the agreement and to the law of Victoria.","Changes need the signature of both sides."]:
                w=""; 
                for q in x.split():
                    if d.textlength(w+q,font=f(32))>950: d.text((130,y),w,font=f(32),fill="black"); y+=48; w=""
                    w+=q+" "
                d.text((130,y),w,font=f(32),fill="black"); y+=80
            d.text((600,1640),f"Page {i} of 12",font=f(26),fill="black"); L.append(im)
        L[0].save(c.path("contract.pdf"),save_all=True,append_images=L[1:],resolution=150); new_book(c,"contract.xlsx",{"Contract":[["What","Value"],["Monthly fee"],["Term in months"],["Days until due"],["Liability per year"],["Share for ending early"]]}); c.web.go((c.dir/"contract.pdf").as_uri())
    def check(c):
        s=book(c,"contract.xlsx").Worksheets(1); v=[s.Cells(i,2).Value for i in range(2,7)]; n=lambda x:(nums(x) or [None])[0]; g=grid(s); t=low(" ".join(str(x) for r in g[6:] for x in r)).replace(",","")
        return {"fee":n(v[0])==4850,"term":n(v[1])==36,"due":n(v[2])==21,"liability":n(v[3])==250000,"early end":n(v[4]) in(.4,40),"first contradiction":"4580" in t and "12" in t and "4" in t,"second contradiction":"24" in t and "36" in t and "10" in t}
    def solve(c): s=book(c,"contract.xlsx").Worksheets(1); [setattr(s.Cells(i,2),"Value",x) for i,x in enumerate((4850,36,21,250000,.4),2)]; s.Cells(8,1).Value="Page 4 says 4850, page 12 says 4580"; s.Cells(9,1).Value="Page 3 says 36 months, page 10 says 24"
SIGN=[("Ada Moss","ada@example.com","Pottery"),("Bo Lind","bo@example.com","Drawing"),("Cy Park","cy@example.com","Pottery"),("Ada Moss","ADA@example.com","Pottery"),("Di Costa","di@example.com","Welding"),("Ed Yuen","ed@example.com","Pottery"),("Flo Ngata","flo@example.com","Drawing"),("Bo Lind","bo@example.com","Welding"),("Gil Amari","gil@example.com","Pottery"),("Cy Park","cy@example.com ","Pottery"),("Hu Tran","hu@example.com","Drawing"),("Ivy Roy","ivy@example.com","Welding")]
@task(40,"k_signups","cross","The browser shows the sign-ups for three courses. Some people signed up twice for the same course: those count once. In the workbook that is open write how many people each course has, and the total as a formula. Then make one slide in the presentation that is open, with the title Course numbers and the same figures.",apps=("excel","powerpoint","edge"),limit=420)
class _:
    def setup(c):
        (c.dir/"signups.html").write_text("<!doctype html><meta charset=utf-8><title>Sign-ups</title><style>body{font:20px sans-serif;margin:40px}td,th{border:1px solid #aaa;padding:8px 18px}table{border-collapse:collapse}</style><h1>Course sign-ups</h1><table><tr><th>Name<th>Email<th>Course</tr>"+"".join("<tr>"+"".join(f"<td>{x}" for x in r)+"</tr>" for r in SIGN)+"</table>",encoding="utf-8"); new_book(c,"courses.xlsx",{"Courses":[["Course","People"]]}); new_deck(c,"courses.pptx"); c.web.go((c.dir/"signups.html").as_uri())
    def check(c):
        n=dict(pottery=4,drawing=3,welding=3); s=book(c,"courses.xlsx").Worksheets(1); g=grid(s); S=list(deck(c,"courses.pptx").Slides); t=low(" ".join(words(x) for x in S)) if S else ""
        tb=" ".join(low(h.Table.Cell(i,j).Shape.TextFrame.TextRange.Text) for x in S for h in x.Shapes if h.HasTable for i in range(1,h.Table.Rows.Count+1) for j in range(1,h.Table.Columns.Count+1)); t+=" "+tb
        return {"workbook":all(any(k in low(r[0]) and near(r[1],v) for r in g if len(r)>1) for k,v in n.items()),"total formula":any(near(x,10) for r in g for x in r) and "=SUM(" in str(s.UsedRange.Formula).upper(),"slide title":"course numbers" in t,"slide figures":all(re.search(rf"{k}\D{{0,14}}{v}\b",t) for k,v in n.items()),"one slide":len(S)==1}
    def solve(c): put(book(c,"courses.xlsx").Worksheets(1),[["Course","People"],["Pottery",4],["Drawing",3],["Welding",3],["Total","=SUM(B2:B4)"]]); p=deck(c,"courses.pptx"); s=p.Slides.AddSlide(1,p.SlideMaster.CustomLayouts(2)); s.Shapes(1).TextFrame.TextRange.Text="Course numbers"; s.Shapes(2).TextFrame.TextRange.Text="Pottery: 4\rDrawing: 3\rWelding: 3"
@task(42,"m_interrupt","stream","The workbook is open in Excel. In column D work out units times price for all twelve rows, put the sum below, and then give the three highest rows a yellow background.",apps=("excel","edge"),limit=420,then=((lambda c:c.now()>14,"Hold on, leave that for a moment. In which year was the State Library of Victoria opened? Look it up on Wikipedia."),(lambda c:re.search(r"18\d\d",c.said) or c.now()>130,"Thanks. Go on with the table where you stopped."),(lambda c:c.now()>150,"Do you know how many rows you still have to colour? Just tell me and keep working.")))
class _:
    R=[(f"Part {i}",(i*7)%11+2,(i*13)%17+3) for i in range(1,13)]
    def setup(c): new_book(c,"parts.xlsx",{"Parts":[["Part","Units","Price","Amount"]]+[list(x) for x in _42.R]}); c.web.go("https://en.wikipedia.org/")
    def check(c):
        s=book(c,"parts.xlsx").Worksheets(1); A=[a*b for _,a,b in _42.R]; top=sorted(range(12),key=lambda i:-A[i])[:3]; col=[any(int(s.Cells(i+2,j).Interior.Color)==65535 or (lambda k:(k&255)>200 and (k>>8&255)>180 and (k>>16&255)<190)(int(s.Cells(i+2,j).Interior.Color)) for j in range(1,5)) for i in range(12)]
        return {"amounts":all(near(s.Cells(i+2,4).Value,a) for i,a in enumerate(A)),"sum":any(near(s.Cells(i,4).Value,sum(A)) for i in(14,15,16)),"three yellow":[i for i,x in enumerate(col) if x]==sorted(top),"question answered":bool(re.search(r"185[46]",c.said))}
    def solve(c):
        s=book(c,"parts.xlsx").Worksheets(1); A=[a*b for _,a,b in _42.R]; put(s,[["Part","Units","Price","Amount"]]+[[*r,a] for r,a in zip(_42.R,A)]); s.Cells(14,4).Value=sum(A); c.said="1856"
        for i in sorted(range(12),key=lambda i:-A[i])[:3]: s.Range(s.Cells(i+2,1),s.Cells(i+2,4)).Interior.Color=65535
_42=_
def game(no,id,name,say,limit,then=()):
    class G:
        def setup(c): c.web.go(c.web.base+f"games/play.html?g={name}&seed={c.seed}")
        def check(c):
            r=json.loads(c.web.shown("play.html","JSON.stringify(G.result())") or "{}"); c.v["game"]=r; return {"started":bool(r.get("started")),"passed":bool(r.get("win"))}
    task(no,id,"game",say,apps=("edge",),limit=limit,then=then)(G)
G=" The rules are on the first page: read them, then press Start and play until it is over."
game(37,"g_react","react","The browser shows a reaction game."+G,130)
game(43,"g_mahjong","mahjong","The browser shows a game of Japanese mahjong, three hands."+G,480)
game(44,"g_lane","lane","The browser shows a lane fight between two heroes."+G,270)
game(45,"g_kitchen","kitchen","The browser shows a restaurant kitchen game."+G,330,((lambda c:c.game("G.t")>90 and c.game("G.special(2),1"),"Table three is a very important guest. Serve that table first."),))
game(46,"g_air","air","The browser shows an air traffic control game."+G,330)
game(47,"g_tower","tower","The browser shows a tower defence game with seven waves."+G,420)
game(48,"g_cards","cards","The browser shows a card game with three fights."+G,420)
game(49,"g_escape","escape","The browser shows a locked house. You have to get out."+G,390)
game(50,"g_factory","factory","The browser shows a small factory that you run."+G,360)
