"""Runs one task against checks that are written down beforehand (used by several tests)."""
import asyncio
import json

import httpx

from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.config import AppConfig
from skydive_agent.llm.client import UnifiedDualModeLLM


def run(tmp_path, *answers):
    """The checks answer in this order. Returns the commands that ran and what each check was asked."""
    cfg, asked, ran = AppConfig(), [], []
    cfg.context.runs_dir, cfg.agent.reflect_mode, cfg.llm.dialect = str(tmp_path), "always", "qwen4"

    def engine(request):
        body = json.loads(request.content)
        if body["stream"]:
            return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "escalate \\"look\\"\\n"}}]}\n\ndata: [DONE]\n\n')
        asked.append(str(body["messages"][-1]["content"]))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answers[min(len(asked), len(answers)) - 1])}}]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(engine)) as http:
            rt = SkyDiveRuntime(cfg, llm=UnifiedDualModeLLM(cfg.llm, http_client=http))
            rt.on_event(lambda e: ran.append(e.data["command"]) if e.type == "bash.result" and not e.data["blocked"] else None)
            result = await rt.submit_text("count them", wait=True)
            await rt.aclose()
            return result
    return asyncio.run(go()), ran, asked


def answer(plan="", command="", done=False, go_on=None):
    return dict(task_completed=done, should_continue=not done if go_on is None else go_on, next_action_plan=plan, command=command)
