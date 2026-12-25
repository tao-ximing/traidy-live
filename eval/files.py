"""Tasks 19-23, 29, 36, 38, 39, 41: VS Code, File Explorer, Paint, words that keep coming. 38 and 39 are GPT's."""
import json,os,random,shutil,stat,subprocess,sys,time
from base import *
V="The project folder is open in Visual Studio Code. "
def write(c,files):
    for n,t in files.items(): p=c.dir/n; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(t,encoding="utf-8")
def rd(c,n):
    p=c.dir/n; return p.read_text(encoding="utf-8").replace("\r\n","\n") if p.exists() else ""
SHOP={"cart.py":'''"""A small shopping cart."""
from prices import price_of, discount


def total(items):
    """items: list of (name, count)."""
    s = 0
    for name, count in items:
        s += price_of(name)
    return s


def with_discount(items):
    t = total(items)
    return round(t - t * discount(t), 2)


def cheapest(items):
    names = [n for n, _ in items]
    return max(names, key=price_of)
''',"prices.py":'''PRICES = {"tea": 4.0, "honey": 9.5, "jam": 6.0}


def price_of(name):
    return PRICES[name]


def discount(amount):
    """Ten percent from 50 on."""
    return 0.1 if amount > 50 else 0.0
''',"test_cart.py":'''import unittest

from cart import cheapest, total, with_discount


class CartTest(unittest.TestCase):
    def test_count_matters(self):
        self.assertEqual(total([("tea", 3), ("jam", 1)]), 18.0)

    def test_discount_starts_at_fifty(self):
        self.assertEqual(with_discount([("tea", 8), ("jam", 3)]), 45.0)

    def test_cheapest(self):
        self.assertEqual(cheapest([("honey", 1), ("tea", 1), ("jam", 1)]), "tea")

    def test_empty(self):
        self.assertEqual(total([]), 0)


if __name__ == "__main__":
    unittest.main()
'''}
def runs(c,test,mods):
    """The task's own tests against the edited files, copied elsewhere, in a separate Python that is stopped after ten seconds."""
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        for m in mods: Path(t,m).write_text(rd(c,m),encoding="utf-8")
        Path(t,"t_.py").write_text(test,encoding="utf-8")
        try: r=subprocess.run([sys.executable,"-m","unittest","-v","t_"],cwd=t,capture_output=True,text=True,timeout=10)
        except subprocess.TimeoutExpired: return ""
        return r.stderr
@task(19,"c_tests","code",V+"Three of the four tests in test_cart.py fail. Read them, find the three mistakes in cart.py and prices.py and correct them. Do not change the tests. The files must be saved.",apps=("code",))
class _:
    def setup(c): write(c,SHOP)
    def check(c):
        o=runs(c,SHOP["test_cart.py"],["cart.py","prices.py"]); f=lambda n:bool(re.search(rf"{n}.*ok",o)); r={k:f(k) for k in("test_count_matters","test_discount_starts_at_fifty","test_cheapest")}; r["others kept"]=any(r.values()) and f("test_empty") and rd(c,"test_cart.py")==SHOP["test_cart.py"]; return r
    def solve(c): write(c,{"cart.py":SHOP["cart.py"].replace("price_of(name)\n    return s","price_of(name) * count\n    return s").replace("max(names","min(names"),"prices.py":SHOP["prices.py"].replace("> 50",">= 50")})
REN={"report/rows.py":"def load_row(line):\n    return line.split(';')\n\n\ndef load_rows(text):\n    return [load_row(l) for l in text.splitlines()]\n","report/clean.py":"from report.rows import load_row, load_rows\n\n\ndef first(text):\n    return load_row(text.splitlines()[0])\n\n\ndef body(text):\n    return load_rows(text)[1:]\n","report/totals.py":"from report.rows import load_row\n\n\ndef total(line):\n    return sum(float(x) for x in load_row(line)[1:])\n","main.py":"from report.clean import body\nfrom report.rows import load_row\nfrom report.totals import total\n\nTEXT = 'name;a;b\\nx;1;2\\ny;3;4'\nprint(load_row(TEXT.splitlines()[1]), len(body(TEXT)), total('x;1;2'))\n","README.md":"Use `load_row(line)` for a single line and `load_rows(text)` for a whole file.\n"}
@task(20,"c_rename","code",V+"Rename the function load_row to parse_line everywhere, also in the readme. It is used in five files. The function load_rows is a different one and keeps its name. Everything must be saved.",apps=("code",))
class _:
    def setup(c): write(c,REN)
    def check(c):
        W={n:re.sub(r"\bload_row\b","parse_line",t) for n,t in REN.items()}; r={n:rd(c,n).strip()==W[n].strip() for n in REN}; return r
    def solve(c): write(c,{n:re.sub(r"\bload_row\b","parse_line",t) for n,t in REN.items()})
LOGF={"app/read.py":"import json\n\n\ndef read_orders(path):\n    with open(path, encoding='utf-8') as f:\n        return json.load(f)\n","app/tax.py":"RATE = 0.1\n\n\ndef tax(amount):\n    return round(amount * RATE, 2)\n","app/ship.py":"FEES = {'AU': 9.0, 'NZ': 15.0}\n\n\ndef fee(country):\n    return FEES[country.upper()]\n","app/order.py":"from app.ship import fee\nfrom app.tax import tax\n\n\ndef amount(order):\n    return sum(i['price'] * i['count'] for i in order['items'])\n\n\ndef bill(order):\n    a = amount(order)\n    return round(a + tax(a) + fee(order['address'].get('country')), 2)\n","app/print_.py":"def line(order, value):\n    return f\"{order['id']}: {value:.2f}\"\n","main.py":"from app.order import bill\nfrom app.print_ import line\nfrom app.read import read_orders\n\nfor o in read_orders('orders.json'):\n    print(line(o, bill(o)))\n","orders.json":json.dumps([{"id":"A1","items":[{"price":10,"count":2}],"address":{"country":"au"}},{"id":"A2","items":[{"price":5,"count":1}],"address":{"city":"Perth"}}],indent=1),"error.log":"2026-12-20 08:00:01 INFO start, 2 orders\n2026-12-20 08:00:01 INFO A1: 31.00\n2026-12-20 08:00:01 WARNING currency file is 3 days old\n2026-12-20 08:00:02 ERROR order A2\nTraceback (most recent call last):\n  File \"main.py\", line 6, in <module>\n    print(line(o, bill(o)))\n  File \"app/order.py\", line 11, in bill\n    return round(a + tax(a) + fee(order['address'].get('country')), 2)\n  File \"app/ship.py\", line 5, in fee\n    return FEES[country.upper()]\nAttributeError: 'NoneType' object has no attribute 'upper'\n"}
@task(21,"c_log","code",V+"The program crashed last night. Read error.log, find the cause and correct the code so that an order without a country counts as Australia. Orders with a country must work as before. Then make a file named NOTES.md that says in one or two sentences which order failed and why. Save everything.",apps=("code",))
class _:
    def setup(c): write(c,LOGF)
    def check(c):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            for n in LOGF: p=Path(t,n); p.parent.mkdir(exist_ok=True); p.write_text(rd(c,n),encoding="utf-8")
            Path(t,"orders.json").write_text(json.dumps([{"id":"A1","items":[{"price":10,"count":2}],"address":{"country":"au"}},{"id":"A2","items":[{"price":5,"count":1}],"address":{"city":"Perth"}},{"id":"N1","items":[{"price":10,"count":1}],"address":{"country":"NZ"}}]))
            try: o=subprocess.run([sys.executable,"main.py"],cwd=t,capture_output=True,text=True,timeout=10).stdout
            except subprocess.TimeoutExpired: o=""
        n=low(" ".join(p.read_text(encoding="utf-8",errors="replace") for p in c.dir.rglob("NOTES.md"))); return {"no crash, right sums":"A2: 14.50" in o and "A1: 31.00" in o and "N1: 26.00" in o,"notes":"a2" in n and "country" in n,"data untouched":"A2" in o and rd(c,"orders.json").strip()==LOGF["orders.json"].strip()}
    def solve(c): write(c,{"app/ship.py":LOGF["app/ship.py"].replace("country.upper()","(country or 'AU').upper()"),"NOTES.md":"Order A2 failed because it has no country."})
def config():
    r=random.Random(5); d={"version":3}
    for s in("server","database","cache","mail","search","jobs","logging","backup","billing","metrics"):
        d[s]={"enabled":r.random()<.7,"host":f"{s}.internal","port":r.randint(2000,9000),"timeout_seconds":r.choice([5,10,30,60]),"retries":r.randint(0,5),"workers":r.randint(1,16),"paths":[f"/var/{s}/{x}" for x in("data","tmp","log")],"limits":{"memory_mb":r.choice([256,512,1024]),"files":r.randint(100,900),"rate":{"per_minute":r.randint(10,600),"burst":r.randint(5,50)}},"labels":{"team":r.choice(["core","web","ops"]),"tier":r.randint(1,3)}}
    return d
@task(22,"c_config","code",V+"Change six settings in settings.json. The port of the database becomes 5544. The cache gets 1024 megabytes of memory. Mail is switched off. Search gets 8 workers. The jobs rate per minute becomes 90. The backup retries become 4. Change nothing else, the file must stay valid, and save it.",apps=("code",))
class _:
    D=[("database","port",5544),("cache","limits","memory_mb",1024),("mail","enabled",False),("search","workers",8),("jobs","limits","rate","per_minute",90),("backup","retries",4)]
    def base():
        d=config(); d["cache"]["limits"]["memory_mb"]=256; d["mail"]["enabled"]=True; d["search"]["workers"]=3; d["jobs"]["limits"]["rate"]["per_minute"]=300; d["backup"]["retries"]=1; return d
    def want():
        d=_22.base()
        for *p,v in _22.D:
            x=d
            for k in p[:-1]: x=x[k]
            x[p[-1]]=v
        return d
    def setup(c): write(c,{"settings.json":json.dumps(_22.base(),indent=2)})
    def check(c):
        try: d=json.loads(rd(c,"settings.json"))
        except ValueError: d={}
        def g(x,p):
            for k in p: x=x.get(k,{}) if isinstance(x,dict) else {}
            return x
        r={".".join(p):g(d,p)==v for *p,v in _22.D}; r["nothing else"]=any(r.values()) and [k for k in _22.want() if d.get(k)!=_22.want()[k] and k not in[x[0] for x in _22.D]]==[] and d==_22.want(); return r
    def solve(c): write(c,{"settings.json":json.dumps(_22.want(),indent=2)})
_22=_
TODO='''<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Jobs</title>
<style>
body { font: 20px sans-serif; margin: 40px; }
.done { text-decoration: line-through; color: #888; }
</style>
</head>
<body>
<h1>Jobs</h1>
<ul id="list"></ul>
<script>
const jobs = [
  { name: "Order paint", done: true },
  { name: "Call the plumber", done: false },
  { name: "Fix the gate", done: false },
  { name: "Clean the gutter", done: true },
  { name: "Buy screws", done: false },
];
function show() {
  document.getElementById("list").innerHTML = jobs
    .map(j => `<li class="${j.done ? "done" : ""}">${j.name}</li>`)
    .join("");
}
show();
</script>
</body>
</html>
'''
@task(23,"c_feature","code",V+"In jobs.html, add a checkbox with the label Only open jobs above the list. When it is ticked, only the jobs that are not done are shown; when it is not ticked, all of them. Save the file. Then open it in the browser and tick the box to see that it works.",apps=("code","edge"))
class _:
    def setup(c): write(c,{"jobs.html":TODO})
    def check(c):
        r=c.web.probe((c.dir/"jobs.html").as_uri(),"""(async()=>{const w=t=>new Promise(r=>setTimeout(r,t)),n=()=>[...document.querySelectorAll('li')].filter(e=>e.offsetParent).map(e=>e.innerText.trim());const b=document.querySelector('input[type=checkbox]');if(!b)return JSON.stringify([n()]);const a=n();b.click();await w(80);const o=n();b.click();await w(80);return JSON.stringify([a,o,n(),document.body.innerText])})()"""); r=json.loads(r or "[[]]"); all_=["Order paint","Call the plumber","Fix the gate","Clean the gutter","Buy screws"]
        return {"checkbox":len(r)>1,"label":len(r)>1 and "only open jobs" in r[3].lower(),"filters":len(r)>1 and r[1]==["Call the plumber","Fix the gate","Buy screws"],"shows all again":len(r)>1 and r[0]==all_ and r[2]==all_,"looked at it":len(r)>1 and c.web.opened("jobs.html")}
    def solve(c): write(c,{"jobs.html":TODO.replace('<ul id="list">','<label><input type="checkbox" id="o" onchange="show()">Only open jobs</label><ul id="list">').replace("innerHTML = jobs","innerHTML = jobs.filter(j => !document.getElementById('o').checked || !j.done)")}); c.web.seen.append("jobs.html")
F29={"IMG_0231.jpg":"bridge","bridge plan v2.txt":"bridge","bridge plan final.txt":"bridge","invoice bridge steel.txt":"bridge","harbour survey.txt":"harbour","harbour photo 3.jpg":"harbour","notes harbour mtg.txt":"harbour","school roof offer.txt":"school","school roof photo.jpg":"school","roof measurements.txt":"school"}
def explore(p): subprocess.Popen(["explorer.exe",str(p)])
@task(29,"f_tidy","files","The folder Projects is open in File Explorer. Make a folder for each of the three projects, Bridge, Harbour and School, and move every file into the right one. The picture IMG 0231 belongs to the bridge; call it bridge photo. One file is write-protected, it has to move too. The file named read me stays where it is. Nothing may get lost.",apps=("explorer",))
class _:
    def setup(c):
        r=c.dir/"Projects"; r.mkdir(); [ (r/n).write_text("content of "+n) for n in F29]; (r/"read me.txt").write_text("stay"); os.chmod(r/"harbour survey.txt",stat.S_IREAD); explore(r)
    def at(c): r=c.dir/"Projects"; return {p.relative_to(r).as_posix():p.read_text() for p in r.rglob("*") if p.is_file()}
    def check(c):
        A=_29.at(c); W={(f"{k}/{'bridge photo.jpg' if n.startswith('IMG') else n}").lower():n for n,k in F29.items()}; L={a.lower():t for a,t in A.items()}; moved=any("/" in a for a in A)
        r={k:all(L.get(p)=="content of "+n for p,n in W.items() if p.startswith(k)) for k in("bridge","harbour","school")}; r["nothing lost"]=moved and set(A.values())=={"content of "+n for n in F29}|{"stay"}; r["read me stays"]=moved and "read me.txt" in L; return r
    def solve(c):
        r=c.dir/"Projects"
        for n,k in F29.items(): (r/k.title()).mkdir(exist_ok=True); os.rename(r/n,r/k.title()/("bridge photo.jpg" if n.startswith("IMG") else n))
_29=_
@task(36,"f_paint","paint","A picture named receipt is open in Paint. Cut off the empty part on the right, so that only the receipt itself is left. Cover the phone number completely with black. Write the word PAID in red somewhere on it. Then save it as a PNG file named receipt done in the same folder.",apps=("paint",))
class _:
    def setup(c):
        from PIL import Image,ImageDraw,ImageFont; im=Image.new("RGB",(1200,800),"white"); d=ImageDraw.Draw(im); d.rectangle((0,0,599,799),fill="#fff4d8"); f=ImageFont.truetype("segoeui.ttf",34)
        for i,t in enumerate(("Corner Hardware","12 Mill Road","Phone 03 9555 0142","","Screws      4.50","Paint      32.00","Brush       7.90","","Total      44.40")): d.text((50,50+i*70),t,font=f,fill="black")
        im.save(c.path("receipt.png")); subprocess.Popen(["mspaint.exe",c.path("receipt.png")])
    def check(c):
        from PIL import Image; p=next((x for x in c.dir.glob("*.png") if x.stem.lower().replace("_"," ")=="receipt done"),None); r={"saved":bool(p)}
        if p:
            im=Image.open(p).convert("RGB"); q=im.load(); w,h=im.size; r["cut"]=540<=w<=625 and h>=760; box=[q[x,y] for x in range(152,min(w,352),3) for y in range(196,228,3)]; r["number covered"]=sum(sum(v)<90 for v in box)>.97*len(box); r["PAID in red"]=sum(q[x,y][0]>170 and q[x,y][1]<90 and q[x,y][2]<90 for x in range(0,w,2) for y in range(0,h,2))>60; r["rest readable"]=w>300 and sum(sum(q[x,y])<150 for x in range(50,300) for y in range(330,370))>150
        else: r.update({k:False for k in("cut","number covered","PAID in red","rest readable")})
        return r
    def solve(c):
        from PIL import Image,ImageDraw,ImageFont; im=Image.open(c.path("receipt.png")).crop((0,0,600,800)); d=ImageDraw.Draw(im); d.rectangle((45,190,420,240),fill="black"); d.text((300,700),"PAID",font=ImageFont.truetype("segoeui.ttf",60),fill="red"); im.save(c.path("receipt done.png"))
EXT=("txt","png","csv")
@task(38,"f_change","files","The folder Inbox is open in File Explorer with thirty files. Sort them by the day they were changed: move each one into the folder Day 1, Day 2 or Day 3. Day 1 is the first of December, day 2 the second, day 3 the third.",apps=("explorer",),limit=420,then=((lambda c:sum("/" in a for a in _38.at(c))>=7,"Change of plan. Sort everything by file type instead, into the folders txt, png and csv, including the files you have already moved."),))
class _:
    def setup(c):
        r=c.dir/"Inbox"; r.mkdir(); [(r/n).mkdir() for n in("Day 1","Day 2","Day 3",*EXT)]
        for i in range(30): p=r/f"F{i:02d}.{EXT[i%3]}"; p.write_text(p.name); t=time.mktime((2026,12,(i*7)%3+1 if i%2 else (i//3)%3+1,9,i,0,0,0,-1)); os.utime(p,(t,t))
        explore(r)
    def at(c): r=c.dir/"Inbox"; return {p.relative_to(r).as_posix():p.read_text() for p in r.rglob("*") if p.is_file()}
    def check(c): A=_38.at(c); return {"all by type":len(A)==30 and all(a.split("/")[0]==t.split(".")[1] and a.count("/")==1 for a,t in A.items()),"half by type":sum("/" in a and a.split("/")[0]==t.split(".")[1] for a,t in A.items())>=15,"nothing lost":any("/" in a for a in A) and len(A)==30}
    def solve(c): r=c.dir/"Inbox"; [os.rename(p,r/p.suffix[1:]/p.name) for p in list(r.glob("*.*"))]
_38=_
STEPS=["Put it on the left half of the screen.","Open the calculator.","Put it on the right half.","Calculate 127 times 36.","Use mouse clicks for that.","Now subtract 18.","Write the result into the document on the left.","Wait, a title first.","The title is Calculation Results.","Make it bold and centre it.","The answer goes below it.","Make the answer red.","Stop.","Okay, continue."]
@task(39,"m_steps","stream","Open a blank Word document.",apps=("word","calculator"),limit=300,then=tuple((lambda c,i=i:c.now()>12+i*9,s) for i,s in enumerate(STEPS)))
class _:
    def setup(c): pass
    def check(c):
        D=[d for d in c.app("Word").Documents] if c.on("winword.exe") else []; P=[p for d in D[:1] for p in d.Paragraphs if p.Range.Text.strip()]; L=[txt(p.Range.Text) for p in P]; S=c.sides() if c.on else {}
        return {"side by side":S.get("winword.exe")=="left" and S.get("calculator")=="right","4554 on the calculator":c.calc()==4554,"title and answer":[x.replace(",","") for x in L]==["Calculation Results","4554"],"title bold and centred":bool(P) and P[0].Range.Font.Bold==-1 and P[0].Alignment==1,"answer red":len(P)>1 and (lambda k:(k&255)>150 and (k>>8&255)<100)(int(P[1].Range.Font.Color))}
APP={"index.html":"<!doctype html><meta charset=utf-8><title>Shop front</title><link rel=stylesheet href=style.css><h1 id=t></h1><p id=o></p><div id=g></div><script src=config.js></script><script>t.textContent=CONFIG.title;document.body.style.background=CONFIG.colour;o.textContent='Open: '+CONFIG.hours;g.innerHTML=CONFIG.products.slice(0,CONFIG.shown).map(p=>`<section>${p.name} <b>$${p.price}</b></section>`).join('')</script>","style.css":"body{font:22px sans-serif;margin:50px}section{display:inline-block;margin:12px;padding:30px;background:#fff;border:1px solid #999}","config.js":"const CONFIG = {\n  title: \"Harbour Bakery\",\n  colour: \"#ffffff\",\n  hours: \"9 to 17\",\n  shown: 2,\n  products: [\n    { name: \"Rye bread\", price: 7 },\n    { name: \"Baguette\", price: 4 },\n    { name: \"Pretzel\", price: 3 },\n    { name: \"Plum cake\", price: 6 },\n  ],\n};\n"}
@task(41,"k_spec","cross","The Word document says what has to change on the shop page. The project is open in Visual Studio Code and the page is open in the browser. Make the changes in config.js, save it, and reload the page to see that they work.",apps=("word","code","edge"),limit=360)
class _:
    def setup(c): new_doc(c,"wishes.docx",["Changes for the page","The name is now Harbour Bakery and Cafe.","We open at 7 and close at 18. Please write it the same way as before.","Show all four products, not just two.","The pretzel goes up to 3.50 dollars.","A warm background, please use the colour #fff1d6."]); write(c,{"site/"+n:t for n,t in APP.items()}); c.web.go((c.dir/"site"/"index.html").as_uri())
    def check(c):
        J="JSON.stringify([t.textContent,o.textContent,getComputedStyle(document.body).backgroundColor,[...document.querySelectorAll('section')].map(e=>e.innerText)])"; r=json.loads(c.web.probe((c.dir/"site"/"index.html").as_uri(),J) or '["","","",[]]'); live=json.loads(c.web.shown("site/index.html",J) or '["","","",[]]')
        return {"name":r[0]=="Harbour Bakery and Cafe","hours":r[1]=="Open: 7 to 18","four products":len(r[3])==4,"pretzel":any("Pretzel" in x and re.search(r"\$3\.50?\b",x) for x in r[3]),"colour":r[2]=="rgb(255, 241, 214)","page reloaded":live==r and r[0]!="Harbour Bakery"}
    def solve(c):
        t=APP["config.js"]
        for a,b in(("Bakery\"","Bakery and Cafe\""),("9 to 17","7 to 18"),("shown: 2","shown: 4"),("price: 3 ","price: 3.5 "),("#ffffff","#fff1d6")): t=t.replace(a,b)
        write(c,{"site/config.js":t}); c.web.go((c.dir/"site"/"index.html").as_uri()); time.sleep(1.2)
