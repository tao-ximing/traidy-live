"""Tools over private Office documents and local read-only test pages."""
from hard_data import *
from PIL import Image
import time,io,json,html,re,math
from datetime import datetime
from statistics import mean
def num(a):return [float(v) for v in re.findall(r'(?<![\w.])-?\d+(?:\.\d+)?',a)]
def web_grade(k,seen,ans):
    a=ans.lower()
    if k==2:
        good={(x[0],y[0]):sum(x[2:])+sum(y[2:]) for x in FLIGHTS[:5] for y in FLIGHTS[5:] if 12<=x[1]<18 and y[1]>=18}
        pairs=re.findall(r'(F\d\d)[^FS]{0,70}?(S\d\d)',ans.upper())
        return len(seen)==2 and len(set(pairs))>=3 and all(p in good and good[p] in num(ans) for p in pairs) and min(good.values()) in num(ans) and min(good,key=good.get) in pairs
    if k==3:

        return len(seen)==4 and all(x in a for x in ['aero','atlas','coda','drift','269']) and all(any(abs(v-b)<.06 for b in num(ans)) for v in [26/3,23/3,25/3,23/3])
    if k==4:return len(seen)==2 and all(x in a for x in ('oak','vx27-q','329'))
def cells(sh,rows):
    if not rows or len(rows)>240 or max(map(len,rows))>32:raise ValueError('grid dimensions')
    width=max(map(len,rows))
    block=sh.Range(sh.Cells(1,1),sh.Cells(len(rows),width))
    sh.UsedRange.ClearContents()
    block.NumberFormat='@'
    block.Value2=tuple(tuple(r+[None]*(width-len(r))) for r in rows)
    return block
def read(sh):
    grid=sh.UsedRange.Value2
    if not isinstance(grid,tuple):return [] if grid is None else [[grid]]
    return [[x if x!=None else '' for x in row] for row in grid if any(x not in (None,'') for x in row)]
def grid(sh,tsv):
    rows=[]
    for line in tsv.strip().splitlines():
        row=[]
        for val in line.split('|'):
            v=val.strip()
            if re.fullmatch(r'-?\d+(\.\d+)?',v):v=float(v)
            elif v.startswith('='):
                if not re.fullmatch(r'=SUM\([A-Z]\d{1,3}:[A-Z]\d{1,3}\)',v.upper()):raise ValueError('only =SUM(A2:A8) style formulas')
            elif v.startswith(('+','-','@')) or len(v)>100:raise ValueError('restricted cell')
            row.append(v)
        rows.append(row)
    block=cells(sh,rows)
    block.NumberFormat='0.########'
    for i,row in enumerate(rows,1):
        for j,v in enumerate(row,1):
            if type(v)==float:sh.Cells(i,j).Value2=v
            elif v.startswith('='):sh.Cells(i,j).Formula=v
def transform(book,v):
    parts=v.split()
    if not parts or len(parts)<2:raise ValueError('syntax')
    op,name,*args=parts
    sh=book[name]
    header,*rows=read(sh)
    if op in ('trim','iso'):
        index=header.index(args[0])
        for r in rows:
            if not isinstance(r[index],str):
                raise ValueError(f'{op} requires text cells; column {args[0]} contains non-text values')
            a=r[index].strip()
            if op=='iso':a=datetime.strptime(a,'%d/%m/%Y').date().isoformat() if '/' in a else date.fromisoformat(a).isoformat()
            r[index]=a
    elif op=='merge':
        index=header.index(args[0])
        data={}
        for r in rows:
            key=r[index]
            data[key]=[x or y for x,y in zip(r,data.get(key,r))]
        rows=list(data.values())
    elif op=='split':
        index=header.index(args[0])
        if name==args[1]:raise ValueError('same sheet')
        cells(book[args[1]],[header]+[r for r in rows if not r[index]])
        rows=[r for r in rows if r[index]]
    elif op=='pivot':
        x,y,z,dest=args
        a,b,c=map(header.index,[x,y,z])
        labels=sorted(set(r[b] for r in rows),key=float)
        keys=sorted(set(r[a] for r in rows))
        cells(book[dest],[[x]+labels]+[[i]+[sum(float(r[c]) for r in rows if r[a]==i and r[b]==j) for j in labels] for i in keys])
        return
    elif op=='growth':
        out=[[r[0]]+[(float(v)/float(u)-1) for u,v in zip(r[1:],r[2:])] for r in rows]
        cells(book[args[0]],[[header[0]]+header[2:]]+out)
        return
    elif op=='group':
        key,*cols,dest=args
        idx=header.index(key)
        out=[[i]+[sum(float(r[header.index(h)]) for r in rows if r[idx]==i) for h in cols] for i in sorted(set(r[idx] for r in rows))]
        cells(book[dest],[[key]+cols]+out)
        return
    elif op=='margin':
        x,y,label=args
        rows=[r+[1-float(r[header.index(y)])/float(r[header.index(x)])] for r in rows]
        header.append(label)
    elif op=='red':
        for i,row in enumerate(rows,2):
            for j,x in enumerate(row,1):
                try:negative=float(x)<0
                except ValueError:continue
                if negative:sh.Cells(i,j).Font.Color=255
        return
    elif op=='chart':
        ch=sh.ChartObjects().Add(100,200,600,300).Chart
        ch.ChartType=4
        ch.SetSourceData(sh.UsedRange,1)
        return
    else:raise ValueError('unknown operation')
    cells(sh,[header]+rows)
def setup(k,x):
    sources={1:{},5:{'Data':people()},6:{'Data':sales()},7:dict(zip(['Orders','Bills'],bills())),17:{}}[k]
    names=list(sources)+['Output','Review','Totals','Trends','Growth']
    book={}
    for i,name in enumerate(names):
        sh=x.doc.Worksheets(1) if i==0 else x.doc.Worksheets.Add()
        sh.Name=name
        book[name]=sh
        if name in sources:cells(sh,sources[name])
    book[names[0]].Activate()
    return book
def excel_grade(k,book,seen,answer,report):
    output=book['Output']
    rows=read(output)
    formulas=str(output.UsedRange.Formula)
    if k==1:
        pts,cost,parts=min(builds(),key=lambda v:(-v[0],v[1]))
        return len(seen)==3 and all(any(str(x) in r and shop in r and str(float(v)) in map(str,r) for r in rows) for x,shop,v in parts) and '=SUM(' in formulas and any(float(cost) in r for r in rows)
    if k==5:
        src=people()
        expect={}
        for key,n,d,e in src[1:]:
            dt=datetime.strptime(d,'%d/%m/%Y').date().isoformat() if '/' in d else d
            expect[key]=(key,n.strip(),dt,e or expect.get(key,('','','',''))[3])
        return all(sorted(map(tuple,read(book[h])[1:]))==sorted(x for x in expect.values() if bool(x[3])==flag) for h,flag in [('Data',True),('Review',False)])
    if k==6:
        data=sales()[1:]
        totals={r[0]:r[1:] for r in read(book['Totals'])[1:]}
        growth=book['Growth']
        g=read(growth)[1:]
        margins=[]
        for key in set(x[0] for x in data):
            money=[x[2] for x in data if x[0]==key]
            margin=1-sum(x[3] for x in data if x[0]==key)/sum(money)
            margins.append((margin,key))
            if not all(any(math.isclose(float(z),y,abs_tol=.00001) for z in totals[key]) for y in [sum(money),margin]):return False
            i=next(i for i,r in enumerate(g) if r[0]==key)
            for j,(a,b) in enumerate(zip(money,money[1:]),1):
                if not math.isclose(float(g[i][j]),b/a-1,abs_tol=.00001):return False
                if b<a and growth.Cells(i+2,j+1).Font.Color!=255:return False
        return book['Trends'].ChartObjects().Count>0 and re.findall('Hill|Bay|Vale|Ford|Ash|Port',answer)[:3]==[n for _,n in sorted(margins)[:3]]
    if k==7:
        orders,charges=bills()
        diff={}
        for key,q,p in orders[1:]:
            items=[r for r in charges[1:] if r[0]==key]
            delta=sum(a*b-c for _,a,b,c in items)-q*p
            if delta:diff[key]=['missing' if not items else 'duplicate' if len(items)>1 else 'quantity' if items[0][1]!=q else 'price',delta]
        return len([r for r in rows if re.fullmatch('B[0-9]+',str(r[0]))])==len(diff) and all(any(key in r and reason in str(r).lower() and value in r for r in rows) for key,(reason,value) in diff.items()) and any(sum(v[1] for v in diff.values()) in r for r in rows)
    if k==17:
        expected=[(i,d,a) for i,d,a,status in ORDERS if status=='pending' and a>500]
        return len(seen)==3 and len([r for r in rows if re.fullmatch('R[0-9]+',str(r[0]))])==len(expected) and all(any(i in r and d in r and a in r for r in rows) for i,d,a in expected) and min(d for i,d,a in expected) in report and all(x in num(report.replace(',','')) for x in [len(expected),sum(a for i,d,a in expected)])

def make_doc(doc,d):
    im=d/'sample.png'
    Image.new('RGB',(72,36),'teal').save(im)
    doc.Content.Text='Index\r'+''.join(f'Section {i}\rMaterial {i}.\r'+('Material 4.\r' if i==4 else '') for i in range(1,7))
    def loc(s):
        i=doc.Content.Text.index(s)
        return doc.Range(i,i+len(s))
    for i in range(1,7):
        a=loc(f'Section {i}')
        a.Style=-2
        a.Font.Size=11+i
        a.ParagraphFormat.PageBreakBefore=i>1
    loc('Material 6.').Font.Italic=True
    doc.InlineShapes.AddPicture(str(im),False,True,doc.Range(loc('Material 5.').End,loc('Material 5.').End))
    doc.Footnotes.Add(doc.Range(loc('Material 6.').End,loc('Material 6.').End),Text='Source A')
    doc.Footnotes(1).Range.Text='Source A'
    t=doc.Tables.Add(doc.Range(doc.Content.End-1,doc.Content.End-1),1,1)
    t.Cell(1,1).Range.Text='Keep'
    doc.TablesOfContents.Add(doc.Range(0,0),True,1,1)
def sections(doc):
    return [p for p in doc.Paragraphs if re.match(r'^Section \d+\r$',p.Range.Text)]
def word_action(doc,op,v):
    if op=='heading':
        for p in sections(doc):
            p.Range.Font.Size=int(v)
            p.Range.Font.Bold=True
    elif op=='move':
        i,j=map(int,v.split())
        ps={int(p.Range.Text.split()[1]):p for p in sections(doc)}
        if not 1<=i<=4 or not 1<=j<=4 or i==j:raise ValueError('only plain-text sections may move')
        src=doc.Range(ps[i].Range.Start,ps[i].Range.Next(4).End)
        point=ps[j].Range.Next(4).End
        if point==src.Start:return
        a,b=src.Start,src.End
        doc.Range(point,point).FormattedText=src.FormattedText
        offset=(b-a) if point<a else 0
        doc.Range(a+offset,b+offset).Delete()
    elif op=='dedup':
        prev=None
        for p in list(doc.Paragraphs):
            line=p.Range.Text
            if prev==line and line.strip():p.Range.Delete()
            prev=line
    elif op=='toc':doc.TablesOfContents(1).Update()
    else:raise ValueError('unknown command')
def grade_word(doc):
    ps=sections(doc)
    names=[p.Range.Text.strip() for p in ps]
    toc=doc.TablesOfContents(1).Range.Text
    raw=doc.Content.Text
    return names==['Section '+i for i in '132456'] and all(p.Range.Font.Size==16 and p.Range.Font.Bold==-1 for p in ps) and re.findall('Section [1-6]',toc)==names and all(raw.count(f'Material {i}.')==1 for i in range(1,7)) and doc.InlineShapes.Count==1 and 'Keep' in doc.Tables(1).Cell(1,1).Range.Text and 'Source A' in doc.Footnotes(1).Range.Text and any(p.Range.Characters(1).Font.Italic==-1 for p in doc.Paragraphs if p.Range.Text.startswith('Material 6.'))
