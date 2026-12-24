"""Tasks 9-18, 34, 35: Word and PowerPoint. 9 is GPT's."""
from base import *
W="The document is open in Word. "; P="The presentation is open in PowerPoint. "
@task(9,"w_report","word",W+"This is a six page report. Make all section headings sixteen point and bold. Move section 3 so that it comes right after section 1. Delete the paragraph that is there twice. Then update the table of contents. Keep the picture, the table, the footnote and all other formatting as they are.",apps=("word",))
class _:
    def setup(c): from hard_tools import make_doc; make_doc(new_doc(c,"report.docx"),c.dir); c.app("Word").ActiveDocument.Save(); c.app("Word").Selection.HomeKey(6)
    def check(c):
        from hard_tools import sections; d=doc(c,"report.docx"); ps=sections(d); n=[p.Range.Text.strip() for p in ps]; raw=d.Content.Text
        r={"headings":len(ps)==6 and all(p.Range.Font.Size==16 and p.Range.Font.Bold==-1 for p in ps),"order":n==["Section "+i for i in "132456"],"texts moved along":all(re.search(rf"Section {i}\rMaterial {i}\.",raw) for i in range(1,7)) and n!=["Section "+i for i in "123456"],"double gone":raw.count("Material 4.")==1,"contents":re.findall("Section [1-6]",d.TablesOfContents(1).Range.Text)==["Section "+i for i in "132456"] if d.TablesOfContents.Count else False}
        r["changed, and rest kept"]=any(r.values()) and d.InlineShapes.Count==1 and d.Tables.Count==1 and d.Footnotes.Count==1 and all(raw.count(f"Material {i}.")>=1 for i in range(1,7)); return r
    def solve(c):
        from hard_tools import word_action as a; d=doc(c,"report.docx"); a(d,"heading","16"); a(d,"move","3 1"); a(d,"dedup",""); a(d,"toc","")
OLD=["SERVICE AGREEMENT","This agreement is made between Northwind Traders (the Client) and Lumen Studio (the Supplier).","It replaces the earlier contract titled \"Northwind Traders Master Terms 2021\", which stays in the archive under that name.","1. Northwind Traders pays each invoice within thirty (30) days of receiving it.","2. After the 30-day payment period, interest of 1 percent a month is due.","3. Either party may end this agreement with 30 days of written notice.","4. Lumen Studio may stop work if an invoice stays unpaid 30 days after receipt.","5. Notices to Northwind Traders go to its registered office."]
NEW=[OLD[0],OLD[1].replace("Northwind","Eastgate"),OLD[2],OLD[3].replace("Northwind","Eastgate").replace("thirty (30)","fourteen (14)"),OLD[4].replace("30-day","14-day"),OLD[5],OLD[6].replace("30 days","14 days"),OLD[7].replace("Northwind","Eastgate")]
@task(11,"w_contract","word",W+"Turn on track changes first, so that every edit can be seen. The client is now called Eastgate Traders instead of Northwind Traders, but the title of the old contract keeps its name. The time to pay an invoice changes from thirty to fourteen days everywhere it is mentioned, in words and in numbers. The notice period for ending the agreement stays at thirty days.",apps=("word",))
class _:
    def setup(c): new_doc(c,"agreement.docx",OLD)
    def after(d):
        import win32com.client as w; t=d.Application.Documents.Add(); t.Content.FormattedText=d.Content.FormattedText; t.TrackRevisions=False; t.Revisions.AcceptAll(); r=[txt(x) for x in t.Content.Text.split("\r") if txt(x)]; t.Close(0); return r
    def check(c):
        d=doc(c,"agreement.docx"); n=_11.after(d); n+=[""]*(8-len(n)); plain=lambda s:s.replace("“",'"').replace("”",'"'); n=[plain(x) for x in n]; on=d.Revisions.Count>0
        return {"tracked":on,"client renamed":all("Eastgate Traders" in n[i] and "Northwind" not in n[i] for i in(1,3,7)),"14 days, three places":"fourteen (14)" in n[3] and "14-day" in n[4] and "14 days" in n[6],"nothing else changed":on and n[:8]==NEW and len([x for x in n if x])==8}
    def solve(c):
        d=doc(c,"agreement.docx"); d.TrackRevisions=True
        for i,(a,b) in enumerate(zip(OLD,NEW),1):
            for x,y in (("Northwind","Eastgate"),("thirty (30)","fourteen (14)"),("30-day","14-day"),("30 days","14 days")):
                if x in a and y in b:
                    r=d.Paragraphs(i).Range; r.Find.Execute(x,True,False,False,False,False,True,0,False,y,1)
_11=_
NOTES=["Notes, Tuesday. Everybody was there except Tom.","ok so first the website. Priya says she can have the new price page up by 9 January, no problem","then the trade show, long talk about the booth, too expensive last time. Marcus will get three quotes for the booth, needs them before 15 January","somebody has to book the hotel for the show. nobody said who","Lena: invoices from November are still not out!! she sends them this week, by 18 December","coffee machine is broken again (laughs)","Priya also takes the photos for the catalogue, deadline 22 January","the old laptops should be wiped and given away, no name on that yet, end of January","Next meeting in two weeks."]
@task(12,"w_minutes","word",W+"These are messy meeting notes. Below them, make a table with the columns Who, What and By when, one row for each job that somebody took on. Under the table list the jobs nobody has taken yet. Do not make anything up.",apps=("word",))
class _:
    def setup(c): new_doc(c,"notes.docx",NOTES)
    JOBS=[("priya","price","9"),("marcus","quote","15"),("lena","invoice","18"),("priya","photo","22")]
    def check(c):
        d=doc(c,"notes.docx"); t=d.Tables(1) if d.Tables.Count else None; R=[[low(t.Cell(i,j).Range.Text.replace("\r\x07","")) for j in range(1,t.Columns.Count+1)] for i in range(1,t.Rows.Count+1)] if t else []; B=R[1:]; tail=low(d.Range(t.Range.End,d.Content.End).Text) if t else ""
        return {"table":bool(R) and len(R[0])==3 and "who" in R[0][0],"four jobs right":bool(B) and all(any(a in r[0] and w in r[1] and re.search(rf"\b{n}\b",r[2]) for r in B if len(r)>2) for a,w,n in _12.JOBS),"no others":len([r for r in B if any(r)])==4,"open jobs listed":"hotel" in tail and "laptop" in tail,"notes still there":bool(t) and all(txt(n) in txt(d.Range(0,t.Range.Start).Text) for n in NOTES)}
    def solve(c):
        d=doc(c,"notes.docx"); d.Content.InsertAfter("\r"); t=d.Tables.Add(d.Range(d.Content.End-1,d.Content.End-1),5,3)
        for i,r in enumerate([("Who","What","By when"),*[(a,b,n+" January") for a,b,n in _12.JOBS]],1):
            for j,x in enumerate(r,1): t.Cell(i,j).Range.Text=x
        d.Content.InsertAfter("\rNobody yet: hotel, laptops")
_12=_
BODY=["River Days","Every spring the river rises by almost two metres and the town moves its market to the hill. For three weeks the lower streets belong to boats, ducks and children in rubber boots.","The baker opens at four in the morning, because the bridge closes at six. By seven the bread is gone, and with it most of the gossip of the night.","Old maps show that the flood used to come later. Nobody is sure why it changed, but the school has kept a record since 1931 and the line is clear.","When the water leaves, everybody cleans together. The mayor brings soup. It is the only day of the year on which nobody complains about the mayor."]
@task(13,"w_layout","word","Two documents are open in Word: sample and story. Give story the same layout as sample: the title centred, in twenty-four point and bold; the text below it in two columns; a large first letter that goes down three lines at the start of the first paragraph; and the header River Gazette. Do not change any words.",apps=("word",))
class _:
    def lay(d):
        d.Paragraphs(1).Range.Font.Size=24; d.Paragraphs(1).Range.Font.Bold=True; d.Paragraphs(1).Alignment=1; r=d.Range(d.Paragraphs(2).Range.Start,d.Paragraphs(2).Range.Start); r.InsertBreak(3); d.Sections(2).PageSetup.TextColumns.SetCount(2); d.Sections(1).Headers(1).Range.Text="River Gazette"
        p=next(p for p in d.Paragraphs if p.Range.Text.strip("\x0c").startswith(d._first)) ; p.DropCap.Position=1; p.DropCap.LinesToDrop=3
    def setup(c):
        s=new_doc(c,"sample.docx",["Harbour Nights"]+["The lamps along the quay go on at five and nobody remembers who pays for them. "*4]*4); s.__dict__["_first"]="The lamps"; _13.lay(s); s.Save(); new_doc(c,"story.docx",BODY)
    def check(c):
        d=doc(c,"story.docx"); t=d.Paragraphs(1); P=[p for p in d.Paragraphs if p.Range.Text.strip()]; drop=any(p.DropCap.Position==1 and p.DropCap.LinesToDrop==3 for p in P[:4]); plain=lambda s:re.sub(r"\s","",s)
        r={"title":t.Range.Font.Size==24 and t.Range.Font.Bold==-1 and t.Alignment==1,"two columns":d.Sections(d.Sections.Count).PageSetup.TextColumns.Count==2 and d.Sections(1).PageSetup.TextColumns.Count==1,"large letter":drop,"header":"river gazette" in low(d.Sections(1).Headers(1).Range.Text)}; r["words kept"]=any(r.values()) and plain(d.Content.Text)==plain("".join(BODY)); return r
    def solve(c): d=doc(c,"story.docx"); d.__dict__["_first"]="Every"; _13.lay(d)
_13=_
FACT=["Tram line 7, first year in service","The line opened on 3 February. In its first year it carried 4.2 million passengers, 18 percent more than planned.","On time: 91 percent of all trams. The worst month was July with 84 percent, because of the heat.","Cost: 61 million dollars to build, 3 million under budget. Running it costs 5.4 million a year, tickets bring in 3.9 million.","What riders say: 78 percent are satisfied. Most asked for: later trams at night, more shade at the stops, a stop at the hospital.","Recommendation: run trams until 1 am on weekends and build shade at the ten busiest stops before next summer."]
@task(14,"p_talk","powerpoint","A Word document with facts about a tram line and an empty presentation are open. Make five slides from the facts: a title slide, three slides with the main points, and one with the recommendation. No more than four points on a slide, every slide needs a title, and all numbers must be right.",apps=("word","powerpoint"),limit=360)
class _:
    def setup(c): new_doc(c,"tram.docx",FACT); new_deck(c,"talk.pptx")
    def check(c):
        p=deck(c,"talk.pptx"); S=list(p.Slides); t=[words(s) for s in S]; ok={float(x) for l in FACT for x in nums(l)}; mid=t[1:4]
        titled=[s.Shapes.HasTitle and bool(txt(s.Shapes.Title.TextFrame.TextRange.Text)) for s in S]
        return {"five slides":len(S)==5,"titles":len(S)==5 and all(titled),"at most four points":len(S)==5 and all(len([l for l in x.split("\n") if l.strip()])<=5 for x in t),"main numbers there":all(n in " ".join(mid) for n in("4.2","91","61","78")) if len(S)==5 else False,"no wrong numbers":len(S)==5 and all(n in ok for x in t for n in nums(x)),"recommendation last":len(S)==5 and "shade" in t[4].lower() and "1 am" in t[4].lower().replace("1am","1 am").replace("a.m.","am")}
    def solve(c):
        p=deck(c,"talk.pptx"); 
        for a,b in [("Tram line 7",["First year"]),("Passengers",["4.2 million, 18 percent more than planned","91 percent on time"]),("Cost",["61 million to build"]),("Riders",["78 percent are satisfied"]),("Recommendation",["Trams until 1 am","Shade at ten stops"])]:
            s=p.Slides.AddSlide(p.Slides.Count+1,p.SlideMaster.CustomLayouts(2)); s.Shapes(1).TextFrame.TextRange.Text=a; s.Shapes(2).TextFrame.TextRange.Text="\r".join(b)
MESS=[("Garden plan",["Overview"]),("1. Soil",["Test the soil","Add compost"]),("3. Planting",["Beans in April","Tomatoes in May"]),("2. Beds",["Four beds","Wooden frames"]),("4. Water",["Drip lines","Rain barrel"]),("4. Water",["Drip lines","Rain barrel"]),("5. Harvest",["From July","Shared by all"]),("6. Costs",["Wood 300","Pipes 120"])]
@task(15,"p_repair","powerpoint",P+"This presentation is a mess. Two slides are in the wrong order, one slide is there twice, the titles have different sizes and on one slide the picture covers the text. Put the slides in order, delete the double one, make all titles forty point, and move or shrink the picture so that all of the text can be read. Do not delete the picture.",apps=("powerpoint",))
class _:
    def setup(c):
        from PIL import Image; Image.new("RGB",(600,400),"seagreen").save(c.path("bed.png")); p=new_deck(c,"garden.pptx",MESS)
        for i,z in enumerate((40,32,44,40,28,28,54,40),1): p.Slides(i).Shapes(1).TextFrame.TextRange.Font.Size=z
        q=p.Slides(7).Shapes.AddPicture(c.path("bed.png"),False,True,60,140,520,340); q.Name="Bed"; p.Save()
    def check(c):
        p=deck(c,"garden.pptx"); S=list(p.Slides); n=[txt(s.Shapes(1).TextFrame.TextRange.Text) if s.Shapes.Count and s.Shapes(1).HasTextFrame else "" for s in S]; want=["Garden plan","1. Soil","2. Beds","3. Planting","4. Water","5. Harvest","6. Costs"]; free=False
        for s in S:
            pic=[h for h in s.Shapes if h.Type==13]
            if pic:
                q=pic[0]; b=[h.TextFrame.TextRange for h in s.Shapes if h.HasTextFrame and h.TextFrame.HasText]; free=all(q.Left>=r.BoundLeft+r.BoundWidth or q.Left+q.Width<=r.BoundLeft or q.Top>=r.BoundTop+r.BoundHeight or q.Top+q.Height<=r.BoundTop for r in b)
        return {"order":[x for i,x in enumerate(n) if x not in n[:i]]==want,"double gone":len(n)==7 and len(set(n))==7,"titles 40":all(s.Shapes(1).HasTextFrame and s.Shapes(1).TextFrame.TextRange.Font.Size==40 for s in S),"picture off the text":free}
    def solve(c):
        p=deck(c,"garden.pptx"); p.Slides(6).Delete(); p.Slides(4).MoveTo(3)
        for s in p.Slides: s.Shapes(1).TextFrame.TextRange.Font.Size=40
        q=p.Slides(6).Shapes("Bed"); q.Width=200; q.Left=700; q.Top=300
BAR=[("Quarter","Bikes sold"),("Autumn",310),("Winter",140),("Spring",520),("Summer",470)]
@task(16,"p_chart","powerpoint","A workbook with bike sales and a presentation with one empty slide are open. Put a column chart of the sales on that slide. Give the highest column a different colour from the others, and write a title that says what the chart shows us, with the season that sold best and its number.",apps=("excel","powerpoint"),limit=360)
class _:
    def setup(c): new_book(c,"bikes.xlsx",{"Bikes":BAR}); p=new_deck(c,"bikes.pptx"); p.Slides.AddSlide(1,p.SlideMaster.CustomLayouts(6)); p.Save()
    def check(c):
        p=deck(c,"bikes.pptx"); ch=[h for s in p.Slides for h in s.Shapes if h.HasChart]; r={"chart":False,"data":False,"highest stands out":False}
        if ch:
            q=ch[0].Chart; s=q.SeriesCollection(1); v=list(s.Values); r["chart"]=q.ChartType in(51,54); r["data"]=v==[x[1] for x in BAR[1:]] and [txt(x) for x in s.XValues]==[x[0] for x in BAR[1:]]
            if r["data"]: k=[int(s.Points(i).Format.Fill.ForeColor.RGB) for i in range(1,5)]; r["highest stands out"]=k[2] not in(k[0],k[1],k[3]) and k[0]==k[1]==k[3]
        t=low(" ".join(words(s) for s in p.Slides)); r["title says it"]="spring" in t and "520" in t; return r
    def solve(c):
        p=deck(c,"bikes.pptx"); s=p.Slides(1); s.Shapes(1).TextFrame.TextRange.Text="Spring sold best: 520 bikes"; h=s.Shapes.AddChart2(-1,51,60,120,700,380); w=h.Chart.ChartData; w.Activate(); b=w.Workbook; q=b.Worksheets(1); [setattr(q.Cells(i,j),"Value",x) for i,r in enumerate(BAR,1) for j,x in enumerate(r,1)]; q.Range("C1:D5").ClearContents(); q.ListObjects(1).Resize(q.Range("A1:B5")); h.Chart.SetSourceData("='"+q.Name+"'!$A$1:$B$5",2); b.Close(); h.Chart.SeriesCollection(1).Points(3).Format.Fill.ForeColor.RGB=255
ORG=[("Director",""),("Sales","Director"),("Workshop","Director"),("Office","Director"),("Shop","Sales"),("Online","Sales"),("Repair","Workshop"),("Assembly","Workshop"),("Accounts","Office")]
def boxes(p):
    B={}; C=[]
    for s in p.Slides:
        for h in s.Shapes:
            if h.Connector:
                f=h.ConnectorFormat; C.append((low(f.BeginConnectedShape.TextFrame.TextRange.Text) if f.BeginConnected and f.BeginConnectedShape.HasTextFrame else None,low(f.EndConnectedShape.TextFrame.TextRange.Text) if f.EndConnected and f.EndConnectedShape.HasTextFrame else None,h))
            elif h.Type!=14 and h.HasTextFrame and h.TextFrame.HasText: B[low(h.TextFrame.TextRange.Text)]=h
    return B,C
@task(17,"p_org","powerpoint",P+"Draw an organisation chart with nine boxes on the empty slide. At the top is Director. Below are Sales, Workshop and Office. Below Sales are Shop and Online, below Workshop are Repair and Assembly, below Office is Accounts. Boxes on the same level must be at the same height, and every line must really be attached to both of its boxes.",apps=("powerpoint",),limit=360)
class _:
    def setup(c): p=new_deck(c,"org.pptx"); p.Slides.AddSlide(1,p.SlideMaster.CustomLayouts(7)); p.Save()
    def check(c):
        B,C=boxes(deck(c,"org.pptx")); N=[a.lower() for a,_ in ORG]; have=all(n in B for n in N); lv=[[n for n in N if n=="director"],["sales","workshop","office"],["shop","online","repair","assembly","accounts"]]
        E={frozenset((a.lower(),b.lower())) for a,b in ORG if b}; G=[frozenset((a,b)) for a,b,_ in C if a and b]
        return {"nine boxes":have,"levels at one height":have and all(max(B[n].Top for n in l)-min(B[n].Top for n in l)<=6 for l in lv) and B["director"].Top<B["sales"].Top<B["shop"].Top,"no overlap":have and all(a==b or B[a].Left+B[a].Width<=B[b].Left or B[b].Left+B[b].Width<=B[a].Left or abs(B[a].Top-B[b].Top)>=B[b].Height for a in N for b in N),"lines attached":set(G)==E and len(C)==8}
    def solve(c):
        s=deck(c,"org.pptx").Slides(1); X=dict(director=(400,40),sales=(150,180),workshop=(400,180),office=(650,180),shop=(60,330),online=(220,330),repair=(380,330),assembly=(540,330),accounts=(700,330)); B={}
        for n,_ in ORG: h=s.Shapes.AddShape(1,*X[n.lower()],130,50); h.TextFrame.TextRange.Text=n; B[n]=h
        for a,b in ORG:
            if b: k=s.Shapes.AddConnector(1,0,0,9,9); k.ConnectorFormat.BeginConnect(B[b],3); k.ConnectorFormat.EndConnect(B[a],1)
@task(18,"p_change","powerpoint",P+"Make a title slide that says Welcome to Greenfield, and then three slides with the titles Our Farm, Our Products and Visit Us, each with two points you find fitting. Make all titles blue.",apps=("powerpoint",),limit=360,then=((lambda c:len(list(deck(c,"farm.pptx").Slides))>=3,"Change of plan. All titles must be green instead of blue, also the ones you have already done, and the last slide is now called Contact."),))
class _:
    def setup(c): new_deck(c,"farm.pptx")
    def check(c):
        S=list(deck(c,"farm.pptx").Slides); t=[(txt(s.Shapes.Title.TextFrame.TextRange.Text),int(s.Shapes.Title.TextFrame.TextRange.Font.Color.RGB)) if s.Shapes.HasTitle else ("",0) for s in S]; g=lambda k:(k>>8&255)>(k&255)+30 and (k>>8&255)>(k>>16&255)+30
        return {"four slides":len(S)==4,"titles":[low(x[0]) for x in t]==["welcome to greenfield","our farm","our products","contact"],"all green":len(t)==4 and all(g(x[1]) for x in t),"two points each":len(S)==4 and all(len([l for l in words(s).split("\n") if l.strip()])==3 for s in S[1:])}
    def solve(c):
        p=deck(c,"farm.pptx")
        for a,b in (("Welcome to Greenfield",["x"]),("Our Farm",["a","b"]),("Our Products",["a","b"]),("Contact",["a","b"])): s=p.Slides.AddSlide(p.Slides.Count+1,p.SlideMaster.CustomLayouts(2)); s.Shapes(1).TextFrame.TextRange.Text=a; s.Shapes(2).TextFrame.TextRange.Text="\r".join(b); s.Shapes(1).TextFrame.TextRange.Font.Color.RGB=0x50A000
FLOW=[("Start",60,200,"#3aa55c"),("Review",60,320,"#e8973a"),("Ship",250,430,"#3a78c9"),("Hold",20,430,"#cf4a4a")]
@task(34,"p_flow","powerpoint",P+"On the left of the slide is a picture of a flowchart. Rebuild it on the empty right half with real shapes: the same four boxes with the same words, the same colours, about the same arrangement, and arrows in the same directions that are attached to the boxes.",apps=("powerpoint",),limit=360)
class _:
    E={("start","review"),("review","ship"),("review","hold")}
    def setup(c):
        from PIL import Image,ImageDraw,ImageFont; import math; im=Image.new("RGB",(900,1000),"white"); d=ImageDraw.Draw(im); f=ImageFont.truetype("segoeui.ttf",40); X=dict(start=(450,120),review=(450,450),ship=(690,820),hold=(210,820))
        for a,b in _34.E:
            (x,y),(u,v)=X[a],X[b]; v-=62; y+=60; d.line((x,y,u,v),fill="#222",width=7); q=math.atan2(v-y,u-x); d.polygon([(u,v),(u-34*math.cos(q-.4),v-34*math.sin(q-.4)),(u-34*math.cos(q+.4),v-34*math.sin(q+.4))],fill="#222")
        for n,_,_,k in FLOW: x,y=X[n.lower()]; d.rectangle((x-140,y-60,x+140,y+60),fill=k,outline="#222",width=3); d.text((x,y),n,font=f,fill="white",anchor="mm")
        im.save(c.path("flow.png")); p=new_deck(c,"flow.pptx"); s=p.Slides.AddSlide(1,p.SlideMaster.CustomLayouts(7)); s.Shapes.AddPicture(c.path("flow.png"),False,True,20,30,430,478).Name="Example"; p.Save()
    def check(c):
        B,C=boxes(deck(c,"flow.pptx")); have=set(B)=={"start","review","ship","hold"}; E=set()
        for a,b,h in C:
            if a and b: E.add((a,b) if h.Line.EndArrowheadStyle>1 and h.Line.BeginArrowheadStyle<=1 else (b,a) if h.Line.BeginArrowheadStyle>1 and h.Line.EndArrowheadStyle<=1 else ("?","?"))
        rgb=lambda h:(lambda k:(k&255,k>>8&255,k>>16&255))(int(h.Fill.ForeColor.RGB)); top=lambda t:t.index(max(t))
        return {"four boxes":have,"arrangement":have and B["start"].Top<B["review"].Top<min(B["ship"].Top,B["hold"].Top) and B["hold"].Left<B["review"].Left<B["ship"].Left and abs(B["ship"].Top-B["hold"].Top)<25,"on the right":have and all(h.Left>440 for h in B.values()),"colours":have and top(rgb(B["start"]))==1 and top(rgb(B["ship"]))==2 and top(rgb(B["hold"]))==0 and rgb(B["review"])[0]>190 and 90<rgb(B["review"])[1]<215 and rgb(B["review"])[2]<110 and rgb(B["hold"])[1]<110,"arrows":E==_34.E and len(C)==3}
    def solve(c):
        s=deck(c,"flow.pptx").Slides(1); X=dict(Start=(640,60),Review=(640,200),Ship=(760,400),Hold=(500,400)); B={}
        for n,_,_,k in FLOW: h=s.Shapes.AddShape(1,*X[n],130,55); h.TextFrame.TextRange.Text=n; h.Fill.ForeColor.RGB=int(k[5:7]+k[3:5]+k[1:3],16); B[n.lower()]=h
        for a,b in _34.E: k=s.Shapes.AddConnector(1,0,0,9,9); k.ConnectorFormat.BeginConnect(B[a],3); k.ConnectorFormat.EndConnect(B[b],1); k.Line.EndArrowheadStyle=2
_34=_
@task(35,"p_shapes","powerpoint",P+"Put the red circle behind the blue rectangle. Turn the yellow triangle to forty-five degrees. Centre all three shapes from left to right on the slide without changing how high they are. Do not touch the grey bar at the bottom.",apps=("powerpoint",))
class _:
    S=[("Blue",1,300,140,260,120,0xC96E3A),("Red",9,180,150,190,190,0x3A3ACF),("Yellow",7,560,330,120,110,0x30C8F0),("Bar",1,60,480,500,25,0x909090)]
    def setup(c):
        p=new_deck(c,"shapes.pptx"); s=p.Slides.AddSlide(1,p.SlideMaster.CustomLayouts(7))
        for n,k,*b,col in _35.S: h=s.Shapes.AddShape(k,*b); h.Name=n; h.Fill.ForeColor.RGB=col
        p.Save()
    def check(c):
        p=deck(c,"shapes.pptx"); s=p.Slides(1); H={h.Name:h for h in s.Shapes}; w=p.PageSetup.SlideWidth/2; ok=len(H)==4 and set(H)=={x[0] for x in _35.S}; tops={x[0]:x[3] for x in _35.S}
        r={"circle behind":ok and H["Red"].ZOrderPosition<H["Blue"].ZOrderPosition,"triangle 45":ok and abs(H["Yellow"].Rotation-45)<.6,"centred":ok and all(abs(H[n].Left+H[n].Width/2-w)<2 for n in("Blue","Red","Yellow"))}; r["rest kept"]=any(r.values()) and all(abs(H[n].Top-t)<1.5 for n,t in tops.items()) and abs(H["Bar"].Left-60)<1 and abs(H["Blue"].Width-260)<1; return r
    def solve(c):
        p=deck(c,"shapes.pptx"); s=p.Slides(1); s.Shapes("Red").ZOrder(1); s.Shapes("Yellow").Rotation=45
        for n in("Blue","Red","Yellow"): h=s.Shapes(n); h.Left=p.PageSetup.SlideWidth/2-h.Width/2
_35=_
