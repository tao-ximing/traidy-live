"""On Windows the model works by command where it can, and can write a script of several lines."""
import asyncio
import sys

import pytest

from skydive_agent.actions.bash_tool import check_bash_safety, normalize_bash_command, run_safe_bash, split_script
from skydive_agent.agent.prompts import build_system_prompt


def test_only_windows_is_told_to_prefer_commands():
    windows = build_system_prompt("windows", host_platform="win32")
    assert windows.count("Commands first") == 2 and "<<'EOF'" in windows and "GetActiveObject" in windows
    assert "commands cannot see" in windows
    assert "Commands first" not in build_system_prompt("macos", host_platform="darwin")
    assert "Commands first" not in build_system_prompt("android", host_platform="win32")


@pytest.mark.parametrize(("command", "line", "script"), [
    ("python - <<'EOF'\nfor i in range(2):\n    print(i)\nEOF", "python -", "for i in range(2):\n    print(i)\n"),
    ('cd /d "C:\\x" && python <<EOF\nprint(1)\nEOF', 'cd /d "C:\\x" && python -', "print(1)\n"),
    ("python - a.txt <<\"PY\"\r\nprint(1)\r\nPY\r\n&& dir", "python - a.txt && dir", "print(1)\n"),
    ("python - <<'EOF'\nprint(1)", "python -", "print(1)\n"),
    ("python - <<'EOF\"\nprint(1)\nEOF", "python -", "print(1)\n"),
    ('python -c "print(1)"', 'python -c "print(1)"', None),
    ("echo a << b", "echo a << b", None),
])
def test_a_script_is_taken_out_of_the_command(command, line, script):
    assert split_script(command) == (line, script)


def test_a_script_runs_as_it_is_written(tmp_path):
    command = "python - <<'EOF'\nname = \"O'Neil \\\"x\\\" 100%\"\nfor word in ['账单', name]:\n    print(word)\nEOF"
    result = asyncio.run(run_safe_bash(command, cwd=tmp_path))
    assert result.exit_code == 0, result.stderr
    assert result.stdout.split("\n")[0].strip() == "账单" and "O'Neil \"x\" 100%" in result.stdout
    assert result.command == command


def test_what_a_script_does_is_checked_too(tmp_path):
    result = asyncio.run(run_safe_bash("python - <<'EOF'\nimport os\nos.kill(1, 9)\nEOF", cwd=tmp_path))
    assert result.blocked


@pytest.mark.parametrize(("written", "run"), [
    ('cmd /c "dir C:\\Windows /ad /b | find /c /v """', 'dir C:\\Windows /ad /b | find /c /v ""'), ('cmd /c "dir /b"', "dir /b"),
    ('cmd /c "C:\\my tools\\x.exe" "a b"', '"C:\\my tools\\x.exe" "a b"'), ('cmd.exe /c "type "C:\\my files\\a.txt""', 'type "C:\\my files\\a.txt"')])
def test_quotes_around_the_whole_command_go_with_the_wrapper(written, run):
    assert normalize_bash_command(written, platform="win32") == run


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_a_program_that_a_command_starts_is_not_waited_for_and_stays_open(tmp_path):
    """`start mspaint a.png` was waited for until the time was up, and Paint was ended with it."""
    late = tmp_path / "late.txt"
    program = tmp_path / "program.py"
    program.write_text(f"import time\ntime.sleep(2)\nopen(r'{late}', 'w').write('still here')", encoding="utf-8")

    async def go():
        result = await run_safe_bash(f'echo before && start /b "" "{sys.executable}" "{program}"', cwd=tmp_path, timeout_s=8)
        await asyncio.sleep(3)
        return result
    result = asyncio.run(go())
    assert result.exit_code == 0 and "before" in result.stdout and result.elapsed_ms < 1800 and late.exists()


def test_all_that_a_command_prints_arrives(tmp_path):
    result = asyncio.run(run_safe_bash("python - <<'EOF'\nimport sys\nprint('x' * 300000)\nprint('last')\nprint('wrong', file=sys.stderr)\nEOF", cwd=tmp_path))
    assert result.stdout.rstrip().endswith("last") and len(result.stdout) > 20000 and "wrong" in result.stderr


@pytest.mark.parametrize("command", [
    "shutdown /s /t 0", "shutdown.exe -r", "shutdown/s", "sudo shutdown now", "sudo reboot", "reboot", "echo x && reboot", "systemctl poweroff", "/sbin/halt", "bash -c 'reboot'",
    'cmd /c "shutdown /r"', "powershell -c \"Restart-Computer -Force\"", "powershell -c Stop-Computer", "wmic os where primary=true reboot",
    "python -c \"import os; os.system('shutdown /s')\"", "python - <<'EOF'\nimport subprocess\nsubprocess.run(['shutdown', '/r'])\nEOF", "python - <<'EOF'\nimport os\nos.system('reboot')\nEOF",
    "python -c \"import ctypes; ctypes.windll.user32.ExitWindowsEx(2, 0)\"",
])
def test_the_computer_is_not_switched_off_by_command(command):
    assert check_bash_safety(command, platform="win32") == "system power command"


@pytest.mark.parametrize("command", [
    "python - <<'EOF'\nrows = [(354360, 'extensions failing to load requires a pc reboot to working again', 6)]\nprint(rows)\nEOF",
    "python -c \"print('Shutdown-related issues, a reboot helps; halt on error')\"", "python - <<'EOF'\ntext = '''First steps\nReboot the router\nShutdown takes long'''\nEOF",
    "findstr /i reboot notes.txt", "python - <<'EOF'\nfrom concurrent.futures import ThreadPoolExecutor\npool = ThreadPoolExecutor()\npool.shutdown()\nEOF", "type shutdown.log",
])
def test_words_about_switching_off_are_only_words(command):
    """An issue title with "requires a pc reboot" was refused twice: the model then wrote "restart" into the user's table."""
    assert check_bash_safety(command, platform="win32") is None
