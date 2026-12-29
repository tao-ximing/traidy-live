"""Puts this way of working into MiniSkydive (../mini): a session whose model has the dialect `gemini_operator` speaks to an `OperatorBridge`
instead of the runtime's loop, and lends it what it needs.

    voice/mini_serve.py -> plug() -> skydive_session.OPERATORS -> bridge_for(session) -> Lender(session).shell() -> OperatorBridge
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from skydive_agent.actions.windows_executor import get_windows_primary_bounds
from skydive_agent.api import skydive_session
from skydive_agent.api.skydive_session import SkydiveAppSession, resample_pcm16

from . import windows_text
from .operator_bridge import DIALECT, OperatorBridge, Shell


class Lender:
    """What one session lends to the bridge, and the bridge's tasks as the bar shows them."""

    def __init__(self, session: SkydiveAppSession) -> None:
        self._session, self._goal, self._commands = session, "", 0

    def shell(self) -> Shell:
        """Its clicks and keys go the way of all others, through `_wire_executor`."""
        session, runtime = self._session, self._session.runtime
        agent = runtime.cfg.agent
        return Shell(
            llm=lambda: runtime.cfg.llm, prices=lambda: runtime.cfg.prices, frame=lambda: session.latest_app_frame,
            screen=lambda: get_windows_primary_bounds()[2:], execute=session._wire_executor.execute,
            command=self._command if agent.allow_slow_bash and not agent.dry_run else None,
            emit=session.emit, label=session.set_label, open_task=self._opens, close_task=self._closes, listening=lambda: session.live_on,
            to_16k=lambda pcm: resample_pcm16(pcm, 24000, 16000), log=runtime.journal.write, to_front=windows_text.bring_forward,
            keep=lambda frame, label: runtime.history.save_frame(frame, label=label),
        )

    async def _command(self, command: str) -> tuple[bool, str]:
        self._commands += 1
        result = await self._session.runtime.operator_command(command, self._commands)
        return not result.blocked and result.exit_code == 0, result.format_text()

    async def _opens(self, goal: str) -> None:
        session = self._session
        await session._close_active_tasks("stopped", outcome="superseded", reason="superseded_by_new_input")
        self._goal = goal
        session._task_serial += 1
        session._active_task_id = str(session._task_serial)
        rec = {"task_id": session._active_task_id, "title": goal[:140], "state": "active", "notes": []}
        session._tasks[session._active_task_id] = rec
        await session.emit("task.updated", **rec)
        session.runtime.operator_begins()

    async def _closes(self, outcome: str, reason: str) -> None:
        session = self._session
        if session._active_task_id is None:
            return
        if changed := await session.runtime.operator_changed(self._goal):
            await session.emit("say", text=changed)
        await session._close_active_tasks("done" if outcome == "completed" else "stopped", outcome={"stopped": "cancelled"}.get(outcome, outcome), reason=reason)


def bridge_for(session: SkydiveAppSession, **more: Any) -> OperatorBridge:
    return OperatorBridge(Lender(session).shell(), **more)


def plug(*, may_read: Callable[[int], bool]) -> None:
    """Once, before the server starts. `may_read` tells which windows may be read: some belong to the user alone."""
    windows_text.may_read = may_read
    skydive_session.OPERATORS[DIALECT] = bridge_for
