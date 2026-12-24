"""The server of the voice session for night/brains_check.py: the same shell and ears, but nothing is carried out on this computer.

Clicks and keys go to the drawn pages of the check only. Commands, programs and addresses are refused, no window and no open document is
looked at, and nothing with a name of this computer's user goes to another computer."""
import os
import re
import sys
from pathlib import Path

D = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(D), str(D.parent / "mini/src")]
NOT_HERE = "not possible on this computer: there is only the page on the screen, for mouse and keyboard"
ON_THE_PAGE = {"say", "done", "noop", "wait", "escalate", "click", "double_click", "right_click", "move", "drag", "scroll", "type", "press", "hotkey", "pen", "marker", "label", "caption", "clear"}
PERSONAL = re.compile(rb"[Uu]sers(/|\\\\){1,2}" + re.escape(os.environ.get("USERNAME", "?")).encode())


def seal() -> None:
    import httpx
    import mini_serve
    from skydive_agent.actions import bash_tool
    from skydive_agent.agent import runtime
    from skydive_agent.api import skydive_session
    from skydive_agent.context.journal import on_this_computer
    from skydive_agent.types import ActionResult
    wire = skydive_session._SkydiveWireExecutor
    original, send = wire.execute, httpx.AsyncClient.send

    async def execute(self, cmd, frame):
        if cmd.verb.lower() not in ON_THE_PAGE or self._session.latest_app_frame is None:
            return ActionResult(command=cmd, ok=False, error=NOT_HERE)
        return await original(self, cmd, frame)

    def nothing(self):
        raise RuntimeError(NOT_HERE)

    async def checked(self, request, **options):
        if not on_this_computer(str(request.url)) and PERSONAL.search(request.content):
            raise RuntimeError("a personal path was about to leave this computer")
        return await send(self, request, **options)
    wire.execute, wire._local_executor, httpx.AsyncClient.send = execute, nothing, checked
    mini_serve.guard = lambda *_: None  # it looks at the real window under the place of a click
    bash_tool.check_bash_safety = lambda command, **_: NOT_HERE
    runtime.office_documents = lambda: []
    session_init = skydive_session.SkydiveAppSession.__init__

    def on_its_own(self, ws, base_runtime):
        base_runtime.cfg.context.persistent_desktop_memory = False  # every model begins without what another one has done
        session_init(self, ws, base_runtime)
    skydive_session.SkydiveAppSession.__init__ = on_its_own
    runtime.SkyDiveRuntime._may_name_windows = lambda self: False


if __name__ == "__main__":
    import mini_serve
    seal()
    mini_serve.main()
