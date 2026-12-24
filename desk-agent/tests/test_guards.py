"""Regression tests for the safety guards (Codex review of v1.6, 2026-12-20). Fake windows and controls only:
no test sends real keyboard or mouse input or reads a real window.

  python -m unittest discover -s tests -v
"""
import ctypes
import os
import re
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image  # noqa: E402

import apps  # noqa: E402
import brain_stream as bs  # noqa: E402
import executor as ex  # noqa: E402
import protect  # noqa: E402
import uia_elements as ue  # noqa: E402

FG = ctypes.windll.user32.GetForegroundWindow()   # used only as an opaque id; never read or sent input to


class FakeWatcher:
    calm = 10

    def latest(self):
        img = Image.new("RGB", (40, 30))
        return img, img

    def wait_calm(self, **k):
        return 0.0

    def settled_since(self):
        return lambda: False


def make_ctx(**over):
    ctx = {"watcher": FakeWatcher(), "ocr": mock.Mock(match=lambda label: None), "allow": re.compile("excel|msedge|notepad"),
           "shop": False, "readonly": False, "expect_tick": [0], "interrupt": threading.Event(), "holo": None,
           "reviewed": True, "elements_hwnd": FG, "phys_base": [0], "frame": None,
           "elements": {"e5": {"ref": "e5", "type": "button", "name": "Add to cart", "rect": (100, 100, 160, 130), "value": "", "state": [], "aid": ""},
                        "e6": {"ref": "e6", "type": "button", "name": "Reset", "rect": (200, 100, 260, 130), "value": "", "state": [], "aid": ""},
                        "e7": {"ref": "e7", "type": "checkbox", "name": "Night light", "rect": (300, 100, 360, 130), "value": "", "state": [], "aid": ""},
                        "e8": {"ref": "e8", "type": "button", "name": "Search", "rect": (400, 100, 460, 130), "value": "", "state": [], "aid": ""}}}
    ctx.update(over)
    return ctx


class Patched(unittest.TestCase):
    """Every test runs with input, windows and UIA faked; a test that reaches real input fails."""

    def setUp(self):
        self.sent = []
        self.info_calls = []
        self.win = (FG, "msedge.exe", "Test")
        patches = [
            mock.patch.object(ex.h, "send", side_effect=lambda *a: self.sent.append(a)),
            mock.patch.object(ex.h, "type_text", side_effect=lambda t: self.sent.append(("type", t))),
            mock.patch.object(ex.h, "press", side_effect=lambda k: self.sent.append(("press", k))),
            mock.patch.object(ex, "target_window", side_effect=lambda px=None, py=None: self.win),
            mock.patch.object(ex.protect, "is_protected", side_effect=lambda hw: self.win[1] in protect.BLOCKED_PROCESSES and self.win[1] != "msedge.exe"),
            mock.patch.object(ex.ue, "resolve", side_effect=lambda sig, hwnd, timeout=0.8: sig["rect"]),
            mock.patch.object(ex.ue, "element_info_at", side_effect=self.fake_info),
            mock.patch.object(ex, "eval_snapshot", return_value="eval"),
            mock.patch.object(ex.ig, "healthy", return_value=True),
            mock.patch.object(ex.ig, "physical_count", side_effect=lambda: self.phys),
            mock.patch.object(ex.ig, "typing", return_value=False),
            mock.patch.object(ex.ig, "pressing", return_value=False),
            mock.patch.object(ex.ig, "borrow", side_effect=lambda px, py, check, act: (check(), act())),
        ]
        self.phys = 0
        self.under = []
        for p in patches:
            p.start(); self.addCleanup(p.stop)

    def fake_info(self, px, py, timeout=0.6):
        self.info_calls.append((px, py))
        return self.under

    def run_act(self, act, **ctx_over):
        return ex.run(act, make_ctx(**ctx_over), 1)


class RefBrakes(Patched):
    def test_ref_click_on_add_to_cart_brakes_in_shop_mode(self):
        with self.assertRaises(ex.Brake):
            self.run_act({"tool": "click", "ref": "e5"}, shop=True)
        self.assertEqual(self.sent, [])

    def test_point_click_on_live_sign_in_brakes(self):
        self.under = [("button", "Sign in"), ("group", "header")]
        with self.assertRaises(ex.Brake):
            self.run_act({"tool": "click", "point": [500, 500]}, shop=True, frame={"hwnd": FG, "win": self._win_rect(), "crop": (0, 0, 1000, 1000)})
        self.assertEqual(self.sent, [])

    def test_unidentified_control_brakes_in_shop_mode(self):
        self.under = None
        with self.assertRaises(ex.Brake):
            self.run_act({"tool": "click", "point": [500, 500]}, shop=True, frame={"hwnd": FG, "win": self._win_rect(), "crop": (0, 0, 1000, 1000)})

    def test_readonly_ref_reset_and_checkbox_are_not_run(self):
        for ref in ("e6", "e7"):
            r, _ = self.run_act({"tool": "click", "ref": ref}, readonly=True)
            self.assertTrue(r.startswith("NOT RUN"), r)
        with self.assertRaises(ex.Brake):   # ctrl+s stays a hard stop
            self.run_act({"tool": "key", "keys": "ctrl+s"}, readonly=True)
        self.assertEqual(self.sent, [])

    def test_harmless_ref_click_goes_through(self):
        self.under = [("button", "Search")]
        result, _ = self.run_act({"tool": "click", "ref": "e8"}, shop=True)
        self.assertTrue(result.startswith("clicked x1"), result)

    @staticmethod
    def _win_rect():
        r = ctypes.wintypes.RECT(); ctypes.windll.user32.GetWindowRect(FG, ctypes.byref(r))
        return (r.left, r.top, r.right, r.bottom)


class SaveAndClose(Patched):
    def test_ctrl_s_and_f12_brake(self):
        for keys in ("ctrl+s", "f12", "ctrl+a, ctrl+shift+s"):
            with self.assertRaises(ex.Brake):
                self.run_act({"tool": "key", "keys": keys})
        self.assertEqual(self.sent, [])

    def test_ctrl_shift_t_is_not_save(self):
        result, _ = self.run_act({"tool": "key", "keys": "ctrl+shift+t"})
        self.assertIn("pressed", result)

    def test_click_on_save_button_brakes_but_dont_save_does_not(self):
        els = make_ctx()["elements"]
        els["e9"] = {"ref": "e9", "type": "button", "name": "保存", "rect": (10, 10, 50, 30), "value": "", "state": [], "aid": ""}
        els["e10"] = {"ref": "e10", "type": "button", "name": "不保存", "rect": (60, 10, 100, 30), "value": "", "state": [], "aid": ""}
        with self.assertRaises(ex.Brake):
            ex.run({"tool": "click", "ref": "e9"}, make_ctx(elements=els), 1)
        self.under = [("button", "不保存")]
        result, _ = ex.run({"tool": "click", "ref": "e10"}, make_ctx(elements=els), 1)
        self.assertTrue(result.startswith("clicked"))

    def test_point_click_on_close_is_held_until_reviewed(self):
        self.under = [("button", "Close")]
        frame = {"hwnd": FG, "win": RefBrakes._win_rect(), "crop": (0, 0, 1000, 1000)}
        with self.assertRaises(ex.CloseHeld):
            self.run_act({"tool": "click", "point": [10, 990]}, reviewed=False, frame=frame)
        self.assertEqual(self.sent, [])


class Protection(Patched):
    def test_protected_window_is_never_read(self):
        self.win = (FG, "weixin.exe", "WeChat")
        r, _ = self.run_act({"tool": "click", "ref": "e8"})
        self.assertTrue(r.startswith("NOT RUN"), r)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.info_calls, [], "UIA must not be read at a protected point")

    def test_protected_window_under_a_point_is_never_read(self):
        self.win = (FG, "weixin.exe", "WeChat")
        frame = {"hwnd": FG, "win": RefBrakes._win_rect(), "crop": (0, 0, 1000, 1000)}
        with mock.patch.object(ex.protect, "is_protected", side_effect=lambda hw: True):
            r, _ = self.run_act({"tool": "click", "point": [500, 500]}, frame=frame)
        self.assertTrue(r.startswith("NOT RUN"), r)
        self.assertEqual(self.info_calls, [], "UIA must not be read at a protected point")
        self.assertEqual(self.sent, [])

    def test_keys_to_a_protected_window_are_not_pressed_and_the_task_goes_on(self):
        self.win = (FG, "claude.exe", "Claude")
        with mock.patch.object(ex.protect, "is_protected", return_value=True):
            r, _ = self.run_act({"tool": "key", "keys": "alt+n"})
        self.assertTrue(r.startswith("NOT RUN"), r)
        self.assertEqual(self.sent, [])

    def test_steam_notion_and_shells_are_protected(self):
        for p in ("steam.exe", "notion.exe", "cmd.exe", "powershell.exe", "windowsterminal.exe"):
            self.assertIn(p, protect.BLOCKED_PROCESSES)

    def test_window_change_before_input_stops(self):
        calls = {"n": 0}

        def moving(px=None, py=None):
            calls["n"] += 1
            return (FG, "msedge.exe", "Test") if calls["n"] < 4 else (FG + 1, "msedge.exe", "Other")
        self.under = [("button", "Search")]
        with mock.patch.object(ex, "target_window", side_effect=moving):
            with self.assertRaises(ex.Brake):
                self.run_act({"tool": "click", "ref": "e8"})
        self.assertEqual(self.sent, [])

    def test_physical_touch_stops_before_input(self):
        self.under = [("button", "Search")]
        self.phys = 1   # a person touched the mouse after the baseline (0)
        with self.assertRaises(ex.Paused):
            self.run_act({"tool": "click", "ref": "e8"})
        self.assertEqual(self.sent, [])

    def test_stale_ref_and_changed_window_do_not_run(self):
        r, _ = self.run_act({"tool": "click", "ref": "e99"})
        self.assertTrue(r.startswith("NOT RUN"))
        r, _ = self.run_act({"tool": "click", "ref": "e8"}, elements_hwnd=FG + 7)
        self.assertTrue(r.startswith("NOT RUN"))
        self.assertEqual(self.sent, [])


class Validation(unittest.TestCase):
    def test_wrong_types_are_rejected(self):
        for act in ({"tool": "key", "keys": []}, {"tool": ["click"]}, {"tool": "type", "text": ["A", "\x1b", "B"]},
                    {"tool": "click", "ref": "e1", "clicks": 9}, {"tool": "scroll", "amount": "5"}, "click"):
            self.assertIsNotNone(ex.validate_batch([act]), act)

    def test_control_chars_including_del_and_c1(self):
        for t in ("a\x1b[A", "a\x7f", "a\x85b"):
            self.assertIsNotNone(ex.validate_batch([{"tool": "type", "text": t}]))
        self.assertIsNone(ex.validate_batch([{"tool": "type", "text": "a\nb\tc"}]))

    def test_open_app_name_must_be_plain(self):
        for n in ("Excel\n", "notepad\nmalicious", "", "x" * 41, "a;b"):
            self.assertIsNotNone(ex.validate_batch([{"tool": "open_app", "name": n}]), n)
        self.assertIsNone(ex.validate_batch([{"tool": "open_app", "name": "设置"}]))


class AppMatching(unittest.TestCase):
    APPS = [("Excel", "Microsoft.Office.EXCEL.EXE.15"), ("Edge Tools", "x.edge"), ("Paint", "Microsoft.Paint!App"),
            ("Paint 3D", "Microsoft.Paint3D!App"), ("Word", "W1"), ("Word", "W2"), ("Command Prompt", "cmd")]

    def setUp(self):
        p = mock.patch.object(apps, "start_apps", return_value=self.APPS); p.start(); self.addCleanup(p.stop)

    def test_empty_ambiguous_and_duplicate_names_do_not_match(self):
        self.assertIsNone(apps.match(""))
        self.assertIsNone(apps.match("e"))          # prefix of two apps
        self.assertIsNone(apps.match("Word"))       # two apps named Word
        self.assertEqual(apps.match("excel")[0], "Excel")
        self.assertEqual(apps.match("paint")[0], "Paint")   # exact beats prefix

    def test_protected_and_not_allowed_are_refused(self):
        with mock.patch.object(apps.subprocess, "Popen") as po:
            self.assertTrue(apps.launch("Command Prompt")[1].startswith("refused"))
            self.assertTrue(apps.launch("Paint", allowed=["excel"])[1].startswith("refused"))
            po.assert_not_called()


class RefMatching(unittest.TestCase):
    SIG = {"type": "button", "name": "Buy", "rect": (100, 100, 140, 120), "aid": "buy1"}

    def el(self, x, aid="buy1", name="Buy"):
        return {"type": "button", "name": name, "rect": (x, 100, x + 40, 120), "aid": aid}

    def test_moved_far_ambiguous_and_other_id_do_not_match(self):
        self.assertIsNone(ue._match(self.SIG, [self.el(600)]))                 # moved far
        self.assertIsNone(ue._match(self.SIG, [self.el(130), self.el(70)]))    # two equally near
        self.assertIsNone(ue._match(self.SIG, [self.el(100, aid="other")]))    # another control
        self.assertIsNotNone(ue._match(self.SIG, [self.el(104)]))


class SelectTimeout(unittest.TestCase):
    def test_slow_uia_reports_unknown_and_makes_no_later_change(self):
        selected = []

        def slow_walk(hwnd):
            time.sleep(0.5)
            return [{"type": "combobox", "name": "Sort", "rect": (0, 0, 10, 10), "aid": "", "_el": mock.Mock(
                GetCurrentPattern=lambda p: None,
                FindAll=lambda *a: None)}]
        sig = {"type": "combobox", "name": "Sort", "rect": (0, 0, 10, 10), "aid": ""}
        with mock.patch.object(ue, "_walk", side_effect=slow_walk), mock.patch.object(ue, "_auto", return_value=mock.Mock()):
            ok, msg = ue.select_option(sig, "Price", FG, guard=lambda: selected.append(1) or True, timeout=0.1)
        self.assertIsNone(ok)
        time.sleep(0.6)
        self.assertEqual(selected, [], "after a timeout the worker must not act")


class Grounding(unittest.TestCase):
    def test_values_never_read_are_caught_and_read_values_pass(self):
        import stream_agent as sa
        seen = ["installer for Python 3.15.3", "population 5,638,830 (2025)", "5.435 million", "typed 13907944"]
        self.assertEqual(sa.ungrounded("Python 3.13.1; Melbourne 5,435,000", seen), ["3.13.1", "5,435,000"])
        self.assertEqual(sa.ungrounded("Python 3.15.3; Sydney 5638830 in 2025; sum 13,907,944; 5.435 million", seen), [])


class WaitFor(unittest.TestCase):
    def test_finds_text_and_stops_on_touch(self):
        els = [{"type": "link", "name": "Search results", "value": "", "rect": (0, 0, 9, 9)}]
        with mock.patch.object(ue, "_walk", return_value=els):
            self.assertTrue(ue.wait_for(FG, "search RESULTS", 1, lambda: True)[0])
            self.assertFalse(ue.wait_for(FG, "checkout", 0.5, lambda: True)[0])
            t0 = time.time()
            self.assertFalse(ue.wait_for(FG, "checkout", 5, lambda: False)[0])
            self.assertLess(time.time() - t0, 0.5)

    def test_wait_is_short_and_ends_when_the_screen_settles(self):
        NO_WINDOW = 0x7FFFFFF0   # no such window: an empty title, whatever is on the real screen
        els = [{"type": "text", "name": "loading", "value": "", "rect": (0, 0, 9, 9)}]
        with mock.patch.object(ue, "_walk", return_value=els):
            t0 = time.time()
            self.assertFalse(ue.wait_for(NO_WINDOW, "Results", 10, lambda: True, poll=0.05)[0])   # 10 asked, 2.5 at most
            self.assertLess(time.time() - t0, ue.WAIT_FOR_MAX + 0.5)
            t0 = time.time()
            self.assertFalse(ue.wait_for(NO_WINDOW, "Results", 10, lambda: True, settled=lambda: True)[0])
            self.assertLess(time.time() - t0, 0.5)
        els = [{"type": "text", "name": "Results", "value": "", "rect": (0, 0, 9, 9)}]
        with mock.patch.object(ue, "_walk", return_value=els):   # settled with the text in it: found
            self.assertTrue(ue.wait_for(NO_WINDOW, "Results", 10, lambda: True, settled=lambda: True)[0])

    def test_settled_needs_a_move_then_calm(self):
        import senses
        w = senses.ScreenWatcher()
        settled = w.settled_since()
        w.calm = 5
        self.assertFalse(settled())          # still since the call: the page may still be about to load
        w.moves += 1; w.calm = 0
        self.assertFalse(settled())          # moving
        w.calm = 2
        self.assertTrue(settled())

    def test_touch_during_wait_for_pauses(self):
        ctx = make_ctx()
        with mock.patch.object(ex.b, "blocked_fg", return_value=False), \
             mock.patch.object(ex.ue, "wait_for", return_value=(False, 0.1)), \
             mock.patch.object(ex.ig, "healthy", return_value=True), \
             mock.patch.object(ex.ig, "physical_count", return_value=3):
            with self.assertRaises(ex.Paused):
                ex.run({"tool": "wait_for", "text": "Results"}, ctx, 1)


class Parsing(unittest.TestCase):
    def test_trailing_comma_in_actions_is_repaired(self):
        self.assertEqual(bs.parse_span('[{"tool":"wait"},]'), [{"tool": "wait"}])

    def test_check_written_before_actions_is_read_while_streaming(self):
        text = '{"check": "B1 shows 5: ok; B2 shows \\"9\\": ok", "actions": [{"tool": "done"'
        self.assertEqual(bs.check_of(text), 'B1 shows 5: ok; B2 shows "9": ok')
        self.assertEqual(bs.check_of('{"actions": [{"tool": "done"'), "")
        self.assertEqual(bs.Batch([{"tool": "done"}], " x ").check, "x")

    def test_new_tools_are_normalized(self):
        self.assertEqual(bs.normalize([{"find_text": {"query": "x"}}])[0]["tool"], "find_text")
        self.assertEqual(bs.normalize([{"select": {"ref": "e1", "option": "A"}}])[0]["tool"], "select")

    def test_find_text_says_when_it_was_cut(self):
        self.assertIn("ONLY the first", ue.find_in_text("x" * ue.DOC_LIMIT, "population"))
        self.assertNotIn("ONLY", ue.find_in_text("population here", "population"))


if __name__ == "__main__":
    unittest.main()
