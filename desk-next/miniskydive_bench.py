"""MiniSkydive (DeepSeek) on the same real-desktop cases as the archived shell: old22 and Hard20 case 20.

Same task texts (desk-agent/bench.py TASKS, hard_data.GOALS[20]), same test Edge for web tasks, same case-20
grader (desktop_flow.grade20). MiniSkydive has no protected-app policy, so a watchdog here stops it
(POST /v1/control/stop) the moment a protected window (the archived shell's protect.is_protected: chats,
notes, the user's own browsers, shells, ...) comes to the front. Start search is allowed. Any hit ends the whole run (fail closed); every browser open is pinned to the
isolated test Edge (SKYDIVE_BROWSER_EXE, a local change to MiniSkydive's executor).
Case 20 instructions go in as MiniSkydive's own text input (/v1/input/text), the path its voice finals take:
each one is submitted without waiting at the case's gap; the last waits for the run to end.

  python miniskydive_bench.py LABEL [--only W1,N1,20-1]     (old22 ids and 20-0.5 / 20-1 / 20-2 / 20-5)
"""
import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent / "desk-agent"
SKY = HERE.parent / "miniskydive"
sys.path.insert(0, str(AGENT))
import bench as old   # noqa: E402  (task texts only)
import protect        # noqa: E402

from hard_data import GOALS          # noqa: E402
import desktop_bench as db          # noqa: E402
import desktop_flow as df           # noqa: E402
import bench_guard as guard         # noqa: E402
from person_watch import PersonWatch  # noqa: E402

BASE = "http://127.0.0.1:8790"
OUT = HERE / "runtime" / "desktop" / "miniskydive"
START = ("startmenuexperiencehost.exe", "searchhost.exe", "shellexperiencehost.exe")
u = ctypes.windll.user32


def proc_of(hwnd):
    import psutil
    pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return "?"


class Watchdog(threading.Thread):
    """Halts the run for good when the person is back or a protected window is in front: from then on no request
    goes out, nothing is closed, and a task that is still going is told to stop until the run has ended."""

    def __init__(self):
        super().__init__(daemon=True)
        self.on = threading.Event(); self.hits = []; self.violation = threading.Event()
        self.before = guard.running()
        self.person = PersonWatch().start()

    def halted(self):
        return self.violation.is_set() or self.person.back()

    def check(self):
        if self.halted():
            raise guard.Halted("; ".join(self.hits) or "the person used the mouse or keyboard")

    def halt(self, why):
        self.hits.append(why); self.violation.set()

    def protected_in_front(self):
        h = u.GetForegroundWindow()
        if not h or proc_of(h) in START or not protect.is_protected(h) or test_edge_window(h) or own_window(h):
            return None
        pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
        return f"{proc_of(h)} pid={pid.value} test_pid={test_edge_pid()} title={b.value[:60]!r}"

    def run(self):
        while True:
            time.sleep(0.1)
            if not self.violation.is_set():
                if self.person.back():
                    self.halt("the person used the mouse or keyboard")
                elif self.on.is_set() and (seen := self.protected_in_front()):
                    self.halt(seen)
            if self.violation.is_set():
                try:
                    requests.post(BASE + "/v1/control/stop", json={}, timeout=5)
                except Exception:
                    pass   # the server is already gone


MINIMIZED = []   # windows this run minimized, restored at the end


def clear_screen(keep_pid=None):
    """MiniSkydive sends the whole primary screen to DeepSeek: minimize every other visible window first (as our
    run_trial.py did). Only minimizes; restore_windows puts them back when the run ends."""
    import ctypes.wintypes as wt

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h) and not u.IsIconic(h) and not u.GetWindow(h, 4) and u.GetWindowTextLengthW(h):
            pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            if pid.value != keep_pid and b.value != "Program Manager":
                u.ShowWindow(h, 6); MINIMIZED.append(h)
        return True
    u.EnumWindows(cb, 0)
    desktop = u.GetShellWindow()
    u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)   # a key event lets the foreground move
    u.SetForegroundWindow(desktop)
    time.sleep(0.5)


def restore_windows(quiet=False):
    """quiet: the person is using the computer, so their windows come back without taking the focus."""
    for h in reversed(MINIMIZED):
        if u.IsWindow(h) and u.IsIconic(h):
            u.ShowWindow(h, 4 if quiet else 9)
    MINIMIZED.clear()


def test_edge_window(h):
    """An Edge window whose process runs the isolated test profile (by its command line, not the pid file, which
    lags a moment while the test Edge restarts between web cases)."""
    import psutil
    pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    try:
        p = psutil.Process(pid.value)
        return p.name().lower() == "msedge.exe" and "edge-test-profile" in " ".join(p.cmdline())
    except Exception:
        return False


SERVER_PID = [None]


def own_window(h):
    """A window of a process MiniSkydive's server started itself (e.g. the error box of its `cmd /c start`
    fallback when an app name is not found): its own, not one of the user's apps."""
    import psutil
    if not SERVER_PID[0]:
        return False
    pid = ctypes.c_ulong(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    try:
        return any(p.pid == SERVER_PID[0] for p in psutil.Process(pid.value).parents())
    except Exception:
        return False


def test_edge_pid():
    try:
        return int((AGENT / "runtime" / "test_browser.pid").read_text().strip())
    except Exception:
        return None


def warmup(brain):
    """The first image request to a fresh Basalt engine took 47 s (q4smoke2 N1). Pay it before any timed case."""
    import base64
    import io
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (1280, 720), (240, 240, 240)).save(buf, "JPEG")
    img = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    t0 = time.perf_counter()
    for _ in range(2):
        requests.post(brain[0] + "/v1/chat/completions", timeout=300, json={
            "model": brain[1], "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": img}},
                                                      {"type": "text", "text": "ok"}]}]}).raise_for_status()
    return round(time.perf_counter() - t0, 1)


def browser_env():
    """Every browser open (open_url, open_app chrome/edge) goes to the isolated test Edge, never the default browser."""
    edge = os.environ.get("TEST_EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    profile = AGENT / "runtime" / "edge-test-profile"
    return {"SKYDIVE_BROWSER_EXE": edge, "SKYDIVE_BROWSER_ARGS": json.dumps([f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble", "--start-maximized"])}


def server(brain=None, config="config.toml", browser=None):
    """brain None: DeepSeek cloud (config.toml). brain (url, alias): a local OpenAI-compatible server, qwen4 dialect."""
    token = os.environ["DEEPSEEK_API_KEY"] if brain is None else "local"
    env = {**os.environ, "SKYDIVE_API_TOKEN": token, "PYTHONIOENCODING": "utf-8",
           **(browser_env() if browser is None else browser)}
    OUT.mkdir(parents=True, exist_ok=True)
    log = open(OUT / "server.log", "a", encoding="utf-8")
    srv = subprocess.Popen([str(SKY / ".venv/Scripts/python.exe"), "-m", "skydive_agent.cli", "serve", "--config",
                            str(config), "--target", "windows", "--live", "--port", "8790",
                            *(["--dialect", "deepseek"] if brain is None else
                              ["--dialect", "qwen4", "--llm-base-url", brain[0] + "/v1", "--model", brain[1]])],
                           cwd=SKY, env=env, stdout=log, stderr=subprocess.STDOUT)
    SERVER_PID[0] = srv.pid
    for _ in range(60):
        try:
            requests.get(BASE + "/v1/config", timeout=2); return srv
        except Exception:
            time.sleep(1)
    srv.kill(); raise SystemExit("MiniSkydive server did not start")


def submit(text, wait, dog, timeout=300):
    dog.check()
    try:
        res = requests.post(BASE + "/v1/input/text", json={"text": text, "wait": wait}, timeout=timeout)
        # A 500 is a task that was stopped or replaced. Stopping here again would stop the one that replaced it.
        return res.json() if res.ok else {"error": f"HTTP {res.status_code}"}
    except Exception as err:
        try:
            requests.post(BASE + "/v1/control/stop", json={}, timeout=5)
        except Exception:
            pass
        return {"error": f"{type(err).__name__}: {err}"}


def quiet(text, dog, timeout):
    """submit for a thread of its own: a halted run is a result, not a traceback."""
    try:
        return submit(text, True, dog, timeout)
    except guard.Halted as err:
        return {"error": f"halted: {err}"}


def commands(result):
    return [r.get("raw", "") for s in result.get("steps", []) or [] for r in (s.get("actions") or [])]


def answer_of(result):
    said = [re.sub(r'^(say|done)\s+"?|"$', "", c) for c in commands(result) if c.startswith(("say", "done"))]
    return " | ".join(said)


def cleanup(dog):
    left = guard.clean_up(dog.before, dog.halted, OUT / "left_documents")
    if left:
        print("left open:", "; ".join(left), flush=True)
        if not dog.halted():   # the next case would run into it
            dog.halt("something this run did not make is open")


def old22_case(t, dog):
    dog.check()
    if t.get("web"):
        subprocess.run([db.AGENT_PY, "test_browser.py", "--fresh"], cwd=AGENT, capture_output=True, timeout=180)
        clear_screen(keep_pid=test_edge_pid())
        subprocess.run([db.AGENT_PY, "test_browser.py"], cwd=AGENT, capture_output=True, timeout=180)   # back in front
    else:
        clear_screen()
    time.sleep(1); dog.check()
    dog.on.set(); t0 = time.time()
    r = submit(t["task"], True, dog)
    dog.on.clear()
    row = {"id": t["id"], "secs": round(time.time() - t0, 1), "status": r.get("status") or r.get("error"),
           "steps": len(r.get("steps", []) or []), "answer": answer_of(r)[:400], "expect": t.get("expect", ""),
           "watchdog": list(dog.hits), "commands": commands(r)}
    cleanup(dog)
    return row, r


def board_case(cid, dog):
    """H<k>: a frozen Hard20 board. L<Task>: one of live_tasks.py. Real mouse on a loopback page in the test Edge."""
    from desktop_pages import Fixture, LiveFixture, serve
    from live_tasks import TASKS as LIVE
    task = LIVE[cid[1:]]() if cid[0] == "L" else None
    fx = LiveFixture(task) if task else Fixture(int(cid[1:]))
    text = (task.speech if task else GOALS[fx.k]) + " " + db.BOARD_NOTE
    limit = task.seconds if task else 70 if fx.k == 19 else 150
    dog.check()
    srv, url = serve(fx)
    try:
        clear_screen()
        db.open_in_test_edge(url)
        dog.on.set()
        if task:
            task.start = time.monotonic()
        t0 = time.time(); box = {}; told = False
        job = threading.Thread(target=lambda: box.update(quiet(text, dog, limit + 60)), daemon=True)
        job.start()
        while job.is_alive() and not dog.halted() and time.time() - t0 < limit and not (task and task.done()):
            if task and task.later and not told and task.first_click and time.monotonic() - task.first_click > task.later[0]:
                told = True; task.changed_at = time.monotonic()
                # The new request takes the old one's place, which ends the old call: from here wait for the new one.
                job = threading.Thread(target=lambda: box.update(quiet(task.later[1], dog, limit + 60)), daemon=True)
                job.start()
            time.sleep(0.05)
        secs = round(time.time() - t0, 1)
        requests.post(BASE + "/v1/control/stop", json={}, timeout=5); job.join(10)
        page = fx.result()
    finally:
        dog.on.clear(); srv.shutdown()
    row = {"id": cid, "secs": secs, "score": page["score"], "clicks": len(page["events"]),
           "status": box.get("status") or box.get("error"), "watchdog": list(dog.hits), "commands": commands(box)}
    return row, {"result": box, "page": page, "log": task.log if task else None}


class Acts:   # grade20 checks for digits typed into Calculator; MiniSkydive's commands stand in for the shell log
    def __init__(self, cmds):
        self.cmds = cmds

    def acts(self):
        return [f'{{"tool": "type", "text": {json.dumps(c)}}} calculator ->' for c in self.cmds
                if c.startswith(("type", "press", "hotkey"))]


def case20(interval, dog):
    import win32com.client
    dog.check(); clear_screen()
    parts = GOALS[20].split(" | ")
    parts[0] += " (The document app here is Microsoft Word.)"
    dog.on.set(); t0 = time.time(); sent = []
    for i, text in enumerate(parts[:-1]):
        submit(text, False, dog, 30); sent.append((round(time.time() - t0, 2), text))
        time.sleep(interval)
    r = submit(parts[-1], True, dog, 240); sent.append((round(time.time() - t0, 2), parts[-1]))
    dog.on.clear()
    hist = requests.get(BASE + "/v1/history", timeout=20).text
    cmds = re.findall(r'"raw":\s*"((?:[^"\\]|\\.)*)"', hist)
    try:
        word = win32com.client.GetActiveObject("Word.Application")
        grade = df.grade20(word, Acts([c.encode().decode("unicode_escape", "ignore") for c in cmds]))
    except Exception as err:
        grade = {"error": f"{type(err).__name__}: {err}"}
    row = {"id": f"20-{interval:g}", "secs": round(time.time() - t0, 1), "grade": grade, "watchdog": list(dog.hits),
           "passed": sum(1 for k in ("layout", "mouse_math", "content", "bold_center", "red") if grade.get(k)),
           "status": r.get("status") or r.get("error")}
    cleanup(dog)
    return row, {"last": r, "sent": sent}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("label"); p.add_argument("--only")
    p.add_argument("--brain", choices=["deepseek", "q4"], default="deepseek")
    p.add_argument("--live", action="store_true", help="one engine session that screens and words flow into (q4 only)")
    p.add_argument("--no-wake", action="store_true", help="screen changes do not start a turn, as in miniskydive_voice.py (q4 only)")
    p.add_argument("--edge", type=int, default=SCREEN_EDGE, help="width of the screenshots (q4 only)")
    a = p.parse_args()
    if a.no_wake and a.brain != "q4":
        p.error("--no-wake needs --brain q4")
    if a.live and a.brain != "q4":
        p.error("--live needs --brain q4")
    import psutil
    busy = {q.info["name"].lower() for q in psutil.process_iter(["name"]) if q.info["name"]}
    clash = busy & {"excel.exe", "winword.exe", "notepad.exe"}
    if clash:
        sys.exit(f"stop: {', '.join(sorted(clash))} already running; close it first")
    ids = a.only.split(",") if a.only else [t["id"] for t in old.TASKS] + ["20-0.5", "20-1", "20-2", "20-5"]
    out = OUT / a.label; out.mkdir(parents=True, exist_ok=True)
    import contextlib
    with contextlib.ExitStack() as stack:
        brain = None
        if a.brain == "q4":   # local Qwen4 on Basalt, the same weights and service our shell uses
            from run import service
            brain = stack.enter_context(service("q4", out, realtime=a.live, steady=not a.live))
            print(json.dumps({"brain": brain, "warmup_s": warmup(brain)}), flush=True)
        cfg = mb_config(out, a.live, a.no_wake, a.edge) if brain else SKY / "config.toml"
        run_all(ids, out, brain, cfg)


# Width of the screenshots. 1920 reads small text better but is too slow for moving targets (CHANGELOG v0.23).
SCREEN_EDGE = 1280
# What makes the local model answer sooner, measured on the pretend screen (same place).
QUICK = {"settle_early": "true", "short_steps": "true", "read_ahead": "true"}


def quick_steps(text, edge=SCREEN_EDGE):
    """The [agent] section of a MiniSkydive config with the settings above."""
    assert text.count("[agent]\n") == 1
    text, n = re.subn(r"(?m)^watch_max_edge = \d+", f"watch_max_edge = {edge}", text)
    assert n == 1
    return text.replace("[agent]\n", "[agent]\n" + "".join(f"{k} = {v}\n" for k, v in QUICK.items()))


def mb_config(out, live=False, no_wake=False, edge=SCREEN_EDGE):
    """MiniSkydive assumes a 128K window; the local engine has BASALT_MAX_CONTEXT. Tell it the real size so it
    evicts old turns before the engine refuses the request."""
    ctx = int(os.environ.get("BASALT_MAX_CONTEXT", "16384"))
    text = (SKY / "config.toml").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^max_tokens = \d+.*$", f"max_tokens = {ctx}", text, count=1)
    text = text.replace('runs_dir = "runs"', f'runs_dir = "{(SKY / "runs").as_posix()}"')
    text = quick_steps(text, edge)
    if live:
        assert text.count("[llm]\n") == 1
        text = text.replace("[llm]\n", "[llm]\nlive_session = true\n")
    if no_wake:
        assert text.count("proactive_screen_watch = true") == 1
        text = text.replace("proactive_screen_watch = true", "proactive_screen_watch = false")
    cfg = out / "config.toml"; cfg.write_text(text, encoding="utf-8")
    return cfg


def run_all(ids, out, brain, cfg):
    srv = server(brain, cfg); dog = Watchdog(); dog.start()
    rows = []
    try:
        for cid in ids:
            if cid.startswith("20-"):
                row, raw = case20(float(cid[3:]), dog)
            elif re.fullmatch(r"H\d+|L[A-Z]\w+", cid):
                row, raw = board_case(cid, dog)
            else:
                row, raw = old22_case(next(t for t in old.TASKS if t["id"] == cid), dog)
            (out / f"{cid}.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            rows.append(row)
            print(json.dumps({k: v for k, v in row.items() if k != "commands"}, ensure_ascii=False, default=str)[:700], flush=True)
            (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            requests.post(BASE + "/v1/context/clear", json={}, timeout=10)   # each case starts from a clean context
            time.sleep(2)
    except guard.Halted:
        print(json.dumps({"stopped": "the person is back, or a protected window came to the front", "seen": dog.hits}), flush=True)
    finally:
        try:
            requests.post(BASE + "/v1/shutdown", timeout=5)
        except Exception:
            pass
        time.sleep(2); srv.kill()
        restore_windows(quiet=dog.halted())
        subprocess.run([db.AGENT_PY, "-c", "import test_browser as t; t.stop()"], cwd=AGENT, capture_output=True, timeout=60)


if __name__ == "__main__":
    main()
