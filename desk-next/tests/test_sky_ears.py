import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.append(str(Path(__file__).resolve().parents[2] / "desk-agent"))
import live_asr as la  # noqa: E402
import live_ears  # noqa: E402
import sky_ears as se  # noqa: E402

CHUNK = 1600  # 0.1 s


class Pauses:
    """Loud is speech."""

    def __init__(self):
        self.quiet = 0.0

    def feed(self, chunk):
        spoke = float(np.abs(chunk).max()) > 0.1
        self.quiet = 0.0 if spoke else self.quiet + len(chunk) / la.RATE
        return spoke

    def reset(self):
        self.quiet = 0.0


def event(kind, pcm, ms):
    return SimpleNamespace(kind=kind, pcm=pcm, ms=ms)


def sound(loud):
    return np.full(CHUNK, 9000 if loud else 10, np.int16).tobytes()


def events(pattern):
    vad = se.Vad(Pauses(), event)
    return vad, [e for c in pattern for e in vad.feed(sound(c == "x"))]


def test_a_short_pause_does_not_end_the_sentence_and_its_start_is_kept():
    vad, out = events("." * 10 + "x" * 10 + "." * 6 + "x" * 5 + "." * 12)
    ends = [e for e in out if e.kind == "speech_end"]
    assert len(ends) == 1 and isinstance(ends[0].pcm, se.Ended) and not vad.in_speech
    start = next(e for e in out if e.kind == "speech_start")
    assert start.ms == 700  # 0.6 s from before, and the piece where speech was noticed
    assert ends[0].pcm.startswith(start.pcm)
    assert any(isinstance(e.pcm, se.Paused) for e in out)


def test_reset_drops_and_flush_ends_an_open_sentence():
    vad, _ = events("xxx")
    assert [e.kind for e in vad.flush()] == ["speech_end"] and vad.flush() == []
    vad, _ = events("xxx")
    vad.reset()
    assert not vad.in_speech and vad.flush() == []


def test_the_recognizer_hears_all_the_sound_once_and_starts_anew_after_the_end():
    heard = []

    def decode(pcm, prefix="", context="", tokens=0):
        heard.append(len(pcm))
        whole = "language English" + la.TAG + "open the calculator now"
        return whole[len(prefix):] if whole.startswith(prefix) else whole
    asr = se.Asr(decode, lambda **k: SimpleNamespace(**k))

    def say(pcm):
        return asyncio.run(asr.transcribe(pcm, la.RATE)).text
    whole = sound(True) * 20
    assert say(whole[: CHUNK * 20]) == "open the calculator"
    assert say(se.Ended(whole)) == "open the calculator now"
    assert heard == [CHUNK * 10, CHUNK * 20]
    say(se.Ended(sound(True) * 4))
    assert heard[-1] == CHUNK * 4


def test_only_a_short_sentence_is_heard_with_the_short_words_in_mind():
    """With them "停" arrives twice as often, but "打开计算器" becomes "大开计算器"."""
    told = []

    def decode(pcm, prefix="", context="", tokens=0):
        told.append(context)
        return "language Chinese" + la.TAG + "停"
    asr, quiet = se.Asr(decode, lambda **k: SimpleNamespace(**k), "停、等一下"), live_ears.BEFORE_S + live_ears.PAUSE_S
    for seconds in (0.5, 1.0, 1.3, 4.0):
        asr._hear(se.Ended(bytes(2 * int((quiet + seconds) * la.RATE))))
    assert told == ["停、等一下", "停、等一下", "", ""]
