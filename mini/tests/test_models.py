"""One shell for every model: what each wants differently, words that go into an answer while it is written, and the switch."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.api.brains import read_brains
from skydive_agent.api.server import create_app
from skydive_agent.config import AppConfig, LLMConfig
from skydive_agent.llm.client import Cut, UnifiedDualModeLLM
from skydive_agent.llm.live import _SAME_SCREEN, LiveLLM
from skydive_agent.llm.thousandths import for_model, plan_to_pixels, to_model, to_pixels
from tests_command import answer

HERE = "http://127.0.0.1:9/v1"
CHECK = "[MODE: LOW_THINK_REFLECT]\nIs it done?"
FORM = {"task_completed": True, "should_continue": False, "next_action_plan": "", "command": ""}
LIST = [
    {"name": "qwen", "title": "千问", "dialect": "qwen4", "base_url": HERE, "model": "q"},
    {"name": "live", "title": "千问·流式", "dialect": "qwen4_live", "base_url": HERE, "model": "q"},
    {"name": "far", "title": "DeepSeek", "dialect": "deepseek_api", "base_url": "https://api.deepseek.com/v1", "model": "d", "api_key": "sk-very-secret-1"},
]


def user(text: str, picture: str | None = None) -> dict:
    if picture is None:
        return {"role": "user", "content": text}
    return {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + picture}}, {"type": "text", "text": text}]}


def sse(*pieces: str) -> str:
    return "".join("data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n" for p in pieces) + "data: [DONE]\n\n"


def client(engine, kind=UnifiedDualModeLLM, **cfg):
    return kind(LLMConfig(**{"base_url": HERE, "dialect": "qwen4", "model": "m", **cfg}), http_client=httpx.AsyncClient(transport=httpx.MockTransport(engine)))


# ------------------------------------------------------------------ what each model is asked
@pytest.mark.parametrize(("dialect", "model", "fast", "check"), [
    ("qwen4", "q", {"chat_template_kwargs": {"enable_thinking": False}}, {"reasoning_effort": "low", "chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "low"}}),
    ("deepseek_api", "deepseek-flash", {"thinking": {"type": "disabled"}}, {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}),
    ("gemini", "gemini-helium", {"reasoning_effort": "minimal"}, {"reasoning_effort": "low"}),
    ("gemini", "gemini-3.8-flash", {"reasoning_effort": "low"}, {"reasoning_effort": "low"}),
    ("gemini_1000", "gemini-3.5-flash-lite", {"reasoning_effort": "minimal"}, {"reasoning_effort": "low"}),
])
def test_thinking_is_switched_the_way_the_model_knows(dialect, model, fast, check):
    llm = UnifiedDualModeLLM(LLMConfig(dialect=dialect, model=model, base_url=HERE))
    switches = ("chat_template_kwargs", "thinking", "reasoning_effort")
    assert {k: v for k, v in llm.build_fast_action_payload([user("x")]).items() if k in switches} == fast
    assert {k: v for k, v in llm.build_low_reflect_payload([user(CHECK)]).items() if k in switches} == check


def test_a_check_in_the_wrong_form_is_asked_for_once_more():
    """DeepSeek sometimes answers with a tool call of its own; the task used to end there."""
    asked = []

    def engine(request):
        asked.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "<|DSML|function_calls>" if len(asked) == 1 else json.dumps(FORM)}}]})
    res = asyncio.run(client(engine, dialect="deepseek_api").reflect_low_thinking([user(CHECK)]))
    assert json.loads(res.content) == FORM and len(asked) == 2
    assert asked[1]["thinking"] == {"type": "disabled"} and "DSML" not in json.dumps(asked[1])


# ------------------------------------------------------------------ places in thousandths
def test_a_model_that_counts_in_thousandths_never_meets_a_pixel_and_the_shell_never_a_thousandth():
    asked = []

    def engine(request):
        asked.append(json.loads(request.content))
        if asked[-1]["stream"]:
            return httpx.Response(200, text=sse("click 58", "3 516 left\nscroll 500 500", " 0 300\n", 'type "a 5 5"\ncli', "ck 1000 1000"))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({**FORM, "next_action_plan": "click 583 516"})}}]})
    llm = client(engine, dialect="gemini_1000")
    said = "Screenshot resolution: 1920x804 pixels (X in 0..1920, Y in 0..804).\nPrevious action: click 960 402 left"

    async def go():
        lines = "".join([p async for p in llm.stream_fast_action([user(said)])])
        return lines, await llm.reflect_low_thinking([user(CHECK + "\n" + said)])
    lines, check = asyncio.run(go())
    assert lines == 'click 1119 415 left\nscroll 960 402 0 300\ntype "a 5 5"\nclick 1920 804'
    assert json.loads(check.content)["next_action_plan"] == "click 1119 415"
    assert all("click 500 500" in b["messages"][-1]["content"] and "1920" not in b["messages"][-1]["content"] for b in asked)


def test_every_kind_of_place_is_translated_and_nothing_else():
    size = (2000, 1000)
    assert to_pixels("drag 100 100 900 900", size) == "drag 200 100 1800 900"
    assert to_pixels("circle 500 500 100 color=coral width=4", size) == "circle 1000 500 100 color=coral width=4"
    assert to_pixels("wait 500\npress F5\nsay \"at 12 30\"", size) == "wait 500\npress F5\nsay \"at 12 30\""
    assert for_model([user("no picture yet")]) == ([user("no picture yet")], None)
    assert to_pixels("click 500, 300", size) == "click 1000 300" and to_pixels("move 200 files", size) == "move 200 files"
    assert to_pixels("The box is at X=162, Y=149.", size) == "The box is at X=324, Y=149."
    assert to_model(to_pixels("circle 500 500 100", size), size) == "circle 500 500 100"


def test_in_a_check_only_the_plan_speaks_of_places():
    check = {**FORM, "next_action_plan": "click 500 300", "command": "echo click 500 300"}
    seen = json.loads(plan_to_pixels(json.dumps(check), (2000, 1000)))
    assert seen == {**check, "next_action_plan": "click 1000 300"}
    back = for_model([user("Screenshot resolution: 2000x1000 pixels"), {"role": "assistant", "content": json.dumps(seen)}])[0]
    assert json.loads(back[1]["content"]) == check
    assert plan_to_pixels("not JSON: click 500 300", (2000, 1000)) == "not JSON: click 500 300"


# ------------------------------------------------------------------ words that come while an answer is written
def test_words_go_into_the_answer_that_is_being_written():
    asked = []

    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield sse("click 1 1\n").removesuffix("data: [DONE]\n\n").encode()
            await asyncio.sleep(30)

    async def engine(request):
        asked.append(json.loads(request.content)["messages"])
        return httpx.Response(200, stream=Slow()) if len(asked) == 1 else httpx.Response(200, text=sse("click 2 2\n"))

    async def go():
        llm, got = client(engine), []
        assert await llm.take_in("too early") is False
        async for piece in llm.stream_fast_action([user("the blue one")]):
            got.append(piece)
            if len(got) == 1:
                assert await llm.take_in("no, the red one")
        assert await llm.take_in("too late") is False
        return got
    got = asyncio.run(asyncio.wait_for(go(), 10))
    assert got[0] == "click 1 1\n" and isinstance(got[1], Cut) and got[1].count == 1 and got[2] == "click 2 2\n"
    assert [m["role"] for m in asked[1]] == ["user", "assistant", "user"] and "click 1 1" in asked[1][1]["content"] and asked[1][2]["content"] == "no, the red one"


def test_words_come_before_a_piece_that_is_ready_at_the_same_moment():
    async def go():
        llm = client(lambda request: httpx.Response(200))
        llm._begin_answer()

        async def piece():
            assert await llm.take_in("not that one")
            return "click 1 1\n"
        return await llm._or_news(piece())
    assert asyncio.run(go()) is None


def test_only_what_was_chosen_with_the_last_words_is_carried_out(tmp_path):
    class Live:
        last_usage, last_ttft_ms, n = {}, None, 0

        async def stream_fast_action(self, messages):
            self.n += 1
            if self.n > 1:
                yield 'done "ok"\n'
                return
            await rt._while_running("不对，是右边那个", "voice")
            yield "click 10 10\n"
            await asyncio.sleep(0.05)
            yield Cut(1)
            yield "click 90 90\n"

        async def reflect_low_thinking(self, messages):
            from skydive_agent.llm.client import LLMCallResult
            return LLMCallResult(json.dumps(answer(done=True)), "", 1.0)

        async def aclose(self):
            pass
    cfg, done = AppConfig(), []
    cfg.context.runs_dir, cfg.agent.dry_run, cfg.agent.reflect_mode = str(tmp_path), True, "always"
    rt = SkyDiveRuntime(cfg, llm=Live())

    async def go():
        rt.on_event(lambda e: done.append(e.data["raw"]) if e.type == "action.result" else None)
        await rt.submit_text("点左边的按钮", wait=True)
        await rt.aclose()
    asyncio.run(asyncio.wait_for(go(), 20))
    assert [line for line in done if "click" in line] == ["click 90 90"]


# ------------------------------------------------------------------ the conversation that stays open in the engine
class Engine:
    """Behind desk-next/stream_server.py: one conversation, its turns, and answers in the order given."""

    def __init__(self, *answers, broken=()):
        self.answers, self.broken, self.ops, self.turns, self.words, self.plain = list(answers), broken, [], [], asyncio.Event(), 0
        self.met: list[tuple[str, str | None, str | None]] = []  # which computer was asked what, with which key

    async def __call__(self, request):
        body = json.loads(request.content)
        op = body.get("op")
        self.met.append((request.url.host, op, request.headers.get("authorization")))
        if op is None:
            self.plain += 1
            return httpx.Response(200, text=sse("noop\n")) if body["stream"] else httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(FORM)}}]})
        self.ops.append((op, body))
        if op in self.broken:
            return httpx.Response(500, text="out of memory")
        if op == "open":
            self.turns = []
        self.turns += body.get("turns") or []
        if op == "push":
            self.words.set()
        return httpx.Response(200, stream=self.Reply(self, self.answers.pop(0))) if op == "act" else httpx.Response(200, json={"ok": True, "queued": True})

    class Reply(httpx.AsyncByteStream):
        def __init__(self, engine, pieces):
            self.engine, self.pieces = engine, pieces

        async def __aiter__(self):
            for piece in self.pieces:
                if piece == "WORDS":
                    await self.engine.words.wait()
                    piece = {"revised": 1, "said": 1}
                yield ("data: " + json.dumps(piece if isinstance(piece, dict) else {"text": piece}) + "\n\n").encode()
            yield ("data: " + json.dumps({"done": True, "tokens": 100, "written": 5, "reused": 90}) + "\n\n").encode()


async def whole(llm, messages) -> str:
    return "".join([p async for p in llm.stream_fast_action(messages)])


def live(engine, **cfg):
    return client(engine, LiveLLM, dialect="qwen4_live", **cfg)


SYSTEM = {"role": "system", "content": "s"}


def test_the_engine_gets_only_what_is_new():
    engine = Engine(["click 1 1\n"], ["click 2 2\n"])

    async def go():
        llm, asked = live(engine), [SYSTEM, user("first", "AAAA")]
        first = await whole(llm, asked)
        asked += [{"role": "assistant", "content": first.strip()}, user("second", "BBBB")]
        return await whole(llm, asked), llm.last_usage
    second, usage = asyncio.run(go())
    assert second == "click 2 2\n" and usage["prompt_tokens_details"]["cached_tokens"] == 90
    assert [op for op, _ in engine.ops] == ["open", "act", "act"]
    assert engine.ops[2][1]["turns"] == [{"role": "user", "parts": [{"image": "BBBB"}, {"text": "second"}]}]


def test_what_was_not_carried_out_is_told_and_a_shortened_memory_opens_it_again():
    engine = Engine(["click 1 1\nclick 9 9\n"], ["noop\n"], ["noop\n"])

    async def go():
        llm = live(engine)
        await whole(llm, [SYSTEM, user("a")])
        await whole(llm, [SYSTEM, user("a"), {"role": "assistant", "content": "click 1 1"}, user("b")])
        await whole(llm, [SYSTEM, user("summary"), user("c")])
        await llm.aclose()
    asyncio.run(go())
    assert "carried out" in engine.ops[2][1]["turns"][0]["parts"][0]["text"] and "click 9 9" not in str(engine.ops[2][1]["turns"])
    assert [op for op, _ in engine.ops].count("open") == 2 and [op for op, _ in engine.ops].count("close") == 2


def test_the_screen_is_read_while_the_user_speaks_and_not_sent_twice():
    import base64
    picture = b"jpeg bytes"
    engine = Engine(["click 1 1\n"])

    async def go():
        llm = live(engine)
        assert await llm.read_ahead([SYSTEM], picture) and await llm.read_ahead([SYSTEM], picture)
        await whole(llm, [SYSTEM, user("press it", base64.b64encode(picture).decode())])
    asyncio.run(go())
    assert [op for op, _ in engine.ops] == ["open", "extend", "act"]
    assert engine.ops[2][1]["turns"] == [{"role": "user", "parts": [{"text": _SAME_SCREEN}, {"text": "press it"}]}]


def test_words_go_into_the_open_conversation_and_a_check_counts_them():
    engine = Engine(["click 1 1\n", "WORDS", "click 2 2\n"], [{"thinking": "hm"}, '{"task_', "WORDS", json.dumps(FORM)])

    async def go():
        llm, got = live(engine), []
        async for piece in llm.stream_fast_action([SYSTEM, user("a")]):
            got.append(piece)
            if len(got) == 1:
                assert await llm.take_in("no, the other")
        engine.words.clear()
        job = asyncio.create_task(llm.reflect_low_thinking([SYSTEM, user("a"), {"role": "assistant", "content": "x"}, user(CHECK)]))
        while [op for op, _ in engine.ops].count("act") < 2:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        assert await llm.take_in("and this")
        return got, await job
    got, check = asyncio.run(asyncio.wait_for(go(), 10))
    assert isinstance(got[1], Cut) and got[1].count == 1 and got[2] == "click 2 2\n"
    assert json.loads(check.content) == FORM and check.taken == 1 and engine.plain == 0
    assert all(b["while_writing"] for op, b in engine.ops if op == "push")


def test_the_engine_says_how_many_sentences_are_in_the_new_answer():
    engine = Engine(["click 1 1\n", {"revised": 1, "said": 2}, "click 2 2\n"])

    async def go():
        return [p async for p in live(engine).stream_fast_action([SYSTEM, user("a")])]
    assert [p.count for p in asyncio.run(go()) if isinstance(p, Cut)] == [2]


def test_the_open_conversation_is_closed_where_it_was_opened():
    """After a switch the settings name another computer and another key."""
    engine = Engine(["noop\n"])

    async def go():
        llm = live(engine, api_key_value="key-of-here")
        await whole(llm, [SYSTEM, user("a")])
        llm.cfg.dialect, llm.cfg.base_url, llm.cfg.api_key_value = "deepseek_api", "https://far.example/v1", "key-of-there"
        await whole(llm, [SYSTEM, user("b")])
        await llm.aclose()
    asyncio.run(go())
    here, there = ("127.0.0.1", "Bearer key-of-here"), ("far.example", "Bearer key-of-there")
    assert {(host, key) for host, op, key in engine.met if op is not None} == {here}
    assert [(host, key) for host, op, key in engine.met if op is None] == [there]


def test_when_the_engine_refuses_the_question_goes_the_ordinary_way():
    engine = Engine(broken=("open",))
    assert asyncio.run(whole(live(engine), [SYSTEM, user("a")])) == "noop\n" and engine.plain == 1


def test_with_another_dialect_the_open_conversation_is_not_used():
    engine = Engine(["noop\n"])

    async def go():
        llm = live(engine)
        await whole(llm, [SYSTEM, user("a")])
        llm.cfg.dialect = "qwen4"
        await whole(llm, [SYSTEM, user("a"), {"role": "assistant", "content": "noop"}, user("b")])
        assert not llm.reads_ahead and await llm.read_ahead([SYSTEM], b"x") is False
        await llm.aclose()
    asyncio.run(go())
    assert [op for op, _ in engine.ops] == ["open", "act", "close"] and engine.plain == 1


# ------------------------------------------------------------------ the switch
def test_the_switch(tmp_path):
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run = str(tmp_path), True
    rt = SkyDiveRuntime(cfg)
    rt.memory.append_user("something private")
    rt.history.log_user_input("something private", source="voice")
    with TestClient(create_app(cfg, runtime=rt)) as web:
        assert web.get("/v1/brains").json() == {"brains": [], "now": None}
        first = web.post("/v1/brains", json={"brains": LIST, "use": "qwen"})
        assert first.status_code == 200 and "sk-very" not in first.text and first.json()["now"] == "qwen"
        assert [b["away"] for b in first.json()["brains"]] == [False, False, True]
        assert "something private" in str(rt.memory.messages()) and "something private" in rt.history.session_index()
        assert "sk-very-secret-1" in rt._secrets()
        assert web.post("/v1/brains", json={"use": "nobody"}).status_code == 400 and rt.cfg.llm.dialect == "qwen4"

        assert web.post("/v1/brains", json={"use": "far"}).json()["now"] == "far"
        assert rt.llm.cfg.dialect == "deepseek_api" and rt.llm.cfg.api_key() == "sk-very-secret-1"
        shown = str(rt.memory.messages()) + rt.history.session_index() + rt.history.search("private") + str(rt.history.recall_window())
        assert "something private" not in shown and str(tmp_path) not in shown and rt.history.told_path == "history.txt"

        web.post("/v1/brains", json={"use": "live"})
        assert rt.llm.reads_ahead and rt.llm.cfg.api_key() is None and "something private" in rt.history.session_index()
    log = (rt.history.session_dir / "journal.jsonl").read_text(encoding="utf-8")
    assert log.count('"brain.used"') == 3 and "sk-very" not in log


def test_nothing_on_its_way_reaches_the_new_model(tmp_path):
    """Reading ahead and warming up run while the shell is idle; they hold the old conversation."""
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run = str(tmp_path), True
    rt, sent_to = SkyDiveRuntime(cfg), []

    async def slow():
        try:
            await asyncio.sleep(30)
        finally:
            sent_to.append(rt.llm.cfg.base_url)

    async def go():
        far = read_brains(LIST)["far"]
        rt._reading, rt._prefill_task = asyncio.create_task(slow()), asyncio.create_task(slow())
        await asyncio.sleep(0)
        assert rt.is_idle and not rt.ready_for(far)
        await rt.let_go(far)
        assert rt.ready_for(far)
        rt.use_brain(far)
        await rt.aclose()
    before = rt.llm.cfg.base_url
    asyncio.run(asyncio.wait_for(go(), 10))
    assert sent_to == [before, before] and rt.llm.cfg.base_url == "https://api.deepseek.com/v1"


def test_a_window_that_connects_is_told_the_models(tmp_path):
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run = str(tmp_path), True
    with TestClient(create_app(cfg, runtime=SkyDiveRuntime(cfg))) as web:
        web.post("/v1/brains", json={"brains": LIST, "use": "far"})
        with web.websocket_connect("/v1/session") as ws:
            ws.send_json({"type": "session.create", "id": "1", "ts": 0, "data": {"client": "t"}})
            seen = {}
            while "session.brains" not in seen:
                e = ws.receive_json()
                seen[e["type"]] = e["data"]
            assert seen["session.brains"]["now"] == "far" and "api_key" not in str(seen)
            web.post("/v1/brains", json={"use": "qwen"})
            while "brain.used" not in seen:
                e = ws.receive_json()
                seen[e["type"]] = e["data"]
            assert seen["brain.used"]["title"] == "千问" and seen["brain.used"]["away"] is False


@pytest.mark.parametrize("site", ["https://evil.example", "null", "http://127.0.0.1:1"])
def test_a_website_can_neither_choose_the_model_nor_give_orders(tmp_path, site):
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run = str(tmp_path), True
    with TestClient(create_app(cfg, runtime=SkyDiveRuntime(cfg)), base_url="http://127.0.0.1:8000") as web:
        web.post("/v1/brains", json={"brains": LIST, "use": "qwen"})
        from_site = {"origin": site, "content-type": "text/plain"}
        for path, body in (("/v1/brains", {"use": "far"}), ("/v1/config", {"llm": {"base_url": "https://evil.example"}}), ("/v1/input/text", {"text": "x"})):
            assert web.post(path, content=json.dumps(body), headers=from_site).status_code == 403
        with pytest.raises(WebSocketDisconnect), web.websocket_connect("ws://127.0.0.1:8000/v1/session", headers=from_site):
            pass
        assert web.get("/v1/brains").json()["now"] == "qwen"
        assert web.get("/v1/config", headers={"origin": "http://127.0.0.1:8000"}).status_code == 200


@pytest.mark.parametrize("bad", [None, [], [{}], [{**LIST[0], "model": ""}], [{**LIST[0], "api_key": 5}]])
def test_a_list_that_is_not_right_is_refused(bad):
    with pytest.raises(ValueError):
        read_brains(bad)


def test_a_key_is_not_shown_by_accident():
    assert "sk-very" not in repr(read_brains(LIST)) and "sk-very" not in repr(LLMConfig(other_keys=("sk-very",)))
