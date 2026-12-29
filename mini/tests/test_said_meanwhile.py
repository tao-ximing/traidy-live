"""Speaking during a task adds to it; only a whole sentence that means stop stops it."""
import asyncio
import json
import sys
import time

import httpx
import pytest

from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.agent.said import Said, answer_in, means_go_on, means_stop, not_stopped, stops_at_once, taken_up_again
from skydive_agent.config import AppConfig
from skydive_agent.llm.client import UnifiedDualModeLLM
from tests_command import answer


@pytest.mark.parametrize("text", ["停", "停停停！", "停一下。", "停了", "你停", "停啊", "别动了", "好了好了，停", "哎停停停", "行了别弄了", "嗯，等一下", "你停个。", "停额", "等一下", "等等，", "先停一下吧", "别动", "算了", "取消", "Stop.", "wait", "hold on", "please stop"])
def test_a_whole_sentence_that_means_stop(text):
    assert means_stop(text)


@pytest.mark.parametrize("text", ["停车场在哪", "把音乐停一下", "等一下再发给他", "不对，是左边那个", "取消第三行的合并", "stop the music", "wait for the page and click ok", "继续", "嗯", "", "别停", "不停", "你停个车", "等个人", "好了", "行", "停个三秒再点"])
def test_a_sentence_that_only_contains_such_a_word(text):
    assert not means_stop(text)


def test_what_stops_before_the_sentence_is_over():
    assert stops_at_once("停") and stops_at_once("等一下，") and stops_at_once("stop") and not stops_at_once("等") and not stops_at_once("等于") and not stops_at_once("你停个")


def test_going_on():
    assert means_go_on("继续吧。") and means_go_on("好的继续") and means_go_on("go on") and not means_go_on("继续往下写三段")


class Engine:
    """Checks and fast answers in a given order; `then(n)` is awaited while question n is open."""

    def __init__(self, checks, fast=('escalate "look"',), then=None):
        self.checks, self.fast, self.then = checks, fast, then
        self.asked, self.fast_asked = [], []

    async def __call__(self, request):
        body = json.loads(request.content)
        text = str(body["messages"][-1]["content"])
        if body["stream"]:
            self.fast_asked.append(text)
            line = self.fast[min(len(self.fast_asked), len(self.fast)) - 1]
            return httpx.Response(200, text="data: " + json.dumps({"choices": [{"delta": {"content": line + "\n"}}]}) + "\n\ndata: [DONE]\n\n")
        self.asked.append(text)
        n = len(self.asked)
        if self.then:
            await self.then(n)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(self.checks[min(n, len(self.checks)) - 1])}}]})


def start(tmp_path, engine):
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.reflect_mode, cfg.llm.dialect = str(tmp_path), "always", "qwen4"
    return SkyDiveRuntime(cfg, llm=UnifiedDualModeLLM(cfg.llm, http_client=httpx.AsyncClient(transport=httpx.MockTransport(engine))))


def test_a_sentence_goes_into_the_check_that_is_being_written_and_nothing_stops(tmp_path):
    async def go():
        async def then(n):
            if n == 1:
                assert (await rt.submit_text("只要三月的", source="voice", wait=False))["status"] == "added"
        engine = Engine([answer("", "echo cut off"), answer("", "echo one"), answer("", "echo two"), answer(done=True)], then=then)
        rt, events = start(tmp_path, engine), []
        rt.on_event(lambda e: events.append(e.type))
        result = await rt.submit_text("整理账单", wait=True)
        await rt.aclose()
        return result, engine.asked, events
    result, asked, events = asyncio.run(go())
    assert result["status"] == "completed" and result["goal"] == "整理账单"
    assert "只要三月的" not in asked[0] and "整理账单" in asked[0] and "只要三月的" in asked[1]  # at once, in place of the answer that was being written
    assert "整理账单" in asked[2] and "只要三月的" in asked[2]
    assert events.count("bash.result") == 2 and "input.added" in events and events.count("task.started") == 1


def test_a_sentence_during_the_last_check_is_still_worked_on(tmp_path):
    async def go():
        async def then(n):
            if n == 1:
                await rt.submit_text("再加一个标题", wait=False)
        engine = Engine([answer(done=True)], then=then)
        rt = start(tmp_path, engine)
        await rt.submit_text("写一份通知", wait=True)
        await rt.aclose()
        return engine
    engine = asyncio.run(go())
    assert len(engine.asked) == 2 and "再加一个标题" in engine.asked[1]


def test_a_click_chosen_before_the_sentence_is_not_carried_out(tmp_path):
    async def go():
        engine = Engine([answer(done=True)], fast=["click 10 10", 'done "ok"'])
        rt, results = start(tmp_path, engine), []
        rt.on_event(lambda e: results.append(e.data["raw"]) if e.type == "action.result" else None)
        rt.on_event(lambda e: rt.set_soft_pause(True) if e.type == "task.started" else None)  # the user begins to speak
        task = asyncio.create_task(rt.submit_text("点一下保存", wait=True))
        await asyncio.sleep(0.3)
        assert not results
        await rt.submit_text("不对，点取消那个按钮", wait=False)
        await task
        await rt.aclose()
        return results, engine
    results, engine = asyncio.run(go())
    assert "click 10 10" not in results
    told = next(t for t in engine.fast_asked if "Previous action: click 10 10" in t)
    assert "still to be done" in told and "crosshair" not in told  # it had been told both "not done" and "landed here", and left digits out
    assert any("不对，点取消那个按钮" in t for t in engine.asked + engine.fast_asked)


def test_what_was_not_carried_out_is_not_said_to_be_done(tmp_path):
    """2026-12-25: the keys of a combo were dropped because the user spoke, and "Combo cast on the dummy" was said all the same."""
    async def go():
        engine = Engine([answer(done=True)], fast=['say "先看一下"\nclick 10 10\nwait 100\nsay "点好了"\ndone "ok"', 'done "ok"'])
        rt, results, told = start(tmp_path, engine), [], []
        rt.on_event(lambda e: results.append(e.data["raw"]) if e.type == "action.result" else None)
        rt.on_event(lambda e: told.append(e.data["text"]) if e.type == "assistant.reply" else None)
        rt.on_event(lambda e: rt.set_soft_pause(True) if e.type == "task.started" else None)
        task = asyncio.create_task(rt.submit_text("点一下保存", wait=True))
        await asyncio.sleep(0.3)
        await rt.submit_text("顺序是对的", wait=False)
        await task
        await rt.aclose()
        return results, told, engine
    results, told, engine = asyncio.run(go())
    assert told == ["先看一下"] and results[0].startswith("say") and not any(r.startswith(("click", "wait")) for r in results)
    assert "still to be done" in engine.fast_asked[1] and not engine.asked[1:]  # it is asked for the next action at once, not first for a check


def test_stop_ends_the_task_and_its_command_at_once_and_go_on_takes_it_up_again(tmp_path):
    slow = f'"{sys.executable}" -c "import time; time.sleep(3); open(r\'{tmp_path / "late.txt"}\', \'w\')"'

    async def go():
        engine = Engine([answer("", slow), answer(done=True)])
        rt, states = start(tmp_path, engine), []
        rt.on_event(lambda e: states.append((e.type, e.data.get("reason"))))
        task = asyncio.create_task(rt.submit_text("慢慢来", wait=True))
        while not any(s[0] == "bash.started" for s in states):
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.3)
        begun = time.perf_counter()
        said = await rt.submit_text("停一下！", wait=False)
        took = time.perf_counter() - begun
        await asyncio.gather(task, return_exceptions=True)
        assert said["status"] == "stopped" and ("task.stopped", "user_stop") in states and rt.is_idle
        await asyncio.sleep(max(0, 3.5 - took))
        await rt.submit_text("继续", wait=True)
        await rt.aclose()
        return took, engine
    took, engine = asyncio.run(go())
    assert took < 1 and not (tmp_path / "late.txt").exists()
    assert "慢慢来" in engine.fast_asked[-1] and "go on" in engine.fast_asked[-1]


def test_when_idle_a_sentence_starts_a_new_task_without_the_old_words(tmp_path):
    async def go():
        async def then(n):
            if n == 1:
                await rt.submit_text("old words", wait=False)
        engine = Engine([answer(done=True)], then=then)
        rt = start(tmp_path, engine)
        await rt.submit_text("first", wait=True)
        seen = len(engine.asked)
        await rt.submit_text("second", wait=True)
        await rt.aclose()
        return engine.asked[seen:]
    assert all("belongs to this task" not in t for t in asyncio.run(go()))


def test_the_old_way_can_be_switched_on(tmp_path):
    async def go():
        async def then(n):
            if n == 1:
                await asyncio.sleep(5)
        rt = start(tmp_path, Engine([answer(done=True)], then=then))
        rt.cfg.agent.add_while_running = False
        first = asyncio.create_task(rt.submit_text("first", wait=True))
        await asyncio.sleep(0.3)
        result = await rt.submit_text("second", wait=False)
        await rt.stop_current()
        await asyncio.gather(first, return_exceptions=True)
        await rt.aclose()
        return result
    assert asyncio.run(go())["status"] not in ("added", "stopped")


class Ears:
    """Hears what the "sound" says: the sound is the text itself."""
    name = "text"

    async def transcribe(self, pcm, _rate):
        from skydive_agent.audio.asr import ASREvent
        return ASREvent(text=bytes(pcm).decode(), is_final=True, elapsed_ms=1.0)

    async def aclose(self):
        pass


async def spoken(tmp_path, engine, *steps):
    """A voice session: each step is (partly heard text or None, whole sentence); the first task is running when the second begins."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from skydive_agent.api.skydive_session import SkydiveAppSession
    rt = start(tmp_path, engine)
    rt.asr, events = Ears(), []
    session = SkydiveAppSession(None, rt)
    session.emit, session.live_on = AsyncMock(), True
    session.runtime.vad = SimpleNamespace(in_speech=False, reset=lambda: None, backend_name="text")
    session.runtime._frame_provider = None
    session.runtime.on_event(lambda e: events.append((e.type, e.data.get("goal") or e.data.get("text"))))
    for part, whole in steps:
        session._stopped_early = False
        if part:
            session.runtime.vad.in_speech = True
            session._spawn_partial_asr_job(part.encode(), session._utterance_gen)
            await asyncio.sleep(0.4)
            events.append(("after part", session.runtime.is_idle))
            session.runtime.vad.in_speech = False
        session._spawn_asr_job(whole.encode())
        await asyncio.sleep(0.9)  # a session that carries nothing out waits 0.4 s for a picture first
    end = time.monotonic() + 8
    while not session.runtime.is_idle and time.monotonic() < end:
        await asyncio.sleep(0.05)
    await session.runtime.aclose()
    return events + [("told", c.kwargs["text"]) for c in session.emit.call_args_list if c.args[0] == "say"]


SLOW = f'"{sys.executable}" -c "import time; time.sleep(4)"'


def test_stop_works_before_the_sentence_is_over(tmp_path):
    events = asyncio.run(spoken(tmp_path, Engine([answer("", SLOW), answer(done=True)]), (None, "整理账单"), ("停", "停。")))
    assert ("after part", True) in events and [k for k, _ in events].count("task.started") == 1
    assert [t for k, t in events if k == "told"] == ["已停下。说“继续”就接着做。"]


def test_a_stop_that_was_only_the_beginning_of_a_sentence_loses_nothing(tmp_path):
    engine = Engine([answer("", SLOW), answer(done=True)])
    events = asyncio.run(spoken(tmp_path, engine, (None, "整理账单"), ("等一下", "等一下再发给他，先存好")))
    assert ("after part", True) in events
    assert "整理账单" in engine.fast_asked[-1] and "等一下再发给他，先存好" in engine.fast_asked[-1]
    assert not [t for k, t in events if k == "told" and "已停下" in t]


def test_stop_when_nothing_runs_starts_nothing(tmp_path):
    engine = Engine([answer(done=True)])
    events = asyncio.run(spoken(tmp_path, engine, (None, "停。"), ("等一下", "等一下")))
    assert not engine.fast_asked and "task.started" not in [k for k, _ in events]


def test_two_sentences_while_a_finished_task_still_talks_become_one_task(tmp_path):
    """Both found the room free and started: two tasks used the mouse at once and only the second could be stopped."""
    async def go():
        engine = Engine([answer(done=True), answer("", SLOW), answer(done=True)])
        rt, events = start(tmp_path, engine), []
        rt.on_event(lambda e: events.append((e.type, e.data.get("text") or e.data.get("goal"))))
        first = asyncio.create_task(rt.submit_text("整理账单"))
        while not rt._closing:
            await asyncio.sleep(0)
        said = await asyncio.gather(rt.submit_text("再开计算器", wait=False), rt.submit_text("放右边", wait=False))
        await first
        await rt.submit_text("停")
        await rt.aclose()
        return said, events
    said, events = asyncio.run(go())
    assert [s["status"] for s in said] == ["started", "added"]
    assert [x for k, x in events if k == "task.started"] == ["整理账单", "再开计算器"] and ("input.added", "放右边") in events


def test_who_waits_for_a_task_that_is_stopped_gets_an_answer(tmp_path):
    async def go():
        rt = start(tmp_path, Engine([answer("", SLOW)]))
        waiting = asyncio.create_task(rt.submit_text("整理账单"))
        await asyncio.sleep(0.4)
        added = asyncio.create_task(rt.submit_text("只要三月的"))
        await asyncio.sleep(0.1)
        await rt.stop_current()
        await rt.aclose()
        return await asyncio.gather(waiting, added)
    assert [r["status"] for r in asyncio.run(go())] == ["stopped", "stopped"]


@pytest.mark.parametrize("goal, language", [
    ("Can you hear me?", "English"),
    ("打开 Chrome，帮我找一下 DDR5", "Chinese"),
    ("Send it to 张三 please", "English"),
    ("打开设置", "Chinese"),
    (taken_up_again("Open the settings"), "English"),
    (not_stopped("打开设置", "wait, open the mail first"), "English"),
])
def test_the_language_to_answer_in_is_that_of_the_last_words(goal, language):
    assert f"every `say` is in {language}," in answer_in(goal)


@pytest.mark.parametrize("goal", ["", "123", "Où est le fichier ?"])
def test_an_unknown_language_is_not_guessed(goal):
    assert "in the language of the user's last words" in answer_in(goal)


def test_the_language_follows_what_was_said_during_the_task_and_is_not_kept_in_the_goal():
    said = Said()
    assert "in English," in said.asked("Open the settings")
    said.add("顺便告诉我几点了")
    assert said.asked("Open the settings").endswith("The user is speaking Chinese now: every `say` is in Chinese, whatever language earlier messages are in.")
    assert "every `say`" not in said.with_goal("Open the settings")
