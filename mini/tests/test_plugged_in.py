"""A model that hears, sees and operates by itself brings its own way of working (`skydive_session.OPERATORS`): what a session does with it."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from starlette.testclient import TestClient

from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.api import skydive_session
from skydive_agent.api.server import create_app
from skydive_agent.api.skydive_session import SkydiveAppSession
from skydive_agent.config import AppConfig

DIALECT = "gemini_operator"
LIST = [
    {"name": "qwen", "title": "千问", "dialect": "qwen4", "base_url": "http://127.0.0.1:9/v1", "model": "q"},
    {"name": "own", "title": "Own", "dialect": DIALECT, "base_url": "https://example.test", "model": "m", "api_key": "k"},
]


class Own:
    """Stands for what is plugged in."""
    last_ttft_ms = None

    def __init__(self, session: SkydiveAppSession) -> None:
        self.session, self.heard, self.stopped, self.busy, self.closed = session, [], [], False, False

    def fits(self) -> bool:
        return self.session.runtime.cfg.llm.dialect == DIALECT

    async def submit_text(self, text: str) -> bool:
        self.heard.append(text)
        return True

    async def cancel_current(self, reason: str) -> None:
        self.stopped.append(reason)

    async def aclose(self) -> None:
        self.closed = True


def settings(tmp_path: Path) -> AppConfig:
    cfg = AppConfig()
    cfg.context.runs_dir, cfg.agent.dry_run = str(tmp_path), True
    return cfg


def test_words_go_to_it_and_a_switch_closes_it(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(skydive_session.OPERATORS, DIALECT, Own)

    async def go() -> None:
        session = SkydiveAppSession(None, SkyDiveRuntime(settings(tmp_path)))  # type: ignore[arg-type]
        session.emit = AsyncMock()  # type: ignore[method-assign]
        llm = session.runtime.cfg.llm
        llm.dialect = DIALECT
        await session._start_task("打开地图", source="text")
        own: Any = session._realtime
        assert own.heard == ["打开地图"] and session.runtime.is_idle  # the loop of the other models has not begun

        await session.notify_config_updated()
        assert session._realtime is own and not own.closed  # nothing that concerns it has changed

        session._on_global_esc(False)
        await asyncio.sleep(0)
        assert not own.stopped  # nothing is under way
        own.busy = True
        session._on_global_esc(False)
        await asyncio.sleep(0.05)
        assert own.stopped == ["user_esc"]

        llm.dialect = "qwen4"
        await session.notify_config_updated()
        assert own.closed and session._realtime is None
        await session.runtime.aclose()
    asyncio.run(go())


def test_without_its_way_of_working_such_a_model_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delitem(skydive_session.OPERATORS, DIALECT, raising=False)
    cfg = settings(tmp_path)
    with TestClient(create_app(cfg, runtime=SkyDiveRuntime(cfg))) as web:
        assert web.post("/v1/brains", json={"brains": LIST, "use": "qwen"}).status_code == 200
        refused = web.post("/v1/brains", json={"use": "own"})
        assert refused.status_code == 400 and "own" in refused.json()["error"] and web.get("/v1/brains").json()["now"] == "qwen"
        monkeypatch.setitem(skydive_session.OPERATORS, DIALECT, Own)
        assert web.post("/v1/brains", json={"use": "own"}).json()["now"] == "own"
