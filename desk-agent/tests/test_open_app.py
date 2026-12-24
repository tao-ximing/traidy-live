"""open_app reports the app in front even when a store app reuses its frame window handle."""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import executor as ex  # noqa: E402


class OpenApp(unittest.TestCase):
    def run_open(self, title):
        ctx = {"shop": False, "interrupt": threading.Event(), "allow": None}
        with mock.patch.object(ex.apps, "launch", return_value=(True, "launched 'Calculator' by its app id")), \
             mock.patch.object(ex.ctypes.windll.user32, "GetForegroundWindow", return_value=4242), \
             mock.patch.object(ex.h, "title_of", return_value=title), \
             mock.patch.object(ex.time, "sleep"):
            return ex.do_open_app({"tool": "open_app", "name": "Calculator"}, ctx)

    def test_reused_frame_with_the_app_title_is_in_front(self):
        self.assertIn("its window is in front", self.run_open("Calculator"))

    def test_unrelated_window_is_not(self):
        with mock.patch.object(ex.time, "time", side_effect=[0.0] + [10.0] * 20):
            self.assertIn("no new window", self.run_open("Program Manager"))


    def test_window_behind_is_raised_only_when_allowed(self):
        import re
        wins = {7: ("applicationframehost.exe", "Calculator"), 8: ("weixin.exe", "Calculator")}
        calls = []
        with mock.patch.object(ex.protect, "top_windows", return_value=wins), \
             mock.patch.object(ex.protect, "is_protected", side_effect=lambda hw: hw == 8), \
             mock.patch.object(ex.ctypes.windll.user32, "SetForegroundWindow", side_effect=lambda hw: calls.append(hw)), \
             mock.patch.object(ex.ctypes.windll.user32, "GetForegroundWindow", return_value=7), \
             mock.patch.object(ex.ctypes.windll.user32, "ShowWindow"), \
             mock.patch.object(ex.ctypes.windll.user32, "AttachThreadInput"), \
             mock.patch.object(ex.time, "sleep"):
            self.assertTrue(ex.raise_app_window({"calculator"}, {"allow": re.compile("applicationframehost.exe")}))
            self.assertFalse(ex.raise_app_window({"calculator"}, {"allow": re.compile("notepad.exe")}))
        self.assertEqual(calls, [7])


if __name__ == "__main__":
    unittest.main()
