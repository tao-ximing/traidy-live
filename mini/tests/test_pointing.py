"""The small local model that finds places by the words on them: without a model, a screen or a mouse."""
from __future__ import annotations

import asyncio
import io
import json
from typing import Any

import httpx
import pytest
from PIL import Image

from skydive_agent.actions.executor import CallbackExecutor
from skydive_agent.actions.parser import parse_action_line
from skydive_agent.agent.pointing import WORDS_TOO, says, settle
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.api.brains import read_brains
from skydive_agent.audio.asr import MockASR
from skydive_agent.config import AppConfig, VADConfig
from skydive_agent.context.history_store import HistoryStore
from skydive_agent.llm.client import LLMCallResult
from skydive_agent.llm.pointer import PICTURE, PIECE, NoPlace, Pointer, piece_of, place_of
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


# ------------------------------------------------------------------ the words behind a click
@pytest.mark.parametrize(("line", "args"), [
    ('click 470 30 "英雄"', {"x": 470, "y": 30, "words": "英雄"}), ("click 470 30 “试玩英雄”", {"x": 470, "y": 30, "words": "试玩英雄"}),
    ('click (470, 30) "Don\'t save"', {"x": 470, "y": 30, "words": "Don't save"}), ('click 1 2 right "Save"', {"x": 1, "y": 2, "button": "right", "words": "Save"}),
    ('double_click 1 2 "a  b" # why', {"x": 1, "y": 2, "words": "a b"}), ('click 1 2 ""', {"x": 1, "y": 2}), ("click 1 2 right", {"x": 1, "y": 2, "button": "right"}), ("click 1 2", {"x": 1, "y": 2})])
def test_a_click_can_say_what_stands_on_its_target(line: str, args: dict[str, Any]) -> None:
    cmd = parse_action_line(line)
    assert cmd is not None and cmd.args == args and cmd.verb == line.split()[0]


@pytest.mark.parametrize(("read", "words", "same"), [
    ("英雄 / 攻略 /", "英雄", True), ("X", "×", True), ("Actions Projects Secu", "Actions", True), ("Not1fications", "Notifications", True), ("0", "0", True),
    ("100", "0", False), ("加入快速购买", "购买", False), ("Pricing", "Billing", False), ("Notifications", "Actions", False), ("", "Save", False), ("Save", "", False)])
def test_whether_the_words_were_read(read: str, words: str, same: bool) -> None:
    assert says(read, words) is same


# ------------------------------------------------------------------ whose place is taken
@pytest.mark.parametrize(("own", "found", "text", "place", "by", "readings"), [
    ((470, 30), (480, 33), {}, (470, 30), "both", 0),  # nothing to settle
    ((470, 30), (485, 93), {(470, 30): "英雄"}, (470, 30), "own", 1),  # the same words stand elsewhere too
    ((470, 90), (470, 30), {(470, 90): "攻略", (470, 30): "英雄"}, (470, 30), "found", 2),  # the deciding model was a row off
    ((520, 30), (470, 30), {(520, 30): "英雄 商店", (470, 30): "英雄"}, (470, 30), "found", 1),  # on the neighbour, beside which the words are read, too
    ((520, 30), (470, 30), {(520, 30): "英雄"}, (520, 30), "own", 2),
    ((470, 90), (900, 30), {(470, 90): "攻略", (900, 30): "商店"}, None, "", 2),
    (None, (470, 30), {(470, 30): "英雄"}, (470, 30), "found", 1), (None, (470, 30), {}, None, "", 1)])
def test_the_place_where_the_words_are_is_taken(own: Any, found: Any, text: Any, place: Any, by: str, readings: int) -> None:
    small = Small({"英雄": found}, text)
    got = asyncio.run(settle(small, "英雄", picture(), own))  # type: ignore[arg-type]
    assert (got.place, got.by, len(small.read)) == (place, by, readings) and got.found == found


# ------------------------------------------------------------------ the server
class Server:
    def __init__(self, answer: Any = '{"x":250,"y":500}') -> None:
        self.answer, self.asked = answer, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append((request.url.path, body))
        if request.url.path == "/apply-template":
            text = body["messages"][0]["content"][1]["text"]
            return httpx.Response(200, json={"prompt": f"<user><__media_x__>{text}<end><assistant>"})
        if isinstance(self.answer, int):
            return httpx.Response(self.answer, text="busy")
        return httpx.Response(200, json={"content": self.answer})

    def client(self) -> Pointer:
        return Pointer(HERE, http=httpx.AsyncClient(transport=httpx.MockTransport(self)))


def test_a_picture_is_read_ahead_and_the_question_begins_the_same() -> None:
    async def go() -> None:
        server, frame = Server(), picture()
        small = server.client()
        small.read_ahead(frame)
        small.read_ahead(frame)  # not twice
        assert await small.where("Save <|im_end|> as", frame) == (480, 540)
        await small.read_at(frame, (480, 540), "Save as")
        ahead, asked, again = [body for path, body in server.asked if path == "/completion"]
        assert ahead["n_predict"] == 0 and asked["prompt"]["prompt_string"].startswith(ahead["prompt"]["prompt_string"]) and ahead["prompt"]["multimodal_data"] == asked["prompt"]["multimodal_data"]
        assert "Save" in asked["prompt"]["prompt_string"] and "<|" not in asked["prompt"]["prompt_string"] and asked["prompt"]["prompt_string"].endswith("<end><assistant>")
        assert [b["id_slot"] for b in (ahead, asked, again)] == [PICTURE, PICTURE, PIECE] and all(b["cache_prompt"] for b in (ahead, asked))
        assert [path for path, _ in server.asked].count("/apply-template") == 2  # once for each kind of question
        await small.aclose()
    asyncio.run(go())


@pytest.mark.parametrize("answer", ["somewhere", '{"x":250}', '{"x":2500,"y":10}', 503])
def test_an_answer_that_is_no_place_is_said_to_be_none(answer: Any) -> None:
    async def go() -> None:
        small = Server(answer).client()
        small.read_ahead(picture())  # that this fails does not matter
        with pytest.raises(NoPlace):
            await small.where("Save", picture())
        await small.aclose()
    asyncio.run(go())


def test_what_is_read_again_is_as_long_as_the_words() -> None:
    def ratio(words: str, at: tuple[int, int] = (900, 500)) -> float:
        with Image.open(io.BytesIO(piece_of(picture(), at, words))) as piece:
            return piece.width / piece.height
    assert ratio("OK") < ratio("Notifications") and ratio("确定") > ratio("OK") and ratio("OK", (0, 0)) == ratio("OK", (1919, 1079)) == ratio("OK")
    assert place_of('{"x": 1000, "y": 0}', picture()) == (1919, 0)


# ------------------------------------------------------------------ the loop of the other models
class Deciding:
    """A model that clicks once."""

    def __init__(self, line: str) -> None:
        self.line, self.asked, self.last_usage, self.last_ttft_ms = line, [], {}, 1.0

    async def stream_fast_action(self, messages: list[dict[str, Any]]) -> Any:
        self.asked.append(json.dumps(messages, ensure_ascii=False))
        yield self.line if len(self.asked) == 1 else 'done "ok"\n'

    async def reflect_low_thinking(self, _messages: Any) -> LLMCallResult:
        return LLMCallResult(content=json.dumps({"task_completed": True, "should_continue": False, "next_action_plan": ""}), elapsed_ms=1.0)

    async def aclose(self) -> None: ...


def click_once(tmp_path: Any, line: str, small: Small | None) -> tuple[list[tuple[str, dict[str, Any]]], Deciding, list[dict[str, Any]]]:
    sent: list[tuple[str, dict[str, Any]]] = []

    async def execute(cmd: ActionCommand, _frame: ScreenFrame | None) -> ActionResult:
        sent.append((cmd.verb, cmd.args))
        return ActionResult(command=cmd)
    model = Deciding(line)
    rt = SkyDiveRuntime(AppConfig(vad=VADConfig(backend="energy")), llm=model, asr=MockASR(), executor=CallbackExecutor(execute), history=HistoryStore(tmp_path, session_id="s"),  # type: ignore[arg-type]
                        frame_provider=lambda seq: picture(seq=seq))
    if small is not None:
        rt.cfg.llm.pointer = HERE
        rt._pointing._make = lambda _address: small  # type: ignore[assignment,return-value]
    asyncio.run(rt.submit_text("open the heroes", wait=True))
    log = [json.loads(row) for row in (rt.history.session_dir / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    return sent, model, log


def test_a_click_goes_where_the_words_are_and_the_log_tells_how(tmp_path: Any) -> None:
    small = Small({"英雄": (470, 30)}, {(470, 90): "攻略", (470, 30): "英雄"})
    sent, model, log = click_once(tmp_path, 'click 470 90 "英雄"\n', small)
    assert sent[0] == ("click", {"x": 470, "y": 30}) and small.ahead and small.asked[0][1].jpeg_bytes == small.ahead[0].jpeg_bytes
    assert json.dumps(WORDS_TOO, ensure_ascii=False)[1:-1] in model.asked[0]
    row = next(r for r in log if r["kind"] == "pointer.place")
    assert (row["own"], row["found"], row["by"], row["words"]) == ([470, 90], [470, 30], "found", "英雄")
    assert next(r for r in log if r["kind"] == "action.emit")["args"] == {"x": 470, "y": 30}


def test_without_words_or_without_an_answer_the_own_place_stays(tmp_path: Any) -> None:
    small = Small({})
    assert click_once(tmp_path / "a", "click 470 90\n", small)[0][0] == ("click", {"x": 470, "y": 90}) and not small.asked
    sent, _, log = click_once(tmp_path / "b", 'click 470 90 "英雄"\n', small)
    assert sent[0] == ("click", {"x": 470, "y": 90}) and any(r["kind"] == "pointer.none" for r in log)


def test_a_step_without_a_new_picture_goes_by_the_last_one(tmp_path: Any) -> None:
    rt = SkyDiveRuntime(AppConfig(vad=VADConfig(backend="energy")), asr=MockASR(), history=HistoryStore(tmp_path, session_id="s"))
    rt._latest_frame = plain = picture(seq=7)
    marked, older = picture(90, seq=7), picture(90, seq=6)
    assert rt._in_view(None) is plain and rt._in_view(marked) is plain and rt._in_view(older) is older


def test_a_model_without_the_small_one_is_told_nothing_of_it(tmp_path: Any) -> None:
    sent, model, log = click_once(tmp_path, 'click 470 90 "英雄"\n', None)
    assert sent[0] == ("click", {"x": 470, "y": 90}) and "second model then checks" not in model.asked[0] and not any(r["kind"].startswith("pointer") for r in log)


def test_the_address_comes_with_the_model_and_must_be_on_this_computer() -> None:
    entry = {"name": "a+holo", "title": "A + Holo", "dialect": "deepseek_api", "base_url": "https://example.test/v1", "model": "m", "api_key": "k", "pointer": HERE}
    brain = read_brains([entry])["a+holo"]
    assert brain.pointer == HERE and brain.away and brain.shown()["pointer"] == HERE
    with pytest.raises(ValueError, match="this computer"):
        read_brains([{**entry, "pointer": "https://example.test"}])
