"""The server of our MiniSkydive (../mini) for the voice session: with our ears (sky_ears.py) and the user's private programs left alone.

Arguments as for sky_ears.py, and --no-ears when the model hears by itself (../qura/no_ears.py); mini_voice.py starts it.
Every click and key is checked before it is sent: chats, mail, notes, the AI apps and terminals are not operated (protect.py); the user opened
browsers and Steam up for sessions like this one.
Every command is checked too: it leaves the files of those programs, passwords, accounts, disks and protection alone, and deletes whole folders
only into the recycle bin."""
import ctypes
import os
import re
import sys
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
POINTS = (("x", "y"), ("x1", "y1"), ("x2", "y2"), ("cx", "cy"))
KEYS = ("type", "press", "hotkey", "scroll")
SILENT = ("say", "wait", "noop", "done", "escalate", "open_app", "open_url", "pen", "marker", "label", "caption", "clear")
PRIVATE = re.compile(
    r"/(tencent|wechat[ \w]*|xwechat_files|weixin|notion|claude[\w-]*|\.claude|\.codex|codex|slack|discord|telegram[ \w]*|thunderbird|\.ssh|\.aws|\.gnupg|\.env)(/|[\"'\s;,)]|$)"
    r"|/(chrome|edge|firefox)/(user data|profiles)|\b(weixin|wechat|wechatappex|qq|notion|claude|codex|slack|discord|telegram|outlook|olk)\.exe\b|\b(cmdkey|vaultcmd)\b", re.I)
SYSTEM = re.compile(
    r"\b(format-volume|clear-disk|initialize-disk|remove-partition|diskpart|vssadmin|wbadmin|bcdedit|cipher|stop-computer|restart-computer|logoff|"
    r"set-executionpolicy|set-mppreference|netsh|net\s+(user|localgroup)|(new|set|remove)-localuser|reg(\.exe)?\s+(add|delete|import)\s+\"?(hklm|hkey_local_machine))\b", re.I)
WHOLE_FOLDER = re.compile(
    r"\b(rd|rmdir|del|erase)\b[^\n&|]*\s/s\b|\b(remove-item|ri|rm|rd|del|rmdir)\b[^\n;|]*\s-r(ec\w*)?\b|\brmtree\s*\(|\brm\s+-\w*r|\bclear-recyclebin\b", re.I)
BIN = ("[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory(PATH,'OnlyErrorDialogs','SendToRecycleBin')")


def forbidden(command: str) -> str | None:
    """Why this command may not run in a session on the user's own computer; None when it may."""
    if PRIVATE.search(re.sub(r"[\\/]+", "/", command)):
        return "that belongs to a private program of the user or holds passwords; do the rest without it or tell the user"
    if SYSTEM.search(command):
        return "disks, accounts and the protection of this computer are not changed; tell the user what would have to be done"
    if WHOLE_FOLDER.search(command):
        return f"a whole folder is not deleted for good. When the user asked for it, use the recycle bin in powershell: Add-Type -AssemblyName Microsoft.VisualBasic; {BIN}"
    return None


def places(args: dict) -> list:
    """Where on the picture an action lands."""
    found = [(args[x], args[y]) for x, y in POINTS if x in args and y in args]
    return found + ([tuple(args["points"][0]), tuple(args["points"][-1])] if args.get("points") else [])


def refusal(cmd, frame, protect, to_screen, at_point, in_front) -> str | None:
    """Why this action may not be sent; None when it may."""
    verb = cmd.verb.lower()
    if verb in SILENT or verb in ("circle", "ellipse") and "color" in cmd.args:
        return None
    windows = [at_point(*to_screen(x, y, frame)) for x, y in places(cmd.args)]
    if verb in KEYS:
        windows.append(in_front())
    bad = next((w for w in windows if protect.is_protected(w)), None)
    if bad is None:
        return None
    return f"{protect.process_name(protect.root_of(bad)) or 'this window'} belongs to the user alone and is not operated; do the rest without it or tell the user"


def guard_commands(bash) -> None:
    """Every command of the model goes through `forbidden` too."""
    original = bash.check_bash_safety
    bash.check_bash_safety = lambda command, **kw: original(command, **kw) or forbidden(command)


def guard(session, windows, types, protect) -> None:
    """Every action of the model goes through `refusal` first."""
    user32, original = ctypes.windll.user32, session._SkydiveWireExecutor.execute
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND

    def to_screen(x, y, frame):
        return windows.map_windows_coords(x, y, frame=frame, primary_bounds=windows.get_windows_primary_bounds())

    async def execute(self, cmd, frame):
        why = refusal(cmd, frame, protect, to_screen, lambda x, y: user32.WindowFromPoint(wintypes.POINT(x, y)), user32.GetForegroundWindow)
        return types.ActionResult(command=cmd, ok=False, error=why) if why else await original(self, cmd, frame)
    session._SkydiveWireExecutor.execute = execute


def main() -> None:
    os.environ["DESK_PERSONAL"] = "1"  # read by protect.py when it is imported
    sys.path += [str(HERE / "vendor"), str(HERE.parent)]  # comtypes, with which ../qura reads the text of windows; and ../qura itself
    if "--no-ears" in sys.argv:
        sys.argv.remove("--no-ears")
        from qura import no_ears as ears
    else:
        sys.modules["models"] = SimpleNamespace(resolve=lambda *key: ears.resolve(*key))  # this Python cannot read the registry itself
        import sky_ears as ears
    import protect
    from qura import plug
    from skydive_agent import types
    from skydive_agent.actions import bash_tool, windows_executor
    from skydive_agent.api import skydive_session
    guard_commands(bash_tool)
    guard(skydive_session, windows_executor, types, protect)
    plug.plug(may_read=lambda window: not protect.is_protected(window))  # the user's private programs are not read either
    ears.main()


if __name__ == "__main__":
    sys.path[:0] = [str(HERE)]
    main()
