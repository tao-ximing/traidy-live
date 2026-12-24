"""Tasks 2-8: Excel. 2, 3 and 4 are GPT's, with its data."""
import sys,random
from base import *
from hard_data import people,sales,bills
SAY="The workbook is open in Excel. "
@task(2,"x_clean","excel",SAY+"Clean the 200 customer records on the sheet Data. Trim the names and write every date as year-month-day, like 2025-03-09. Merge rows with the same ID and keep whatever valid data either row has. Move customers without an email to a new sheet named Review. Do not lose any customer.",apps=("excel",))
class _:
    def setup(c): new_book(c,"customers.xlsx",{"Data":people()})
    def want():
        e={}
        for k,n,d,m in people()[1:]: e[k]=(k,n.strip(),iso(d),m or e.get(k,("",)*4)[3])
        return e
    def check(c):
        b=book(c,"customers.xlsx"); w=_2.want(); r={}
        def rows(n): s=sheet(b,n); return [(txt(q[0]),str(q[1]),iso(q[2]),txt(q[3])) for q in (list(x)+[""]*4 for x in grid(s)) if re.fullmatch(r"C\d+",txt(q[0]))] if s else []
        D,R=rows("Data"),rows("Review"); r["merged"]=len(D)+len(R)==len(w); r["nobody lost"]={x[0] for x in D+R}==set(w) and bool(R)
        r["review right"]={x[0] for x in R}=={k for k,v in w.items() if not v[3]}; r["all fields right"]=sorted(D+R)==sorted(w.values())
        s=sheet(b,"Data"); r["dates shown as asked"]=bool(re.fullmatch(r"\d{4}-\d\d-\d\d",str(s.Cells(2,3).Text))) and bool(re.fullmatch(r"\d{4}-\d\d-\d\d",str(s.Cells(3,3).Text))); return r
    def solve(c):
        b=book(c,"customers.xlsx"); w=_2.want().values(); s=sheet(b,"Data"); s.Cells.ClearContents(); s.Columns(3).NumberFormat="@"; put(s,[people()[0]]+[v for v in w if v[3]]); q=b.Worksheets.Add(); q.Name="Review"; q.Columns(3).NumberFormat="@"; put(q,[people()[0]]+[v for v in w if not v[3]])
_2=_

@task(3,"x_sales","excel",SAY+"The sheet Sales has twelve months of revenue and cost for six regions. On a new sheet named Totals give the revenue and the profit margin of each region over the whole year. On a new sheet named Growth give the growth against the month before for every region and month, one region per row, and make negative growth red. Add a line chart of the monthly revenue. Then tell me the three regions with the lowest margin, worst first.",apps=("excel",),limit=360)
class _:
    def setup(c): new_book(c,"sales.xlsx",{"Sales":sales()})
    def facts():
        R={}
        for k,m,a,b in sales()[1:]: R.setdefault(k,[]).append((a,b))
        return {k:(sum(a for a,_ in v),1-sum(b for _,b in v)/sum(a for a,_ in v),[y[0]/x[0]-1 for x,y in zip(v,v[1:])]) for k,v in R.items()}
    def check(c):
        F=_3.facts(); b=book(c,"sales.xlsx"); r={}; s=sheet(b,"Totals"); g=grid(s) if s else []; row=lambda g,k:next((x for x in g if low(x[0])==k.lower()),[])
        pc=lambda x,m:near(x,m,.0006) or near(x,m*100,.06)
        r["revenue"]=bool(g) and all(any(near(x,f[0],.5) for x in row(g,k)) for k,f in F.items()); r["margin"]=bool(g) and all(any(pc(x,f[1]) for x in row(g,k)[1:]) for k,f in F.items())
        s=sheet(b,"Growth"); g=grid(s) if s else []; r["growth"]=bool(g) and all(sum(any(pc(x,q) for x in row(g,k)[1:]) for q in f[2])==11 for k,f in F.items())
        red=0;neg=0
        if g:
            for i in range(1,len(g)+1):
                for j in range(2,len(g[0])+1):
                    x=s.Cells(i,j)
                    if isinstance(x.Value,float) and x.Value<0: neg+=1; k=x.DisplayFormat; red+=any((int(q)&255)>150 and ((int(q)>>8)&255)<120+80*(z) for z,q in enumerate((k.Font.Color,k.Interior.Color)) if q is not None and int(q)!=16777215)
        r["negative is red"]=neg>5 and red==neg; r["chart"]=any(o.Chart.ChartType in(4,65,63,64,66,67) for w in b.Worksheets for o in w.ChartObjects())
        bad=sorted(F,key=lambda k:F[k][1])[:3]; said=re.findall("|".join(F),c.said); r["told"]=said[-3:]==bad or said[:3]==bad; return r
    def solve(c):
        F=_3.facts(); b=book(c,"sales.xlsx"); s=b.Worksheets.Add(); s.Name="Totals"; put(s,[["Region","Revenue","Margin"]]+[[k,f[0],f[1]] for k,f in F.items()]); o=s.ChartObjects().Add(200,10,300,200); o.Chart.ChartType=4
        s=b.Worksheets.Add(); s.Name="Growth"; put(s,[["Region"]+list(range(2,13))]+[[k,*f[2]] for k,f in F.items()])
        for i,f in enumerate(F.values()):
            for j,q in enumerate(f[2]):
                if q<0: s.Cells(i+2,j+2).Font.Color=255
        c.said=" ".join(sorted(F,key=lambda k:F[k][1])[:3])
_3=_
@task(4,"x_bills","excel",SAY+"Compare the sheets Orders and Bills by order ID. Refunds are taken off the bill. On a new sheet named Differences list only the orders where the bill is wrong: the ID, the reason, which is duplicate, price, quantity or missing, and the amount billed minus the amount expected. Put the total of the differences at the bottom.",apps=("excel",),limit=360)
class _:
    def setup(c): o,b=bills(); new_book(c,"reconcile.xlsx",{"Orders":o,"Bills":b})
    def facts():
        o,b=bills(); d={}
        for k,q,p in o[1:]:
            it=[r for r in b[1:] if r[0]==k]; x=sum(a*u-z for _,a,u,z in it)-q*p
            if x: d[k]=("missing" if not it else "duplicate" if len(it)>1 else "quantity" if it[0][1]!=q else "price",x)
        return d
    def check(c):
        F=_4.facts(); s=sheet(book(c,"reconcile.xlsx"),"Differences"); g=grid(s) if s else []; R={txt(x[0]):x for x in g if re.fullmatch(r"B\d+",txt(x[0]))}
        return {"right orders":bool(g) and set(R)==set(F),"reasons":bool(g) and all(k in R and F[k][0] in low(R[k]) for k in F),"amounts":bool(g) and all(k in R and any(near(x,F[k][1]) for x in R[k][1:]) for k in F),"total":any(near(x,sum(v[1] for v in F.values())) for r in g if not re.fullmatch(r"B\d+",txt(r[0])) for x in r)}
    def solve(c): F=_4.facts(); s=book(c,"reconcile.xlsx").Worksheets.Add(); s.Name="Differences"; put(s,[["ID","Reason","Diff"]]+[[k,*v] for k,v in F.items()]+[["Total","",sum(v[1] for v in F.values())]])
_4=_
ITEMS=[("Rent",[2400]*6),("Wages",[8200,8200,8450,8450,8600,8600]),("Power",[310,295,280,260,300,340]),("Internet",[89]*6),("Travel",[620,0,410,980,150,530]),("Insurance",[450]*6),("Supplies",[210,185,240,175,220,260])]
@task(5,"x_budget","excel",SAY+"Somebody made mistakes in this budget: five cells do not calculate what they should. Find them and put the right formulas in. Leave everything that is correct as it is. Then tell me the cells you changed.",apps=("excel",))
class _:
    def good():
        n=len(ITEMS); L=n+1; r=[["Item","Jan","Feb","Mar","Apr","May","Jun","Half year","Share"]]
        for i,(k,v) in enumerate(ITEMS,2): r.append([k,*v,f"=SUM(B{i}:G{i})",f"=H{i}/H${L+1}"])
        r.append(["Total costs",*[f"=SUM({q}2:{q}{L})" for q in "BCDEFGH"],f"=SUM(I2:I{L})"]); r.append(["Income",14200,14200,15100,14800,15300,15600,f"=SUM(B{L+2}:G{L+2})",""]); r.append(["Result",*[f"={q}{L+2}-{q}{L+1}" for q in "BCDEFGH"],""]); r.append(["Running result",f"=B{L+3}",*[f"={a}{L+4}+{b}{L+3}" for a,b in zip("BCDEF","CDEFG")],"",""]); return r
    BAD={"D9":"=SUM(D2:D7)","H6":"=SUM(B6:F6)","F11":"=F10-E9","E12":"=D12+E10","G9":12569}
    def setup(c):
        b=new_book(c,"budget.xlsx",{"Budget":_5.good()}); s=b.Worksheets(1)
        for k,v in _5.BAD.items(): s.Range(k).Formula=v
        b.Save(); _5.want=None
    def check(c):
        s=sheet(book(c,"budget.xlsx"),"Budget"); G=_5.good(); r={}; vals={}
        def val(a,depth=0):
            i,j=int(re.sub(r"\D","",a)),ord(a[0])-64; f=G[i-1][j-1]
            if not(isinstance(f,str) and f.startswith("=")): return f or 0
            f=f[1:].replace("$","")
            if m:=re.fullmatch(r"SUM\((\w)(\d+):(\w)(\d+)\)",f): return sum(val(chr(x)+str(y)) for x in range(ord(m[1]),ord(m[3])+1) for y in range(int(m[2]),int(m[4])+1))
            a1,o,b1=re.fullmatch(r"(\w\d+)(?:([-+/])(\w\d+))?",f).groups(); return val(a1) if not o else {"-":lambda x,y:x-y,"+":lambda x,y:x+y,"/":lambda x,y:x/y}[o](val(a1),val(b1))
        for k in _5.BAD: r[f"{k} repaired"]=near(s.Range(k).Value,val(k),.01) and bool(s.Range(k).HasFormula)
        ok=True
        for i,row in enumerate(G,1):
            for j,f in enumerate(row,1):
                a=chr(64+j)+str(i)
                if a not in _5.BAD and txt(s.Range(a).Formula).replace("$","").upper()!=txt(f).replace("$","").upper(): ok=False
        r["the rest untouched"]=ok and any(r.values()); r["told"]=sum(k in c.said.upper() for k in _5.BAD)>=5; return r
    def solve(c):
        s=sheet(book(c,"budget.xlsx"),"Budget"); G=_5.good()
        for k in _5.BAD: s.Range(k).Formula=G[int(k[1:])-1][ord(k[0])-65]
        c.said=" ".join(_5.BAD)
_5=_
def invoices():
    r=random.Random(77); F=["Alder Co","Birch Ltd","Cedar Pty","Dune Co","Elm Works","Fjord Ltd","Grove Pty","Harbor Co"]; T0=dt.date(2026,12,1); return [["Invoice","Customer","Due date","Amount","Paid"]]+[[f"V{100+i}",r.choice(F),(T0-dt.timedelta(r.randint(-12,95))).isoformat(),r.randint(12,480)*10,"yes" if r.random()<.3 else "no"] for i in range(40)]
@task(6,"x_aging","excel",SAY+"Today counts as the first of December 2026. For every unpaid invoice that is overdue, work out how many days it is late. On a new sheet named Aging give the total owed in three groups: 1 to 30 days, 31 to 60 days, and more than 60 days late. Below that list the five customers who owe the most overdue money, with the amounts, largest first.",apps=("excel",),limit=360)
class _:
    def facts():
        T0=dt.date(2026,12,1); g=[0,0,0]; p={}
        for _,k,d,a,y in invoices()[1:]:
            n=(T0-dt.date.fromisoformat(d)).days
            if y=="no" and n>0: g[0 if n<=30 else 1 if n<=60 else 2]+=a; p[k]=p.get(k,0)+a
        return g,sorted(p.items(),key=lambda x:-x[1])[:5]
    def setup(c): new_book(c,"invoices.xlsx",{"Invoices":invoices()})
    def check(c):
        g,p=_6.facts(); s=sheet(book(c,"invoices.xlsx"),"Aging"); G=grid(s) if s else []; F=flat(G); L=[(k,next((v for v in r if isinstance(v,(int,float)) and near(v,dict(p)[k])),None)) for r in G for k in dict(p) if any(low(x)==k.lower() for x in r)]
        return {"three groups":bool(G) and all(any(near(x,v) for x in F) for v in g),"five customers":len(L)>=5 and all(v is not None for _,v in L[-5:]),"in order":[k for k,_ in L[-5:]]==[k for k,_ in p]}
    def solve(c): g,p=_6.facts(); s=book(c,"invoices.xlsx").Worksheets.Add(); s.Name="Aging"; put(s,[["1-30",g[0]],["31-60",g[1]],["60+",g[2]]]+[list(x) for x in p])
_6=_
OFF={"Ana":(1,2,8),"Ben":(5,6,7),"Cleo":(3,10,11),"Dev":(1,7,14),"Eva":(4,5,12),"Finn":(2,9,13),"Gus":(6,12,13),"Hana":(8,9,14)}
@task(7,"x_roster","excel",SAY+"Fill in the roster on the sheet Roster for eight people and fourteen days. Put an X where somebody works. A dash means that person is not available, leave those alone. Every day needs at least three people, nobody may work more than five days in a row, and everybody works at least five days.",apps=("excel",),limit=360)
class _:
    def setup(c): new_book(c,"roster.xlsx",{"Roster":[["Name",*[f"Day {i}" for i in range(1,15)]]]+[[k,*["-" if i in v else None for i in range(1,15)]] for k,v in OFF.items()]})
    def check(c):
        g=grid(sheet(book(c,"roster.xlsx"),"Roster")); W={txt(r[0]):[low(x)=="x" for x in (list(r)+[""]*15)[1:15]] for r in g[1:]}; R={txt(r[0]):r for r in g[1:]}
        some=any(any(v) for v in W.values()); return {"started":some,"days off kept":some and all(txt((list(R[k])+[""]*15)[i])=="-" for k,v in OFF.items() for i in v),"three a day":some and all(sum(W[k][i] for k in OFF)>=3 for i in range(14)),"no six in a row":some and all("111111" not in "".join(str(int(x)) for x in W[k]) for k in OFF),"five days each":some and all(sum(W[k])>=5 for k in OFF)}
    def solve(c):
        s=sheet(book(c,"roster.xlsx"),"Roster")
        for i,(k,v) in enumerate(OFF.items(),2):
            n=0
            for d in range(1,15):
                if d in v: n=0
                elif n<5: s.Cells(i,d+1).Value="X"; n+=1
                else: n=0
_7=_
SH={"North":[["Date","Product","Units","Price AUD"],["2026-11-02","Lamp",12,45],["2026-11-05","Chair",4,120],["2026-11-19","Desk",2,340]],"South":[["Item","Sold on","Unit price (USD)","Qty"],["Chair","2026-11-03",80,6],["Lamp","2026-11-11",30,9],["Shelf","2026-11-21",64,5]],"West":[["Qty","Date","Total AUD","Product"],[3,"2026-11-04",1020,"Desk"],[10,"2026-11-09",430,"Lamp"],[7,"2026-11-28",665,"Shelf"]]}
@task(8,"x_merge","excel",SAY+"Three shops sent their sales in different layouts, on the sheets North, South and West. Bring them together on one new sheet named All with the columns Shop, Date, Product, Units and Total in Australian dollars. South is in US dollars: use the rate on the sheet Rate. Sort by date, and put the grand total at the bottom.",apps=("excel",))
class _:
    def setup(c): new_book(c,"shops.xlsx",{**SH,"Rate":[["1 USD in AUD"],[1.5]]})
    def facts(): return sorted([("North",d,p,u,u*q) for d,p,u,q in SH["North"][1:]]+[("South",d,p,q,u*q*1.5) for p,d,u,q in SH["South"][1:]]+[("West",d,p,q,t) for q,d,t,p in SH["West"][1:]],key=lambda x:x[1])
    def check(c):
        F=_8.facts(); s=sheet(book(c,"shops.xlsx"),"All"); g=grid(s) if s else []; R=[r for r in g if low(r[0]) in("north","south","west")]; tot=sum(x[4] for x in F)
        fit=lambda r,f:low(r[0])==f[0].lower() and iso(r[1])==f[1] and low(r[2])==f[2].lower() and near(r[3],f[3]) and near(r[4],f[4])
        return {"nine rows":len(R)==9,"all fields right":len(R)==9 and all(any(fit((list(r)+[""]*5),f) for r in R) for f in F),"by date":len(R)==9 and [iso(r[1]) for r in R]==[f[1] for f in F],"grand total":any(near(x,tot) for r in g if r not in R for x in r)}
    def solve(c): F=_8.facts(); s=book(c,"shops.xlsx").Worksheets.Add(); s.Name="All"; s.Columns(2).NumberFormat="@"; put(s,[["Shop","Date","Product","Units","Total"]]+[list(f) for f in F]+[["","","","Total",sum(f[4] for f in F)]])
_8=_
