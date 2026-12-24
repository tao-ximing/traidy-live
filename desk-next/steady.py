"""One prompt opening for quick actions and for checks, so each continues what the engine has already read.

Qwen4 writes the thinking level into the first line of the prompt. A quick action (thinking off) and a check (low)
therefore share nothing, and every check after an action reads the whole history again. Here a request with thinking
off is written like a low one whose thinking is already closed: the same text up to the last few characters.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

CLOSED = "</think>"
Spans = tuple[str, list, list]


def one_opening(render: Callable[..., Spans]) -> Callable[..., Spans]:
    def render_spans(self: Any, messages: list, tools: list | None = None, **kwargs: Any) -> Spans:
        if kwargs.get("enable_thinking") is not False:
            return render(self, messages, tools, **kwargs)
        text, plain, cuts = render(self, messages, tools, **{**kwargs, "enable_thinking": True, "reasoning_effort": "low"})
        if not kwargs.get("add_generation_prompt", True):
            return text, plain, cuts
        return text + CLOSED, plain, [*cuts, len(text)]

    return render_spans


def install(template: type) -> None:
    template.render_spans = one_opening(template.render_spans)

