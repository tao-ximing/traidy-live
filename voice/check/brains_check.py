"""The same spoken tasks for every model of the voice session, on drawn pages: how fast, how right, and whether words said meanwhile count.

  python mini_voice.py --server check/brains_serve.py --window check/brains_check.py --runs runtime/voice/check      (result: runtime/voice/window.log, brains.json)

The sentences are made-up speech. Clicks and keys go to the pages only; brains_serve.py carries nothing out. Every model gets a conversation of
its own and one sentence before the tasks that is not counted. About a minute a model and round (BRAINS: only these, ROUNDS: which layouts and
sentences, 0 1 2 …, TASKS: only these, Press Ticks …)."""
import argparse
import asyncio
import io
import json
import os
import random
import re
import struct
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import websockets
from PIL import Image, ImageDraw, ImageFont

D = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(D)]
OUT = D / "runtime/voice"
HEADER = struct.Struct(">BdI")
W, H = 1920, 804
BLUE, GREY = "#2f6fde", "#8a919c"
ZH, EN = 50, 0  # speakers of Kokoro


class Page:
    """What is said, what is drawn, and what counts as done. `later`: said as soon as the first right action has come."""
    say, voice, later = "", ZH, None
    later_after = 0.0
    seconds = 40

    def __init__(self, seed: int) -> None:
        self.round, self.rng, self.right, self.wrong, self.said, self.typed = seed // 100, random.Random(seed), [], [], [], ""
        self.lay_out()

    def lay_out(self) -> None:
        self.boxes = {}

    def spots(self, names: list, width: int, height: int) -> dict:
        """Each name in a cell of its own, somewhere in it."""
        cells = self.rng.sample([(c, r) for c in range(5) for r in range(4)], len(names))
        out = {}
        for name, (c, r) in zip(names, cells):
            x, y = 40 + c * 370 + self.rng.randrange(370 - width), 90 + r * 175 + self.rng.randrange(150 - height)
            out[name] = (x, y, x + width, y + height)
        return out

    def draw(self, d: ImageDraw.ImageDraw) -> None:
        for name, box in self.boxes.items():
            self.button(d, box, name)

    def button(self, d, box, text, fill=BLUE) -> None:
        d.rounded_rectangle(box, 8, fill=fill)
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text, fill="white", font=font(22), anchor="mm")

    def jpeg(self) -> bytes:
        im = Image.new("RGB", (W, H), "#eef1f5")
        self.draw(ImageDraw.Draw(im))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        return out.getvalue()

    def click(self, name: str | None) -> bool:
        return False

    def type(self, text: str) -> bool:
        return False

    def press(self, keys: str) -> bool:
        return False

    def act(self, line: str) -> bool:
        """Whether the action was a right one."""
        verb, _, rest = line.partition(" ")
        if verb in ("click", "double"):
            x, y = map(float, rest.split()[:2])
            hit = next((n for n, b in self.boxes.items() if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)
            good, what = self.click(hit), hit or f"nothing at {x:.0f},{y:.0f}"
        elif verb == "type":
            what = json.loads(rest)
            good = self.type(what)
        elif verb == "press":
            good, what = self.press(rest), rest
        else:
            return False
        (self.right if good else self.wrong).append(what)
        return good

    def done(self) -> bool:
        return False


class Press(Page):
    """One button among others."""
    WORDS = (("点一下确认按钮。", "确认", ["取消", "稍后", "帮助", "保存草稿", "重新发送"], ZH), ("Press the export button, please.", "Export", ["Import", "Expand", "Report", "Extract", "Close"], EN))

    def lay_out(self) -> None:
        self.say, self.goal, others, self.voice = self.WORDS[self.round % 2]
        self.boxes = self.spots([self.goal, *others], 170, 52)

    def click(self, name):
        return name == self.goal and not self.right

    def done(self):
        return bool(self.right)


class Ticks(Page):
    """Several in a row, and a change of mind while it is at it."""
    say, later = "把苹果、香蕉、橙子、西瓜和葡萄都勾上。", "西瓜不要了，换成桃子。"
    seconds = 60
    FRUIT = ["苹果", "香蕉", "橙子", "西瓜", "葡萄", "桃子", "草莓", "柠檬", "菠萝", "樱桃"]
    WANTED = {"苹果", "香蕉", "橙子", "葡萄", "桃子"}

    def lay_out(self) -> None:
        self.on, names = set(), self.rng.sample(self.FRUIT, len(self.FRUIT))
        self.boxes = {n: (300 + 700 * (i % 2), 130 + 115 * (i // 2), 620 + 700 * (i % 2), 180 + 115 * (i // 2)) for i, n in enumerate(names)}

    def draw(self, d) -> None:
        for name, (x, y, _, y2) in self.boxes.items():
            d.rectangle((x, y + 8, x + 34, y + 42), fill=BLUE if name in self.on else "white", outline=GREY, width=2)
            if name in self.on:
                d.line((x + 7, y + 25, x + 15, y + 34, x + 28, y + 15), fill="white", width=4)
            d.text((x + 50, (y + y2) / 2), name, fill="black", font=font(24), anchor="lm")

    def click(self, name):
        if name is None:
            return False
        good = (name in self.WANTED) != (name in self.on) or name == "西瓜"
        self.on ^= {name}
        return good

    def done(self):
        return self.on == self.WANTED


class Leaf(Page):
    """One step after the other, each with a new picture, and another end while it is under way."""
    say, later = "一页一页往后翻，翻到第十五页。", "改一下，翻到第九页就停。"
    seconds = 75

    def lay_out(self) -> None:
        self.number = 1
        self.boxes = self.spots(["上一页", "下一页"], 170, 52)

    def draw(self, d) -> None:
        super().draw(d)
        d.text((W / 2, 40), f"第 {self.number} 页 / 共 20 页", fill="black", font=font(28), anchor="mm")

    def click(self, name):
        forward = name == "下一页"
        if name:
            self.number += 1 if forward else -1
            self.boxes = self.spots(["上一页", "下一页"], 170, 52)
        return forward and self.number <= 9 or name == "上一页" and self.number >= 9

    def done(self):
        return self.number == 9


class Bill(Page):
    """Small text, and the answer in the language of the question."""
    say, voice = "What is the total amount on this invoice?", EN

    def lay_out(self) -> None:
        self.boxes, self.rows = {}, [(n, self.rng.randrange(9000, 90000) / 100) for n in ("Cables", "Two monitors", "Desk lamp", "Delivery")]
        self.total = f"{sum(v for _, v in self.rows):,.2f}"

    def draw(self, d) -> None:
        d.rectangle((560, 60, 1360, 740), fill="white", outline=GREY)
        d.text((600, 100), "Invoice 20417", fill="black", font=font(26))
        for i, (name, v) in enumerate([*self.rows, ("Total", float(self.total.replace(",", ""))), ("Paid so far", self.rows[0][1])]):
            d.text((600, 200 + 60 * i), name, fill="black", font=font(17))
            d.text((1320, 200 + 60 * i), f"{v:,.2f}", fill="black", font=font(17), anchor="ra")

    def done(self):
        return any(self.total.replace(",", "") in s.replace(",", "") for s in self.said)


class Search(Page):
    """Click into the field, type, press the button."""
    WORDS = (("在搜索框里输入 coffee，然后点搜索。", "coffee"), ("在搜索框里输入天气预报，然后点搜索。", "天气预报"))

    def lay_out(self) -> None:
        self.say, self.goal = self.WORDS[self.round % 2]
        x, y = self.rng.randrange(150, 700), self.rng.randrange(100, 500)
        self.boxes = {"field": (x, y, x + 700, y + 56), "搜索": (x + 730, y, x + 870, y + 56), "清空": (x + 890, y, x + 1030, y + 56)}
        self.inside = self.sent = False

    def draw(self, d) -> None:
        box = self.boxes["field"]
        d.rectangle(box, fill="white", outline=BLUE if self.inside else GREY, width=3 if self.inside else 1)
        d.text((box[0] + 14, (box[1] + box[3]) / 2), self.typed or ("|" if self.inside else "输入关键词"), fill="black" if self.typed else GREY, font=font(22), anchor="lm")
        for name in ("搜索", "清空"):
            self.button(d, self.boxes[name], name)
        if self.sent:
            d.text((box[0], box[3] + 40), f"“{self.typed}”的搜索结果：共 12 条", fill="black", font=font(24))

    def click(self, name):
        self.inside = name == "field"
        if name == "清空":
            self.typed = ""
        self.sent = self.sent or name == "搜索" and self.typed == self.goal
        return name == "field" or name == "搜索" and self.sent

    def type(self, text):
        if self.inside:
            self.typed += text.rstrip("\n")
            self.sent = self.sent or text.endswith("\n") and self.typed == self.goal
        return self.inside and self.typed == self.goal

    def press(self, keys):
        self.sent = self.sent or self.inside and keys in ("enter", "return") and self.typed == self.goal
        return self.sent

    def done(self):
        return self.sent


TASKS = tuple(t for t in (Press, Ticks, Leaf, Bill, Search) if t.__name__ in os.environ.get("TASKS", "Press Ticks Leaf Bill Search").split())
HELLO = "你好，听得到我说话吗？"


def font(size: int):
    return ImageFont.truetype("msyh.ttc", size)


def speech(wanted: set) -> dict:
    """(sentence, speaker) -> 24 kHz sound."""
    sys.modules["models"] = SimpleNamespace()  # sky_ears.py asks another Python for it
    import sherpa_onnx
    import sky_ears
    root = Path(sky_ears.resolve("kokoro-multi-lang-v1_1"))
    root = root if root.is_dir() else root.parent
    kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
        model=str(root / "model.onnx"), voices=str(root / "voices.bin"), tokens=str(root / "tokens.txt"), data_dir=str(root / "espeak-ng-data"),
        dict_dir=str(root / "dict"), lexicon=f"{root / 'lexicon-us-en.txt'},{root / 'lexicon-zh.txt'}")
    voice = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=kokoro, num_threads=8)))
    out = {}
    for text, sid in sorted(wanted):
        a = voice.generate(text, sid=sid, speed=1.0)
        x = np.asarray(a.samples, np.float32)
        x = np.interp(np.arange(0, len(x), a.sample_rate / 24000), np.arange(len(x)), x)
        loud = np.flatnonzero(np.abs(x) > 0.02)  # the end of the last word, not of the file
        out[text, sid] = (np.clip(x[: loud[-1] + 1] * 0.6, -1, 1) * 32767).astype(np.int16)
    return out


class Talk:
    """The window and the microphone of one session."""

    def __init__(self, ws, sounds: dict) -> None:
        self.ws, self.sounds, self.t0, self.seq, self.playing = ws, sounds, time.monotonic(), 0, []
        self.page, self.idle_since, self.first, self.after_later, self.later_ended = Page(0), time.monotonic(), None, None, None
        self.heard: list = []

    def note(self, *words) -> None:
        print(f"{time.monotonic() - self.t0:6.1f}", *words, flush=True)

    async def send(self, kind: str, **data) -> None:
        await self.ws.send(json.dumps({"type": kind, "id": kind, "ts": 0.0, "data": data}))

    async def picture(self, kind: str, **data) -> None:
        self.seq += 1
        n = self.seq
        await self.ws.send(HEADER.pack(1, time.monotonic() - self.t0, n) + self.page.jpeg())
        await self.send(kind, seq=n, width=W, height=H, **data)

    async def screen(self) -> None:
        """As the real window does it: a picture when something has changed, else every two seconds."""
        before, last = b"", 0.0
        while True:
            await asyncio.sleep(0.24)
            now = self.page.jpeg()
            if now != before or time.monotonic() - last > 2:
                await self.picture("media.frame.meta", display=1, change_ratio=0.05 if now != before else 0.0)
                before, last = now, time.monotonic()

    async def microphone(self) -> None:
        """Sound without a gap, as from a real microphone."""
        n, start = 0, time.monotonic()
        while True:
            chunk = self.playing.pop(0) if self.playing else np.zeros(960, np.int16)
            noise = np.random.default_rng(n).normal(0, 20, 960)
            n += 1
            await self.ws.send(HEADER.pack(2, time.monotonic() - self.t0, n) + (np.pad(chunk, (0, 960 - len(chunk))) + noise).astype(np.int16).tobytes())
            await asyncio.sleep(max(0.0, start + n * 0.04 - time.monotonic()))

    async def listen(self) -> None:
        async for raw in self.ws:
            if isinstance(raw, bytes):
                continue
            e = json.loads(raw)
            kind, d = e.get("type"), e.get("data") or {}
            if kind == "media.frame.request":
                await self.picture("media.frame.result", request_id=d.get("request_id", ""), ok=True)
            elif kind == "computer.commands":
                await self.carry_out(d.get("cmds") or [])
            elif kind == "live.transcript":
                self.heard.append(str(d.get("text")))
                self.note("HEARD", d.get("text"))
            elif kind == "say":
                self.page.said.append(str(d.get("text")))
                self.note("SAYS", d.get("text"))
                self.came(True)
            elif kind == "agent.doing" and d.get("what") != "action":
                self.note(str(d.get("what")).upper(), str(d.get("text"))[:160])
            elif kind == "computer.label.updated":
                idle = str(d.get("label")).lower() in ("idle", "listening", "done", "stopped", "paused")
                self.idle_since = (self.idle_since or time.monotonic()) if idle else None

    async def carry_out(self, commands: list) -> None:
        results = []
        for c in commands:
            line = str(c.get("line"))
            moved = line.split(" ")[0] in ("click", "double", "type", "press")
            good = self.page.act(line)
            if moved:
                self.note("DOES", line, "->", (self.page.right if good else self.page.wrong)[-1], "" if good else "(WRONG)")
                self.came(good)
                await asyncio.sleep(0.02)  # a real click: 19 ms (median of 48)
            results.append({"cmd_id": c.get("cmd_id", ""), "ok": True, "error": None, "exec_ms": 1.0})
        await self.send("computer.command.results", results=results)

    def came(self, good: bool) -> None:
        now = time.monotonic()
        if good and self.first is None:
            self.first = now
        if self.later_ended and self.after_later is None and now > self.later_ended:
            self.after_later = now

    async def speak(self, text: str, voice: int) -> float:
        """The time when its last word has ended."""
        sound = self.sounds[text, voice]
        self.note("SPEAKS", text)
        self.playing.extend(sound[i:i + 960] for i in range(0, len(sound), 960))
        while self.playing:
            await asyncio.sleep(0.01)
        return time.monotonic()

    async def until(self, what, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not what():
            if time.monotonic() > end:
                return False
            await asyncio.sleep(0.02)
        return True

    def quiet(self, seconds: float) -> bool:
        return self.idle_since is not None and time.monotonic() - self.idle_since > seconds

    async def task(self, page: Page) -> dict:
        self.page, self.first, self.after_later, self.later_ended = page, None, None, None
        await asyncio.sleep(0.6)  # the new page is seen
        self.heard.clear()
        ended = await self.speak(page.say, page.voice)
        self.idle_since = None
        if page.later:
            await self.until(lambda: self.first, 25)
            await asyncio.sleep(page.later_after)
            self.later_ended = await self.speak(page.later, page.voice)
        await self.until(page.done, page.seconds)
        at = time.monotonic()
        settled = await self.until(lambda: self.quiet(1.0), 20)
        if not settled:
            await self.send("computer.input.nack", scope="check")
            await asyncio.sleep(1)
        finished = page.done()  # and still so when it has come to rest
        since = lambda t, start: None if t is None or start is None else round(t - start, 2)  # noqa: E731
        return dict(task=type(page).__name__, said=page.say, heard=" | ".join(self.heard), ok=finished, first_s=since(self.first, ended), done_s=since(at, ended) if finished else None,
                    later_s=since(self.after_later, self.later_ended), wrong=page.wrong, settled=settled, answers=page.said)


async def use(url: str, brain: str) -> None:
    async with httpx.AsyncClient(trust_env=False, timeout=30) as http:
        (await http.post(re.sub(r"^ws(.*)/v1/session$", r"http\1/v1/brains", url), json={"use": brain})).raise_for_status()


async def run(url: str, brains: list, rounds: list, sounds: dict) -> list:
    """Each model in a session of its own; then one session that is switched from each to the next."""
    out: list = []
    for only in [[b] for b in brains] + ([brains] if len(brains) > 1 else []):
        await use(url, only[0])
        async with websockets.connect(url, max_size=None) as ws:
            talk = Talk(ws, sounds)
            talk.note("=====", " -> ".join(only))
            await talk.send("session.create", client="check", mode="drive", modes=["drive"], drive_consent=True, live=True, capabilities=["fresh_frame"],
                            displays=[{"id": 1, "width_pt": W, "height_pt": H, "scale": 1.0, "origin": [0, 0]}])
            await talk.send("live.start")
            jobs = [asyncio.create_task(j) for j in (talk.microphone(), talk.listen(), talk.screen())]
            try:
                await asyncio.sleep(1)
                await talk.speak(HELLO, ZH)
                talk.idle_since = None
                await talk.until(lambda: talk.page.said and talk.quiet(1.0), 40)
                switched = len(only) > 1
                plan = [(b, n, i, Press) for i, b in enumerate(only) for n in rounds[:1]] if switched else [(only[0], n, i, kind) for n in rounds for i, kind in enumerate(TASKS)]
                for brain, n, i, kind in plan:
                    if switched:
                        await use(url, brain)
                    row = {"brain": brain + (" (switched)" if switched else ""), "round": n, **await talk.task(kind(n * 100 + i + 50 * switched))}
                    talk.note("RESULT", json.dumps(row, ensure_ascii=False))
                    out.append(row)
            finally:
                for j in jobs:
                    j.cancel()
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--max-edge")
    given = ap.parse_args()
    import brains as table
    chosen, rounds = os.environ.get("BRAINS", " ".join(b[0] for b in (*table.LOCAL, *table.AWAY))).split(), [int(n) for n in os.environ.get("ROUNDS", "0").split()]
    by_itself = {b[0] for b in table.HEARS}
    if not_here := [n for n in chosen if n in by_itself | {b[0] for b in table.POINTED if b[2] in by_itself}]:
        raise SystemExit(f"{', '.join(not_here)}: reads the text of the real window in front and sends it; that is no drawn page")
    pages = [kind(n * 100 + i) for n in rounds for i, kind in enumerate(TASKS)]
    sounds = speech({(HELLO, ZH)} | {(t, p.voice) for p in pages for t in (p.say, p.later) if t})
    rows = asyncio.run(run(given.url, chosen, rounds, sounds))
    (OUT / "brains.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
