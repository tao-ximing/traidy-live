"""Mouth for the live shell: Kokoro on the processor, own process. Reads JSON lines: {"say": text} or {"cut": true}.
Prints {"ready"}, and {"speaking": text} / {"quiet": true} around each sentence."""

import json
import queue
import re
import sys
import threading
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "desk-agent"))
import models  # noqa: E402


def voice():
    import sherpa_onnx
    root = Path(models.resolve("kokoro-multi-lang-v1_1"))
    kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
        model=str(root / "model.onnx"), voices=str(root / "voices.bin"), tokens=str(root / "tokens.txt"),
        data_dir=str(root / "espeak-ng-data"), dict_dir=str(root / "dict"),
        lexicon=f"{root / 'lexicon-us-en.txt'},{root / 'lexicon-zh.txt'}")
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=4)))


def out(**line):
    print(json.dumps(line, ensure_ascii=False), flush=True)


def main():
    import sounddevice as sd
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    tts, todo, cut = voice(), queue.Queue(), threading.Event()
    tts.generate("ok", sid=0)

    def talk():
        while True:
            text = todo.get()
            cut.clear()
            for part in filter(str.strip, re.split(r"(?<=[.!?。！？])\s*", text)):
                a = tts.generate(part, sid=0, speed=1.15)
                if cut.is_set():
                    break
                out(speaking=part)
                sound = np.asarray(a.samples, np.float32)
                step = int(a.sample_rate * 0.05)
                with sd.OutputStream(samplerate=a.sample_rate, channels=1, dtype="float32") as s:
                    for n in range(0, len(sound), step):
                        if cut.is_set():
                            break
                        s.write(sound[n : n + step])
            out(quiet=True)
    threading.Thread(target=talk, daemon=True).start()
    out(ready=True)
    for line in sys.stdin:
        d = json.loads(line)
        while not todo.empty():  # only the newest sentence is worth hearing
            todo.get_nowait()
        cut.set()
        if d.get("say"):
            todo.put(d["say"])


if __name__ == "__main__":
    main()
