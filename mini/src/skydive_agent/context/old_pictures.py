"""Pictures of earlier screens, small: enough to see what was on them, for a twentieth of the tokens."""
from __future__ import annotations

import io
from dataclasses import replace

from PIL import Image

from ..types import ScreenFrame

_QUALITY = 80


def small(frame: ScreenFrame, edge: int) -> ScreenFrame:
    """The same screen with `edge` pixels on its long side. The one on the disk stays whole (`recall_history` reads it)."""
    if max(frame.width, frame.height) <= edge:
        return frame
    try:
        with Image.open(io.BytesIO(frame.jpeg_bytes)) as im:
            im.draft("RGB", (edge * 2, edge * 2))  # the JPEG reader leaves out what is not needed
            scale = edge / max(frame.width, frame.height)
            size = max(1, round(frame.width * scale)), max(1, round(frame.height * scale))
            out = io.BytesIO()
            im.convert("RGB").resize(size, Image.Resampling.LANCZOS).save(out, "JPEG", quality=_QUALITY)
    except OSError as exc:
        print(f"[HISTORY] picture {frame.seq} stays whole: {exc}", flush=True)
        return frame
    return replace(frame, jpeg_bytes=out.getvalue(), width=size[0], height=size[1], mime_type="image/jpeg")
