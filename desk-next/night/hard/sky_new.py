"""The hard tasks with the newest MiniSkydive at 1920x1080: python sky_new.py LABEL ids [q4]

Without q4: DeepSeek, and its code as it came from GitHub (../miniskydive-latest). With q4: the local Qwen4 (one engine for all
tasks, nothing leaves this computer) and our copy ../mini, which holds checks to a schema and counts pictures at their real size. Open: its shell, its own hands, every kind of action, up to 400 steps and
SECONDS for each task. The picture is the whole 1920x1080 screen, not made smaller. Each task has a server and a history of its own.
Boundaries: the user's windows, files and accounts (hard_run's Desk, sky_new_serve.outside); its shell has a Python of its own
(python -m venv ../bench/_sky_py). The task also says where its files are.
WITHOUT q4 THE WHOLE LIVE SCREEN AND WHAT THE SHELL PRINTS GO TO DEEPSEEK, and DEEPSEEK_API_KEY is needed. Needs a free desktop."""
import importlib.util
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import HTTPServer
from pathlib import Path

import requests

import sky_run as s

HERE, NEXT, OUT = s.HERE, s.NEXT, s.OUT
LOCAL = tuple(os.environ.get("SKY_LOCAL", "").split())  # (address, name) of the local model; set by main for the processes of the tasks
BENCH = NEXT.parent / "bench"
SKY = Path(os.environ.get("SKY_SOURCE") or NEXT.parent / ("mini" if LOCAL else "miniskydive-latest"))  # main sets SKY_SOURCE for q4
PYTHON = NEXT.parent / "miniskydive-latest/.venv/Scripts/python.exe"  # ../mini has no environment of its own
SECONDS = 600
SETTINGS = {"base_url": '"https://api.deepseek.com/v1"', "model": '"deepseek-flash"', "max_steps_per_task": "400", "watch_max_edge": "1920", "jpeg_quality": "80"}
WINDOW = 65536  # tokens the local engine holds; MiniSkydive has to know, or it goes on until the engine refuses
OWN = ("open_app", "open_url")  # these keep to the test browser and the test VS Code


def config(text: str, runs: Path, local: tuple = ()) -> str:
    ours = dict(base_url=f'"{local[0]}/v1"', model=f'"{local[1]}"', max_tokens=str(WINDOW), reserve_output_tokens="6400", timeout_s="180.0") if local else {}
    for key, new in {**SETTINGS, **ours, "runs_dir": f'"{runs.as_posix()}"'}.items():
        text, n = re.subn(rf"(?m)^{key} = [^#\n]*", f"{key} = {new} ", text, count=1)
        if n != 1:
            raise RuntimeError(f"not the configuration this trial was made for: {key}")
    if not re.search(r"(?m)^allow_slow_bash = true", text):
        raise RuntimeError("its shell is off")
    return text


def newest(name: str):
    """A module of the newest MiniSkydive, beside the older one that the desktop code uses."""
    if "sky_latest" not in sys.modules:
        spec = importlib.util.spec_from_file_location("sky_latest", SKY / "src/skydive_agent/__init__.py", submodule_search_locations=[str(SKY / "src/skydive_agent")])
        sys.modules["sky_latest"] = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return importlib.import_module(f"sky_latest.{name}")


def stand_in(cmd: dict, make):
    """What the boundaries have to look at for an action that our shell does not know."""
    verb, a, (w, h) = cmd["verb"], cmd["args"], cmd["size"] or (1920, 1080)

    def at(x, y):
        return tuple(max(0.0, min(1000.0, float(v) * 1000 / n)) for v, n in zip((x, y), (w, h)))
    if verb == "stroke" and a.get("points"):
        return make("left_click_drag", at(*a["points"][0]), at(*a["points"][-1]))
    if verb in ("circle", "ellipse"):
        return make("left_click_drag", at(a["cx"], a["cy"]), at(a["cx"], a["cy"]))
    if verb in ("mouse_down", "mouse_up", "click", "move"):
        return make("left_click", at(a["x"], a["y"]))
    if verb == "scroll":
        return make("scroll", at(a["x"], a["y"]), notches=1)
    return None


class Sky(s.Sky):
    def clock(self) -> None:
        while not self.over.wait(15):
            if self.asked:
                self.note("model")  # a request is under way: not asleep; the task's own time limit ends it

    def hear(self, text: str, whole: bool) -> None:
        if whole and not self.steps and not self.asked:
            work = max((d for d in BENCH.glob(f"{self.world.task.name}*") if d.is_dir()), key=lambda d: d.stat().st_ctime)
            text += f" The files of this task are in {work}."
        super().hear(text, whole)

    def hand(self, cmd: dict) -> str | None:
        import asyncio
        from live_shell import Action
        a = s.action(cmd, Action) or stand_in(cmd, Action)
        if a is None:
            return f"{cmd['verb']} is not an action on this computer"
        if cmd["verb"] in OWN:
            return self.world.do(a)
        we, types = newest("actions.windows_executor"), newest("types")
        size, done = cmd["size"] or (1920, 1080), []

        def send(*_, **__):  # reached only when every boundary let the action through
            if not done:
                r = asyncio.run(we.WindowsExecutor(app_open_wait_ms=0, coord_space="pixel").execute(
                    types.ActionCommand(verb=cmd["verb"], args=cmd["args"], raw=cmd["raw"]), types.ScreenFrame(b"", *size)))
                done.append(None if r.ok else r.error or "it failed")
            return done[0]
        self.world.send = send
        try:
            return self.world.do(a)
        finally:
            del self.world.send


def keep_earlier(*paths: Path) -> None:
    """A task is run again when something broke: the records of the broken attempt are the ones to be read."""
    for path in paths:
        if path.exists():
            number = next(n for n in range(1, 1000) if not path.with_name(f"{path.name}.{n}").exists())
            path.rename(path.with_name(f"{path.name}.{number}"))


@contextmanager
def server(folder: Path, name: str, gate: int):
    port, runs = s.free_port(), BENCH / "_sky" / f"{folder.name}_{name}"
    keep_earlier(runs, folder / f"{name}.server.log")
    runs.mkdir(parents=True)
    cfg, usage = folder / f"{name}.toml", folder / f"{name}.usage.jsonl"
    usage.unlink(missing_ok=True)
    cfg.write_text(config((SKY / "config.toml").read_text(encoding="utf-8"), runs, LOCAL), encoding="utf-8")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "SKYDIVE_", "GEMINI_", "ANTHROPIC_"))}, "PYTHONIOENCODING": "utf-8", "SKYDIVE_API_TOKEN": "local" if LOCAL else os.environ["DEEPSEEK_API_KEY"]}
    path = os.pathsep.join([str(BENCH / "_sky_py" / "Scripts"), str(Path(os.environ["SystemRoot"]) / "System32"), env["PATH"]])  # Windows' `find` before Git's
    env.update(PATH=path, PYTHONNOUSERSITE="1", PIP_USER="0")  # what its shell installs stays out of the user's Python
    with (folder / f"{name}.server.log").open("w", encoding="utf-8") as log:
        p = subprocess.Popen([str(PYTHON), str(HERE / "sky_new_serve.py"), str(cfg), str(port), f"http://127.0.0.1:{gate}/", str(usage), str(BENCH), str(SKY / "src"), "qwen4" if LOCAL else "deepseek"],
                             cwd=runs, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                if p.poll() is not None:
                    raise RuntimeError("MiniSkydive ended, see its server.log")
                try:
                    s.HTTP.get(f"http://127.0.0.1:{port}/v1/config", timeout=2).raise_for_status()
                    break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                raise TimeoutError("MiniSkydive did not start")
            Sky.url, Sky.usage = f"http://127.0.0.1:{port}", usage
            yield Sky.url, LOCAL[1] if LOCAL else "deepseek"
        finally:
            p.kill()
            shutil.copytree(runs, folder / f"{name}.runs", dirs_exist_ok=True)


def inner(label: str, name: str) -> None:
    sys.path[:0] = [str(NEXT), str(HERE), str(HERE.parent), str(NEXT.parent / "desk-agent"), str(NEXT.parent / "desk-agent" / "vendor"), str(NEXT.parent / "miniskydive" / "src")]
    s.STEPS, s.SECONDS = 10**9, SECONDS + 60
    gate = HTTPServer(("127.0.0.1", 0), s.Gate)
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    import live_client, live_shell, run
    live_shell.Shell = Sky
    live_client.Live = lambda *_, **__: type("None_", (), {"close": lambda s: None})()
    run.service = lambda *_, **__: server(OUT / label, name, gate.server_port)
    import base, excel, docs, files, web  # noqa: F401 - they fill TASKS
    object.__setattr__(base.TASKS[name], "limit", SECONDS)
    sys.argv = [str(HERE / "hard_run.py"), label, "asked", "typed", "2", name]
    runpy.run_path(sys.argv[0], run_name="__main__")


def finished(label: str, name: str) -> dict | None:
    f = OUT / label / name / "result.json"
    r = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return r if r.get("ok") is not None else None


def put_aside() -> list:
    """The user's open windows would be in the pictures: they are minimized for the run, never closed. Returns what to bring back."""
    sys.path[:0] = [str(NEXT.parent / "desk-agent"), str(NEXT.parent / "desk-agent" / "vendor")]
    import protect
    import win32con
    import win32gui
    shown = [h for h, (p, title) in protect.top_windows().items() if p != "textinputhost.exe" and win32gui.GetClassName(h) not in ("Progman", "WorkerW", "Shell_TrayWnd") and not win32gui.IsIconic(h)]
    for h in shown:
        win32gui.ShowWindow(h, win32con.SW_SHOWMINNOACTIVE)
    return shown


def bring_back(windows: list) -> None:
    import win32con
    import win32gui
    for h in reversed(windows):
        if win32gui.IsWindow(h) and win32gui.IsIconic(h):
            win32gui.ShowWindow(h, win32con.SW_SHOWNOACTIVATE)


def warm(url: str, name: str) -> float:
    """The first picture after a start took 47 s once: read one before the first task."""
    import base64
    import io
    from PIL import Image
    buf, start = io.BytesIO(), time.perf_counter()
    Image.new("RGB", (1920, 1080), (240, 240, 240)).save(buf, "JPEG")
    picture = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    for _ in range(2):
        s.HTTP.post(url + "/v1/chat/completions", timeout=300, json={"model": name, "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
            {"role": "user", "content": [{"type": "text", "text": "ok"}, {"type": "image_url", "image_url": {"url": picture}}]}]}).raise_for_status()
    return round(time.perf_counter() - start, 1)


def freeze(label: str) -> Path:
    """A copy of ../mini for this run, so that it can be worked on meanwhile; a run that is taken up again keeps its copy."""
    copy = BENCH / "_sky_src" / label
    if not copy.exists():
        shutil.copytree(NEXT.parent / "mini/src", copy / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(NEXT.parent / "mini/config.toml", copy)
    return copy


@contextmanager
def brain(label: str):
    """The local engine, for all tasks of the run; the processes of the tasks find it in SKY_LOCAL."""
    sys.path[:0] = [str(NEXT)]
    import run
    os.environ["BASALT_MAX_CONTEXT"] = str(WINDOW)
    with run.service("q4", OUT / label, steady=True) as (url, name):
        print("engine ready, warm after", warm(url, name), "s", flush=True)
        os.environ["SKY_LOCAL"] = f"{url} {name}"
        try:
            yield url
        finally:
            del os.environ["SKY_LOCAL"]


def alive(url: str) -> bool:
    try:
        return s.HTTP.get(url + "/health", timeout=10).ok
    except requests.RequestException:
        return False


def main() -> int:
    label = sys.argv[1]
    (OUT / label).mkdir(parents=True, exist_ok=True)
    if sys.argv[3:] != ["q4"]:
        return tasks(label, sys.argv[2].split(","))
    os.environ["SKY_SOURCE"] = str(freeze(label))
    with brain(label) as url:
        return tasks(label, sys.argv[2].split(","), url)


def tasks(label: str, names: list, engine: str = "") -> int:
    import at_1080
    before = at_1080.now()
    print("screen", before, flush=True)
    code, aside = 0, put_aside()
    try:
        at_1080.put((1920, 1080, before[2], at_1080.CENTRE))
        print("screen", at_1080.now(), flush=True)
        for name in names:
            for _ in range(2):
                if finished(label, name):
                    break
                if engine and not alive(engine):
                    print("the engine ended, see engine.log", flush=True)
                    return 5
                code = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "sky_new.py"), "--inner", label, name]).returncode
                if code in (3, 4):  # the person is back, or their programs are open
                    return code
    finally:
        at_1080.put(before)
        bring_back(aside)
        print("screen", at_1080.now(), "not done:", [n for n in names if not finished(label, n)], flush=True)
    return code


if __name__ == "__main__":
    inner(*sys.argv[2:4]) if sys.argv[1] == "--inner" else sys.exit(main())
