"""The model that operates by itself together with the small local one that finds words: without a model, a screen or a mouse."""
from __future__ import annotations

import asyncio
import io
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from PIL import Image
from qura import operator_bridge as ob
from qura.operator_aim import Wanted
from qura.operator_hands import Hands
from qura.operator_steps import BadStep
from qura.operator_words import operator, tools
from qura.screen_text import Control, Reading
from skydive_agent.agent.pointing import Pointing
from skydive_agent.config import LLMConfig
from skydive_agent.llm.pointer import NoPlace
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

HERE = "http://127.0.0.1:9"
SCREEN = (1920, 1080)


def picture(shade: int = 30, *, button: tuple[int, int] = (470, 30), seq: int = 1, ts: float | None = None) -> ScreenFrame:
    data, (x, y) = io.BytesIO(), button
    image = Image.new("RGB", SCREEN, (shade,) * 3)
    image.paste((230, 230, 230), (x - 30, y - 10, x + 30, y + 10))
    image.save(data, "JPEG")
    return ScreenFrame(jpeg_bytes=data.getvalue(), width=SCREEN[0], height=SCREEN[1], seq=seq, **({} if ts is None else {"ts": ts}))


class Small:
    """Stands for the small model: `at` where it finds words, `text` what stands at a place."""

    def __init__(self, at: dict[str, tuple[int, int]], text: dict[tuple[int, int], str] | None = None) -> None:
        self.at, self.text, self.ahead, self.asked, self.read = at, text or {}, [], [], []

    def read_ahead(self, frame: ScreenFrame) -> None:
        self.ahead.append(frame)

    async def where(self, words: str, frame: ScreenFrame) -> tuple[int, int]:
        self.asked.append((words, frame))
        if words not in self.at:
            raise NoPlace("no answer")
        return self.at[words]

    async def read_at(self, frame: ScreenFrame, place: tuple[int, int], words: str) -> str:
        self.read.append(place)
        return self.text.get(place, "")

    async def aclose(self) -> None: ...


GAME = Reading(window=7, app="dota2.exe", title="Dota 2", windows=frozenset({7}))


class Game:
    def __init__(self) -> None:
        self.reading, self.sent, self.frame = GAME, [], picture()

    async def read(self) -> Reading:
        return self.reading

    def close(self) -> None: ...

    async def execute(self, cmd: ActionCommand, _frame: ScreenFrame | None) -> ActionResult:
        self.sent.append((cmd.verb, cmd.args))
        self.frame = picture(30 + 60 * len(self.sent))
        return ActionResult(command=cmd)


class Quiet:
    def __init__(self, *_: Any, **given: Any) -> None:
        self.given, self.sent, self.up, self.number, self.leaving = given, [], True, 1, False

    def start(self) -> None: ...
    def stop(self) -> None: ...

    async def send(self, message: dict[str, Any]) -> bool:
        self.sent.append(message)
        return True

    async def close(self) -> None: ...


class Looks:
    """The second model in the cloud."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def ask(self, _system: str, question: str, _frame: Any, **_: Any) -> str:
        self.asked.append(question)
        return json.dumps({"what": "祈求者", "found": True, "x": 100, "y": 100, "risk": False})

    async def aclose(self) -> None: ...


def with_a_bridge(small: Small, looks: Looks | None, work: Callable[[ob.OperatorBridge, Game], Awaitable[None]]) -> list[tuple[str, dict[str, Any]]]:
    log: list[tuple[str, dict[str, Any]]] = []

    async def nothing(*_: Any, **__: Any) -> None: ...

    async def go() -> None:
        game = Game()
        cfg = LLMConfig(dialect=ob.DIALECT, base_url="https://example.test", model="live", thinker="flash" if looks else "", pointer=HERE, api_key_value="k")
        shell = ob.Shell(llm=lambda: cfg, prices=dict, frame=lambda: game.frame, screen=lambda: SCREEN, execute=game.execute, command=None, emit=nothing, label=nothing, open_task=nothing,
                         close_task=nothing, listening=lambda: True, to_16k=lambda pcm: pcm, log=lambda kind, **d: log.append((kind, d)))
        hands = Hands(game, game.execute, lambda: game.frame, lambda: SCREEN, window_at=lambda x, y: 7, is_ours=lambda w: False)  # type: ignore[arg-type]
        bridge = ob.OperatorBridge(shell, reader=game, takeover=Quiet, line=Quiet, adviser=looks, hands=hands)
        bridge._pointing = Pointing(lambda: HERE, shell.log, lambda _a: small)  # type: ignore[arg-type,return-value]
        try:
            await work(bridge, game)
        finally:
            await bridge.aclose()
    asyncio.run(go())
    return log


def test_words_are_found_by_the_small_model_and_faces_by_the_large_one() -> None:
    small, looks = Small({"英雄": (470, 30)}, {(470, 30): "英雄"}), Looks()

    async def work(bridge: ob.OperatorBridge, _game: Game) -> None:
        by_words = await bridge._find(Wanted("英雄标签", "英雄"), GAME)
        assert by_words.read and not looks.asked and abs(by_words.x - 245) <= 1
        assert not (await bridge._find(Wanted("祈求者的头像"), GAME)).read and len(looks.asked) == 1
        assert (await bridge._find(Wanted("祈求者", "祈求者"), GAME)).x == 100 and len(looks.asked) == 2  # a name that stands nowhere: the large one has a look
    log = with_a_bridge(small, looks, work)
    assert [d["by"] for k, d in log if k == "operator.find"] == ["words", "looks", "looks"]


def test_without_the_large_one_what_has_no_words_is_clicked_where_the_live_model_saw_it() -> None:
    small = Small({"英雄": (470, 30), "商店": (900, 30)}, {(470, 30): "英雄"})

    async def work(bridge: ob.OperatorBridge, _game: Game) -> None:
        assert bridge.adviser is None and (await bridge._find(Wanted("祈求者的头像", at=(547, 560)), GAME)).x == 547
        assert (await bridge._find(Wanted("商店按钮", "商店", (400, 400)), GAME)).x == 400  # what the small one points at says something else
        for wanted in (Wanted("祈求者的头像"), Wanted("商店标签", "商店")):
            with pytest.raises(BadStep, match="要写 x、y"):
                await bridge._find(wanted, GAME)
    with_a_bridge(small, None, work)


def test_a_place_found_in_an_older_picture_must_look_the_same_now() -> None:
    small = Small({"英雄": (470, 30)}, {(470, 30): "英雄"})

    async def work(bridge: ob.OperatorBridge, game: Game) -> None:
        old = picture(button=(470, 500), ts=time.time())  # by now the button stands elsewhere
        bridge._pointing.look(old)
        await bridge._find(Wanted("英雄标签", "英雄"), GAME)
        assert [f.jpeg_bytes for _, f in small.asked] == [old.jpeg_bytes, game.frame.jpeg_bytes]
        bridge._places._known.clear()
        bridge._pointing.look(picture(seq=5, ts=time.time() - 60))  # too old
        await bridge._find(Wanted("英雄标签", "英雄"), GAME)
        assert small.asked[-1][1] is game.frame and len(small.asked) == 3
    with_a_bridge(small, None, work)


def test_a_whole_step_of_the_live_model_by_words_and_what_sends_is_asked_first() -> None:
    small = Small({"开始": (470, 30), "发送": (470, 30)}, {(470, 30): "开始"})

    async def work(bridge: ob.OperatorBridge, game: Game) -> None:
        async def call(**step: Any) -> dict[str, Any]:
            count = sum("toolResponse" in m for m in bridge.line.sent)
            await bridge.line.given["take"]({"toolCall": {"functionCalls": [{"id": "1", "name": "desktop_act", "args": step}]}})
            for _ in range(400):
                replies = [m for m in bridge.line.sent if "toolResponse" in m]
                if len(replies) > count and bridge._row is None:
                    return replies[-1]["toolResponse"]["functionResponses"][0]["response"]
                await asyncio.sleep(0.01)
            raise AssertionError("no answer")
        bridge.operator.heard("开始吧")
        answer = await call(action="click", target="大按钮", words="开始", x=300, y=300)
        assert answer["status"] == "ok" and "开始" in answer["detail"] and game.sent[0][0] == "click" and abs(game.sent[0][1]["x"] - 470) <= 2
        assert not bridge.operator.task.looked and small.ahead  # read there, so it need not be checked; and the next picture was read ahead
        small.text[(470, 30)] = "发送"
        assert (await call(action="click", target="右边的按钮", words="发送"))["status"] == "ask" and len(game.sent) == 1
    with_a_bridge(small, None, work)


def test_words_and_a_place_say_enough() -> None:
    """The live model leaves the target out when it has given the words; it was sent back for that, two or three times (2026-12-25)."""
    small = Small({"Actions": (440, 147), "Delete": (440, 147)}, {(440, 147): "Actions"})

    async def work(bridge: ob.OperatorBridge, game: Game) -> None:
        bridge.operator.heard("open the actions")
        first = await bridge.operator.answer([ob.Call("desktop_act", {"action": "click", "words": "Actions", "x": 500, "y": 300})])
        assert first[0]["status"] == "ok" and abs(game.sent[0][1]["x"] - 440) <= 2
        assert (await bridge.operator.answer([ob.Call("desktop_act", {"action": "click", "words": "Delete", "x": 230, "y": 136})]))[0]["status"] == "ask" and len(game.sent) == 1
        nothing_said = await bridge.operator.answer([ob.Call("desktop_act", {"action": "click", "x": 500, "y": 300})])
        assert "只给位置不准" in nothing_said[0]["detail"] and len(game.sent) == 1
    with_a_bridge(small, None, work)


def test_words_that_are_a_name_in_the_window_need_no_picture() -> None:
    small = Small({})

    async def work(bridge: ob.OperatorBridge, game: Game) -> None:
        game.reading = Reading(window=7, controls=(Control("按钮", "保存", (100, 100, 140, 120)),), windows=frozenset({7}))
        bridge.operator.heard("保存")
        await bridge.operator.answer([ob.Call("desktop_act", {"action": "click", "target": "蓝色的大按钮", "words": "保存"})])
        assert game.sent == [("click", {"x": 120, "y": 110})] and not small.asked
    with_a_bridge(small, None, work)


def test_the_live_model_is_told_of_words_only_when_they_are_looked_for() -> None:
    def given(**how: bool) -> set[str]:
        return set(tools(commands=False, thinks=False, **how)[0]["parameters"]["properties"])
    assert "words" in given(words=True) and "x" in given(words=True) and "words" in given(finds=True, words=True) and "x" not in given(finds=True, words=True) and "words" not in given(finds=True)
    texts = {operator(finds=f, words=w) for f in (True, False) for w in (True, False)}
    assert len(texts) == 4 and all("{" not in t for t in texts) and "words" not in operator(finds=True) and "words" not in operator(finds=False)
