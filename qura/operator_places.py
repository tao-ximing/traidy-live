"""Remembers where things without a name were found, so that a button that is still there is not looked for again: that takes seconds.

"Still there" is told by the bit of the picture around the place. In the pictures of a real run (Dota 2, 2026-12-25) the same button had a
likeness of 0.97 and more, also with the mouse on it; another screen at the same place 0.34 and less.
"""
from __future__ import annotations

import io
import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from skydive_agent.types import ScreenFrame

from .operator_aim import Spot
from .screen_text import key

ALIKE = 0.92
PLAIN = 8.0  # less contrast than this is an empty surface, which looks like any other
HALF_WIDE, HALF_HIGH = 48, 20  # of a picture 1920 wide
KEPT_MOST = 60
_DEPENDS = re.compile(r"第.{1,4}[个行排列张]|这[个张里]|那[个张里]|它")  # what such words mean changes with the wish


@dataclass(frozen=True)
class _Known:
    spot: Spot
    around: Any


def _around(frame: ScreenFrame, spot: Spot) -> Any:
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(frame.jpeg_bytes)) as image:
        x, y, scale = spot.x / 1000 * image.width, spot.y / 1000 * image.height, image.width / 1920
        box = (round(x - HALF_WIDE * scale), round(y - HALF_HIGH * scale), round(x + HALF_WIDE * scale), round(y + HALF_HIGH * scale))
        return np.asarray(image.convert("L").crop(box), dtype=np.float32)


def alike(a: Any, b: Any) -> bool:
    if a.shape != b.shape or min(a.std(), b.std()) < PLAIN:
        return False
    return float(((a - a.mean()) * (b - b.mean())).mean() / (a.std() * b.std())) >= ALIKE


def still_there(spot: Spot, before: ScreenFrame, now: ScreenFrame) -> bool:
    """Does the place look the same in a newer picture?"""
    return alike(_around(before, spot), _around(now, spot))


class Places:
    def __init__(self) -> None:
        self._known: OrderedDict[tuple[int, str], _Known] = OrderedDict()

    def recall(self, window: int, what: str, frame: ScreenFrame) -> Spot | None:
        known = self._known.get((window, key(what)))
        return known.spot if known is not None and alike(known.around, _around(frame, known.spot)) else None

    def remember(self, window: int, what: str, frame: ScreenFrame, spot: Spot) -> None:
        if not spot.found or _DEPENDS.search(what):
            return
        name = (window, key(what))
        self._known[name] = _Known(spot, _around(frame, spot))
        self._known.move_to_end(name)
        while len(self._known) > KEPT_MOST:
            self._known.popitem(last=False)
