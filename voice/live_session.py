"""One append-only Qwen4 conversation that screens and words keep flowing into.

The model's state can only move forward, so a client that re-sends its whole history
pays for a full read whenever anything before the end differs. Here the token log lives
beside the engine and is only ever extended: an observation is read as soon as it
arrives, and an action starts from a state that has already seen it.

Session holds the log and the ordering rules and knows no Basalt; Core is the engine side.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event, RLock
from time import perf_counter
from typing import Any, Protocol

from live_flow import flow

MAX_NOTE = 8192
MAX_IMAGE = 12 << 20
MAX_REVISIONS = 6
MARGIN = 64  # what the engine keeps free beyond prompt and answer
# The engine holds 256 MiB of pictures, about 55 at 1056x532. One more and every call hands it all of them again.
PICTURE_ROWS = 28000  # tokens of pictures in the log at most
RECENT_ROWS = 7000  # and what is left of them once that is reached: the newest dozen
sessions: dict[str, "Session"] = {}
registry = RLock()


@dataclass(frozen=True)
class Observation:
    text: str = ""
    image: bytes | None = None
    interrupts: bool = False
    tag: int | None = None  # the client's number of this screen
    pinned: bool = False  # stays when old turns are dropped: what the user asked for


@dataclass(frozen=True)
class Turn:
    ids: tuple[int, ...]
    images: tuple[bytes, ...] = ()
    pinned: bool = False
    bare: tuple[int, ...] = ()  # the same turn without its pictures
    answer: bool = False  # the model's own


class Core(Protocol):
    context: int
    close_id: int
    stop_ids: frozenset[int]

    def turn(self, role: str, parts: list[str | bytes]) -> Turn: ...
    def opener(self, think: bool) -> tuple[int, ...]: ...
    def ending(self) -> tuple[int, ...]: ...
    def cut(self, thinking: bool) -> tuple[int, ...]: ...
    def decode(self, ids: list[int]) -> str: ...
    def run(
        self, ids: list[int], images: list[bytes], limit: int, soft: Any, sampling: dict
    ) -> Iterator[int]: ...
    def reused(self) -> int | None: ...


class Interrupt:
    """Event-shaped view the engine polls: stop asked for, or words that change the task."""

    def __init__(self, session: "Session", on_frame: bool) -> None:
        self.session = session
        self.on_frame = on_frame

    def is_set(self) -> bool:
        s = self.session
        return s.stop.is_set() or any(
            o.interrupts or (self.on_frame and o.image is not None) for o in s.pending
        )


@dataclass
class Session:
    core: Core
    head: tuple[int, ...]
    reserve: int = 2048
    turns: list[Turn] = field(default_factory=list)
    pending: list[Observation] = field(default_factory=list)
    stop: Event = field(default_factory=Event)
    guard: RLock = field(default_factory=RLock)
    engine: RLock = field(default_factory=RLock)
    news: Event = field(default_factory=Event)
    writing: bool = False
    flowing: bool = False  # one open stream answers everything (live_flow.py)
    only_now: bool = False  # the model sees what the user asked and the newest screen, not what it did before
    owed: bool = False  # the log ends in something nobody has answered
    door: RLock = field(default_factory=RLock)  # a push that reads by itself and a stream that opens: one after the other
    seen: int | None = None  # tag of the newest screen in the log
    rebuilt: int = 0
    dropped_frames: int = 0
    resumed: int = 0

    def ids(self) -> list[int]:
        return [*self.head, *(t for turn in self.turns for t in turn.ids)]

    def images(self) -> list[bytes]:
        return [i for turn in self.turns for i in turn.images]

    def claim(self) -> None:
        """A stream is about to open: from here on whatever is pushed is left for it."""
        with self.door, self.guard:
            self.stop.clear()
            self.flowing = self.writing = True

    def push(self, new: Observation, pinned: bool = False) -> dict:
        """Take an observation; read it now if the model is idle, else leave it to the running action."""
        start = perf_counter()
        with self.guard:
            self._queue(new)
            if self.writing:
                return dict(queued=True, tokens=len(self.ids()))
        with self.engine:
            read = self._absorb(pinned)
            if read:
                self._read()
        return dict(
            queued=False,
            tokens=len(self.ids()),
            read=read,
            reused=self.core.reused(),
            ms=(perf_counter() - start) * 1000,
        )

    def leave(self, new: Observation) -> dict | None:
        """Leave an observation for the answer that is being written. None: nothing is being written, and nothing was left."""
        with self.guard:
            if not self.writing:
                return None
            self._queue(new)
            return dict(queued=True, tokens=len(self.ids()))

    def extend(self, history: list[tuple[str, list[str | bytes]]]) -> None:
        """Append finished messages as they are, unread: the action that follows reads them in one go."""
        with self.engine:
            if self.pending and not self.writing:
                self._absorb()
            self.turns += [self._turn(role, parts) for role, parts in history]
            self.owed = history[-1][0] == "user" if history else self.owed
            self._fit()

    def follow(self, history: list[tuple[str, list[str | bytes]]]) -> dict:
        """Append finished messages and read them now, ahead of the action that will need them."""
        start = perf_counter()
        with self.engine:
            self.extend(history)
            self._read()
            return dict(tokens=len(self.ids()), rebuilt=self.rebuilt, ms=(perf_counter() - start) * 1000)

    def _queue(self, new: Observation) -> None:
        """Every word is kept. Of the waiting screens only the newest matters: the older ones are already history."""
        if new.image is not None:
            kept = []
            for old in self.pending:
                if old.image is not None:
                    self.dropped_frames += 1
                    if not old.text:
                        continue
                    old = replace(old, image=None, tag=None)
                kept.append(old)
            self.pending = kept
        self.pending = [*self.pending, new]
        self.news.set()

    def _absorb(self, pinned: bool = False) -> int:
        with self.guard:
            waiting, self.pending = self.pending, []
        added = 0
        for item in waiting:
            turn = self._turn("user", [p for p in (item.image, item.text) if p])
            self.turns.append(replace(turn, pinned=pinned or item.pinned))
            added += len(turn.ids)
            if item.tag is not None:
                self.seen = item.tag
        self.owed = self.owed or bool(waiting)
        self._fit()
        return added

    def _turn(self, role: str, parts: list[str | bytes]) -> Turn:
        turn, words = self.core.turn(role, parts), [p for p in parts if isinstance(p, str)]
        bare = self.core.turn(role, words).ids if turn.images and words else ()
        return replace(turn, bare=bare, answer=role == "assistant")

    def forget_the_past(self) -> None:
        """Left: what is pinned, the newest screen, and the newest words if they came after it."""
        screens = [n for n, t in enumerate(self.turns) if t.images]
        newest = screens[-1] if screens else -1
        said = [n for n, t in enumerate(self.turns) if n > newest and not t.answer and not t.pinned]
        keep, kept = {newest, *said[-1:]}, []
        for n, turn in enumerate(self.turns):
            if n in keep:
                kept.append(turn)
            elif turn.pinned:
                kept.append(Turn(turn.bare, (), True) if turn.images else turn)
        self.turns = kept

    def _forget_screens(self) -> None:
        """Old screens go, words and actions stay: what was said and done is short and matters for longer."""
        left, kept = RECENT_ROWS, []
        for turn in reversed(self.turns):
            rows = len(turn.ids) - len(turn.bare) if turn.images else 0
            if rows and kept and rows > left:
                left = 0
                if turn.bare:
                    kept.append(Turn(turn.bare, (), turn.pinned))
                continue
            left -= rows
            kept.append(turn)
        self.turns = kept[::-1]

    def _fit(self) -> None:
        """Out of room: first old screens go, then old words down to half the context. Costs one read of the rest."""
        room = self.core.context - self.reserve
        rows = sum(len(t.ids) - len(t.bare) for t in self.turns if t.images)
        if len(self.ids()) <= room and rows <= PICTURE_ROWS:
            return
        self._forget_screens()
        if len(self.ids()) <= room * 3 // 4:
            self.rebuilt += 1
            return
        left = room // 2 - len(self.head) - sum(len(t.ids) for t in self.turns if t.pinned)
        keep = set()
        for n in range(len(self.turns) - 1, -1, -1):
            turn = self.turns[n]
            if turn.pinned:
                continue
            if keep and len(turn.ids) > left:
                break
            keep.add(n)
            left -= len(turn.ids)
        self.turns = [t for n, t in enumerate(self.turns) if t.pinned or n in keep]
        self.rebuilt += 1
        if len(self.ids()) > room:
            raise ValueError("the newest turn does not fit the context")

    def _read(self) -> None:
        """Advance the engine to the end of the log. The one sampled token is thrown away."""
        for _ in self.core.run(self.ids(), self.images(), 1, None, {}):
            pass

    def act(
        self,
        limit: int = 90,
        think: bool = False,
        on_frame: bool = False,
        sampling: dict | None = None,
        history: list[tuple[str, list[str | bytes]]] | None = None,
    ) -> Iterator[dict]:
        """Write one reply. Words that arrive meanwhile end it, are read, and a new reply starts."""
        start = perf_counter()
        with self.engine:
            self.stop.clear()
            self.extend(history or [])
            with self.guard:
                self.writing = True
            try:
                yield from self._revise(start, limit, think, on_frame, sampling or {})
            finally:
                with self.guard:
                    self.writing = False
            if self.pending and not self.stop.is_set():
                self._absorb()
                self._read()

    def _revise(
        self, start: float, limit: int, think: bool, on_frame: bool, sampling: dict
    ) -> Iterator[dict]:
        first = None
        for revision in range(MAX_REVISIONS + 1):
            self._absorb()
            last = revision == MAX_REVISIONS
            interrupt = Interrupt(self, on_frame)
            out: list[int] = []
            for kind, value in self._reply(limit, think, self.stop if last else interrupt, sampling, out):
                if first is None:
                    first = (perf_counter() - start) * 1000
                yield {kind: value}
            self._close(out)
            with self.guard:  # words that came after the last token still count; later ones wait for a new reply
                again = interrupt.is_set() and not self.stop.is_set() and not last
                self.writing = again
                said = sum(o.interrupts for o in self.pending)
            if not again:
                break
            yield dict(revised=revision + 1, said=said)
        yield dict(
            done=True,
            stopped=self.stop.is_set(),
            revisions=revision,
            first_ms=first,
            ms=(perf_counter() - start) * 1000,
            tokens=len(self.ids()),
            written=len(out),
            reused=self.core.reused(),
            resumed=self.resumed,
            rebuilt=self.rebuilt,
        )

    def _reply(
        self, limit: int, think: bool, soft: Any, sampling: dict, out: list[int]
    ) -> Iterator[tuple[str, str]]:
        opener = self.core.opener(think)
        self._opener = opener
        limit = min(limit, self.core.context - len(self.ids()) - len(opener) - MARGIN)
        thinking, shown, part = think, 0, []
        self._thinking = think
        for token in self._tokens(opener, limit, soft, sampling, out):
            if token in self.core.stop_ids:
                continue
            if thinking and token == self.core.close_id:
                thinking, shown, part = False, 0, []
                self._thinking = False
                continue
            part.append(token)
            text = self.core.decode(part)
            if text.endswith("\ufffd"):
                continue
            if text[shown:]:
                yield ("thinking" if thinking else "text"), text[shown:]
                shown = len(text)

    def _tokens(
        self, opener: tuple[int, ...], limit: int, soft: Any, sampling: dict, out: list[int]
    ) -> Iterator[int]:
        """A reply ends at its stop token, the limit or our own stop. The engine can also end one early, when a
        stop meant for the run before reaches it late: go on from the last token then."""
        while True:
            before = len(out)
            prompt = [*self.ids(), *opener, *out]
            # Where the reply began, for an engine that holds it to JSON: `out` is already part of it.
            held = {**sampling, "_gprompt": len(prompt) - len(out)} if out else sampling
            for token in self.core.run(prompt, self.images(), limit - before, soft, held):
                out.append(token)
                yield token
            ended = bool(out) and out[-1] in self.core.stop_ids
            if ended or len(out) >= limit or soft.is_set() or self.resumed_too_often(before, out):
                return
            self.resumed += 1

    @staticmethod
    def resumed_too_often(before: int, out: list[int]) -> bool:
        """No token since the last try: the engine will not go on."""
        return before > 0 and len(out) == before

    def _close(self, out: list[int]) -> None:
        """Seal the reply. A cut one says so, or the model takes the half line for its own style and repeats it."""
        whole = bool(out) and out[-1] in self.core.stop_ids
        kept = [t for t in out if t not in self.core.stop_ids]
        self.owed = False
        mark = () if whole else self.core.cut(self._thinking)
        self.turns.append(Turn((*self._opener, *kept, *mark, *self.core.ending()), answer=True))


class BasaltCore:
    """Core on the installed Basalt 0.7.3 service object."""

    def __init__(self, svc: Any, name: str) -> None:
        self.svc = svc
        self.name = name
        self.context = svc.engine.max_context
        self.close_id = svc.think_close_id()
        self.stop_ids = frozenset(svc.stop_ids)
        self._opener = {
            True: self._control("<|im_start|>assistant\n<think>"),
            False: self._control("<|im_start|>assistant\n<think></think>"),
        }
        self._ending = self._control("<|im_end|>\n")
        self._no_tools = self._ban("<tool_call>")

    def _ban(self, tag: str) -> dict:
        """No tools are offered here, yet with thinking effort in the system turn the model sometimes writes its
        action as a tool call. The ordinary request avoids that with a second system turn; a session has only one."""
        from serve.api import logit_bias

        ids = self._control(tag)
        if len(ids) != 1:
            return {}
        try:
            return {logit_bias.REQUEST_KEY: logit_bias.checked({"logit_bias": {str(ids[0]): -100}}, self.svc.engine)}
        except ValueError as err:
            print(f"[live session] {tag} stays allowed: {err}", flush=True)
            return {}

    def sampling(self, temperature: float, as_json: bool, schema: dict | None = None) -> dict:
        from serve.api import grammar

        held = {grammar.REQUEST_KEY: {"kind": "json_object"}} if as_json else {}
        if schema:
            held = {grammar.REQUEST_KEY: {"kind": "json_schema", "schema": schema}}
        return {"temperature": temperature, **self._no_tools, **held}

    @staticmethod
    def chances(req: dict) -> dict:
        """top_p and top_k of a request, when it gives them."""
        out = {}
        if req.get("top_p") is not None:
            out["top_p"] = float(req["top_p"])
        if req.get("top_k") is not None:
            out["top_k"] = int(req["top_k"])
        if not 0 < out.get("top_p", 1) <= 1 or not 0 <= out.get("top_k", 0) <= 1000:
            raise ValueError("invalid sampling")
        return out

    def _control(self, text: str) -> tuple[int, ...]:
        return tuple(self.svc.tok.encode(text, parse_special=True))

    def head(self, system: str) -> tuple[int, ...]:
        """The system turn as the model's own encoder writes it, thinking effort included."""
        text = self.svc.render_text(
            [dict(role="system", content=system), dict(role="user", content="x")],
            None,
            dict(enable_thinking=True, reasoning_effort="low"),
        )[0]
        return self._control(text[: text.rindex("<|im_start|>user")])

    def turn(self, role: str, parts: list[str | bytes]) -> Turn:
        """A finished message. An assistant one is written as a reply without thinking."""
        ids = [*(self._opener[False] if role == "assistant" else self._control("<|im_start|>user\n"))]
        images = tuple(p for p in parts if isinstance(p, bytes))
        counts = iter(self._encode(images))
        for part in parts:
            if isinstance(part, bytes):
                pad = self._control(self.svc.dialect.image_pad)
                ids += [*self._control("<|vision_start|>"), *pad * next(counts), *self._control("<|vision_end|>")]
            else:
                ids += self.svc.tok.encode(part, parse_special=False)
        return Turn((*ids, *self._ending), images)

    def _encode(self, images: tuple[bytes, ...]) -> list[int]:
        if not images:
            return []
        with self.svc.fifo:
            path, counts = self.svc.vision.encode(list(images))
        Path(path).unlink(missing_ok=True)
        return list(counts)

    def opener(self, think: bool) -> tuple[int, ...]:
        return self._opener[think]

    def ending(self) -> tuple[int, ...]:
        return self._ending

    def cut(self, thinking: bool) -> tuple[int, ...]:
        return self._control(("</think>" if thinking else "") + "\n# interrupted by new input")

    def decode(self, ids: list[int]) -> str:
        return self.svc.tok.decode(ids)

    def reused(self) -> int | None:
        return self.svc.engine.prompt_progress().get("cache")

    def run(self, ids, images, limit, soft, sampling):
        path = None
        if images:
            with self.svc.fifo:
                path, _ = self.svc.vision.encode(images)
        gen = self.svc.engine.generate(
            ids, limit, sampling, Event(), embeddings=path, session=self.name, stop_soon=soft
        )
        try:
            for token in gen:
                if token is not None:
                    yield int(token)
        finally:
            gen.close()
            if path:
                Path(path).unlink(missing_ok=True)


def picture(raw: Any) -> bytes:
    if not isinstance(raw, str) or len(raw) > MAX_IMAGE:
        raise ValueError("invalid image")
    image = base64.b64decode(raw, validate=True)
    if not image.startswith((b"\x89PNG", b"\xff\xd8")):
        raise ValueError("expected PNG or JPEG")
    return image


def messages(raw: Any) -> list[tuple[str, list[str | bytes]]]:
    """[{role: user|assistant, parts: [{text} | {image}]}]"""
    if not isinstance(raw, list):
        raise ValueError("invalid turns")
    out = []
    for item in raw:
        if item["role"] not in ("user", "assistant"):
            raise ValueError("invalid role")
        parts = [picture(p["image"]) if "image" in p else str(p["text"]) for p in item["parts"]]
        out.append((item["role"], parts))
    return out


def observation(req: dict) -> Observation:
    text = req.get("text", "")
    if not isinstance(text, str) or len(text) > MAX_NOTE:
        raise ValueError("invalid text")
    image = None if req.get("image") is None else picture(req["image"])
    if not text and image is None:
        raise ValueError("empty observation")
    tag = req.get("tag")
    if tag is not None and not isinstance(tag, int):
        raise ValueError("invalid tag")
    return Observation(text, image, bool(req.get("interrupts", False)), tag, bool(req.get("pinned", False)))


def find(key: str) -> Session:
    with registry:
        if key not in sessions:
            raise ValueError("no such live session")
        return sessions[key]


def serve(handler: Any, req: dict, take_turn: Callable[[], None]) -> None:
    """One loopback request: {live_session, op: open|extend|push|act|flow|stop|close, ...}."""
    key, op = req.get("live_session"), req.get("op")
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid live session")
    if op == "stop":
        find(key).stop.set()
        return handler._json(200, dict(ok=True))
    if op == "close":
        with registry:
            gone = sessions.pop(key, None)
        if gone:
            gone.stop.set()
        return handler._json(200, dict(ok=gone is not None))
    if op == "push":
        session, new = find(key), observation(req)
        # Before asking for a turn: with one slot it comes only when the answer these words are for is finished.
        left = session.leave(new)
        if left or req.get("while_writing"):
            return handler._json(200, left or dict(queued=False))
        with session.door:
            if not session.flowing:  # an open stream already holds the turn: only leave it there
                take_turn()
            answer = session.push(new)
        return handler._json(200, answer)
    if op == "open":
        take_turn()
        handler.svc.load()
        core = BasaltCore(handler.svc, key)
        with registry:
            if key in sessions:
                raise ValueError("live session exists")
            session = sessions[key] = Session(core, core.head(str(req.get("system", ""))), only_now=bool(req.get("only_now")))
        if history := messages(req.get("turns", [])):
            session.follow(history)
        return handler._json(200, dict(ok=True, context=core.context))
    if op == "extend":
        session, history = find(key), messages(req.get("turns"))
        take_turn()
        return handler._json(200, session.follow(history))
    if op not in ("act", "flow"):
        raise ValueError("unknown live operation")
    session = find(key)
    limit = int(req.get("max_tokens", 90))
    if not 0 < limit <= 8192:
        raise ValueError("invalid max_tokens")
    history, chances = messages(req.get("turns", [])), BasaltCore.chances(req)
    if op == "flow":
        session.claim()
    try:
        take_turn()
        handler._sse()
    except BaseException:
        if op == "flow":
            session.flowing = session.writing = False
        raise
    sampling = session.core.sampling(req.get("temperature", 0), bool(req.get("json")), req.get("schema")) | chances
    if op == "flow":
        events = flow(session, limit, int(req.get("budget", 300)), sampling, bool(req.get("think")))
    else:
        events = session.act(limit, bool(req.get("think")), bool(req.get("on_frame")), sampling, history)
    try:
        for event in events:
            handler.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
            handler.wfile.flush()
    except OSError:
        session.stop.set()
        for _ in events:  # keep the log and the engine in step after the client left
            pass
