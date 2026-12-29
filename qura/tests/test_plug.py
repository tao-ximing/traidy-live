"""The plug into MiniSkydive, with a real session of it: no network, no screen, no mouse."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from qura import no_ears, windows_text
from qura.operator_bridge import DIALECT, OperatorBridge
from qura.plug import Lender, bridge_for, plug
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.api import skydive_session
from skydive_agent.api.skydive_session import SkydiveAppSession
from skydive_agent.config import AppConfig


class Reader:
    """Stands for the reader of windows; there is none to read."""

    async def read(self) -> None:
        return None

    def close(self) -> None: ...


class Quiet:
    """Stands for the line and for the watcher of the user's hands."""

    def __init__(self, *_: Any, **given: Any) -> None:
        self.given, self.sent, self.up, self.number, self.leaving = given, [], True, 1, False

    def start(self) -> None: ...
    def stop(self) -> None: ...

    async def open(self) -> bool:
        return True

    async def send(self, message: dict[str, Any]) -> bool:
        self.sent.append(message)
        return True

    async def close(self) -> None: ...


def session_of(tmp_path: Path) -> SkydiveAppSession:
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run, cfg.agent.allow_slow_bash = str(tmp_path), False, True
    cfg.llm.dialect, cfg.llm.base_url, cfg.llm.model, cfg.llm.api_key_value = DIALECT, "https://example.test", "live", "k"
    session = SkydiveAppSession(None, SkyDiveRuntime(cfg))  # type: ignore[arg-type]
    session.emit = AsyncMock()  # type: ignore[method-assign]
    return session


def told(session: SkydiveAppSession, kind: str) -> list[dict[str, Any]]:
    return [c.kwargs for c in session.emit.call_args_list if c.args[0] == kind]  # type: ignore[attr-defined]


def test_plugged_in_a_session_speaks_to_the_bridge(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(windows_text, "may_read", windows_text.may_read)
    monkeypatch.setitem(skydive_session.OPERATORS, DIALECT, None)
    plug(may_read=lambda window: window != 5)
    assert skydive_session.OPERATORS[DIALECT] is bridge_for and windows_text.may_read(4) and not windows_text.may_read(5)
    monkeypatch.setitem(skydive_session.OPERATORS, DIALECT, lambda session: bridge_for(session, reader=Reader(), takeover=Quiet, line=Quiet))

    async def go() -> None:
        session = session_of(tmp_path)
        await session._start_task("打开地图", source="text")
        bridge = session._realtime
        assert isinstance(bridge, OperatorBridge) and "打开地图" in str(bridge.line.sent) and session.runtime.is_idle
        session.runtime.cfg.llm.dialect = "qwen4"
        await session.notify_config_updated()
        assert session._realtime is None
        await session.runtime.aclose()
    asyncio.run(go())


@pytest.mark.parametrize(("outcome", "state", "shown"), [("completed", "done", "completed"), ("stopped", "stopped", "cancelled"), ("failed", "stopped", "failed")])
def test_the_bar_shows_its_tasks_like_all_others(tmp_path: Path, outcome: str, state: str, shown: str) -> None:
    async def go() -> None:
        session = session_of(tmp_path)
        shell = Lender(session).shell()
        await shell.close_task("completed", "completed")  # nothing is open
        assert not told(session, "task.outcome")
        await shell.open_task("整理账单")
        assert told(session, "task.updated")[-1]["title"] == "整理账单" and session._active_task_id is not None
        await shell.close_task(outcome, outcome)
        assert [(t["state"], t["outcome"]) for t in told(session, "task.outcome")] == [(state, shown)] and session._active_task_id is None
        await session.runtime.aclose()
    asyncio.run(go())


def test_its_commands_go_the_way_of_all_others(tmp_path: Path) -> None:
    async def go() -> None:
        session = session_of(tmp_path)
        shell = Lender(session).shell()
        await shell.open_task("看看")
        assert shell.command is not None
        ok, text = await shell.command("echo hello_there")
        refused, why = await shell.command("rm -rf /")
        assert ok and "hello_there" in text and not refused and why
        await session.runtime.aclose()
        log = (session.runtime.history.session_dir / "journal.jsonl").read_text(encoding="utf-8")
        assert log.count('"bash.output"') == 2
    asyncio.run(go())


def test_where_nothing_may_be_done_no_command_is_lent(tmp_path: Path) -> None:
    async def go() -> None:
        session = session_of(tmp_path)
        session.runtime.cfg.agent.dry_run = True
        assert Lender(session).shell().command is None
        await session.runtime.aclose()
    asyncio.run(go())


def test_without_ears_no_sound_becomes_a_word() -> None:
    vad, asr = no_ears.Vad(), no_ears.Asr(lambda text: SimpleNamespace(text=text))
    assert vad.feed(b"\1\2" * 800) == [] and vad.flush() == [] and not vad.in_speech and asyncio.run(asr.transcribe(b"", 16000)).text == ""
