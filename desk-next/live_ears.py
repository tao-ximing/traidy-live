"""Ears for the live stream: sound in, words out as JSON lines on stdout while the person is still talking.

  python live_ears.py [--lang auto]      the microphone
  python live_ears.py --play             silence, plus each wav file named on a line of stdin, at speaking pace
  --keep FOLDER  saves what was heard as wav files, one a sentence; nothing is saved without it

{"ready"} once, {"playing", "seconds"} per file, {"text", "final"} for the sentence so far and once when it ends,
{"state"} when the microphone is off, silent, missing or back. Words of an open sentence are mostly only added to;
after a pause and at the end it is heard once more as a whole and may be spelled differently. Recognizer: live_asr.py. Silero only says
where speech begins and pauses; it takes nothing out."""

import argparse
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "desk-agent"))
import models  # noqa: E402
import voice_sense  # noqa: E402
import voice_stream as vs  # noqa: E402

import live_asr  # noqa: E402

SHORT_S = 0.25  # a pause: the last word is complete, so it is passed on
PAUSE_S = 1.0   # silence that ends a sentence. Nothing waits for it but what cannot be undone, and answers
BEFORE_S = 0.6  # sound from before speech was noticed
WINDOW = voice_sense.WINDOW


def say(**line):
    print(json.dumps(line, ensure_ascii=False), flush=True)


def played():
    files, step = queue.Queue(), int(vs.RATE * vs.CHUNK_S)
    threading.Thread(target=lambda: [files.put(line.strip()) for line in sys.stdin], daemon=True).start()
    left, start, n = np.zeros(0, np.float32), time.perf_counter(), 0
    while True:
        if len(left) < step and not files.empty():
            path = files.get()
            sound = np.concatenate([*vs.wav_chunks(path, realtime=False)])[: -int(vs.RATE * 1.5)]
            loud = np.flatnonzero(np.abs(sound) > 0.01)
            left = np.concatenate([left, sound[loud[0] : loud[-1] + 1]])
            say(playing=path, seconds=len(left) / vs.RATE)
        chunk, left = left[:step], left[step:]
        n += 1
        time.sleep(max(0.0, start + n * vs.CHUNK_S - time.perf_counter()))  # a sound is heard once it is over
        yield np.pad(chunk, (0, step - len(chunk)))


def queued(chunks):
    """Reads on while a step is being heard; what piled up comes as one piece."""
    waiting, failed = queue.Queue(), []

    def read():
        try:
            for c in chunks:
                waiting.put(c)
        except Exception as err:  # noqa: BLE001 - raised again below, in the loop that can handle it
            failed.append(err)
        waiting.put(None)
    threading.Thread(target=read, daemon=True).start()
    while (c := waiting.get()) is not None:
        yield c
    if failed:
        raise failed[0]


class Pauses:
    """Silero: whether someone speaks, and for how long it has been quiet."""

    def __init__(self, vad):
        self.vad, self.rest, self.quiet = vad, np.zeros(0, np.float32), 0.0

    def feed(self, chunk) -> bool:
        self.rest, spoke = np.concatenate([self.rest, chunk]), False
        while len(self.rest) >= WINDOW:
            w, self.rest = self.rest[:WINDOW], self.rest[WINDOW:]
            self.vad.accept_waveform(w)
            while not self.vad.empty():
                self.vad.pop()
            if self.vad.is_speech_detected():
                spoke, self.quiet = True, 0.0
            else:
                self.quiet = self.quiet + WINDOW / vs.RATE if self.quiet else SHORT_S  # it says so SHORT_S late
        return spoke

    def reset(self):
        self.vad.reset()
        self.rest, self.quiet = np.zeros(0, np.float32), 0.0


def listen(chunks, pauses, decode, emit, start="", muted=lambda: False, keep=lambda sound, text: None):
    """emit(text=, final=) and emit(state=). Pure apart from what it is given."""
    before, sentence, told, sound, off, watch, paused = np.zeros(0, np.float32), None, "", [], False, voice_sense.SilenceWatch(), False
    for chunk in chunks:
        if muted() != off:
            off = not off
            emit(state="mic off" if off else "listening")
            pauses.reset()
            before, sentence = np.zeros(0, np.float32), None
        if off:
            continue
        if (change := watch.feed(chunk)) is not None:
            emit(state="mic silent" if change else "listening")
        spoke = pauses.feed(chunk)
        if sentence is None:
            before = np.concatenate([before, chunk])[-int(BEFORE_S * vs.RATE) - len(chunk):]
            if not spoke:
                continue
            sentence, told, paused, sound = live_asr.Sentence(decode, start=start), "", False, [before]
            sentence.add(before)
            before = np.zeros(0, np.float32)
        else:
            sentence.add(chunk)
            sound.append(chunk)
        if pauses.quiet >= PAUSE_S:
            text = sentence.finish()
            if not vs.is_filler(text):
                emit(text=text, final=True)
            keep(np.concatenate(sound), text)
            sentence = None
            continue
        just = pauses.quiet >= SHORT_S and not paused  # once per pause, at once
        paused = pauses.quiet >= SHORT_S
        if just or not paused and sentence.due():
            whole = sentence.step(afresh=just)
            text = whole if just or vs.clean(whole).lower() in vs.STOP else sentence.sure()
            if text != told and not vs.is_filler(text):
                told = text
                emit(text=text, final=False)
        sentence.turn_page(paused)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p.add_argument("--play", action="store_true")
    p.add_argument("--no-card", action="store_true", help="recognizer on the processor only: no graphics memory, slower")
    p.add_argument("--keep", type=Path)
    a = p.parse_args()

    def keep(sound, text):
        if a.keep:
            a.keep.mkdir(parents=True, exist_ok=True)
            name = a.keep / f"{time.time():.1f}"
            live_asr.save(sound, name.with_suffix(".wav"))
            name.with_suffix(".txt").write_text(text, encoding="utf-8")
    voice_sense.END_S = SHORT_S
    start = dict(zh="language Chinese", en="language English").get(a.lang)
    pauses = Pauses(voice_sense.detector())
    with live_asr.recognizer(models.resolve, sys.stderr, card=not a.no_card) as rec:
        say(ready=True)
        while True:
            try:
                return listen(queued(played() if a.play else vs.mic_chunks()), pauses, rec, say, start=start + live_asr.TAG if start else "", keep=keep,
                              muted=lambda: os.path.exists(voice_sense.MIC_OFF))
            except Exception as err:  # noqa: BLE001 - no microphone, or it was unplugged: say so and try again
                print(repr(err), file=sys.stderr, flush=True)
                say(state="no mic")
                time.sleep(3)


if __name__ == "__main__":
    main()
