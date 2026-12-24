"""Test stand-in for the microphone: synthesize a sentence with live-interpreter's Kokoro TTS, feed the audio
into the same Confucius ASR path voice_listen.py uses, and append the recognized finals to voice_inbox.jsonl.

Run with live-interpreter's Python:  .venv/Scripts/python.exe voice_feed.py "<sentence>" [en|zh]
Nothing is played on the speakers.
"""
import dataclasses
import json
import os
import sys
import time

import numpy as np

LI = os.environ.get("LIVE_INTERPRETER", os.path.expanduser(r"~\work\live-interpreter"))
sys.path.insert(0, LI)
os.chdir(LI)

from interpreter.asr import create_asr  # noqa: E402
from interpreter.config import EN_ASR_MODELS, TtsConfig  # noqa: E402
from interpreter.tts_engine import BilingualTts  # noqa: E402

INBOX = os.path.join(os.environ.get("DESK_AGENT_RUNTIME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime")), "voice_inbox.jsonl")
os.makedirs(os.path.dirname(INBOX), exist_ok=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    text, lang = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "en")
    tts = BilingualTts(TtsConfig())
    samples, rate = tts.synthesize(text, lang)
    tts.close()
    cfg = dataclasses.replace(EN_ASR_MODELS["confucius"], language="Chinese" if lang == "zh" else "English")
    asr = create_asr(cfg)
    # speech followed by 2 s of silence so the endpoint detector closes the sentence; fed in 100 ms chunks like the mic
    audio = np.concatenate([np.zeros(int(rate * 0.3), np.float32), samples, np.zeros(int(rate * 2.0), np.float32)])
    step = int(rate * 0.1)
    heard = []
    for i in range(0, len(audio), step):
        for ev in asr.accept(audio[i:i + step], rate):
            if ev.is_final and len(ev.text.strip()) >= 3:
                heard.append(ev.text.strip())
        time.sleep(0.02)
    asr.close()
    for t in heard:
        with open(INBOX, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "text": t, "source": "tts-test"}, ensure_ascii=False) + "\n")
    print("SAID :", text)
    print("HEARD:", " | ".join(heard) or "(nothing)")


if __name__ == "__main__":
    main()
