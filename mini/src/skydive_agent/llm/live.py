"""One conversation that stays open in the engine, for the local Qwen4 behind desk-next/stream_server.py (dialect `qwen4_live`).

The shell still hands over its whole message list with every question. Only what the engine has not read yet is sent. The screen
is read while the user is still speaking, and words that come while an answer is being written go into it at once. When the memory
was shortened or changed, the conversation is opened again from it. If anything fails, that question goes the ordinary way.
With any other dialect every question goes the ordinary way, so the model can be switched between two questions.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

import httpx

from .client import _CHECK_SCHEMA, Cut, LLMCallResult, UnifiedDualModeLLM, _has_the_form
from .dialects import dialect_of

_FAILURES = (httpx.HTTPError, RuntimeError, ValueError)
_SAME_SCREEN = "(The screen is still exactly the last screenshot above.)"
_GONE = "(an older screenshot, no longer shown)"
_AHEAD = "[The screen while the user begins to speak]"
OPENED_WITH = 4  # pictures a conversation starts with when it is opened from the memory; each costs the engine 0.4 to 0.8 s


def _key(message: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([message["role"], message["content"]], ensure_ascii=False).encode("utf-8")).hexdigest()


def _picture(part: dict[str, Any]) -> str:
    return part["image_url"]["url"].split(",", 1)[1]


class LiveLLM(UnifiedDualModeLLM):
    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._live_id: str | None = None
        self._sent: list[str] = []  # keys of the messages the engine holds
        self._own: str | None = None  # the engine's last answer, until the memory hands it back
        self._ahead: bytes | None = None  # a screenshot the engine has read before the message that will contain it
        self._lock = asyncio.Lock()
        self._closing: asyncio.Future[None] | None = None
        self._home: tuple[str, dict[str, str], str] = ("", {}, "")  # where the conversation is: the settings may have changed since

    def for_session(self, session_id: str) -> "LiveLLM":
        return LiveLLM(self.cfg, http_client=self._client, session_id=session_id)

    @property
    def reads_ahead(self) -> bool:  # type: ignore[override]
        return dialect_of(self.cfg).stays_open

    # ------------------------------------------------------------------ what the engine holds
    async def _post(self, op: str, **fields: Any) -> dict[str, Any]:
        resp = await self._client.post(self._endpoint(), headers=self._headers(), json=self._body(op, fields))
        if resp.status_code >= 400:
            raise RuntimeError(f"live session {op}: HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    def _body(self, op: str, fields: dict[str, Any]) -> dict[str, Any]:
        return {"model": self.cfg.model, "messages": [], "live_session": self._live_id, "op": op, **fields}

    def _turn(self, message: dict[str, Any], pictures: bool = True) -> dict[str, Any]:
        content = message["content"]
        if isinstance(content, str):
            return {"role": message["role"], "parts": [{"text": content}]}
        parts = []
        for part in content:
            if part["type"] == "text":
                parts.append({"text": part["text"]})
            elif not pictures:
                parts.append({"text": _GONE})
            elif self._ahead is not None and base64.b64decode(_picture(part)) == self._ahead:
                parts.append({"text": _SAME_SCREEN})
            else:
                parts.append({"image": _picture(part)})
                self._ahead = None
        return {"role": message["role"], "parts": parts}

    async def _news_for_engine(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The turns the engine has not read; opens the conversation (again) when these messages do not continue it."""
        if not self._goes_on(messages):
            await self._open(messages[:-1])
        keys, own = [_key(m) for m in messages[1:]], self._own
        news, turns = messages[1 + len(self._sent) :], []
        if own is not None and news and news[0]["role"] == "assistant":
            kept, news = str(news[0]["content"]).strip(), news[1:]
            if kept not in (own.strip(), "noop"):
                turns.append({"role": "user", "parts": [{"text": f"[What was carried out of your last reply]\n{kept}"}]})
        turns += [self._turn(m) for m in news]
        self._sent, self._own = keys, None
        return turns

    def _goes_on(self, messages: list[dict[str, Any]]) -> bool:
        return self._live_id is not None and [_key(m) for m in messages[1 : 1 + len(self._sent)]] == self._sent

    async def _open(self, messages: list[dict[str, Any]]) -> None:
        self._forget()
        self._live_id, self._home = uuid.uuid4().hex, (self._endpoint(), self._headers(), self.cfg.model)
        shown = [n for n, m in enumerate(messages) if not isinstance(m["content"], str)][-OPENED_WITH:]
        turns = [self._turn(m, pictures=n in shown) for n, m in enumerate(messages)][1:]
        try:
            await self._post("open", system=messages[0]["content"], turns=turns)
        except BaseException:  # stopped halfway: nobody knows what it holds
            self._forget()
            raise
        self._sent = [_key(m) for m in messages[1:]]

    def _forget(self) -> None:
        """The next question opens a new conversation; the engine is told in the background."""
        if self._live_id is not None:
            self._closing = asyncio.ensure_future(self._close(*self._home, self._live_id))
        self._live_id, self._sent, self._own, self._ahead = None, [], None, None

    async def _close(self, url: str, headers: dict[str, str], model: str, name: str) -> None:
        try:
            await self._client.post(url, headers=headers, timeout=5.0, json={"model": model, "messages": [], "live_session": name, "op": "close"})
        except (httpx.HTTPError, RuntimeError):
            pass  # the engine is gone, and the conversation with it

    def _give_up(self, exc: Exception) -> None:
        print(f"[LIVE SESSION] {type(exc).__name__}: {str(exc)[:200]} -> ordinary request", flush=True)
        self._forget()

    # ------------------------------------------------------------------ questions
    async def _act(self, messages: list[dict[str, Any]], **options: Any) -> AsyncIterator[dict[str, Any]]:
        """Events of one answer. However it ends, `_own` holds what the engine wrote."""
        turns = await self._news_for_engine(messages)
        self._own, begun, done, thought = "", False, False, 0
        body = self._body("act", {"turns": turns, **options})
        self._answering = True
        try:
            async with self._client.stream("POST", self._endpoint(), headers=self._headers(), json=body) as resp:
                if resp.status_code >= 400:
                    raise RuntimeError((await resp.aread()).decode("utf-8", errors="replace")[:300])
                begun = True
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    event = json.loads(line[5:])
                    if "revised" in event:
                        event["cut"] = Cut(event["said"])
                    self._own += event.get("text", "")
                    thought += "thinking" in event  # one event is one token, but for letters made of several
                    if event.get("done"):
                        done = True
                        self._note_usage(event, thought)
                    yield event
            if not done:
                raise RuntimeError("the answer ended early")
        finally:
            self._answering = False
            if not begun:  # stopped while waiting for the engine: it may never have got these turns
                self._forget()

    def _note_usage(self, event: dict[str, Any], thought: int) -> None:
        self.last_usage = {
            "prompt_tokens": event["tokens"] - event["written"],
            "completion_tokens": event["written"],
            "total_tokens": event["tokens"],
            "prompt_tokens_details": {"cached_tokens": event["reused"] or 0},
            "completion_tokens_details": {"reasoning_tokens": thought},
        }

    async def take_in(self, text: str) -> bool:
        if self._live_id is None or not self.reads_ahead:
            return await super().take_in(text)
        if not self._answering:
            return False
        try:
            return bool((await self._post("push", text=text, interrupts=True, while_writing=True))["queued"])
        except _FAILURES as exc:
            print(f"[LIVE SESSION] words: {exc}", flush=True)
            return False

    async def _stream_with_news(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        async with self._lock:
            if self.reads_ahead:
                started, self.last_usage, self.last_ttft_ms = time.perf_counter(), {}, None
                try:
                    async with aclosing(self._act(messages, max_tokens=self.cfg.action_max_tokens, temperature=0.1)) as events:
                        async for event in events:
                            piece = event.get("cut") or event.get("text")
                            if piece and self.last_ttft_ms is None:
                                self.last_ttft_ms = (time.perf_counter() - started) * 1000.0
                            if "cut" in event:
                                self._own += event["cut"]
                            if piece:
                                yield piece
                    return
                except _FAILURES as exc:
                    if self.last_ttft_ms is not None:
                        raise
                    self._give_up(exc)
            else:
                self._forget()
        async for piece in super()._stream_with_news(messages):
            yield piece

    async def _check_with_news(self, messages: list[dict[str, Any]]) -> LLMCallResult:
        async with self._lock:
            if self.reads_ahead:
                started, thought, taken = time.perf_counter(), "", 0
                try:
                    ask = {"think": True, "schema": _CHECK_SCHEMA, "max_tokens": self.cfg.reflect_max_tokens, "temperature": 0.2}
                    async with aclosing(self._act(messages, **ask)) as events:
                        async for event in events:
                            if "cut" in event:
                                self._own, thought, taken = "", "", taken + event["cut"].count
                            thought += event.get("thinking", "")
                    content = (self._own or "").strip()
                    if _has_the_form(content, messages):
                        return LLMCallResult(content, thought.strip(), (time.perf_counter() - started) * 1000.0, usage=dict(self.last_usage), taken=taken)
                    raise ValueError("the check was not in its form")
                except _FAILURES as exc:
                    self._give_up(exc)
            else:
                self._forget()
        return await super()._check_with_news(messages)

    async def prefill_cache(self, messages: list[dict[str, Any]]) -> float:
        if not self.reads_ahead:
            return await super().prefill_cache(messages)
        async with self._lock:
            started = time.perf_counter()
            await self._open(messages)
            return (time.perf_counter() - started) * 1000.0

    async def read_ahead(self, messages: list[dict[str, Any]], image: bytes) -> bool:
        """Let the model read the screen now, before the request it belongs to is complete."""
        if not self.reads_ahead:
            return False
        async with self._lock:
            if self._ahead == image and self._goes_on(messages):
                return True
            try:
                if not self._goes_on(messages):
                    await self._open(messages)
                turns = await self._news_for_engine(messages)
                shown = {"role": "user", "parts": [{"text": _AHEAD}, {"image": base64.b64encode(image).decode("ascii")}]}
                await self._post("extend", turns=[*turns, shown])
                self._ahead = image
                return True
            except _FAILURES as exc:
                self._give_up(exc)
                return False
            except asyncio.CancelledError:
                self._forget()
                raise

    async def release_remote_session(self) -> None:
        self._forget()
        if self._closing is not None:
            await self._closing
        await super().release_remote_session()
