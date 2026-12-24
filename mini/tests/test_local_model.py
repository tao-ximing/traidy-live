"""What a model on this computer needs: checks held to a schema, and its real room for pictures."""
import asyncio
import json

import httpx
import pytest

from skydive_agent.config import LLMConfig
from skydive_agent.llm.client import UnifiedDualModeLLM
from skydive_agent.types import ScreenFrame

FIELDS = {"task_completed", "should_continue", "next_action_plan", "command"}
ASKED = [{"role": "user", "content": "[MODE: LOW_THINK_REFLECT]\nIs it done?"}]


def test_a_check_by_qwen4_is_held_to_its_fields():
    form = UnifiedDualModeLLM(LLMConfig(dialect="qwen4")).build_low_reflect_payload(ASKED)["response_format"]
    assert form["type"] == "json_schema"
    schema = form["json_schema"]["schema"]
    assert set(schema["required"]) == set(schema["properties"]) == FIELDS
    assert schema["additionalProperties"] is False


def test_other_models_and_the_state_cleanup_keep_their_form():
    cleanup = [{"role": "user", "content": [{"type": "text", "text": "[MODE: LOW_THINK_STATE_CLEANUP]\nWhat is resolved?"}]}]
    assert UnifiedDualModeLLM(LLMConfig(dialect="deepseek")).build_low_reflect_payload(ASKED)["response_format"] == {"type": "json_object"}
    assert UnifiedDualModeLLM(LLMConfig(dialect="qwen4")).build_low_reflect_payload(cleanup)["response_format"] == {"type": "json_object"}


def test_the_second_try_after_an_empty_check_has_the_same_form():
    seen = []

    def engine(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        answer = "" if len(seen) == 1 else '{"task_completed": true, "should_continue": false, "next_action_plan": ""}'
        return httpx.Response(200, json={"choices": [{"message": {"content": answer, "reasoning_content": "long"}}]})

    async def ask():
        async with httpx.AsyncClient(transport=httpx.MockTransport(engine)) as http:
            llm = UnifiedDualModeLLM(LLMConfig(dialect="qwen4", base_url="http://127.0.0.1:9/v1"), http_client=http)
            llm._dedup_probed = True
            return await llm.reflect_low_thinking(ASKED)

    assert json.loads(asyncio.run(ask()).content)["task_completed"] is True
    checks = [b for b in seen if "response_format" in b]
    assert len(checks) == 2 and all(b["response_format"]["type"] == "json_schema" for b in checks)


def test_a_full_hd_picture_is_not_counted_too_small():
    assert ScreenFrame(b"", 1920, 1080).estimate_image_tokens() >= 2100
    assert ScreenFrame(b"", 1280, 720).estimate_image_tokens() == 1536


def test_a_connection_to_the_local_engine_that_hangs_once_is_tried_again(monkeypatch):
    """Seen once in 90 minutes: the engine was idle and healthy, the connection hung for 10 s and the task was over."""
    import httpcore
    tried = []

    async def connect(self, host, port, timeout=None, **_):
        tried.append(timeout)
        if len(tried) == 1:
            raise httpcore.ConnectTimeout()
        raise httpcore.ConnectError("closed")
    monkeypatch.setattr("httpcore._backends.auto.AutoBackend.connect_tcp", connect)

    async def go():
        llm = UnifiedDualModeLLM(LLMConfig(base_url="http://127.0.0.1:9/v1"))
        with pytest.raises(httpx.ConnectError):
            await llm._client.get("http://127.0.0.1:9/v1/models")
        await llm.aclose()
    asyncio.run(go())
    assert len(tried) == 4 and set(tried) == {3.0}
