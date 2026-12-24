"""Do the short words that steer the session arrive, spoken by eight made-up voices, and do other sentences stay what they are?

  ../miniskydive-latest/.venv/Scripts/python.exe night/short_words.py        about a minute"""
import re
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np

D = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(D), str(D.parent / "mini/src")]
sys.modules["models"] = SimpleNamespace()  # sky_ears.py asks another Python for it
import live_asr  # noqa: E402
import live_ears  # noqa: E402
import sherpa_onnx  # noqa: E402
import sky_ears  # noqa: E402
from skydive_agent.agent.said import means_go_on, means_stop  # noqa: E402

STOP = ["停", "停下", "停一下", "等一下", "先停一下", "别动", "算了", "取消"]
GO_ON = ["继续", "继续吧"]
OTHER = ["你听我说", "好", "对", "不对", "打开计算器", "停车场在哪", "等一下再发给他", "帮我把音乐停一下", "听一下这首歌", "请把第三行删掉"]
VOICES = (5, 12, 23, 34, 50, 61, 77, 95)
KEPT = D / "runtime/short_words.npz"


def plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


def spoken() -> dict:
    """Every text by every voice, 16 kHz; made once."""
    if KEPT.exists():
        with np.load(KEPT) as kept:
            return {tuple(k.split("|")): kept[k] for k in kept.files}
    root = Path(sky_ears.resolve("kokoro-multi-lang-v1_1"))
    root = root if root.is_dir() else root.parent
    kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
        model=str(root / "model.onnx"), voices=str(root / "voices.bin"), tokens=str(root / "tokens.txt"), data_dir=str(root / "espeak-ng-data"),
        dict_dir=str(root / "dict"), lexicon=f"{root / 'lexicon-us-en.txt'},{root / 'lexicon-zh.txt'}")
    voice = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=8)))
    out = {}
    for text in STOP + GO_ON + OTHER:
        for sid in VOICES:
            a = voice.generate(text + "。", sid=sid, speed=1.0)
            x = np.asarray(a.samples, np.float32) * 0.6
            x = np.interp(np.arange(0, len(x), a.sample_rate / live_asr.RATE), np.arange(len(x)), x).astype(np.float32)
            loud = np.flatnonzero(np.abs(x) > 0.01)
            out[text, str(sid)] = x[loud[0]:loud[-1] + 1]
    np.savez(KEPT, **{"|".join(k): v for k, v in out.items()})
    return out


def main() -> None:
    sounds, rng = spoken(), np.random.default_rng(1)

    def pcm(sound, after: float) -> bytes:
        around = [rng.normal(0, 0.0006, int(s * live_asr.RATE)) for s in (live_ears.BEFORE_S, after)]
        return (np.clip(np.concatenate([around[0], sound, around[1]]), -1, 1) * 32767).astype(np.int16).tobytes()

    right = {**dict.fromkeys(STOP, means_stop), **dict.fromkeys(GO_ON, means_go_on)}
    with (D / "runtime/short_words.log").open("wb") as log, live_asr.recognizer(sky_ears.resolve, log) as rec:
        for name, words in (("not told", ""), ("told", sky_ears.SHORT_WORDS)):
            asr, start, wrong, stopped = sky_ears.Asr(rec, SimpleNamespace, words), time.monotonic(), {}, []
            for (text, sid), sound in sounds.items():
                heard = asr._hear(sky_ears.Ended(pcm(sound, live_ears.PAUSE_S)))
                if text in right and not right[text](heard) or text not in right and plain(heard) != text:
                    wrong.setdefault(text, Counter())[plain(heard)] += 1
                if text in OTHER and means_stop(heard):
                    stopped.append((text, heard))
            for kind, texts in (("stop", STOP), ("go on", GO_ON), ("other", OTHER)):
                all_of = len(texts) * len(VOICES)
                print(f"{name:9} {kind:6} {all_of - sum(sum(wrong.get(t, {}).values()) for t in texts)}/{all_of}", {t: dict(wrong[t]) for t in texts if t in wrong}, flush=True)
            print(f"{name:9} stopped by mistake: {stopped}; {(time.monotonic() - start) / len(sounds) * 1000:.0f} ms each", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
