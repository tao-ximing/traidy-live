"""The fifty hard tasks (难题50.md) with our MiniSkydive on the real desktop at 1920x1080: python evaluate.py LABEL ids [q4]

With q4: the local Qwen4 (one engine for all tasks, nothing leaves this computer) and ../mini. Without: DeepSeek, and the MiniSkydive in
SKY_SOURCE, such as a clone of the original at 71742ef. Open: its shell, its own hands, every kind of action, up to 400 steps and SECONDS
for each task. The picture is the whole screen, not made smaller. Each task has a server and a history of its own.
Boundaries: the user's windows, files and accounts (desk.py, fenced_server.outside); its shell has a Python of its own (../voice/.venv).
The task also says where its files are. Tasks that are finished under LABEL are not run again.
WITHOUT q4 THE WHOLE LIVE SCREEN AND WHAT THE SHELL PRINTS GO TO DEEPSEEK, and DEEPSEEK_API_KEY is needed. Needs a free desktop."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import HTTPServer
from pathlib import Path

import requests

HTTP = requests.Session()
HTTP.trust_env = False  # loopback only
HERE = Path(__file__).resolve().parent
MINI, VOICE, OUT, BENCH = HERE.parent / "mini", HERE.parent / "voice", HERE / "runtime", HERE / "bench"
LOCAL = tuple(os.environ.get("SKY_LOCAL", "").split())  # (address, name) of the local model; set by main for the processes of the tasks
SKY = Path(os.environ.get("SKY_SOURCE") or MINI)  # main sets it for q4
PYTHON = MINI / ".venv/Scripts/python.exe"
SECONDS = 600
SETTINGS = {"base_url": '"https://api.deepseek.com/v1"', "model": '"deepseek-flash"', "max_steps_per_task": "400", "watch_max_edge": "1920", "jpeg_quality": "80"}
WINDOW = 65536  # tokens the local engine holds; MiniSkydive has to know, or it goes on until the engine refuses


def config(text: str, runs: Path, local: tuple = ()) -> str:
    ours = dict(base_url=f'"{local[0]}/v1"', model=f'"{local[1]}"', max_tokens=str(WINDOW), reserve_output_tokens="6400", timeout_s="180.0") if local else {}
    for key, new in {**SETTINGS, **ours, "runs_dir": f'"{runs.as_posix()}"'}.items():
        text, n = re.subn(rf"(?m)^{key} = [^#\n]*", f"{key} = {new} ", text, count=1)
        if n != 1:
            raise RuntimeError(f"not the configuration this trial was made for: {key}")
    if not re.search(r"(?m)^allow_slow_bash = true", text):
        raise RuntimeError("its shell is off")
    return text


def keep_earlier(*paths: Path) -> None:
    """A task is run again when something broke: the records of the broken attempt are the ones to be read."""
    for path in paths:
        if path.exists():
            number = next(n for n in range(1, 1000) if not path.with_name(f"{path.name}.{n}").exists())
            path.rename(path.with_name(f"{path.name}.{number}"))


@contextmanager
def server(folder: Path, name: str, gate: int):
    import sky
    port, runs = sky.free_port(), BENCH / "_sky" / f"{folder.name}_{name}"
    keep_earlier(runs, folder / f"{name}.server.log")
    runs.mkdir(parents=True)
    cfg, usage = folder / f"{name}.toml", folder / f"{name}.usage.jsonl"
    usage.unlink(missing_ok=True)
    cfg.write_text(config((SKY / "config.toml").read_text(encoding="utf-8"), runs, LOCAL), encoding="utf-8")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "SKYDIVE_", "GEMINI_", "ANTHROPIC_"))}, "PYTHONIOENCODING": "utf-8", "SKYDIVE_API_TOKEN": "local" if LOCAL else os.environ["DEEPSEEK_API_KEY"]}
    path = os.pathsep.join([str(VOICE / ".venv/Scripts"), str(Path(os.environ["SystemRoot"]) / "System32"), env["PATH"]])  # Windows' `find` before Git's
    env.update(PATH=path, PYTHONNOUSERSITE="1", PIP_USER="0")  # what its shell installs stays out of the user's Python
    with (folder / f"{name}.server.log").open("w", encoding="utf-8") as log:
        p = subprocess.Popen([str(PYTHON), str(HERE / "fenced_server.py"), str(cfg), str(port), f"http://127.0.0.1:{gate}/", str(usage), str(BENCH), str(SKY / "src"), "qwen4" if LOCAL else "deepseek"],
                             cwd=runs, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                if p.poll() is not None:
                    raise RuntimeError("MiniSkydive ended, see its server.log")
                try:
                    sky.HTTP.get(f"http://127.0.0.1:{port}/v1/config", timeout=2).raise_for_status()
                    break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                raise TimeoutError("MiniSkydive did not start")
            sky.Sky.url = f"http://127.0.0.1:{port}"
            yield
        finally:
            p.kill()
            shutil.copytree(runs, folder / f"{name}.runs", dirs_exist_ok=True)


def inner(label: str, name: str) -> int:
    """One task, in a process of its own."""
    import attempt
    import sky
    sky.Sky.timeout = SECONDS + 120
    gate = HTTPServer(("127.0.0.1", 0), sky.Gate)  # one at a time, in one thread
    threading.Thread(target=gate.serve_forever, daemon=True).start()
    object.__setattr__(attempt.TASKS[name], "limit", SECONDS)
    return attempt.main(name, OUT / label, sky.Sky, server(OUT / label, name, gate.server_port))


def finished(label: str, name: str) -> dict | None:
    f = OUT / label / name / "result.json"
    r = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return r if r.get("ok") is not None else None


def put_aside() -> list:
    """The user's open windows would be in the pictures: they are minimized for the run, never closed. Returns what to bring back."""
    sys.path.insert(0, str(VOICE))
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
        HTTP.post(url + "/v1/chat/completions", timeout=300, json={"model": name, "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
            {"role": "user", "content": [{"type": "text", "text": "ok"}, {"type": "image_url", "image_url": {"url": picture}}]}]}).raise_for_status()
    return round(time.perf_counter() - start, 1)


def freeze(label: str) -> Path:
    """A copy of ../mini for this run, so that it can be worked on meanwhile; a run that is taken up again keeps its copy."""
    copy = BENCH / "_sky_src" / label
    if not copy.exists():
        shutil.copytree(MINI / "src", copy / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(MINI / "config.toml", copy)
    return copy


@contextmanager
def brain(label: str):
    """The local engine, for all tasks of the run; the processes of the tasks find it in SKY_LOCAL."""
    sys.path.insert(0, str(VOICE))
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
        return HTTP.get(url + "/health", timeout=10).ok
    except requests.RequestException:
        return False


def main() -> int:
    label = sys.argv[1]
    (OUT / label).mkdir(parents=True, exist_ok=True)
    if sys.argv[3:] != ["q4"]:
        if not os.environ.get("SKY_SOURCE"):
            raise SystemExit("set SKY_SOURCE to a clone of github.com/MiG-NJU/MiniSkydive at 71742ef (or to ../mini for our copy)")
        return tasks(label, sys.argv[2].split(","))
    os.environ["SKY_SOURCE"] = str(freeze(label))
    with brain(label) as url:
        return tasks(label, sys.argv[2].split(","), url)


def tasks(label: str, names: list, engine: str = "") -> int:
    import screen_size
    before = screen_size.now()
    print("screen", before, flush=True)
    code, aside = 0, put_aside()
    try:
        screen_size.put((1920, 1080, before[2], screen_size.CENTRE))
        print("screen", screen_size.now(), flush=True)
        for name in names:
            for _ in range(2):
                if finished(label, name):
                    break
                if engine and not alive(engine):
                    print("the engine ended, see engine.log", flush=True)
                    return 5
                code = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "evaluate.py"), "--inner", label, name]).returncode
                if code in (3, 4):  # the person is back, or their programs are open
                    return code
    finally:
        screen_size.put(before)
        bring_back(aside)
        print("screen", screen_size.now(), "not done:", [n for n in names if not finished(label, n)], flush=True)
    return code


if __name__ == "__main__":
    if sys.argv[1] != "--inner":
        sys.exit(main())
    result = inner(*sys.argv[2:4])
    sys.stdout.flush()
    os._exit(result)  # threads that wait for Windows would keep it alive
