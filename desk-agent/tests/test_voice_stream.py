"""Partial transcripts: what is sent while the person is still talking. A fake recognizer, no audio."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import voice_stream as v  # noqa: E402


class Gate(unittest.TestCase):
    def test_half_heard_last_word_is_held_back(self):
        self.assertEqual(v.stable("OPEN CALCULAT"), "open")
        self.assertEqual(v.stable("open calculator and"), "open calculator")
        self.assertEqual(v.stable("打开计算器"), "打开计算器")

    def test_fillers_and_lead_ins_are_not_sent(self):
        g = v.PartialGate()
        for t in ("嗯", "uh", "帮我把", "help me x", "你好"):
            self.assertEqual(g.offer(t, 1.0), "", t)

    def test_growth_and_gap_throttle(self):
        g = v.PartialGate()
        self.assertEqual(g.offer("open calculator now", 1.0), "open calculator")
        self.assertEqual(g.offer("open calculator and x", 1.2), "")        # too soon
        self.assertEqual(g.offer("open calculator an x", 2.0), "")         # grew under 4 characters
        self.assertEqual(g.offer("open calculator and work x", 2.0), "open calculator and work")

    def test_at_most_max_partials_per_sentence(self):
        g = v.PartialGate(max_partials=2)
        sent = [g.offer("word " * n + "x", n) for n in range(2, 8)]
        self.assertEqual(sum(1 for s in sent if s), 2)
        g.reset()
        self.assertTrue(g.offer("fresh sentence here x", 0.0))


class FakeRec:
    """Returns scripted text per chunk and an endpoint where the script says so."""

    def __init__(self, script):
        self.script, self.i = script, -1

    def create_stream(self):
        return object()

    def accept_waveform(self, rate, chunk):
        self.i += 1

    def is_ready(self, s):
        return False

    def get_result(self, s):
        return self.script[self.i][0]

    def is_endpoint(self, s):
        return self.script[self.i][1]

    def reset(self, s):
        pass


class Listen(unittest.TestCase):
    def run_script(self, script, partials=True):
        out, rec = [], FakeRec(script)
        rec.create_stream = lambda: rec
        rec.accept_waveform = lambda rate, chunk, r=rec: setattr(r, "i", r.i + 1)
        chunks = [np.zeros(1600, np.float32)] * len(script)
        heard = v.listen(chunks, rec, partials=partials, emit=out.append)
        return heard, out

    def script(self):
        words = "open calculator and work out twelve times three".split()
        s = [(" ".join(words[:k]) + " x", False) for k in range(1, len(words) + 1) for _ in range(7)]
        return s + [(" ".join(words), True), ("", False)]

    def test_partials_then_one_final_per_sentence(self):
        heard, out = self.run_script(self.script())
        finals = [d for d in out if d["final"]]
        self.assertEqual(heard, 1)
        self.assertEqual([d["text"] for d in finals], ["open calculator and work out twelve times three"])
        parts = [d for d in out if not d["final"]]
        self.assertGreaterEqual(len(parts), 3)
        self.assertTrue(all(d["utt"] == 0 for d in out))
        self.assertTrue(all(len(b["text"]) > len(a["text"]) for a, b in zip(parts, parts[1:])))

    def test_stop_is_final_at_once(self):
        heard, out = self.run_script([("", False), ("停", False), ("", False)])
        self.assertEqual([(d["text"], d["final"]) for d in out], [("停", True)])

    def test_no_partials_mode_sends_finals_only(self):
        _, out = self.run_script(self.script(), partials=False)
        self.assertEqual([d["final"] for d in out], [True])


if __name__ == "__main__":
    unittest.main()
