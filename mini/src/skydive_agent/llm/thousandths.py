"""For models that give places in thousandths of the picture whatever they are told, like Gemini 3.x Flash-Lite.

What goes to the model is rewritten from pixels to thousandths, and its answer back. So the shell, its log, the executor and the
rules about private windows know pixels only.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

Size = tuple[int, int]
_NUMBER = r"-?\d+(?:\.\d+)?"
_ALL_PAIRS = ("drag", "stroke", "pen", "marker")
_ONE_PAIR = ("double_click", "right_click", "click", "move", "mouse_down", "mouse_up", "scroll", "label")
_ROUND = ("circle", "ellipse")
_COMMAND = re.compile(rf"\b({'|'.join((*_ALL_PAIRS, *_ONE_PAIR, *_ROUND))})((?:[ \t]*[ \t,][ \t]*{_NUMBER}(?!\w|\.\d)){{2,}})")  # two at least: "move 200 files" is no place
_NAMED = re.compile(r"\b([Xx] ?= ?)(\d+)(,? ?[Yy] ?= ?)(\d+)")  # how plans put it
_LANDED = re.compile(r"(landing point )(\d+), (\d+)")
_SIZE = re.compile(r"Screenshot resolution: (\d+)x(\d+) pixels|\((\d+)x(\d+) px")
_WORDS = (
    (re.compile(r"Screenshot resolution: \d+x\d+ pixels \(X in 0\.\.\d+, Y in 0\.\.\d+\)"),
     "Places on the screenshot are given in thousandths of its width and height (X in 0..1000, Y in 0..1000)"),
    (re.compile(r"\(\d+x\d+ px; use pixel coordinates X in 0\.\.\d+, Y in 0\.\.\d+\)"), "(X in 0..1000, Y in 0..1000)"),
    (re.compile(r" \(\d+x\d+ px\)"), ""),
    (re.compile(r"\*\*exact screenshot pixel coordinates\*\* matching the resolution `W×H` stated with each screenshot \(`0 0` = top-left corner, `W H` = bottom-right corner\)"),
     "**thousandths of the screenshot's width and height** (`0 0` = top-left corner, `1000 1000` = bottom-right corner)"),
    (re.compile(r"are exact image pixel coordinates matching the latest screenshot's `W×H` resolution"), "are thousandths (0..1000) of the latest screenshot's width and height"),
    (re.compile(r"exact pixel coordinates"), "exact coordinates"),
)


def _scaled(text: str, fx: float, fy: float, fr: float) -> str:
    """`fr`: for the radius of a circle."""
    def command(m: re.Match[str]) -> str:
        verb, numbers = m[1], [float(n) for n in re.findall(_NUMBER, m[2])]
        if verb in _ALL_PAIRS:
            by = [fx if n % 2 == 0 else fy for n in range(len(numbers))]
        elif verb == "ellipse":
            by = [fx, fy, fx, fy]
        elif verb == "circle":
            by = [fx, fy, fr]
        else:
            by = [fx, fy]
        by += [1.0] * (len(numbers) - len(by))
        return f"{verb} " + " ".join(f"{round(n * f)}" if f != 1.0 else f"{n:g}" for n, f in zip(numbers, by))

    text = _COMMAND.sub(command, text)
    text = _NAMED.sub(lambda m: f"{m[1]}{round(int(m[2]) * fx)}{m[3]}{round(int(m[4]) * fy)}", text)
    return _LANDED.sub(lambda m: f"{m[1]}{round(int(m[2]) * fx)}, {round(int(m[3]) * fy)}", text)


def to_pixels(text: str, size: Size) -> str:
    return _scaled(text, size[0] / 1000, size[1] / 1000, min(size) / 1000)


def _in_the_plan(answer: str, change: Callable[[str], str]) -> str:
    """Of a check only the plan speaks of places; a command for the shell stays as it is."""
    try:
        found = json.loads(answer)
    except ValueError:
        return answer
    if not isinstance(found, dict) or not isinstance(found.get("next_action_plan"), str):
        return answer
    return json.dumps({**found, "next_action_plan": change(found["next_action_plan"])}, ensure_ascii=False)


def plan_to_pixels(answer: str, size: Size) -> str:
    return _in_the_plan(answer, lambda plan: to_pixels(plan, size))


def to_model(text: str, size: Size | None) -> str:
    if size is not None:
        text = _scaled(text, 1000 / size[0], 1000 / size[1], 1000 / min(size))
    for found, instead in _WORDS:
        text = found.sub(instead, text)
    return text


def for_model(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Size | None]:
    """The conversation in thousandths, and the size of the newest screenshot."""
    size: Size | None = None
    out = []
    for message in messages:
        content = message.get("content")
        texts = [content] if isinstance(content, str) else [p["text"] for p in content or [] if p.get("type") == "text"]
        for found in (m for text in texts for m in _SIZE.finditer(text)):
            size = (int(found[1] or found[3]), int(found[2] or found[4]))
        if isinstance(content, str) and message.get("role") == "assistant" and content.lstrip().startswith("{"):
            out.append({**message, "content": _in_the_plan(content, lambda plan, size=size: to_model(plan, size))})
        elif isinstance(content, str):
            out.append({**message, "content": to_model(content, size)})
        else:
            out.append({**message, "content": [{**p, "text": to_model(p["text"], size)} if p.get("type") == "text" else p for p in content or []]})
    return out, size
