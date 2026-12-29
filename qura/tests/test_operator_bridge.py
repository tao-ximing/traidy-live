"""The way between a window and a live model that operates by itself, with a made-up line: no network, no screen, no mouse."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from qura import operator_bridge as ob
from qura.adviser import Adviser, NoAdvice
from qura.gemini_line import Line, address, setup
from qura.operator_hands import Hands
from qura.screen_text import Control, Reading
from skydive_agent.api.brains import read_brains
from skydive_agent.config import LLMConfig
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

GOOGLE = "https://generativelanguage.googleapis.com"


class FakeLine:
    def __init__(self, **given: Any) -> None:
        self.given, self.sent, self.up, self.number, self.leaving = given, [], False, 0, False

    def start(self) -> None:
        self.up, self.number = True, self.number + 1

    async def open(self) -> bool:
        if not self.up:
            self.start()
            await self.given["opened"]()
        return True

    async def send(self, message: dict[str, Any]) -> bool:
        if self.up:
            self.sent.append(message)
        return self.up

    async def renew(self) -> None:
        self.leaving = False

    async def close(self) -> None:
        self.up = False

    def texts(self) -> list[str]:
        return [m["realtimeInput"]["text"] for m in self.sent if "text" in m.get("realtimeInput", {})]

    def replies(self) -> list[dict[str, Any]]:
        return [r for m in self.sent if "toolResponse" in m for r in m["toolResponse"]["functionResponses"]]


class FakeTakeover:
    def __init__(self, told: Callable[[str], None]) -> None:
        self.told = told

    def start(self) -> None: ...
    def stop(self) -> None: ...


class Reader:
    """Every click brings the next text; `slow` keeps the hands busy until it is set."""

    def __init__(self) -> None:
        self.n = 0

    async def read(self) -> Reading:
        rows = [Control("按钮", "加", (0, 0, 40, 40)), Control("按钮", "发送", (100, 0, 140, 40)), Control("文本", f"第{self.n}次", (0, 100, 90, 120))]
        return Reading(window=7, app="a.exe", title="算数", controls=tuple(rows), windows=frozenset({7}))

    async def value_of(self, control: Control) -> None:
        return None

    async def has_selection(self, control: Control) -> bool:
        return False

    async def slide(self, control: Control, value: float) -> None:
        return None

    def close(self) -> None: ...


class Room:
    """A bridge with everything around it made up."""

    def __init__(self, *, slow: bool = False) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.log: list[tuple[str, dict[str, Any]]] = []
        self.tasks: list[Any] = []
        self.done: list[str] = []
        self.reader, self.go, self.started = Reader(), asyncio.Event(), asyncio.Event()
        if not slow:
            self.go.set()
        cfg = LLMConfig(dialect=ob.DIALECT, base_url=GOOGLE, model="gemini-4-live", thinker="", api_key_value="k")
        shell = ob.Shell(
            llm=lambda: cfg, prices=dict, frame=lambda: None, screen=lambda: (1000, 1000), execute=self.execute, command=None, emit=self.emit, label=self.label,
            open_task=self.open_task, close_task=self.close_task, listening=lambda: True, to_16k=lambda pcm: pcm, log=lambda kind, **d: self.log.append((kind, d)))
        hands = Hands(self.reader, self.execute, lambda: None, lambda: (1000, 1000), window_at=lambda x, y: 7, is_ours=lambda w: False)
        self.bridge = ob.OperatorBridge(shell, reader=self.reader, takeover=FakeTakeover, line=FakeLine, hands=hands)
        self.line: FakeLine = self.bridge.line

    async def execute(self, cmd: ActionCommand, frame: ScreenFrame | None) -> ActionResult:
        self.done.append(cmd.verb)
        self.started.set()
        await self.go.wait()
        self.reader.n += 1
        return ActionResult(command=cmd)

    async def emit(self, kind: str, **data: Any) -> None:
        self.events.append((kind, data))

    async def label(self, label: str, detail: str | None = None) -> None:
        self.events.append(("label", {"label": label}))

    async def open_task(self, goal: str) -> None:
        self.tasks.append(("open", goal))

    async def close_task(self, outcome: str, reason: str) -> None:
        self.tasks.append(("close", outcome))

    async def model(self, **message: Any) -> None:
        await self.line.given["take"](message)

    async def calls(self, *calls: dict[str, Any], first: int = 1) -> None:
        await self.model(toolCall={"functionCalls": [{"id": f"c{first + i}", "name": c.pop("name", "desktop_act"), "args": c} for i, c in enumerate(calls)]})

    async def answered(self, count: int) -> list[dict[str, Any]]:
        for _ in range(500):
            if len(self.line.replies()) >= count and self.bridge._row is None:
                break
            await asyncio.sleep(0.01)
        return self.line.replies()

    def said(self) -> list[str]:
        return [d["text"] for k, d in self.events if k == "say"]


def in_a_room(work: Callable[[Room], Awaitable[None]], **given: Any) -> None:
    async def go() -> None:
        room = Room(**given)
        try:
            await work(room)
        finally:
            room.go.set()
            await room.bridge.aclose()
    asyncio.run(go())


ADD = {"action": "click", "target": "加"}


def test_typed_words_go_with_the_text_of_the_window() -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("点一下加")
        assert room.line.texts()[0].startswith("点一下加") and "[按钮] 加" in room.line.texts()[0]
        assert ("live.transcript", {"role": "user", "text": "点一下加", "final": True}) in room.events
    in_a_room(work)


def test_a_task_from_the_first_call_to_its_summary() -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("点两下加")
        await room.calls(dict(ADD), dict(ADD))
        assert [r["response"]["observation"] for r in await room.answered(2)] == ["changed", "changed"]
        await room.calls({"name": "finish_task", "status": "completed", "summary": "点了两下"}, first=3)
        await room.answered(3)
        await room.model(serverContent={"outputTranscription": {"text": "点了两下，完成。"}})
        await room.model(serverContent={"turnComplete": True})
        assert room.said() == ["点了两下"] and room.tasks == [("open", "点两下加"), ("close", "completed")] and not room.bridge.busy
        await room.model(serverContent={"outputTranscription": {"text": "点了两下。"}, "turnComplete": True})  # the service lets it speak once more
        assert room.said() == ["点了两下"]
        await room.model(voiceActivity={"type": "ACTIVITY_START"})
        await room.model(serverContent={"outputTranscription": {"text": "不客气。"}, "turnComplete": True})
        assert room.said() == ["点了两下", "不客气。"]
    in_a_room(work)


def test_words_come_in_pieces_and_make_one_sentence() -> None:
    async def work(room: Room) -> None:
        for piece in ("把它", "加", "一下"):
            await room.model(serverContent={"inputTranscription": {"text": piece}})
        await room.model(serverContent={"inputTranscription": {"finished": True}})
        texts = [(d["text"], d["final"]) for k, d in room.events if k == "live.transcript"]
        assert texts == [("把它", False), ("把它加", False), ("把它加一下", False), ("把它加一下", True)] and room.bridge.operator.goal == "把它加一下"
    in_a_room(work)


def test_text_that_comes_after_the_first_call_is_still_the_same_sentence() -> None:
    async def work(room: Room) -> None:
        await room.model(serverContent={"inputTranscription": {"text": "点一下"}})
        await room.calls(dict(ADD))
        await room.model(serverContent={"inputTranscription": {"text": "加"}})
        await room.answered(1)
        assert room.bridge.operator.goal == "点一下加" and room.bridge.operator._words == 1
    in_a_room(work)


@pytest.mark.parametrize("how", ["said", "typed", "esc", "mouse"])
def test_everything_that_means_stop_stops(how: str) -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("一直点加")
        await room.calls(dict(ADD), dict(ADD), dict(ADD))
        await room.started.wait()
        if how == "said":
            await room.model(serverContent={"inputTranscription": {"text": "停"}})
        elif how == "typed":
            await room.bridge.submit_text("停")
        elif how == "esc":
            await room.bridge.cancel_current("user_esc")
        else:
            room.bridge.takeover.told("mouse")
            await asyncio.sleep(0.1)
        assert {r["response"]["status"] for r in await room.answered(3)} == {"cancelled"} and room.done == ["click"] and room.tasks[-1] == ("close", "stopped")
        await room.calls(dict(ADD), first=4)
        assert (await room.answered(4))[-1]["response"]["status"] == "cancelled" and room.done == ["click"]  # until the user speaks again
    in_a_room(work, slow=True)


def test_switching_the_microphone_off_stops_no_work() -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("点加")
        await room.calls(dict(ADD))
        await room.started.wait()
        await room.bridge.cancel_current("live_stop")
        room.go.set()
        assert (await room.answered(1))[0]["response"]["status"] == "ok" and room.bridge.operator.busy
    in_a_room(work, slow=True)


def test_calls_the_service_has_taken_back_are_not_answered() -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("点加")
        await room.calls(dict(ADD), dict(ADD))
        await room.started.wait()
        await room.model(toolCallCancellation={"ids": ["c1", "c2"]})
        assert room.line.replies() == [] and room.bridge.operator.busy  # the task goes on with what the user says
    in_a_room(work, slow=True)


def test_a_silent_model_is_reminded_but_not_while_the_user_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ob, "NUDGE_AFTER_S", 0.02)

    async def work(room: Room) -> None:
        await room.bridge.submit_text("点加再发送")
        await room.calls(dict(ADD))
        await room.answered(1)
        await room.model(serverContent={"turnComplete": True})
        await asyncio.sleep(0.1)
        assert room.line.texts()[-1] == ob.GO_ON
        before = len(room.line.texts())
        await room.calls({"action": "click", "target": "发送"}, first=2)
        assert (await room.answered(2))[-1]["response"]["status"] == "ask"
        await room.model(serverContent={"outputTranscription": {"text": "要发给他吗？"}, "turnComplete": True})
        await asyncio.sleep(0.1)
        assert len(room.line.texts()) == before and room.said()[-1] == "要发给他吗？"
    in_a_room(work)


def test_after_a_break_the_result_is_told_on_the_new_line() -> None:
    async def work(room: Room) -> None:
        await room.bridge.submit_text("点加")
        await room.calls(dict(ADD))
        await room.started.wait()
        room.line.up = False
        room.line.start()
        room.go.set()
        for _ in range(200):
            if "连接断过" in room.line.texts()[-1]:
                break
            await asyncio.sleep(0.01)
        assert "点 “加”" in room.line.texts()[-1] and room.line.replies() == []
    in_a_room(work, slow=True)


# ------------------------------------------------------------------ the line, the adviser, the list, the price
def test_the_line_is_set_up_and_taken_up_again(monkeypatch: pytest.MonkeyPatch) -> None:
    import websockets

    monkeypatch.setattr("qura.gemini_line.AGAIN_S", 0)
    openings: list[dict[str, Any]] = []
    keys: list[str | None] = []

    async def service(ws: Any) -> None:
        keys.append(ws.request.headers.get("x-goog-api-key"))
        openings.append(json.loads(await ws.recv()))
        await ws.send(json.dumps({"setupComplete": {}}))
        await ws.send(json.dumps({"sessionResumptionUpdate": {"resumable": True, "newHandle": "h1"}}))
        if len(openings) == 1:
            await asyncio.sleep(0.05)
            return
        await ws.wait_closed()

    async def go() -> None:
        taken: list[dict[str, Any]] = []

        async def take(message: dict[str, Any]) -> None:
            taken.append(message)

        async def nothing(*_: Any) -> None: ...
        async with websockets.serve(service, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            line = Line(base_url=f"http://127.0.0.1:{port}", key=lambda: "secret", opening=lambda h: setup("m", "s", [], h), take=take, needed=lambda: True,
                        log=lambda *_a, **_k: None, opened=nothing, lost=nothing)
            assert await line.open()
            for _ in range(200):
                if line.number == 2 and line.up:
                    break
                await asyncio.sleep(0.01)
            assert line.number == 2 and line.resumed
            await line.close()
    asyncio.run(go())
    assert openings[0]["setup"]["sessionResumption"] == {} and openings[1]["setup"]["sessionResumption"] == {"handle": "h1"} and keys == ["secret", "secret"]


def test_a_line_that_always_breaks_at_once_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    import websockets

    monkeypatch.setattr("qura.gemini_line.AGAIN_S", 0)
    told: list[str] = []

    async def service(ws: Any) -> None:
        await ws.recv()
        await ws.send(json.dumps({"setupComplete": {}}))
        await ws.close(1008, "no quota")

    async def go() -> int:
        given_up = asyncio.Event()

        async def nothing(*_: Any) -> None: ...

        async def lost(trouble: str) -> None:
            told.append(trouble)
            given_up.set()
        async with websockets.serve(service, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            line = Line(base_url=f"http://127.0.0.1:{port}", key=lambda: "k", opening=lambda h: setup("m", "s", [], h), take=nothing, needed=lambda: True,
                        log=lambda *_a, **_k: None, opened=nothing, lost=lost)
            line.start()
            await asyncio.wait_for(given_up.wait(), 10)
            await line.close()
            return line.number
    assert asyncio.run(go()) == 4 and "no quota" in told[0]


def test_the_key_is_not_in_the_address() -> None:
    assert address(GOOGLE).startswith("wss://generativelanguage.googleapis.com/ws/") and "key" not in address(GOOGLE)


def test_the_adviser_tries_again_and_leaves_its_thoughts_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("qura.adviser.AGAIN_AFTER_S", 0)
    answers = [httpx.Response(503), httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hm", "thought": True}, {"text": "点 加"}]}}], "usageMetadata": {"promptTokenCount": 9}}),
               httpx.Response(403, text="no")]
    log: list[dict[str, Any]] = []

    async def go() -> None:
        adviser = Adviser(base_url=GOOGLE, model="gemini-3.8-flash", key=lambda: "k", log=log.append, http=httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: answers.pop(0))))
        assert await adviser.ask("s", "q", None) == "点 加" and log[0]["attempt"] == 2
        with pytest.raises(NoAdvice):
            await adviser.ask("s", "q", None)
        await adviser.aclose()
    asyncio.run(go())


def test_the_list_tells_that_the_sound_goes_away_and_never_the_key() -> None:
    brain = read_brains([{"name": "gemini-live", "title": "Gemini Live", "dialect": ob.DIALECT, "base_url": GOOGLE, "model": "gemini-4-live", "thinker": "gemini-3.8-flash", "api_key": "secret"}])["gemini-live"]
    assert brain.hears and brain.away and brain.shown()["thinker"] == "gemini-3.8-flash" and "secret" not in str(brain.shown()) + repr(brain)


def test_sound_pictures_and_text_are_paid_differently() -> None:
    price = {"in": 0.75, "out": 4.5, "audio_in": 3.0, "image_in": 1.0, "audio_out": 12.0}
    usage = {"promptTokenCount": 3_000_000, "promptTokensDetails": [{"modality": "AUDIO", "tokenCount": 1_000_000}, {"modality": "IMAGE", "tokenCount": 1_000_000}],
             "responseTokenCount": 1_000_000, "responseTokensDetails": [{"modality": "AUDIO", "tokenCount": 1_000_000}]}
    assert ob.live_cost(usage, price) == 0.75 + 3.0 + 1.0 + 12.0 and ob.live_cost(usage, None) is None
