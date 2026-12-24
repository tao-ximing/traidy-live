"""hard_run with MiniSkydive and DeepSeek in place of our shell and model: python sky_run.py LABEL ids

The same tasks and checks. MiniSkydive looks, decides and checks itself, as it ships; the differences: its hands are hard_run's
(Desk.do: the same boundaries, steps.jsonl and pictures), its shell tool is off and not promised (it would work on the files unseen and
outside these boundaries), a screen change does not wake it, and it may take STEPS actions, not 36. Its scroll is carried out as its
instructions say (pixels, down is positive); on Windows it does the opposite, 120 times too far.
THE WHOLE LIVE SCREEN GOES TO DEEPSEEK. Needs DEEPSEEK_API_KEY and a free desktop. Bounds: 60 actions or 5 minutes a task.
Also written: LABEL/usage.jsonl, one line per model call; LABEL/server.log."""
import json, os, re, runpy, socket, statistics, subprocess, sys, threading, time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
NEXT = HERE.parents[1]
SKY, OUT = NEXT.parent / "miniskydive", NEXT / "runtime" / "hard"
STEPS, SECONDS = 60, 300
NOTCH = 100  # pixels of one notch of the wheel
SILENT = ("noop", "done", "say", "escalate", "wait", "pen", "marker", "label", "caption", "clear")
CLICKS = dict(click="left_click", double_click="double_click", right_click="right_click")
HTTP = requests.Session()
HTTP.trust_env = False


def config(text: str, runs: Path) -> str:
    for old, new in ((r"allow_slow_bash = true.*", "allow_slow_bash = false"), (r"proactive_screen_watch = true", "proactive_screen_watch = false"),
                     (r"max_steps_per_task = \d+", f"max_steps_per_task = {STEPS}"), (r'runs_dir = ".*"', f'runs_dir = "{runs.as_posix()}"')):
        text, n = re.subn(rf"(?m)^{old}$", new, text)
        if n != 1:
            raise RuntimeError(f"not the configuration this trial was made for: {old}")
    return text


def action(cmd: dict, make):
    """MiniSkydive's command as an action of our shell; None when the shell has no such action."""
    verb, a = cmd["verb"], cmd["args"]

    def at(x, y):
        return tuple(max(0.0, min(1000.0, float(v) * 1000 / n)) for v, n in zip((x, y), cmd["size"]))
    if verb in CLICKS and a.get("button", "left") in ("left", "right"):
        return make("right_click" if a.get("button") == "right" else CLICKS[verb], at(a["x"], a["y"]))
    if verb == "drag":
        return make("left_click_drag", at(a["x1"], a["y1"]), at(a["x2"], a["y2"]))
    if verb == "scroll" and a.get("dy"):
        n = max(1, min(30, round(abs(a["dy"]) / NOTCH)))
        return make("scroll", at(a["x"], a["y"]), notches=-n if a["dy"] > 0 else n)
    if verb in ("type", "open_app", "open_url"):
        return make(verb, text=str(a.get("text", "")))
    if verb in ("press", "hotkey"):
        return make("key", keys=tuple(str(k).lower() for k in a.get("keys", [])))
    return None


class Sky:
    """What hard_run needs of a shell, with MiniSkydive behind it."""
    url, now, usage = "", None, None  # the server; the one that is working; the log of model calls

    def __init__(self, world, live, show=None, speak=None, note=lambda *_, **__: None, screens="", mind=""):
        self.world, self.note, self.over, self.failed = world, note, threading.Event(), []
        self.busy, self.held, self.speaking, self.acting = False, None, "", None
        self.begun, self.last, self.steps, self.met = time.monotonic(), time.monotonic(), 0, ""
        self.asked = 0  # requests under way
        self.guard = threading.Lock()
        HTTP.post(self.url + "/v1/context/clear", json={}, timeout=10).raise_for_status()
        Sky.now = self

    def start(self) -> list:
        t = threading.Thread(target=self.clock, daemon=True)
        t.start()
        return [t]

    def clock(self) -> None:
        size = 0
        while not self.over.wait(0.5):
            now = self.usage.stat().st_size if self.usage and self.usage.exists() else 0
            if now != size:
                size = now
                self.note("model")  # it answers: hard_run takes 45 s without a line for sleep
            if not self.met and time.monotonic() - self.begun > SECONDS:
                self.bound("seconds")

    def bound(self, why: str) -> None:
        self.met = why
        self.note("bound", what=why)
        self.halt()
        self.busy = False

    def halt(self) -> None:
        try:
            HTTP.post(self.url + "/v1/control/stop", json={}, timeout=10)
        except requests.RequestException as e:
            self.note("stop failed", error=type(e).__name__)

    def hear(self, text: str, whole: bool) -> None:
        if not whole or self.met:
            return
        with self.guard:
            self.asked, self.busy, self.last = self.asked + 1, True, time.monotonic()
        threading.Thread(target=self.ask, args=(text,), daemon=True).start()

    def ask(self, text: str) -> None:
        try:
            with requests.post(self.url + "/v1/input/text", json=dict(text=text, wait=True), timeout=SECONDS + 60) as r:
                if r.ok:
                    result = r.json()
                    self.note("ended", result=str(result)[:600])
                    if result.get("status") == "completed":  # its last word was the result, not a question to answer
                        self.note("turn", line="done", ms=0)
                elif not (self.over.is_set() or self.met or self.asked > 1):  # stopped or replaced: not a fault
                    self.fail(f"HTTP {r.status_code}")
        except requests.RequestException as e:
            if not self.over.is_set():
                self.fail(type(e).__name__)
        with self.guard:
            self.asked -= 1
            self.busy = self.asked > 0 and not self.met

    def fail(self, why: str) -> None:
        self.failed.append(why)
        self.over.set()

    def carry_out(self, cmd: dict) -> str | None:
        """Called for every command; returns what went wrong."""
        if self.over.is_set() or self.met:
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
        if self.steps >= STEPS:
            threading.Thread(target=self.bound, args=("steps",), daemon=True).start()
        return error

    def hand(self, cmd: dict) -> str | None:
        from live_shell import Action
        a = action(cmd, Action)
        if a:
            return self.world.do(a)
        if cmd["verb"] == "move":
            x, y = (float(cmd["args"][k]) * 1000 / n for k, n in zip("xy", cmd["size"]))
            return self.world.send("move", x=x, y=y)  # nothing is pressed
        return "not available here; use click, double_click, right_click, drag, scroll, type, press, hotkey, open_app or open_url"

    def end(self, threads) -> None:
        self.over.set()
        self.halt()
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


@contextmanager
def server(folder: Path, gate: int):
    port = free_port()
    cfg = folder / "sky.toml"
    cfg.write_text(config((SKY / "config.toml").read_text(encoding="utf-8"), folder / "runs"), encoding="utf-8")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "SKYDIVE_"))}, "PYTHONIOENCODING": "utf-8", "SKYDIVE_API_TOKEN": os.environ["DEEPSEEK_API_KEY"]}
    with (folder / "server.log").open("a", encoding="utf-8") as log:
        p = subprocess.Popen([str(SKY / ".venv/Scripts/python.exe"), str(HERE / "sky_serve.py"), str(cfg), str(port), f"http://127.0.0.1:{gate}/", str(folder / "usage.jsonl")],
                             cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                if p.poll() is not None:
                    raise RuntimeError("MiniSkydive ended, see server.log")
                try:
                    HTTP.get(f"http://127.0.0.1:{port}/v1/config", timeout=2).raise_for_status()
                    break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                raise TimeoutError("MiniSkydive did not start")
            Sky.url, Sky.usage = f"http://127.0.0.1:{port}", folder / "usage.jsonl"
            yield Sky.url, "deepseek"
        finally:
            p.kill()


def inner(label: str, ids: str) -> None:
    """In a process of its own: hard_run ends its process itself."""
    sys.path[:0] = [str(NEXT)]
    import live_client, live_shell, run
    gate = HTTPServer(("127.0.0.1", 0), Gate)  # one at a time, in one thread
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    live_shell.Shell = Sky
    live_client.Live = lambda *_, **__: type("None_", (), {"close": lambda s: None})()
    run.service = lambda *_, **__: server(OUT / label, gate.server_port)
    sys.argv = [str(HERE / "hard_run.py"), label, "asked", "typed", "2", ids]
    runpy.run_path(sys.argv[0], run_name="__main__")


def report(label: str, ids: list) -> None:
    ms = []
    for i in ids:
        f = OUT / label / i / "result.json"
        if not f.exists():
            print(i, "not run")
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        events = [json.loads(l) for l in (f.parent / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        ms += [e["ms"] for e in events if e["kind"] == "turn"]
        print(i, r["ok"], r.get("ended"), next((e["what"] for e in events if e["kind"] == "bound"), ""), r.get("seconds"), "s", r["actions"], "actions", {k: v for k, v in r.get("checks", {}).items() if not v})
    if ms:
        print(f"from one action to the next: median {statistics.median(ms) / 1000:.2f} s, p95 {sorted(ms)[int(len(ms) * .95)] / 1000:.2f} s")
    usage = OUT / label / "usage.jsonl"
    rows = [json.loads(l) for l in usage.read_text(encoding="utf-8").splitlines()] if usage.exists() else []
    for kind in ("fast", "slow"):
        g = [r for r in rows if r["kind"] == kind]
        if g:
            print(kind, len(g), "calls, median", statistics.median(r["ms"] for r in g), "ms,", {k: sum(r["use"].get(k) or 0 for r in g) for k in ("prompt_tokens", "prompt_cache_hit_tokens", "completion_tokens")})


def main() -> int:
    label, ids = sys.argv[1], sys.argv[2].split(",")
    (OUT / label).mkdir(parents=True, exist_ok=True)
    left, code = ids, 0
    for _ in range(3):
        code = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "sky_run.py"), "--inner", label, ",".join(left)]).returncode
        left = [i for i in left if not ((f := OUT / label / i / "result.json").exists() and json.loads(f.read_text(encoding="utf-8")).get("ok") is not None)]
        if not left or code in (3, 4):
            break
    report(label, ids)
    print("not done:", left, "code", code, flush=True)
    return code


if __name__ == "__main__":
    inner(*sys.argv[2:]) if sys.argv[1] == "--inner" else sys.exit(main())
