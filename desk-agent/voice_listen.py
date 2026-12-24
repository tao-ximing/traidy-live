"""Mic -> live-interpreter ASR (Confucius) -> one JSON line per finished sentence in voice_inbox.jsonl.

Run with live-interpreter's own Python:  <live-interpreter>/.venv/Scripts/python.exe voice_listen.py
env VOICE_LANG=English|Chinese (default English). Ctrl+C to stop. Only reads the microphone; sends nothing anywhere.
"""
import dataclasses
import json
import os
import sys
import time

LI = os.environ.get("LIVE_INTERPRETER", os.path.expanduser(r"~\work\live-interpreter"))
sys.path.insert(0, LI)
os.chdir(LI)  # its bootstrap resolves models/config relative to the project

from interpreter.asr import create_asr  # noqa: E402
from interpreter.audio_capture import AutoGain, MicCapture  # noqa: E402
from interpreter.config import EN_ASR_MODELS  # noqa: E402

INBOX = os.path.join(os.environ.get("DESK_AGENT_RUNTIME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime")), "voice_inbox.jsonl")
os.makedirs(os.path.dirname(INBOX), exist_ok=True)
MIN_CHARS = 3


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = dataclasses.replace(EN_ASR_MODELS["confucius"], language=os.environ.get("VOICE_LANG", "English"))
    asr = create_asr(cfg)
    mic = MicCapture(None)
    agc = AutoGain()
    mic.start()
    print("voice ready: speak a command", flush=True)
    last_partial = ""
    try:
        while True:
            item = mic.read()
            if item is None:
                continue
            for ev in asr.accept(agc.apply(item.samples), mic.sample_rate):
                if not ev.is_final:
                    if ev.text != last_partial:
                        last_partial = ev.text
                        print("  ..", ev.text, flush=True)
                    continue
                text = ev.text.strip()
                if len(text) < MIN_CHARS:
                    continue
                with open(INBOX, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": time.time(), "text": text}, ensure_ascii=False) + "\n")
                print("HEARD:", text, flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        mic.stop()
        asr.close()


if __name__ == "__main__":
    main()
