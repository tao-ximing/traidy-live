"""What has no name is looked for in the picture by a second model, which also tells whether the work is done: without a model or a screen."""
from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from PIL import Image

from qura import operator_bridge as ob
from qura.adviser import Adviser as Asking
from qura.adviser import NoAdvice, request
from qura.live_operator import CHECKS_MOST, FAILS_MOST, Call, LiveOperator
from qura.operator_aim import SPOT_FORM, Spot, Wanted, check_of, spot_of
from qura.operator_hands import Hands
from qura.operator_words import OPERATOR, operator, tools
from qura.screen_text import Control, Reading
from skydive_agent.config import LLMConfig
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

SCREEN = (1000, 500)
GAME = Reading(window=7, app="dota2.exe", title="Dota 2", windows=frozenset({7}))


def picture(shade: int = 0) -> ScreenFrame:
    data = io.BytesIO()
    Image.new("RGB", SCREEN, (shade, shade, shade)).save(data, "JPEG")
    return ScreenFrame(jpeg_bytes=data.getvalue(), width=SCREEN[0], height=SCREEN[1])


class Game:
    """A window without text: every click changes its picture only."""

    def __init__(self, reading: Reading = GAME) -> None:
        self.reading, self.sent, self.frame, self.time = reading, [], picture(), 0.0

    async def read(self) -> Reading:
        return self.reading

    async def value_of(self, control: Control) -> None:
        return None

    async def has_selection(self, control: Control) -> bool:
        return False

    async def slide(self, control: Control, value: float) -> None:
        return None

    def close(self) -> None: ...

    async def execute(self, cmd: ActionCommand, frame: ScreenFrame | None) -> ActionResult:
        self.sent.append((cmd.verb, dict(cmd.args)))
        self.frame = picture(60 * len(self.sent) % 250)
        return ActionResult(command=cmd)

    async def sleep(self, seconds: float) -> None:
        self.time += seconds
        await asyncio.sleep(0)

    def hands(self) -> Hands:
        return Hands(self, self.execute, lambda: self.frame, lambda: SCREEN, window_at=lambda x, y: 7, is_ours=lambda w: False, sleep=self.sleep, clock=lambda: self.time)


class Desk:
    def __init__(self, game: Game, spots: dict[str, Spot] | None = None, verdicts: list[Any] | None = None, while_looking: Callable[[], None] = lambda: None) -> None:
        self.game, self.sought, self.checked, self.closed = game, [], [], []

        async def seek(wanted: Wanted, reading: Reading) -> Spot:
            self.sought.append(wanted.what)
            while_looking()
            return (spots or {}).get(wanted.what, Spot(False, 0, 0, "一张地图"))

        async def check(goal: str, recent: tuple[str, ...]) -> tuple[bool, str]:
            self.checked.append((goal, recent))
            verdict = (verdicts or [(True, "")]).pop(0)
            if isinstance(verdict, Exception):
                raise verdict
            return verdict

        async def nothing(*_: Any) -> None: ...

        async def closed(outcome: str, summary: str) -> None:
            self.closed.append(outcome)
        self.operator = LiveOperator(game.hands(), think=None, command=None, doing=nothing, log=lambda kind, **d: None, opened=nothing, closed=closed, seek=seek, check=check)
        self.operator.heard("打开祈求者")

    async def act(self, **step: Any) -> dict[str, Any]:
        return (await self.operator.answer([Call("desktop_act", step)]))[0]

    async def finish(self) -> dict[str, Any]:
        return (await self.operator.answer([Call("finish_task", {"status": "completed", "summary": "好了"})]))[0]


def test_what_has_no_name_is_clicked_where_it_was_found() -> None:
    async def go() -> None:
        desk = Desk(Game(), {"祈求者头像": Spot(True, 500, 200, "祈求者")})
        answer = await desk.act(action="click", target="祈求者头像", x=10, y=10)  # the live model's own idea of the place counts for nothing
        assert desk.game.sent == [("click", {"x": 500, "y": 100})] and answer["observation"] == "visual" and "祈求者" in answer["detail"]
        assert desk.operator.hands.landed == (500, 100)
    asyncio.run(go())


def test_what_has_a_name_or_one_like_it_is_not_looked_for() -> None:
    async def go() -> None:
        desk = Desk(Game(Reading(window=7, controls=(Control("按钮", "全部展开", (0, 0, 40, 40)), Control("按钮", "加", (100, 0, 140, 40))), windows=frozenset({7}))))
        await desk.act(action="click", target="加")
        assert desk.game.sent == [("click", {"x": 120, "y": 20})]
        assert "全部展开" in (await desk.act(action="click", target="展开"))["detail"] and not desk.sought
    asyncio.run(go())


def test_what_is_not_there_is_not_clicked() -> None:
    async def go() -> None:
        desk = Desk(Game())
        for _ in range(FAILS_MOST):
            answer = await desk.act(action="click", target="出牌")
            assert answer["status"] == "failed" and "一张地图" in answer["detail"]
        assert (await desk.act(action="click", target="出牌"))["status"] == "refused" and len(desk.sought) == FAILS_MOST and not desk.game.sent
    asyncio.run(go())


def test_a_place_alone_is_not_enough() -> None:
    async def go() -> None:
        desk = Desk(Game())
        assert "target" in (await desk.act(action="click", x=500, y=500))["detail"] and not desk.game.sent
    asyncio.run(go())


def test_what_costs_money_waits_for_the_user() -> None:
    async def go() -> None:
        desk = Desk(Game(), {"绿色按钮": Spot(True, 500, 500, "充值 328 元", risk=True)})
        answer = await desk.act(action="click", target="绿色按钮")
        assert answer["status"] == "ask" and "充值" in answer["detail"] and not desk.game.sent
        desk.operator.heard("可以")
        assert (await desk.act(action="click", target="绿色按钮"))["status"] == "ok" and len(desk.game.sent) == 1
    asyncio.run(go())


def test_nothing_is_clicked_when_another_window_came_meanwhile() -> None:
    async def go() -> None:
        game = Game()

        def other() -> None:
            game.reading = Reading(window=8, app="b.exe", title="b", windows=frozenset({8}))
        desk = Desk(game, {"祈求者": Spot(True, 500, 500, "祈求者")}, while_looking=other)
        assert (await desk.act(action="click", target="祈求者"))["status"] == "failed" and not game.sent
    asyncio.run(go())


def test_both_ends_of_a_drag_are_found_and_a_private_window_is_left_alone() -> None:
    async def go() -> None:
        desk = Desk(Game(), {"卷轴": Spot(True, 100, 100, "卷轴"), "背包": Spot(True, 900, 900, "背包")})
        await desk.act(action="drag", target="卷轴", destination="背包")
        assert desk.game.sent == [("drag", {"x1": 100, "y1": 50, "x2": 899, "y2": 449})]
        private = Desk(Game(Reading(window=7, private=True)))
        assert (await private.act(action="click", target="头像"))["status"] == "failed" and not private.sought and not private.game.sent
    asyncio.run(go())


def test_done_is_held_against_the_picture() -> None:
    async def go() -> None:
        desk = Desk(Game(), {"祈求者": Spot(True, 500, 500, "祈求者")}, [(False, "打开的是巨魔战将")])
        await desk.act(action="click", target="祈求者")
        answer = await desk.finish()
        assert answer["status"] == "refused" and "巨魔战将" in answer["detail"] and desk.operator.busy and desk.checked[0][0] == "打开祈求者"
        assert (await desk.finish())["status"] == "ok" and desk.closed == ["completed"]
    asyncio.run(go())


@pytest.mark.parametrize("verdicts", [[NoAdvice("HTTP 503")], [(False, "没有")] * CHECKS_MOST])
def test_the_check_does_not_hold_the_work_up_for_ever(verdicts: list[Any]) -> None:
    async def go() -> None:
        desk = Desk(Game(), {"祈求者": Spot(True, 500, 500, "祈求者")}, list(verdicts))
        await desk.act(action="click", target="祈求者")
        for _ in range(CHECKS_MOST + 1):
            if (await desk.finish())["status"] == "ok":
                break
        assert desk.closed == ["completed"]
    asyncio.run(go())


def test_when_the_account_pays_no_more_nothing_is_tried_again() -> None:
    asked: list[int] = []

    def refuse(_request: httpx.Request) -> httpx.Response:
        asked.append(1)
        return httpx.Response(429, json={"error": {"message": "Your project is temporarily rate-limited to prevent exceeding its monthly spending cap."}})

    async def go() -> None:
        adviser = Asking(base_url="https://example.test", model="flash", key=lambda: "k", log=lambda _r: None, http=httpx.AsyncClient(transport=httpx.MockTransport(refuse)))
        with pytest.raises(NoAdvice, match="spending cap") as no:
            await adviser.ask("s", "q", None)
        assert no.value.spent and len(asked) == 1
        await adviser.aclose()
    asyncio.run(go())


@pytest.mark.parametrize("text", ["[]", "nothing", '{"found": true, "x": 1200, "y": 5}', '{"found": true}'])
def test_an_answer_that_is_no_place_is_none(text: str) -> None:
    with pytest.raises((ValueError, KeyError)):
        spot_of(text)
    with pytest.raises(ValueError):
        check_of(text)


def test_the_live_model_is_asked_for_places_only_when_nobody_else_finds_them() -> None:
    alone, helped = tools(commands=False, thinks=False)[0], tools(commands=False, thinks=True, finds=True)[0]
    assert {"x", "y2"} <= set(alone["parameters"]["properties"]) and not {"x", "y", "x2", "y2"} & set(helped["parameters"]["properties"])
    assert "1000,1000" in operator(finds=False) and "不要报坐标" in operator(finds=True) and "{" not in operator(finds=True) and "{nameless}" in OPERATOR
    assert request("s", "q", None, SPOT_FORM)["generationConfig"]["responseSchema"] == SPOT_FORM and "responseSchema" not in request("s", "q", None)["generationConfig"]


# ------------------------------------------------------------------ the bridge
class Line:
    def __init__(self, **given: Any) -> None:
        self.given, self.sent, self.up, self.number, self.leaving = given, [], True, 1, False

    async def send(self, message: dict[str, Any]) -> bool:
        self.sent.append(message)
        return True

    async def close(self) -> None: ...


class Takeover:
    def __init__(self, _told: Any) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


class Adviser:
    def __init__(self, answer: Any) -> None:
        self.answer, self.asked = answer, []

    async def ask(self, system: str, question: str, frame: ScreenFrame | None, *, call: str = "think", form: Any = None) -> str:
        self.asked.append((call, question, frame))
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.dumps(self.answer)

    async def aclose(self) -> None: ...


@pytest.mark.parametrize(("answer", "clicks"), [({"what": "英雄", "found": True, "x": 500, "y": 200, "risk": False}, 1), (NoAdvice("HTTP 503"), 0), (NoAdvice("spending cap", spent=True), 0), ({"found": True, "x": "?"}, 0)])
def test_the_picture_with_the_cross_goes_before_the_answer_and_is_kept(answer: Any, clicks: int) -> None:
    async def go() -> None:
        game, kept, adviser = Game(), [], Adviser(answer)
        cfg = LLMConfig(dialect=ob.DIALECT, base_url="https://example.test", model="live", thinker="flash", api_key_value="k")

        told: list[str] = []

        async def nothing(*_: Any, **__: Any) -> None: ...

        async def emit(kind: str, **data: Any) -> None:
            told.append(f"{kind} {data.get('message', '')}")
        shell = ob.Shell(llm=lambda: cfg, prices=dict, frame=lambda: game.frame, screen=lambda: SCREEN, execute=game.execute, command=None, emit=emit, label=nothing, open_task=nothing,
                         close_task=nothing, listening=lambda: True, to_16k=lambda pcm: pcm, log=lambda kind, **d: None, keep=lambda frame, label: kept.append((label, frame)))
        bridge = ob.OperatorBridge(shell, reader=game, takeover=Takeover, line=Line, adviser=adviser, hands=game.hands())
        try:
            await bridge.line.given["take"]({"toolCall": {"functionCalls": [{"id": "1", "name": "desktop_act", "args": {"action": "click", "target": "英雄标签"}}]}})
            for _ in range(300):
                if any("toolResponse" in m for m in bridge.line.sent):
                    break
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)
        finally:
            await bridge.aclose()
        assert len(game.sent) == clicks and adviser.asked[0][0] == "find" and "英雄标签" in adviser.asked[0][1]
        kinds = ["video" if "video" in m.get("realtimeInput", {}) else "answer" for m in bridge.line.sent]
        assert kinds == ["video", "answer"]
        assert [label for label, _ in kept] == ["found", "clicked"][:2 * clicks]
        if clicks:
            with Image.open(io.BytesIO(kept[1][1].jpeg_bytes)) as shown:
                red, green, _ = shown.convert("RGB").getpixel((500, 100))
            assert red > 180 and green < 110
        else:
            assert bridge.line.sent[-1]["toolResponse"]["functionResponses"][0]["response"]["status"] == "failed"
        assert any("上限" in t for t in told) is (isinstance(answer, NoAdvice) and answer.spent)
    asyncio.run(go())
