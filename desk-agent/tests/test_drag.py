"""The drag tool: same guards as a click, one window only, and the button is always released.
Fake windows and input only, as in test_guards."""
import ctypes
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_guards import FG, Patched  # noqa: E402

import executor as ex  # noqa: E402

DRAG = {"tool": "drag", "point": [500, 100], "to": [500, 900]}


def frame():
    r = ctypes.wintypes.RECT(); ctypes.windll.user32.GetWindowRect(FG, ctypes.byref(r))
    return {"hwnd": FG, "win": (r.left, r.top, r.right, r.bottom), "crop": (0, 0, 1000, 1000)}


class Drag(Patched):
    def setUp(self):
        super().setUp()
        self.moves = []
        for name, fn in (("SetCursorPos", lambda x, y: self.moves.append((x, y))), ("ClipCursor", lambda area: None)):
            p = mock.patch.object(ctypes.windll.user32, name, side_effect=fn)
            p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(ex.h, "mouse_event", side_effect=lambda flags, data=0: ("mouse", flags))
        p.start(); self.addCleanup(p.stop)
        self.under = [("image", "board")]

    def buttons(self):
        return [a[0][1] for a in self.sent if a and a[0][0] == "mouse"]

    def test_drag_presses_moves_and_releases(self):
        result, _ = self.run_act(DRAG, frame=frame())
        self.assertTrue(result.startswith("dragged"), result)
        self.assertEqual(self.buttons(), [0x0002, 0x0004])
        self.assertEqual(self.moves[-2], (900, 500))   # last step lands on "to", then the pointer goes back
        self.assertEqual(self.moves[-1], (100, 500))

    def test_drag_into_another_window_is_not_run(self):
        windows = iter([(FG, "msedge.exe", "Test"), (FG + 1, "msedge.exe", "Other")])
        with mock.patch.object(ex, "target_window", side_effect=lambda px=None, py=None: next(windows)):
            result, _ = self.run_act(DRAG, frame=frame())
        self.assertTrue(result.startswith("NOT RUN"), result)
        self.assertEqual(self.sent, [])

    def test_readonly_task_refuses_drag(self):
        result, _ = self.run_act(DRAG, frame=frame(), readonly=True)
        self.assertTrue(result.startswith("NOT RUN"), result)
        self.assertEqual(self.sent, [])

    def test_button_released_when_the_move_fails(self):
        calls = []

        def flaky(x, y):
            calls.append((x, y))
            if len(calls) == 3:
                raise OSError("pointer lost")
        with mock.patch.object(ctypes.windll.user32, "SetCursorPos", side_effect=flaky):
            with self.assertRaises(OSError):
                self.run_act(DRAG, frame=frame())
        self.assertEqual(self.buttons(), [0x0002, 0x0004])

    def test_drag_without_an_image_is_not_run(self):
        result, _ = self.run_act(DRAG)
        self.assertTrue(result.startswith("NOT RUN"), result)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
