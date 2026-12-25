"""A session that stays open: screens and words go in at any time, actions come out of one stream.

`act` answers once and has to be asked again. `flow` keeps answering for as long as something new arrives: it takes
what is waiting (every word, only the newest screen), writes one short reply, and looks again. Reading a screen and
writing the action are one engine run, so nothing is asked twice. Each reply names the newest screen it had seen.

The model may answer THINK instead of an action. It then thinks before the real answer, and screens that arrive
meanwhile are read into the thinking instead of waiting for its end.
"""

from __future__ import annotations

from collections.abc import Iterator
from time import perf_counter
from typing import Any

THINK = ("think", '{"action": "think"}', '{"action":"think"}')
WEAVE = 64  # tokens thought between two new screens, or a changing screen would leave no time to think
IDLE_S = 5.0  # a sign of life this often: writing it is how a client that has gone is noticed


class Cut:
    """Event-shaped view the engine polls: does what just arrived end the running reply?"""

    def __init__(self, session: Any, out: list[int], thinking: bool) -> None:
        self.session, self.out, self.thinking = session, out, thinking

    def is_set(self) -> bool:
        s = self.session
        if s.stop.is_set():
            return True
        screens = self.thinking and s._thinking and len(self.out) >= WEAVE
        with s.guard:
            return any(o.interrupts or (screens and o.image is not None) for o in s.pending)


def flow(session: Any, limit: int, budget: int, sampling: dict, think: bool = False) -> Iterator[dict]:
    """Reply to whatever arrives until `stop`. `budget`: thinking tokens for one decision. `think`: before every
    decision, not only when the model asks for it; the thoughts stay in the log."""
    s = session
    with s.engine:
        if not s.flowing:
            s.claim()
        if s.pending or s.owed:
            s.news.set()
        try:
            yield dict(open=True)
            while not s.stop.is_set():
                if not s.news.wait(IDLE_S):
                    yield dict(idle=True)
                    continue
                s.news.clear()
                if (s.pending or s.owed) and not s.stop.is_set():
                    yield from _decide(s, limit, budget, sampling, think)
        finally:
            with s.guard:
                s.flowing = s.writing = False


def _decide(s: Any, limit: int, budget: int, sampling: dict, think: bool) -> Iterator[dict]:
    """One decision: a reply, or thinking and then a reply. Cut and written again when new words change it."""
    start, left = perf_counter(), budget
    while not s.stop.is_set():
        rebuilt = s.rebuilt
        read = s._absorb()
        if s.only_now:
            s.forget_the_past()
        out: list[int] = []
        cut = Cut(s, out, think)
        first, text = None, ""
        for kind, value in s._reply((left if think else 0) + limit, think, cut, sampling, out):
            first = first or (perf_counter() - start) * 1000
            text += value if kind == "text" else ""
            yield {kind: value}
        whole = bool(out) and out[-1] in s.core.stop_ids
        s._close(out)
        if not whole and cut.is_set():
            left -= len(out) if think else 0
            think = think and left > 0
            yield dict(revised=True)
            continue
        if think and not whole and not text and not s.stop.is_set():  # thought to the end of its budget: answer now
            think, left = False, 0
            yield dict(revised=True)
            continue
        if not think and left > 0 and text.strip().lower() in THINK:
            think = True
            yield dict(revised=True)
            continue
        yield dict(
            end=True, seen=s.seen, read=read, first_ms=first, ms=(perf_counter() - start) * 1000,
            tokens=len(s.ids()), written=len(out), rebuilt=s.rebuilt - rebuilt, dropped=s.dropped_frames,
        )
        return
