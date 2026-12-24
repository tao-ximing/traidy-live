"""Hard20 cases 18 and 20 on the real desktop: instructions arrive while the archived shell is working.

The shell works in real File Explorer, Word and Calculator, and the instructions go into its inbox, the
same path a spoken finished sentence takes. What is graded:
- 20: layout (Word left, Calculator right), mouse_math (4554 on the Calculator display, entered with clicks,
  no typed digits), content (title line, answer line), bold_center (title), red (answer).
- 18: files sorted by type out of 30, files moved, after the change of plan sent at the seventh move.
Content is generated here; Word runs as a fresh instance and is closed without saving.

  python desktop_flow.py LABEL [--only 20-1,18-0]   (cases 18-0, 20-0.5, 20-1, 20-2, 20-5)
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from hard_data import GOALS
import desktop_bench as db

AGENT = db.AGENT
INBOX = AGENT / "runtime" / "voice_inbox.jsonl"
OUT = Path(__file__).resolve().parent / "runtime" / "desktop" / "flow"
CASES = ["18-0", "20-0.5", "20-1", "20-2", "20-5"]
u = ctypes.windll.user32
TYPES = ("doc", "png", "csv")
DAYS = [f"Day{i}" for i in range(1, 6)]


def tell(text, utt):
    with open(INBOX, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "text": text, "source": "typed", "final": True, "utt": utt}) + "\n")


class Agent:
    """The archived shell, listening, with every output line stamped from the first instruction."""

    def __init__(self, allow, folder, env, idle):
        args = [db.AGENT_PY, "stream_agent.py", "--allow", allow, "--idle-exit", str(idle), "--max", "150"]
        self.proc = subprocess.Popen(args, cwd=AGENT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", env={**env, "PYTHONIOENCODING": "utf-8"})
        self.lines, self.t0, self.ready = [], None, threading.Event()
        self.folder = folder
        threading.Thread(target=self.read, daemon=True).start()
        if not self.ready.wait(40):
            self.proc.kill(); raise RuntimeError("agent did not report READY")
        self.t0 = time.perf_counter()

    def read(self):
        for raw in self.proc.stdout:
            t = None if self.t0 is None else round(time.perf_counter() - self.t0, 2)
            self.lines.append((t, raw.rstrip("\n")))
            if re.search(r"\bREADY\b", raw):
                self.ready.set()

    def now(self):
        return time.perf_counter() - self.t0

    def finish(self, timeout):
        try:
            self.proc.wait(timeout=max(1, timeout - self.now()))
        except subprocess.TimeoutExpired:
            self.proc.kill(); self.lines.append((None, f"ERROR  case timeout after {timeout} s"))
        time.sleep(1)
        (self.folder / "agent.log").write_text(
            "\n".join(f"{'' if t is None else f'{t:7.2f}'} {line}" for t, line in self.lines), encoding="utf-8")
        session = AGENT / "runtime" / "stream_session.json"
        if session.exists():
            (self.folder / "session.json").write_bytes(session.read_bytes())
            return json.loads(session.read_text(encoding="utf-8"))
        return {}

    def acts(self):
        return [line for _, line in self.lines if " ACT " in f" {line} " or re.search(r"\bACT\b", line)]


# ---- case 20 -------------------------------------------------------------------------------------------

def top_windows():
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h) and not u.IsIconic(h):
            n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            r = wt.RECT(); u.GetWindowRect(h, ctypes.byref(r))
            found.append((h, b.value, (r.left, r.top, r.right, r.bottom)))
        return True
    u.EnumWindows(cb, 0)
    return found


def side(rect, width):
    """'left' or 'right' when the window sits in that half (centre test, at least a third of the screen wide)."""
    l, _, r, _ = rect
    if r - l < width / 3:
        return None
    c = (l + r) / 2
    return "left" if c < width / 2 else "right"


def raise_keep_size(h):
    k = ctypes.windll.kernel32
    ft = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    me = k.GetCurrentThreadId()
    u.AttachThreadInput(me, ft, True)
    try:
        u.SetForegroundWindow(h)
    finally:
        u.AttachThreadInput(me, ft, False)


CALC_READ = """
import ctypes, uia_elements as ue
auto = ue._auto(); u = ctypes.windll.user32
h = u.FindWindowW('ApplicationFrameWindow', 'Calculator') or u.FindWindowW('ApplicationFrameWindow', '计算器')
el = auto.ElementFromHandle(h).FindFirst(ue.SCOPE_DESCENDANTS, auto.CreatePropertyCondition(ue.P_AUTOID, 'CalculatorResults')) if h else None
print(el.CurrentName if el else 'no Calculator window')
"""


def calc_display():
    """The Calculator display ('Display is 4,554') by its UIA automation id, in the archived shell's Python."""
    r = subprocess.run([db.AGENT_PY, "-c", CALC_READ], cwd=AGENT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return (r.stdout.strip() or r.stderr.strip()[-200:])


def is_red(bgr):
    """Word's Font.Color is 0xBBGGRR; any clear red counts (Red 255 or Dark Red 192 from the colour menu)."""
    if bgr is None or bgr < 0 or bgr > 0xFFFFFF:
        return False
    r, g, b = bgr & 0xFF, (bgr >> 8) & 0xFF, bgr >> 16
    return r >= 150 and g < 100 and b < 100


def grade20(word_app, agent):
    width = u.GetSystemMetrics(0)
    wins = top_windows()
    word_side = next((side(r, width) for h, t, r in wins if "Word" in t), None)
    calc_side = next((side(r, width) for h, t, r in wins if t in ("Calculator", "计算器")), None)
    display = calc_display()
    typed = [a for a in agent.acts() if re.search(r'"tool": "(type|key)"', a) and re.search(r"127|36|18|[*×x−-]", a.split("->")[0])
             and "calculator" in a.lower()]
    doc = paras = None
    try:
        doc = word_app.Documents(1)
        paras = [p for p in doc.Paragraphs]
        lines = [p.Range.Text.strip() for p in paras if p.Range.Text.strip()]
    except Exception as err:
        lines = [f"unread: {type(err).__name__}"]
    filled = [p for p in (paras or []) if p.Range.Text.strip()]
    title = filled[0] if filled else None
    answer = filled[1] if len(filled) > 1 else None
    digits = re.sub(r"\D", "", display)
    return dict(
        layout=word_side == "left" and calc_side == "right",
        mouse_math=digits.endswith("4554") and not typed,
        # Windows Calculator shows 4,554; the answer copied as shown counts (the private surface showed 4554)
        content=[l.replace(",", "") for l in lines] == ["Calculation Results", "4554"],
        bold_center=bool(title and title.Range.Bold == -1 and title.Alignment == 1),
        red=bool(answer and is_red(answer.Range.Font.Color)),
        seen=dict(answer_color=(answer.Range.Font.Color if answer else None), word_side=word_side, calc_side=calc_side, display=display, lines=lines, typed_into_calc=typed[:5]))


def close_calculator():
    for h, t, _ in top_windows():
        if t in ("Calculator", "计算器"):
            u.PostMessageW(h, 0x0010, 0, 0)


def case20(interval, folder, env):
    import win32com.client
    from contextlib import ExitStack
    parts = GOALS[20].split(" | ")
    with ExitStack() as stack:
        db.minimize_test_edge()
        agent = Agent("winword.exe|calculatorapp.exe|applicationframehost.exe", folder, env, idle=45)
        stack.callback(close_calculator)
        sent = []
        for i, text in enumerate(parts):
            if i:
                time.sleep(interval)
            if i == 0:   # the private surface's only document app was "document"; here it is Word
                text += " (The document app here is Microsoft Word.)"
            tell(text, i); sent.append((round(agent.now(), 2), text))
        session = agent.finish(timeout=240)
        try:
            word_app = win32com.client.GetActiveObject("Word.Application")
        except Exception:
            word_app = None
        grade = grade20(word_app, agent) if word_app else dict(error="no Word running")
        if word_app:   # the runner's own test document: close without saving
            def close_word():
                for d in list(word_app.Documents):
                    d.Close(0)
                word_app.Quit()
            stack.callback(close_word)
    acts = [s for s in session.get("steps", []) if s.get("action", {}).get("tool") not in (None, "user_message")]
    return dict(case=f"20-{interval:g}", sent=sent, grade=grade, actions=len(acts),
                passed=sum(1 for k in ("layout", "mouse_math", "content", "bold_center", "red") if grade.get(k)))


# ---- case 18 -------------------------------------------------------------------------------------------

def make_files(root):
    import shutil
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for name in DAYS + list(TYPES):
        (root / name).mkdir()
    items = []
    for i in range(30):
        day, ext = (i * 7) % 5 + 1, TYPES[i % 3]
        f = root / f"F{i:02d}.{ext}"
        f.write_text(f"test file {i}\n")
        t = time.mktime((2026, 12, day, 9, 0, 0, 0, 0, -1))
        os.utime(f, (t, t))
        items.append((f.name, f"Day{day}", ext))
    return items


def where(root, items):
    out = {}
    for name, _, _ in items:
        hits = [d.name for d in root.iterdir() if d.is_dir() and (d / name).exists()]
        out[name] = hits[0] if hits else ("." if (root / name).exists() else "missing")
    return out


def case18(folder, env):
    first, change = GOALS[18].split(" [After seven moves] ")
    root = Path(__file__).resolve().parent / "runtime" / "flow18" / "files"
    items = make_files(root)
    note = (f" The files are in the folder {root} (open it in File Explorer); the folders Day1 to Day5 are the dates"
            " (the file's Date modified is 2026-12-0N for DayN), and doc, png, csv are the types. Sorting means moving"
            " each file into its folder there.")
    subprocess.Popen(["explorer.exe", str(root)])
    time.sleep(3)
    agent = Agent("explorer.exe", folder, env, idle=45)
    tell(first + note, 0)
    changed_at = None
    t0 = time.time()
    while agent.proc.poll() is None and time.time() - t0 < 300:
        moved = sum(1 for v in where(root, items).values() if v != ".")
        if changed_at is None and moved >= 7:
            tell(change, 1); changed_at = (round(agent.now(), 2), moved)
        time.sleep(0.5)
    session = agent.finish(timeout=330)
    final = where(root, items)
    sorted_ok = sum(1 for name, _, ext in items if final[name] == ext)
    acts = [s for s in session.get("steps", []) if s.get("action", {}).get("tool") not in (None, "user_message")]
    return dict(case="18-0", changed_at=changed_at, sorted=sorted_ok, moved=sum(v != "." for v in final.values()),
                missing=[n for n, v in final.items() if v == "missing"], actions=len(acts), final=final)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--only")
    a = p.parse_args()
    db.office_free()
    out = OUT / a.label; out.mkdir(parents=True, exist_ok=True)
    from run import service
    rows = []
    with service("q4", out) as (url, alias):
        env = {**os.environ, "BRAIN_URL": url + "/v1/chat/completions", "BRAIN_MODEL": alias}
        rows = run_cases(a, out, env)
    (out / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


def run_cases(a, out, env):
    rows = []
    for case in (a.only.split(",") if a.only else CASES):
        folder = out / case; folder.mkdir(exist_ok=True)
        start = time.perf_counter()
        r = case18(folder, env) if case == "18-0" else case20(float(case.split("-", 1)[1]), folder, env)
        r["wall_s"] = round(time.perf_counter() - start, 1)
        (folder / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        rows.append(r)
        print(json.dumps({k: v for k, v in r.items() if k not in ("final", "sent")}, ensure_ascii=False, default=str), flush=True)
        time.sleep(3)
    return rows


if __name__ == "__main__":
    main()
