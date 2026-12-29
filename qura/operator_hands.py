"""Carries out one step and waits until its result can be seen: in the text of the window, or else in the picture.

Every click and key goes through `execute`, the way of all models, so the boundaries that hold there (private programs) hold here too.
The times to wait are Qura's (github.com/buuzzy/Qura, Apache 2.0).
"""
from __future__ import annotations

import asyncio
import io
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from skydive_agent.actions.windows_executor import expect_synthetic_esc
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame

from . import windows_text
from .operator_rules import sends
from .operator_steps import CLICKS, DIRECTIONS, HOLD_MOST_MS, HOLD_MS, SCROLL_PIXELS, WAIT_MOST_MS, BadStep, Outcome, Place, Step
from .screen_text import SLIDER, WRITABLE, Control, Found, Reading, bare, find

POLL_S = 0.09
QUIET_S = 0.28  # so long nothing more has changed: it is done
STILL_S = 0.75  # so long nothing has changed at all: nothing will
NEXT_KEY_S = 0.06  # between keys that were decided together, where no text can tell what came of each
PICTURE_LATE_S = 0.12  # a picture that arrives sooner after a key may have been taken before it
SETTLE_MOST_S = 3.2
OPEN_MOST_S = 8.0
MENU_MOST_S = 2.0
DIFFERENT_PIXELS = 24  # more than a cursor that blinks, in the picture made smaller

Execute = Callable[[ActionCommand, ScreenFrame | None], Awaitable[ActionResult]]


class Reader(Protocol):
    async def read(self) -> Reading | None: ...
    async def value_of(self, control: Control) -> str | None: ...
    async def has_selection(self, control: Control) -> bool: ...
    async def slide(self, control: Control, value: float) -> float | None: ...


def pictures_differ(before: ScreenFrame | None, after: ScreenFrame | None) -> bool:
    if before is None or after is None or before.jpeg_bytes == after.jpeg_bytes:
        return False
    import numpy as np
    from PIL import Image

    def small(frame: ScreenFrame) -> Any:
        with Image.open(io.BytesIO(frame.jpeg_bytes)) as image:
            image.draft("L", (960, 540))
            return np.asarray(image.convert("L").resize((960, 540)), dtype=np.int16)

    return int(np.count_nonzero(np.abs(small(before) - small(after)) > 28)) > DIFFERENT_PIXELS


class Hands:
    def __init__(self, reader: Reader, execute: Execute, frame: Callable[[], ScreenFrame | None], screen: Callable[[], tuple[int, int]], *,
                 window_at: Callable[[int, int], int] = windows_text.window_at, is_ours: Callable[[int], bool] = windows_text.is_ours,
                 to_front: Callable[[int], None] | None = None, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.reader, self._execute, self._frame, self.screen = reader, execute, frame, screen
        self._window_at, self._is_ours, self._to_front, self._sleep, self._clock = window_at, is_ours, to_front, sleep, clock
        self.last: Reading | None = None  # what the model knows of the window
        self.landed: Place | None = None  # where the last step put the pointer, as a place in the picture
        self._keys_follow: Callable[[], bool] = lambda: False

    async def look(self) -> Reading:
        """The window as it is now; the last known one if it cannot be read."""
        return await self.reader.read() or self.last or Reading()

    async def do(self, step: Step, before: Reading, *, keys_follow: Callable[[], bool] = lambda: False) -> Outcome:
        """`keys_follow`: is the next step a key, decided without waiting for the result of this one?"""
        if before.private and step.action not in ("open_app", "open_url", "wait", "inspect"):
            return Outcome("failed", "前台窗口只属于用户，不读取也不操作；先打开别的应用，或告诉用户", before)
        way = {"open_app": self._open, "open_url": self._open, "type": self._type, "press": self._press, "menu": self._menu, "scroll": self._scroll, "drag": self._drag,
               "long_press": self._long_press, "slide": self._slide, "wait": self._wait, "inspect": self._inspect, **dict.fromkeys(CLICKS, self._click)}[step.action]
        self.landed, self._keys_follow = None, keys_follow
        try:
            return await way(step, before)
        except BadStep as no:
            return Outcome("failed", str(no), await self.look())

    # --- finding ---
    def named(self, step: Step, reading: Reading) -> Control | None:
        """What a step would press, for the question whether the user has to be asked."""
        if step.action == "menu":
            return None
        return find(reading, step.target, nth=step.nth, at=step.at).control if step.target else self._under(reading, step.at)

    @staticmethod
    def _under(reading: Reading, at: Place | None) -> Control | None:
        """The smallest control at this place: a click by the picture is held to the same rules as one by name."""
        if at is None:
            return None
        there = [c for c in reading.controls if c.rect[0] <= at[0] < c.rect[2] and c.rect[1] <= at[1] < c.rect[3]]
        return min(there, key=lambda c: (c.rect[2] - c.rect[0]) * (c.rect[3] - c.rect[1]), default=None)

    def _spot(self, reading: Reading, target: str, nth: int | None, at: Place | None, kinds: frozenset[str] | None = None) -> tuple[Control | None, Place]:
        found = Found()
        if target:
            found = find(reading, target, nth=nth, at=at, kinds=kinds)
            if found.control is None and kinds is not None and not found.many:
                found = find(reading, target, nth=nth, at=at)
        if found.control is not None:
            if "禁用" in found.control.flags:
                raise BadStep(f"“{target}”现在是禁用的，点了没有用；先满足它的条件")
            place = found.control.middle
            self._free(place, reading)
            return found.control, place
        if found.many and at is None:
            raise BadStep(f"叫“{target}”的有 {found.many} 个，用 nth 说明第几个（从 1 数）")
        if at is None:
            hint = f"；相近的有：{'、'.join(found.near)}" if found.near else ""
            raise BadStep(f"可读文本里没有“{target}”{hint}。照抄可读文本里的名称；画面里看得见但没有名称的东西，加上 x、y（0–1000）")
        self._free(at, None)
        return None, at

    def _free(self, place: Place, reading: Reading | None) -> None:
        window = self._window_at(*place)
        if window and self._is_ours(window):
            raise BadStep("这个位置被我们自己的小条挡住了，先滚动，或换一个目标")
        if window and reading is not None and reading.windows and window not in reading.windows:
            raise BadStep("这个目标被别的窗口挡住了")

    # --- doing ---
    def _at(self, place: Place) -> tuple[tuple[int, int], ScreenFrame]:
        """A place on the screen as a place in the picture, which is what the hands are told."""
        wide, high = self.screen()
        frame = self._frame() or ScreenFrame(jpeg_bytes=b"", width=wide, height=high)
        return (round(place[0] * (frame.width - 1) / max(1, wide - 1)), round(place[1] * (frame.height - 1) / max(1, high - 1))), frame

    async def _send(self, verb: str, args: dict[str, Any], frame: ScreenFrame | None = None) -> None:
        shown = " ".join(str(v) for v in args.values())
        result = await self._execute(ActionCommand(verb=verb, args=args, raw=f"{verb} {shown}"), frame or self._frame())
        if not result.ok:
            raise BadStep(f"没有做成：{result.error or '没有回应'}")

    async def _press_at(self, verb: str, place: Place) -> None:
        (x, y), frame = self._at(place)
        await self._send(verb, {"x": x, "y": y}, frame)
        self.landed = (x, y)

    async def _keys(self, keys: tuple[str, ...]) -> None:
        if "esc" in keys:
            expect_synthetic_esc()
        await self._send("hotkey" if len(keys) > 1 else "press", {"keys": list(keys)})

    async def _keyboard_to(self, reading: Reading) -> None:
        """Keys go to the window with the keyboard. After typing to us that is our bar, so the window that is worked in is brought forward."""
        if self._to_front is not None and reading.window:
            await asyncio.to_thread(self._to_front, reading.window)

    # --- what has come of it ---
    async def _settle(self, before: Reading, *, most: float = SETTLE_MOST_S, still: float = STILL_S) -> Reading:
        start = self._clock()
        now, moved = before, None
        while True:
            await self._sleep(POLL_S)
            new, at = await self.reader.read() or now, self._clock()
            if new.calm != now.calm or (moved is None and new.state != before.state):
                moved = at
            now = new
            if now.private or at - start >= most or (at - moved >= QUIET_S if moved is not None else at - start >= still):
                return now

    async def _result(self, before: Reading, picture: ScreenFrame | None, *, field: Control | None = None, most: float = SETTLE_MOST_S, still: float = STILL_S) -> Outcome:
        now = await self._settle(before, most=most, still=still)
        if now.window != before.window:
            return Outcome("changed", "换到了另一个窗口", now)
        if now.state != before.state:
            return Outcome("changed", "", now)
        focus = now.focus
        if focus is not None and (before.focus is None or focus.rect != before.focus.rect or (field is not None and focus.rect == field.rect)):
            return Outcome("focused", f"光标在“{focus.shown or focus.kind}”里", now)
        if await asyncio.to_thread(pictures_differ, picture, self._frame()):
            return Outcome("visual", "文字没变，画面变了，看画面确认", now)
        return Outcome("unchanged", "文字和画面都没有变化，这一步可能没有生效", now)

    # --- the steps ---
    async def _click(self, step: Step, before: Reading) -> Outcome:
        control, place = self._spot(before, step.target, step.nth, step.at)
        picture = self._frame()
        await self._press_at(step.action, place)
        return await self._result(before, picture, field=control if control is not None and control.kind in WRITABLE else None)

    async def _type(self, step: Step, before: Reading) -> Outcome:
        picture, field = self._frame(), before.focus
        if step.target or step.at is not None:
            field, place = self._spot(before, step.target, step.nth, step.at, WRITABLE)
            if field is not None and field.password:
                raise BadStep("这是密码框，密码由用户自己输入")
            before, field = await self._into(field, place, before)
        elif field is not None and field.password:
            raise BadStep("光标在密码框里，密码由用户自己输入")
        else:
            await self._keyboard_to(before)
        text = step.text.replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in text and sends(before):
            await self._lines(text)  # Enter would send what is there so far
        else:
            await self._send("type", {"text": text})
        outcome = await self._result(before, picture)
        return await self._checked(outcome, field, text)

    async def _into(self, field: Control | None, place: Place, before: Reading) -> tuple[Reading, Control | None]:
        """The cursor goes to the end of the field; what is marked in it stays marked, so that it is replaced."""
        if field is not None and field.focused:
            await self._keyboard_to(before)
            if await self.reader.has_selection(field):
                return before, field
        else:
            await self._press_at("click", place)
            await self._sleep(0.12)
        if field is not None and await self.reader.value_of(field):
            await self._keys(("ctrl", "end"))
        now = await self.look()
        return (now, now.focus or field) if now.window == before.window else (now, field)

    async def _lines(self, text: str) -> None:
        for i, line in enumerate(text.rstrip("\n").split("\n")):
            if i:
                await self._keys(("shift", "enter"))
            if line:
                await self._send("type", {"text": line})

    async def _checked(self, outcome: Outcome, field: Control | None, text: str) -> Outcome:
        """Is the text really in the field?"""
        value = await self.reader.value_of(field) if field is not None else None
        if value is None:
            return outcome
        if "".join(text.split()) in "".join(value.split()):
            return Outcome("changed", "已核对：文字在输入框里", outcome.reading)
        if outcome.seen != "changed":
            return Outcome("failed", f"输入框里没有这段文字，现在是“{value[:200]}”", outcome.reading)
        return Outcome("changed", f"输入框现在是“{value[:200]}”，和输入的不完全一样，核对一下", outcome.reading)

    async def _press(self, step: Step, before: Reading) -> Outcome:
        picture, pressed = self._frame(), time.time()
        await self._keyboard_to(before)
        await self._keys(step.keys)
        return await self._result(before, picture) if before.controls else await self._seen(before, picture, pressed)

    async def _seen(self, before: Reading, picture: ScreenFrame | None, pressed: float) -> Outcome:
        """After a key where there is no text to watch: a new picture is all there is to wait for, and not even that when more keys follow."""
        end, after = self._clock() + STILL_S, picture
        await self._sleep(NEXT_KEY_S)
        while not (follow := self._keys_follow()) and self._clock() < end:
            after = self._frame()
            if after is not None and after.ts >= pressed + PICTURE_LATE_S and await asyncio.to_thread(pictures_differ, picture, after):
                break
            await self._sleep(NEXT_KEY_S)
        now = await self.look()
        if now.window != before.window:
            return Outcome("changed", "换到了另一个窗口", now)
        if now.state != before.state:
            return Outcome("changed", "", now)
        if follow:
            return Outcome("visual", "已经按下，接着按下一个", now)
        differs = await asyncio.to_thread(pictures_differ, picture, after)
        return Outcome("visual", "画面变了，看画面确认", now) if differs else Outcome("unchanged", "画面没有变化，这一步可能没有生效", now)

    async def _menu(self, step: Step, before: Reading) -> Outcome:
        """`文件 > 另存为`: one level after the other, each one as soon as it is there."""
        levels, now, picture = [p.strip() for p in step.target.replace("＞", ">").replace("→", ">").split(">") if p.strip()], before, self._frame()
        for i, level in enumerate(levels):
            end = self._clock() + (MENU_MOST_S if i else 0)
            while find(now, level).control is None and self._clock() < end:
                await self._sleep(POLL_S)
                now = await self.look()
            control, place = self._spot(now, level, None, None)
            if i + 1 < len(levels) and control is not None and "展开" in control.flags:
                continue
            await self._press_at("click", place)
        return await self._result(before, picture)

    async def _open(self, step: Step, before: Reading) -> Outcome:
        name, picture = step.text or step.target, self._frame()
        if step.action == "open_app" and bare(name) and bare(name) in (bare(before.title), bare(before.app.removesuffix(".exe"))):
            return Outcome("satisfied", "它已经在最前面", before, whole=True)
        await self._send(step.action, {"text": name})
        outcome = await self._result(before, picture, most=OPEN_MOST_S, still=OPEN_MOST_S / 2)
        return Outcome(outcome.seen, outcome.detail, outcome.reading, whole=True)

    async def _scroll(self, step: Step, before: Reading) -> Outcome:
        if step.target or step.at is not None:
            _, place = self._spot(before, step.target, step.nth, step.at)
        else:
            wide, high = self.screen()
            place = before.focus.middle if before.focus is not None and before.focus.kind == "文档" else (wide // 2, high // 2)
            self._free(place, None)
        picture, (x, y), frame = self._frame(), *self._at(place)
        across, down = DIRECTIONS[step.direction]
        await self._send("scroll", {"x": x, "y": y, "dx": across * SCROLL_PIXELS * step.amount, "dy": down * SCROLL_PIXELS * step.amount}, frame)
        return await self._result(before, picture)

    async def _drag(self, step: Step, before: Reading) -> Outcome:
        _, start = self._spot(before, step.target, step.nth, step.at)
        _, end = self._spot(before, step.destination, None, step.to)
        await self._drag_between(start, end)
        return await self._gesture(before)

    async def _drag_between(self, start: Place, end: Place) -> None:
        (x1, y1), frame = self._at(start)
        (x2, y2), _ = self._at(end)
        await self._send("drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2}, frame)
        self.landed = (x2, y2)

    async def _long_press(self, step: Step, before: Reading) -> Outcome:
        _, place = self._spot(before, step.target, step.nth, step.at)
        try:
            await self._press_at("mouse_down", place)
            await self._sleep(min(HOLD_MOST_MS, max(200, step.ms or HOLD_MS)) / 1000)
        finally:  # also when the user stops it: a button that stays down would be the user's problem
            await asyncio.shield(self._press_at("mouse_up", place))
        return await self._gesture(before)

    async def _gesture(self, before: Reading) -> Outcome:
        now = await self._settle(before)
        return Outcome("changed", "", now) if now.state != before.state else Outcome("visual", "动作已经发出，文字证明不了结果，看画面确认", now)

    async def _slide(self, step: Step, before: Reading) -> Outcome:
        control, place = self._spot(before, step.target, step.nth, step.at, frozenset({SLIDER}))
        want = step.value
        if control is None or control.span is None or want is None:
            raise BadStep("这不是能读出数值的滑杆，用 drag 拖它")
        now, least, most = control.span
        if not least <= want <= most:
            raise BadStep(f"这个滑杆只能从 {least:g} 到 {most:g}")
        near = max((most - least) / 200, 1e-6)
        if abs(now - want) <= near:
            return Outcome("satisfied", f"已经是 {now:g}", before)
        got = await self.reader.slide(control, want)
        if got is None or abs(got - want) > near:  # it cannot be set, or takes no notice: with the mouse
            left, top, right, bottom = control.rect
            upright = bottom - top > right - left
            share = (want - least) / ((most - least) or 1)
            to = (place[0], round(bottom - share * (bottom - top))) if upright else (round(left + share * (right - left)), place[1])
            part = (now - least) / ((most - least) or 1)
            grip = (place[0], round(bottom - part * (bottom - top))) if upright else (round(left + part * (right - left)), place[1])
            await self._drag_between(grip, to)
        reading = await self._settle(before)
        again = find(reading, step.target, nth=step.nth, kinds=frozenset({SLIDER})).control if step.target else self._under(reading, step.at)
        if again is None or again.span is None:
            return Outcome("visual", "滑杆已经动过，读不出现在的数值，看画面确认", reading)
        reached = abs(again.span[0] - want) <= max(near, (most - least) / 50)
        return Outcome("changed" if again.span[0] != now else "unchanged", f"滑杆现在是 {again.span[0]:g}" + ("" if reached else f"，还没到 {want:g}"), reading)

    async def _wait(self, step: Step, before: Reading) -> Outcome:
        """Until something is different from what the model knows, not from what is there now: it may have changed already."""
        known, picture, end = self.last or before, self._frame(), self._clock() + min(WAIT_MOST_MS, step.ms or WAIT_MOST_MS) / 1000
        now = before
        while now.state == known.state and self._clock() < end:
            await self._sleep(POLL_S * 2)
            now = await self.look()
        if now.state != known.state:
            return Outcome("changed", "", await self._settle(now, still=QUIET_S))
        differs = await asyncio.to_thread(pictures_differ, picture, self._frame())
        return Outcome("visual", "文字没变，画面变了", now) if differs else Outcome("unchanged", "等的这段时间没有变化", now)

    async def _inspect(self, step: Step, before: Reading) -> Outcome:
        return Outcome("satisfied", "只读，没有操作", before, whole=True)
