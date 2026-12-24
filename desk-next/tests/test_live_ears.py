import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "desk-agent"))
import live_asr as la  # noqa: E402
import live_ears as le  # noqa: E402


@pytest.mark.parametrize("text, sure", [("open the calcul", "open the"), ("打开计算", "打开"), ("打开 Steam", "打开"), ("open.", ""),
                                        ("之前，有顾", "之前"), ("", "")])
def test_the_last_word_is_not_sure_yet(text, sure):
    assert la.settled(text) == sure


class Model:
    """Hears one word a second, whatever is already settled."""

    WORDS = "open steam and then go to the library now please".split()

    def __init__(self):
        self.heard = []

    def __call__(self, sound, prefix="", context="", tokens=0):
        self.heard.append(len(sound))
        whole = "language English" + la.TAG + " ".join(self.WORDS[: len(sound) // la.RATE])
        return whole[len(prefix):] if whole.startswith(prefix) else whole


def test_settled_words_never_change_and_all_the_sound_is_heard():
    model = Model()
    s, seen = la.Sentence(model), ""
    for _ in range(30):
        s.add(np.zeros(int(la.RATE * 0.32), np.float32))
        s.step()
        assert s.sure().startswith(seen)
        seen = s.sure()
    assert model.heard[-1] == 30 * int(la.RATE * 0.32)
    assert s.finish() == " ".join(Model.WORDS[:9])


def test_a_long_sentence_goes_on_in_a_new_window():
    s = la.Sentence(Model())
    s.add(np.zeros(int(la.RATE * 3), np.float32))
    s.turn_page(True)
    assert len(s.sound)
    s.add(np.zeros(int(la.RATE * 12), np.float32))
    s.turn_page(True)
    assert not len(s.sound) and s.said() == " ".join(Model.WORDS)
    s.add(np.zeros(la.RATE, np.float32))
    s.step()
    assert s.said() == " ".join(Model.WORDS) + " open"


def test_noise_that_loops_is_not_words():
    s = la.Sentence(lambda *a: "language English" + la.TAG + "the, " * 12)
    s.add(np.zeros(la.RATE, np.float32))
    assert s.step() == "" and s.finish() == ""


class Speech:
    """Loud is speech."""

    quiet = 0.0

    def feed(self, chunk):
        loud = bool(np.abs(chunk).max() > 0.1)
        self.quiet = 0.0 if loud else self.quiet + len(chunk) / la.RATE
        return loud

    def reset(self): self.quiet = 0.0


def run(*parts):
    """parts: (seconds, loud)"""
    out, kept, model = [], [], Model()
    chunks = [np.full(1600, 0.5 if loud else 0.001, np.float32) for s, loud in parts for _ in range(round(s * 10))]
    le.listen(chunks, Speech(), model, lambda **m: out.append(m), keep=lambda sound, text: kept.append(len(sound)))
    return [m for m in out if "text" in m], kept


def test_a_short_pause_does_not_end_the_sentence():
    out, kept = run((1, False), (2, True), (0.7, False), (2, True), (1.5, False))
    assert [m["final"] for m in out].count(True) == 1 and out[-1]["final"]
    assert kept[0] / la.RATE == pytest.approx(0.6 + 2 + 0.7 + 2 + 1.0, abs=0.15)  # the pause and the sound before are in it


def test_a_long_pause_ends_it():
    out, kept = run((1, False), (2, True), (1.5, False), (2, True), (1.5, False))
    assert [m["final"] for m in out].count(True) == 2 and len(kept) == 2


def test_the_server_ends_with_us_even_when_we_are_killed():
    import subprocess
    import time
    code = ("import subprocess, sys, time; import live_asr; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "job = live_asr.dies_with_us(p); print(p.pid, flush=True); time.sleep(60)")
    us = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, cwd=Path(__file__).resolve().parents[1])
    child = int(us.stdout.readline())
    alive = lambda: str(child) in subprocess.run(["tasklist", "/fi", f"pid eq {child}", "/nh"], capture_output=True, text=True).stdout  # noqa: E731
    assert alive()
    us.kill()
    time.sleep(1)
    assert not alive()
