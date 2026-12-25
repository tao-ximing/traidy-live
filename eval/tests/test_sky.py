import pytest

import sky as sr
from desk import Action


def cmd(verb, **args):
    return dict(verb=verb, args=args, raw=verb, size=[1280, 536])


def test_pixels_become_thousandths_of_the_screen():
    assert sr.action(cmd("click", x=640, y=268)) == Action("left_click", (500.0, 500.0))
    assert sr.action(cmd("click", x=640, y=268, button="right")).kind == "right_click"
    assert sr.action(cmd("click", x=1, y=1, button="middle")).kind == "left_click"


@pytest.mark.parametrize("dy,notches", [(500, -5), (-300, 3), (20, -1), (90000, -30)])
def test_scrolling_down_is_positive_pixels(dy, notches):
    assert sr.action(cmd("scroll", x=640, y=268, dx=0, dy=dy)).notches == notches


def test_a_brush_stroke_is_checked_at_both_ends():
    a = sr.action(dict(verb="stroke", args=dict(points=[[0, 0], [960, 540], [1920, 1080]]), size=None))
    assert (a.kind, a.at, a.end) == ("left_click_drag", (0.0, 0.0), (1000.0, 1000.0))


@pytest.fixture
def sky(monkeypatch):
    class Answer:
        ok = True
        raise_for_status = staticmethod(lambda: None)
    monkeypatch.setattr(sr.HTTP, "post", lambda *a, **k: Answer)
    done, notes = [], []
    desk = type("D", (), {"do": lambda s, a, send=None: done.append((a, send))})()
    s = sr.Sky(desk, note=lambda kind, **k: notes.append((kind, k)))
    s.done, s.notes = done, notes
    return s


def test_words_are_noted_and_not_carried_out(sky):
    assert sky.carry_out(cmd("say", text="four")) is None and not sky.done
    assert ("say", {"text": "four"}) in sky.notes and '"say"' in sky.notes[0][1]["line"]


def test_nothing_is_done_after_the_end(sky):
    assert sky.carry_out(cmd("type", text="a")) is None
    sky.end([])
    assert sky.carry_out(cmd("type", text="b")) == "the task has ended" and len(sky.done) == 1


def test_an_unknown_command_is_refused(sky):
    assert "not an action" in sky.carry_out(cmd("teleport")) and not sky.done


def test_the_hands_get_the_command_as_it_was_given(sky, monkeypatch):
    sent = []

    class Hands:
        def __init__(self, **_):
            pass

        async def execute(self, command, frame):
            sent.append((command.verb, command.args, frame.width, frame.height))
            return type("R", (), dict(ok=False, error="too far"))
    monkeypatch.setattr(sr.d.we, "WindowsExecutor", Hands)
    sky.carry_out(cmd("scroll", x=3, y=4, dy=250))
    assert sky.done[0][1]() == "too far" and sent == [("scroll", dict(x=3, y=4, dy=250), 1280, 536)]


def test_the_first_words_say_where_the_files_are(sky, monkeypatch, tmp_path):
    heard = []
    monkeypatch.setattr(sky, "ask", lambda text: heard.append(text))
    sky.work = tmp_path
    sky.hear("Sort them.")
    sky.asked, sky.steps = 0, 1
    sky.hear("Go on.")
    assert heard == [f"Sort them. The files of this task are in {tmp_path}.", "Go on."]
