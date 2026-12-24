"""Ears for live sessions: microphone (or a WAV) -> Silero VAD -> SenseVoice -> voice_inbox.jsonl and the panel.

  python voice_sense.py [--wav file.wav] [--lang zh]

Same recognizer the user tried in MiniSkydive (SenseVoice small int8, CPU, about 30-70 ms a sentence). A sentence ends
after END_S of silence. Words so far go only to the panel; the agent gets finished sentences. Sends nothing anywhere."""
import argparse
import os
import sys
import time

import numpy as np

import models
import protect
import ui_feed
import voice_stream as vs

RATE, WINDOW = 16000, 512
END_S = 0.65
PARTIAL_EVERY_S = 0.5
SILENT_AFTER_S = 3.0      # a headset that is off or muted still delivers a stream, of digital silence
SILENT_PEAK = 3 / 32768
MIC_OFF = os.path.join(protect.RUNTIME, "mic_off")   # the panel's microphone button


def recognizer(lang, threads=2):
    import sherpa_onnx
    d = models.resolve("sherpa-sensevoice-small")
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(model=os.path.join(d, "model.int8.onnx"),
                                                          tokens=os.path.join(d, "tokens.txt"), num_threads=threads,
                                                          language=lang, use_itn=True)


def detector():
    import sherpa_onnx
    c = sherpa_onnx.VadModelConfig()
    c.silero_vad.model = models.resolve("silero-vad")
    c.silero_vad.threshold, c.silero_vad.min_silence_duration, c.silero_vad.min_speech_duration = 0.5, END_S, 0.2
    c.silero_vad.max_speech_duration = 25
    c.silero_vad.window_size, c.sample_rate = WINDOW, RATE
    return sherpa_onnx.VoiceActivityDetector(c, buffer_size_in_seconds=60)


def decode(rec, samples):
    s = rec.create_stream(); s.accept_waveform(RATE, samples); rec.decode_stream(s)
    return s.result.text.strip()


class SilenceWatch:
    def __init__(self, after_s=SILENT_AFTER_S):
        self.after_s, self.quiet_s, self.silent = after_s, 0.0, False

    def feed(self, chunk):
        """True when the microphone has just gone dead, False when it is back, None when nothing changed."""
        if len(chunk) and float(np.abs(chunk).max()) > SILENT_PEAK:
            was, self.silent, self.quiet_s = self.silent, False, 0.0
            return False if was else None
        self.quiet_s += len(chunk) / RATE
        if not self.silent and self.quiet_s >= self.after_s:
            self.silent = True
            return True
        return None


def listen(chunks, vad, transcribe, on_final, show=ui_feed.put, muted=lambda: False):
    """Pure loop apart from its callbacks. on_final(text, utt) for finished sentences worth sending."""
    rest, speech, since, utt, watch, off = np.zeros(0, np.float32), [], 0.0, 0, SilenceWatch(), False
    pre, started = [], False
    for chunk in chunks:
        if not started:
            started = True; show("state", "listening")
        if muted() != off:
            off = not off
            show("state", "mic off" if off else "listening")
            vad.reset(); rest, speech, pre = np.zeros(0, np.float32), [], []
        if off:
            continue
        change = watch.feed(chunk)
        if change is not None:
            show("state", "mic silent" if change else "listening")
        rest = np.concatenate([rest, chunk])
        while len(rest) >= WINDOW:
            w, rest = rest[:WINDOW], rest[WINDOW:]
            vad.accept_waveform(w)
            if vad.is_speech_detected():
                speech = speech + [w] if speech else [*pre, w]
                since += WINDOW / RATE
            pre = [*pre, w][-10:]
        if speech and since >= PARTIAL_EVERY_S:
            since = 0.0
            words = transcribe(np.concatenate(speech))
            if not vs.is_filler(words):
                show("heard", words, False)
        while not vad.empty():
            text = transcribe(np.asarray(vad.front.samples, np.float32)); vad.pop()
            speech, since = [], 0.0
            if vs.is_filler(text):
                show("heard", "", False)
                continue
            show("heard", text)
            on_final(text, utt); utt += 1


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--wav"); p.add_argument("--lang", default="zh")
    a = p.parse_args()
    rec, vad = recognizer(a.lang), detector()
    decode(rec, np.zeros(RATE, np.float32))
    print("voice ready", flush=True)

    def on_final(text, utt):
        print("HEARD:", text, flush=True)
        vs.write({"t": time.time(), "text": text, "final": True, "utt": utt, "source": "voice"})
    while True:
        try:
            listen(vs.wav_chunks(a.wav) if a.wav else vs.mic_chunks(), vad, lambda x: decode(rec, x), on_final,
                   muted=lambda: os.path.exists(MIC_OFF))
            return
        except KeyboardInterrupt:
            return
        except Exception as e:   # no microphone, or it was unplugged: say so and try again
            print(f"microphone: {type(e).__name__}: {e}", flush=True)
            ui_feed.put("state", "no mic"); time.sleep(3)


if __name__ == "__main__":
    main()
