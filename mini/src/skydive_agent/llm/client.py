"""Unified OpenAI-compatible Vision LLM client supporting fast chat & low-thinking modes.

Supports two execution modes against the SAME deployed model & shared KV-cache prefix:
1. `stream_fast_action(messages)`:
   - Disables CoT/thinking (`enable_thinking=False`) for sub-second token streaming.
   - Streams content deltas immediately so actions execute line-by-line without waiting for full generation.
2. `reflect_low_thinking(messages)`:
   - Enables thinking at `low` effort (`enable_thinking=True`, `reasoning_effort="low"`).
   - Requests JSON output (`response_format={"type": "json_object"}`) to decide whether to continue and plan the next step.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from typing import Any, AsyncIterator, Awaitable, Callable, Protocol

import httpx

from ..config import LLMConfig, sanitize_api_token, sanitize_ascii_field
from .dialects import PLAIN, Dialect, dialect_of
from .thousandths import for_model, plan_to_pixels, to_pixels


class _Patient(httpx.AsyncHTTPTransport):
    """For an engine on this computer: a connection comes at once or not at all, so one that hangs is tried again instead of ending the task."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.extensions["timeout"] = {**request.extensions.get("timeout", {}), "connect": 3.0}
        return await super().handle_async_request(request)


def _local_connections() -> dict[str, httpx.AsyncBaseTransport]:
    return {f"all://{host}": _Patient(retries=3) for host in ("127.0.0.1", "localhost")}


def _ensure_loopback_no_proxy() -> None:
    """Prevent macOS system proxies (e.g. ClashX/Surge) from intercepting local 127.0.0.1/localhost LLM tunnels."""
    for key in ("NO_PROXY", "no_proxy"):
        cur = os.environ.get(key, "")
        items = [x.strip() for x in cur.split(",") if x.strip()]
        changed = False
        for host in ("127.0.0.1", "localhost", "::1"):
            if host not in items:
                items.append(host)
                changed = True
        if changed:
            os.environ[key] = ",".join(items)


# What a check answers (ReflectionDecision). A server that can hold a reply to a schema gets it, so the model cannot
# answer with a tool call or another JSON object instead.
_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "task_completed": {"type": "boolean"},
        "should_continue": {"type": "boolean"},
        "next_action_plan": {"type": "string"},
        "command": {"type": "string"},
    },
    "required": ["task_completed", "should_continue", "next_action_plan", "command"],
    "additionalProperties": False,
}


def _is_cleanup(messages: list[dict[str, Any]]) -> bool:
    return bool(messages) and "[MODE: LOW_THINK_STATE_CLEANUP]" in str(messages[-1].get("content"))[:200]


def _has_the_form(content: str, messages: list[dict[str, Any]]) -> bool:
    """Is this the JSON object that was asked for?"""
    try:
        found = json.loads(content[content.index("{") : content.rindex("}") + 1])
    except ValueError:
        return False
    return isinstance(found, dict) and (_is_cleanup(messages) or bool({"task_completed", "should_continue", "need_continue"} & found.keys()))


def _last_words(messages: list[dict[str, Any]]) -> str:
    """What is new in this call: the text of the last message, with a mark for each picture."""
    content = messages[-1].get("content") if messages else ""
    if isinstance(content, str):
        return content
    return "\n".join(str(p.get("text", "[picture]")) for p in content or [] if isinstance(p, dict))


@dataclass
class LLMCallResult:
    content: str
    reasoning_content: str = ""
    elapsed_ms: float = 0.0
    ttft_ms: float | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    taken: int = 0  # sentences of the user that came while it was thought out and are part of it


class Cut(str):
    """In a stream of an answer: what stood before was cut off here, and the answer begins anew with `count` more sentences."""

    count: int

    def __new__(cls, count: int) -> "Cut":
        made = super().__new__(cls, "\n# cut off: the user has said something more\n")
        made.count = count
        return made


MAX_CUTS = 6  # then an answer is written to its end
END = object()


class DualModeLLM(Protocol):
    last_usage: dict[str, Any]
    last_ttft_ms: float | None

    def stream_fast_action(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]: ...
    async def reflect_low_thinking(self, messages: list[dict[str, Any]]) -> LLMCallResult: ...
    async def aclose(self) -> None: ...


class UnifiedDualModeLLM:
    def __init__(
        self,
        cfg: LLMConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
        session_id: str | None = None,
    ):
        self.cfg = cfg
        self.session_id: str = session_id or f"s_{uuid.uuid4().hex[:16]}"
        _ensure_loopback_no_proxy()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(cfg.timeout_s, connect=10.0),
            mounts=_local_connections(),
        )
        self.last_usage: dict[str, Any] = {}
        self.last_ttft_ms: float | None = None
        self.on_call: Callable[[dict[str, Any]], None] | None = None  # told about every finished, failed or cut call
        self._dedup_checked: bool = False
        self._dedup_enabled: bool = False
        self._uploaded_img_keys: set[str] = set()
        self._fallback_active: bool = False
        self._answering, self._cuts = False, 0
        self._news: list[str] = []  # said while the present answer is being written
        self._news_came = asyncio.Event()

    def for_session(self, session_id: str) -> "UnifiedDualModeLLM":
        """Create a lightweight session-isolated client sharing the underlying HTTP pool."""
        child = UnifiedDualModeLLM(self.cfg, http_client=self._client, session_id=session_id)
        child._dedup_checked = self._dedup_checked
        child._dedup_enabled = self._dedup_enabled
        child._fallback_active = self._fallback_active
        return child

    def _can_fallback(self) -> bool:
        fb_url = (self.cfg.fallback_base_url or "").strip().rstrip("/")
        return bool(fb_url) and not self._fallback_active and fb_url != self.cfg.base_url.rstrip("/")

    def _activate_fallback(self, reason: str) -> bool:
        if not self._can_fallback():
            return False
        fb_url = self.cfg.fallback_base_url.strip().rstrip("/")
        if not fb_url.endswith("/v1"):
            fb_url = f"{fb_url}/v1"
        self.cfg.base_url = fb_url
        if self.cfg.fallback_model:
            self.cfg.model = self.cfg.fallback_model.strip()
        if self.cfg.fallback_api_key_value:
            self.cfg.api_key_value = self.cfg.fallback_api_key_value.strip()
            self.cfg.api_key_cleared = False
        self._fallback_active = True
        self._dedup_checked = True
        self._dedup_enabled = False
        self._uploaded_img_keys.clear()
        print(
            f"[LLM FALLBACK] Primary unreachable ({reason}) -> switched to {self.cfg.base_url} ({self.cfg.model})",
            flush=True,
        )
        return True

    def _base_root(self) -> str:
        b = self.cfg.base_url.rstrip("/")
        return b[:-3] if b.endswith("/v1") else b

    async def _ensure_dedup_probe(self) -> bool:
        if self._dedup_checked:
            return self._dedup_enabled
        self._dedup_checked = True
        try:
            resp = await self._client.get(f"{self._base_root()}/_dedup_health", timeout=1.5)
            if resp.status_code == 200 and resp.json().get("image_dedup") is True:
                self._dedup_enabled = True
                print(f"[LLM] Image-dedup proxy detected at {self._base_root()} (1x upload per frame)", flush=True)
        except Exception:
            self._dedup_enabled = False
        return self._dedup_enabled

    def _compress_images(self, messages: list[dict[str, Any]], *, force_upload_keys: set[str] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
        """Replace previously uploaded base64 screenshots with `cache://<sha256>` references."""
        if not self._dedup_enabled:
            return messages, []
        force = force_upload_keys or set()
        newly_sent: list[str] = []
        out_msgs: list[dict[str, Any]] = []
        for msg in messages:
            content = msg.get("content")
            if not isinstance(content, list):
                out_msgs.append(msg)
                continue
            new_parts: list[Any] = []
            changed = False
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    iu = part.get("image_url")
                    url = iu.get("url") if isinstance(iu, dict) else None
                    if isinstance(url, str) and url.startswith("data:image/"):
                        key = hashlib.sha256(url.encode("ascii")).hexdigest()[:24]
                        changed = True
                        if key in self._uploaded_img_keys and key not in force:
                            new_parts.append({"type": "image_url", "image_url": {"url": f"cache://{key}"}})
                        else:
                            new_parts.append({"type": "image_url", "image_url": {"url": url, "cache_key": key}})
                            newly_sent.append(key)
                        continue
                new_parts.append(part)
            out_msgs.append({**msg, "content": new_parts} if changed else msg)
        return out_msgs, newly_sent

    def _is_opencode_endpoint(self) -> bool:
        u = (self.cfg.base_url or "").strip().lower()
        key = sanitize_api_token(self.cfg.api_key())
        return ("opencode.ai" in u) or key.startswith("oc_sk_")

    def _headers(self) -> dict[str, str]:
        safe_sid = sanitize_ascii_field(self.session_id) or "default"
        headers = {
            "Content-Type": "application/json",
            "X-SkyDive-Session-Id": safe_sid,
        }
        if key := sanitize_api_token(self.cfg.api_key()):
            headers["Authorization"] = f"Bearer {key}"
        if self._is_opencode_endpoint():
            headers["x-opencode-session"] = safe_sid if safe_sid.startswith("ses_") else f"ses_{safe_sid}"
        return headers

    def _endpoint(self) -> str:
        base = sanitize_ascii_field(self.cfg.base_url).rstrip("/")
        return f"{base}/chat/completions"

    @property
    def _dialect(self) -> Dialect:
        """How this model is spoken to. A public service of others never gets what only one's own server knows."""
        found, url = dialect_of(self.cfg), (self.cfg.base_url or "").strip().lower()
        others = "api.openai.com" in url or "generativelanguage.googleapis.com" in url or self._is_opencode_endpoint()
        return PLAIN if others and "chat_template_kwargs" in found.fast(self.cfg) else found

    def build_fast_action_payload(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_tokens": self.cfg.action_max_tokens,
            "temperature": 0.1,
        }
        return {**payload, **self._dialect.fast(self.cfg)}

    def _check_format(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """The state cleanup is asked through here too and answers other fields."""
        if self._dialect.schema and not _is_cleanup(messages):
            return {"type": "json_schema", "json_schema": {"name": "check", "schema": _CHECK_SCHEMA}}
        return {"type": "json_object"}

    def build_low_reflect_payload(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": messages,
            "stream": False,
            "temperature": 0.2,
            "max_tokens": self.cfg.reflect_max_tokens,
            "response_format": self._check_format(messages),
        }
        return {**payload, **self._dialect.check(self.cfg)}

    def _report(self, call: str, messages: list[dict[str, Any]], start: float, error: BaseException | None = None, **more: Any) -> None:
        if self.on_call is not None:
            self.on_call({
                "call": call,
                "model": self.cfg.model,
                "base_url": self.cfg.base_url,
                "turns": len(messages),
                "asked": _last_words(messages),
                "ms": round((time.perf_counter() - start) * 1000, 1),
                "error": f"{type(error).__name__}: {error}" if error else None,
                **more,
            })

    async def stream_fast_action(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        start, answer, error = time.perf_counter(), [], None
        try:
            async with aclosing(self._stream_with_news(messages)) as pieces:
                async for piece in pieces:
                    answer.append(piece)
                    yield piece
        except BaseException as exc:
            error = exc
            raise
        finally:
            self._report("fast", messages, start, error, first_ms=self.last_ttft_ms, usage=dict(self.last_usage), answer="".join(answer))

    # ------------------------------------------------------------------ words that come while the model answers
    reads_ahead = False  # True: `read_ahead` lets the model read the screen before the request is complete

    async def read_ahead(self, messages: list[dict[str, Any]], image: bytes) -> bool:
        return False

    async def take_in(self, text: str) -> bool:
        """Words for the answer that is being written: it stops there and begins anew, knowing them. False: nothing is being
        written, so they belong into the next question."""
        if not self._answering or self._cuts >= MAX_CUTS:
            return False
        self._news = [*self._news, text]
        self._news_came.set()
        return True

    def _begin_answer(self) -> None:
        self._answering, self._cuts, self._news = True, 0, []
        self._news_came.clear()

    def _next_news(self) -> list[str]:
        """What has come since; with nothing new the answer is over and takes no more."""
        news, self._news = self._news, []
        self._news_came.clear()
        self._answering, self._cuts = bool(news), self._cuts + bool(news)
        return news

    async def _or_news(self, work: Awaitable[Any]) -> Any:
        """The result of `work`, or None when the user has said something."""
        job, news = asyncio.ensure_future(work), asyncio.ensure_future(self._news_came.wait())
        try:
            await asyncio.wait({job, news}, return_when=asyncio.FIRST_COMPLETED)
            return None if self._news_came.is_set() else job.result()
        finally:
            for task in (job, news):
                task.cancel()
            await asyncio.gather(job, news, return_exceptions=True)

    async def _stream_with_news(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        self._begin_answer()
        try:
            while True:
                written: list[str] = []
                async with aclosing(self._stream_in_pixels(messages)) as pieces:
                    while (piece := await self._or_news(anext(pieces, END))) is not None and piece is not END:
                        written.append(piece)
                        yield piece
                if not (news := self._next_news()):
                    return
                cut = Cut(len(news))
                messages = [*messages, {"role": "assistant", "content": "".join(written) + cut}, {"role": "user", "content": "\n".join(news)}]
                yield cut
        finally:
            self._answering = False

    async def _check_with_news(self, messages: list[dict[str, Any]]) -> LLMCallResult:
        self._begin_answer()
        taken = 0
        try:
            while True:
                res = await self._or_news(self._check_in_pixels(messages))
                if not (news := self._next_news()):
                    return replace(res, taken=taken)
                taken += len(news)
                messages = [*messages, {"role": "assistant", "content": Cut(len(news)).strip()}, {"role": "user", "content": "\n".join(news)}]
        finally:
            self._answering = False

    async def _stream_in_pixels(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        """The answer line by line when its places have to be translated, else as it comes."""
        asked, size = for_model(messages) if self._dialect.thousandths else (messages, None)
        rest = ""
        async with aclosing(self._stream_fast_action(asked)) as pieces:
            async for piece in pieces:
                if size is None:
                    yield piece
                    continue
                *lines, rest = (rest + piece).split("\n")
                for line in lines:
                    yield to_pixels(line, size) + "\n"
        if rest and size is not None:
            yield to_pixels(rest, size)

    async def _check_in_pixels(self, messages: list[dict[str, Any]]) -> LLMCallResult:
        asked, size = for_model(messages) if self._dialect.thousandths else (messages, None)
        res = await self._reflect_low_thinking(asked)
        return res if size is None else replace(res, content=plan_to_pixels(res.content, size))

    async def _stream_fast_action(self, messages: list[dict[str, Any]]) -> AsyncIterator[str]:
        await self._ensure_dedup_probe()
        self.last_usage = {}
        self.last_ttft_ms = None
        t0 = time.perf_counter()

        force_keys: set[str] | None = None
        for attempt in range(3):
            wire_msgs, newly_sent = self._compress_images(messages, force_upload_keys=force_keys)
            payload = self.build_fast_action_payload(wire_msgs)
            yielded_any = False
            try:
                async with self._client.stream("POST", self._endpoint(), headers=self._headers(), json=payload) as resp:
                    if resp.status_code == 409 and attempt == 0:
                        raw_err = await resp.aread()
                        try:
                            missing = set(json.loads(raw_err).get("missing_keys") or [])
                        except Exception:
                            missing = set(self._uploaded_img_keys)
                        self._uploaded_img_keys.difference_update(missing)
                        force_keys = missing or set(self._uploaded_img_keys)
                        continue
                    if resp.status_code in (502, 503, 504) and self._activate_fallback(f"HTTP {resp.status_code}"):
                        force_keys = None
                        continue
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                        raise RuntimeError(f"Fast action LLM HTTP {resp.status_code}: {body}")
                    self._uploaded_img_keys.update(newly_sent)
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            ev = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if ev.get("error") is not None:
                            # Normal stream completion would flush a potentially truncated action.
                            raise RuntimeError("Fast action LLM stream error")
                        if isinstance(ev.get("usage"), dict):
                            self.last_usage = ev["usage"]
                        choices = ev.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            if self.last_ttft_ms is None:
                                self.last_ttft_ms = (time.perf_counter() - t0) * 1000.0
                            yielded_any = True
                            yield content
                    break
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError, httpx.ReadTimeout) as exc:
                if not yielded_any and self._activate_fallback(type(exc).__name__):
                    force_keys = None
                    continue
                raise

    async def reflect_low_thinking(self, messages: list[dict[str, Any]]) -> LLMCallResult:
        start = time.perf_counter()
        call = "cleanup" if _is_cleanup(messages) else "check"
        try:
            res = await (self._reflect_low_thinking(messages) if call == "cleanup" else self._check_with_news(messages))
        except BaseException as exc:
            self._report(call, messages, start, exc)
            raise
        self._report(call, messages, start, usage=dict(res.usage), answer=res.content, thought=res.reasoning_content)
        return res

    async def _reflect_low_thinking(self, messages: list[dict[str, Any]]) -> LLMCallResult:
        await self._ensure_dedup_probe()
        t0 = time.perf_counter()
        force_keys: set[str] | None = None
        resp: httpx.Response | None = None
        for attempt in range(3):
            wire_msgs, newly_sent = self._compress_images(messages, force_upload_keys=force_keys)
            payload = self.build_low_reflect_payload(wire_msgs)
            try:
                resp = await self._client.post(self._endpoint(), headers=self._headers(), json=payload)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.RemoteProtocolError, httpx.ReadTimeout) as exc:
                if self._activate_fallback(type(exc).__name__):
                    force_keys = None
                    continue
                raise
            if resp.status_code == 409 and attempt == 0:
                try:
                    missing = set(resp.json().get("missing_keys") or [])
                except Exception:
                    missing = set(self._uploaded_img_keys)
                self._uploaded_img_keys.difference_update(missing)
                force_keys = missing or set(self._uploaded_img_keys)
                continue
            if resp.status_code in (502, 503, 504) and self._activate_fallback(f"HTTP {resp.status_code}"):
                force_keys = None
                continue
            if resp.status_code < 400:
                self._uploaded_img_keys.update(newly_sent)
            break
        assert resp is not None
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if resp.status_code >= 400:
            raise RuntimeError(f"Reflection LLM HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        self.last_usage = usage
        choices = data.get("choices") or []
        msg = choices[0].get("message") if choices else {}
        content = (msg.get("content") or "").strip() if isinstance(msg, dict) else ""
        reasoning = (msg.get("reasoning_content") or msg.get("reasoning") or "").strip() if isinstance(msg, dict) else ""
        if not _has_the_form(content, messages):
            # Reasoning hit reflect_max_tokens inside <think>, or the answer has another form (DeepSeek sometimes writes a tool
            # call). Ask at once for the JSON, with thinking disabled; the wrong answer stays out of the conversation.
            rescue_msgs = list(wire_msgs) + [
                {
                    "role": "user",
                    "content": (
                        f"[Completed reasoning excerpt]\n{reasoning[-2000:]}\n\n"
                        "Output ONLY the final valid JSON object with exact keys: "
                        "task_completed, should_continue, next_action_plan, command."
                    ),
                }
            ]
            rescue_payload = self.build_fast_action_payload(rescue_msgs)
            rescue_payload["stream"] = False
            rescue_payload.pop("stream_options", None)
            rescue_payload["max_tokens"] = 2048  # room for a command
            rescue_payload["response_format"] = self._check_format(messages)
            r2 = await self._client.post(self._endpoint(), headers=self._headers(), json=rescue_payload)
            if r2.status_code < 400:
                c2 = r2.json().get("choices") or []
                m2 = c2[0].get("message") if c2 else {}
                second = (m2.get("content") or "").strip() if isinstance(m2, dict) else ""
                content = second if second and (not content or _has_the_form(second, messages)) else content
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return LLMCallResult(
            content=content,
            reasoning_content=reasoning,
            elapsed_ms=elapsed_ms,
            usage=usage,
        )

    async def prefill_cache(self, messages: list[dict[str, Any]]) -> float:
        """Warm-up prefill request (max_tokens=1) to populate GPU KV cache after a window rollover.

        For dual-template endpoints where `chat` and `thinking` templates use distinct prefix headers,
        warms BOTH the fast (`chat`) and slow (`thinking/low`) prefix trees so the next fast AND
        slow calls both hit 100% of the rolled-over KV cache immediately.
        """
        start = time.perf_counter()
        await self._ensure_dedup_probe()
        req_msgs = for_model(messages)[0] if self._dialect.thousandths else list(messages)
        if not req_msgs or req_msgs[-1].get("role") != "user":
            req_msgs.append({"role": "user", "content": "[PREFILL]"})
        req_msgs, newly_sent = self._compress_images(req_msgs)

        async def _send(payload: dict[str, Any]) -> None:
            resp = await self._client.post(self._endpoint(), headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Prefill HTTP {resp.status_code}: {resp.text[:200]}")

        fast_payload = self.build_fast_action_payload(req_msgs)
        fast_payload["stream"] = False
        fast_payload.pop("stream_options", None)
        fast_payload["max_tokens"] = 1

        t0 = time.perf_counter()
        if self._dialect.two_openings:
            slow_payload = self.build_low_reflect_payload(req_msgs)
            slow_payload.pop("response_format", None)
            slow_payload["max_tokens"] = 1
            await asyncio.gather(_send(fast_payload), _send(slow_payload))
        else:
            await _send(fast_payload)
        self._uploaded_img_keys.update(newly_sent)
        self._report("prefill", messages, start)
        return (time.perf_counter() - t0) * 1000.0

    async def detect_max_model_len(self) -> int | None:
        """Query OpenAI-compatible `/v1/models` to read deployed server `max_model_len` (best-effort)."""
        try:
            url = f"{self.cfg.base_url.rstrip('/')}/models"
            resp = await self._client.get(url, headers=self._headers(), timeout=3.0)
            if resp.status_code >= 400:
                return None
            items = resp.json().get("data") or []
            for item in items:
                if isinstance(item, dict) and item.get("id") == self.cfg.model:
                    val = item.get("max_model_len")
                    if isinstance(val, int) and val > 0:
                        return val
            for item in items:
                if isinstance(item, dict) and isinstance(item.get("max_model_len"), int):
                    return int(item["max_model_len"])
        except Exception:
            return None
        return None

    async def release_remote_session(self) -> None:
        """Best-effort cleanup of this session's image-dedup bucket on the remote proxy."""
        if not self._dedup_enabled or not self._uploaded_img_keys:
            return
        try:
            await self._client.delete(
                f"{self._base_root()}/_dedup_session/{self.session_id}",
                headers=self._headers(),
                timeout=2.0,
            )
        except Exception:
            pass
        finally:
            self._uploaded_img_keys.clear()

    async def aclose(self) -> None:
        await self.release_remote_session()
        if self._owns_client:
            await self._client.aclose()
