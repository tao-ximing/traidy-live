"""What each kind of model wants said differently: how its thinking is switched, and whether its answers can be held to a form.

The shell knows none of this. Another model is one more entry in `_TABLE`.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..config import LLMConfig

Extra = Callable[[LLMConfig], dict[str, Any]]


@dataclass(frozen=True)
class Dialect:
    fast: Extra  # added to a request for an action: no thinking, or as little as the model allows
    check: Extra  # added to a request for a check: a little thinking
    schema: bool = False  # the server holds an answer to a JSON schema; without it a wrong form is asked for again
    two_openings: bool = False  # a prompt with thinking begins differently, so both are warmed after a rollover
    thousandths: bool = False  # it gives places in thousandths of the picture (thousandths.py)
    stays_open: bool = False  # one conversation lives in the engine, and what is new goes into it at any time (live.py)


def _template(**kwargs: Any) -> dict[str, Any]:
    return {"chat_template_kwargs": kwargs}


def _qwen_check(cfg: LLMConfig) -> dict[str, Any]:
    effort = cfg.reflect_reasoning_effort
    return {"reasoning_effort": effort, **_template(enable_thinking=True, reasoning_effort=effort)}


def _gemini_fast(cfg: LLMConfig) -> dict[str, Any]:
    """Thinking cannot be switched off. The other models refuse `minimal` with an error (tried on 2026-12-24)."""
    least = "minimal" if re.search(r"helium|flash-lite|3-flash", cfg.model.lower()) else "low"
    return {"reasoning_effort": least}


PLAIN = Dialect(fast=lambda cfg: {}, check=lambda cfg: {})
_QWEN: dict[str, Any] = {"fast": lambda cfg: _template(enable_thinking=False), "check": _qwen_check}
_TABLE = {
    "qwen4": Dialect(**_QWEN, schema=True),
    "qwen4_live": Dialect(**_QWEN, schema=True, stays_open=True),
    # DeepSeek on a server of one's own
    "deepseek": Dialect(
        fast=lambda cfg: _template(enable_thinking=False, thinking_mode="chat"),
        check=lambda cfg: _template(enable_thinking=True, thinking_mode="thinking", reasoning_effort=cfg.reflect_reasoning_effort),
        two_openings=True,
    ),
    # DeepSeek's own service. It ignores the switch above and then thinks before every action.
    "deepseek_api": Dialect(
        fast=lambda cfg: {"thinking": {"type": "disabled"}},
        check=lambda cfg: {"thinking": {"type": "enabled"}, "reasoning_effort": cfg.reflect_reasoning_effort},
    ),
    "gemini": Dialect(fast=_gemini_fast, check=lambda cfg: {"reasoning_effort": cfg.reflect_reasoning_effort}, schema=True),
    "gemini_1000": Dialect(fast=_gemini_fast, check=lambda cfg: {"reasoning_effort": cfg.reflect_reasoning_effort}, schema=True, thousandths=True),
    "openai": PLAIN,
    "openai_realtime": PLAIN,
    "gemini_live": PLAIN,
    # hears, sees and operates over an open line of its own (../qura); nothing is asked of it through `client.py`
    "gemini_operator": Dialect(fast=lambda cfg: {}, check=lambda cfg: {}),
}


def dialect_of(cfg: LLMConfig) -> Dialect:
    return _TABLE.get((cfg.dialect or "").strip().lower(), Dialect(**_QWEN))
