"""Live voice session with MiniSkydive on the local Qwen4 or on DeepSeek (the person speaks; nothing is scripted).

python miniskydive_voice.py <label> [--brain q4|deepseek]
deepseek: nothing local is loaded; screenshots go to DeepSeek; the key comes from DEEPSEEK_API_KEY.
q4: starts the local Qwen4 (32K context, warmed), MiniSkydive with the qwen4 dialect and the isolated test Edge pinned,
and its floating bar (microphone, status, what was heard, text replies). Speech during a task is sorted first
(agent.talk_while_working). Proactive screen watching is off (it would look at the screen while nobody asked).
Before every click or key the bar asks this process whether the target window may be touched (permit_server).
Ends when runtime/desktop/miniskydive/<label>/STOP exists; everything it started is shut down then.
Transcripts and actions: <label>/mic.log, <label>/server.log, <label>/history.json."""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
import time

import requests

import miniskydive_bench as mb
from run import service



def note(out, text):
    with open(out / "watchdog.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


def pid_of(h):
    import ctypes
    pid = ctypes.c_ulong(); mb.u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def from_bar(h, bar_pid):
    """The venv's python.exe only launches the real one, so the bar's window belongs to a child of our process."""
    import psutil
    try:
        p = psutil.Process(pid_of(h))
        return p.pid == bar_pid or p.ppid() == bar_pid
    except psutil.Error:
        return False


# The user opened these up for the voice session only (2026-12-21). The benchmarks keep protect.py's full list.
ALLOWED = frozenset({"chrome.exe", "steam.exe", "steamwebhelper.exe", "msedge.exe", "firefox.exe"})


def judge(points, bar_pid):
    """May an input action go ahead? Its target is the window under each point, or the one in front for keys.
    Nothing is minimized or stopped: a protected window only makes that single action fail, with the reason."""
    from ctypes import wintypes
    if points:
        targets = [mb.u.GetAncestor(mb.u.WindowFromPoint(wintypes.POINT(x, y)), 2) for x, y in points]
    else:
        targets = [mb.u.GetForegroundWindow()]
    for h in targets:
        if h and from_bar(h, bar_pid):
            if points:
                continue
            return "the text box of your own bar has the focus; click the app you are working in first"
        if h and mb.proc_of(h) in mb.START:
            continue
        if h and mb.proc_of(h).lower() in ALLOWED:
            continue
        if not h or (mb.protect.is_protected(h) and not mb.test_edge_window(h) and not mb.own_window(h)):
            return (f"{mb.proc_of(h) if h else 'an unknown window'} belongs to the user and must not be touched; "
                    "open or bring forward the app you need with open_app / open_url")
    return None


def permit_server(out, bar):
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                asked = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                why = judge(asked["points"], bar["pid"])
            except Exception as err:
                why = f"window check failed ({type(err).__name__})"
            if why:
                note(out, why)
            body = json.dumps({"ok": why is None, "why": why}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


NOTE = ("Open exactly the app the user names, never another one in its place. You may use the user's own browsers and Steam, "
        "including starting games. They are signed in to real accounts: before buying or paying, sending or posting anything, "
        "deleting, uninstalling, or changing account settings, ask with `say` and wait for a yes. Never type passwords. Close "
        "only what the user asked to close, never the whole browser for one tab. You can open chat apps, Notion, Claude, Codex "
        "and terminals when asked, but clicks and keys inside them are blocked; say so if asked for more.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label"); p.add_argument("--brain", choices=["q4", "deepseek"], default="q4")
    p.add_argument("--live", action="store_true", help="one engine session that screens and words flow into (q4 only)")
    p.add_argument("--edge", type=int, default=mb.SCREEN_EDGE, help="width of the screenshots (q4 only)")
    p.add_argument("--lang", choices=["en", "zh"], default="en", help="the language spoken")
    a = p.parse_args()
    if a.live and a.brain != "q4":
        p.error("--live needs --brain q4")
    out = mb.OUT / a.label; out.mkdir(parents=True, exist_ok=True)
    (out / "STOP").unlink(missing_ok=True)
    cfg = out / "config.toml"
    text = (mb.SKY / "config.toml").read_text(encoding="utf-8")
    text = text.replace("proactive_screen_watch = true", "proactive_screen_watch = false")
    text = text.replace('runs_dir = "runs"', f'runs_dir = "{(out / "runs").as_posix()}"')
    assert text.count("[agent]\n") == 1
    text = text.replace("[agent]\n", f"[agent]\ntalk_while_working = true\nlocal_note = {json.dumps(NOTE)}\n")
    if a.brain == "q4":
        text = mb.quick_steps(text, a.edge)
    if a.live:
        assert text.count("[llm]\n") == 1
        text = text.replace("[llm]\n", "[llm]\nlive_session = true\n")
    ctx = int(os.environ.setdefault("BASALT_MAX_CONTEXT", "32768"))
    local = (("max_tokens", ctx), ("reserve_output_tokens", 6400)) if a.brain == "q4" else ()   # DeepSeek keeps MiniSkydive's own window
    for key, value in (*local, ("hangover_ms", 650), ("reflect_mode", '"smart"'),
                       ("early_action_on_partial", "false"), ("language", json.dumps(a.lang))):
        text, n = re.subn(rf"(?m)^{key} = .*$", lambda _: f"{key} = {value}", text, count=1)
        assert n == 1, key
    cfg.write_text(text, encoding="utf-8")
    with contextlib.ExitStack() as stack:
        brain = stack.enter_context(service("q4", out, realtime=a.live, steady=not a.live)) if a.brain == "q4" else None
        print(json.dumps({"brain": brain or "deepseek", "warmup_s": mb.warmup(brain) if brain else 0}), flush=True)
        srv = mb.server(brain, cfg, {})
        bar = {"pid": 0}
        gate = permit_server(out, bar)
        mic = subprocess.Popen([str(mb.SKY / ".venv/Scripts/python.exe"), "windows/miniskydive_win.py",
                                *(["--max-edge", str(a.edge)] if a.brain == "q4" else [])], cwd=mb.SKY,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8", "MINISKYDIVE_LANG": a.lang,
                                    "MINISKYDIVE_PERMIT_URL": f"http://127.0.0.1:{gate.server_port}/", 
                                    # its own settings folder: saved settings would replace the model we just started
                                    "MINISKYDIVE_SETTINGS_DIR": str(out)},
                               stdout=open(out / "mic.log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
        bar["pid"] = mic.pid
        print("READY: speak now", flush=True)
        try:
            while not (out / "STOP").exists():
                if mic.poll() is not None:
                    print("bar closed", flush=True); break
                time.sleep(0.5)
        finally:
            try:
                (out / "history.json").write_text(json.dumps(requests.get(mb.BASE + "/v1/history", timeout=5).json(),
                                                             ensure_ascii=False, indent=1), encoding="utf-8")
                requests.post(mb.BASE + "/v1/shutdown", timeout=5)
            except Exception:
                pass
            mic.kill(); time.sleep(2); srv.kill()
            subprocess.run([mb.db.AGENT_PY, "-c", "import test_browser as t; t.stop()"], cwd=mb.AGENT,
                           capture_output=True, timeout=60)
            print("ended", flush=True)


if __name__ == "__main__":
    main()
