from live_flow import flow
from live_session import Observation
from test_live_session import CLOSE, make, text, words


def drive(s, steps, limit=50, budget=200):
    """Run the stream; after each finished reply do the next step, then stop."""
    steps, events = list(steps), []
    for e in flow(s, limit, budget, {}):
        events.append(e)
        if e.get("end"):
            if steps:
                steps.pop(0)()
            else:
                s.stop.set()
    return events


def test_the_stream_answers_everything_that_arrives_without_being_asked_again():
    core, s = make(words("click 1"), words("click 2"))
    s._queue(Observation("", b"a", tag=1))
    events = drive(s, [lambda: s.push(Observation("", b"b", tag=2))])
    assert text(events) == "click 1click 2"
    assert [e["seen"] for e in events if e.get("end")] == [1, 2]
    assert core.reread == 0 and not s.flowing and not s.writing


def test_busy_model_gets_only_the_newest_screen_but_every_word():
    core, s = make(words("a"), words("b"))
    s._queue(Observation("", b"1", tag=1))

    def meanwhile(n):
        if len(core.seen) == 1 and n == 0:
            for o in (Observation("", b"2", tag=2), Observation("left"), Observation("", b"3", tag=3), Observation("now")):
                s.push(o)

    core.during = meanwhile
    ends = [e for e in drive(s, [lambda: None]) if e.get("end")]
    assert [e["seen"] for e in ends] == [1, 3] and ends[-1]["dropped"] == 1
    assert "left" in core.seen[1] and "now" in core.seen[1]


def test_words_that_change_the_task_cut_the_reply():
    core, s = make(words("click left"), words("click right"))
    s._queue(Observation("left", b"a"))
    core.during = lambda n: n == 2 and len(core.seen) == 1 and s.push(Observation("no, right", None, True))
    events = drive(s, [])
    at = events.index(dict(revised=True))
    assert text(events[at:]) == "click right" and "no, right" in core.seen[1]


def test_the_model_asks_for_time_to_think():
    core, s = make(words("think"), [*map(ord, "hm"), CLOSE, *words("click 5")])
    s._queue(Observation("which?", b"a"))
    events = drive(s, [])
    assert text(events[events.index(dict(revised=True)) :]) == "click 5"
    assert sum("end" in e for e in events) == 1


def test_a_new_screen_enters_long_thinking_and_thinking_goes_on():
    core, s = make(words("think"), [104] * 90 + [CLOSE, *words("old")], [104, CLOSE, *words("new")])
    core.context = 2000
    s._queue(Observation("which?", b"a", tag=1))
    core.during = lambda n: n == 3 and len(core.seen) == 2 and s.push(Observation("", b"b", tag=2))
    events = drive(s, [])
    assert "old" not in text(events) and text(events).endswith("new")
    assert events[-1]["seen"] == 2 or [e for e in events if e.get("end")][-1]["seen"] == 2


def test_thinking_has_an_end_on_a_screen_that_never_rests():
    core, s = make(words("think"), [104] * 200, [104] * 200, words("go"))
    core.context = 4000
    s._queue(Observation("which?", b"a"))
    core.during = lambda n: s.push(Observation("", b"b")) if len(core.seen) in (2, 3) else None
    events = drive(s, [], budget=120)
    assert text(events).endswith("go") and len(core.seen) == 4


def test_what_the_user_said_outlives_the_old_screens():
    core, s = make(*[words("ok")] * 20)
    s._queue(Observation("goal", None, True, None, True))
    n = iter(range(100))
    events = drive(s, [lambda: s.push(Observation("", b"x", tag=next(n)))] * 19)
    assert s.rebuilt >= 1 and "goal" in core.seen[-1]
    assert sum("end" in e for e in events) == 20


def test_words_keep_their_pin_when_a_newer_screen_replaces_theirs():
    core, s = make()
    s._queue(Observation("goal", b"a", True, 1, True))
    s._queue(Observation("", b"b", tag=2))
    assert s.pending[0] == Observation("goal", None, True, None, True)


def test_old_screens_go_first_and_the_words_said_with_them_stay(monkeypatch):
    import live_session
    monkeypatch.setattr(live_session, "PICTURE_ROWS", 120)
    monkeypatch.setattr(live_session, "RECENT_ROWS", 50)
    core, s = make(*[words(f"act{n}") for n in range(7)])
    core.context = 5000
    s._queue(Observation("first", b"a"))
    drive(s, [lambda: s.push(Observation("", b"x"))] * 6)
    shown = core.seen[-1]
    assert "first" in shown and all(f"act{n}" in shown for n in range(6))
    assert s.rebuilt == 1 and len(s.images()) <= 3


def test_what_was_read_before_the_stream_opened_is_answered():
    core, s = make(words("ok"))
    s.push(Observation("goal", None, True, None, True))  # nothing runs yet: read at once
    assert not s.pending
    events = drive(s, [])
    assert sum("end" in e for e in events) == 1


def test_a_push_never_waits_for_the_stream_that_is_about_to_open():
    core, s = make(words("ok"))
    s.claim()  # the stream has asked for the engine and does not have it yet
    assert s.push(Observation("goal"))["queued"]
    assert sum("end" in e for e in drive(s, [])) == 1


def test_a_stop_before_the_stream_has_begun_is_kept():
    core, s = make(words("ok"))
    s.claim()
    s.push(Observation("goal"))
    s.stop.set()
    assert not any("end" in e for e in flow(s, 20, 50, {}))


def test_thinking_first_goes_into_the_log_as_it_was():
    core, s = make([*map(ord, "hm"), CLOSE, *words("a")], [*map(ord, "ok"), CLOSE, *words("b")])
    s._queue(Observation("go", b"1"))
    steps, events = [lambda: s.push(Observation("", b"2"))], []
    for e in flow(s, 50, 200, {}, True):
        events.append(e)
        if e.get("end"):
            steps.pop(0)() if steps else s.stop.set()
    assert text(events) == "ab" and "".join(e.get("thinking", "") for e in events) == "hmok"
    assert "hm" in core.seen[1]


def test_thoughts_that_find_no_end_are_answered_all_the_same():
    core, s = make([104] * 300, words("go"))
    core.context = 4000
    s._queue(Observation("which?", b"a"))
    run = flow(s, 50, 100, {}, True)
    events = []
    for e in run:
        events.append(e)
        if e.get("end"):
            s.stop.set()
    assert text(events).endswith("go") and len(core.seen) == 2


def test_only_now_is_seen_when_the_past_is_left_out():
    core, s = make(words("act1"), words("act2"), words("act3"), words("act4"))
    s.only_now = True
    s._queue(Observation("goal", b"a", True, 1, True))
    drive(s, [lambda: s.push(Observation("one", b"b", tag=2)), lambda: s.push(Observation("two")), lambda: s.push(Observation("three"))])
    last = core.seen[-1]
    assert "goal" in last and "one" in last and "three" in last
    assert "two" not in last and "act" not in last and len(s.images()) == 1
