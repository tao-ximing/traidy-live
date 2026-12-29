"""How often is the thing to click among the boxes found without a model: OmniParser's detector and the text recognition of Windows.

The targets are marked by eye before anything is run (runtime/candidates/targets.json: screen, name, kind T with words / I picture only, box).
A target counts as found when the middle of a box, where the click would go, lies in it and the box is at most LARGEST times its size.
Set beforehand: both together below PASS of the targets, and the idea is not taken further.

    python candidates.py detect | read | score      `detect` needs torch and torchvision
"""
from __future__ import annotations

import json
import os
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent / "runtime" / "candidates"
STORE = Path(os.environ.get("MODEL_STORE") or Path.home() / "work" / "models")
KEY = "omniparser-v2-icon-detect-v3"
PASS, LARGEST = 0.90, 4.0
SIZE, STRIDES, SURE, SAME = 1280, (8, 16, 32), 0.05, 0.45  # as in the README of the detector
NAMED = 6.0
MOST = 255  # Jev takes no more choices than this
GAP = 1.2  # a gap wider than this many heights of the line parts two buttons that stand side by side
Box = tuple[float, float, float, float]


def middle(b: Box) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def area(b: Box) -> float:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def finds(box: Box, target: Box, largest: float = LARGEST) -> bool:
    x, y = middle(box)
    return target[0] <= x <= target[2] and target[1] <= y <= target[3] and area(box) <= largest * area(target)


def once(boxes: list[Box], texts: list[Box]) -> list[Box]:
    """Every place once: a text that lies in a box not much larger than itself is the name of that box, not a second place."""
    def named(text: Box, box: Box) -> bool:
        x, y = middle(text)
        return box[0] <= x <= box[2] and box[1] <= y <= box[3] and area(box) <= NAMED * area(text)
    return [*boxes, *(t for t in texts if not any(named(t, b) for b in boxes))]


def pieces(words: list[dict]) -> list[dict]:
    """The words of one recognised line, parted where a wide gap says that they do not belong together."""
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: w["box"][0]):
        last = out[-1][-1]["box"] if out else None
        if last and w["box"][0] - last[2] <= GAP * max(last[3] - last[1], w["box"][3] - w["box"][1]):
            out[-1] = [*out[-1], w]
        else:
            out.append([w])
    return [{"text": " ".join(w["text"] for w in p), "box": [min(w["box"][0] for w in p), min(w["box"][1] for w in p),
                                                            max(w["box"][2] for w in p), max(w["box"][3] for w in p)]} for p in out]


def frames() -> list[Path]:
    return sorted((HERE / "frames").glob("*.jpg"))


def save(name: str, value: object) -> None:
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf8")


def load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf8"))


# --- OmniParser's detector ---
def detect() -> None:
    import numpy as np
    import torch
    import yaml
    from PIL import Image
    from torchvision.ops import nms

    registry = yaml.safe_load((STORE / "registry.yaml").read_text(encoding="utf8"))
    model = torch.jit.load(str(STORE / registry["models"][KEY]["path"]), map_location="cuda").eval()

    def look(pictures: list[Image.Image], corners: list[tuple[int, int]], whole: tuple[int, int]) -> list[list[float]]:
        scale = min(SIZE / max(p.width for p in pictures), SIZE / max(p.height for p in pictures), 1.0)
        batch = []
        for p in pictures:
            canvas = Image.new("RGB", (SIZE, SIZE), (114, 114, 114))
            canvas.paste(p.resize((round(p.width * scale), round(p.height * scale)), Image.BILINEAR) if scale < 1 else p, (0, 0))
            batch.append(np.asarray(canvas))
        x = torch.from_numpy(np.stack(batch)).cuda().permute(0, 3, 1, 2).float() / 255
        with torch.no_grad():
            out = model(x)
        boxes, scores = [], []
        for n, (left, top) in enumerate(corners):
            for i, stride in enumerate(STRIDES):
                cls, (a, b, c, d) = out[2 * i][n, 0].sigmoid().float(), out[2 * i + 1][n].float()
                line = torch.arange(cls.shape[-1], device=cls.device) + 0.5
                cy, cx = torch.meshgrid(line, line, indexing="ij")
                place = torch.stack([(cx - a) * stride / scale + left, (cy - b) * stride / scale + top,
                                     (cx + c) * stride / scale + left, (cy + d) * stride / scale + top], -1).reshape(-1, 4)
                sure = cls.reshape(-1)
                boxes.append(place[sure > SURE])
                scores.append(sure[sure > SURE])
        box, sure = torch.cat(boxes), torch.cat(scores)
        keep = nms(box, sure, SAME)
        box[:, 0::2], box[:, 1::2] = box[:, 0::2].clamp(0, whole[0]), box[:, 1::2].clamp(0, whole[1])
        return torch.cat([box[keep], sure[keep, None]], 1).cpu().tolist()

    result = {}
    for way in ("whole", "halves"):  # as the authors do it; two halves at full size, for small things
        for f in frames():
            im = Image.open(f).convert("RGB")
            if way == "whole":
                parts, corners = [im], [(0, 0)]
            else:
                right = im.width - SIZE
                parts, corners = [im.crop((0, 0, SIZE, im.height)), im.crop((right, 0, im.width, im.height))], [(0, 0), (right, 0)]
            times = []
            for _ in range(6):  # the first one is not counted
                start = time.perf_counter()
                found = look(parts, corners, im.size)
                times.append((time.perf_counter() - start) * 1000)
            result.setdefault(way, {})[f.stem] = {"ms": round(statistics.median(times[1:]), 1), "boxes": [[round(v, 3) for v in b] for b in found]}
        print(way, "ms", [v["ms"] for v in result[way].values()], "boxes", [len(v["boxes"]) for v in result[way].values()])
    print("memory of the card, MB:", round(torch.cuda.max_memory_reserved() / 1e6))
    save("detected.json", result)


# --- the text recognition of Windows ---
READ = r"""
$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$task = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait($op, $type) { $t = $task.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]::new('zh-Hans-CN'))
$out = foreach ($path in ($env:FRAMES -split '\|')) {
  $file = Wait ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
  $stream = Wait ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Wait ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Wait ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $ms = @(); foreach ($i in 1..4) { $w = [Diagnostics.Stopwatch]::StartNew(); $r = Wait ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult]); $ms += $w.Elapsed.TotalMilliseconds }
  $stream.Dispose()
  @{ path = $path; ms = $ms; lines = @($r.Lines | % { , @($_.Words | % { @{ text = $_.Text; x = $_.BoundingRect.X; y = $_.BoundingRect.Y; w = $_.BoundingRect.Width; h = $_.BoundingRect.Height } }) }) }
}
ConvertTo-Json @($out) -Depth 6 -Compress
"""


def read() -> None:
    script = HERE / "read.ps1"
    script.write_text(READ, encoding="utf-8-sig")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], capture_output=True, timeout=120,
                          env={**os.environ, "FRAMES": "|".join(str(f.resolve()) for f in frames())})
    if done.returncode or not done.stdout.strip():
        raise SystemExit(done.stderr.decode("utf8", "replace")[-2000:])
    result = {}
    for one in json.loads(done.stdout.decode("utf8")):
        lines = [[{"text": w["text"], "box": [w["x"], w["y"], w["x"] + w["w"], w["y"] + w["h"]]} for w in line] for line in one["lines"]]
        result[Path(one["path"]).stem] = {"ms": round(statistics.median(one["ms"][1:]), 1), "texts": [p for line in lines for p in pieces(line)]}
    print("ms", [v["ms"] for v in result.values()], "texts", [len(v["texts"]) for v in result.values()])
    save("read.json", result)


# --- the count ---
def share(hits: list[bool]) -> str:
    if not hits:
        return "0/0"
    return f"{sum(hits)}/{len(hits)} = {100 * sum(hits) / len(hits):.0f}%"


def score() -> None:
    from PIL import Image

    targets, detected, texts = load("targets.json"), load("detected.json"), load("read.json")
    sizes = {f.stem: Image.open(f).size for f in frames()}
    places = {s: once([b[:4] for b in detected["whole"][s]["boxes"]], [p["box"] for p in texts[s]["texts"]]) for s in sizes}
    dice, rows = random.Random(1), []
    for t in targets:
        found = {way: [b[:4] for b in detected[way][t["screen"]]["boxes"]] for way in detected}
        written = texts[t["screen"]]["texts"]
        found["text"] = [p["box"] for p in written]
        found["both"], found["both, halves"] = found["whole"] + found["text"], found["halves"] + found["text"]
        found["both, once"] = places[t["screen"]]
        found[f"first {MOST}"] = places[t["screen"]][:MOST]  # the surest boxes come first, then the loose texts
        row = {**t, **{way: any(finds(b, t["box"]) for b in boxes) for way, boxes in found.items()}}
        # words that lie in a box that found it: without any, a model that only reads cannot know what the box is
        good = [b for b in found["both"] if finds(b, t["box"])]
        row["words"] = " ".join(dict.fromkeys(p["text"] for p in written for b in good if finds(p["box"], b, 1.5)))
        # the same box laid anywhere on the same screen: how much is luck
        w, h = t["box"][2] - t["box"][0], t["box"][3] - t["box"][1]
        wide, high = sizes[t["screen"]]
        spots = [(dice.uniform(0, wide - w), dice.uniform(0, high - h)) for _ in range(40)]
        row["luck"] = sum(any(finds(b, (x, y, x + w, y + h)) for b in found["both"]) for x, y in spots) / len(spots)
        rows.append(row)
    ways = ("whole", "text", "both", "both, once", f"first {MOST}", "halves", "both, halves")
    groups = {"all": rows, "with words": [r for r in rows if r["kind"] == "T"], "picture only": [r for r in rows if r["kind"] == "I"],
              "windows and web": [r for r in rows if not r["screen"].startswith("dota")], "game": [r for r in rows if r["screen"].startswith("dota")]}
    for name, group in groups.items():
        print(f"{name:16}", " | ".join(f"{w}: {share([r[w] for r in group])}" for w in ways), f"| luck {100 * statistics.mean(r['luck'] for r in group):.0f}%")
    for screen in dict.fromkeys(r["screen"] for r in rows):
        group = [r for r in rows if r["screen"] == screen]
        print(f"{screen:16} both {share([r['both'] for r in group]):14} places {len(places[screen]):4}  missed: {', '.join(r['name'] for r in group if not r['both'])}")
    print("places on a screen, median", statistics.median(map(len, places.values())), f"; screens with more than {MOST}:", sum(len(p) > MOST for p in places.values()))
    for kind, name in (("T", "with words"), ("I", "picture only")):
        print(f"found, and any words read in it (right or wrong), {name}:", share([bool(r["words"]) for r in rows if r["both"] and r["kind"] == kind]))
    print("PASS" if sum(r["both"] for r in rows) >= PASS * len(rows) else "STOP", f"(line set beforehand: {PASS:.0%})")
    save("scored.json", rows)


if __name__ == "__main__":
    {"detect": detect, "read": read, "score": score}[sys.argv[1]]()
