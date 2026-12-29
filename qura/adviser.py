"""The model that thinks while the live one acts: one question, one short piece of advice (Gemini's `generateContent`)."""
from __future__ import annotations

import asyncio
import base64
import time
from collections.abc import Callable
from typing import Any

import httpx

from skydive_agent.types import ScreenFrame

TIMEOUT_S = 30.0
TRIES = 3
AGAIN_AFTER_S = 0.6
ADVICE_LONGEST = 1500
MOST_TOKENS = 4096  # its thinking counts too
TEMPERATURE = 0.2
_TRY_AGAIN = frozenset({429, 500, 502, 503, 504})


_SPENT = ("spending cap", "spend cap", "billing", "prepay")  # trying again does not help; the user has to do something


class NoAdvice(RuntimeError):
    """`spent`: the user's account pays for no more."""

    def __init__(self, why: str, *, spent: bool = False) -> None:
        super().__init__(why)
        self.spent = spent


def refusal(reply: httpx.Response) -> str:
    """What the service says about its refusal."""
    try:
        return str(reply.json()["error"]["message"])[:200]
    except (ValueError, KeyError, TypeError):
        return reply.text[:200]


def request(system: str, question: str, frame: ScreenFrame | None, form: dict[str, Any] | None = None) -> dict[str, Any]:
    """`form`: the JSON the answer has to be; such an answer is a finding and not an opinion, so nothing is left to chance."""
    parts: list[dict[str, Any]] = [{"text": question}]
    if frame is not None and frame.jpeg_bytes:
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(frame.jpeg_bytes).decode("ascii")}})
    held = {"temperature": 0, "responseMimeType": "application/json", "responseSchema": form} if form else {}
    return {
        "systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": TEMPERATURE, "maxOutputTokens": MOST_TOKENS, "thinkingConfig": {"thinkingLevel": "LOW"}, **held},
    }


def words(answer: Any) -> str:
    """The advice in the answer, without the thoughts."""
    for candidate in (answer.get("candidates") if isinstance(answer, dict) else None) or []:
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
        if text:
            return text[:ADVICE_LONGEST]
    return ""


class Adviser:
    def __init__(self, *, base_url: str, model: str, key: Callable[[], str | None], log: Callable[[dict[str, Any]], None],
                 http: httpx.AsyncClient | None = None) -> None:
        self.base_url, self.model, self._key, self._log = base_url.rstrip("/"), model, key, log
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_S)

    async def ask(self, system: str, question: str, frame: ScreenFrame | None, *, call: str = "think", form: dict[str, Any] | None = None) -> str:
        body, trouble = request(system, question, frame, form), ""
        for attempt in range(TRIES):
            if attempt:
                await asyncio.sleep(AGAIN_AFTER_S * 2 ** (attempt - 1))
            start = time.perf_counter()
            try:
                reply = await self._http.post(f"{self.base_url}/v1beta/models/{self.model}:generateContent", json=body, headers={"x-goog-api-key": self._key() or ""})
            except httpx.TimeoutException:
                raise NoAdvice(f"no answer within {TIMEOUT_S:g} s") from None
            except httpx.HTTPError as exc:
                trouble = type(exc).__name__
                continue
            if reply.status_code != 200:
                trouble = f"HTTP {reply.status_code}: {refusal(reply)}"
                if any(word in trouble.lower() for word in _SPENT):
                    raise NoAdvice(trouble, spent=True)
                if reply.status_code in _TRY_AGAIN:
                    continue
                raise NoAdvice(trouble)
            answer = reply.json()
            advice = words(answer)
            self._log({"call": call, "model": self.model, "ms": round((time.perf_counter() - start) * 1000, 1), "attempt": attempt + 1,
                       "usage": answer.get("usageMetadata") or {}, "question": question, "answer": advice})
            if advice:
                return advice
            trouble = "an empty answer"
        raise NoAdvice(trouble)

    async def aclose(self) -> None:
        await self._http.aclose()
