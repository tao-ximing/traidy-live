"""Speak to the computer: our MiniSkydive (../mini), our own ears and one of the models in brains.py.

  python mini_voice.py [--brain NAME] [--seconds N]      the ✕ on its bar ends everything; --seconds ends it by itself (to check that it starts)

The button on the bar switches the model at any time. With the local Qwen4 (the default) nothing leaves this computer; with the others
the words and the screenshots go to their service, but nothing from before the switch does.

Speaking while it works adds to the task; "停" or "等一下" as a whole sentence stops it, "继续" goes on; Esc stops too.
Everything it did: runtime/voice/runs/desktop/journal.jsonl (python -m skydive_agent.context.journal FILE --read)."""
import argparse
import os
import re
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import requests

import brains

HERE = Path(__file__).resolve().parent
MINI, OUT = HERE.parent / "mini", HERE / "runtime" / "voice"
PYTHON = HERE.parent / "miniskydive-latest/.venv/Scripts/python.exe"  # ../mini has no environment of its own
SHELL_PYTHON = HERE.parent / "bench/_sky_py/Scripts"  # the Python its commands get: Word, Excel and PowerPoint, and apart from the user's
WINDOW = 65536  # tokens; the same settings as in the tests (night/hard/sky_new.py)
SETTINGS = {"max_tokens": str(WINDOW), "reserve_output_tokens": "6400", "timeout_s": "180.0", "watch_max_edge": "1920", "jpeg_quality": "80"}
SECRET = re.compile(r"key|token|secret|password", re.I)
HTTP = requests.Session()
HTTP.trust_env = False


def settings(text: str, runs: Path) -> str:
    for key, value in {**SETTINGS, "runs_dir": f'"{runs.as_posix()}"'}.items():
        text, n = re.subn(rf"(?m)^{key} = [^#\n]*", f"{key} = {value} ", text, count=1)
        if n != 1:
            raise RuntimeError(f"../mini/config.toml has no {key}")
    return text


def environment() -> dict:
    """Without keys, and with a Python for the commands that has what they need."""
    env = {k: v for k, v in os.environ.items() if not SECRET.search(k) and not k.startswith(("OPENAI_", "SKYDIVE_", "GEMINI_", "ANTHROPIC_"))}
    # Windows' own commands first: started from Git Bash, `find` would be another program, and search the whole disk
    path = os.pathsep.join([str(SHELL_PYTHON), str(Path(os.environ["SystemRoot"]) / "System32"), env["PATH"]])
    return {**env, "PATH": path, "PYTHONNOUSERSITE": "1", "PIP_USER": "0", "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": str(MINI / "src"), "SKYDIVE_API_TOKEN": "local", "NO_PROXY": "127.0.0.1,localhost"}


def child(stack: ExitStack, name: str, args: list, env: dict) -> subprocess.Popen:
    log = stack.enter_context((OUT / f"{name}.log").open("w", encoding="utf-8"))
    p = subprocess.Popen([str(PYTHON), "-u", "-X", "utf8", *map(str, args)], cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    stack.callback(lambda: p.poll() is None and subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True))
    return p


def wait_until_up(p: subprocess.Popen, url: str, seconds: int = 120) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if p.poll() is not None:
            break
        try:
            if HTTP.get(url + "/v1/config", timeout=2).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"the ears did not start, see {OUT / 'server.log'}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=0)
    ap.add_argument("--window", type=Path, default=MINI / "windows/miniskydive_win.py", help="night/mini_voice_check.py speaks by itself instead of the microphone")
    ap.add_argument("--brain", choices=brains.NAMES, default=brains.DEFAULT)
    ap.add_argument("--server", type=Path, default=HERE / "mini_serve.py", help="night/brains_serve.py carries nothing out")
    ap.add_argument("--runs", type=Path, default=OUT / "runs")
    given = ap.parse_args()
    seconds = given.seconds
    for folder in (given.runs, HERE / "runtime/sky_app"):  # sky_ears.py writes its log into the second
        folder.mkdir(parents=True, exist_ok=True)
    config = OUT / "voice.toml"
    config.write_text(settings((MINI / "config.toml").read_text(encoding="utf-8"), given.runs.resolve()), encoding="utf-8")
    os.environ["BASALT_MAX_CONTEXT"] = str(WINDOW)
    from run import service
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with ExitStack() as stack:
        print("1/3 耳朵（语音识别）…", flush=True)  # first: the engine then takes what is left of the memory
        server = child(stack, "server", [given.server.resolve(), "serve", "--config", config, "--target", "windows", "--live", "--dialect", "qwen4", "--port", port], environment())
        wait_until_up(server, url)
        print("2/3 千问…", flush=True)
        endpoint, name = stack.enter_context(service("q4", OUT, steady=True))
        offer = brains.offered(endpoint, name)
        if given.brain not in [b["name"] for b in offer]:
            raise SystemExit(f"{given.brain}: 环境变量里没有它的 key")
        HTTP.post(url + "/v1/brains", json={"brains": offer, "use": given.brain}, timeout=30).raise_for_status()
        first_picture(endpoint, name)
        print("3/3 窗口…", flush=True)
        bar = child(stack, "window", [given.window.resolve(), "--url", f"ws://127.0.0.1:{port}/v1/session", "--max-edge", SETTINGS["watch_max_edge"]],
                    {**environment(), "LOCALAPPDATA": str(OUT)})
        print("好了，直接说话就行。关掉它的小窗就全部退出。", flush=True)
        end = time.monotonic() + (seconds or 10**9)
        while bar.poll() is None and server.poll() is None and time.monotonic() < end:
            time.sleep(0.5)
        if server.poll() is not None:
            print(f"后台意外退出，见 {OUT / 'server.log'}", flush=True)
            return 1
    print("已全部退出。", flush=True)
    return 0


def first_picture(endpoint: str, name: str) -> None:
    """The first picture after a start takes long: read one before the user speaks."""
    import base64
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1920, 804), (240, 240, 240)).save(buf, "JPEG")
    picture = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    HTTP.post(endpoint + "/v1/chat/completions", timeout=300, json={"model": name, "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
        {"role": "user", "content": [{"type": "text", "text": "ok"}, {"type": "image_url", "image_url": {"url": picture}}]}]}).raise_for_status()


if __name__ == "__main__":
    sys.exit(main())
