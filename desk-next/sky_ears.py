"""The newest MiniSkydive's server with our own ears in place of its own (same arguments as its command line, run in its python).

  ..\\miniskydive-latest\\.venv\\Scripts\\python.exe sky_ears.py serve --config ..\\miniskydive-latest\\config.toml --target windows --live

Taken over whole from live_ears.py: when a sentence starts (with the 0.6 s before it), pauses and ends (1 s of silence),
and Confucius4-R2T2 as the recognizer (live_asr.py). MiniSkydive's source is not changed."""
import asyncio
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent / "desk-agent"
PYTHON = Path.home() / "anaconda3" / "python.exe"  # reads the registry of models; MiniSkydive's python has no yaml


def resolve(key, field="path"):
    done = subprocess.run([str(PYTHON), str(AGENT / "models.py"), key, field], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"model {key} is not in the registry: {done.stderr[-300:]}")
    return done.stdout.strip()


if "models" not in sys.modules and __name__ == "__main__":
    sys.modules["models"] = types.SimpleNamespace(resolve=resolve)
sys.path[:0] = [str(HERE)]
sys.path.append(str(AGENT))
import live_asr  # noqa: E402
import live_ears  # noqa: E402
import voice_sense  # noqa: E402
import voice_stream as vs  # noqa: E402

RATE, BYTES_MS = live_asr.RATE, live_asr.RATE * 2 / 1000


class Paused(bytes):
    """The sentence so far, right after a word was finished."""


class Ended(bytes):
    """The whole sentence."""


def floats(pcm) -> np.ndarray:
    return np.frombuffer(pcm, np.int16).astype(np.float32) / 32768


class Vad:
    """live_ears.listen up to the recognizer, told as MiniSkydive's events."""
    backend_name = "our ears"

    def __init__(self, pauses, event):
        self.pauses, self.event = pauses, event
        self.reset()

    @property
    def in_speech(self) -> bool:
        return self.sentence is not None

    def reset(self) -> None:
        self.pauses.reset()
        self.before, self.sentence, self.paused, self.told = b"", None, False, 0

    def _tell(self, kind, pcm):
        return self.event(kind, pcm, len(pcm) / BYTES_MS)

    def feed(self, pcm16: bytes) -> list:
        pcm16 = bytes(pcm16[: len(pcm16) // 2 * 2])
        if not pcm16:
            return []
        spoke, out = self.pauses.feed(floats(pcm16)), []
        if self.sentence is None:
            self.before = (self.before + pcm16)[-int(live_ears.BEFORE_S * RATE) * 2 - len(pcm16):]
            if not spoke:
                return []
            self.sentence, self.before, self.paused, self.told = bytearray(self.before), b"", False, 0
            out.append(self._tell("speech_start", bytes(self.sentence)))
        else:
            self.sentence.extend(pcm16)
            out.append(self._tell("speech_chunk", pcm16))
        if self.pauses.quiet >= live_ears.PAUSE_S:
            return out + self._end()
        just = self.pauses.quiet >= live_ears.SHORT_S and not self.paused
        self.paused = self.pauses.quiet >= live_ears.SHORT_S
        if just or not self.paused and len(self.sentence) - self.told >= live_asr.STEP_S * RATE * 2:
            self.told = len(self.sentence)
            out.append(self._tell("speech_partial", (Paused if just else bytes)(self.sentence)))
        return out

    def _end(self) -> list:
        whole, self.sentence, self.paused = Ended(self.sentence), None, False
        return [self._tell("speech_end", whole)]

    def flush(self) -> list:
        return self._end() if self.sentence is not None else []


SHORT_WORDS = "用户在用语音指挥电脑。常说的短口令：停、停下、停一下、等一下、别动、继续、取消。"
SHORT_SAID_S = 1.1  # up to "先停一下"; told of the short words, the recognizer hears longer sentences worse (night/short_words.py)


def said_s(pcm) -> float:
    """How long the user has spoken in this sound, without the silence around it."""
    silence = live_ears.PAUSE_S if isinstance(pcm, Ended) else live_ears.SHORT_S if isinstance(pcm, Paused) else 0
    return len(pcm) / 2 / RATE - live_ears.BEFORE_S - silence


class Asr:
    """live_asr.Sentence behind MiniSkydive's transcribe(whole sentence so far)."""
    name = "confucius4-r2t2"

    def __init__(self, decode, event, short_words=""):
        self.decode, self.event, self.short_words, self.lock = decode, event, short_words, threading.Lock()
        self.heard, self.sentence = b"", None

    def _hear(self, pcm) -> str:
        with self.lock:  # one server, one sentence at a time
            if self.sentence is None or not pcm.startswith(self.heard):
                self.heard, self.sentence = b"", live_asr.Sentence(self.decode)
            self.sentence.context = self.short_words if said_s(pcm) < SHORT_SAID_S else ""
            self.sentence.add(floats(pcm[len(self.heard):]))
            self.heard = bytes(pcm)
            if isinstance(pcm, Ended):
                text, self.sentence, self.heard = self.sentence.finish(), None, b""
            else:
                just = isinstance(pcm, Paused)
                whole = self.sentence.step(afresh=just)
                text = whole if just or vs.clean(whole).lower() in vs.STOP else self.sentence.sure()
                self.sentence.turn_page(just)
            return "" if vs.is_filler(text) else text

    async def prewarm(self) -> None:
        pass

    async def transcribe(self, pcm: bytes, rate: int):
        if rate != RATE:
            raise ValueError(f"sound at {rate} Hz, expected {RATE}")
        start = time.perf_counter()
        text = await asyncio.to_thread(self._hear, pcm)
        return self.event(text=text, is_final=True, elapsed_ms=(time.perf_counter() - start) * 1000)

    async def aclose(self) -> None:
        pass


def main():
    from skydive_agent import cli
    from skydive_agent.agent import runtime
    from skydive_agent.audio.asr import ASREvent
    from skydive_agent.audio.vad import VADEvent
    voice_sense.END_S = live_ears.SHORT_S
    with open(HERE / "runtime" / "sky_app" / "recognizer.log", "wb") as log, live_asr.recognizer(resolve, log) as rec:
        runtime.make_vad = lambda *_: Vad(live_ears.Pauses(voice_sense.detector()), VADEvent)
        runtime.make_asr = lambda *_: Asr(rec, ASREvent, SHORT_WORDS)
        cli.main()


if __name__ == "__main__":
    main()
