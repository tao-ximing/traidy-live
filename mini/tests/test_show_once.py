"""A result is opened for the user at most once, and no command fetches windows to the front."""
import time

import pytest

from skydive_agent.actions.bash_tool import check_bash_safety, opened_files, starts_program
from skydive_agent.actions.windows_seen import Window, bring_over, elsewhere, named
from tests_command import answer, run


@pytest.mark.parametrize(("command", "names"), [
    ('start "" "C:\\x\\garden.pptx"', {"garden.pptx"}), ("start C:/x/a.docx", {"a.docx"}), ('start winword "C:\\my files\\Plan 2.docx"', {"plan 2.docx"}),
    ("powershell -c \"Invoke-Item 'C:\\x\\a.xlsx'\"", {"a.xlsx"}), ("python -c \"import os; os.startfile(r'C:\\x\\a.pdf')\"", {"a.pdf"}), ("explorer C:\\x\\a.png", {"a.png"}),
    ("python make.py C:\\x\\a.docx", set()), ("type a.txt", set()), ("npm start", set()), ("copy C:\\x\\start.docx C:\\y", set()), ("start notepad", set()),
])
def test_what_a_command_opens(command, names):
    assert opened_files(command) == names


@pytest.mark.parametrize("command", [
    "powershell -c \"(New-Object -ComObject WScript.Shell).AppActivate('Excel')\"", "python -c \"import win32gui; win32gui.SetForegroundWindow(h)\"",
    "python -c \"ctypes.windll.user32.ShowWindow(h, 9)\"", "python -c \"win32gui.BringWindowToTop(h)\"",
])
def test_windows_are_not_fetched_by_command(command):
    assert "window" in (check_bash_safety(command, platform="win32") or "")


@pytest.fixture
def opened(monkeypatch):
    """Commands are only noted; `up` holds the files whose window comes."""
    from skydive_agent.actions.bash_tool import BashExecResult
    ran, up = [], set()

    async def pretend(command, **_):
        ran.append(command)
        return BashExecResult(command, 0, "", "", 1.0)

    def seen(names, *_):
        return {n: f"{n} - Word" for n in names if n in up and ran}
    monkeypatch.setattr("skydive_agent.agent.runtime.run_safe_bash", pretend)
    monkeypatch.setattr("skydive_agent.agent.runtime.shown", seen)
    monkeypatch.setattr("skydive_agent.agent.runtime.wait_for", seen)
    monkeypatch.setattr("skydive_agent.agent.runtime.bring_over", lambda *_: [])  # it would wait for a real window
    return ran, up


OPEN = [answer("show it", 'start "" "C:\\x\\a.docx"'), answer("again", 'start "" "C:/x/A.docx"'), answer("again", "start C:/x/a.docx"), answer(done=True)]


def test_a_file_that_is_on_the_screen_is_not_opened_again(tmp_path, opened):
    ran, up = opened
    up.add("a.docx")
    _, _, asked = run(tmp_path, OPEN[0], OPEN[1], OPEN[3])
    assert len(ran) == 1 and "on the screen now" in asked[1] and "already open on the screen" in asked[2]


@pytest.fixture
def camera(monkeypatch):
    """Every picture that is taken after a step, by its label."""
    import base64

    from skydive_agent.agent.runtime import SkyDiveRuntime
    from skydive_agent.types import ScreenFrame
    taken = []

    async def capture(self, label, *, fresh_after):
        taken.append(label)
        return ScreenFrame(seq=len(taken), ts=fresh_after + 1, width=8, height=8, jpeg_bytes=base64.b64decode("/9j/4AAQSkZJRg==")), True
    monkeypatch.setattr(SkyDiveRuntime, "_capture_post_action_frame", capture)
    return taken


def test_the_check_after_a_command_that_opened_a_window_sees_the_screen(tmp_path, opened, camera):
    """It was told "on the screen now" without a picture, and printed the image as letters to read it."""
    _, up = opened
    up.add("a.docx")
    _, _, asked = run(tmp_path, answer("look", "dir"), OPEN[0], OPEN[3])
    assert "image_url" not in asked[1] and "image_url" in asked[2] and "8x8 px" in asked[2] and len(camera) == 1


def test_no_picture_is_taken_when_no_window_has_come(tmp_path, opened, camera):
    _, _, asked = run(tmp_path, OPEN[0], OPEN[3])
    assert "no window has come" in asked[1] and "image_url" not in asked[1] and not camera


def test_a_file_that_was_changed_meanwhile_may_be_opened_again(tmp_path, opened, monkeypatch):
    ran, up = opened
    up.add("a.docx")
    monkeypatch.setattr("skydive_agent.context.originals.Originals.after", lambda self: "changed: A.docx" if "edit" in ran[-1] else "")
    run(tmp_path, OPEN[0], answer("change it", "edit a.docx"), OPEN[1], OPEN[3])
    assert len(ran) == 3


def test_a_file_whose_window_does_not_come_is_tried_once_more_and_then_only_told(tmp_path, opened):
    ran, _ = opened
    _, _, asked = run(tmp_path, *OPEN)
    assert len(ran) == 2 and "no window has come" in asked[1] and "no window came" in asked[3] and "say" in asked[3]


def test_a_window_is_recognized_by_the_name_of_its_file(monkeypatch):
    from skydive_agent.actions import windows_seen
    monkeypatch.setattr(windows_seen, "titles", lambda: ["Inbox", "Plan 2 - Word", "agreement.docx  -  Word"])
    assert windows_seen.shown({"plan 2.docx", "agreement.docx", "x.docx"}) == {"plan 2.docx": "Plan 2 - Word", "agreement.docx": "agreement.docx  -  Word"}


class Screens:
    """Windows by number: True when the window is on the main screen."""

    def __init__(self, *states, front=(1,)):
        self.states, self.fronts, self.moved = list(states), list(front), []

    def windows(self):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def front(self):
        return self.fronts.pop(0) if len(self.fronts) > 1 else self.fronts[0]

    def brought(self, known, seconds):
        start = time.monotonic()
        return bring_over(known, 1, seconds, self.windows, self.front, self.moved.append), time.monotonic() - start


def test_a_new_window_on_the_side_screen_is_brought_to_the_main_one():
    """Calculator was started three times: each window opened on the screen the model does not see."""
    screens = Screens({1: True, 2: False}, {1: True, 2: False, 3: False}, front=(1, 3))
    assert screens.brought({1, 2}, 1)[0] == [3] and screens.moved == [3]


def test_a_window_on_the_side_that_opening_brought_to_the_front_comes_over():
    screens = Screens({1: True, 2: False, 4: False}, front=(1, 2))
    assert screens.brought({1, 2, 4}, 1)[0] == [2]


def test_windows_that_were_there_stay_where_they_are():
    screens = Screens({1: True, 2: False})
    assert screens.brought({1, 2}, 0.3)[0] == [] and not screens.moved


def test_a_new_window_on_the_main_screen_is_left_alone_and_not_waited_for():
    moved, took = Screens({1: True, 2: True}).brought({1}, 5)
    assert moved == [] and took < 1


SIDE = [Window(1, "contract.docx - Word", True), Window(2, "receipt.png - Paint", False), Window(3, 'He said "x" - Notepad', False)]


def test_the_model_is_told_what_is_open_on_the_other_screen():
    """Paint with the picture stood on the side screen: the model read the picture as letters printed by a script, 116 s."""
    note = elsewhere(lambda: SIDE)
    assert '"receipt.png - Paint"' in note and "contract.docx" not in note and "open_app" in note
    assert elsewhere(lambda: SIDE[:1]) == "" and "and 12 more" in elsewhere(lambda: SIDE[1:2] * 20)


def test_an_open_window_is_found_by_its_whole_title_only():
    assert named("Receipt.png - Paint", lambda: SIDE).number == 2
    assert named("Paint", lambda: SIDE) is None and named("Word", lambda: SIDE) is None


@pytest.mark.parametrize("name", ["_preview.png", "no such program"])
def test_a_name_that_nothing_has_is_told_at_once(monkeypatch, name):
    """`cmd /c start` put up a dialog "Windows cannot find ..." and waited 45 s for somebody to click it."""
    import asyncio

    from skydive_agent.actions import windows_executor as we
    from skydive_agent.actions.parser import parse_action_line

    def not_found(path):
        raise FileNotFoundError(2, "not found", path)
    monkeypatch.setattr("os.startfile", not_found, raising=False)
    monkeypatch.setattr(we, "named", lambda name: None)
    monkeypatch.setattr(we, "_find_windows_shortcut", lambda name: None)
    start = time.monotonic()
    result = asyncio.run(we.WindowsExecutor(app_open_wait_ms=0).execute(parse_action_line(f'open_app "{name}"'), None))
    assert not result.ok and name in result.error and time.monotonic() - start < 2


@pytest.mark.parametrize(("url", "named_"), [("http://127.0.0.1:8080/v1", True), ("https://api.example.com/v1", False)])
def test_what_is_open_is_told_to_a_model_on_this_computer_only(tmp_path, monkeypatch, url, named_):
    from skydive_agent.actions.parser import parse_action_line
    from skydive_agent.agent import runtime as rt
    from skydive_agent.config import AppConfig
    from skydive_agent.types import ActionResult
    monkeypatch.setattr(rt, "open_now", lambda: 'Open windows: "contract.docx - Word"')
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.llm.base_url = str(tmp_path), url
    session = rt.SkyDiveRuntime(cfg)
    monkeypatch.setattr(session, "_resolved_target", lambda: "windows")
    failed = ActionResult(command=parse_action_line('open_app "x"'), ok=False, error="nothing is called x")
    assert ("contract.docx" in session._with_open_windows(failed).error) is named_


@pytest.mark.parametrize(("command", "starts"), [("start calc.exe", True), ("start mspaint \"C:\\x\\a.png\"", True), ("powershell -c \"Start-Process notepad\"", True), ("npm start", False), ("dir", False)])
def test_commands_after_which_a_window_is_awaited(command, starts):
    assert starts_program(command) is starts
