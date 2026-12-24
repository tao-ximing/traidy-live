"""python report.py [labels]: the table of the hard run, how the failures look, and action sequences worth keeping. Reads files only, no model.
Writes runtime/hard/report.md, table.csv and candidates.json."""
import collections as co,csv,json,sys
from pathlib import Path
from PIL import Image,ImageChops
H=Path(__file__).resolve().parent; R=H.parent.parent/"runtime"/"hard"; LABELS=sys.argv[1:] or ["r1","r2","r3","r4"]
def lines(f): return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
def small(p):
    im=Image.open(p); im.draft("L",(350,150)); return im.convert("L").resize((344,144))
def changes(d,S):
    """For each step the share of the screen that differed afterwards. Kept in changes.json, since the pictures do not change any more."""
    f=d/"changes.json"
    if f.exists() and len(L:=json.loads(f.read_text()))==len(S): return L
    P=[d/f"{s['n']:03d}.jpg" for s in S]+[d/"end.jpg"]; out,last=[],None
    for p in P:
        try: now=small(p)
        except OSError: now=None
        out.append(round(sum(ImageChops.difference(last,now).histogram()[18:])/(344*144),4) if last and now else None); last=now
    f.write_text(json.dumps(out[1:])); return out[1:]
def key(s):
    e=s.get("element") or {}; what=" ".join(w for w in(e.get("type"),e.get("name") or e.get("auto_id")) if w) if s["at"] else ""
    if s["kind"]=="type": return "type <text>"
    if s["kind"]=="key": return "+".join(s["keys"])
    if s["kind"] in("open_app","open_url"): return s["kind"]+" <"+("app" if s["kind"]=="open_app" else "address")+">"
    return s["kind"]+": "+(what or s["target"] or "?")[:60]
def loop(S):
    """Longest stretch in which the last one to four actions simply repeat (at least four rounds), scrolling and games aside."""
    K=[(s["kind"],s["target"],tuple(s["keys"]),tuple(s["at"] or ())) for s in S]; best=0
    for n in range(1,5):
        run=0
        for i in range(n,len(K)):
            run=run+1 if K[i]==K[i-n] and K[i][0]!="scroll" else 0
            best=max(best,run+n if run>=3*n else 0)
    return best
def hung(d,r):
    """The last thing the model gave was an action that the shell never reported back."""
    E=[e for e in lines(d/"events.jsonl") if e["kind"] in("turn","did","say","done","asked","held","echo")]; end=E[0]["t"]+r["seconds"] if E and r.get("seconds") else 0
    gap=[(b["t"] if b else end)-a["t"] for a,b in zip(E,[*E[1:],None]) if a["kind"]=="turn" and '"wait"' not in a["line"] and '"done"' not in a["line"] and (b is None or b["kind"]=="did")]
    return r["ended"]=="an action never came back" or max(gap,default=0)>45
def asleep(d,r):
    """Nothing came from the model any more for the last 45 seconds although it had not said it was done."""
    if r["ended"]=="it fell asleep": return True
    E=lines(d/"events.jsonl"); return r["ended"]=="time is over" and bool(E) and E[-1]["t"]-E[0]["t"]<r["seconds"]-45
def main():
    rows=[]; seq=co.defaultdict(lambda:dict(runs=set(),tasks=set(),apps=co.Counter()))
    for l in LABELS:
        for f in sorted((R/l).glob("*/result.json")):
            r=json.loads(f.read_text(encoding="utf-8")); S=lines(f.parent/"steps.jsonl")
            for s,v in zip(S,changes(f.parent,S) if r["kind"]!="game" else [None]*len(S)): s["changed"]=v
            still=sum(s["changed"] is not None and s["changed"]<.0005 for s in S); lp=loop(S) if r["kind"]!="game" else 0; ch=r.get("checks",{})
            kind="right" if r["ok"] else "environment" if r["ok"] is None else "said done, was not" if r["ended"]=="it says it is done" else "action hung" if hung(f.parent,r) else "loop" if lp>=12 else "no action" if not S else "fell asleep" if asleep(f.parent,r) else "opened a file of the user" if r.get("foreign") else "game lost" if r["kind"]=="game" else "time ran out"
            rows.append(dict(run=l,no=r["no"],id=r["id"],kind=r["kind"],screens=r["screens"],how=r["how"],result=kind,ok=r["ok"],passed=sum(ch.values()),checks=len(ch),ended=r.get("ended"),seconds=r.get("seconds"),actions=len(S),without_effect=still,loop=lp,refused=len(r.get("refused",[])),turn_ms=r.get("turn_ms"),missing="; ".join(k for k,v in ch.items() if not v),review=r.get("review"),problem=r.get("problem","")))
            if r["ok"] and r["kind"]!="game":
                K=[(key(s),s["process"]) for s in S if not s["error"] and s["kind"]!="wait"]
                for n in range(2,7):
                    for i in range(len(K)-n+1):
                        p=K[i:i+n]
                        if len({k for k,_ in p})>1: q=seq[tuple(k for k,_ in p)]; q["runs"].add((l,r["id"])); q["tasks"].add(r["id"]); q["apps"][p[0][1]]+=1
    if not rows: print("nothing yet"); return
    with (R/"table.csv").open("w",newline="",encoding="utf-8-sig") as f: w=csv.DictWriter(f,rows[0]); w.writeheader(); w.writerows(rows)
    c=[dict(steps=list(k),tasks=sorted(v["tasks"]),runs=len(v["runs"]),apps=dict(v["apps"])) for k,v in seq.items() if len(v["tasks"])>=2]
    c=[x for x in c if not any(len(y["steps"])>len(x["steps"]) and y["runs"]>=x["runs"] and " | ".join(x["steps"]) in " | ".join(y["steps"]) for y in c)]; c.sort(key=lambda x:(-len(x["tasks"]),-len(x["steps"]),-x["runs"]))
    (R/"candidates.json").write_text(json.dumps(c,ensure_ascii=False,indent=1),encoding="utf-8")
    def share(q): n=[x for x in q if x["ok"] is not None]; return f"{sum(x['ok'] for x in n)}/{len(n)}"
    o=["# Hard tasks","","| run | screens | words | right | environment |","|---|---|---|---|---|"]
    for l in LABELS: q=[x for x in rows if x["run"]==l]; o+=[f"| {l} | {q[0]['screens']} | {q[0]['how']} | {share(q)} | {sum(x['ok'] is None for x in q)} |"] if q else []
    o+=["","| compared | right |","|---|---|"]+[f"| {k}={v} | {share([x for x in rows if x[k]==v])} |" for k in("screens","how","kind") for v in dict.fromkeys(x[k] for x in rows)]
    o+=["","| result | attempts |","|---|---|"]+[f"| {k} | {n} |" for k,n in co.Counter(x["result"] for x in rows).most_common()]
    o+=["","| no | task | right | results | checks passed |","|---|---|---|---|---|"]
    for i in sorted({(x["no"],x["id"]) for x in rows}): q=[x for x in rows if x["id"]==i[1]]; o.append(f"| {i[0]} | {i[1]}{' (look)' if q[0]['review'] else ''} | {share(q)} | {', '.join(x['result'] for x in q)} | {', '.join(str(x['passed'])+'/'+str(x['checks']) for x in q)} |")
    o+=["",f"Sequences seen in two or more solved tasks: {len(c)}",""]+[f"- {len(x['tasks'])} tasks, {x['runs']} runs: "+" → ".join(x["steps"]) for x in c[:25]]
    (R/"report.md").write_text("\n".join(o),encoding="utf-8"); print("\n".join(o))
if __name__=="__main__": main()
