"""MiniSkydive's own server, with its hands and a log of its model calls in the test (started by sky_run.py, in MiniSkydive's python).

    python sky_serve.py CONFIG PORT GATE USAGE

Its instructions no longer promise the shell tool, which is off here. Every action goes to GATE, where hard_run's boundaries hold and where it is carried out and written down."""
import asyncio
import contextlib
import json
import re
import sys
import time

import httpx
from skydive_agent import cli
from skydive_agent.actions import windows_executor as we
from skydive_agent.agent import prompts, reflector
from skydive_agent.llm import client
from skydive_agent.types import ActionResult

NO_SHELL = "There is no shell or file tool here: everything is read and done on the screen."
CUTS = (  # what the instructions say about the shell tool, and what stands there instead
    (r' \(hand off immediately to slow planner with bash & memory recall tools\)', " (hand off to the slow planner, which can recall history)"),
    (r"   - \*\*When a task CANNOT be solved by quick GUI clicks alone\*\*.*\n", f"   - {NO_SHELL}\n"),
    (r", and do NOT bypass live drawing with a background `run_bash`/PIL image generator unless the user explicitly asks to save an image file", ""),
    (r"If you gathered the final answer via `run_bash` or `recall_history`", "If you gathered the final answer via `recall_history`"),
    (r"\*\*Memory Range Recall & Bash Tools \(Slow Model Only\)\*\*", "**Memory Range Recall (Slow Model Only)**"),
    (r" or run a local shell command(?= before deciding)", ""),
    (r"     \* `run_bash <shell command>`.*\n", f"     * {NO_SHELL}\n"),
)
ASIDES = ((r" \| `run_bash <cmd>`|, `run_bash <cmd>`", ""), (r" or local shell info", ""), (r" or `run_bash \.\.\.`| / `run_bash \.\.\.`", ""))
config, port, gate, usage = sys.argv[1:5] if __name__ == "__main__" else [""] * 4


def without_shell(text):
    for old, new in CUTS:
        text, n = re.subn(old, lambda _: new, text)
        if n != 1:
            raise SystemExit(f"not the instructions this trial was made for: {old}")
    if "bash" in text.lower():
        raise SystemExit("the shell tool is still promised")
    return text


def aside(text):
    for old, new in ASIDES:
        text = re.sub(old, new, text)
    return text


def told(cls):
    turn = cls._run_reflect_turn

    async def _run_reflect_turn(self, *, prompt, **more):
        return await turn(self, prompt=aside(prompt), **more)
    cls._run_reflect_turn = _run_reflect_turn


async def execute(self, cmd, frame):
    start = time.perf_counter()
    size = (frame.width, frame.height) if frame else None
    own = we.own_esc() if we.presses_esc(cmd.verb, cmd.args) else contextlib.nullcontext()
    with own:
        r = await asyncio.to_thread(lambda: httpx.post(gate, json=dict(verb=cmd.verb.lower(), args=cmd.args, raw=cmd.raw, size=size), timeout=60, trust_env=False).json())
    return ActionResult(command=cmd, ok=not r["error"], error=r["error"], elapsed_ms=(time.perf_counter() - start) * 1000)


def log(kind, start, use, text=""):
    with open(usage, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(t=round(time.time(), 2), kind=kind, ms=round((time.perf_counter() - start) * 1000), use=use, text=text[:600]), ensure_ascii=False) + "\n")


def logged(cls):
    fast, slow = cls.stream_fast_action, cls.reflect_low_thinking

    async def stream_fast_action(self, messages):
        start, out = time.perf_counter(), []
        try:
            async for t in fast(self, messages):
                out.append(t)
                yield t
        finally:
            log("fast", start, dict(self.last_usage or {}), "".join(out))

    async def reflect_low_thinking(self, messages):
        start = time.perf_counter()
        r = await slow(self, messages)
        log("slow", start, dict(r.usage or {}), r.content)
        return r
    cls.stream_fast_action, cls.reflect_low_thinking = stream_fast_action, reflect_low_thinking


if __name__ == "__main__":
    we.WindowsExecutor.execute = execute
    logged(client.UnifiedDualModeLLM)
    prompts.SHARED_SYSTEM_PROMPT = without_shell(prompts.SHARED_SYSTEM_PROMPT)
    told(reflector.PostActionReflector)
    cli.main(["serve", "--config", config, "--target", "windows", "--live", "--dialect", "deepseek", "--asr-mode", "mock", "--port", port])
