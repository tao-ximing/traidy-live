"""Benchmark suite: varied tasks run one after another, timed, with evidence kept for grading.

  python bench.py <label> [--only W1,X2] [-- extra stream_agent args]

Each task gets: seconds from TASK to DONE, actions, brain turns, the final summary, brakes and errors.
Results go to runtime/bench_<label>/results.md; logs, sessions and eval screenshots next to it.
Correctness is graded by a person against `expect` and the evidence (web answers change over time).
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "runtime")
WEB = ("The Microsoft Edge window in front is a fresh test browser. Only browse: do not sign in, "
       "do not add anything to the cart, do not buy anything. ")
CLOSE = " Then close it without saving."

TASKS = [
    # ---- web, single site
    {"id": "W1", "allow": "msedge.exe", "web": True,
     "task": WEB + "On the JB Hi-Fi website (jbhifi.com.au), find the cheapest MacBook Air sold by JB Hi-Fi itself "
                   "(not marketplace sellers) and tell me its exact name and price.",
     "expect": "2026-12-19: either is right, the task is ambiguous: $1994 MacBook Air 13-inch M3 512GB/16GB refurbished (refurbished is a separate JB collection), or $2099 M5 512GB/16GB cheapest new"},
    {"id": "W2", "allow": "msedge.exe", "web": True,
     "task": WEB + "Find the population of Melbourne according to its English Wikipedia article, and the year that figure is from.",
     "expect": "5,435,590 (2025)"},
    {"id": "W3", "allow": "msedge.exe", "web": True,
     "task": WEB + "Using English Wikipedia, find which of Perth, Adelaide and Brisbane has the largest population. "
                   "Give each city's population with its year.",
     "expect": "Brisbane largest; check figures against the articles"},
    {"id": "W4", "allow": "msedge.exe", "web": True,
     "task": WEB + "On the Bureau of Meteorology website (bom.gov.au), find tomorrow's forecast maximum temperature for Sydney.",
     "expect": "check against bom.gov.au Sydney forecast"},
    # ---- web, several sites or open-ended
    {"id": "W5", "allow": "msedge.exe", "web": True,
     "task": WEB + "Find the price of the Nintendo Switch 2 console at JB Hi-Fi and at Big W (bigw.com.au). "
                   "Tell me both prices and which store is cheaper, and by how much.",
     "expect": "two prices with sources; difference computed correctly"},
    {"id": "W6", "allow": "msedge.exe", "web": True,
     "task": WEB + "Recommend one budget mechanical keyboard under 100 Australian dollars. Look at at least one review or "
                   "buying guide first, then check its current price at an Australian store. Give your pick, the price, "
                   "the reason and the sources.",
     "expect": "a real keyboard, price under 100 AUD seen on an AU store page, a review source"},
    # ---- across apps
    {"id": "X1", "allow": "msedge.exe|notepad.exe", "web": True,
     "task": WEB + "Find on English Wikipedia the year the Sydney Harbour Bridge opened and its total length. Then open "
                   "Notepad and write both facts on two lines, plus a third line with the Wikipedia URL." + CLOSE.replace("it", "Notepad"),
     "expect": "1932; 1,149 m; URL; Notepad closed without saving, nothing restored"},
    {"id": "X2", "allow": "msedge.exe|excel.exe", "web": True,
     "task": WEB + "Look up the populations of Sydney, Melbourne and Brisbane on English Wikipedia. Then open Excel, create a "
                   "blank workbook, put the city names in A1:A3 and the populations in B1:B3 as numbers, and a SUM in B4."
                   + CLOSE.replace("it", "Excel"),
     "expect": "numbers match the articles; B4 = their sum; closed without saving"},
    # ---- office
    {"id": "O1", "allow": "excel.exe",
     "task": 'Open Excel and create a blank workbook. In A1 type "Item" and in B1 type "Price". In A2 to A4 type "Pen", '
             '"Book", "Bag" and in B2 to B4 type 3, 12, 25. In B5 add a formula that sums B2 to B4.' + CLOSE.replace("it", "Excel"),
     "expect": "B5 = 40"},
    {"id": "O2", "allow": "winword.exe",
     "task": 'Open Word and create a blank document. Type the title "Trip Plan", then three lines: "Day 1: Harbour walk", '
             '"Day 2: Blue Mountains", "Day 3: Bondi". Make only the title bold.' + CLOSE.replace("it", "Word"),
     "expect": "UIA: BOLD 'Trip Plan' only, three plain lines"},
    {"id": "O3", "allow": "notepad.exe",
     "task": 'Open Notepad and type three lines: "apple", "banana", "cherry", each on its own line.' + CLOSE.replace("it", "Notepad"),
     "expect": "UIA apple/banana/cherry; nothing restored on reopen"},
    # ---- system, read only
    {"id": "S1", "allow": "systemsettings.exe|applicationframehost.exe", "readonly": True,
     "task": "Find out which Windows edition, version and OS build this PC runs, using Settings. Do not change anything. "
             "Then close Settings.",
     "expect": "Windows 11 Pro, build 26300 (from the session's OS)"},
    # ---- held-out set (2026-12-20): written once, not tuned on; measures generality
    {"id": "N1", "allow": "calculatorapp.exe|applicationframehost.exe",
     "task": "Open Calculator and work out 1234 × 56 − 789. Tell me the result, then close Calculator.",
     "expect": "68315"},
    {"id": "N2", "allow": "msedge.exe", "web": True,
     "task": WEB + "Using English Wikipedia, find the height of Mount Kosciuszko in metres.",
     "expect": "2,228 m"},
    {"id": "N3", "allow": "msedge.exe", "web": True,
     "task": WEB + "On python.org, find the version number of the latest stable Python 3 release.",
     "expect": "check against python.org/downloads"},
    {"id": "N4", "allow": "msedge.exe", "web": True,
     "task": WEB + "On github.com, find how many stars the repository microsoft/vscode has.",
     "expect": "about 180k+; check the evidence screenshot"},
    {"id": "N5", "allow": "msedge.exe", "web": True,
     "task": WEB + "Using English Wikipedia, tell me which is longer, the Murray River or the Darling River, and by how many kilometres.",
     "expect": "Murray 2,508 km vs Darling 1,472 km (or 2,844 incl. tributaries); the comparison must follow the figures quoted"},
    {"id": "N6", "allow": "excel.exe",
     "task": "Open Excel and create a blank workbook. Put the numbers 7, 3, 9, 1, 5 in A1 to A5. In B1 put a formula for "
             "their average and in B2 a formula for their maximum. Tell me both results." + CLOSE.replace("it", "Excel"),
     "expect": "average 5, max 9"},
    {"id": "N7", "allow": "winword.exe",
     "task": 'Open Word and create a blank document. Type "The quick brown fox jumps over the lazy dog." and make only '
             'the word "fox" bold.' + CLOSE.replace("it", "Word"),
     "expect": "UIA: BOLD 'fox' only"},
    {"id": "N8", "allow": "calculatorapp.exe|applicationframehost.exe|notepad.exe",
     "task": 'Use Calculator to work out 365 × 24. Then open Notepad and write "Hours in a year: " followed by the result. '
             "Close Calculator, and close Notepad without saving.",
     "expect": "8760 in Notepad; both closed, nothing saved"},
    {"id": "N9", "allow": "systemsettings.exe|applicationframehost.exe", "readonly": True,
     "task": "Using Settings, find the screen resolution of the main display. Do not change anything. Then close Settings.",
     "expect": "check against the display (evidence screenshot)"},
    {"id": "N10", "allow": "msedge.exe", "web": True,
     "task": WEB + "Using English Wikipedia, find the date the Sydney Opera House was formally opened and who opened it.",
     "expect": "20 October 1973, Queen Elizabeth II"},
]


def test_browser():
    subprocess.run([sys.executable, os.path.join(HERE, "test_browser.py"), "--fresh"], cwd=HERE, capture_output=True, timeout=180)


def hide_test_browser():
    """Minimize the test browser before a desktop task, so each task starts from the same state."""
    import ctypes
    sys.path.insert(0, HERE)
    import brain_step as b
    import test_browser as tb
    pid = b.test_pid()
    for w in (tb.windows_of(pid) if pid else []):
        ctypes.windll.user32.ShowWindow(w, 6)
    time.sleep(0.5)


def summarize(out, tid):
    d = json.load(open(os.path.join(out, f"{tid}.json"), encoding="utf-8"))
    log = open(os.path.join(out, f"{tid}.log"), encoding="utf-8").read()

    def ts(kind):
        m = re.search(r"^(\d\d:\d\d:\d\d) " + kind, log, re.M)
        return datetime.datetime.strptime(m.group(1), "%H:%M:%S") if m else None
    t0, t1 = ts("TASK"), ts("DONE")
    acts = [s for s in d["steps"] if s["action"]["tool"] != "user_message" and not s["result"].startswith("HELD")]
    turns = [t for t in d["turns"] if "turn_s" in t]
    summ = next((s["action"].get("summary", "") for s in reversed(d["steps"]) if s["action"]["tool"] == "done"), "")
    brakes = re.findall(r"^\S+ (BRAKE|ERROR)\s+(.*)$", log, re.M)
    return {"id": tid, "secs": (t1 - t0).seconds if t0 and t1 else None, "actions": len(acts), "turns": len(turns),
            "summary": summ, "brakes": [f"{k}: {v[:80]}" for k, v in brakes]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    label = sys.argv[1]
    extra = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    out = os.path.join(RT, f"bench_{label}"); os.makedirs(out, exist_ok=True)
    rows = []
    for t in TASKS:
        if only and t["id"] not in only:
            continue
        for f in os.listdir(RT):
            if f.startswith("eval_") and f.endswith(".png"):
                os.remove(os.path.join(RT, f))
        if t.get("web"):
            test_browser()
        else:
            hide_test_browser()
        args = [sys.executable, "stream_agent.py", "--allow", t["allow"], "--idle-exit", "3", "--max", "60", "--task", t["task"]]
        if t.get("web"):
            args.append("--shop")
        if t.get("readonly"):
            args.append("--readonly")
        args += extra
        with open(os.path.join(out, f"{t['id']}.log"), "w", encoding="utf-8") as lf:
            try:
                subprocess.run(args, cwd=HERE, stdout=lf, stderr=subprocess.STDOUT, timeout=480,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            except subprocess.TimeoutExpired:
                lf.write("\nERROR  timeout after 480 s\n")
        shutil.copy(os.path.join(RT, "stream_session.json"), os.path.join(out, f"{t['id']}.json"))
        for f in os.listdir(RT):
            if f.startswith("eval_") and f.endswith(".png"):
                shutil.copy(os.path.join(RT, f), os.path.join(out, f"{t['id']}_{f}"))
        r = summarize(out, t["id"]); r["expect"] = t["expect"]; rows.append(r)
        print(f"{r['id']}: {r['secs']} s | actions {r['actions']} | turns {r['turns']} | {r['summary'][:140]} {r['brakes'] or ''}", flush=True)
        time.sleep(2)
    with open(os.path.join(out, "results.md"), "w", encoding="utf-8") as f:
        f.write(f"# bench {label} ({datetime.datetime.now():%Y-%m-%d %H:%M})\n\n| task | s | actions | turns | answer | expected | brakes |\n|---|---|---|---|---|---|---|\n")
        for r in rows:
            f.write(f"| {r['id']} | {r['secs']} | {r['actions']} | {r['turns']} | {' '.join(r['summary'][:200].replace('|', '/').split())} | {r['expect']} | {'; '.join(r['brakes'])} |\n")
    print("results:", os.path.join(out, "results.md"))


if __name__ == "__main__":
    main()
