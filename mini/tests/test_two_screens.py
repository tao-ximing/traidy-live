"""The picture shows the screen the hands work on, also when Windows lists another screen first."""
import sys
import types

import pytest

from skydive_agent.actions import windows_executor as we

LEFT_MAIN = {"left": 0, "top": 0, "width": 300, "height": 200}
RIGHT = {"left": 300, "top": 0, "width": 250, "height": 200}
ALL = {"left": 0, "top": 0, "width": 550, "height": 200}


@pytest.fixture
def grabbed(monkeypatch):
    """Stands in for `mss`; returns a function that sets the listed screens and gives back the one photographed."""
    seen = []

    class Screens:
        monitors: list = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def grab(self, screen):
            seen.append(screen)
            size = (screen["width"], screen["height"])
            return types.SimpleNamespace(size=size, bgra=bytes(size[0] * size[1] * 4))

    monkeypatch.setitem(sys.modules, "mss", types.SimpleNamespace(mss=Screens))
    monkeypatch.setenv("MINISKYDIVE_ALLOW_MSS_SIM", "1")

    def take(*screens):
        Screens.monitors = [ALL, *screens]
        frame = we.capture_windows_screen(max_edge=0)
        return seen[-1], (frame.width, frame.height)

    return take


def test_the_main_screen_is_photographed_when_it_is_listed_second(grabbed):
    screen, size = grabbed({**RIGHT, "is_primary": False}, {**LEFT_MAIN, "is_primary": True})
    assert (screen["left"], size) == (0, (300, 200))


def test_an_older_mss_does_not_say_which_screen_is_the_main_one(grabbed):
    screen, _ = grabbed(RIGHT, LEFT_MAIN)
    assert screen["left"] == 0


def test_a_single_screen_is_photographed_as_before(grabbed):
    screen, _ = grabbed(LEFT_MAIN)
    assert screen["left"] == 0
