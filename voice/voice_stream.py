"""Streaming ears: microphone (or a WAV played in real time) -> CPU streaming ASR -> voice_inbox.jsonl.

  python voice_stream.py                 # microphone
  python voice_stream.py --wav cmd.wav   # a recording, fed at real-time pace (tests, demos)

Each line is {"t", "text", "final", "utt", "audio_s"}. A final line is one finished sentence, as from
voice_listen.py. Partial lines ("final": false) carry the words of the sentence so far, so the agent can
start on what is already certain while the person is still talking.

Partial filtering follows MiniSkydive (src/skydive_agent/api/skydive_session.py, bb66330): no fillers or
bare lead-ins ("help me", "帮我"), at least MIN_CHARS, at least GROW_CHARS more than the last partial sent,
at most MAX_PARTIALS per sentence. The model runs on the CPU (sherpa-onnx streaming paraformer, zh+en)
so it never competes with the local brain for the GPU. Only reads audio; sends nothing anywhere.
"""
import argparse
import json
import os
import re
import sys
import time
import wave

import numpy as np

import models

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime"))
INBOX = os.path.join(RUNTIME, "voice_inbox.jsonl")
RATE = 16000
CHUNK_S = 0.1
MIN_CHARS = 5        # first partial: MiniSkydive waits for 5 characters too
GROW_CHARS = 4
GAP_S = 0.6          # audio seconds between two partials of one sentence (each one makes the brain re-plan)
MAX_PARTIALS = 8
ENDPOINT_S = 1.2      # trailing silence that ends a sentence; a spoken comma or full stop is shorter

FILLERS = {"嗯", "啊", "呃", "哦", "唔", "额", "uh", "um", "hmm", "ah", "oh", "er", "mm"}
LEAD_INS = {"你好", "帮我", "帮我把", "请", "请帮我", "请帮我把", "我想", "那个", "就是", "我说",
            "hey", "hello", "please", "can you", "could you", "i want", "i want to", "help me", "so", "okay", "ok"}
PUNCT = "。，！？,.!?…~～、 "
STOP = {"stop", "cancel", "停", "停下", "别动", "停止"}   # sent at once as a finished sentence: stopping must not wait for silence


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().strip(PUNCT)).strip()


def is_filler(text: str) -> bool:
    c = clean(text).lower()
    return not c or c in FILLERS or not re.search(r"[A-Za-z0-9\u4e00-\u9fff]", c)


def is_lead_in(text: str) -> bool:
    return clean(text).lower() in LEAD_INS


def stable(text: str) -> str:
    """The part of a partial that will not change: in Latin text the last word may still be half-heard."""
    c = clean(text)
    if c.isupper():
        c = c.lower()   # some English models emit capitals only
    if re.search(r"[A-Za-z]$", c):
        c = c.rsplit(" ", 1)[0] if " " in c else ""
    return c


class PartialGate:
    """Decides which partial transcripts of one sentence are worth sending (pure; no audio, no I/O)."""

    def __init__(self, min_chars=MIN_CHARS, grow=GROW_CHARS, gap_s=GAP_S, max_partials=MAX_PARTIALS):
        self.min_chars, self.grow, self.gap_s, self.max_partials = min_chars, grow, gap_s, max_partials
        self.reset()

    def reset(self):
        self.sent_len, self.count, self.last, self.at = 0, 0, "", -1e9

    def offer(self, text: str, audio_s: float = 0.0) -> str:
        """The text to send now, or "" to send nothing."""
        c = stable(text)
        if c == self.last or is_filler(c) or is_lead_in(c) or len(c) < self.min_chars:
            return ""
        if self.count >= self.max_partials or (self.count and (len(c) - self.sent_len < self.grow or audio_s - self.at < self.gap_s)):
            return ""
        self.sent_len, self.count, self.last, self.at = len(c), self.count + 1, c, audio_s
        return c


def pick(d: str, part: str) -> str:
    """The model file for part (encoder, decoder, joiner): the int8 export when there is one."""
    names = sorted(n for n in os.listdir(d) if n.startswith(part) and n.endswith(".onnx"))
    if not names:
        raise FileNotFoundError(f"no {part}*.onnx in {d}")
    return os.path.join(d, next((n for n in names if ".int8." in n), names[0]))


def recognizer(key: str, threads: int = 2):
    """A sherpa-onnx streaming recognizer for a registry key: transducer when the export has a joiner, else paraformer."""
    import sherpa_onnx
    d = models.resolve(key)
    common = dict(tokens=os.path.join(d, "tokens.txt"), num_threads=threads, sample_rate=RATE, feature_dim=80,
                  enable_endpoint_detection=True, rule1_min_trailing_silence=2.4, rule2_min_trailing_silence=ENDPOINT_S,
                  rule3_min_utterance_length=30)
    if any(n.startswith("joiner") for n in os.listdir(d)):
        return sherpa_onnx.OnlineRecognizer.from_transducer(encoder=pick(d, "encoder"), decoder=pick(d, "decoder"),
                                                            joiner=pick(d, "joiner"), **common)
    return sherpa_onnx.OnlineRecognizer.from_paraformer(encoder=pick(d, "encoder"), decoder=pick(d, "decoder"), **common)


def wav_chunks(path: str, realtime: bool = True):
    """Mono float32 chunks of CHUNK_S at 16 kHz, paced like a live microphone; then 1.5 s of silence."""
    with wave.open(path) as w:
        if w.getsampwidth() != 2:
            raise ValueError("need 16-bit PCM WAV")
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1:
            x = x.reshape(-1, w.getnchannels()).mean(axis=1)
        sr = w.getframerate()
    if sr != RATE:
        x = np.interp(np.linspace(0, len(x), int(len(x) * RATE / sr), endpoint=False), np.arange(len(x)), x).astype(np.float32)
    x = np.concatenate([x, np.zeros(int(RATE * 1.5), np.float32)])
    step, t0 = int(RATE * CHUNK_S), time.perf_counter()
    for i in range(0, len(x), step):
        if realtime:
            time.sleep(max(0.0, t0 + i / RATE - time.perf_counter()))
        yield x[i:i + step]


def mic_chunks():
    import queue
    import sounddevice as sd
    q = queue.Queue()
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=int(RATE * CHUNK_S),
                        callback=lambda data, *_: q.put(data[:, 0].copy())):
        while True:
            yield q.get()


def write(line: dict, inbox: str = INBOX):
    os.makedirs(os.path.dirname(inbox), exist_ok=True)
    with open(inbox, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def listen(chunks, rec, partials=True, emit=write, stop=None):
    """Run the recognizer over chunks; emit partial and final lines. Returns the number of sentences."""
    stream, gate, utt, audio_s, heard = rec.create_stream(), PartialGate(), 0, 0.0, 0
    for chunk in chunks:
        if stop is not None and stop.is_set():
            break
        stream.accept_waveform(RATE, chunk); audio_s += len(chunk) / RATE
        while rec.is_ready(stream):
            rec.decode_stream(stream)
        text = rec.get_result(stream)
        if clean(text).lower() in STOP:
            emit({"t": time.time(), "text": clean(text).lower(), "final": True, "utt": utt, "audio_s": round(audio_s, 2)})
            print("HEARD:", clean(text), flush=True); heard += 1
            utt += 1; gate.reset(); rec.reset(stream)
        elif rec.is_endpoint(stream):
            final = clean(text).lower() if clean(text).isupper() else clean(text)
            if not is_filler(final) and len(final) >= 3:
                emit({"t": time.time(), "text": final, "final": True, "utt": utt, "audio_s": round(audio_s, 2)})
                print("HEARD:", final, flush=True); heard += 1
            utt += 1; gate.reset(); rec.reset(stream)
        elif partials and (part := gate.offer(text, audio_s)):
            emit({"t": time.time(), "text": part, "final": False, "utt": utt, "audio_s": round(audio_s, 2)})
            print("  ..", part, flush=True)
    return heard


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--wav", help="feed this recording at real-time pace instead of the microphone")
    p.add_argument("--asr", default=os.environ.get("VOICE_ASR", "sherpa-paraformer-zh-en"), help="registry key of a streaming paraformer")
    p.add_argument("--no-partials", action="store_true", help="send finished sentences only")
    a = p.parse_args()
    rec = recognizer(a.asr)
    print("voice ready", flush=True)
    try:
        listen(wav_chunks(a.wav) if a.wav else mic_chunks(), rec, partials=not a.no_partials)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
