import sys
import tomllib
from pathlib import Path

import pytest

NIGHT = Path(__file__).resolve().parents[1] / "night" / "hard"
sys.path.insert(0, str(NIGHT))
import sky_new  # noqa: E402
import sky_new_serve  # noqa: E402

BENCH = r"C:\Users\me\work\proj\bench"


@pytest.mark.parametrize("command", [
    rf"dir {BENCH}\x", rf'type "{BENCH}\x\a.py"', "python -m unittest", "cd /d C:/Users/me/work/proj/bench/x && python a.py",
    r"type C:\Users\me\AppData\Local\Temp\a.txt", "taskkill /F /IM EXCEL.EXE", "python -c \"print(1, ...)\"", 'powershell -Command "Get-Date -Format yyyy"'])
def test_work_in_the_task_folder_is_let_through(command):
    assert sky_new_serve.outside(command, BENCH) is None


@pytest.mark.parametrize("command", [
    r"dir /s /b C:\Users\me\*.xlsx", r"type C:\Users\me\work\proj\bench2\a", r"dir /s C:\ ", "dir %USERPROFILE%", r"dir ..\..\..\..\x", rf"type {BENCH}\..\desk-next\a.py", r"type ..\a.py", "cd .. && dir",
    'python -c "import os; os.path.expanduser(1)"', "taskkill /F /IM chrome.exe", "shutdown /s", "reg add HKCU\\x"])
def test_the_users_files_programs_and_settings_are_refused(command):
    assert sky_new_serve.outside(command, BENCH)


def test_settings_change_only_what_they_name():
    text = 'base_url = "a"\nmodel = "b"\nruns_dir = "runs"\nmax_steps_per_task = 36\nwatch_max_edge = 1280\njpeg_quality = 60\nallow_slow_bash = true\nmodel = "ears"\n'
    out = sky_new.config(text, Path("C:/r"))
    assert "watch_max_edge = 1920" in out and 'model = "ears"' in out and 'runs_dir = "C:/r"' in out
    with pytest.raises(RuntimeError):
        sky_new.config(text.replace("allow_slow_bash = true", "allow_slow_bash = false"), Path("C:/r"))


def test_the_local_model_gets_its_address_and_its_real_window():
    text = (sky_new.NEXT.parent / "mini" / "config.toml").read_text(encoding="utf-8")
    out = sky_new.config(text, Path("C:/r"), ("http://127.0.0.1:5", "qwen4-basalt"))
    agent = tomllib.loads(out)
    assert agent["llm"]["base_url"] == "http://127.0.0.1:5/v1" and agent["llm"]["model"] == "qwen4-basalt"
    assert agent["context"]["max_tokens"] == sky_new.WINDOW and agent["context"]["reserve_output_tokens"] >= agent["llm"]["reflect_max_tokens"]
    assert "deepseek" not in str({k: v for k, v in agent.items() if k != "prices"}).lower()


def test_a_brush_stroke_is_checked_at_both_ends():
    kind = lambda kind, at=None, end=None, **_: (kind, at, end)  # noqa: E731
    cmd = dict(verb="stroke", args=dict(points=[[0, 0], [960, 540], [1920, 1080]]), size=[1920, 1080])
    assert sky_new.stand_in(cmd, kind) == ("left_click_drag", (0.0, 0.0), (1000.0, 1000.0))


SCRIPT = "python - <<'EOF'\nimport os\nfor d, _, f in os.walk(r'{}'):\n    try:\n        print(d)\n    except OSError as e:\n        print(e)\nEOF"


@pytest.mark.parametrize("command", [SCRIPT.format("C:\\"), SCRIPT.format("C:"), "dir C: /s", "dir /s C:\\", "where /r C:\\ a.txt", "gci C:/ -Recurse"])
def test_a_search_through_the_whole_disk_is_refused(command):
    assert sky_new_serve.outside(command, BENCH)


def test_a_script_that_goes_through_the_folder_of_the_task_may_run():
    assert sky_new_serve.outside(SCRIPT.format(BENCH + "\\c_rename"), BENCH) is None


def test_the_records_of_a_broken_attempt_are_kept(tmp_path):
    log, runs = tmp_path / "m_steps.server.log", tmp_path / "x_m_steps"
    for text in ("first", "second"):
        log.write_text(text), runs.mkdir(), (runs / "journal.jsonl").write_text(text)
        sky_new.keep_earlier(runs, log)
    assert not log.exists() and not runs.exists()
    assert (tmp_path / "m_steps.server.log.1").read_text() == "first" and (tmp_path / "x_m_steps.2/journal.jsonl").read_text() == "second"
