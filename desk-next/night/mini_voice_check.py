"""Speaks made-up sentences to the voice session in place of the window and the microphone, at speaking pace, and prints what happens.

  python mini_voice.py --window night/mini_voice_check.py      (result: runtime/voice/window.log)

The picture it sends is an empty one, and no click or key is carried out; commands of the model do run, so the sentences only ask to look."""
import argparse
import asyncio
import io
import json
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import websockets
from PIL import Image

D = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(D)]
HEADER = struct.Struct(">BdI")
# (seconds after the sentence before has ended or, with "busy", after the task has begun to work, sentence)
SAID = [("idle", 1, "你好，直接告诉我一加一等于几。"), ("idle", 2, "用命令数一下 Windows 文件夹里有多少个文件夹。"), ("busy", 1, "再顺便告诉我今天是几号。"),
        ("idle", 2, "用命令每隔两秒数一次文件夹，一共数二十次。"), ("busy", 3, "等一下，改成一共只数五次。"),
        ("idle", 2, "停。"), ("idle", 2, "用命令每隔两秒数一次文件夹，一共数二十次。"), ("busy", 4, "停。")]


def speech() -> list:
    """The sentences as 24 kHz sound."""
    sys.modules["models"] = SimpleNamespace()  # sky_ears.py asks another Python for it
    import sherpa_onnx
    import sky_ears
    root = Path(sky_ears.resolve("kokoro-multi-lang-v1_1"))
    root = root if root.is_dir() else root.parent
    kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
        model=str(root / "model.onnx"), voices=str(root / "voices.bin"), tokens=str(root / "tokens.txt"), data_dir=str(root / "espeak-ng-data"),
        dict_dir=str(root / "dict"), lexicon=f"{root / 'lexicon-us-en.txt'},{root / 'lexicon-zh.txt'}")
    voice = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=8)))
    out = []
    for *_, text in SAID:
        a = voice.generate(text, sid=50, speed=1.0)
        x = np.asarray(a.samples, np.float32)
        x = np.interp(np.arange(0, len(x), a.sample_rate / 24000), np.arange(len(x)), x)
        out.append((np.clip(x * 0.6, -1, 1) * 32767).astype(np.int16))
    return out


async def talk(url: str, sounds: list) -> None:
    t0, seen, busy, quiet = time.monotonic(), 0, asyncio.Event(), asyncio.Event()
    quiet.set()
    playing: list = []

    def note(*words) -> None:
        print(f"{time.monotonic() - t0:6.1f}", *words, flush=True)

    async with websockets.connect(url, max_size=None) as ws:
        async def send(kind: str, **data) -> None:
            await ws.send(json.dumps({"type": kind, "id": kind, "ts": 0.0, "data": data}))

        async def picture(kind: str, **data) -> None:
            nonlocal seen
            seen += 1
            buf = io.BytesIO()
            Image.new("RGB", (1920, 804), (40, 60, 90)).save(buf, "JPEG")
            await ws.send(HEADER.pack(1, time.monotonic() - t0, seen) + buf.getvalue())
            await send(kind, seq=seen, width=1920, height=804, **data)

        async def microphone() -> None:
            """Sound without a gap, as from a real microphone: the sentences, silence between them."""
            seq, start = 0, time.monotonic()
            while True:
                chunk = playing.pop(0) if playing else np.zeros(960, np.int16)
                noise = np.random.default_rng(seq).normal(0, 20, 960)
                seq += 1
                await ws.send(HEADER.pack(2, time.monotonic() - t0, seq) + (np.pad(chunk, (0, 960 - len(chunk))) + noise).astype(np.int16).tobytes())
                await asyncio.sleep(max(0.0, start + seq * 0.04 - time.monotonic()))

        async def listen() -> None:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                e = json.loads(raw)
                kind, d = e.get("type"), e.get("data") or {}
                if kind == "media.frame.request":
                    await picture("media.frame.result", request_id=d.get("request_id", ""), ok=True)
                elif kind == "computer.commands":
                    note("WOULD DO", [c.get("line") for c in d.get("cmds") or []])
                    await send("computer.command.results", results=[{"cmd_id": c.get("cmd_id", ""), "ok": True, "error": None, "exec_ms": 1.0} for c in d.get("cmds") or []])
                elif kind == "live.transcript":
                    note("HEARD", d.get("text"))
                elif kind == "say":
                    note("SAYS", d.get("text"))
                elif kind == "computer.label.updated":
                    label = str(d.get("label"))
                    note("STATE", label, d.get("detail") or "")
                    idle = label.lower() in ("idle", "listening", "done", "stopped", "paused")
                    (quiet.set if idle else quiet.clear)()
                    (busy.clear if idle else busy.set)()

        await send("session.create", client="check", mode="drive", modes=["drive"], drive_consent=True, live=True, capabilities=["fresh_frame"],
                   displays=[{"id": 1, "width_pt": 1920, "height_pt": 804, "scale": 1.0, "origin": [0, 0]}])
        await send("live.start")
        await picture("media.frame.meta", display=1, change_ratio=0.0)
        jobs = [asyncio.create_task(j) for j in (microphone(), listen())]
        try:
            for (when, after, text), sound in zip(SAID, sounds):
                end, since = time.monotonic() + 60, time.monotonic()
                while time.monotonic() < end and time.monotonic() - since < (0.3 if when == "busy" else 3):
                    if not (busy if when == "busy" else quiet).is_set():
                        since = time.monotonic()
                    await asyncio.sleep(0.05)
                if time.monotonic() >= end:
                    note("NEVER", when)
                await asyncio.sleep(after)
                note("SPEAKS", text)
                playing.extend(sound[i:i + 960] for i in range(0, len(sound), 960))
                await asyncio.sleep(len(sound) / 24000 + (0.2 if when == "busy" else 3))
            await asyncio.sleep(12)
        finally:
            for j in jobs:
                j.cancel()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--max-edge")
    sounds = speech()
    asyncio.run(talk(ap.parse_args().url, sounds))
