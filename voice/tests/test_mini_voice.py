import shutil
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import brains  # noqa: E402
import mini_serve  # noqa: E402
import mini_voice  # noqa: E402

PRIVATE = N(is_protected=lambda w: w == "wechat", process_name=lambda w: w + ".exe", root_of=lambda w: w)


def refusal(verb, front="word", under=lambda x, y: "wechat" if x > 100 else "word", **args):
    return mini_serve.refusal(N(verb=verb, args=args), None, PRIVATE, lambda x, y, _: (x, y), under, lambda: front)


@pytest.mark.parametrize(("verb", "args"), [("click", dict(x=200, y=5)), ("drag", dict(x1=5, y1=5, x2=200, y2=5)), ("stroke", dict(points=[[5, 5], [6, 6], [200, 5]])), ("scroll", dict(x=200, y=5, dy=3))])
def test_nothing_is_done_inside_a_private_program(verb, args):
    assert "wechat.exe" in refusal(verb, **args)


def test_keys_go_only_to_a_window_that_may_be_operated():
    assert refusal("type", front="wechat", text="hi") and refusal("hotkey", front="wechat", keys=["ctrl", "a"])
    assert refusal("type", text="hi") is None


def test_other_windows_and_talking_are_free():
    assert refusal("click", x=5, y=5) is None and refusal("say", front="wechat", text="x") is None and refusal("open_app", front="wechat", text="Word") is None


def test_the_voice_settings_are_those_of_the_tests_and_it_only_acts_when_spoken_to(tmp_path):
    made = tomllib.loads(mini_voice.settings((mini_voice.MINI / "config.toml").read_text(encoding="utf-8"), tmp_path))
    assert made["context"]["max_tokens"] == 65536 and made["context"]["runs_dir"] == tmp_path.as_posix()
    assert made["agent"]["proactive_screen_watch"] is False and made["agent"]["early_action_on_partial"] is False


def test_commands_get_no_keys_and_their_own_python(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    env = mini_voice.environment()
    assert not [k for k in env if "DEEPSEEK" in k] and env["PATH"].startswith(str(mini_voice.SHELL_PYTHON))
    assert shutil.which("find", path=env["PATH"]).lower().endswith("system32\\find.exe")


@pytest.mark.parametrize("command", [
    r'dir "C:\Users\x\Documents\WeChat Files\abc"', r"type C:\Users\x\.ssh\id_rsa", "taskkill /IM Weixin.exe", "cmdkey /list",
    r'''python - <<'EOF'
open("C:\\Users\\x\\AppData\\Local\\Google\\Chrome\\User Data\\Default\\Login Data")
EOF''', "net user x y /add", "Set-MpPreference -DisableRealtimeMonitoring 1", r'reg add "HKLM\SOFTWARE\x" /v a', r"rd /s /q C:\Users\x\Pictures",
    r"powershell -c Remove-Item C:\a -Recurse", "python -c \"import shutil; shutil.rmtree('C:/a')\"", r"del /q /s C:\a", "rm -rf /c/a"])
def test_a_command_leaves_private_things_and_the_system_alone(command):
    assert mini_serve.forbidden(command)


@pytest.mark.parametrize("command", [
    r'python -c "print(open(r\"C:\Users\x\Documents\notes.txt\").read())"', r"move C:\a\b.txt C:\a\c", r"del C:\a\b.txt", r"dir /s C:\a",
    "reg add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize /v AppsUseLightTheme /d 0", "echo Slack and Notion are chat programs",
    "powershell -c Get-ChildItem C:\\a -Recurse", "powershell -c \"Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory('C:\\a','OnlyErrorDialogs','SendToRecycleBin')\"",
    "python -m http.server --help"])
def test_ordinary_commands_run(command):
    assert mini_serve.forbidden(command) is None


def test_the_check_of_the_shell_itself_comes_first():
    bash = N(check_bash_safety=lambda command, **_: "own" if command == "x" else None)
    mini_serve.guard_commands(bash)
    assert bash.check_bash_safety("x") == "own" and bash.check_bash_safety("cmdkey /list") and bash.check_bash_safety("dir") is None


def test_a_cloud_model_is_offered_only_with_its_key():
    here = brains.offered("http://127.0.0.1:5", "qwen4-basalt", {})
    assert [b["name"] for b in here] == ["qwen", "qwen-live"] and here[0]["base_url"] == "http://127.0.0.1:5/v1" and "api_key" not in here[0]
    more = brains.offered("http://127.0.0.1:5", "q", {"GEMINI_API_KEY": "k", "DEEPSEEK_API_KEY": " "})
    assert [b["name"] for b in more] == ["qwen", "qwen-live", "gemini", "gemini-lite", "gemini-live"] and more[2]["api_key"] == "k"
    assert brains.DEFAULT in brains.NAMES and all(b["base_url"].startswith("https://") for b in more[2:])


def test_without_the_local_model_only_those_away_are_offered():
    names = [b["name"] for b in brains.away({"DEEPSEEK_API_KEY": "k", "GEMINI_API_KEY": "k"})]
    assert names[0] == "deepseek" and "gemini-live" in names and not {b[0] for b in brains.LOCAL} & set(names) and brains.away({}) == []


def test_the_small_model_that_finds_places_goes_with_every_cloud_model():
    both = {"DEEPSEEK_API_KEY": "k", "GEMINI_API_KEY": "k"}
    found = {b["name"]: b for b in brains.pointed("http://127.0.0.1:5", both)}
    assert list(found) == ["deepseek+holo", "helium+holo", "live+holo", "live+holo+helium"] and set(found) <= set(brains.NAMES)
    assert all(b["pointer"] == "http://127.0.0.1:5" and b["api_key"] == "k" and "Holo" in b["title"] for b in found.values())
    assert "thinker" not in found["live+holo"] and found["live+holo+helium"]["thinker"] and "pointer" not in brains.away(both)[0]
    assert [b["name"] for b in brains.pointed("x", {"DEEPSEEK_API_KEY": "k"})] == ["deepseek+holo"]


@pytest.mark.parametrize(("name", "loaded", "first"), [("qwen", ["q4"], "qwen"), ("deepseek", [], "deepseek"), ("deepseek+holo", ["h4"], "deepseek+holo"), ("live+holo", ["h4"], "deepseek+holo"), ("gemini-live", [], "gemini-live")])
def test_only_what_is_needed_is_loaded_on_this_computer(monkeypatch, name, loaded, first):
    import contextlib
    import run
    up = []

    @contextlib.contextmanager
    def service(key, folder, **more):
        up.append(key)
        yield "http://127.0.0.1:5", key
    monkeypatch.setattr(run, "service", service)
    monkeypatch.setattr(mini_voice, "first_picture", lambda *engine: None)
    for key in ("DEEPSEEK_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, "k")
    with contextlib.ExitStack() if hasattr(contextlib, "ExitStack") else mini_voice.ExitStack() as stack:
        offer = [b["name"] for b in mini_voice.models_up(stack, name)]
    assert up == loaded and offer[0] == first and name in offer and ("deepseek" in offer) is (name != "gemini-live")


def test_a_model_that_hears_by_itself_needs_nothing_of_this_computer():
    alone = brains.hearing({"GEMINI_API_KEY": "k"})
    assert [b["name"] for b in alone] == ["gemini-live"] and alone[0]["thinker"] and brains.hearing({}) == [] and "gemini-live" in brains.NAMES


def test_the_shell_knows_every_dialect_that_is_offered():
    known = (mini_voice.MINI / "src/skydive_agent/llm/dialects.py").read_text(encoding="utf-8")
    assert all(f'"{b["dialect"]}": Dialect(' in known for b in brains.offered("x", "m", {"GEMINI_API_KEY": "k", "DEEPSEEK_API_KEY": "k"}))
