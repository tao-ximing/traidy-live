import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "night" / "hard")]
import sky_run as sr
from live_shell import Action


def cmd(verb, **args):
    return dict(verb=verb, args=args, raw=verb, size=[1280, 536])


def test_pixels_become_thousandths_of_the_screen():
    assert sr.action(cmd("click", x=640, y=268), Action) == Action("left_click", (500.0, 500.0))
    assert sr.action(cmd("click", x=640, y=268, button="right"), Action).kind == "right_click"
    assert sr.action(cmd("click", x=1, y=1, button="middle"), Action) is None


@pytest.mark.parametrize("dy,notches", [(500, -5), (-300, 3), (20, -1), (90000, -30)])
def test_scroll_follows_the_written_rule(dy, notches):
    assert sr.action(cmd("scroll", x=640, y=268, dx=0, dy=dy), Action).notches == notches


def test_the_real_configuration_is_changed_where_it_must_be(tmp_path):
    text = sr.config((sr.SKY / "config.toml").read_text(encoding="utf-8"), tmp_path)
    assert "allow_slow_bash = false" in text and "max_steps_per_task = 60" in text and 'model = "deepseek-flash"' in text
    with pytest.raises(RuntimeError):
        sr.config("nothing", tmp_path)


@pytest.fixture
def sky(monkeypatch):
    class Answer:
        ok = True
        raise_for_status = staticmethod(lambda: None)
    monkeypatch.setattr(sr.HTTP, "post", lambda *a, **k: Answer)
    done, notes = [], []
    world = type("W", (), {"do": lambda s, a: done.append(a)})()
    s = sr.Sky(world, None, note=lambda kind, **k: notes.append((kind, k)))
    s.done, s.notes = done, notes
    return s


def test_words_are_noted_and_not_carried_out(sky):
    assert sky.carry_out(cmd("say", text="four")) is None and not sky.done
    assert ("say", {"text": "four"}) in sky.notes and '"say"' in sky.notes[0][1]["line"]


def test_nothing_is_done_after_the_end_or_the_last_step(sky, monkeypatch):
    monkeypatch.setattr(sr, "STEPS", 1)
    assert sky.carry_out(cmd("type", text="a")) is None
    until = time.monotonic() + 3
    while not sky.met and time.monotonic() < until:
        time.sleep(0.01)
    assert sky.carry_out(cmd("type", text="b")) == "the task has ended" and len(sky.done) == 1


def test_other_commands_are_refused_with_what_is_possible(sky):
    assert "use click" in sky.carry_out(cmd("mouse_down", x=1, y=1)) and not sky.done
