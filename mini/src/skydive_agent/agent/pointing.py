"""Which place is clicked when two models look: the one that decides, and the small local one that finds words (llm/pointer.py).

The model that decides writes the words on the thing behind its own place: `click 470 30 "Heroes"`. Where both mean the same place, that is
clicked. Where they do not, it is read what stands there, and the place where the words really are is taken: the model that decides is
sometimes a row off, and the small one takes another thing with the same words. Portraits, icons and empty places have no words; about
these the small one is not asked, it knows them worse.
"""
from __future__ import annotations

import asyncio
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any

from ..llm.pointer import AROUND, PIECE_HIGH, NoPlace, Place, Pointer, width_of
from ..types import ActionCommand, ScreenFrame

CLICKS = ("click", "double_click", "right_click")
SAME_LINE = 14  # pixels up or down, in a picture 1920 wide
ALIKE = 0.75  # it misreads a letter now and then; other words had a likeness of 0.67 and less
SHORT = 2  # letters: so short words must stand alone, or 0 would be found in 100
_BETWEEN = re.compile(r"[\s/|,，、;；·]+")
_SAME_SIGN = str.maketrans({"×": "x", "✕": "x", "−": "-", "–": "-", "—": "-"})

WORDS_TOO = (
    ' When the thing to click has words on it, copy them exactly as they are written, in double quotes, behind the place: `click X Y "words"` '
    "(`double_click` and `right_click` likewise); a second model then checks the place by these words. Portraits, icons and empty places have no words: leave them out there."
)


@dataclass(frozen=True)
class Settled:
    """`by`: `both` mean the same place; the words were read at the model's `own` place, or at the one `found`; empty: at neither.
    `read`: what stood where, as far as it was looked at."""
    place: Place | None
    by: str
    found: Place
    read: dict[str, str] = field(default_factory=dict)


def _letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold().translate(_SAME_SIGN) if not c.isspace())


def says(read: str, words: str) -> bool:
    """Are these the words that were read? A wrong letter is forgiven."""
    want = _letters(words)
    if not want:
        return False
    if len(want) <= SHORT:
        return want in [_letters(part) for part in _BETWEEN.split(read)]
    return want in _letters(read) or SequenceMatcher(None, _letters(read), want).ratio() >= ALIKE


def _within(a: Place, b: Place, frame: ScreenFrame, wide: float, high: float) -> bool:
    """Not further apart than so many pixels of a picture 1920 wide."""
    scale = max(frame.width, frame.height) / 1920
    return abs(a[0] - b[0]) <= wide * scale and abs(a[1] - b[1]) <= high * scale


async def settle(pointer: Pointer, words: str, frame: ScreenFrame, own: Place | None) -> Settled:
    """`own`: where the model that decides has seen it, if it said so. NoPlace when the small model does not answer."""
    found = await pointer.where(words, frame)
    if own is None:
        order = {"found": found}
    elif _within(own, found, frame, width_of(words) / 2, SAME_LINE):
        return Settled(own, "both", found)
    elif _within(own, found, frame, (width_of(words) + AROUND) / 2, PIECE_HIGH / 2):  # so near that the same words are read at both
        order = {"found": found, "own": own}
    else:
        order = {"own": own, "found": found}
    read: dict[str, str] = {}
    for by, place in order.items():
        read[by] = await pointer.read_at(frame, place, words)
        if says(read[by], words):
            return Settled(place, by, found, read)
    return Settled(None, "", found, read)


class Pointing:
    """The small model as the runtime uses it, for whichever model decides now; without its address nothing happens here."""

    def __init__(self, address: Callable[[], str], log: Callable[..., Any], make: Callable[[str], Pointer] = Pointer) -> None:
        self._address, self._log, self._make = address, log, make
        self._known: dict[str, Pointer] = {}
        self._frame: ScreenFrame | None = None  # what the model that decides is looking at

    @property
    def pointer(self) -> Pointer | None:
        address = self._address()
        if address and address not in self._known:
            self._known[address] = self._make(address)
        return self._known.get(address)

    @property
    def note(self) -> str:
        """For the model that decides."""
        return WORDS_TOO if self._address() else ""

    def look(self, frame: ScreenFrame | None) -> None:
        """The model that decides is about to be asked about this picture: meanwhile the small one reads it, too."""
        self._frame = frame
        if frame is not None and (pointer := self.pointer) is not None:
            pointer.read_ahead(frame)

    def seen(self, most_s: float) -> ScreenFrame | None:
        """The picture that was read ahead, while it is no older than that."""
        return self._frame if self._frame is not None and time.time() - self._frame.ts <= most_s else None

    async def placed(self, cmd: ActionCommand) -> ActionCommand:
        """The click with the place where the words are."""
        words = str(cmd.args.get("words") or "")
        if not words:
            return cmd
        args = {k: v for k, v in cmd.args.items() if k != "words"}
        pointer, own = self.pointer, (int(args["x"]), int(args["y"]))
        if pointer is None or self._frame is None or cmd.verb not in CLICKS:
            return replace(cmd, args=args)
        x, y = await self.settled(pointer, words, self._frame, own) or own
        return replace(cmd, args={**args, "x": x, "y": y})

    async def settled(self, pointer: Pointer, words: str, frame: ScreenFrame, own: Place | None) -> Place | None:
        """The place, with a line in the log on how it came about; None when the words were read nowhere."""
        start = time.perf_counter()
        try:
            got = await settle(pointer, words, frame, own)
        except NoPlace as exc:
            self._log("pointer.none", words=words, own=own, error=str(exc)[:200], ms=round((time.perf_counter() - start) * 1000, 1))
            return None
        self._log("pointer.place", words=words, picture=frame.seq, own=own, found=got.found, by=got.by or "neither", read=got.read,
                  ms=round((time.perf_counter() - start) * 1000, 1))
        return got.place

    async def aclose(self) -> None:
        await asyncio.gather(*(p.aclose() for p in self._known.values()), return_exceptions=True)
        self._known.clear()
