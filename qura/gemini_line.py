"""The open line to a Gemini Live model: set up, kept while it is needed, taken up again where it broke off. It knows nothing of tasks.

Facts of the service, tried on 2026-12-25 with gemini-4-live: it answers `setupComplete` in about 0.5 s; it can only answer in sound, whose
words come as `outputTranscription`; it hangs up after 120 s in which it is sent nothing.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

from skydive_agent.llm.realtime_bridge import resolve_ws_proxy

PATH = "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
OPEN_S = 12.0
GIVE_UP_AFTER = 4  # attempts one after the other
SETTLED_S = 5.0  # a line that breaks sooner counts as an attempt in vain: the service takes it and refuses what comes next
AGAIN_S = 0.5  # before the next attempt, twice as long each time
BIGGEST = 1 << 24
REMEMBERED_MOST, REMEMBERED_AFTER = 16_000, 8_000  # tokens; the service reads, and bills, all it remembers with every single step


def address(base_url: str) -> str:
    parsed = urlparse(base_url if "://" in base_url else f"https://{base_url}")
    scheme = "ws" if parsed.scheme in ("http", "ws") else "wss"
    return f"{scheme}://{parsed.netloc}{PATH}"


def setup(model: str, system: str, tools: list[dict[str, Any]], handle: str | None) -> dict[str, Any]:
    return {"setup": {
        "model": model if model.startswith("models/") else f"models/{model}",
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "systemInstruction": {"parts": [{"text": system}]},
        "tools": [{"functionDeclarations": tools}],
        "inputAudioTranscription": {}, "outputAudioTranscription": {},
        "contextWindowCompression": {"triggerTokens": REMEMBERED_MOST, "slidingWindow": {"targetTokens": REMEMBERED_AFTER}},
        "sessionResumption": {"handle": handle} if handle else {},
    }}


class Line:
    def __init__(self, *, base_url: str, key: Callable[[], str | None], opening: Callable[[str | None], dict[str, Any]], take: Callable[[dict[str, Any]], Awaitable[None]],
                 needed: Callable[[], bool], log: Callable[..., None], opened: Callable[[], Awaitable[None]], lost: Callable[[str], Awaitable[None]]) -> None:
        self._url, self._key, self._opening, self._take = address(base_url), key, opening, take
        self._needed, self._log, self._opened, self._lost = needed, log, opened, lost
        self._ws: Any = None
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._sending = asyncio.Lock()
        self._handle: str | None = None  # with it a new line goes on with the same conversation
        self.number = 0  # which line it is: what was asked on an earlier one cannot be answered on this one
        self.resumed = False
        self.leaving = False  # the service has announced that it will hang up

    @property
    def up(self) -> bool:
        return self._ws is not None and self._ready.is_set()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._keep())

    async def open(self) -> bool:
        self.start()
        waiting = asyncio.create_task(self._ready.wait())
        try:
            await asyncio.wait({waiting, self._task}, timeout=OPEN_S, return_when=asyncio.FIRST_COMPLETED)  # type: ignore[arg-type]
        finally:
            waiting.cancel()
        return self.up

    async def send(self, message: dict[str, Any]) -> bool:
        ws = self._ws
        if ws is None or not self._ready.is_set():
            return False
        try:
            async with self._sending:
                await ws.send(json.dumps(message, ensure_ascii=False))
            return True
        except Exception as exc:  # noqa: BLE001 - `_keep` notices the end of the line and opens another
            self._log("live.send_failed", error=type(exc).__name__)
            return False

    async def renew(self) -> None:
        """Hang up at a quiet moment, before the service does; `_keep` opens the next line."""
        if self._ws is not None:
            await self._ws.close()

    async def close(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._handle = None

    async def _keep(self) -> None:
        fails = 0
        while True:
            handle, was_up, trouble, start = self._handle, False, "", time.monotonic()
            try:
                was_up = await self._one(handle)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - whatever ended the line, it is told and the next one is tried
                was_up, trouble = self._ready.is_set(), f"{type(exc).__name__}: {exc}"[:300]
            finally:
                self._ws, self.leaving = None, False
                self._ready.clear()
            self._log("live.closed", number=self.number, was_up=was_up, trouble=trouble)
            settled = was_up and time.monotonic() - start >= SETTLED_S
            fails = 0 if settled else fails + 1
            if not was_up or fails > 1:
                self._handle = None  # an old conversation that is no longer known must not keep a new one from beginning
            if fails >= GIVE_UP_AFTER:
                await self._lost(trouble or "连上就断")
                return
            if not self._needed():
                return
            await asyncio.sleep(0.1 if settled else min(8.0, AGAIN_S * 2**fails))

    async def _one(self, handle: str | None) -> bool:
        import websockets

        start = time.perf_counter()
        async with websockets.connect(self._url, additional_headers={"x-goog-api-key": self._key() or ""}, max_size=BIGGEST, open_timeout=OPEN_S,
                                      proxy=resolve_ws_proxy(self._url)) as ws:
            await ws.send(json.dumps(self._opening(handle), ensure_ascii=False))
            first = json.loads(await asyncio.wait_for(ws.recv(), OPEN_S))
            if "setupComplete" not in first:
                raise RuntimeError(f"no setupComplete but {list(first)[:3]}")
            self._ws, self.resumed = ws, handle is not None
            self.number += 1
            self._ready.set()
            self._log("live.open", number=self.number, resumed=self.resumed, ms=round((time.perf_counter() - start) * 1000, 1))
            await self._opened()
            async for raw in ws:
                message = json.loads(raw)
                update = message.get("sessionResumptionUpdate") or {}
                if update.get("resumable") and update.get("newHandle"):
                    self._handle = update["newHandle"]
                if "goAway" in message:
                    self.leaving = True
                    self._log("live.leaving", left=(message["goAway"] or {}).get("timeLeft"))
                await self._take(message)
        return True
