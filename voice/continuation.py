"""Per-SSE-request Qwen4 continuation for Basalt 0.7.3.

The side channel carries observations only, never commands. No hidden tokens are
returned by the control channel. The engine must drain a soft stop before an
embedding file can change. Only local, one-image streams opt in.
"""

from contextlib import contextmanager
from pathlib import Path
from threading import Event, Lock, local
from dataclasses import dataclass, field
import re

active = {}
guard = Lock()
scope = local()
# Basalt's serve.api.grammar.GPROMPT_KEY: where grammar-constrained output starts,
# counted in the service's token positions, which know nothing of our inserts.
GPROMPT_KEY = "_gprompt"


def shift_offsets(sampling, inserts):
    """Move the grammar start past every observation inserted before it."""
    if not sampling or sampling.get(GPROMPT_KEY) is None:
        return sampling
    start = int(sampling[GPROMPT_KEY])
    for pos, extra, _ in inserts:
        if pos <= start:
            start += len(extra)
    return {**sampling, GPROMPT_KEY: start}


@dataclass
class Update:
    ids: list
    file: object
    image: dict
    ack: Event = field(default_factory=Event)
    accepted: bool = False
    stats: dict = field(default_factory=dict)


class Turn:
    def __init__(self, images):
        self.images = images
        self.pending = None
        self.closed = False
        self.close_token = None
        self.inserts = []
        self.files = []
        self.lock = Lock()
        self.sender = Lock()
        self.preparing = Event()
        self.prepared = Event()

    def close(self):
        with self.lock:
            self.closed = True
            if self.pending:
                self.pending.ack.set()
        for file in self.files:
            Path(file).unlink(missing_ok=True)

    def append(self, handler, api, req):
        with self.sender:
            if self.closed or len(self.images) >= 5:
                return False
            self.prepared.clear()
            self.preparing.set()
            try:
                return self.prepare(handler, api, req)
            finally:
                self.preparing.clear()
                self.prepared.set()

    def prepare(self, handler, api, req):
        new = only_image(req)
        note = req.pop("observation", "")
        if not isinstance(note, str) or len(note) > 4096:
            raise ValueError("invalid observation")
        combined = dict(req, messages=[dict(role="user", content=self.images + new)])
        messages, tools, kw = api.openai_to_messages(combined)
        handler._open_live("observe-" + req["live_update"], req)
        handler._take_turn(False, messages=messages)
        svc = handler.svc
        svc.load()
        ids, _, _ = svc.prepare(
            messages, tools, kw, 1, image_access=handler._image_access()
        )
        path = svc.embeddings.path
        if not path:
            raise ValueError("missing vision data")
        svc.embeddings.path = None
        try:

            def special(literal):
                (token,) = svc.tok.encode(literal, parse_special=True)
                return token

            start = special("<|vision_start|>")
            end = special("<|vision_end|>")
            pad = special(svc.dialect.image_pad)
            left = len(ids) - 1 - ids[::-1].index(start)
            right = ids.index(end, left + 1)
            if (
                ids.count(start) != len(self.images) + 1
                or right <= left + 1
                or set(ids[left + 1 : right]) != {pad}
            ):
                raise ValueError("invalid vision span")

            def plain(text):
                return svc.tok.encode(text, parse_special=False)

            def control(text):
                return svc.tok.encode(text, parse_special=True)

            suffix = (
                control("</think><|im_end|>\n<|im_start|>user\n")
                + ids[left : right + 1]
                + plain(
                    "\nThe screen has changed. Discard the unfinished action. " + note
                )
                + control("<|im_end|>\n<|im_start|>assistant\n<think>")
            )
            update = Update(suffix, path, new[0])
            with self.lock:
                if self.closed or self.pending:
                    return False
                self.files.append(path)
                path = None
                self.pending = update
                self.preparing.clear()
                self.prepared.set()
            if not update.ack.wait(12):
                return False
            return update.stats if update.accepted else False
        finally:
            if path:
                Path(path).unlink(missing_ok=True)


def only_image(req):
    images = [
        v
        for m in req["messages"]
        if isinstance(m.get("content"), list)
        for v in m["content"]
        if v.get("type") == "image_url"
    ]
    if len(images) != 1 or not images[0]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    ):
        raise ValueError("expected one inline PNG")
    return images


@contextmanager
def session(key, req, handler):
    if (
        not re.fullmatch("[a-f0-9]{32}", key)
        or not req.get("stream")
        or not req.get("reasoning_budget_tokens")
    ):
        raise ValueError("invalid continuation stream")
    turn = Turn(only_image(req))
    with guard:
        if key in active:
            raise ValueError("duplicate stream")
        active[key] = turn
    scope.turn = turn
    scope.handler = handler
    try:
        yield
    finally:
        scope.turn = scope.handler = None
        with guard:
            active.pop(key, None)
        turn.close()


def observe(handler, api, req):
    with guard:
        turn = active.get(req.get("live_update"))
    ok = turn is not None and turn.append(handler, api, req)
    handler._json(200, dict(accepted=bool(ok), continuation=ok or {}))


def install(engine_class):
    original = engine_class.generate

    def generate(
        engine,
        ids,
        max_new,
        sampling,
        cancel,
        embeddings=None,
        session=None,
        stop_soon=None,
        pin_session=False,
    ):
        turn = getattr(scope, "turn", None)
        if turn is None or not embeddings:
            yield from original(
                engine,
                ids,
                max_new,
                sampling,
                cancel,
                embeddings,
                session,
                stop_soon,
                pin_session,
            )
            return
        svc = scope.handler.svc
        if turn.close_token is None:
            turn.close_token = svc.think_close_id()
        prompt = list(ids)
        # Basalt may start another pass to force the reasoning delimiter.
        # Rebuild the prefix from engine-token offsets, including prior inserts.
        for pos, extra, file in turn.inserts:
            if pos > len(prompt):
                raise ValueError("continuation prefix lost")
            prompt[pos:pos] = extra
            embeddings = file
        sampling = shift_offsets(sampling, turn.inserts)
        if turn.close_token in list(ids)[-8:]:
            turn.closed = True

        class Soft:
            requested = False

            def is_set(self):
                if stop_soon is not None and stop_soon.is_set():
                    return True
                if not turn.closed and (turn.pending or turn.preparing.is_set()):
                    self.requested = True
                return self.requested

        left = max_new
        awaiting = None
        while left > 0:
            soft = Soft()
            segment = []
            gen = original(
                engine,
                prompt,
                left,
                sampling,
                cancel,
                embeddings,
                session,
                soft,
                pin_session,
            )
            try:
                for token in gen:
                    if token is not None:
                        if awaiting:
                            progress = engine.prompt_progress()
                            awaiting.stats.update(
                                prompt=len(prompt),
                                cached=progress.get("cache"),
                                read_total=progress.get("total"),
                            )
                            awaiting.accepted = True
                            awaiting.ack.set()
                            awaiting = None
                        segment.append(int(token))
                        if int(token) == turn.close_token:
                            turn.closed = True
                    yield token
            finally:
                gen.close()
                if awaiting:
                    awaiting.ack.set()
            left -= len(segment)
            if (
                not soft.requested
                or turn.closed
                or left <= 0
                or (cancel is not None and cancel.is_set())
                or (stop_soon is not None and stop_soon.is_set())
            ):
                return
            if not turn.prepared.wait(10):
                return
            with turn.lock:
                update = turn.pending
                turn.pending = None
            if update is None:
                return
            update.stats.update(
                previous=len(prompt), generated=len(segment), inserted=len(update.ids)
            )
            prompt = prompt + segment
            if len(prompt) + len(update.ids) + left > engine.max_context:
                update.ack.set()
                return
            turn.inserts.append((len(prompt), update.ids, update.file))
            turn.images.append(update.image)
            prompt = prompt + update.ids
            embeddings = update.file
            awaiting = update

    engine_class.generate = generate
