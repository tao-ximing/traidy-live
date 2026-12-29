"""Plays the model calls of a recorded session again: the same words and pictures in the same order, the pauses between tasks as long as they
were, the history kept by mini's own memory. Nothing is clicked or spoken. For comparing two engines or two ways of keeping the history.

  python check/replay.py --session "2026-12-24 20:22" --out runtime/replay/b_old [--set evict_target_ratio=0.25 ...]

After each question the RECORDED answer goes into the history, not the new one, so every run is asked the same questions. What the model
answers this time is in the result too. Another engine: set BASALT_DIR (run.py). Prints a summary; every call is a line in OUT/calls.jsonl."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "mini" / "src")]

from PIL import Image  # noqa: E402

from skydive_agent.agent.runtime import SkyDiveRuntime  # noqa: E402
from skydive_agent.config import ContextConfig, LLMConfig  # noqa: E402
from skydive_agent.context.memory import SharedKVCacheMemory32K  # noqa: E402
from skydive_agent.llm.client import UnifiedDualModeLLM  # noqa: E402
from skydive_agent.types import ScreenFrame  # noqa: E402

RUNS = HERE / "runtime/voice/runs/desktop"
LOCAL = "qwen4-basalt"
WINDOW = 65536
LONG_READ = 6000  # tokens read anew in one call: more than any picture and its words
SAME_SESSION_S = 600
NAME = re.compile(r"seq_\d+_(?P<label>.+)_(?P<at>\d{8}_\d{6}_\d{3})\.jpg$")
MEDIA = re.compile(rb"images=(\d+) .*?media_ms=([\d.]+)")


def seconds(stamp: str) -> float:
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S.%f").timestamp()


def recorded(journal: Path, session: str) -> list[dict[str, Any]]:
    """What happened in the session that began at `session` (the beginning of its time is enough)."""
    rows = [json.loads(line) for line in journal.open(encoding="utf-8")]
    starts = [i for i, r in enumerate(rows) if r["kind"] == "session.start"]
    first = max((i for i in starts if rows[i]["ts"].startswith(session)), default=None)  # the bar opens one or two empty ones before it
    if first is None:
        raise SystemExit(f"no session began at {session}")
    return rows[first : next((i for i in starts if i > first), len(rows))]


def steps(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The calls of the local model, and before the first call of a task how long nothing was asked of it."""
    out, idle_since = [], None
    for row in rows:
        if row["kind"] == "task.completed":
            idle_since = seconds(row["ts"])
        elif row["kind"] in ("input.accepted", "task.started") and idle_since is not None:
            out.append({"pause": max(0.0, seconds(row["ts"]) - idle_since)})
            idle_since = None
        elif row["kind"] == "model.call" and row.get("model") == LOCAL and row["call"] in ("fast", "check") and not row.get("error"):
            out.append({"call": row})
    return out


def group_of(row: dict[str, Any], folder: Path) -> list[Path]:
    """The files taken for the same purpose in a row, up to the picture the log names. Numbers begin anew each day, so the time decides too."""
    asked_at, found = seconds(row["ts"]), []
    for seq in range(row["picture"], 0, -1):
        same = [m for m in map(NAME.search, map(str, folder.glob(f"seq_{seq:04d}_*"))) if m and 0 <= asked_at - datetime.strptime(m["at"], "%Y%m%d_%H%M%S_%f").timestamp() < SAME_SESSION_S]
        if not same or found and same[0]["label"] != found[0]["label"]:
            break
        found = [same[0], *found]
    return [Path(m.string) for m in found]


def frames_of(row: dict[str, Any], folder: Path) -> list[ScreenFrame]:
    """The pictures of a call as the program sent them: of several it picks five at most, and all but the last are small."""
    count = row["asked"].count("[picture]")
    if not count or not row.get("picture"):
        return []
    group = group_of(row, folder)[-1 if count == 1 else 0 :]
    first, others = SkyDiveRuntime._sample_motion_frames([loaded(path) for path in group], max_frames=5)
    shown = [f for f in (first, *others) if f is not None]
    if len(shown) != count:
        raise SystemExit(f"call {row['n']} had {count} pictures, found {len(shown)}")
    return shown


def loaded(path: Path) -> ScreenFrame:
    with Image.open(path) as im:
        return ScreenFrame(jpeg_bytes=path.read_bytes(), width=im.width, height=im.height, seq=int(path.name.split("_")[1]), saved_path=str(path))


class Engine:
    """Asks as the program does, and reads from the engine's log what the pictures took."""

    def __init__(self, url: str, name: str, log: Path) -> None:
        self.llm = UnifiedDualModeLLM(LLMConfig(base_url=url + "/v1", model=name, api_key_value="local", timeout_s=180.0, action_max_tokens=768, reflect_max_tokens=6144))
        self.log, self.at = log, 0

    def pictures(self) -> list[tuple[int, float]]:
        with self.log.open("rb") as f:
            f.seek(self.at)
            new = f.read()
        self.at += len(new)
        return [(int(n), float(ms)) for n, ms in MEDIA.findall(new)]

    async def ask(self, call: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        began = time.perf_counter()
        if call == "fast":
            answer = "".join([piece async for piece in self.llm.stream_fast_action(messages)])
            usage, first = dict(self.llm.last_usage), self.llm.last_ttft_ms
        else:
            result = await self.llm.reflect_low_thinking(messages)
            answer, usage, first = result.content, result.usage, result.ttft_ms
        ms = (time.perf_counter() - began) * 1000
        await asyncio.sleep(0.05)  # the engine writes its line right after the answer
        shown = self.pictures()
        return {"ms": round(ms), "first_ms": first and round(first), "in": usage.get("prompt_tokens"), "out": usage.get("completion_tokens"),
                "cached": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"), "media_ms": sum(ms for _, ms in shown),
                "pictures": max((n for n, _ in shown), default=0), "answer": answer}


async def rest(engine: Engine, memory: SharedKVCacheMemory32K, pause: float) -> dict[str, Any] | None:
    """What the program does once a task is over (runtime.py, end of `_run_goal`): it has as long as the user was silent."""
    if memory.should_idle_rollover():
        memory.rollover_for_prefill()
    if not memory.needs_prefill:
        return None
    began = time.perf_counter()
    try:
        memory.mark_prefilled(await asyncio.wait_for(engine.llm.prefill_cache(memory.messages()), timeout=max(0.01, pause)))
        done = True
    except TimeoutError:
        done = False
    engine.pictures()
    return {"prefill_ms": round((time.perf_counter() - began) * 1000), "pause_ms": round(pause * 1000), "done": done, "tokens": memory.stats()["estimated_tokens"]}


async def play(engine: Engine, rows: list[dict[str, Any]], cfg: ContextConfig, out: Path, limit: int) -> tuple[list[dict[str, Any]], list[float]]:
    memory = SharedKVCacheMemory32K(rows[0]["system_prompt"], cfg)
    memory.set_server_max_model_len(WINDOW)
    memory.append_user("Earlier sessions are in history.txt.", tag="prior_memory_digest")
    memory.append_assistant("Understood — prior persistent computer memory loaded.", tag="prior_memory_ack")
    results = []
    with (out / "calls.jsonl").open("w", encoding="utf-8") as f:
        for step in steps(rows)[: limit or None]:
            if "pause" in step:
                found = await rest(engine, memory, step["pause"])
                result = found and {"kind": "rest", **found}
            else:
                row = step["call"]
                shown = frames_of(row, RUNS / "frames")
                asked = row["asked"].replace("[picture]", "").rstrip("\n")
                cut = memory.append_user(asked, frame=shown[0] if shown else None, extra_frames=shown[1:], ts=seconds(row["ts"]))
                got = await engine.ask(row["call"], memory.messages())
                memory.append_assistant(row["answer"])
                result = {"kind": row["call"], "n": row["n"], "cut": cut, **got, "recorded": row["answer"], "recorded_ms": row["ms"], "shown": [s.seq for s in shown]}
            if result:
                results.append(result)
                f.write(json.dumps(result, ensure_ascii=False) + "\n")
                f.flush()
    return results, await whole_reads(engine, memory)


async def whole_reads(engine: Engine, memory: SharedKVCacheMemory32K, times: int = 3) -> list[float]:
    """How long the engine takes to read all of the history anew: seconds per 10,000 tokens."""
    took = []
    for i in range(times):
        first, *others = memory.messages()
        got = await engine.ask("fast", [{**first, "content": f"{i} {first['content']}"}, *others, *([] if others[-1]["role"] == "user" else [{"role": "user", "content": "Say ok."}])])
        took.append(round(got["first_ms"] / 1000 / got["in"] * 10_000, 2))
    return took


def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    calls = [r for r in results if r["kind"] != "rest"]
    rests = [r for r in results if r["kind"] == "rest"]
    long = [r for r in calls if (r["in"] or 0) - (r["cached"] or 0) > LONG_READ]
    new = [r for r in calls if r["media_ms"] > 20 and len(r["shown"]) == 1 and r not in long]
    fast = [r["ms"] for r in calls if r["kind"] == "fast" and r["shown"]]
    first = [r["first_ms"] for r in calls if r["kind"] == "fast" and r["shown"] and r["first_ms"] and r not in long]
    few, many = [r["media_ms"] for r in new if r["pictures"] <= 6], [r["media_ms"] for r in new if r["pictures"] >= 15]

    def mid(values: list[float]) -> int | None:
        return round(statistics.median(values)) if values else None

    return {"calls": len(calls), "calls_s": round(sum(r["ms"] for r in calls) / 1000, 1), "fast_with_picture_ms": mid(fast), "first_word_ms": mid(first),
            "long_reads": len(long), "long_reads_s": round(sum(r["ms"] for r in long) / 1000, 1), "longest_s": round(max((r["ms"] for r in long), default=0) / 1000, 1),
            "media_s": round(sum(r["media_ms"] for r in calls) / 1000, 1), "media_ms": mid([r["media_ms"] for r in new]),
            "media_ms_up_to_6": mid(few), "media_ms_from_15": mid(many), "rests": len(rests), "rests_cut_short": sum(not r["done"] for r in rests),
            "same_answer": sum(r["answer"].strip() == r["recorded"].strip() for r in calls if r["kind"] == "fast"), "fast": sum(r["kind"] == "fast" for r in calls)}


def settings(given: list[str]) -> ContextConfig:
    cfg = ContextConfig(max_tokens=WINDOW, reserve_output_tokens=6400)
    for item in given:
        name, value = item.split("=", 1)
        if not hasattr(cfg, name):
            raise SystemExit(f"no such setting: {name}")
        setattr(cfg, name, type(getattr(cfg, name))(float(value)) if not isinstance(getattr(cfg, name), str) else value)
    return cfg


def main() -> int:
    from mini_voice import first_picture
    from run import service

    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--beside", nargs="*", default=[], help="another program on the graphics card once the engine runs: the arguments of take_vram.py")
    given = ap.parse_args()
    cfg, rows = settings(given.set), recorded(RUNS / "journal.jsonl", given.session)
    given.out.mkdir(parents=True, exist_ok=True)
    os.environ["BASALT_MAX_CONTEXT"] = str(WINDOW)
    with service("q4", given.out.resolve(), steady=True) as (url, name):
        first_picture(url, name)
        engine = Engine(url, name, given.out / "engine.log")
        engine.pictures()
        other = subprocess.Popen([sys.executable, str(HERE / "check/take_vram.py"), *given.beside], stdin=subprocess.PIPE, stdout=subprocess.PIPE) if given.beside else None
        if other and b"holding" not in other.stdout.readline():
            raise SystemExit("take_vram.py did not get the memory")
        results, reads = asyncio.run(play(engine, rows, cfg, given.out, given.limit))
        found = {**summary(results), "whole_read_s_per_10k": reads}
        if other:
            other.stdin.close()
    (given.out / "summary.json").write_text(json.dumps({"session": given.session, "set": given.set, "beside": given.beside, "basalt": os.environ.get("BASALT_DIR", "v0.7.3"), **found}, indent=1), encoding="utf-8")
    print(json.dumps(found, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
