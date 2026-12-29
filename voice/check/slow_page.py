"""Does a page that answers late get a second click? The real program and the real Qwen4 on a page that is only drawn; nothing is clicked on this computer.

  python check/slow_page.py --out runtime/slow_page/NAME [--delays 0 0.6 1.6 3] [--holds 0 4000] [--times 3]

A click on the button counts at once and shows on the page DELAY seconds later. `hover`: the button turns darker right away, as real ones do.
Every case is one line of OUT/runs.jsonl: how many clicks were wanted, how many were made, and how long it took."""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "mini" / "src")]

from PIL import Image, ImageDraw  # noqa: E402

import skydive_agent.agent.runtime as program  # noqa: E402
from skydive_agent.actions.bash_tool import BashExecResult  # noqa: E402
from skydive_agent.audio.asr import MockASR  # noqa: E402
from skydive_agent.config import VADConfig, load_config  # noqa: E402
from skydive_agent.context.history_store import HistoryStore  # noqa: E402
from skydive_agent.llm.client import UnifiedDualModeLLM  # noqa: E402
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame  # noqa: E402

SIZE = (1920, 1080)
BUTTON = (1240, 560, 1560, 630)
WINDOW = 65536
TASKS = {  # what is asked, and how many clicks on the button that takes
    "one": ("Add one of these headphones to the cart. Use the page on the screen.", 1),
    "zh": ("把这个耳机加到购物车，就在屏幕上这个网页里点。", 1),
    "two": ("Add this to the cart twice, so that the cart holds two. Use the button on the page.", 2),
}


class Page:
    def __init__(self, delay: float, hover: bool) -> None:
        self.delay, self.hover, self.clicks, self.missed = delay, hover, [], 0

    async def execute(self, cmd: ActionCommand, frame: ScreenFrame | None = None) -> ActionResult:
        if cmd.verb in ("click", "double_click"):
            x, y = cmd.args.get("x", -1), cmd.args.get("y", -1)
            if BUTTON[0] <= x <= BUTTON[2] and BUTTON[1] <= y <= BUTTON[3]:
                self.clicks += [time.monotonic()] * (2 if cmd.verb == "double_click" else 1)
            else:
                self.missed += 1
        elif cmd.verb in ("open_app", "open_url"):
            return ActionResult(command=cmd, ok=False, error="not available; the page is on the screen")
        return ActionResult(command=cmd, ok=True)

    def picture(self, seq: int) -> ScreenFrame:
        now = time.monotonic()
        count = sum(now - at >= self.delay for at in self.clicks)
        im = Image.new("RGB", SIZE, (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, SIZE[0], 90), fill=(28, 34, 48))
        d.text((60, 24), "SoundShop", fill="white", font_size=36)
        d.text((1660, 28), f"Cart ({count})", fill="white", font_size=30)
        d.rectangle((160, 200, 1040, 900), fill=(236, 238, 242))
        d.ellipse((420, 360, 780, 720), outline=(60, 60, 70), width=36)
        d.text((1240, 220), "Aria 300 Headphones", fill=(20, 20, 20), font_size=44)
        d.text((1240, 300), "Wireless, 40 hours, black", fill=(90, 90, 90), font_size=28)
        d.text((1240, 400), "$ 89.00", fill=(20, 20, 20), font_size=48)
        d.rounded_rectangle(BUTTON, 12, fill=(190, 90, 10) if self.hover and self.clicks else (240, 130, 30))
        d.text((1310, 576), "Add to cart", fill="white", font_size=34)
        d.text((1240, 680), "Free delivery in 2 to 3 days", fill=(90, 90, 90), font_size=24)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return ScreenFrame(jpeg_bytes=buf.getvalue(), width=SIZE[0], height=SIZE[1], seq=seq)


def nothing_real() -> None:
    """Whatever would reach this computer: commands, windows, open documents."""
    async def no_command(command: str, **_: Any) -> BashExecResult:
        return BashExecResult(command, 1, "", "commands are off for this task; use the page on the screen", 1.0)
    for name, stand_in in {"run_safe_bash": no_command, "bring_over": lambda *_: [], "elsewhere": lambda: "", "open_now": lambda: "", "places": lambda: {},
                           "front": lambda: 0, "office_documents": lambda: []}.items():
        if not hasattr(program, name):
            raise RuntimeError(f"runtime.py has no {name} any more: this test could reach the desktop")
        setattr(program, name, stand_in)


async def one(url: str, name: str, out: Path, case: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config(HERE.parent / "mini/config.toml")
    cfg.vad = VADConfig(backend="energy")
    cfg.llm.base_url, cfg.llm.model, cfg.llm.api_key_value, cfg.llm.timeout_s = url + "/v1", name, "local", 180.0
    cfg.context.max_tokens, cfg.context.reserve_output_tokens = WINDOW, 6400
    cfg.agent.auto_capture_screen, cfg.agent.watch_max_edge, cfg.agent.repeat_hold_ms = False, SIZE[0], case["hold"]
    said, wanted = TASKS[case["task"]]
    page = Page(case["delay"], case["hover"])
    session = f"{case['task']}_{case['delay']}_{case['hover']:d}_{case['hold']}_{case['i']}"
    rt = program.SkyDiveRuntime(cfg, llm=UnifiedDualModeLLM(cfg.llm), asr=MockASR(), executor=page, history=HistoryStore(out / "sessions", session_id=session), frame_provider=page.picture)  # type: ignore[arg-type]
    began = time.monotonic()
    try:
        await asyncio.wait_for(rt.submit_text(said, wait=True), timeout=60)
        ended = "ok"
    except TimeoutError:
        ended = "60 s over"
    return {**case, "wanted": wanted, "clicks": len(page.clicks), "missed": page.missed, "s": round(time.monotonic() - began, 1), "ended": ended}


def table(rows: list[dict[str, Any]]) -> str:
    lines = ["task   hover  delay   hold | too many  right  too few |  clicks           | median s"]
    for key in dict.fromkeys((r["task"], r["hover"], r["delay"], r["hold"]) for r in rows):
        some = [r for r in rows if (r["task"], r["hover"], r["delay"], r["hold"]) == key]
        more, less = sum(r["clicks"] > r["wanted"] for r in some), sum(r["clicks"] < r["wanted"] for r in some)
        lines.append(f"{key[0]:6} {key[1]!s:5} {key[2]:6} {key[3]:6} | {more:8} {len(some) - more - less:6} {less:8} | {[r['clicks'] for r in some]!s:18}| {statistics.median(r['s'] for r in some)}")
    return "\n".join(lines)


async def every(url: str, name: str, given: SimpleNamespace) -> list[dict[str, Any]]:
    rows = []
    with (given.out / "runs.jsonl").open("w", encoding="utf-8") as f:
        for i in range(given.times):  # old and new turn by turn, so that both meet the same conditions
            for task in given.tasks:
                for hover in given.hover:
                    for delay in given.delays:
                        for hold in given.holds:
                            rows.append(await one(url, name, given.out, {"task": task, "hover": bool(hover), "delay": delay, "hold": hold, "i": i}))
                            f.write(json.dumps(rows[-1]) + "\n")
                            f.flush()
    return rows


def main() -> int:
    from mini_voice import first_picture
    from run import service

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delays", type=float, nargs="+", default=[0, 0.6, 1.6, 3])
    ap.add_argument("--holds", type=int, nargs="+", default=[0, 4000])
    ap.add_argument("--hover", type=int, nargs="+", default=[0, 1])
    ap.add_argument("--tasks", nargs="+", default=list(TASKS), choices=list(TASKS))
    ap.add_argument("--times", type=int, default=3)
    given = ap.parse_args()
    given.out = given.out.resolve()
    given.out.mkdir(parents=True, exist_ok=True)
    nothing_real()
    os.environ["BASALT_MAX_CONTEXT"] = str(WINDOW)
    with service("q4", given.out, steady=True) as (url, name):
        first_picture(url, name)
        rows = asyncio.run(every(url, name, given))
    found = table(rows)
    (given.out / "table.txt").write_text(found + "\n", encoding="utf-8")
    print(found)
    return 0


if __name__ == "__main__":
    sys.exit(main())
