"""Streaming speech recognition with Confucius4-R2T2 on a llama-server.

The model's own streaming rule (github.com/netease-youdao/Confucius4-R2T2, r2t2_asr.py), which ships for vLLM only: every
step hears the whole sentence so far again and continues the text already settled; all but the last word (two characters in Chinese) of
the result is settled. It is only heard afresh at the start and in a pause. The sound of a sentence is never cut or thinned out."""

import base64
import ctypes
import io
import json
import re
import socket
import subprocess
import time
import urllib.request
import wave
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

import numpy as np

RATE = 16000
STEP_S = 0.32       # new sound per step
STEP_TOKENS = 10    # and at most so much new text; about three times what fast speech needs
LAST_TOKENS = 200
OPENING_S = 1.6     # so much is not enough to go on: heard afresh each time, or a wrong first word would stay
WINDOW_S = 14.0     # a longer sentence goes on in a new window at the next short pause
WINDOW_MAX_S = 22.0
TAG = "<asr_text>"
CJK = r"\u3400-\u9fff\u3040-\u30ff"
UNIT = re.compile(rf"(?:[{CJK}]{{1,2}}|[^\s{CJK}]+)\W*$")


def settled(text: str) -> str:
    """All but the last word or two Chinese characters, which may still be half heard, and the pause mark a cut makes up."""
    return re.sub(r"[\s,.!?;:，。！？、；：]+$", "", UNIT.sub("", text))


def tidy(text: str) -> str:
    text = text.split("|")[0].replace("\ufffd", "")  # "|": the model wants to hear more first
    return re.sub(rf"(?<=[{CJK}])\s+(?=[{CJK}])", "", text)


def loops(text: str) -> bool:
    """The same few characters over and over: what these models make of noise."""
    return re.search(r"(.{2,30}?)\1{4,}$", text) is not None


class Sentence:
    """One sentence while it is spoken. decode(sound, prefix, context, tokens) returns what follows the prefix."""

    def __init__(self, decode, context="", start=""):
        self.decode, self.context, self.start = decode, context, start  # start: "" lets the model find the language
        self.before, self.fixed, self.text = "", start, ""
        self.sound, self.fed = np.zeros(0, np.float32), 0

    def add(self, sound) -> None:
        self.sound = np.concatenate([self.sound, sound])

    def due(self) -> bool:
        return len(self.sound) - self.fed >= STEP_S * RATE

    def _hear(self, prefix, tokens):
        raw = tidy(prefix + self.decode(self.sound, prefix, self.context, tokens))
        self.fed = len(self.sound)
        return raw

    def step(self, afresh=False) -> str:
        """afresh: a pause; time to hear all of it again and correct what was settled."""
        afresh = afresh or len(self.sound) < OPENING_S * RATE
        raw = self._hear(self.start if afresh else self.fixed, LAST_TOKENS if afresh else STEP_TOKENS)
        head, tag, words = raw.partition(TAG)
        if not tag or loops(words):
            return self.said()
        self.fixed = head + TAG + settled(words) if settled(words) else self.start
        self.text = words.strip()
        return self.said()

    def finish(self) -> str:
        """Heard once more as a whole: nothing left over from a word that was cut by a step."""
        words = self._hear(self.start, LAST_TOKENS).partition(TAG)[2].strip()
        if words and not loops(words):
            self.text = words
        return self.said()

    def said(self, text=None) -> str:
        text = self.text if text is None else text
        gap = " " if re.search(r"[A-Za-z0-9,.!?]$", self.before) and text else ""
        return self.before + gap + text

    def sure(self) -> str:
        """The words that will not change any more."""
        return self.said(settled(self.text))

    def turn_page(self, quiet: bool) -> None:
        """Every step hears the window again, so a very long sentence is carried on in a new one."""
        long = len(self.sound) / RATE
        if long > WINDOW_MAX_S or long > WINDOW_S and quiet:
            self.finish()
            self.before, self.text, self.fixed = self.said(), "", self.start
            self.sound, self.fed = np.zeros(0, np.float32), 0


def save(sound, to) -> None:
    with wave.open(to if hasattr(to, "write") else str(to), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())


def wav64(sound) -> str:
    b = io.BytesIO()
    save(sound, b)
    return base64.b64encode(b.getvalue()).decode()


class Recognizer:
    def __init__(self, base: str):
        self.base = base

    def __call__(self, sound, prefix="", context="", tokens=LAST_TOKENS) -> str:
        sound = np.pad(sound, (0, max(0, RATE // 5 - len(sound))))
        messages = [*([dict(role="system", content=context)] if context else []),
                    dict(role="user", content=[dict(type="input_audio", input_audio=dict(data=wav64(sound), format="wav"))]),
                    *([dict(role="assistant", content=prefix)] if prefix else [])]
        body = json.dumps(dict(messages=messages, max_tokens=tokens, temperature=0, cache_prompt=True)).encode()
        ask = urllib.request.Request(self.base + "/v1/chat/completions", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(ask, timeout=15) as r:
            out = json.load(r)["choices"][0]["message"]["content"]
        return out[len(prefix):] if prefix and out.startswith(prefix) else out


def server_exe() -> Path:
    found = sorted((Path.home() / "work" / "shared").glob("llama.cpp-b*/llama-server.exe"))
    if not found:
        raise FileNotFoundError("no llama.cpp-b*/llama-server.exe in the shared folder")
    return found[-1]


def dies_with_us(proc) -> int:
    """Windows ends proc when this process is gone, even if it was killed. Keep the handle it returns."""
    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2), ("count", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, limits = k.CreateJobObjectW(None, None), Limits(flags=0x2000)  # KILL_ON_JOB_CLOSE
    if not (job and k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)) and k.AssignProcessToJobObject(job, int(proc._handle))):
        raise ctypes.WinError(ctypes.get_last_error())
    return job


@contextmanager
def recognizer(resolve, log, model="confucius4-r2t2-q4_k_m-gguf", card=True):
    """resolve(key) gives the path of a model of the machine's registry. Listening on the processor and writing on the
    graphics card: 1.5 GB of its memory and 0.11-0.16 s a step; all of it there 3.5 GB and 0.07 s, none 0 and 0.4 s."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    args = [server_exe(), "-m", resolve(model), "--mmproj", resolve("confucius4-r2t2-mmproj-gguf"), "--host", "127.0.0.1", "--port", port,
            "-c", 2048, "-np", 1, "-ngl", 99 if card else 0, "--no-mmproj-offload", "-t", 6 if card else 8]
    proc = subprocess.Popen([str(a) for a in args], stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        job = dies_with_us(proc)  # noqa: F841 - open for as long as we live
        base, until = f"http://127.0.0.1:{port}", time.monotonic() + 90
        while True:
            try:
                with urllib.request.urlopen(base + "/health", timeout=2):
                    break
            except OSError:
                if proc.poll() is not None or time.monotonic() > until:
                    raise RuntimeError("the speech recognizer did not start; see its log") from None
                time.sleep(0.1)
        rec = Recognizer(base)
        rec(np.zeros(RATE, np.float32), tokens=1)  # the first one builds the graphs
        yield rec
    finally:
        proc.kill()
        proc.wait()
