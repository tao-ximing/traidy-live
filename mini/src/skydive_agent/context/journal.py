"""The complete log of a session: `journal.jsonl` beside `history.txt`.

`history.txt` and `events.jsonl` are what the model reads back and are cut short for it. This file is for people: every event,
model call (with tokens, times and cost), command output, spoken sentence and changed file, one JSON object a line.

Lines are numbered, and each carries a hash of the line before it, so a missing or changed line is found:

    python -m skydive_agent.context.journal runs/desktop/journal.jsonl          is it whole?
    python -m skydive_agent.context.journal runs/desktop/journal.jsonl --read   the same, as text to read
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable

from ..config import AppConfig
from ..types import format_ts

_LOCK = threading.Lock()  # sessions of one server write to the same file
_TAIL = 1 << 16
_KEYS = re.compile(r"(?i)\b(?:sk|oc_sk|ghp|gho|xox[abp]|AIza)[-_][A-Za-z0-9_\-]{16,}|(?<=bearer )[A-Za-z0-9._\-]{16,}")
_PICTURES = re.compile(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]+")


def _hash(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]


class Journal:
    def __init__(self, path: Path, *, secrets: Callable[[], Iterable[str]] = lambda: ()):
        self.path, self._secrets = Path(path), secrets
        self._size, self._n, self._last = -1, 0, ""
        self._failed = False

    def _catch_up(self) -> str:
        """Where the file stands, also after a restart or another writer. Returns what has to precede the next line."""
        size = self.path.stat().st_size if self.path.exists() else 0
        if size == self._size:
            return ""
        self._n, self._last, self._size = 0, "", size
        if not size:
            return ""
        with self.path.open("rb") as f:
            reach = _TAIL
            while True:
                f.seek(max(0, size - reach))
                tail = f.read()
                whole = [s for s in tail.split(b"\n")[:-1] if s]
                if len(whole) > 1 or reach >= size:
                    break
                reach *= 4
        for raw in reversed(whole):
            try:
                self._n, self._last = json.loads(raw)["n"], raw.decode("utf-8")
                break
            except (ValueError, KeyError, TypeError):
                continue
        return "" if tail.endswith(b"\n") else "\n"

    def _clean(self, text: str) -> str:
        text = _KEYS.sub("[key]", _PICTURES.sub("[picture]", text))
        for secret in self._secrets():
            if secret and len(secret) >= 8:
                text = text.replace(secret, "[key]")
        return text

    def write(self, kind: str, **data: Any) -> None:
        """Never raises: the work goes on without its log, and says so once."""
        now = time.time()
        try:
            with _LOCK:
                gap = self._catch_up()
                head = {"n": self._n + 1, "ts": format_ts(now), "kind": kind}
                body = {k: v for k, v in data.items() if k not in head and k != "prev"}
                line = self._clean(json.dumps({**head, **body, "prev": _hash(self._last)}, ensure_ascii=False, default=str))
                with self.path.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(gap + line + "\n")
                self._n, self._last, self._size = self._n + 1, line, self.path.stat().st_size
        except (OSError, ValueError, TypeError) as e:
            if not self._failed:
                print(f"[JOURNAL] the log cannot be written: {type(e).__name__}: {e}", flush=True)
            self._failed = True


def check(path: Path) -> tuple[int, int | None]:
    """(number of lines, the first line that does not follow from the one before it or None)."""
    last, count = "", 0
    with Path(path).open(encoding="utf-8") as f:
        for count, line in enumerate(f, 1):
            line = line.rstrip("\n")
            try:
                row = json.loads(line)
                if row["prev"] != _hash(last) or row["n"] != count:
                    return count, count
            except (ValueError, KeyError, TypeError):
                return count, count
            last = line
    return count, None


def tokens(usage: dict[str, Any]) -> dict[str, int]:
    """The counts that DeepSeek, OpenAI and Basalt name differently."""
    inside, out = usage.get("prompt_tokens_details") or {}, usage.get("completion_tokens_details") or {}
    return {
        "in": int(usage.get("prompt_tokens") or 0),
        "cached": int(usage.get("prompt_cache_hit_tokens") or inside.get("cached_tokens") or 0),
        "out": int(usage.get("completion_tokens") or 0),
        "thinking": int(out.get("reasoning_tokens") or 0),
    }


def on_this_computer(base_url: str) -> bool:
    return re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\])([:/]|$)", base_url) is not None


def cost(count: dict[str, int], price: dict[str, float] | None, base_url: str) -> float | None:
    """In the currency of the price list, which is per million tokens. A model on this computer costs nothing; None: not known."""
    if on_this_computer(base_url):
        return 0
    if not price:
        return None
    fresh = count["in"] - count["cached"]
    return round((fresh * price["in"] + count["cached"] * price.get("cached", price["in"]) + count["out"] * price["out"]) / 1e6, 8)


@lru_cache(maxsize=1)
def _version() -> dict[str, Any]:
    """The commit, and a hash of the source itself: it may have been changed since the commit."""
    source = Path(__file__).resolve().parents[1]
    code = hashlib.sha256(b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in sorted(source.rglob("*.py")))).hexdigest()[:12]
    try:
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=source, capture_output=True, text=True, timeout=5, **flags)
        commit = done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return {"commit": commit, "source": code}


def _screens() -> list[dict[str, Any]]:
    try:
        import mss

        with mss.mss() as sct:
            return [{k: m.get(k) for k in ("left", "top", "width", "height", "is_primary")} for m in sct.monitors[1:]]
    except Exception:  # no screen, or `mss` is not installed: the log can do without
        return []


def describe(cfg: AppConfig) -> dict[str, Any]:
    """What a session ran with; keys are left out."""
    llm = cfg.llm
    return {
        "version": _version(),
        "computer": {"system": platform.platform(), "python": platform.python_version(), "screens": [] if cfg.agent.dry_run else _screens()},
        "model": {"name": llm.model, "base_url": re.sub(r"//[^/@]*@", "//", llm.base_url), "dialect": llm.dialect, "effort": llm.reflect_reasoning_effort,
                  "max_out": [llm.action_max_tokens, llm.reflect_max_tokens], "timeout_s": llm.timeout_s},
        "speech": {"mode": cfg.asr.mode, "model": cfg.asr.model, "language": cfg.asr.language, **asdict(cfg.vad)},
        "settings": {"agent": asdict(cfg.agent), "context": asdict(cfg.context)},
    }


def _readable(path: Path) -> None:
    for line in Path(path).open(encoding="utf-8"):
        row = json.loads(line)
        rest = {k: v for k, v in row.items() if k not in ("n", "ts", "kind", "prev") and v not in (None, "", [], {})}
        print(f"{row['n']:>6} {row['ts'][11:]} {row['kind']:<18} {json.dumps(rest, ensure_ascii=False)[:600]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if "--read" in sys.argv:
        _readable(Path(sys.argv[1]))
    lines, broken = check(Path(sys.argv[1]))
    print(f"{lines} lines, unbroken" if broken is None else f"broken at line {broken}")
    sys.exit(broken is not None)
