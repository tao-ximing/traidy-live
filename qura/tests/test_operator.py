"""The model that operates by itself, without a model, a network or a screen: names, waiting for results, and what the user is asked first."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from qura.live_operator import FAILS_MOST, Call, LiveOperator, Question
from qura.operator_hands import Hands
from qura.operator_rules import command_needs_leave, keys_need_leave, needs_leave, says_no
from qura.operator_steps import BadStep, keys_of, read_step
from qura.operator_words import OPERATOR, tools
from qura.screen_text import DOCUMENT, FIELD, SLIDER, TEXT, Control, Reading, find, fit, told, without_repeats
from qura.windows_takeover import touched
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

SCREEN = (2000, 1000)


def button(name: str, at: int = 0, *flags: str, kind: str = "按钮", **more: Any) -> Control:
    return Control(kind=kind, name=name, rect=(at, 100, at + 40, 140), flags=flags, **more)


def window(*controls: Control, number: int = 7, title: str = "t", app: str = "a.exe", **more: Any) -> Reading:
    return Reading(window=number, app=app, title=title, controls=controls, windows=frozenset({number}), **more)


# ------------------------------------------------------------------ names
@pytest.mark.parametrize(("target", "name"), [("新建", "新建(N)..."), ("文件", "文件(F)"), ("出牌按钮", "出牌"), ("ＯＫ", "ok"), ("Save As", "Save As…"), ("File", "&File")])
def test_a_control_is_found_by_what_it_is_called(target: str, name: str) -> None:
    assert find(window(button("别的"), button(name, 100)), target).control == button(name, 100)


def test_a_similar_name_is_offered_and_not_taken() -> None:
    found = find(window(button("全部删除")), "删除")
    assert found.control is None and found.near == ("全部删除",)


def test_of_several_with_one_name_none_is_guessed() -> None:
    two = window(button("八万"), button("八万", 100))
    assert find(two, "八万").many == 2 and find(two, "八万").control is None
    assert find(two, "八万", nth=2).control == two.controls[1] and find(two, "八万", nth=3).many == 2
    assert find(two, "八万", at=(110, 120)).control == two.controls[1]


def test_an_entry_and_the_link_in_it_are_one_thing() -> None:
    entry, link = Control("列表项", "首页", (0, 0, 200, 50)), Control("链接", "首页", (10, 10, 60, 40))
    assert find(window(entry, link), "首页").control == link


def test_a_control_is_taken_before_the_text_beside_it() -> None:
    assert find(window(Control(TEXT, "提交", (500, 0, 540, 20)), button("提交")), "提交").control == button("提交")


def test_text_inside_a_button_is_not_told_twice() -> None:
    assert without_repeats([button("提交"), Control(TEXT, "提交", (5, 105, 30, 130)), Control(TEXT, "提交", (500, 0, 540, 20))])[1].rect[0] == 500


# ------------------------------------------------------------------ what the model is told
def test_only_what_has_changed_is_told() -> None:
    before, now = window(button("甲"), *(button(f"x{i}") for i in range(30))), window(button("乙"), *(button(f"x{i}") for i in range(30)))
    assert told(before, now, 3000) == "相对上一步的变化：\n- [按钮] 甲\n+ [按钮] 乙"
    assert told(before, before, 3000) == "（没有变化）"
    assert told(None, now, 3000).startswith("当前完整：\n[按钮] 乙") and told(window(button("甲"), number=8), now, 3000).startswith("当前完整")


def test_a_password_and_a_private_window_are_not_told() -> None:
    assert "geheim" not in window(Control(FIELD, "密码", (0, 0, 9, 9), value="geheim", password=True)).lines[0]
    assert "只属于用户" in told(None, window(private=True), 3000)


def test_when_there_is_too_much_the_controls_stay() -> None:
    rows = [f"[文本] {'字' * 50} {i}" for i in range(50)] + ["[按钮] 提交"]
    short = fit(rows, 600)
    assert "[按钮] 提交" in short and "没有列出" in short and len(short) < 700


# ------------------------------------------------------------------ steps
def test_places_are_thousandths_and_keys_are_those_of_windows() -> None:
    assert read_step({"action": "click", "x": 500, "y": 1000}, SCREEN).at == (1000, 999)
    assert keys_of("Cmd+Shift+S") == ("ctrl", "shift", "s") and keys_of("return") == ("enter",) and keys_of("Del") == ("delete",)


@pytest.mark.parametrize("args", [{"action": "fly"}, {"action": "click"}, {"action": "type", "target": "a"}, {"action": "click", "x": 5}, {"action": "click", "x": 5, "y": 2000},
                                  {"action": "press", "keys": "ctrl+foo"}, {"action": "drag", "target": "a"}, {"action": "slide", "target": "a"}, {"action": "slide", "target": "a", "value": "x"}])
def test_what_cannot_be_done_goes_back_to_the_model(args: dict[str, Any]) -> None:
    with pytest.raises(BadStep):
        read_step(args, SCREEN)


# ------------------------------------------------------------------ asked first
@pytest.mark.parametrize("name", ["发送", "发送(S)", "立即购买", "删除", "确认付款", "永久删除", "清空回收站", "卸载", "Send", "Delete forever", "Place your order", "Pay $12.50", "Move to trash"])
def test_what_cannot_be_taken_back_needs_leave(name: str) -> None:
    assert needs_leave(button(name))


@pytest.mark.parametrize("name", ["已发送", "发送到", "删除线", "发件人", "支付宝", "订单", "购买记录", "保存", "Format", "Sender", "Posts", "Deleted items", "取消发送"])
def test_harmless_names_do_not(name: str) -> None:
    assert not needs_leave(button(name))


def test_keys_that_send_or_delete_need_leave_too() -> None:
    chat = window(Control(FIELD, "消息", (0, 0, 9, 9), value="hi", focused=True), button("发送"))
    assert keys_need_leave(("enter",), chat) and keys_need_leave(("ctrl", "enter"), chat) and keys_need_leave(("enter",), window(button("发送")))
    assert not keys_need_leave(("enter",), window(button("发送"), Control("列表项", "a", (0, 0, 9, 9), focused=True)))
    assert keys_need_leave(("shift", "delete"), window()) and keys_need_leave(("delete",), window(app="explorer.exe")) and not keys_need_leave(("delete",), window(app="EXCEL.EXE"))
    assert keys_need_leave(("enter",), window(Control(TEXT, "确定要删除这个文件吗？", (0, 0, 9, 9)), button("是(Y)")))


@pytest.mark.parametrize(("command", "asks"), [("del a.txt", True), ("powershell -c Remove-Item a.txt", True), ('python -c "import os; os.remove(\'a\')"', True), ('python -c "from pathlib import Path; Path(\'a\').unlink()"', True), ("dir /b", False),
                                               ("echo delete me", False), ("python -c \"print('model')\"", False)])
def test_commands_that_delete_need_leave(command: str, asks: bool) -> None:
    assert bool(command_needs_leave(command)) is asks


@pytest.mark.parametrize(("words", "no"), [("不要", True), ("别发", True), ("算了", True), ("no, wait", True), ("好", False), ("可以，发吧", False), ("不用问了直接发", False), ("没问题", False)])
def test_a_plain_no_is_understood(words: str, no: bool) -> None:
    assert says_no(words) is no


# ------------------------------------------------------------------ hands
class Screen:
    """A window that answers clicks and keys as told; time passes only when somebody waits."""

    def __init__(self, first: Reading, does: Callable[[ActionCommand, Reading], Reading] = lambda cmd, now: now) -> None:
        self.now, self.does, self.sent, self.time = first, does, [], 0.0
        self.values: dict[str, str] = {}

    async def read(self) -> Reading:
        return self.now

    async def value_of(self, control: Control) -> str | None:
        return self.values.get(control.name)

    async def has_selection(self, control: Control) -> bool:
        return False

    async def slide(self, control: Control, value: float) -> float | None:
        self.now = window(Control(SLIDER, control.name, control.rect, span=(value, *control.span[1:])))
        return value

    async def execute(self, cmd: ActionCommand, frame: ScreenFrame | None) -> ActionResult:
        self.sent.append((cmd.verb, cmd.args))
        self.now = self.does(cmd, self.now)
        return ActionResult(command=cmd)

    async def sleep(self, seconds: float) -> None:
        self.time += seconds
        await asyncio.sleep(0)


def hands(screen: Screen, picture: Callable[[], ScreenFrame | None] = lambda: None, **more: Any) -> Hands:
    more = {"window_at": lambda x, y: 7, "is_ours": lambda w: False, **more}
    return Hands(screen, screen.execute, picture, lambda: SCREEN, sleep=screen.sleep, clock=lambda: screen.time, **more)


def do(screen: Screen, args: dict[str, Any], **more: Any) -> Any:
    return asyncio.run(hands(screen, **more).do(read_step(args, SCREEN), screen.now))


def test_a_click_goes_to_the_middle_and_waits_until_the_window_is_quiet() -> None:
    screen = Screen(window(button("提交", 100)), lambda cmd, now: window(button("完成")))
    outcome = do(screen, {"action": "click", "target": "提交"})
    assert outcome.seen == "changed" and screen.sent == [("click", {"x": 120, "y": 120})] and 0.28 <= screen.time < 0.6


def test_a_click_without_effect_is_noticed_quickly() -> None:
    screen = Screen(window(button("提交")))
    assert do(screen, {"action": "click", "target": "提交"}).seen == "unchanged" and screen.time < 1.0


def test_what_is_covered_disabled_or_unknown_is_not_clicked() -> None:
    for screen, more in ((Screen(window(button("提交"))), {"window_at": lambda x, y: 9}), (Screen(window(button("提交"))), {"is_ours": lambda w: True}),
                         (Screen(window(button("提交", 0, "禁用"))), {}), (Screen(window(button("别的"))), {}), (Screen(window(private=True)), {})):
        assert do(screen, {"action": "click", "target": "提交"}, **more).seen == "failed" and screen.sent == []


def test_what_has_no_name_is_clicked_where_the_model_sees_it() -> None:
    screen = Screen(window(), lambda cmd, now: window(button("开始")))
    assert do(screen, {"action": "click", "target": "蓝色图标", "x": 500, "y": 500}).seen == "changed" and screen.sent[0][1] == {"x": 1000, "y": 500}


def test_text_is_put_at_the_end_and_read_back() -> None:
    field = Control(FIELD, "标题", (0, 0, 100, 20), value="早")
    screen = Screen(window(field))
    screen.values["标题"] = "早"

    def types(cmd: ActionCommand, now: Reading) -> Reading:
        if cmd.verb != "type":
            return now
        screen.values["标题"] += cmd.args["text"]
        return window(Control(FIELD, "标题", field.rect, value=screen.values["标题"], focused=True))
    screen.does = types
    outcome = do(screen, {"action": "type", "target": "标题", "text": "上好"})
    assert outcome.seen == "changed" and "已核对" in outcome.detail and [v for v, _ in screen.sent] == ["click", "hotkey", "type"]
    assert screen.sent[1][1] == {"keys": ["ctrl", "end"]}


def test_a_new_line_in_a_chat_does_not_send() -> None:
    chat = Screen(window(Control(FIELD, "消息", (0, 0, 100, 20), focused=True), button("发送")))
    do(chat, {"action": "type", "text": "一\n二\n"})
    assert chat.sent == [("type", {"text": "一"}), ("hotkey", {"keys": ["shift", "enter"]}), ("type", {"text": "二"})]


def test_a_password_is_never_typed() -> None:
    screen = Screen(window(Control(FIELD, "密码", (0, 0, 100, 20), password=True)))
    assert do(screen, {"action": "type", "target": "密码", "text": "x"}).seen == "failed" and screen.sent == []


def test_a_menu_is_opened_level_by_level() -> None:
    def opens(cmd: ActionCommand, now: Reading) -> Reading:
        return window(button("文件"), button("另存为...", 300, kind="菜单项")) if cmd.args["x"] < 100 else window(button("保存"))
    screen = Screen(window(button("文件")), opens)
    assert do(screen, {"action": "menu", "target": "文件 > 另存为"}).seen == "changed" and [a["x"] for _, a in screen.sent] == [20, 320]


def test_a_slider_is_set_to_its_value() -> None:
    screen = Screen(window(Control(SLIDER, "音量", (0, 0, 100, 10), span=(20, 0, 100))))
    outcome = do(screen, {"action": "slide", "target": "音量", "value": 60})
    assert outcome.seen == "changed" and "60" in outcome.detail and screen.sent == []


def test_the_button_never_stays_down() -> None:
    async def go() -> list[str]:
        screen = Screen(window(button("图标")))
        held = asyncio.Event()

        async def sleep(_s: float) -> None:
            held.set()
            await asyncio.sleep(30)
        h = Hands(screen, screen.execute, lambda: None, lambda: SCREEN, window_at=lambda x, y: 7, is_ours=lambda w: False, sleep=sleep, clock=lambda: 0.0)
        task = asyncio.create_task(h.do(read_step({"action": "long_press", "target": "图标"}, SCREEN), screen.now))
        await held.wait()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return [v for v, _ in screen.sent]
    assert asyncio.run(go()) == ["mouse_down", "mouse_up"]


# ------------------------------------------------------------------ the operator
class Desk:
    def __init__(self, screen: Screen, think: Any = None, command: Any = None) -> None:
        self.screen, self.log, self.shown, self.closed = screen, [], [], []

        async def doing(what: str, text: str) -> None:
            self.shown.append((what, text))

        async def opened(goal: str) -> None:
            self.goal = goal

        async def closed(outcome: str, summary: str) -> None:
            self.closed.append((outcome, summary))
        self.operator = LiveOperator(hands(screen), think=think, command=command, doing=doing, log=lambda kind, **d: self.log.append((kind, d)), opened=opened, closed=closed)

    async def act(self, *steps: dict[str, Any]) -> list[dict[str, Any]]:
        return await self.operator.answer([Call("desktop_act", s) for s in steps])

    async def finish(self, status: str = "completed", summary: str = "好了") -> dict[str, Any]:
        return (await self.operator.answer([Call("finish_task", {"status": status, "summary": summary})]))[0]


def run(work: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(work)


def counting() -> Screen:
    """Every click brings another text."""
    seen = {"n": 0}

    def does(cmd: ActionCommand, now: Reading) -> Reading:
        seen["n"] += 1
        return window(*(c for c in now.controls if c.kind != TEXT), Control(TEXT, f"第{seen['n']}次", (500, 0, 540, 20)))
    return Screen(window(button("加"), button("发送", 100), button("减", 200)), does)


def test_the_calls_of_one_message_stop_where_one_comes_to_nothing() -> None:
    async def go() -> None:
        desk = Desk(counting())
        desk.operator.heard("点几下")
        good = await desk.act({"action": "click", "target": "加"}, {"action": "click", "target": "减"})
        assert [a["observation"] for a in good] == ["changed", "changed"] and desk.goal == "点几下" and "+ [文本] 第2次" in good[1]["text"]
        bad = await desk.act({"action": "click", "target": "没有的"}, {"action": "click", "target": "加"})
        assert [a["status"] for a in bad] == ["failed", "skipped"] and len(desk.screen.sent) == 2
    run(go())


def test_another_window_ends_the_row() -> None:
    async def go() -> None:
        desk = Desk(Screen(window(button("打开")), lambda cmd, now: window(button("打开"), number=8)))
        await desk.act({"action": "inspect"})
        assert [a["status"] for a in await desk.act({"action": "click", "target": "打开"}, {"action": "click", "target": "打开"})] == ["ok", "skipped"]
    run(go())


def test_the_same_step_without_effect_is_refused_in_the_end() -> None:
    async def go() -> None:
        desk = Desk(Screen(window(button("提交"))))
        for _ in range(FAILS_MOST):
            assert (await desk.act({"action": "click", "target": "提交"}))[0]["observation"] == "unchanged"
        assert (await desk.act({"action": "click", "target": "提交"}))[0]["status"] == "refused" and len(desk.screen.sent) == FAILS_MOST
    run(go())


def test_sending_waits_for_the_users_word_and_only_once() -> None:
    async def go() -> None:
        desk = Desk(counting())
        send = {"action": "click", "target": "发送"}
        desk.operator.heard("写好发给他")
        assert (await desk.act(send))[0]["status"] == "ask" and desk.operator.asking and desk.screen.sent == []
        desk.operator.heard("不要")
        assert (await desk.act(send))[0]["status"] == "ask" and desk.screen.sent == []
        desk.operator.heard("好，发吧")
        assert (await desk.act(send))[0]["status"] == "ok" and len(desk.screen.sent) == 1
        assert (await desk.act(send))[0]["status"] == "ask" and len(desk.screen.sent) == 1
    run(go())


def test_a_place_in_the_picture_is_no_way_around_the_question() -> None:
    async def go() -> None:
        desk = Desk(counting())
        assert (await desk.act({"action": "click", "x": 60, "y": 120}))[0]["status"] == "ask"  # there the button 发送 lies
        assert (await desk.act({"action": "click", "target": "发送按钮", "x": 900, "y": 900}))[0]["status"] == "ask" and desk.screen.sent == []
    run(go())


def test_after_a_stop_nothing_is_done_until_the_user_speaks() -> None:
    async def go() -> None:
        desk = Desk(counting())
        desk.operator.lock("停")
        assert (await desk.act({"action": "click", "target": "加"}))[0] == {"status": "cancelled", "detail": "停"} and desk.screen.sent == []
        desk.operator.heard("继续")
        assert (await desk.act({"action": "click", "target": "加"}))[0]["status"] == "ok"
    run(go())


def test_go_on_means_what_was_asked_before() -> None:
    async def go() -> None:
        desk = Desk(counting())
        desk.operator.heard("整理桌面")
        await desk.act({"action": "click", "target": "加"})
        await desk.operator.end("stopped")
        desk.operator.heard("继")
        desk.operator.heard("继续", new=False)
        assert desk.operator.goal == "整理桌面\n继续"
    run(go())


def test_a_task_is_not_completed_with_a_step_that_failed() -> None:
    async def go() -> None:
        desk = Desk(Screen(window(button("提交"))))
        await desk.act({"action": "click", "target": "提交"})
        assert (await desk.finish())["status"] == "refused" and desk.operator.busy
        assert (await desk.finish("failed", "点了没反应"))["status"] == "ok" and desk.closed == [("failed", "点了没反应")] and not desk.operator.busy
    run(go())


def test_the_adviser_gets_the_window_and_its_silence_does_not_stop_the_work() -> None:
    asked: list[Question] = []

    async def think(q: Question) -> str:
        asked.append(q)
        if len(asked) > 1:
            raise RuntimeError("no answer")
        return "点 加"

    async def go() -> None:
        desk = Desk(counting(), think=think)
        desk.operator.heard("玩一局")
        first, second = [await desk.operator.answer([Call("think", {"question": "出什么"})]) for _ in range(2)]
        assert first[0]["advice"] == "点 加" and asked[0].goal == "玩一局" and "[按钮] 加" in asked[0].text and second[0]["status"] == "unavailable"
    run(go())


def test_a_command_that_deletes_waits_too() -> None:
    ran: list[str] = []

    async def command(line: str) -> tuple[bool, str]:
        ran.append(line)
        return True, "done"

    async def go() -> None:
        desk = Desk(counting(), command=command)
        delete = [Call("run_command", {"command": "del a.txt"})]
        assert (await desk.operator.answer([Call("run_command", {"command": "dir"})]))[0] == {"status": "ok", "output": "done"}
        assert (await desk.operator.answer(delete))[0]["status"] == "ask"
        desk.operator.heard("可以删")
        assert (await desk.operator.answer(delete))[0]["status"] == "ok" and ran == ["dir", "del a.txt"]
    run(go())


# ------------------------------------------------------------------ the user takes over
def test_only_what_the_user_presses_counts() -> None:
    down, wheel, moved = (b"\0\0\0\0" + n.to_bytes(2, "little") + b"\0" * 18 for n in (0x1, 0x400, 0))
    assert touched(0, 5, down) == "mouse" and touched(0, 5, wheel) == "wheel" and touched(0, 5, moved) == "" and touched(0, None, down) == "" and touched(0, 0, down) == ""

    def key(code: int, flags: int = 0) -> bytes:
        return b"\0\0" + flags.to_bytes(2, "little") + b"\0\0" + code.to_bytes(2, "little") + b"\0" * 8
    assert touched(1, 5, key(0x41)) == "key" and touched(1, 5, key(0x41, 1)) == "" and touched(1, 5, key(0x11)) == ""


def test_the_tools_fit_what_the_hands_know() -> None:
    names = [t["name"] for t in tools(commands=True, thinks=True)]
    assert names == ["desktop_act", "finish_task", "think", "run_command"] and [t["name"] for t in tools(commands=False, thinks=False)] == names[:2]
    assert all(word in OPERATOR for word in ("ask", "nth", "finish_task", "think", "run_command")) and DOCUMENT
