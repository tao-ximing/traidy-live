"""Between MiniSkydive's server and the desk: its commands come in one at a time over loopback, are held against the boundaries
and then carried out with its own hands. attempt.py uses Sky as the shell of a task."""
import asyncio
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import requests

import desk as d

NOTCH = 100  # pixels of one notch of the wheel
SILENT = ("noop", "done", "say", "escalate", "wait", "pen", "marker", "label", "caption", "clear")
CLICKS = dict(click="left_click", double_click="double_click", right_click="right_click")
OWN = ("open_app", "open_url")  # carried out by the desk: these keep to the test browser and the test VS Code
SCREEN = (1920, 1080)
HTTP = requests.Session()
HTTP.trust_env = False


def action(cmd: dict) -> d.Action | None:
    """What the boundaries have to look at for a command; None when this computer has no such action."""
    verb, a, (w, h) = cmd["verb"], cmd["args"], cmd["size"] or SCREEN

    def at(x, y) -> tuple:
        return tuple(max(0.0, min(1000.0, float(v) * 1000 / n)) for v, n in zip((x, y), (w, h)))
    if verb in CLICKS and a.get("button", "left") in ("left", "right"):
        return d.Action("right_click" if a.get("button") == "right" else CLICKS[verb], at(a["x"], a["y"]))
    if verb == "drag":
        return d.Action("left_click_drag", at(a["x1"], a["y1"]), at(a["x2"], a["y2"]))
    if verb == "stroke" and a.get("points"):
        return d.Action("left_click_drag", at(*a["points"][0]), at(*a["points"][-1]))
    if verb in ("circle", "ellipse"):
        return d.Action("left_click_drag", at(a["cx"], a["cy"]), at(a["cx"], a["cy"]))
    if verb in ("mouse_down", "mouse_up", "click", "move"):
        return d.Action("left_click", at(a["x"], a["y"]))
    if verb == "scroll":
        n = max(1, min(30, round(abs(a.get("dy") or 0) / NOTCH)))
        return d.Action("scroll", at(a["x"], a["y"]), notches=-n if (a.get("dy") or 0) > 0 else n)
    if verb in ("type", *OWN):
        return d.Action(verb, text=str(a.get("text", "")))
    if verb in ("press", "hotkey"):
        return d.Action("key", keys=tuple(str(k).lower() for k in a.get("keys", [])))
    return None


class Sky:
    """One task: words go to the server, commands come back through Gate."""
    url, now, timeout = "", None, 660  # the server; the one that is working; the longest a request may take

    def __init__(self, desk, note=lambda *_, **__: None, work: Path | None = None):
        self.desk, self.note, self.work, self.over = desk, note, work, threading.Event()
        self.failed: list[str] = []
        self.acting: float | None = None  # since when an action is under way
        self.busy, self.last, self.steps = False, time.monotonic(), 0
        self.asked, self.guard = 0, threading.Lock()  # requests under way
        HTTP.post(self.url + "/v1/context/clear", json={}, timeout=10).raise_for_status()
        Sky.now = self

    def start(self) -> list:
        t = threading.Thread(target=self.clock, daemon=True)
        t.start()
        return [t]

    def clock(self) -> None:
        while not self.over.wait(15):
            if self.asked:
                self.note("model")  # a request is under way: not asleep; the task's own time limit ends it

    def hear(self, text: str) -> None:
        if self.work and not self.steps and not self.asked:
            text += f" The files of this task are in {self.work}."
        with self.guard:
            self.asked, self.busy, self.last = self.asked + 1, True, time.monotonic()
        threading.Thread(target=self.ask, args=(text,), daemon=True).start()

    def ask(self, text: str) -> None:
        try:
            with requests.post(self.url + "/v1/input/text", json=dict(text=text, wait=True), timeout=self.timeout) as r:
                if r.ok:
                    result = r.json()
                    self.note("ended", result=str(result)[:600])
                    if result.get("status") == "completed":  # its last word was the result, not a question to answer
                        self.note("turn", line="done", ms=0)
                elif not (self.over.is_set() or self.asked > 1):  # stopped or replaced: not a fault
                    self.fail(f"HTTP {r.status_code}")
        except requests.RequestException as e:
            if not self.over.is_set():
                self.fail(type(e).__name__)
        with self.guard:
            self.asked -= 1
            self.busy = self.asked > 0

    def fail(self, why: str) -> None:
        self.failed.append(why)
        self.over.set()

    def carry_out(self, cmd: dict) -> str | None:
        """Called for every command; returns what went wrong."""
        if self.over.is_set():
            return "the task has ended"
        verb, text, now = cmd["verb"], str(cmd["args"].get("text", "")), time.monotonic()
        line = json.dumps(dict(action="say", text=text)) if verb == "say" else cmd["raw"]
        self.note("turn", line=line[:300], ms=round((now - self.last) * 1000))  # since the last action was over
        self.last = now
        if verb == "say":
            self.note("say", text=text)
        if verb in SILENT:
            return None
        self.steps += 1
        self.acting = now
        try:
            error = self.hand(cmd)
        except Exception as e:  # noqa: BLE001 - told to the model, as MiniSkydive does
            error = f"{type(e).__name__}: {e}"
        self.acting, self.last = None, time.monotonic()
        self.note("did", what=cmd["raw"][:300], error=error)
        return error

    def hand(self, cmd: dict) -> str | None:
        a = action(cmd)
        if a is None:
            return f"{cmd['verb']} is not an action on this computer"

        def send() -> str | None:
            from skydive_agent import types
            r = asyncio.run(d.we.WindowsExecutor(app_open_wait_ms=0, coord_space="pixel").execute(
                types.ActionCommand(verb=cmd["verb"], args=cmd["args"], raw=cmd["raw"]), types.ScreenFrame(b"", *(cmd["size"] or SCREEN))))
            return None if r.ok else r.error or "it failed"
        return self.desk.do(a, send)

    def end(self, threads: list) -> None:
        self.over.set()
        try:
            HTTP.post(self.url + "/v1/control/stop", json={}, timeout=10)
        except requests.RequestException as e:
            self.note("stop failed", error=type(e).__name__)
        for t in threads:
            t.join(5)


class Gate(BaseHTTPRequestHandler):
    def do_POST(self):
        cmd = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body = json.dumps(dict(error=Sky.now.carry_out(cmd) if Sky.now else "no task")).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
