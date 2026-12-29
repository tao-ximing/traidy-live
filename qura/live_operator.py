"""The rules between a live model and the hands: what is done, what is refused, what the user is asked first, and when a task is over.

The model decides alone whether to answer, to act or to think (`operator_words.py`). This part knows no model and no network: it gets the
calls of one message, answers each of them, and keeps the state of the task.
"""
from __future__ import annotations

import asyncio
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from skydive_agent.agent.said import means_go_on

from .operator_aim import Seek, aimed, is_nameless
from .operator_hands import Hands
from .operator_rules import command_needs_leave, confirms, keys_need_leave, needs_leave, says_no
from .operator_steps import CLICKS, BadStep, Outcome, Step, read_step
from .screen_text import Reading, told

TEXT_LIMIT, INSPECT_LIMIT = 3000, 6000
FAILS_MOST = 2  # the same step is refused after so many times without effect
STEPS_MOST = 300
RECENT = 10
QUESTION_LONGEST = 400
SUMMARY_LONGEST = 300
YES_COVERS = 3
CHECKS_MOST = 2  # so often a "completed" is held against the picture
WORDS_QUIET_S, WORDS_MOST_S = 0.5, 2.0  # the text of what was said comes a little after the model has understood it

Say = Callable[..., Awaitable[None]]


@dataclass(frozen=True)
class Call:
    name: str
    args: Mapping[str, Any]


@dataclass(frozen=True)
class Question:
    """What the adviser gets."""
    question: str
    goal: str
    window: str
    text: str
    recent: tuple[str, ...]


@dataclass(frozen=True)
class Held:
    """A step that waits for the user's word."""
    signature: tuple[Any, ...]
    name: str
    words: int  # how often the user had spoken when it was held


@dataclass
class Task:
    steps: int = 0
    useless: Counter[Any] = field(default_factory=Counter)
    recent: tuple[str, ...] = ()
    last: str = ""  # what came of the last step that did something
    questions: int = 0
    checks: int = 0
    looked: bool = False  # something was looked for in the picture by its looks, and pressed: that may have been the wrong thing
    agreed_until: int = 0  # up to this step a dialog that asks "are you sure" is covered by the user's yes


class LiveOperator:
    def __init__(self, hands: Hands, *, think: Callable[[Question], Awaitable[str]] | None, command: Callable[[str], Awaitable[tuple[bool, str]]] | None,
                 doing: Say, log: Callable[..., None], opened: Callable[[str], Awaitable[None]], closed: Callable[[str, str], Awaitable[None]],
                 seek: Seek | None = None, check: Callable[[str, tuple[str, ...]], Awaitable[tuple[bool, str]]] | None = None,
                 waiting: Callable[[], Call | None] = lambda: None) -> None:
        """`seek` finds in the picture what has no name; `check` tells from the picture whether the goal is reached; `waiting` is the
        first call of the next message, if that is here already."""
        self._seek, self._check, self._waiting = seek, check, waiting
        self._rest: Sequence[Call] = ()  # of the message that is being worked off
        self.hands, self._think, self._command = hands, think, command
        self._doing, self._log, self._opened, self._closed = doing, log, opened, closed
        self.task: Task | None = None
        self.locked = ""  # why nothing is done until the user speaks again
        self._said: tuple[str, ...] = ()  # what the user has said since the last task was over
        self._before: tuple[str, ...] = ()  # and before that: what "go on" means
        self._over, self._words, self._heard_at = True, 0, 0.0
        self._held: Held | None = None

    # --- the user ---
    def heard(self, words: str, *, new: bool = True) -> None:
        """The user has said or typed something: what was stopped may go on, what was held may be answered. While a sentence is being
        spoken it comes several times, each time longer; only the first is `new`."""
        self.locked, self._heard_at = "", time.monotonic()
        if not new and self._said:
            self._said = (*self._said[:-1], words)
            return
        self._words += 1
        if self._over:
            self._before, self._said = self._said, ()
            self._over = False
        self._said = (*self._said, words)[-RECENT:]

    @property
    def goal(self) -> str:
        goes_on = len(self._said) == 1 and means_go_on(self._said[0].strip())
        return "\n".join((*self._before, *self._said) if goes_on else self._said)

    def lock(self, why: str) -> None:
        self.locked, self._held = why, None

    @property
    def done_lately(self) -> str:
        return "；".join(self.task.recent[-3:]) if self.task else ""

    @property
    def busy(self) -> bool:
        return self.task is not None

    @property
    def asking(self) -> bool:
        """The user has been asked and has not answered yet."""
        return self._held is not None and self._held.words == self._words

    async def end(self, outcome: str, summary: str = "") -> None:
        task, self.task = self.task, None
        if task is not None:
            self._over = True
            self._log("operator.end", outcome=outcome, summary=summary, steps=task.steps, goal=self.goal)
            await self._closed(outcome, summary)

    # --- the calls of one message ---
    async def answer(self, calls: Sequence[Call]) -> list[dict[str, Any]]:
        """One answer for each call. The first step that comes to nothing, or that brings another window, ends the row."""
        answers: list[dict[str, Any]] = []
        stop = ""
        for i, call in enumerate(calls):
            self._rest = calls[i + 1:]
            if stop:
                answers.append({"status": "skipped", "detail": stop})
                continue
            window, start = self.hands.last.window if self.hands.last else 0, time.perf_counter()
            answer = await self._one(call)
            answers.append(answer)
            self._log("operator.call", name=call.name, args=dict(call.args), answer=answer, ms=round((time.perf_counter() - start) * 1000, 1))
            now = self.hands.last.window if self.hands.last else 0
            if answer.get("status") != "ok" or answer.get("observation") == "unchanged":
                stop = "前一步没有成，这一步没做；看过结果再决定"
            elif window and now != window:
                stop = "窗口换了，这一步没做；看过新的窗口再决定"
        return answers

    async def _one(self, call: Call) -> dict[str, Any]:
        if self.locked:
            return {"status": "cancelled", "detail": self.locked}
        if call.name == "finish_task":
            return await self._finish(call.args)
        if self.task is None and call.name in ("desktop_act", "think", "run_command"):
            self.task, self._over = Task(), False
            await self._opened(self.goal)
        if call.name == "desktop_act":
            return await self._act(call.args)
        if call.name == "think" and self._think is not None:
            return await self._advice(str(call.args.get("question") or ""))
        if call.name == "run_command" and self._command is not None:
            return await self._run(str(call.args.get("command") or "").strip())
        return {"status": "refused", "detail": f"没有工具 {call.name}"}

    # --- acting ---
    async def _act(self, args: Mapping[str, Any]) -> dict[str, Any]:
        task = self._now()
        try:
            step = read_step(args, self.hands.screen())
        except BadStep as no:
            return {"status": "refused", "detail": str(no)}
        if task.steps >= STEPS_MOST:
            return {"status": "refused", "detail": f"已经做了 {STEPS_MOST} 步，用 finish_task 结束并如实说明"}
        if task.useless[step.signature] >= FAILS_MOST:
            return {"status": "refused", "detail": f"同一步已经 {FAILS_MOST} 次没有效果，换一种办法"}
        before = await self.hands.look()
        try:
            step, before = await self._aim(step, before)
        except BadStep as no:
            return await self._told(step, before, Outcome("failed", str(no), before))
        if leave := self._leave_for(step, before):
            if not await self._agreed(step.signature):
                return await self._hold(step.signature, leave)
            self._log("operator.allowed", name=leave, words=self._said[-1])
            task.agreed_until = task.steps + YES_COVERS
            before = await self.hands.look()  # the user may have taken a while to answer
        task.steps += 1
        if step.action not in ("open_app", "open_url"):  # the hands tell these themselves
            await self._doing("step", step.shown)
        task.looked = task.looked or bool(step.spotted and not step.read)
        outcome = await self.hands.do(step, before, keys_follow=self._keys_follow)
        return await self._told(step, before, outcome)

    def _keys_follow(self) -> bool:
        """The live model sends keys that belong together at once, but each in a message of its own."""
        call = self._rest[0] if self._rest else self._waiting()
        return not self.locked and call is not None and call.name == "desktop_act" and call.args.get("action") == "press"

    async def _aim(self, step: Step, before: Reading) -> tuple[Step, Reading]:
        """Has a target without a name looked for in the picture. That takes a few seconds, so the window is read again."""
        if self._seek is None:
            return step, before
        nameless = is_nameless(step, before)
        if nameless:
            await self._doing("step", f"在画面里找“{step.target or step.destination}”")
        step = await aimed(step, before, self.hands, self._seek)
        now = await self.hands.look() if nameless else before
        if now.window != before.window:
            raise BadStep("找它的时候窗口换了，没有点；看过新的窗口再决定")
        return step, now

    def _now(self) -> Task:
        if self.task is None:  # stopped while a call was on its way
            self.task = Task()
        return self.task

    def _leave_for(self, step: Step, before: Reading) -> str:
        """What the user has to be asked about before this step; empty when nothing."""
        name = ""
        if step.action in (*CLICKS, "long_press"):
            control = self.hands.named(step, before)
            name = needs_leave(control) if control is not None else needs_leave(None, step.target) or needs_leave(None, step.words)
            if not name and self._now().steps >= self._now().agreed_until:
                name = confirms(control, before)
            if not name and step.risk:
                name = step.spotted or step.target
        elif step.action == "menu":
            name = needs_leave(None, step.target.replace("＞", ">").split(">")[-1])
        elif step.action == "press":
            name = keys_need_leave(step.keys, before)
        return name

    async def _agreed(self, signature: tuple[Any, ...]) -> bool:
        """Has the user spoken since this very step was held? Whether that was a yes the model has understood; a plain no is noticed here too.
        Good for once."""
        held, end = self._held, time.monotonic() + WORDS_MOST_S
        if held is None or held.signature != signature:
            return False
        while (self._words <= held.words or time.monotonic() - self._heard_at < WORDS_QUIET_S) and time.monotonic() < end:
            await asyncio.sleep(0.05)
        if self._words <= held.words or says_no(self._said[-1]):
            return False
        self._held = None
        return True

    async def _hold(self, signature: tuple[Any, ...], name: str) -> dict[str, Any]:
        self._held = Held(signature, name, self._words)
        self._log("operator.held", name=name)
        await self._doing("step", f"等你答应：{name}")
        return {"status": "ask", "observation": "ask", "detail": f"“{name}”收不回来，还没有做。先把对象和内容说清楚，问用户要不要做，然后等他回答；他答应了，再原样做这一步"}

    async def _told(self, step: Step, before: Reading, outcome: Outcome) -> dict[str, Any]:
        task, known = self._now(), self.hands.last
        now = outcome.reading or before
        if step.spotted and outcome.seen != "failed":
            outcome = replace(outcome, detail=f"在画面里找到并操作的是：{step.spotted}" + (f"；{outcome.detail}" if outcome.detail else ""))
        if step.action not in ("wait", "inspect"):
            task.last = outcome.seen
            task.useless[step.signature] = 0 if outcome.good else task.useless[step.signature] + 1
        task.recent = (*task.recent, f"{step.shown} → {outcome.seen}{'：' + outcome.detail if outcome.detail else ''}")[-RECENT:]
        self.hands.last = now
        if outcome.seen == "failed":
            await self._doing("failed", outcome.detail)
        limit = INSPECT_LIMIT if step.action == "inspect" else TEXT_LIMIT
        return {
            "status": "failed" if outcome.seen == "failed" else "ok", "observation": outcome.seen, **({"detail": outcome.detail} if outcome.detail else {}),
            "window": f"{now.app}｜{now.title}" if now.window else "", "text": told(known, now, limit, whole=outcome.whole or outcome.seen == "failed"),
        }

    # --- thinking, commands ---
    async def _advice(self, question: str) -> dict[str, Any]:
        task, now = self._now(), await self.hands.look()
        await self._doing("step", f"想一想：{question[:120]}")
        try:
            advice = await self._think(Question(question[:QUESTION_LONGEST], self.goal, f"{now.app}｜{now.title}", told(None, now, TEXT_LIMIT, whole=True), task.recent))  # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001 - the work goes on without advice
            self._log("operator.no_advice", error=f"{type(exc).__name__}: {exc}"[:300])
            return {"status": "unavailable", "detail": "顾问现在没有回答，自己决定下一步"}
        self.hands.last = now
        task.recent = (*task.recent, f"顾问建议：{advice[:200]}")[-RECENT:]
        await self._doing("plan", advice)
        return {"status": "ok", "advice": advice, "text": told(None, now, TEXT_LIMIT, whole=True)}

    async def _run(self, command: str) -> dict[str, Any]:
        task = self._now()
        if not command:
            return {"status": "refused", "detail": "缺命令"}
        if task.useless[command] >= FAILS_MOST:
            return {"status": "refused", "detail": f"同一条命令已经 {FAILS_MOST} 次没有做成，换一种办法"}
        if task.steps >= STEPS_MOST:
            return {"status": "refused", "detail": f"已经做了 {STEPS_MOST} 步，用 finish_task 结束并如实说明"}
        if leave := command_needs_leave(command):
            if not await self._agreed(("run_command", command)):
                return await self._hold(("run_command", command), leave)
            self._log("operator.allowed", name=leave, words=self._said[-1])
        task.steps += 1
        await self._doing("command", command)
        well, output = await self._command(command)  # type: ignore[misc]
        task.last = "changed" if well else "failed"
        task.useless[command] = 0 if well else task.useless[command] + 1
        task.recent = (*task.recent, f"命令 {command[:120]} → {'做成' if well else '没有做成'}")[-RECENT:]
        return {"status": "ok" if well else "failed", "output": output}

    # --- the end ---
    async def _finish(self, args: Mapping[str, Any]) -> dict[str, Any]:
        status, summary = str(args.get("status") or ""), str(args.get("summary") or "").strip()[:SUMMARY_LONGEST]
        if status not in ("completed", "failed"):
            return {"status": "refused", "detail": "status 只能是 completed 或 failed"}
        if self.task is None:
            await self._closed(status, summary)
            return {"status": "ok"}
        if status == "completed" and self.task.last in ("failed", "unchanged") and self.task.questions < 1:
            self.task.questions += 1
            return {"status": "refused", "detail": "最后一步没有成功或没有效果。先核对结果，或做一步真正有效的；确实做不到就用 failed 如实说明"}
        if status == "completed" and self.task.last == "visual" and self.task.looked and (missing := await self._not_yet(self.task)):
            return {"status": "refused", "detail": f"核对了画面，还没有做到：{missing}。接着做；确实做不到就用 failed 如实说明"}
        await self.end(status, summary)
        return {"status": "ok"}

    async def _not_yet(self, task: Task) -> str:
        """Only the picture can tell what the last step has done, and the live model sees little of it: the other model has a look. That takes
        seconds, so keys alone, which cannot miss, are not checked."""
        if self._check is None or task.checks >= CHECKS_MOST:
            return ""
        task.checks += 1
        await self._doing("step", "看画面核对结果")
        try:
            done, why = await self._check(self.goal, task.recent)
        except Exception as exc:  # noqa: BLE001 - without a verdict the live model is believed
            self._log("operator.no_check", error=f"{type(exc).__name__}: {exc}"[:300])
            return ""
        self._log("operator.check", done=done, why=why)
        return "" if done else why or "画面里看不到结果"
