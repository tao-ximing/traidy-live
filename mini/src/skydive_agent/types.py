"""Core types and strict schemas for skydive-agent."""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

_PATH_BEGINS = re.compile(r"(?<![A-Za-z])[A-Za-z]:(?=\\)|%\w+%(?=\\)")
_PATH_PART = re.compile(r"(\\{1,2})([^\\/:*?\"<>|\r\n]+)")
_NEW_LINE = re.compile(r"[nt](?=[A-Z\s*•\u3000-\u9fff-]|\d+[.)]|$)")  # after a path: `\nDone`, not the folder `\new`
_FILE_NAME = re.compile(r"\.[A-Za-z0-9]{1,5}(?=$|[\s,;)])")
_ESCAPED = re.compile(r"\\(.)", re.DOTALL)
_MEANS = {"n": "\n", "t": "\t", '"': '"', "'": "'", "\\": "\\"}


def _path_end(text: str, at: int) -> int:
    """Where the Windows path ends whose first backslash stands at `at`."""
    slash, before = len(_PATH_PART.match(text, at)[1]) if _PATH_PART.match(text, at) else 0, ""
    while (part := _PATH_PART.match(text, at)) is not None:
        ends = part[2][0] in "nt" and (len(part[1]) < slash or (len(part[1]) == 1 and (_NEW_LINE.match(part[2]) or _FILE_NAME.search(before))))
        if ends:
            break
        at, before = part.end(), part[2]
    return at


def unescape(text: str) -> str:
    r"""What a model wrote between quotes: `\n` is a new line there, but `C:\work\new` is a path."""
    out, at = [], 0
    while (path := _PATH_BEGINS.search(text, at)) is not None:
        end = _path_end(text, path.end())
        out += [_unescape(text[at:path.end()]), text[path.end():end].replace("\\\\", "\\")]
        at = end
    return "".join([*out, _unescape(text[at:])])


def _unescape(text: str) -> str:
    return _ESCAPED.sub(lambda m: _MEANS.get(m[1], m[0]), text)


_SHOWS = re.compile(r"""\s*open_(?:url|app)\s+["'][^"'\n]+["']\s*$""")
_SAID = re.compile(r"""\s*say\s+(?P<q>["'])(?P<text>.+?)(?P=q)\s*(?:\s\s*done\b.*)?$""", re.DOTALL)


def format_ts(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts if ts is not None else time.time())
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


@dataclass(frozen=True)
class ScreenFrame:
    """One captured desktop screenshot with exact timestamp and optional persisted path."""

    jpeg_bytes: bytes
    width: int
    height: int
    seq: int = 0
    ts: float = field(default_factory=time.time)
    mime_type: str = "image/jpeg"
    saved_path: str | None = None

    @property
    def ts_str(self) -> str:
        return format_ts(self.ts)

    def data_url(self) -> str:
        b64 = base64.b64encode(self.jpeg_bytes).decode("ascii")
        return f"data:{self.mime_type};base64,{b64}"

    def estimate_image_tokens(self, default_tokens: int = 900) -> int:
        if self.width > 0 and self.height > 0:
            pixels = self.width * self.height
            if pixels < 160_000:  # an old screen made small (context/old_pictures.py)
                return pixels // 900 + 16
            # Qwen4 reads about one token per 1,000 pixels (measured: 1280x720 about 900, 1920x1080 about 2,100).
            return max(512, min(1600, pixels // 600), pixels // 960)
        return default_tokens


@dataclass(frozen=True)
class ActionCommand:
    verb: str
    args: dict[str, Any]
    raw: str
    emitted_at: float = field(default_factory=time.time)


@dataclass(frozen=True)
class ActionResult:
    command: ActionCommand
    ok: bool = True
    error: str | None = None
    elapsed_ms: float = 0.0
    simulated: bool = False
    finished_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.command.raw,
            "verb": self.command.verb,
            "args": self.command.args,
            "ok": self.ok,
            "error": self.error,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "simulated": self.simulated,
            "ts": format_ts(self.finished_at),
        }


class ReflectionDecision(BaseModel):
    """Strict JSON output produced by the post-action low-thinking reflection call."""

    task_completed: bool = Field(description="True if the user's goal is completely done.")
    should_continue: bool = Field(description="True if another fast-action step is needed.")
    next_action_plan: str = Field(
        default="",
        description="Concrete next-step plan (including any user-facing `say` reply) when should_continue is true; empty when complete.",
    )
    command: str | None = Field(
        default=None,
        description="One shell command to run now, without any other word; empty for none. None: an answer in the old form, with the command in next_action_plan.",
    )

    @model_validator(mode="after")
    def _words_are_no_command(self) -> ReflectionDecision:
        """`say "..."` in the field for the command is meant for the user: it goes where such words belong."""
        said = _SAID.match(self.command or "")
        if said is not None:
            self.next_action_plan = f"say {json.dumps(unescape(said['text']), ensure_ascii=False)}"
            self.command = ""
        elif _SHOWS.match(self.command or ""):  # the fast model does these, not the shell
            self.next_action_plan = f"{self.next_action_plan}\n{(self.command or '').strip()}".strip()
            self.command, self.should_continue, self.task_completed = "", True, False
        return self


@dataclass(frozen=True)
class EngineEvent:
    type: Literal[
        "vad.speech_start",
        "vad.speech_end",
        "asr.partial",
        "asr.final",
        "frame.captured",
        "input.accepted",
        "input.added",
        "task.started",
        "action.emit",
        "action.result",
        "assistant.reply",
        "reflection.json",
        "history.recalled",
        "bash.result",
        "context.stats",
        "context.prefilled",
        "task.completed",
        "task.stopped",
        "error",
    ]
    data: dict[str, Any]
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "ts": format_ts(self.ts), "data": self.data}
