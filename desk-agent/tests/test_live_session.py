"""Live sessions: sorting speech, the conversation, the ears and the panel's pure parts. No screen, microphone or model."""
import json
import os
import queue
import subprocess
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stream_agent as sa  # noqa: E402
import talk  # noqa: E402
import talk_panel as tp  # noqa: E402
import voice_sense as vs  # noqa: E402


class Talk(unittest.TestCase):
    def test_parse(self):
        for raw, kind, reply in (("ANSWER: 因为安全", "answer", "因为安全"), ("NEW - 打开", "new", ""), ("STOP", "stop", ""),
                                 ("IGNORE\nANSWER: x", "ignore", ""), ("嗯好的", "steer", ""), ("", "steer", ""), ("ANSWER:", "steer", "")):
            self.assertEqual(talk.parse(raw), talk.Sorted(kind, reply), raw)

    def test_stop_words(self):
        self.assertTrue(talk.is_stop("停下来。")); self.assertFalse(talk.is_stop("停止更新那个软件"))

    def test_conversation_is_bounded(self):
        lines = ()
        for i in range(30):
            lines = talk.add_line(lines, "user", f"s{i}")
        self.assertEqual(len(lines), talk.KEEP_LINES); self.assertIn("s29", talk.conversation(lines)); self.assertEqual(talk.conversation(()), "")


def live(busy=False, asking=False):
    a = sa.Agent.__new__(sa.Agent)
    for name in ("busy", "heard", "new_words", "interrupt", "stop_now"):
        setattr(a, name, threading.Event())
    a.msgs, a.to_sort, a.asking, a.quiet, a.heard_at = queue.Queue(), queue.Queue(), asking, False, None
    a.lines, a.context, a.said = (), (), []
    a.say = a.said.append
    if busy:
        a.busy.set()
    return a


class HearLive(unittest.TestCase):
    def sort(self, a, text, reply):
        """One round of the sorting thread."""
        a.to_sort = SimpleNamespace(get=mock.Mock(side_effect=[text, SystemExit]))
        a.talk_messages = lambda t: []
        with mock.patch.object(sa.bs, "quick", **({"side_effect": reply} if isinstance(reply, Exception) else {"return_value": reply})):
            with self.assertRaises(SystemExit):
                a.sort_speech()

    def test_idle_words_start_a_task_and_partials_do_not(self):
        a = live(); a.hear_live("打开", "voice", False); self.assertTrue(a.msgs.empty())
        a.hear_live("打开 Chrome", "voice", True); self.assertEqual(a.msgs.get(), "打开 Chrome")

    def test_busy_words_are_sorted_but_answers_go_straight_through(self):
        a = live(busy=True); a.hear_live("快一点", "voice", True); self.assertEqual(a.to_sort.get(), "快一点")
        a = live(busy=True, asking=True); a.hear_live("是的", "voice", True); self.assertEqual(a.msgs.get(), "是的")

    def test_stop_is_immediate_and_harmless_when_idle(self):
        a = live(busy=True); a.hear_live("停。", "voice", True); self.assertTrue(a.stop_now.is_set())
        a = live(); a.hear_live("停。", "voice", True); self.assertFalse(a.stop_now.is_set()); self.assertTrue(a.msgs.empty())

    def test_a_question_is_answered_without_touching_the_task(self):
        a = live(busy=True); self.sort(a, "你为什么出这张牌", "ANSWER: 因为它没用")
        self.assertEqual(a.said, ["因为它没用"]); self.assertTrue(a.msgs.empty()); self.assertFalse(a.interrupt.is_set())

    def test_a_new_request_replaces_the_task(self):
        a = live(busy=True); self.sort(a, "打开记事本", "NEW")
        self.assertTrue(a.stop_now.is_set() and a.quiet); self.assertIs(a.msgs.get(), sa.STOP_MARK); self.assertEqual(a.msgs.get(), "打开记事本")

    def test_unsorted_words_still_reach_the_task(self):
        a = live(busy=True); self.sort(a, "用另一个", TimeoutError())
        self.assertEqual(a.msgs.get(), "用另一个"); self.assertFalse(a.stop_now.is_set())


class FakeVad:
    """Speech is any window louder than 0.1; one quiet window ends the segment."""
    def __init__(self):
        self.reset(); self.done = []

    def reset(self):
        self.cur = []

    def accept_waveform(self, w):
        if np.abs(w).max() > 0.1:
            self.cur.append(w)
        elif self.cur:
            self.done.append(SimpleNamespace(samples=np.concatenate(self.cur))); self.cur = []

    def is_speech_detected(self):
        return bool(self.cur)

    def empty(self):
        return not self.done

    @property
    def front(self):
        return self.done[0]

    def pop(self):
        self.done.pop(0)


class Ears(unittest.TestCase):
    def run_ears(self, chunks, words, muted=lambda: False):
        shown, sent = [], []
        vs.listen(chunks, FakeVad(), lambda x: words, lambda t, u: sent.append((t, u)), lambda *a: shown.append(a), muted)
        return shown, sent

    def test_partial_then_final(self):
        loud, quiet = np.full(1600, 0.5, np.float32), np.full(1600, 0.01, np.float32)
        shown, sent = self.run_ears([loud] * 8 + [quiet] * 3, "打开 Chrome")
        self.assertEqual(sent, [("打开 Chrome", 0)]); self.assertIn(("heard", "打开 Chrome", False), shown); self.assertIn(("heard", "打开 Chrome"), shown)

    def test_fillers_are_not_sent(self):
        loud, quiet = np.full(1600, 0.5, np.float32), np.full(1600, 0.01, np.float32)
        self.assertEqual(self.run_ears([loud] * 3 + [quiet] * 3, "嗯。")[1], [])

    def test_dead_microphone_is_reported(self):
        shown, _ = self.run_ears([np.zeros(1600, np.float32)] * 40, "x")
        self.assertEqual(shown, [("state", "listening"), ("state", "mic silent")])

    def test_mic_off(self):
        self.assertEqual(self.run_ears([np.full(1600, 0.5, np.float32)] * 4, "x", lambda: True)[1], [])


class PanelParts(unittest.TestCase):
    def test_lines_and_status(self):
        l = tp.add(tp.add((), "you", "打", False), "you", "打开", True)
        self.assertEqual(l, (("you", "打开", True),))
        self.assertEqual(tp.add((("you", "嗯", False),), "you", "", False), ())
        self.assertEqual((tp.status("listening", "thinking"), tp.status("mic silent", "thinking"), tp.status("listening", "")),
                         ("thinking", "mic silent", "listening"))


class Switch(unittest.TestCase):
    def test_live_mode_opens_browsers_and_steam_only(self):
        code = ("import json,protect,brain_stream as bs,executor as ex;"
                "print(json.dumps([sorted(protect.LIVE_ALLOWED & protect.BLOCKED_PROCESSES), protect.protected_app_name('微信'),"
                "all(p in protect.BLOCKED_PROCESSES for p in ('weixin.exe','claude.exe','notion.exe','windowsterminal.exe')),"
                "'open_url' in bs.SYSTEM, ex.HOLD_S, ex.validate_batch([{'tool':'open_url','url':'file:///c:/x'}]) is None]))")
        def ask(v):
            r = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               env={**os.environ, "DESK_PERSONAL": v}, capture_output=True, text=True, check=True)
            return json.loads(r.stdout)
        self.assertEqual(ask("1"), [[], False, True, True, 0.05, False])
        self.assertEqual(ask(""), [["chrome.exe", "firefox.exe", "msedge.exe", "steam.exe", "steamwebhelper.exe"], True, True, False, 0.0, False])


if __name__ == "__main__":
    unittest.main()
