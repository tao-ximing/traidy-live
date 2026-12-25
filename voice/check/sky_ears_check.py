"""MiniSkydive's ears and ours on the same made-up speech, each from sound to sentences. Run in MiniSkydive's python; at speaking pace."""
import asyncio, sys, time, types
from pathlib import Path
import numpy as np
D = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(D))
import importlib.util
spec = importlib.util.spec_from_file_location("sky_ears_boot", D / "sky_ears.py")
src = (D / "sky_ears.py").read_text(encoding="utf-8")
ns = types.ModuleType("sky_ears"); ns.__file__ = str(D / "sky_ears.py"); sys.modules["sky_ears"] = ns
def resolve(key, field="path"): return ns.resolve(key, field)
sys.modules["models"] = types.SimpleNamespace(resolve=resolve)
exec(compile(src, ns.__file__, "exec"), ns.__dict__)
import sherpa_onnx, live_asr, live_ears, voice_sense
from skydive_agent.config import AppConfig
from skydive_agent.audio.vad import make_vad, VADEvent
from skydive_agent.audio.asr import make_asr, ASREvent
SAID = [["打开浏览器，", "帮我搜一下最新的显卡价格"], ["哦对，最后的配置单", "还得写在一个新建的 Word 文档里"], ["所有的配置都要写进去"],
        ["把桌面上的截图", "都放到一个新的文件夹里"], ["这个语音识别的效果", "到底怎么样"], ["在 Excel 里新建一个表格，", "第一列写名字，第二列写电话"],
        ["帮我配一台电脑，", "性价比高的，", "预算一万五"], ["把音量调小一点"]]
def speech():
    r = Path(resolve("kokoro-multi-lang-v1_1")); r = r if r.is_dir() else r.parent
    k = sherpa_onnx.OfflineTtsKokoroModelConfig(model=str(r/"model.onnx"), voices=str(r/"voices.bin"), tokens=str(r/"tokens.txt"), data_dir=str(r/"espeak-ng-data"), dict_dir=str(r/"dict"), lexicon=f"{r/'lexicon-us-en.txt'},{r/'lexicon-zh.txt'}")
    t = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=k, num_threads=8)))
    out = []
    for n, parts in enumerate(SAID):
        gap = np.zeros(8000, np.float32); s = [np.zeros(16000, np.float32)]
        for p in parts:
            a = t.generate(p, sid=[50, 60][n % 2], speed=1.15); x = np.asarray(a.samples, np.float32); l = np.flatnonzero(abs(x) > .01); x = x[l[0]:l[-1]]
            s += [np.interp(np.arange(0, len(x), a.sample_rate/16000), np.arange(len(x)), x).astype(np.float32) * .5, gap]
        out.append(np.concatenate(s[:-1] + [np.zeros(24000, np.float32)]) )
    return [x + np.random.default_rng(1).normal(0, .001, len(x)).astype(np.float32) for x in out]
async def one(vad, asr, x):
    heard, part, ms, job, first = [], [], [], None, None
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16); t0 = time.perf_counter()
    async def partial(p):
        nonlocal first
        e = await asr.transcribe(p, 16000); part.append(e.elapsed_ms)
        if e.text and first is None: first = time.perf_counter() - t0
    for i in range(0, len(pcm), 640):
        await asyncio.sleep(max(0, t0 + i/16000 - time.perf_counter()))
        for ev in vad.feed(pcm[i:i+640].tobytes()):
            if ev.kind == "speech_partial" and (job is None or job.done()): job = asyncio.create_task(partial(ev.pcm))
            if ev.kind == "speech_end":
                e = await asr.transcribe(ev.pcm, 16000); heard.append(e.text); ms.append(e.elapsed_ms)
    if job: await job
    return heard, np.median(part or [0]), np.median(ms or [0])
async def go():
    cfg, X = AppConfig(), speech(); voice_sense.END_S = live_ears.SHORT_S
    print("sound", round(sum(map(len, X))/16000), "s")
    with open(D/"runtime/sky_app/check.log", "wb") as log, live_asr.recognizer(resolve, log) as rec:
        a0, b0 = make_asr(cfg.asr), ns.Asr(rec, ASREvent); await a0.prewarm()
        for said, x in zip(SAID, X):
            a, b = await asyncio.gather(one(make_vad(cfg.vad), a0, x), one(ns.Vad(live_ears.Pauses(voice_sense.detector()), VADEvent), b0, x))
            print("\n说的", "".join(said)); print("原装", a[0], f"{a[1]:.0f}/{a[2]:.0f} ms"); print("你的", b[0], f"{b[1]:.0f}/{b[2]:.0f} ms")
asyncio.run(go())
