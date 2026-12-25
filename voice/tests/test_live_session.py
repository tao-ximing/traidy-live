import pytest
from live_session import Observation, Session, Turn, observation

STOP, CLOSE = 0, 1


class Fake:
    """Checks the one promise that matters: each run extends what the engine already holds."""

    context = 400
    close_id = CLOSE
    stop_ids = frozenset({STOP})

    def __init__(self, replies):
        self.replies = list(replies)
        self.held = []
        self.reread = 0
        self.seen = []
        self.during = None

    def turn(self, role, parts):
        images = tuple(p for p in parts if isinstance(p, bytes))
        words = "".join(p for p in parts if isinstance(p, str))
        return Turn((*map(ord, role[0] + words), *(9,) * 20 * len(images), 2), images)

    def opener(self, think):
        return (3, 4) if think else (3, 5)

    def ending(self):
        return (2,)

    def cut(self, thinking):
        return ((CLOSE,) if thinking else ()) + tuple(map(ord, "#cut"))

    def decode(self, ids):
        return "".join(map(chr, ids))

    def reused(self):
        return None

    def run(self, ids, images, limit, soft, sampling):
        assert ids.count(9) == 20 * len(images)
        if ids[: len(self.held)] != self.held:
            self.reread += 1
        self.held = list(ids)
        if limit == 1:
            yield 65
            return
        self.seen.append(self.decode(ids))
        for n, t in enumerate(self.replies.pop(0)):
            if soft is not None and soft.is_set():
                return
            yield t
            self.held = list(ids) + [*self.out(ids, n)]
            if self.during:
                self.during(n)

    def out(self, ids, n):
        return []


def text(events):
    return "".join(e.get("text", "") for e in events)


def words(s):
    return [*map(ord, s), STOP]


def make(*replies):
    core = Fake(replies)
    return core, Session(core, (7, 7), reserve=50)


def test_every_run_extends_the_last_one():
    core, s = make(words("click"), [*map(ord, "hm"), CLOSE, *words("plan")], words("type"))
    s.push(Observation("go", b"a"))
    assert text(s.act(50)) == "click"
    s.push(Observation("", b"b"))
    events = list(s.act(50, think=True))
    assert text(events) == "plan"
    assert "".join(e.get("thinking", "") for e in events) == "hm"
    s.push(Observation("next"))
    assert text(s.act(50)) == "type"
    assert core.reread == 0


def test_words_interrupt_and_the_new_reply_has_read_them():
    core, s = make(words("click left"), words("click right"))
    s.push(Observation("left", b"a"))

    def say(n):
        if n == 2 and len(core.seen) == 1:
            s._queue(Observation("no, right", None, True))

    core.during = say
    events = list(s.act(50))
    assert dict(revised=1, said=1) in events
    after = events[events.index(dict(revised=1, said=1)) :]
    assert text(after) == "click right"
    assert "no, right" in core.seen[1]
    assert events[-1]["revisions"] == 1


def test_a_screen_does_not_cut_a_short_action_unless_asked():
    for on_frame, revised in ((False, 0), (True, 1)):
        core, s = make(words("click"), words("click"))
        core.during = lambda n, c=core, s=s: n == 1 and len(c.seen) == 1 and s._queue(Observation("", b"n"))
        assert list(s.act(50, on_frame=on_frame))[-1]["revisions"] == revised


def test_waiting_screens_collapse_to_the_newest_and_words_stay():
    _, s = make()
    for o in (Observation("one", b"a"), Observation("", b"b"), Observation("two"), Observation("", b"c")):
        s._queue(o)
    assert [(o.text, o.image) for o in s.pending] == [("one", None), ("two", None), ("", b"c")]
    assert s.dropped_frames == 2


def test_full_context_keeps_pinned_and_newest():
    _, s = make()
    s.push(Observation("GOAL"), pinned=True)
    for n in range(30):
        s.push(Observation(f"step{n:02}", b"x"))
    kept = s.core.decode([t for t in s.ids() if t > 9])
    assert s.rebuilt and "GOAL" in kept and "step29" in kept and "step00" not in kept
    assert len(s.ids()) <= s.core.context - s.reserve


def test_stop_leaves_a_closed_turn():
    core, s = make(words("click left"))
    core.during = lambda n: n == 2 and s.stop.set()
    events = list(s.act(50))
    assert events[-1]["stopped"] and s.turns[-1].ids[-1] == 2


@pytest.mark.parametrize("bad", [{}, dict(text=3), dict(text="x" * 9000), dict(image="AAAA"), dict(image="%%")])
def test_bad_observations_are_refused(bad):
    with pytest.raises(ValueError):
        observation(bad)


def test_a_reply_the_engine_cut_short_goes_on_from_its_last_token():
    core, s = make([*map(ord, "click")], words(" 5 7"))
    s.push(Observation("go"))
    events = list(s.act(50))
    assert text(events) == "click 5 7"
    assert core.seen[1].endswith("click") and events[-1]["resumed"] == 1


def test_an_engine_that_writes_nothing_more_is_not_asked_forever():
    core, s = make([*map(ord, "cl")], [], [])
    s.push(Observation("go"))
    assert text(s.act(50)) == "cl"


def test_a_cut_reply_is_marked_and_a_whole_one_is_not():
    core, s = make(words("click left"), words("click right"))
    core.during = lambda n: n == 2 and len(core.seen) == 1 and s._queue(Observation("no", None, True))
    list(s.act(50))
    marked = ["#cut" in core.decode([t for t in turn.ids if t > 9]) for turn in s.turns]
    assert marked == [True, False, False]


def test_words_right_after_the_last_token_still_change_the_reply():
    core, s = make(words("left"), words("right"))
    core.during = lambda n: n == 4 and len(core.seen) == 1 and s.push(Observation("no", None, True))
    events = list(s.act(50))
    assert events[-1]["revisions"] == 1 and not s.pending and not s.writing


def test_whole_messages_are_appended_and_read_with_the_action():
    core, s = make(words("click"), words("type"))
    s.follow([("user", ["go", b"img"])])
    list(s.act(50))
    list(s.act(50, history=[("assistant", ["ran"]), ("user", ["next", b"a", b"b"])]))
    assert core.reread == 0 and "aran" in core.seen[1] and len(s.images()) == 3


def test_words_are_left_for_the_answer_being_written_and_for_nothing_else():
    core, s = make(words("click left"), words("click right"))
    assert s.leave(Observation("too early")) is None and s.pending == []
    left = []
    core.during = lambda n: n == 3 and not left and left.append(s.leave(Observation("no, right", interrupts=True)))
    s.push(Observation("go"))
    events = list(s.act(50))
    assert left[0]["queued"] and dict(revised=1, said=1) in events and text(events).endswith("click right")
    assert s.leave(Observation("too late")) is None and s.pending == []


def test_a_push_for_a_running_answer_does_not_wait_for_a_turn(monkeypatch):
    import live_session

    _, s = make()
    monkeypatch.setitem(live_session.sessions, "a" * 32, s)
    said, turns = [], []

    class Handler:
        def _json(self, code, body):
            said.append(body)

    ask = {"live_session": "a" * 32, "op": "push", "text": "right", "interrupts": True, "while_writing": True}
    live_session.serve(Handler(), ask, lambda: turns.append(1))
    s.writing = True
    live_session.serve(Handler(), ask, lambda: turns.append(1))
    assert [b["queued"] for b in said] == [False, True] and turns == [] and len(s.pending) == 1
