"""Client for live_session.py: one conversation that screens and words are pushed into."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from threading import Lock
from uuid import uuid4

import requests


class Live:
    def __init__(self, endpoint: tuple[str, str], system: str, only_now: bool = False) -> None:
        self.url, self.model = endpoint
        if not self.url.startswith("http://127.0.0.1:"):
            raise ValueError("local engine only")
        self.key = uuid4().hex
        self.lock = Lock()  # screens and words are pushed from different threads
        self.http = [requests.Session() for _ in range(3)]  # words and a stop must get through while a reply streams
        for h in self.http:
            h.trust_env = False
        self.info = self._post("open", system=system, only_now=only_now)

    def _post(self, op: str, **fields) -> dict:
        with self.lock:
            res = self.http[0].post(self._url(), json=self._body(op, fields), timeout=60)
        if not res.ok:
            raise RuntimeError(res.text[:300])
        return res.json()

    def _url(self) -> str:
        return self.url + "/v1/chat/completions"

    def _body(self, op: str, fields: dict) -> dict:
        return dict(model=self.model, messages=[], live_session=self.key, op=op, **fields)

    def push(self, text: str = "", image: bytes | None = None, *, pinned=False, interrupts=False, tag=None) -> dict:
        fields = dict(text=text, pinned=pinned, interrupts=interrupts, tag=tag)
        if image is not None:
            fields["image"] = base64.b64encode(image).decode()
        return self._post("push", **fields)

    def act(self, **options) -> Iterator[dict]:
        yield from self._stream("act", options)

    def flow(self, **options) -> Iterator[dict]:
        """Answers to whatever is pushed, until `stop` (live_flow.py)."""
        yield from self._stream("flow", options)

    def _stream(self, op: str, options: dict) -> Iterator[dict]:
        with self.http[1].post(self._url(), json=self._body(op, options), stream=True, timeout=120) as res:
            if not res.ok:
                raise RuntimeError(res.text[:300])
            for line in res.iter_lines(chunk_size=1):
                if line.startswith(b"data:"):
                    yield json.loads(line[5:])

    def stop(self) -> None:
        res = self.http[2].post(self._url(), json=self._body("stop", {}), timeout=10)  # never behind a waiting push
        res.raise_for_status()

    def close(self) -> None:
        self._post("close")
