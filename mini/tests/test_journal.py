"""The complete log: every step in one file, in order, unbroken, without keys."""
import asyncio
import json

import httpx
import pytest

from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.config import AppConfig
from skydive_agent.context.journal import Journal, check
from skydive_agent.llm.client import UnifiedDualModeLLM

KEY = "sk-" + "a1b2c3d4" * 4


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]


def test_lines_are_numbered_and_a_changed_or_missing_one_is_found(tmp_path):
    log = Journal(tmp_path / "journal.jsonl")
    for i in range(4):
        log.write("step", i=i, text="打开表格")
    assert [r["n"] for r in lines(log.path)] == [1, 2, 3, 4]
    assert check(log.path) == (4, None)
    whole = log.path.read_text(encoding="utf-8").splitlines(keepends=True)
    log.path.write_text("".join([whole[0], whole[1].replace('"i": 1', '"i": 7'), *whole[2:]]), encoding="utf-8")
    assert check(log.path)[1] == 3
    log.path.write_text("".join([whole[0], *whole[2:]]), encoding="utf-8")
    assert check(log.path)[1] == 2


def test_a_second_start_and_a_second_writer_go_on_in_the_same_chain(tmp_path):
    first = Journal(tmp_path / "journal.jsonl")
    first.write("a")
    second = Journal(tmp_path / "journal.jsonl")
    second.write("b", text="x" * 300_000)
    first.write("c")
    assert check(first.path) == (3, None)


def test_a_half_written_last_line_does_not_swallow_the_next(tmp_path):
    log = Journal(tmp_path / "journal.jsonl")
    log.write("a")
    with log.path.open("a", encoding="utf-8") as f:
        f.write('{"n": 2, "kind": "cut o')
    log.write("b")
    good = [s for s in log.path.read_text(encoding="utf-8").splitlines() if s.endswith("}")]
    assert json.loads(good[-1])["kind"] == "b"


def test_keys_and_pictures_stay_out(tmp_path):
    log = Journal(tmp_path / "journal.jsonl", secrets=lambda: ["my-own-key-123"])
    log.write("bash.started", command=f"curl -H 'Authorization: Bearer {KEY}' x", other="my-own-key-123")
    log.write("model.call", asked="data:image/jpeg;base64," + "QUJD" * 500)
    text = log.path.read_text(encoding="utf-8")
    assert KEY not in text and "my-own-key-123" not in text and "QUJDQUJD" not in text
    assert check(log.path) == (2, None)


def test_a_log_that_cannot_be_written_does_not_stop_the_work(tmp_path, capsys):
    log = Journal(tmp_path / "missing" / "journal.jsonl")
    log.write("a")
    log.write("b")
    assert capsys.readouterr().out.count("[JOURNAL]") == 1


def engine(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    if body["stream"]:
        parts = [{"choices": [{"delta": {"content": 'say "hello"\n'}}]},
                 {"choices": [], "usage": {"prompt_tokens": 1000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 600}}}]
        return httpx.Response(200, text="".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n")
    return httpx.Response(200, json={
        "choices": [{"message": {"content": '{"task_completed": true, "should_continue": false, "next_action_plan": ""}', "reasoning_content": "it is done"}}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 40, "completion_tokens_details": {"reasoning_tokens": 25}}})


def run_one(tmp_path, base_url="http://127.0.0.1:9/v1", prices=None, answer=engine):
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.reflect_mode = str(tmp_path), "always"
    cfg.llm.base_url, cfg.llm.model, cfg.prices = base_url, "some-model", prices or {}

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
            rt = SkyDiveRuntime(cfg, llm=UnifiedDualModeLLM(cfg.llm, http_client=http))
            await rt.submit_text("say hello", wait=True)
            await rt.aclose()
            return rt.journal.path
    path = asyncio.run(go())
    assert check(path)[1] is None
    return lines(path)


def test_one_request_is_in_the_log_from_start_to_end(tmp_path):
    rows = run_one(tmp_path)
    kinds = [r["kind"] for r in rows]
    assert kinds[0] == "session.start" and kinds[-1] == "session.end"
    for kind in ("input.accepted", "task.started", "action.emit", "action.result", "assistant.reply", "reflection.json", "task.completed"):
        assert kind in kinds
    start = rows[0]
    assert start["model"]["name"] == "some-model" and start["version"] and start["settings"]["agent"]["reflect_mode"] == "always"
    fast, slow = [r for r in rows if r["kind"] == "model.call"]
    assert (fast["call"], fast["tokens"], fast["cost"]) == ("fast", {"in": 1000, "cached": 600, "out": 10, "thinking": 0}, 0)
    assert fast["first_ms"] is not None and fast["ms"] >= fast["first_ms"] and 'say "hello"' in fast["answer"]
    assert "say hello" in fast["asked"]
    assert (slow["call"], slow["tokens"]["thinking"], slow["thought"]) == ("check", 25, "it is done")


def test_the_cost_comes_from_the_price_list_or_is_unknown(tmp_path):
    fast = next(r for r in run_one(tmp_path / "a", "https://example.com/v1", {"some-model": {"in": 1.0, "cached": 0.1, "out": 2.0}}) if r["kind"] == "model.call")
    assert fast["cost"] == pytest.approx((400 * 1.0 + 600 * 0.1 + 10 * 2.0) / 1e6)
    fast = next(r for r in run_one(tmp_path / "b", "https://example.com/v1") if r["kind"] == "model.call")
    assert fast["cost"] is None


def test_a_model_that_fails_is_in_the_log(tmp_path):
    rows = run_one(tmp_path, answer=lambda _: httpx.Response(500, text="out of memory"))
    call = next(r for r in rows if r["kind"] == "model.call")
    assert "out of memory" in call["error"]
    assert any(r["kind"] == "error" for r in rows)


def test_the_whole_output_of_a_command_is_kept(tmp_path):
    asked = []

    def answer(request):
        body = json.loads(request.content)
        if body["stream"]:
            return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "escalate \\"look\\"\\n"}}]}\n\ndata: [DONE]\n\n')
        asked.append(1)
        plan = "run_bash python -c \"print('row ' * 5000)\"" if len(asked) == 1 else ""
        text = json.dumps({"task_completed": not plan, "should_continue": bool(plan), "next_action_plan": plan})
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
    rows = run_one(tmp_path, answer=answer)
    done = next(r for r in rows if r["kind"] == "bash.output")
    assert done["stdout"].count("row") == 5000
