"""What makes the model that operates by itself quicker: keys without waiting, places that are remembered, no check after keys alone."""
from __future__ import annotations

import asyncio
import io
import json
import time
from typing import Any

import pytest
from PIL import Image, ImageDraw

from qura import operator_bridge as ob
from qura.live_operator import Call, LiveOperator
from qura.operator_aim import Spot, Wanted
from qura.operator_hands import STILL_S, Hands
from qura.operator_places import Places
from qura.screen_text import Reading
from skydive_agent.config import LLMConfig
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

SCREEN = (1920, 1080)
GAME = Reading(window=7, app="dota2.exe", title="Dota 2", windows=frozenset({7}))


def screen(label: str = "", at: tuple[int, int] = (960, 540), *, bright: int = 40, ground: int = 20, ts: float | None = None) -> ScreenFrame:
    """A picture with one button; `bright` is its colour, as when the mouse is on it."""
    image = Image.new("RGB", SCREEN, (ground,) * 3)
    if label:
        draw = ImageDraw.Draw(image)
        draw.rectangle((at[0] - 60, at[1] - 16, at[0] + 60, at[1] + 16), fill=(bright,) * 3)
        draw.text((at[0] - 40, at[1] - 13), label, fill=(230, 230, 230), font_size=22)
    data = io.BytesIO()
    image.save(data, "JPEG", quality=80)
    return ScreenFrame(jpeg_bytes=data.getvalue(), width=SCREEN[0], height=SCREEN[1], **({} if ts is None else {"ts": ts}))


class Game:
    """A window without text. A new picture comes every `every` seconds, and each key changes it."""

    def __init__(self, every: float = 0.05) -> None:
        self.reading, self.sent, self.frame, self.every, self.after_key = GAME, [], screen("0"), every, None

    async def read(self) -> Reading:
        return self.reading

    def close(self) -> None: ...

    async def execute(self, cmd: ActionCommand, _frame: ScreenFrame | None) -> ActionResult:
        self.sent.append((time.perf_counter(), cmd.verb, cmd.args))
        if self.after_key is not None:
            self.reading = self.after_key
        return ActionResult(command=cmd)

    async def film(self) -> None:
        while True:
            await asyncio.sleep(self.every)
            self.frame = screen(str(len(self.sent)), ground=20 + 40 * (len(self.sent) % 5))

    def hands(self) -> Hands:
        return Hands(self, self.execute, lambda: self.frame, lambda: SCREEN, window_at=lambda x, y: 7, is_ours=lambda w: False)  # type: ignore[arg-type]


async def nothing(*_: Any, **__: Any) -> None: ...


def key_call(name: str) -> Call:
    return Call("desktop_act", {"action": "press", "keys": name})


def operator(game: Game, **more: Any) -> LiveOperator:
    made = LiveOperator(game.hands(), think=None, command=None, doing=nothing, log=lambda kind, **d: None, opened=nothing, closed=nothing, **more)
    made.heard("切技能")
    return made


def test_keys_of_one_message_follow_at_once_and_the_last_is_watched() -> None:
    async def go() -> None:
        game = Game()
        film = asyncio.create_task(game.film())
        answers = await operator(game).answer([key_call(k) for k in "qwer"])
        film.cancel()
        times = [t for t, *_ in game.sent]
        assert len(times) == 4 and times[-1] - times[0] < 1.2 < 3 * STILL_S
        assert [a["observation"] for a in answers] == ["visual"] * 4 and "接着" in answers[0]["detail"] and "接着" not in answers[3]["detail"]
    asyncio.run(go())


def test_a_key_that_brings_another_window_ends_the_row() -> None:
    async def go() -> None:
        game = Game()
        game.after_key = Reading(window=8, app="b.exe", title="b", windows=frozenset({8}))
        op = operator(game)
        op.hands.last = GAME
        answers = await op.answer([key_call("a"), key_call("b")])
        assert [a["status"] for a in answers] == ["ok", "skipped"] and len(game.sent) == 1
    asyncio.run(go())


def test_a_key_without_effect_is_still_noticed() -> None:
    async def go() -> None:
        game = Game()  # no film: the picture stays as it is
        assert (await operator(game).answer([key_call("q")]))[0]["observation"] == "unchanged"
    asyncio.run(go())


def test_keys_alone_are_not_checked_and_a_click_by_looks_is() -> None:
    async def go() -> None:
        checked: list[str] = []

        async def check(goal: str, _recent: tuple[str, ...]) -> tuple[bool, str]:
            checked.append(goal)
            return True, ""

        async def seek(_wanted: Wanted, _reading: Reading) -> Spot:
            return Spot(True, 500, 500, "按钮")
        game = Game()
        film = asyncio.create_task(game.film())
        op = operator(game, seek=seek, check=check)
        done = Call("finish_task", {"status": "completed", "summary": "好了"})
        assert (await op.answer([key_call("q"), done]))[1]["status"] == "ok" and not checked
        op.heard("点按钮")
        await op.answer([Call("desktop_act", {"action": "click", "target": "按钮"}), done])
        film.cancel()
        assert checked == ["点按钮"]
    asyncio.run(go())


def test_a_button_that_is_still_there_is_known_again() -> None:
    places, spot = Places(), Spot(True, 500, 500, "升至满级")
    places.remember(7, "升至满级", screen("LEVEL"), spot)
    assert places.recall(7, "升至满级 ", screen("LEVEL", bright=60)) == spot  # the mouse is on it
    assert places.recall(7, "升至满级", screen("BUY IT")) is None and places.recall(7, "升至满级", screen("LEVEL", (400, 300))) is None
    assert places.recall(7, "升至满级", screen()) is None and places.recall(8, "升至满级", screen("LEVEL")) is None and places.recall(7, "升级", screen("LEVEL")) is None


@pytest.mark.parametrize("what", ["第二行第四个英雄头像", "这个按钮", "商店按钮（从左到右、从上到下的第 2 个）"])
def test_what_means_something_else_each_time_is_not_remembered(what: str) -> None:
    places = Places()
    places.remember(7, what, screen("LEVEL"), Spot(True, 500, 500, "x"))
    assert places.recall(7, what, screen("LEVEL")) is None


# ------------------------------------------------------------------ the bridge
class Line:
    def __init__(self, **given: Any) -> None:
        self.given, self.sent, self.up, self.number, self.leaving = given, [], True, 1, False

    async def send(self, message: dict[str, Any]) -> bool:
        self.sent.append(message)
        return True

    async def close(self) -> None: ...

    def answers(self) -> int:
        return sum("toolResponse" in m for m in self.sent)


class Takeover:
    def __init__(self, _told: Any) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


class Adviser:
    def __init__(self) -> None:
        self.asked = 0

    async def ask(self, *_: Any, **__: Any) -> str:
        self.asked += 1
        return json.dumps({"what": "按钮", "found": True, "x": 500, "y": 500, "risk": False})

    async def aclose(self) -> None: ...


async def through_the_bridge(game: Game, adviser: Adviser, steps: list[dict[str, Any]]) -> Line:
    """Each call in a message of its own, all at once, as the live model sends them."""
    cfg = LLMConfig(dialect=ob.DIALECT, base_url="https://example.test", model="live", thinker="flash", api_key_value="k")
    shell = ob.Shell(llm=lambda: cfg, prices=dict, frame=lambda: game.frame, screen=lambda: SCREEN, execute=game.execute, command=None, emit=nothing, label=nothing, open_task=nothing,
                     close_task=nothing, listening=lambda: True, to_16k=lambda pcm: pcm, log=lambda kind, **d: None)
    bridge = ob.OperatorBridge(shell, reader=game, takeover=Takeover, line=Line, adviser=adviser, hands=game.hands())
    film = asyncio.create_task(game.film())
    try:
        for i, args in enumerate(steps):
            await bridge.line.given["take"]({"toolCall": {"functionCalls": [{"id": str(i), "name": "desktop_act", "args": args}]}})
        for _ in range(600):
            if bridge.line.answers() == len(steps):
                break
            await asyncio.sleep(0.01)
        return bridge.line
    finally:
        film.cancel()
        await bridge.aclose()


def test_keys_in_messages_of_their_own_follow_at_once_too() -> None:
    async def go() -> None:
        game = Game()
        line = await through_the_bridge(game, Adviser(), [{"action": "press", "keys": k} for k in "qwer"])
        times = [t for t, *_ in game.sent]
        assert line.answers() == 4 and times[-1] - times[0] < 1.2
        assert sum("video" in m.get("realtimeInput", {}) for m in line.sent) == 1  # one picture, after the last key
    asyncio.run(go())


def test_the_same_button_is_looked_for_once() -> None:
    async def go() -> None:
        game, adviser = Game(every=30), Adviser()
        game.frame = screen("LEVEL")
        await through_the_bridge(game, adviser, [{"action": "click", "target": "升级"}] * 2)
        assert adviser.asked == 1 and [(v, a["x"], a["y"]) for _, v, a in game.sent] == [("click", 960, 540)] * 2
    asyncio.run(go())
