"""Between one window (`skydive_session.py`) and a live model that operates the computer itself: sound, pictures and words go up,
its calls go to the operator, and what it says and does is shown. It is spoken to like `RealtimeSessionBridge`, whose place it takes.

    sound, pictures, typed words -> Line (gemini_line.py) -> calls -> LiveOperator -> Hands -> the user's computer
                                                         -> words -> shown, not spoken
    think, places in the picture, "is it done?" -> Adviser (adviser.py)
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from skydive_agent.agent.pointing import Pointing
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.agent.said import means_stop, stops_at_once
from skydive_agent.config import LLMConfig
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

from .adviser import Adviser, NoAdvice
from .gemini_line import Line, setup
from .live_operator import TEXT_LIMIT, Call, LiveOperator, Question
from .operator_aim import CHECK_FORM, CHECKER, FINDER, SPOT_FORM, Spot, Wanted, check_of, spot_of
from .operator_hands import Hands
from .operator_places import Places, still_there
from .operator_steps import BadStep, pixel_of, thousandths_of
from .operator_words import ADVISER, GO_ON, SCREEN_IS, operator, tools
from .screen_text import Reading, told
from .windows_takeover import Takeover
from .windows_text import WindowText

DIALECT = "gemini_operator"
PICTURE_EDGE = 1920  # what the bar sends at most; at 1280 the live model hit 7 of 10 small buttons of a page, at 1920 all 10
LOOK_MOST_S = 15.0  # so long the other model may look for something in the picture
AHEAD_MOST_S = 3.0  # a picture that the small model has read ahead is asked about no longer than this
IDLE_PICTURE_S, BUSY_PICTURE_S = 1.0, 0.32
NEEDED_S = 20.0  # so long after the last sound or word a lost line is opened again
SENTENCE_OPEN_S = 1.0  # the text of the user's words may come a little after the model's answer to them
NUDGE_AFTER_S, NUDGES_MOST = 4.5, 6
SOUND_KEPT = 75  # pieces of 40 ms kept while the line is being opened
REPLY_MOST_S = 12.0  # so long the model may say nothing after a result
REST_S = 60.0  # after the line could not be opened: so long sound alone does not try again
SPEAK_AT = 40  # letters after which a finished sentence is shown at once
_SENTENCE_END = re.compile(r"[。！？!?\n]|\.(?=\s)")

STOPPED = "用户叫停了。停下，不要再调用工具，等用户说话"
TAKEN = "用户自己在操作电脑。停下，不要再调用工具，等用户说话"


@dataclass(frozen=True)
class Shell:
    """What the session lends."""
    llm: Callable[[], LLMConfig]
    prices: Callable[[], dict[str, dict[str, float]]]
    frame: Callable[[], ScreenFrame | None]
    screen: Callable[[], tuple[int, int]]
    execute: Callable[[ActionCommand, ScreenFrame | None], Awaitable[ActionResult]]
    command: Callable[[str], Awaitable[tuple[bool, str]]] | None
    emit: Callable[..., Awaitable[None]]
    label: Callable[..., Awaitable[None]]
    open_task: Callable[[str], Awaitable[None]]
    close_task: Callable[[str, str], Awaitable[None]]
    listening: Callable[[], bool]
    to_16k: Callable[[bytes], bytes]
    log: Callable[..., None]
    to_front: Callable[[int], None] | None = None
    keep: Callable[[ScreenFrame, str], Any] | None = None  # puts a picture beside the log, with a word on what it shows


def live_cost(usage: dict[str, Any], price: dict[str, float] | None) -> float | None:
    """US dollars of one answer. What was read from the cache is counted in full, so it is rather too much than too little."""
    if not price:
        return None

    def side(name: str, total: int, by_kind: dict[str, float], plain: float) -> float:
        parts = [(str(d.get("modality") or "TEXT").upper(), int(d.get("tokenCount") or 0)) for d in usage.get(name) or []]
        rest = max(0, total - sum(n for _, n in parts))
        return sum(n * by_kind.get(kind, plain) for kind, n in parts) + rest * plain

    read = side("promptTokensDetails", int(usage.get("promptTokenCount") or 0),
                {"AUDIO": price.get("audio_in", price["in"]), "IMAGE": price.get("image_in", price["in"]), "VIDEO": price.get("image_in", price["in"])}, price["in"])
    written = side("responseTokensDetails", int(usage.get("responseTokenCount") or 0), {"AUDIO": price.get("audio_out", price["out"])}, price["out"])
    return round((read + written + int(usage.get("thoughtsTokenCount") or 0) * price["out"]) / 1e6, 8)


class Rows(asyncio.Queue[tuple[int, list[dict[str, Any]]]]):
    """The calls of each message, in order."""

    def first(self) -> Call | None:
        """The next call, left where it is."""
        return _call(self._queue[0][1][0]) if self._queue else None  # type: ignore[attr-defined]


def _call(raw: dict[str, Any]) -> Call:
    return Call(str(raw.get("name")), raw.get("args") or {})


def _marked(frame: ScreenFrame, at: tuple[int, int]) -> ScreenFrame:
    """With the red cross that the other models get, too."""
    click = ActionResult(command=ActionCommand(verb="click", args={"x": at[0], "y": at[1]}, raw="click"))
    return SkyDiveRuntime._annotate_pointer_marker(frame, [click])[0] or frame


class OperatorBridge:
    def __init__(self, shell: Shell, *, reader: Any = None, takeover: Callable[[Callable[[str], None]], Any] = Takeover, line: Callable[..., Any] = Line,
                 adviser: Any = None, hands: Any = None) -> None:
        self.shell = shell
        cfg = shell.llm()
        self._signature = self._what(cfg)
        self.reader = reader or WindowText()
        self.adviser = adviser or (Adviser(base_url=cfg.base_url, model=cfg.thinker, key=lambda: shell.llm().api_key(), log=self._note_thinking) if cfg.thinker else None)
        self._rows, self._places = Rows(), Places()
        self._pointing = Pointing(lambda: cfg.pointer, shell.log)
        finds, words = self.adviser is not None, bool(cfg.pointer)
        self.operator = LiveOperator(
            hands or Hands(self.reader, shell.execute, shell.frame, shell.screen, to_front=shell.to_front),
            think=self._think if self.adviser else None, seek=self._find if finds or words else None, check=self._check if self.adviser else None, command=shell.command, doing=self._doing, log=shell.log, opened=self._opened, closed=self._closed, waiting=self._rows.first)
        declared = tools(commands=shell.command is not None, thinks=finds, finds=finds, words=words)
        self.line = line(base_url=cfg.base_url, key=lambda: shell.llm().api_key(), opening=lambda handle: setup(cfg.model, operator(finds=finds, words=words), declared, handle),
                         take=self._take, needed=self._needed, log=shell.log, opened=self._line_up, lost=self._lost)
        self._loop = asyncio.get_running_loop()
        self.takeover = takeover(lambda what: self._loop.call_soon_threadsafe(self._touched, what))
        self.takeover.start()
        self.last_ttft_ms: float | None = None
        self._asked_at = 0.0  # when the model last got something to answer
        self._need_at = 0.0
        self._rest_until = 0.0
        self._sound: deque[bytes] = deque(maxlen=SOUND_KEPT)
        self._flushing: asyncio.Task[None] | None = None
        self._picture: ScreenFrame | None = None  # the last one sent
        self._picture_at = 0.0
        self._sentence, self._sentence_open, self._closing = "", False, None
        self._saying, self._last_said, self._question, self._mute = "", "", False, False
        self._worker = asyncio.create_task(self._work())
        self._row: asyncio.Task[list[dict[str, Any]]] | None = None
        self._why = STOPPED
        self._dropped: set[str] = set()
        self._nudge: asyncio.Task[None] | None = None
        self._nudges = 0
        self._broken_off: int | None = None  # the line on which a call was left without an answer
        self._others: set[asyncio.Task[Any]] = set()
        self._troubles: set[str] = set()  # those that are in the log already
        self._spent = False  # the user knows that their account pays for no more

    # --- what the session asks ---
    @staticmethod
    def _what(cfg: LLMConfig) -> tuple[Any, ...]:
        return cfg.dialect, cfg.base_url, cfg.model, cfg.thinker, cfg.pointer, cfg.api_key()

    @property
    def busy(self) -> bool:
        return self.operator.busy or self._row is not None

    def active_provider(self) -> str:
        return DIALECT

    def fits(self) -> bool:
        """Is this still the model that is asked?"""
        return self._what(self.shell.llm()) == self._signature

    async def on_config_updated(self) -> None:
        if not self.fits():
            await self.aclose()

    async def push_audio_24k(self, pcm: bytes) -> None:
        self._need_at = time.monotonic()
        self._sound.append(self.shell.to_16k(pcm))
        if not self.line.up:
            if self._need_at >= self._rest_until:
                self.line.start()
        elif self._flushing is None or self._flushing.done():
            self._flushing = asyncio.create_task(self._send_sound())

    async def _send_sound(self) -> None:
        while self._sound and self.line.up:
            data = b"".join(self._sound)
            self._sound.clear()
            await self.line.send({"realtimeInput": {"audio": {"mimeType": "audio/pcm;rate=16000", "data": base64.b64encode(data).decode("ascii")}}})

    async def push_frame(self, frame: ScreenFrame, change_ratio: float) -> None:
        await self._show(frame, every=BUSY_PICTURE_S if self.busy else IDLE_PICTURE_S)

    async def submit_text(self, text: str) -> bool:
        """Typed words. They go with what can be read in the window, so the first step need not look first."""
        words = text.strip()
        if not words:
            return False
        await self.shell.emit("live.transcript", role="user", text=words, final=True)
        await self._close_sentence()
        if means_stop(words):
            await self._halt("user_stop", STOPPED, tell=True)
            return True
        await self._interrupt("用户说了新的话，先听他的")
        self._user_speaks(words, new=True)
        if not await self.line.open():
            return False  # `_lost` has told the user, or will
        self._look_ahead()
        await self._show(self.shell.frame(), every=0.0)
        now = await self.reader.read()
        about = f"\n\n{SCREEN_IS}\n{now.app}｜{now.title}\n{told(None, now, TEXT_LIMIT, whole=True)}" if now is not None and now.window else ""
        if about:
            self.operator.hands.last = now
        await self.shell.label("Working", detail="Planning")
        return await self._ask(words + about)

    async def cancel_current(self, reason: str) -> None:
        if reason == "live_stop":  # only the microphone has been switched off
            self._sound.clear()
            await self._close_sentence()
            await self.line.send({"realtimeInput": {"audioStreamEnd": True}})
            return
        if self.busy:
            await self._halt(reason, STOPPED, tell=True)

    async def aclose(self) -> None:
        self.takeover.stop()
        with contextlib.suppress(Exception):  # the window may be gone already
            await self._halt("closed", STOPPED, tell=False)
        for task in (self._worker, self._nudge, self._closing, self._flushing, *self._others):
            if task is not None:
                task.cancel()
        await self.line.close()
        self.reader.close()
        await self._pointing.aclose()
        if self.adviser is not None:
            await self.adviser.aclose()

    # --- to the model ---
    def _needed(self) -> bool:
        return self.busy or time.monotonic() - self._need_at < NEEDED_S

    async def _ask(self, text: str) -> bool:
        self._need_at = self._asked_at = time.monotonic()
        return await self.line.send({"realtimeInput": {"text": text}})

    async def _show(self, frame: ScreenFrame | None, *, every: float) -> None:
        now = time.monotonic()
        if frame is None or not self.line.up or now - self._picture_at < every or (self._picture is not None and frame.jpeg_bytes == self._picture.jpeg_bytes):
            return
        self._picture, self._picture_at = frame, now
        small = await asyncio.to_thread(SkyDiveRuntime._downscale_frame, frame, PICTURE_EDGE)
        await self.line.send({"realtimeInput": {"video": {"mimeType": "image/jpeg", "data": base64.b64encode(small.jpeg_bytes).decode("ascii")}}})

    def _look_ahead(self) -> None:
        """The live model is about to decide by this picture; the small one reads it meanwhile. Where the window has text, names do."""
        known = self.operator.hands.last
        if known is None or not known.controls:
            self._pointing.look(self.shell.frame())

    async def _show_landing(self, at: tuple[int, int]) -> None:
        """The picture after a step, with a red cross where it landed: a miss can be seen, and corrected."""
        frame = self.shell.frame()
        if frame is None:
            return
        marked = await asyncio.to_thread(_marked, frame, at)
        self._keep(marked, "clicked")
        self._picture = None  # the cross is news even when nothing else is
        await self._show(marked, every=0.0)

    def _keep(self, frame: ScreenFrame, label: str) -> None:
        async def save() -> None:
            try:
                await asyncio.to_thread(self.shell.keep, frame, label)
            except OSError as exc:
                self.shell.log("error", stage="picture", message=f"{type(exc).__name__}: {exc}"[:300])
        if self.shell.keep is not None:
            self._in_background(save())

    async def _line_up(self) -> None:
        """A line is open, the first one or one after a break."""
        await self._show(self.shell.frame(), every=0.0)
        if self._broken_off is not None or (self.operator.busy and self._row is None and self._rows.empty()):
            await self._take_up()

    async def _lost(self, trouble: str) -> None:
        self._sound.clear()
        self._rest_until = time.monotonic() + REST_S
        await self.shell.emit("error", code="gemini", message=f"连不上 {self.shell.llm().model}：{trouble[:140]}")
        await self._halt("no_connection", STOPPED, tell=False)
        await self._at_rest()

    # --- from the model ---
    async def _take(self, message: dict[str, Any]) -> None:
        try:
            await self._understand(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one message that cannot be used must not end the line
            self.shell.log("error", stage="gemini", message=f"{type(exc).__name__}: {exc}"[:300])

    async def _understand(self, message: dict[str, Any]) -> None:
        if usage := message.get("usageMetadata"):
            self._note_usage(usage)
        activity = str((message.get("voiceActivity") or {}).get("type") or "")
        if activity.endswith("START"):
            self._mute = False  # what it says from now on is an answer to the user
            await self._close_sentence()
            await self.shell.emit("live.activity", who="user", active=True)
        elif activity.endswith("END"):
            self._look_ahead()
            await self.shell.emit("live.activity", who="user", active=False)
        content = message.get("serverContent") or {}
        heard = content.get("inputTranscription") or {}
        if heard.get("text"):
            await self._hears(heard["text"])
        if heard.get("finished"):
            await self._close_sentence()
        if content.get("interrupted"):
            await self._finish_saying()
        if spoken := (content.get("outputTranscription") or {}).get("text"):
            self._no_nudge()  # it is speaking; the end of its turn decides
            self._close_soon()
            await self._says(spoken)
        if gone := (message.get("toolCallCancellation") or {}).get("ids"):
            self._dropped |= set(gone)
            await self._interrupt("用户说了新的话，先听他的")
        if calls := (message.get("toolCall") or {}).get("functionCalls"):
            self._answered()
            self._close_soon()
            await self._finish_saying()
            self._no_nudge()
            self._nudges, self._question = 0, False
            self._rows.put_nowait((self.line.number, calls))
        if content.get("turnComplete"):
            self._answered()
            self._close_soon()
            await self._finish_saying()
            await self._turn_over()

    def _answered(self) -> None:
        if self._asked_at:
            self.last_ttft_ms = round((time.monotonic() - self._asked_at) * 1000, 1)
            self.shell.log("live.answered", ms=self.last_ttft_ms)
            self._asked_at = 0.0

    # --- the user's words ---
    def _user_speaks(self, words: str, *, new: bool) -> None:
        self._mute, self._question, self._nudges = False, False, 0
        self._no_nudge()
        self.operator.heard(words, new=new)

    async def _hears(self, piece: str) -> None:
        new = not self._sentence_open
        self._sentence = piece if new else self._sentence + piece
        words = self._sentence.strip()
        if not words:
            return
        if new:
            self._sentence_open = True
        if self._closing is not None:
            self._close_soon(again=True)
        self._user_speaks(words, new=new)
        await self.shell.emit("live.transcript", role="user", text=words, final=False)
        if stops_at_once(words) and self.busy:
            await self._halt("user_stop", STOPPED, tell=True)
        elif stops_at_once(words):
            self.operator.lock(STOPPED)

    def _close_soon(self, *, again: bool = False) -> None:
        """The model has begun to answer, so the user's sentence is over; the rest of its text may still be on the way."""
        if not self._sentence_open or (self._closing is not None and not again):
            return
        if self._closing is not None:
            self._closing.cancel()

        async def later() -> None:
            await asyncio.sleep(SENTENCE_OPEN_S)
            self._closing = None
            await self._close_sentence()
        self._closing = asyncio.create_task(later())

    async def _close_sentence(self) -> None:
        if self._closing is not None:
            self._closing.cancel()
            self._closing = None
        if self._sentence_open:
            words, self._sentence, self._sentence_open = self._sentence.strip(), "", False
            await self.shell.emit("live.transcript", role="user", text=words, final=True)

    # --- the model's words ---
    async def _says(self, piece: str) -> None:
        if self._mute:
            return
        self._saying += piece
        ends = [m.end() for m in _SENTENCE_END.finditer(self._saying)]
        if ends and ends[-1] >= SPEAK_AT:
            whole, self._saying = self._saying[:ends[-1]], self._saying[ends[-1]:]
            await self._say(whole)

    async def _finish_saying(self) -> None:
        text, self._saying = self._saying, ""
        await self._say(text)

    async def _say(self, text: str) -> None:
        if text.strip():
            self._last_said = text.strip()
            self._question = self._last_said.endswith(("？", "?"))
            await self.shell.emit("say", text=self._last_said)

    @property
    def _waits_for_user(self) -> bool:
        return self.operator.asking or self._question

    # --- its calls ---
    async def _work(self) -> None:
        while True:
            number, calls = await self._rows.get()
            self._row = asyncio.create_task(self.operator.answer([_call(c) for c in calls]))
            try:
                await self.shell.label("Working", detail="Planning" if calls[0].get("name") == "think" else "Action")
                answers = (await asyncio.gather(self._row, return_exceptions=True))[0]
                if isinstance(answers, asyncio.CancelledError):
                    answers = [{"status": "cancelled", "detail": self._why, "done": self.operator.done_lately}] * len(calls)
                elif isinstance(answers, BaseException):
                    self.shell.log("error", stage="operator", message=f"{type(answers).__name__}: {answers}"[:300])
                    answers = [{"status": "failed", "detail": "本机出错，这一步可能没有做；看画面确认"}] * len(calls)
                self._note_trouble()
                landed, self.operator.hands.landed = self.operator.hands.landed, None
                if self._rows.empty():
                    self._look_ahead()
                # the picture comes before the answer, so that the next step can be decided by it
                if landed is not None:
                    await self._show_landing(landed)
                elif self._rows.empty():
                    await self._show(self.shell.frame(), every=0.0)
                await self._reply(number, calls, answers)
            except Exception as exc:  # noqa: BLE001 - the next calls must still be answered
                self.shell.log("error", stage="operator", message=f"{type(exc).__name__}: {exc}"[:300])
            finally:
                self._row = None

    async def _reply(self, number: int, calls: list[dict[str, Any]], answers: list[dict[str, Any]]) -> None:
        replies = [{"id": c.get("id"), "name": c.get("name"), "response": a} for c, a in zip(calls, answers, strict=True) if c.get("id") not in self._dropped]
        self._dropped -= {c.get("id") for c in calls}
        if not replies:
            return
        self._need_at = self._asked_at = time.monotonic()
        if number != self.line.number or not await self.line.send({"toolResponse": {"functionResponses": replies}}):
            self._broken_off = number
            if self.line.up:
                await self._take_up()
            elif self.operator.busy and not self.operator.locked:
                self.line.start()
        elif self.operator.busy:
            self._nudge_in(REPLY_MOST_S)

    async def _take_up(self) -> None:
        """The line broke while a step was being done: its answer is told on the new one, in words."""
        self._broken_off = None
        if self.operator.busy and not self.operator.locked:
            now = await self.reader.read()
            window = f"\n{SCREEN_IS}\n{now.app}｜{now.title}\n{told(None, now, TEXT_LIMIT, whole=True)}" if now is not None and now.window else ""
            await self._ask(f"{GO_ON}\n连接断过。任务：{self.operator.goal}\n已经做了：{self.operator.done_lately}{window}")

    # --- a task goes on, ends, is stopped ---
    async def _turn_over(self) -> None:
        if self.line.leaving and self._row is None and self._rows.empty():
            await self.line.renew()
        if self._row is not None or not self._rows.empty():
            return
        if self.operator.busy and not self._waits_for_user and not self.operator.locked:
            self._nudge_in(NUDGE_AFTER_S)
        elif not self.operator.busy or self._waits_for_user:
            await self._at_rest()

    def _nudge_in(self, seconds: float) -> None:
        self._no_nudge()
        self._nudge = asyncio.create_task(self._go_on(seconds))

    async def _go_on(self, seconds: float) -> None:
        """The model has fallen silent in the middle of a task."""
        await asyncio.sleep(seconds)
        self._nudge = None
        if not self.operator.busy or self.operator.locked or self._waits_for_user or self._sentence_open or self._row is not None:
            return
        if self._nudges >= NUDGES_MOST:
            await self.operator.end("failed", "模型没有继续，任务停在这里。说“继续”可以接着做。")
            return
        self._nudges += 1
        self.shell.log("live.nudge", number=self._nudges)
        await self._ask(GO_ON)

    def _no_nudge(self) -> None:
        if self._nudge is not None:
            self._nudge.cancel()
            self._nudge = None

    async def _interrupt(self, why: str) -> None:
        """Ends the step that is being done and what was to follow it. The task itself goes on."""
        self._no_nudge()
        self._why = why
        while not self._rows.empty():
            number, calls = self._rows.get_nowait()
            await self._reply(number, calls, [{"status": "cancelled", "detail": why}] * len(calls))
        row = self._row
        if row is not None:
            row.cancel()
            while self._row is row:  # until its calls have been answered
                await asyncio.sleep(0.01)

    async def _halt(self, reason: str, why: str, *, tell: bool) -> None:
        """Stop: nothing more is done until the user speaks again."""
        was_busy = self.busy
        self.operator.lock(why)
        await self._interrupt(why)
        self._mute, self._saying = True, ""
        self.shell.log("operator.stopped", reason=reason, during_task=was_busy)
        await self.operator.end("stopped", "")
        if tell and was_busy:
            await self.shell.emit("say", text="你在用鼠标或键盘，我先停下。说“继续”就接着做。" if reason == "takeover" else "已停下。说“继续”就接着做。")
        await self._at_rest()

    def _touched(self, what: str) -> None:
        """The user has clicked, scrolled or pressed a key somewhere else than on our bar."""
        if self.busy and not self.operator.locked and not self._waits_for_user:
            self.shell.log("operator.takeover", by=what)
            self.operator.lock(TAKEN)  # at once, before the next step can begin
            self._in_background(self._halt("takeover", TAKEN, tell=True))

    def _in_background(self, work: Awaitable[None]) -> None:
        task = asyncio.ensure_future(work)
        self._others.add(task)
        task.add_done_callback(self._others.discard)

    async def _at_rest(self) -> None:
        await self.shell.label("Listening" if self.shell.listening() else "Idle")

    async def _opened(self, goal: str) -> None:
        await self.shell.open_task(goal or "（听到的话还没有文字）")

    async def _closed(self, outcome: str, summary: str) -> None:
        self._no_nudge()
        if outcome != "stopped":
            await self._finish_saying()
            if summary and summary != self._last_said:
                await self._say(summary)
            self._last_said, self._mute = "", True  # the summary is the last word: the same is not said twice
        await self.shell.close_task(outcome, outcome)
        await self._at_rest()

    async def _doing(self, what: str, text: str) -> None:
        await self.shell.emit("agent.doing", what=what, text=text)

    # --- thinking ---
    async def _think(self, q: Question) -> str:
        recent = "\n".join(f"- {r}" for r in q.recent) or "（还没有）"
        asked = f"用户要的：{q.goal}\n现在要决定的事：{q.question}\n\n当前窗口：{q.window}\n可读文本：\n{q.text}\n\n最近的动作：\n{recent}"
        frame = self.shell.frame()
        small = await asyncio.to_thread(SkyDiveRuntime._downscale_frame, frame, PICTURE_EDGE) if frame is not None else None
        return await self.adviser.ask(ADVISER, asked, small)

    async def _look_closely(self, system: str, question: str, frame: ScreenFrame, call: str, form: dict[str, Any]) -> str:
        small = await asyncio.to_thread(SkyDiveRuntime._downscale_frame, frame, PICTURE_EDGE)
        return await asyncio.wait_for(self.adviser.ask(system, question, small, call=call, form=form), LOOK_MOST_S)

    async def _find(self, wanted: Wanted, reading: Reading) -> Spot:
        """Where something is that only the picture shows: by the words on it, else by its looks, else where the live model has seen it."""
        what, frame, start = wanted.what, self.shell.frame(), time.perf_counter()
        if frame is None:
            raise BadStep("现在没有画面，找不到没有名称的东西")

        def note(spot: Spot, by: str) -> None:
            self.shell.log("operator.find", what=what, words=wanted.words, found=spot.found, x=spot.x, y=spot.y, seen=spot.what, risk=spot.risk, by=by, remembered=by == "memory",
                           ms=round((time.perf_counter() - start) * 1000, 1))
        if (known := await asyncio.to_thread(self._places.recall, reading.window, what, frame)) is not None:
            note(known, "memory")
            return known
        by, spot = "words", await self._by_words(wanted, frame) if wanted.words else None
        if spot is None and self.adviser is not None:
            by, spot = "looks", await self._by_looks(what, reading, frame)
        if spot is None:
            by, spot = "own", self._where_it_said(wanted)
        note(spot, by)
        if spot.found and by != "own":
            at = round(spot.x / 1000 * (frame.width - 1)), round(spot.y / 1000 * (frame.height - 1))
            self._keep(await asyncio.to_thread(_marked, frame, at), "found")
            await asyncio.to_thread(self._places.remember, reading.window, what, frame, spot)
        return spot

    async def _by_words(self, wanted: Wanted, now: ScreenFrame) -> Spot | None:
        """The small local model looks in the picture that it has read already; is the place another by now, in the newest one."""
        pointer, seen = self._pointing.pointer, self._pointing.seen(AHEAD_MOST_S)
        if pointer is None:
            return None
        for frame in (now,) if seen is None or seen.jpeg_bytes == now.jpeg_bytes else (seen, now):
            own = pixel_of(*wanted.at, (frame.width, frame.height)) if wanted.at is not None else None
            place = thousandths_of(await self._pointing.settled(pointer, wanted.words, frame, own), (frame.width, frame.height))
            if place is None:
                continue
            spot = Spot(True, *place, f"写着“{wanted.words}”", read=True)
            if frame is now or await asyncio.to_thread(still_there, spot, frame, now):
                return spot
        return None

    @staticmethod
    def _where_it_said(wanted: Wanted) -> Spot:
        """No other model has found it: the place of the live one is taken, as that of the other models is."""
        if wanted.at is None:
            raise BadStep((f"画面里没有读到“{wanted.words}”" if wanted.words else "它没有名称，上面也没有字") + "，要写 x、y：它的中心在画面里的位置，0 到 1000")
        return Spot(True, *wanted.at)

    async def _by_looks(self, what: str, reading: Reading, frame: ScreenFrame) -> Spot:
        """The second model in the cloud looks closely."""
        try:
            spot = spot_of(await self._look_closely(FINDER, f"要操作的：{what}\n用户要的：{self.operator.goal}\n窗口：{reading.app}｜{reading.title}", frame, "find", SPOT_FORM))
        except (NoAdvice, TimeoutError, ValueError, KeyError, TypeError) as exc:
            self.shell.log("error", stage="find", message=f"{type(exc).__name__}: {exc}"[:300])
            if isinstance(exc, NoAdvice) and exc.spent:
                await self._tell_spent()
                raise BadStep("看图找位置的模型用不了：用户的 Google 账户花费到了上限。不要再找没有名称的东西；能用按键或名称就用，不能就用 failed 结束，并说明是这个原因") from None
            raise BadStep("这一次没能在画面里找它的位置，可以再试一次，或者改用按键") from None
        self._spent = False
        return spot

    async def _tell_spent(self) -> None:
        if not self._spent:
            self._spent = True
            await self.shell.emit("error", code="gemini", message=f"{self.shell.llm().thinker} 用不了：Google 项目这个月的花费到了上限，要在 Google AI Studio 里调高")

    async def _check(self, goal: str, recent: tuple[str, ...]) -> tuple[bool, str]:
        frame = self.shell.frame()
        if frame is None:
            return True, ""
        self._keep(frame, "checked")
        done = "\n".join(f"- {r}" for r in recent) or "（没有）"
        return check_of(await self._look_closely(CHECKER, f"用户要的：{goal}\n做过的动作：\n{done}", frame, "check", CHECK_FORM))

    # --- the log ---
    def _note_trouble(self) -> None:
        """When windows cannot be read, or the user's hand on the mouse cannot be noticed, the work goes on, but not in silence."""
        for part in (self.reader, self.takeover):
            trouble = getattr(part, "trouble", "")
            if trouble and trouble not in self._troubles:
                self._troubles.add(trouble)
                self.shell.log("error", stage=type(part).__name__, message=trouble)

    def _note_usage(self, usage: dict[str, Any]) -> None:
        cfg = self.shell.llm()
        self._note(usage, "live", cfg.model, {})

    def _note_thinking(self, record: dict[str, Any]) -> None:
        rest = {k: v for k, v in record.items() if k not in ("usage", "model", "call")}
        usage = record["usage"]
        # this service names the answer's tokens differently
        self._note({**usage, "responseTokenCount": usage.get("candidatesTokenCount") or 0, "responseTokensDetails": usage.get("candidatesTokensDetails") or []},
                   record["call"], record["model"], rest)

    def _note(self, usage: dict[str, Any], call: str, model: str, more: dict[str, Any]) -> None:
        count = {"in": int(usage.get("promptTokenCount") or 0), "cached": int(usage.get("cachedContentTokenCount") or 0),
                 "out": int(usage.get("responseTokenCount") or 0), "thinking": int(usage.get("thoughtsTokenCount") or 0)}
        self.shell.log("model.call", call=call, model=model, base_url=self.shell.llm().base_url, **more, tokens=count,
                       kinds={k: usage.get(k) for k in ("promptTokensDetails", "responseTokensDetails") if usage.get(k)}, cost=live_cost(usage, self.shell.prices().get(model)))
