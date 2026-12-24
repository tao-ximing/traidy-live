"""The test Edge is found by its profile, not by the PID of our own launch (Edge hands a second launch off and exits)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import test_browser as tb  # noqa: E402


class Proc:
    def __init__(self, pid, name, cmdline):
        self.pid, self.info = pid, {"name": name, "cmdline": cmdline}


class ProfileBrowser(unittest.TestCase):
    def found(self, procs):
        with mock.patch("psutil.process_iter", return_value=procs):
            return tb.profile_browser()

    def test_main_process_of_the_test_profile(self):
        procs = [Proc(10, "msedge.exe", ["msedge.exe"]),                                       # the user's own Edge
                 Proc(11, "msedge.exe", ["msedge.exe", f"--user-data-dir={tb.PROFILE}", "--type=renderer"]),
                 Proc(12, "msedge.exe", ["msedge.exe", f'--user-data-dir="{tb.PROFILE}"', "--no-first-run"])]
        self.assertEqual(self.found(procs), 12)

    def test_other_profiles_are_never_the_test_browser(self):
        procs = [Proc(10, "msedge.exe", ["msedge.exe", r"--user-data-dir=C:\Users\x\AppData\Local\Microsoft\Edge\User Data"]),
                 Proc(13, "chrome.exe", ["chrome.exe", f"--user-data-dir={tb.PROFILE}"])]
        self.assertIsNone(self.found(procs))


class SignedInToNobody(unittest.TestCase):
    """Edge as it behaves: signs in on the first start whatever the settings say, and obeys them from the second."""

    def prepare(self, signs_in, prefs=None, ready=False):
        starts = []
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "Default", "Preferences")
            if prefs is not None:
                os.makedirs(os.path.dirname(path))
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(prefs, f)
            if ready:
                open(os.path.join(d, "signed-out"), "w").close()

            def run():
                with open(path, encoding="utf-8") as f:
                    now = json.load(f)
                starts.append(now["signin"]["allowed"])
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({**now, "account_info": [{}] if signs_in(len(starts)) else []}, f)

            with mock.patch.multiple(tb, PREFS=path, READY=os.path.join(d, "signed-out"), run_out_of_sight=run, stop=lambda: None):
                try:
                    tb.prepare()
                finally:
                    self.left = tb.accounts(); self.starts = starts
                    if os.path.exists(path):
                        with open(path, encoding="utf-8") as f:
                            self.prefs = json.load(f)

    def test_new_profile_is_used_only_after_two_clean_starts(self):
        self.prepare(lambda n: n == 1)
        self.assertEqual((self.left, self.starts), (0, [False] * 3))

    def test_profile_already_signed_in_is_signed_out_and_keeps_its_settings(self):
        self.prepare(lambda n: False, {"account_info": [{}], "download": {"x": 1}})
        self.assertEqual((self.left, len(self.starts), self.prefs["download"]), (0, 2, {"x": 1}))

    def test_clean_profile_is_not_started_again(self):
        self.prepare(lambda n: True, {"account_info": []}, ready=True)
        self.assertEqual(self.starts, [])

    def test_a_preparation_that_was_cut_off_is_done_again(self):
        self.prepare(lambda n: n == 1, {"signin": {"allowed": False}})
        self.assertEqual((self.left, len(self.starts)), (0, 3))

    def test_no_tests_while_it_keeps_signing_in(self):
        with self.assertRaises(SystemExit):
            self.prepare(lambda n: True)
        self.assertEqual(len(self.starts), tb.TRIES)


if __name__ == "__main__":
    unittest.main()
