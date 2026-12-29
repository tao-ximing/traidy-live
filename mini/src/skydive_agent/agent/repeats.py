"""The same action once more, while the screen has not answered the first one yet.

After an action the program waits a fixed moment and takes a picture. A slow page still looks as before in it, so the model does the same
again, and it is done twice. Here such a second one waits: when the screen answers the first, it is left out and the model is shown the new
screen. Only a repetition costs time, and a row of them only once, unless the page has shown itself to be slow. (After FlashCUA, issue 3.)

In the sessions of 2026-12-24 a waiting page was not still: a turning wheel, a button that lights up, up to 0.43 % of the picture. Its answer
was 0.52 % and more, 2 to 4.3 s after the first click."""
from __future__ import annotations

import asyncio
import io
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from enum import Enum

import numpy as np
from PIL import Image

from ..types import ActionCommand, ScreenFrame

ANSWERED = "not repeated: the screen has changed since, perhaps only now in answer to the same action before. Look at the new screenshot"
_SAME_PLACE = 12  # pixels
_LOOK_EVERY = 0.12  # seconds
_DIFFERENT = 25  # of 255, for one pixel
_NOTHING = 30  # changed pixels at half the size: more than a blinking text cursor, less than a digit
_LITTLE = 0.005  # of the picture
_BUTTON = 200, 60  # pixels to each side of a click: what lights up there is the button, not the answer of the page


class Go(Enum):
    NOW = "now"  # it is no repetition, or the screen had answered before the model chose it
    WAITED = "waited"  # nothing more has come from the screen
    LATE = "late"  # the screen has answered only now: it must not be done


@dataclass(frozen=True)
class Acted:
    """The last action that was carried out."""

    step: int
    command: ActionCommand
    before: ScreenFrame | None  # the screen it was chosen on
    at: float
    told: bool = False  # a repetition of it has waited long enough; if the model still wants it, it gets it
    slow: bool = False  # in this row of the same action the screen has answered late

    def held_back(self, now: float, hold_s: float) -> Acted:
        """After a repetition of it was left out because the screen answered late."""
        return replace(self, told=now - self.at >= hold_s, slow=True)


def carried_out(last: Acted | None, step: int, cmd: ActionCommand, before: ScreenFrame | None, now: float, how: Go) -> Acted:
    row = last if last is not None and same_action(last.command, cmd) else None
    slow = row is not None and row.slow
    return Acted(step=step, command=cmd, before=before, at=now, slow=slow, told=not slow and (how is Go.WAITED or row is not None and row.told))


def _near(a: object, b: object) -> bool:
    try:  # a model may write "100" for 100
        return abs(float(a) - float(b)) <= _SAME_PLACE  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return a == b


def same_action(a: ActionCommand, b: ActionCommand) -> bool:
    one, other = {"button": "left", **a.args}, {"button": "left", **b.args}
    if a.verb != b.verb or one.keys() != other.keys():
        return False
    return all(_near(one[k], v) if k in ("x", "y") else one[k] == v for k, v in other.items())


def _grey(frame: ScreenFrame) -> np.ndarray:
    with Image.open(io.BytesIO(frame.jpeg_bytes)) as im:
        half = (max(1, im.width // 2), max(1, im.height // 2))
        im.draft("L", half)
        return np.asarray(im.convert("L").resize(half), dtype=np.int16)


def _changed(a: ScreenFrame, b: ScreenFrame, clicked: ActionCommand | None = None) -> tuple[bool, bool]:
    """Is there any difference, and is it a large one? A picture that cannot be read, or has another size, counts as a new screen.
    Around the place of `clicked` nothing counts."""
    if a.jpeg_bytes == b.jpeg_bytes:
        return False, False
    try:
        one, other = _grey(a), _grey(b)
    except OSError:
        return True, True
    if one.shape != other.shape:
        return True, True
    different = np.abs(one - other) >= _DIFFERENT
    if clicked is not None and isinstance(x := clicked.args.get("x"), (int, float)) and isinstance(y := clicked.args.get("y"), (int, float)):
        left, top = int(x - _BUTTON[0]) // 2, int(y - _BUTTON[1]) // 2
        different[max(0, top) : max(0, top + _BUTTON[1]), max(0, left) : max(0, left + _BUTTON[0])] = False
    count = int(np.count_nonzero(different))
    return count > _NOTHING, count > _LITTLE * one.size


async def before_repeating(
    last: Acted | None,
    step: int,
    cmd: ActionCommand,
    shown: ScreenFrame | None,
    look: Callable[[], Awaitable[ScreenFrame | None]],
    hold_s: float,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Go:
    """Holds `cmd` back while it repeats `last` and the screen has not answered that yet. `shown`: the picture on which the model chose it."""
    if last is None or last.told or last.step >= step or last.before is None or shown is None or hold_s <= 0 or not same_action(last.command, cmd):
        return Go.NOW
    if _changed(last.before, shown, last.command)[1]:  # it had answered when the model looked: once more is meant
        return Go.NOW
    earlier = shown
    while (now := await look()) is not None:
        some, much = _changed(shown, now)
        if much or some and not _changed(earlier, now)[0]:  # a small answer stays, a turning wheel does not
            return Go.LATE
        if clock() - last.at >= hold_s and (not some or earlier is not shown):
            return Go.WAITED
        earlier = now
        await sleep(_LOOK_EVERY)
    return Go.NOW
