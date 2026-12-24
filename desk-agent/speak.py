"""Speak one sentence on the default speakers with live-interpreter's Kokoro TTS.
Run with live-interpreter's Python: .venv/Scripts/python.exe speak.py "<text>" [en|zh]"""
import os
import sys

LI = os.environ.get("LIVE_INTERPRETER", os.path.expanduser(r"~\work\live-interpreter"))
sys.path.insert(0, LI)
os.chdir(LI)

from interpreter.config import TtsConfig  # noqa: E402
from interpreter.tts_engine import BilingualTts  # noqa: E402

text = sys.argv[1]
lang = sys.argv[2] if len(sys.argv) > 2 else ("zh" if any("一" <= c <= "鿿" for c in text) else "en")
tts = BilingualTts(TtsConfig())
tts.speak(text, lang)
tts.close()
