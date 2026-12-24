"""The two columns above the bar: the user's words on the left, answers, steps and state on the right."""
from __future__ import annotations

import asyncio
import ctypes
import queue
import sys
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from skydive_agent.api.skydive_session import SkydiveAppSession
from skydive_agent.talk_panel import LONGEST, TalkPanel, doing
from skydive_agent.types import EngineEvent
from windows.miniskydive_win import MiniSkydiveWindowsClient


@pytest.mark.parametrize("what, text, line", [
    ("action", "click 1088 350 left", "点 1088 350"),
    ("action", 'type "hello"', '输入 "hello"'),
    ("action", 'say "好了"', ""),  # comes as an answer
    ("action", 'open_app "Chrome"', ""),
    ("command", "dir C:\\Windows\n  /ad", "运行命令：dir C:\\Windows /ad"),
    ("plan", "先打开设置", "打算：先打开设置"),
    ("failed", "outside the picture", "没做成：outside the picture"),
    ("plan", "  ", ""),
])
def test_a_step_is_one_line_for_the_user(what, text, line):
    assert doing(what, text) == line


def test_a_long_command_is_cut():
    assert len(doing("command", "x" * 1000)) < LONGEST + 20


@pytest.fixture(scope="module")
def screen():
    """One for all tests: Tk started again and again in one process sometimes does not find its own files."""
    tk = pytest.importorskip("tkinter")
    if sys.platform != "win32":
        pytest.skip("shown on Windows only")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no screen: {exc}")
    root.withdraw()
    yield tk, root
    root.destroy()


@pytest.fixture
def panel(screen):
    shown = TalkPanel(*screen, 1.0, (1920, 1080))
    shown.window.geometry("980x210+-9000+-9000")
    shown.window.update()
    yield shown
    shown.window.destroy()


def lines(box) -> list[str]:
    return [line[6:] for line in box.get("1.0", "end").splitlines() if line]  # without the time


def test_every_sentence_stays_and_the_unfinished_one_is_replaced(panel):
    panel.heard("I think", final=False)
    panel.heard("我觉得", final=False)
    assert lines(panel.said) == ["我觉得"]
    panel.heard("我觉得可以。", final=True)
    panel.heard("打开", final=False)
    panel.heard("打开设置。", final=True)
    assert lines(panel.said) == ["我觉得可以。", "打开设置。"]


def test_answers_never_cover_what_was_said(panel):
    panel.heard("打开设置。", final=True)
    panel.does("action", "click 10 20 left")
    panel.says("打开了。")
    panel.state("Planning")
    assert lines(panel.said) == ["打开设置。"]
    assert lines(panel.answers) == ["点 10 20", "打开了。"]
    assert panel._state.cget("text") == "它 · 看结果，想下一步"


def test_it_follows_the_newest_line_unless_the_user_scrolled_back(panel):
    for n in range(60):
        panel.says(f"第 {n} 句")
    panel.window.update()
    assert panel.answers.yview()[1] == 1.0
    panel.scroll(-20)
    panel.window.update()
    top = panel.answers.index("@0,0")
    panel.says("新的")
    panel.window.update()
    assert panel.answers.index("@0,0") == top and panel.answers.yview()[1] < 1.0
    panel.scroll(200)
    panel.says("最新的")
    panel.window.update()
    assert panel.answers.yview()[1] == 1.0


def test_the_mouse_goes_through_it_and_screenshots_miss_it(panel):
    user32 = ctypes.windll.user32
    window = user32.GetParent(panel.window.winfo_id()) or panel.window.winfo_id()
    style, hidden = user32.GetWindowLongW(window, -20), ctypes.c_uint(0)
    assert all(style & bit for bit in (0x80000, 0x20, 0x80, 0x8000000))
    assert user32.GetWindowDisplayAffinity(window, ctypes.byref(hidden)) and hidden.value == 0x11


@pytest.mark.parametrize("bar_y, y", [(962, 962 - 210 - 8), (100, 162)])
def test_it_stands_above_the_bar_or_below_when_there_is_no_room(panel, bar_y, y):
    panel.place(540, bar_y, 840)
    panel.window.update()
    assert panel.window.geometry() == f"980x210+470+{y}"
    panel.window.geometry("980x210+-9000+-9000")


def client(talk):
    c = object.__new__(MiniSkydiveWindowsClient)
    c.ui_queue, c.talk, c._show_caption = queue.Queue(), talk, Mock()
    c._ink_items, c._cursor_item_ids, c._caption_ids = [], [], []
    c.stop_flag = threading.Event()
    c.stop_flag.set()
    c._refresh_overlay_platform_mask = Mock()
    return c


def test_the_window_puts_each_message_on_its_side():
    c = client(Mock())
    for message in (("heard", ("打开", False)), ("heard", ("打开设置。", True)), ("doing", ("action", "click 1 2 left")), ("say", "好了")):
        c.ui_queue.put(message)
    c._ui_tick()
    assert [(x.args, x.kwargs) for x in c.talk.heard.call_args_list] == [(("打开",), {"final": False}), (("打开设置。",), {"final": True})]
    c.talk.does.assert_called_once_with("action", "click 1 2 left")
    c.talk.says.assert_called_once_with("好了")
    c._show_caption.assert_not_called()


def test_without_the_panel_words_and_answers_are_captions():
    c = client(None)
    for message in (("heard", ("打开设置。", True)), ("doing", ("action", "click 1 2 left")), ("say", "好了")):
        c.ui_queue.put(message)
    c._ui_tick()
    assert [x.args[0] for x in c._show_caption.call_args_list] == ["🎙 打开设置。", "好了"]


def test_the_server_tells_the_window_what_it_does():
    session = SimpleNamespace(
        emit=AsyncMock(), set_label=AsyncMock(), append_task_note=Mock(), runtime=SimpleNamespace(_state="running"), _step_fast_said=False)
    events = [
        ("action.emit", {"step": 1, "raw": "click 1 2 left", "verb": "click"}), ("action.result", {"ok": True, "error": None}),
        ("action.result", {"ok": False, "error": "outside"}), ("bash.started", {"step": 1, "command": "dir"}),
        ("reflection.json", {"decision": {"next_action_plan": "再点一次", "should_continue": True}}),
        ("reflection.json", {"decision": {"next_action_plan": 'say "好了" and done', "task_completed": True}}),
    ]
    for kind, data in events:
        asyncio.run(SkydiveAppSession._on_runtime_event(session, EngineEvent(type=kind, data=data)))
    told = [(x.kwargs["what"], x.kwargs["text"]) for x in session.emit.await_args_list if x.args == ("agent.doing",)]
    assert told == [("action", "click 1 2 left"), ("failed", "outside"), ("command", "dir"), ("plan", "再点一次")]


def test_the_button_shows_the_model_and_whether_pictures_leave_the_computer(screen, monkeypatch):
    tk, root = screen
    c = client(Mock())
    c.tk, c.bar_frame, c._sp, c._layout_floating_bar = tk, tk.Frame(root), lambda n: n, Mock()
    c.entry = tk.Entry(c.bar_frame)
    c.entry.pack(side="left")
    models = [{"name": "qwen", "title": "千问", "away": False}, {"name": "far", "title": "DeepSeek", "away": True}]
    c.ui_queue.put(("brains", {"brains": [], "now": None}))
    c._ui_tick()
    assert c.brain_btn is None  # a server without a list: the bar stays as it was
    c.ui_queue.put(("brains", {"brains": models, "now": "qwen"}))
    c._ui_tick()
    button, menu = c.brain_btn, c.brain_btn.nametowidget(c.brain_btn["menu"])
    assert button["text"].startswith("千问") and [menu.entrycget(n, "label") for n in range(2)] == ["千问", "DeepSeek（截图会发出去）"]
    asked, plain = [], str(button["fg"])
    monkeypatch.setattr(c, "_choose_brain", asked.append)
    menu.invoke(1)
    c.ui_queue.put(("brain", models[1]))
    c._ui_tick()
    assert asked == ["far"] and c.brain_btn is button and button["text"].startswith("DeepSeek") and str(button["fg"]) != plain
    assert "截图会发到它的服务器" in c.talk.does.call_args.args[1]
