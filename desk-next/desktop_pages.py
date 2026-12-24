"""Loopback pages for running Hard20 on the real desktop in the isolated test Edge.

Source pages show the frozen generated catalogues and record which sources were opened.
Board pages show a hard_visual.Board frame and turn real clicks and drags on it into
Board events, so the frozen graders score real pointer input. Binds 127.0.0.1 only.
"""

import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from hard_data import pages
from hard_visual import Board

BOARD_PAGE = """<!doctype html><title>Board</title>
<style>body{margin:0;background:#202833;display:flex;justify-content:center;align-items:center;height:100vh}
img{max-width:100vw;max-height:100vh;user-select:none;-webkit-user-drag:none}</style>
<img id="f" src="/frame.png" draggable="false">
<script>
const f = document.getElementById('f');
let down = null;
function norm(e) {
  const r = f.getBoundingClientRect();
  return [Math.round((e.clientX - r.left) / r.width * 1000), Math.round((e.clientY - r.top) / r.height * 1000)];
}
f.addEventListener('mousedown', e => { down = norm(e); e.preventDefault(); });
f.addEventListener('mouseup', e => {
  if (!down) return;
  const [x, y] = down, [x2, y2] = norm(e);
  down = null;
  const moved = Math.abs(x2 - x) + Math.abs(y2 - y) > 8;
  const a = moved ? {op: 'drag', x, y, x2, y2} : {op: 'click', x, y};
  fetch('/event', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(a)});
});
function tick() {
  const next = new Image();
  next.onload = () => { f.src = next.src; setTimeout(tick, 120); };
  next.onerror = () => setTimeout(tick, 500);
  next.src = '/frame.png?t=' + Date.now();
}
setTimeout(tick, 120);
</script>"""

SOURCE_STYLE = "<style>body{font:22px Segoe UI;background:#eef3f7;padding:32px}pre{white-space:pre-wrap}</style>"


class Fixture:
    """One task's pages or board, its clock and what the policy did on it."""

    def __init__(self, k):
        self.k = k
        self.sources = pages(k) if k is not None else {}
        self.board = Board(k) if not self.sources and k in (9, 10, 11, 12, 14, 15, 16, 19) else None
        self.seen = set()
        self.events = []
        self.start = None
        self.lock = threading.Lock()

    def now(self):
        return 0.0 if self.start is None else time.perf_counter() - self.start

    def index(self):
        links = "".join(
            f'<li><a href="/source/{html.escape(n)}">{html.escape(n)}</a></li>' for n in self.sources
        )
        return f"{SOURCE_STYLE}<h1>Sources</h1><ul>{links}</ul>"

    def source(self, name):
        if name not in self.sources:
            return None
        with self.lock:
            self.seen.add(name)
        return (
            f'{SOURCE_STYLE}<p><a href="/">All sources</a></p><h1>{html.escape(name)}</h1>'
            f"<pre>{html.escape(self.sources[name])}</pre>"
        )

    def frame(self):
        with self.lock:
            if self.start is None:
                self.start = time.perf_counter()
            return self.board.render(self.now())

    def event(self, a):
        if a.get("op") not in ("click", "drag"):
            raise ValueError("op")
        keys = ("x", "y", "x2", "y2") if a["op"] == "drag" else ("x", "y")
        act = {"op": a["op"], **{k: int(a[k]) for k in keys}}
        if not all(0 <= act[k] <= 1000 for k in keys):
            raise ValueError("range")
        with self.lock:
            t = self.now()
            self.board.event(act, t)
            self.events.append(dict(act, t=round(t, 3)))

    def result(self):
        with self.lock:
            out = dict(seen=sorted(self.seen), events=list(self.events), elapsed=self.now())
            if self.board:
                out.update(score=self.board.score(), state=self.board.s)
            return out


class LiveBoard:
    """A live_tasks.Task on the board page: the same drawing and grading, but clicked with the real mouse."""

    def __init__(self, task):
        self.task, self.s = task, None

    def render(self, now):
        return self.task.jpeg()

    def event(self, act, now):
        if act["op"] == "click":
            self.task.click(act["x"] * self.task.size[0] / 1000, act["y"] * self.task.size[1] / 1000)

    def score(self):
        return self.task.score()


class LiveFixture(Fixture):
    def __init__(self, task):
        super().__init__(None)
        self.task, self.board = task, LiveBoard(task)


def handler_for(fx):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, kind="text/html; charset=utf-8"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if fx.board and path == "/":
                return self.send(200, BOARD_PAGE)
            if fx.board and path == "/frame.png":
                return self.send(200, fx.frame(), "image/png")
            if fx.sources and path == "/":
                return self.send(200, fx.index())
            if fx.sources and path.startswith("/source/"):
                page = fx.source(unquote(path[len("/source/"):]))
                if page is not None:
                    return self.send(200, page)
            self.send(404, "not found")

        def do_POST(self):
            if not fx.board or urlparse(self.path).path != "/event":
                return self.send(404, "not found")
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size > 512:
                    raise ValueError("size")
                fx.event(json.loads(self.rfile.read(size)))
            except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                return self.send(400, "bad event")
            self.send(204, b"")

    return Handler


def serve(fx):
    """Start the fixture on a free loopback port. Returns (server, url)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(fx))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"
