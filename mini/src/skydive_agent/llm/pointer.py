"""The small local model that finds places: where in this picture is the thing on which these words stand?

Holo-3.1-4B (H Company, Apache 2.0) on llama.cpp's server, started by voice/mini_voice.py. What it can do was measured on this computer
(docs/ARCHITECTURE.md): things with words on them it finds nearly always, faces and icons hardly ever, and it never says that something is
not there. So it is asked about words only, and `read_at` tells what stands at the place it has found.

Reading a picture is what takes it long; a question about a picture that it has read costs little more than its own words. Hence
`read_ahead`: while the model that decides still looks at a picture, this one reads the same.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import re
import unicodedata
from typing import Any

import httpx

from ..types import ScreenFrame

Place = tuple[int, int]

TIMEOUT_S = 6.0  # a game on the same graphics card makes it slower
PICTURE, PIECE = 0, 1  # places in the server's memory: a piece must not push out the picture that was read ahead
ANSWER_MOST = 40  # tokens
READ_MOST = 60
LETTER, WIDE_LETTER = 10, 20  # pixels of a letter, and of a Chinese one, in a picture 1920 wide
AROUND, PIECE_HIGH = 60, 48  # what `read_at` cuts out beside the words, and its height: of a longer piece it reads the neighbours
PIECE_WIDE, LARGER_MOST = 640, 4  # it is made larger, to so many pixels, but not more than so many times
WORDS_MOST = 80
_HERE = "@@WORDS@@"
# the form of the question is H Company's own
_WHERE = (
    "Localize an element on the GUI image according to the provided target and output a click position.\n * You must output a valid JSON following the format: "
    '{"properties": {"x": {"description": "The x coordinate, normalized between 0 and 1000.", "type": "integer"}, "y": {"description": "The y coordinate, '
    'normalized between 0 and 1000.", "type": "integer"}}, "required": ["x", "y"], "title": "ClickCoordinates", "type": "object"}\n Your target is:\n' + _HERE)
_READ = "Read all the text in this image. Answer with the text only."
_SPECIAL = re.compile(r"<[|_/]?|[|_]>")  # no words may pass for the marks between question and answer


class NoPlace(RuntimeError):
    """It gave no answer that can be used."""


def place_of(answer: str, frame: ScreenFrame) -> Place:
    """Thousandths of the picture, as it answers, to pixels."""
    found = dict(re.findall(r'"([xy])"\s*:\s*(\d+(?:\.\d+)?)', answer))
    if len(found) != 2 or not all(0 <= float(v) <= 1000 for v in found.values()):
        raise NoPlace(f"no place in the answer: {answer[:80]!r}")
    return round(float(found["x"]) / 1000 * (frame.width - 1)), round(float(found["y"]) / 1000 * (frame.height - 1))


def width_of(words: str) -> int:
    """About how wide the words are in a picture 1920 wide."""
    return sum(WIDE_LETTER if unicodedata.east_asian_width(c) in "WF" else LETTER for c in words)


def piece_of(frame: ScreenFrame, place: Place, words: str) -> bytes:
    """The bit of the picture in which the words would stand if they were at this place, made larger."""
    from PIL import Image

    scale = max(frame.width, frame.height) / 1920
    wide, high = min((width_of(words) + AROUND) * scale, frame.width), min(PIECE_HIGH * scale, frame.height)
    left, top = max(0.0, min(place[0] - wide / 2, frame.width - wide)), max(0.0, min(place[1] - high / 2, frame.height - high))
    with Image.open(io.BytesIO(frame.jpeg_bytes)) as image:
        piece = image.convert("RGB").crop((round(left), round(top), round(left + wide), round(top + high)))
    larger = max(1.0, min(LARGER_MOST, PIECE_WIDE / piece.width))
    piece = piece.resize((round(piece.width * larger), round(piece.height * larger)), Image.Resampling.LANCZOS)
    data = io.BytesIO()
    piece.save(data, "JPEG", quality=90)
    return data.getvalue()


class Pointer:
    def __init__(self, base_url: str, *, http: httpx.AsyncClient | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_S, trust_env=False)
        self._forms: dict[str, tuple[str, str]] = {}
        self._ahead: tuple[bytes, asyncio.Task[None]] | None = None

    def read_ahead(self, frame: ScreenFrame) -> None:
        """Begins to read a picture about which it will probably be asked."""
        if not frame.jpeg_bytes or (self._ahead is not None and self._ahead[0] == frame.jpeg_bytes):
            return
        if self._ahead is not None:
            self._ahead[1].cancel()
        self._ahead = (frame.jpeg_bytes, asyncio.create_task(self._read(frame.jpeg_bytes)))

    async def where(self, words: str, frame: ScreenFrame) -> Place:
        """The middle of the thing with these words, in pixels of the picture. NoPlace when there is no answer."""
        if self._ahead is not None and self._ahead[0] == frame.jpeg_bytes:
            await asyncio.wait([self._ahead[1]])  # did that fail, the question brings the picture along
        return place_of(await self._ask(_WHERE, words, frame.jpeg_bytes, PICTURE, ANSWER_MOST), frame)

    async def read_at(self, frame: ScreenFrame, place: Place, words: str) -> str:
        """What is written at a place of the picture, in a piece as long as these words."""
        return (await self._ask(_READ, "", await asyncio.to_thread(piece_of, frame, place, words), PIECE, READ_MOST)).strip()

    async def aclose(self) -> None:
        if self._ahead is not None:
            self._ahead[1].cancel()
        await self._http.aclose()

    # --- the server ---
    async def _read(self, jpeg: bytes) -> None:
        with contextlib.suppress(NoPlace):
            head, _ = await self._form(_WHERE)
            await self._post("/completion", self._body(head, jpeg, PICTURE, 0))

    async def _ask(self, question: str, words: str, jpeg: bytes, slot: int, most: int) -> str:
        head, tail = await self._form(question)
        answer = await self._post("/completion", self._body(head + _SPECIAL.sub(" ", words)[:WORDS_MOST] + tail, jpeg, slot, most))
        return str(answer.get("content") or "")

    @staticmethod
    def _body(prompt: str, jpeg: bytes, slot: int, most: int) -> dict[str, Any]:
        return {"prompt": {"prompt_string": prompt, "multimodal_data": [base64.b64encode(jpeg).decode("ascii")]}, "n_predict": most, "temperature": 0,
                "cache_prompt": True, "id_slot": slot}

    async def _form(self, question: str) -> tuple[str, str]:
        """A question in the model's own form, cut where the words go in: up to there it can be read ahead. The server is asked for it once."""
        if question not in self._forms:
            text = question if _HERE in question else question + _HERE
            message = {"role": "user", "content": [{"type": "image_url", "image_url": {"url": _DOT}}, {"type": "text", "text": text}]}
            made = await self._post("/apply-template", {"messages": [message], "chat_template_kwargs": {"enable_thinking": False}})
            head, here, tail = str(made.get("prompt") or "").partition(_HERE)
            if not here:
                raise NoPlace("the server gave no form for the question")
            self._forms[question] = (head, tail)
        return self._forms[question]

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            reply = await self._http.post(self.base_url + path, json=body)
            reply.raise_for_status()
            answer = reply.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise NoPlace(f"{type(exc).__name__}: {exc}"[:200]) from None
        if not isinstance(answer, dict):
            raise NoPlace("an answer of another form")
        return answer


def _dot() -> str:
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(data, "PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode("ascii")


_DOT = _dot()  # stands for the picture while the server is asked for the form
