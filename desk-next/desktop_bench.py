"""Real-desktop runs through the archived shell (desk-agent/stream_agent.py) with local Qwen4 as the brain.

  python desktop_bench.py old22 LABEL [--only W1,O2]    archived 22, its own bench.py and expectations
  python desktop_bench.py hard20 LABEL [--only 1,9]     frozen Hard20 prompts and graders
  python desktop_bench.py voice LABEL [--only V1,V3]    spoken tasks, finished sentences vs partial words (voice_trial.py)

The shell, its UIA tools, executor checks, protected-app list and takeover detection are unchanged;
only BRAIN_URL / BRAIN_MODEL point its brain at the local service. Hard20 sources and boards are
served on loopback into the isolated test Edge; Office tasks use a fresh Excel or Word instance that
this process owns and reads back before discarding. 13 needs a game, 18 and 20 are streaming-only:
they are not run here. Evidence goes to runtime/desktop/<LABEL>/<case>/.
"""

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
AGENT = ROOT.parent / "desk-agent"
AGENT_PY = os.environ.get("DESK_AGENT_PYTHON", r"C:\Python313\python.exe")
OUT = ROOT / "runtime" / "desktop"
BOARDS = (9, 10, 11, 12, 14, 15, 16, 19)
WEB = (2, 3, 4)
EXCEL = (1, 5, 6, 7, 17)
NOT_HERE = {13: "needs a game adapter", 18: "streaming-only", 20: "streaming-only"}
BOARD_NOTE = "The task is on the page open in the browser window in front; act on it with the mouse."
SOURCE_NOTE = "The test sources are linked from the page open in the browser window in front."
OFFICE_NOTE = ("The evaluator reads the open documents after you finish: leave every document open, "
               "do not save or close it.")


def office_free():
    """Refuse to start while the user's own Excel or Word is running."""
    import psutil
    busy = {p.info["name"].lower() for p in psutil.process_iter(["name"]) if p.info["name"]}
    clash = busy & {"excel.exe", "winword.exe"}
    if clash:
        sys.exit(f"stop: {', '.join(sorted(clash))} already running; close it first")


def to_front(hwnd):
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    ft = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    me = k.GetCurrentThreadId()
    u.AttachThreadInput(me, ft, True)
    u.ShowWindow(hwnd, 3)
    u.SetForegroundWindow(hwnd)
    u.AttachThreadInput(me, ft, False)


def open_in_test_edge(url):
    """Start or reuse the archived isolated Edge profile, then open url in it."""
    subprocess.run([AGENT_PY, "test_browser.py", "--fresh"], cwd=AGENT, capture_output=True, timeout=180, check=True)
    edge = os.environ.get("TEST_EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    profile = AGENT / "runtime" / "edge-test-profile"
    subprocess.run([edge, f"--user-data-dir={profile}", url], timeout=30)
    time.sleep(3)


def minimize_test_edge():
    subprocess.run([AGENT_PY, "-c", "import bench; bench.hide_test_browser()"], cwd=AGENT,
                   capture_output=True, timeout=60)


def agent(task, allow, folder, env, max_actions=80, timeout=480, web=False):
    """One archived-shell attempt; returns the shell's session record."""
    args = [AGENT_PY, "stream_agent.py", "--allow", allow, "--idle-exit", "3", "--max", str(max_actions),
            "--task", task] + (["--shop"] if web else [])
    rt = AGENT / "runtime"
    for f in rt.glob("eval_*.png"):
        f.unlink()
    with open(folder / "agent.log", "w", encoding="utf-8") as log:
        try:
            subprocess.run(args, cwd=AGENT, stdout=log, stderr=subprocess.STDOUT, timeout=timeout,
                           env={**env, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired:
            log.write(f"\nERROR  timeout after {timeout} s\n")
    session = rt / "stream_session.json"
    shutil.copy(session, folder / "session.json")
    for f in rt.glob("eval_*.png"):
        shutil.copy(f, folder / f.name)
    return json.loads(session.read_text(encoding="utf-8"))


def answer_of(session):
    done = [s for s in session.get("steps", []) if s.get("action", {}).get("tool") == "done"]
    return str(done[-1]["action"].get("summary", "")) if done else ""


def office(kind, stack):
    import win32com.client
    app = win32com.client.DispatchEx("Excel.Application" if kind == "excel" else "Word.Application")
    app.Visible = True
    app.DisplayAlerts = False if kind == "excel" else 0

    def quit_app():
        try:
            for doc in list(app.Workbooks if kind == "excel" else app.Documents):
                doc.Close(False) if kind == "excel" else doc.Close(0)
            app.Quit()
        except Exception as err:   # the app may already be gone; record and continue the batch
            print("office close:", kind, type(err).__name__, flush=True)
    stack.callback(quit_app)
    return app


def hard_case(k, folder, env):
    from desktop_pages import Fixture, serve
    import hard_tools as ht
    from hard_data import GOALS

    task = GOALS[k]
    fx = Fixture(k)
    allow = ["msedge.exe"] if fx.sources or fx.board else []
    notes = []
    result = dict(k=k, task=task)
    with ExitStack() as stack:
        server, url = serve(fx)
        stack.callback(server.shutdown)
        book = word = None
        if k in EXCEL:
            excel = office("excel", stack)
            wb = excel.Workbooks.Add()
            book = ht.setup(k, SimpleNamespace(doc=wb))
            allow.append("excel.exe")
        if k in (8, 17):
            wapp = office("word", stack)
            word = wapp.Documents.Add()
            if k == 8:
                ht.make_doc(word, folder)
            allow.append("winword.exe")
        if fx.sources or fx.board:
            open_in_test_edge(url)
            notes.append(BOARD_NOTE if fx.board else SOURCE_NOTE)
        else:
            minimize_test_edge()
            to_front(excel.Hwnd if k in EXCEL else wapp.ActiveWindow.Hwnd)
        if book or word:
            notes.append(OFFICE_NOTE)
        prompt = task + " " + " ".join(notes)
        result["prompt"] = prompt
        timeout = 75 if k == 19 else 480
        session = agent(prompt, "|".join(allow), folder, env, timeout=timeout, web=bool(fx.sources))
        answer = answer_of(session)
        page = fx.result()
        result.update(answer=answer, seen=page["seen"], events=page["events"],
                      actions=len([s for s in session.get("steps", []) if s["action"]["tool"] != "user_message"]))
        try:
            if fx.board:
                result["score"] = page["score"]
            elif k in WEB:
                result["score"] = bool(ht.web_grade(k, set(page["seen"]), answer))
            elif k in EXCEL:
                sheets = {ws.Name: ws for ws in wb.Worksheets}
                report = word.Content.Text if word is not None else ""
                result["score"] = bool(ht.excel_grade(k, sheets, set(page["seen"]), answer, report))
                result["sheets"] = {n: ht.read(ws) for n, ws in sheets.items()}
            elif k == 8:
                result["score"] = bool(ht.grade_word(word))
                result["document"] = word.Content.Text
        except Exception as err:   # a closed document cannot be read back: a failed attempt, kept visible
            result["score"] = False
            result["grade_error"] = f"{type(err).__name__}: {err}"
    return result


def run_hard(label, only, env):
    office_free()
    out = OUT / label
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for k in only or range(1, 21):
        folder = out / str(k)
        if k in NOT_HERE:
            rows.append(dict(k=k, skipped=NOT_HERE[k]))
            continue
        if (folder / "result.json").exists():
            rows.append(json.loads((folder / "result.json").read_text(encoding="utf-8")))
            continue
        folder.mkdir(exist_ok=True)
        start = time.perf_counter()
        r = hard_case(k, folder, env)
        r["wall_s"] = round(time.perf_counter() - start, 1)
        (folder / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        rows.append(r)
        print(k, r.get("score"), r.get("actions"), r["wall_s"], r.get("grade_error", ""), flush=True)
    write_summary(out, rows)


def write_summary(out, rows):
    lines = ["| case | score | actions | s | answer / note |", "|---|---|---|---|---|"]
    for r in rows:
        note = r.get("skipped") or r.get("grade_error") or " ".join(str(r.get("answer", "")).split())[:160]
        lines.append(f"| {r['k']} | {r.get('score', '-')} | {r.get('actions', '-')} | {r.get('wall_s', '-')} | {note.replace('|', '/')} |")
    (out / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=("old22", "hard20", "voice"))
    p.add_argument("label")
    p.add_argument("--only")
    a = p.parse_args()
    from run import service
    folder = OUT / a.label
    folder.mkdir(parents=True, exist_ok=True)
    with service("q4", folder) as (url, alias):
        env = {**os.environ, "BRAIN_URL": url + "/v1/chat/completions", "BRAIN_MODEL": alias}
        if a.suite == "old22":
            office_free()
            cmd = [AGENT_PY, "bench.py", "q4_" + a.label] + (["--only", a.only] if a.only else [])
            subprocess.run(cmd, cwd=AGENT, env={**env, "PYTHONIOENCODING": "utf-8"}, check=False)
        elif a.suite == "voice":
            cmd = [AGENT_PY, "voice_trial.py", a.label] + (["--only", a.only] if a.only else [])
            subprocess.run(cmd, cwd=AGENT, env={**env, "PYTHONIOENCODING": "utf-8"}, check=False)
        else:
            only = [int(x) for x in a.only.split(",")] if a.only else None
            run_hard(a.label, only, env)


if __name__ == "__main__":
    main()
