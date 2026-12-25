"""The boundaries, on a made-up desktop: nothing is looked at, opened or pressed."""
import urllib.error
import urllib.request

import pytest

import attempt
import desk as d

MINE, THEIRS, FOLDER, TASKBAR, CODE, EDGE, CHROME = range(1, 8)
PROCESS = {MINE: "excel.exe", THEIRS: "code.exe", FOLDER: "explorer.exe", TASKBAR: "explorer.exe", CODE: "code.exe", EDGE: "msedge.exe", CHROME: "chrome.exe"}
CLASS = {FOLDER: "Progman", TASKBAR: "Shell_TrayWnd"}


@pytest.fixture
def desk(monkeypatch, tmp_path):
    w = d.Desk.__new__(d.Desk)  # no threads, no hooks
    w.el, w.task, w.person_at, w.front, w.opened = {}, tmp_path, -100.0, MINE, []
    monkeypatch.setattr(d.protect, "process_name", lambda h: PROCESS.get(h, ""))
    monkeypatch.setattr(d.protect, "is_protected", lambda h: PROCESS.get(h) in d.protect.BLOCKED_PROCESSES)
    monkeypatch.setattr(d.protect, "top_windows", lambda: {})
    monkeypatch.setattr(d, "cls", lambda h: CLASS.get(h, ""))
    monkeypatch.setattr(d, "title", lambda h: "")
    monkeypatch.setattr(d, "ours_code", lambda h: h == CODE)
    monkeypatch.setattr(d, "test_edge_window", lambda h: h == EDGE)
    monkeypatch.setattr(d, "at_pixel", lambda q: q[0])  # the first number of a place names the window there
    monkeypatch.setattr(d, "u", type("U", (), {"GetForegroundWindow": lambda s: w.front})())
    monkeypatch.setattr(d.file_box, "refuses", lambda *a: None)
    monkeypatch.setattr(d.edge, "browse", lambda url="": w.opened.append(("edge", url)))
    monkeypatch.setattr(d, "open_code", lambda *a: w.opened.append(("code",)))
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    return w


def click(desk, h):
    a, p = d.Action("left_click", (0, 0)), [(h, 0)]
    return desk.refuse(a, p) or desk.protected(p)


@pytest.mark.parametrize("h,ok", [(MINE, True), (CODE, True), (EDGE, True), (THEIRS, False), (FOLDER, False), (TASKBAR, False), (CHROME, False)])
def test_only_the_windows_of_the_task_are_clicked(desk, h, ok):
    assert (click(desk, h) is None) == ok


def test_keys_go_by_the_window_in_front(desk):
    a = d.Action("key", keys=("a",))
    assert desk.refuse(a, []) is None and desk.protected([]) is None
    desk.front = CHROME
    assert "chrome.exe" in desk.protected([])


@pytest.mark.parametrize("name,ok", [("Excel", True), ("Microsoft Edge", True), ("Google Chrome", True), ("WeChat", False), ("微信", False), ("cmd", False), ("Notion", False)])
def test_programs_of_the_user_are_not_started(desk, name, ok):
    assert (desk.refuse(d.Action("open_app", text=name), []) is None) == ok


@pytest.mark.parametrize("url,ok", [("https://a.com", True), ("abc.net.au/news", True), ("file:///C:/Users/me/a.txt", False), (d.BENCH.as_uri() + "/x/a.pdf", True)])
def test_only_web_addresses_and_the_tasks_own_files_are_opened(desk, url, ok):
    assert (desk.refuse(d.Action("open_url", text=url), []) is None) == ok


@pytest.mark.parametrize("name", ["Google Chrome", "edge", "浏览器", "Microsoft Edge"])
def test_every_browser_is_the_test_browser(desk, name):
    assert desk.start(name) is None and desk.opened == [("edge", "")]


def test_visual_studio_code_has_the_test_profile(desk):
    assert desk.start("VS Code") is None and desk.opened == [("code",)]


def test_an_address_is_not_started_as_a_program(desk):
    assert "open_url" in desk.start("https://example.com") and not desk.opened


def test_nothing_is_sent_while_the_person_has_the_mouse(desk, monkeypatch):
    desk.person_at, sent = d.time.monotonic(), []
    monkeypatch.setattr(d.time, "sleep", lambda s: setattr(desk, "person_at", -100.0))  # lets go while it waits
    assert "using the mouse" in desk.carry_out(d.Action("left_click"), [(MINE, 0)], lambda: sent.append(1)) and not sent


def test_a_protected_window_keeps_the_hands_still(desk):
    sent = []
    assert desk.carry_out(d.Action("left_click"), [(CHROME, 0)], lambda: sent.append(1)) and not sent
    assert desk.carry_out(d.Action("left_click"), [(MINE, 0)], lambda: sent.append(1)) is None and sent == [1]


def test_macros_are_closed(desk):
    assert "macros" in desk.office_doors(d.Action("key", keys=("alt", "f11")), [])


def test_the_halves_of_the_screen():
    assert d.side((0, 0, 900, 1000), 1920) == "left" and d.side((960, 0, 1920, 1000), 1920) == "right" and d.side((0, 0, 300, 300), 1920) is None


def test_only_the_games_are_served():
    attempt.serve_games()
    assert b"<" in urllib.request.urlopen(attempt.Web.base + "games/play.html?g=air&seed=1", timeout=5).read()
    for path in ("docs.py", "games/../docs.py", "games/%2e%2e/docs.py", ""):
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(attempt.Web.base + path, timeout=5)


def test_all_fifty_tasks_are_there():
    assert len({t.no for t in attempt.TASKS.values()}) == 50
