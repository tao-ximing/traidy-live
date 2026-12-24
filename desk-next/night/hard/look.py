"""python look.py LABEL ID [first last]: the steps of one attempt in short lines."""
import json,sys
from pathlib import Path
d=Path(__file__).resolve().parent.parent.parent/"runtime"/"hard"/sys.argv[1]/sys.argv[2]; a,b=(int(x) for x in sys.argv[3:5]) if len(sys.argv)>4 else (1,40)
S=[json.loads(l) for l in (d/"steps.jsonl").read_text(encoding="utf-8").splitlines()]; T=S[0]["t"] if S else 0
for s in S:
    if a<=s["n"]<=b: print(s["n"],f"{s['t']-T:.0f}s",s["kind"],repr(s["target"])[:70],"+".join(s["keys"]),s["at"] or "",(s["element"].get("name") or "")[:25],"|",s["process"],(s["error"] or "")[:60])
for l in (d/"events.jsonl").read_text(encoding="utf-8").splitlines():
    e=json.loads(l)
    if e["kind"] in("say","told","done","held","silent"): print(f"   {e['t']-T:.0f}s",e["kind"],str(e.get("text") or "")[:200])
