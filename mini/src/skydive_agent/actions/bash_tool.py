"""Controlled async Bash tool for the Slow Planner/Verifier model.

Lets the slow model inspect archived session memory (`history.txt`, `events.jsonl`, `frames/`),
check local files/processes/clipboard, or run quick shell helpers directly while blocking
catastrophic destructive commands and bounding execution time & output size.
"""
from __future__ import annotations

import asyncio
import locale
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_DANGEROUS_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\brm\s+-[^\s]*r[^\s]*\s+(?:/\s*$|/\*|\~/?\s*$|~/?\*|\$HOME\b)", re.IGNORECASE), "destructive recursive delete on root/home"),
    (re.compile(r"\b(?:mkfs|diskutil\s+erase|dd\s+if=.*of=/dev/)", re.IGNORECASE), "disk formatting / raw device overwrite"),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"), "fork bomb"),
)

# ---------------------------------------------------------------------------
# Windows-only handling. `run_safe_bash` runs through `cmd.exe` on Windows hosts, so the helpers
# below only act when the host is Windows (pass `platform="win32"` to exercise them elsewhere).
# ---------------------------------------------------------------------------


def _is_windows(platform: str | None = None) -> bool:
    return (platform or sys.platform) == "win32"


# One command segment (stops at cmd/PowerShell separators) and the protected targets: a drive root,
# `C:\Users` or one user profile directly under it, `~`, and profile/drive variables.
_WIN_SEG = r"[^\n;&|]*"
_WIN_TARGET = (
    r"[\s\"'](?:"
    r"[a-z]:[\\/]?(?:users(?:[\\/][^\\/\s\"'*;&|]+)?[\\/]?)?"
    r"|~[\\/]?"
    r"|\$(?:env:)?(?:userprofile|home)[\\/]?"
    r"|%(?:userprofile|homedrive|systemdrive)%[\\/]?"
    r"|%homedrive%%homepath%[\\/]?"
    r")(?=[\s\"'*;&|)}]|$)"
)
_WIN_START = r"(?:^|[;&|({]\s*)"

# Windows cmd.exe / PowerShell destructive equivalents; switches and the target may appear in any order.
_WINDOWS_DANGEROUS_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(_WIN_START + rf"(?:rd|rmdir)\b(?={_WIN_SEG}/s\b)(?={_WIN_SEG}{_WIN_TARGET})", re.IGNORECASE),
        "recursive delete on a drive root / user profile",
    ),
    (
        re.compile(_WIN_START + rf"(?:del|erase)\b(?={_WIN_SEG}/s\b)(?={_WIN_SEG}{_WIN_TARGET})", re.IGNORECASE),
        "recursive delete on a drive root / user profile",
    ),
    (
        re.compile(_WIN_START + r"format(?:\.com)?\s+(?:/\S+\s+)*[a-z]:", re.IGNORECASE),
        "disk formatting",
    ),
    (
        # PowerShell Remove-Item and its aliases; `-r`, `-rec`, `-Recurse` are all accepted by PowerShell.
        re.compile(
            _WIN_START + rf"(?:remove-item|ri|rm|rmdir|rd|del|erase)\b(?={_WIN_SEG}\s-r[a-z]*\b)(?={_WIN_SEG}{_WIN_TARGET})",
            re.IGNORECASE,
        ),
        "recursive delete on a drive root / user profile",
    ),
)

# Ending a program by force throws away what is not saved in it: also the user's own open work.
_FORCE = "ending a program by force loses what is not saved in it"
_FORCED_END = re.compile(
    rf"\btaskkill\b(?={_WIN_SEG}\s/f\b)|\b(?:stop-process|spps|tskill)\b|\bwmic\b{_WIN_SEG}\b(?:delete|terminate)\b"
    r"|\bos\.kill\s*\(|\bTerminateProcess\b"
    r"|\bget-process\b[^\n]*\.kill\s*\(|\bpsutil\b[\s\S]*\.(?:kill|terminate)\s*\(",
    re.IGNORECASE,
)

# Closing a document without saving does the same. It may be the user's, with words in it that are nowhere else.
_DISCARD = "closing a document that way loses what is not saved in it"
_OFFICE = re.compile(r"\b(?:Word|Excel|PowerPoint)\.Application\b", re.IGNORECASE)
_CLOSES = re.compile(r"\.(?:Close|Quit)\s*\(\s*(?!(?:SaveChanges\s*[:=]+\s*)?(?:True|\$true|-1|1)\b)|\.Saved\s*=\s*(?:True|\$true|-?1)\b")
_SAVES = re.compile(r"\.Save(?:As2?|CopyAs)?\s*\(|\bReadOnly\s*[:=]+\s*(?:True|\$true|-?1)\b", re.IGNORECASE)


_CHART = re.compile(r"(\w+)\s*=\s*[^\n;]*\bChartData\.Workbook\b(?!\s*\.)|\b(ChartData\.Workbook)\b")  # the small sheet behind a chart is part of its document


def _discards(command: str) -> bool:
    charts = {name for m in _CHART.finditer(command) for name in m.groups() if name}
    if charts:
        command = re.sub(rf"\b(?:{'|'.join(map(re.escape, charts))})\.Close\s*\(", "chart_sheet(", command)
    closes = _CLOSES.search(command) if _OFFICE.search(command) else None
    return closes is not None and _SAVES.search(command, 0, closes.start()) is None


# Pages are shown by `open_url`, which every client carries out and checks. A command starts another browser window each time.
_BROWSER = "a browser is not opened by command"
_BROWSERS = r"(?:msedge|chrome|firefox|brave)(?:\.exe)?\b"
_PAGE = rf"(?:{_BROWSERS}|https?://|file://|[^\n&|<>]*\.html?\b)"
_OPENS_PAGE = re.compile(
    _WIN_START + rf"(?:start|start-process|saps|explorer(?:\.exe)?|invoke-item|ii)\s+(?:-filepath\s+)?(?:\"[^\"]*\"\s+)?(?:/\w+\s+)*[\"']?{_PAGE}"
    + "|" + _WIN_START + rf"&?\s*[\"']?(?:[a-z]:[^\"'\n&|]*[\\/])?{_BROWSERS}"
    r"|\bwebbrowser\.\w+\s*\(|\bstartfile\s*\([^\n]*(?:https?://|file://|\.html?\b)"
    rf"|\b(?:Popen|subprocess\.\w+|os\.system)\s*\([^\n]*\b{_BROWSERS}",
    re.IGNORECASE,
)
_POWERSHELL_TEXT = re.compile(r"\b(?:powershell|pwsh)(?:\.exe)?\b.*?\s-c(?:ommand)?\s+[\"']?(.*)", re.IGNORECASE | re.DOTALL)


def _opens_browser(command: str) -> bool:
    if "--headless" in command.lower():  # prints or converts a page, shows nothing
        return False
    inner = _POWERSHELL_TEXT.search(command)
    return any(_OPENS_PAGE.search(text) for text in (command, inner.group(1) if inner else ""))


MISPLACED = "a command inside next_action_plan is not run"
OPENED = "this file is already open on the screen"
WILL_NOT_OPEN = "this file was opened twice and no window came"
_FETCH = "windows are not brought to the front by command"
_FETCHES = re.compile(r"\b(?:SetForegroundWindow|BringWindowToTop|SwitchToThisWindow|AppActivate|ShowWindow(?:Async)?)\s*\(", re.IGNORECASE)
_OPENERS = re.compile(_WIN_START + r"(?:start|start-process|saps|explorer(?:\.exe)?|invoke-item|ii)\s([^\n&|;]*)|\bstartfile\s*\(([^\n)]*)", re.IGNORECASE)
_DOCUMENT = re.compile(r"[^\\/\"'\n]+\.(?:docx?|xlsx?|xlsm|pptx?|pdf|txt|md|csv|png|jpe?g|gif|bmp|mp[34]|mov)\b", re.IGNORECASE)


def opened_files(command: str) -> set[str]:
    """Names of the documents that a command opens for the user to see."""
    inner = _POWERSHELL_TEXT.search(command)
    found = [m.group(1) or m.group(2) or "" for text in (command, inner.group(1) if inner else "") for m in _OPENERS.finditer(text)]
    return {name.strip().lower() for text in found for name in _DOCUMENT.findall(text)}


def starts_program(command: str) -> bool:
    inner = _POWERSHELL_TEXT.search(command)
    return any(_OPENERS.search(text) for text in (command, inner.group(1) if inner else ""))


# What to do instead of a refused command. The others need the user's word.
_INSTEAD = {
    OPENED: 'Nothing was run. The user can see it: finish what is left, or end the task and tell the result with `say "..."`.',
    WILL_NOT_OPEN: 'Nothing was run. The work does not depend on it: do not look for another way to show it. Finish what is left, then end the task and tell the result and where the file is with `say "..."`.',
    _FETCH: (
        "Nothing was run. Work done by commands needs no window: its proof is what a command reads back. "
        'If the next step really is to click or type in a program, write `open_app "..."` in next_action_plan.'
    ),
    _DISCARD: (
        "Nothing was run. Change the document where it is open, or call its Save() before Close(). To take back your own changes use Undo(), "
        "or save, close and copy the file back from `originals`. A document you only want to read: Open(..., ReadOnly=True)."
    ),
    MISPLACED: "Nothing was run. Put the command alone in `command`, without `run_bash` and without any explanation.",
    _BROWSER: 'Nothing was run. To show a page, leave `command` empty and write `open_url "https://..."` or `open_url "file:///C:/..."` in next_action_plan.',
    _FORCE: (
        "Nothing was run. A file that is open in Word, Excel or PowerPoint can be changed where it is open, from Python: "
        "win32com.client.GetActiveObject('PowerPoint.Application'), then Save(). To close a program, save first and use its own Quit()."
    ),
}

# Turning quotes into separators exposes commands nested in `powershell -Command "..."`,
# `pwsh -c '...'` or `cmd /c "..."` to the anchored patterns above.
_QUOTE_CHARS_RE = re.compile(r"[\"'`]")

_LOG_CHARS = 1_000_000  # of one command's output

_CMD_WRAPPER_RE = re.compile(r"^cmd(?:\.exe)?\s+(?:(?:/[a-z0-9]+)\s+)*/[ck]\s+", re.IGNORECASE)


# The first quote belongs to the whole when the next one opens something: `"dir | find """`, not `"C:\my tool.exe" "a"`.
_AROUND_ALL = re.compile(r'"(?:[^"]*"$|[^"]*[\s=(,]")')


def normalize_bash_command(command: str, *, platform: str | None = None) -> str:
    """Normalize a model-supplied shell command for the host shell (Windows only).

    On Windows `run_safe_bash` already executes through `cmd.exe`, so a `cmd /c ...`
    prefix written by the model becomes a nested `cmd.exe /c "cmd /c ..."` and fails
    with a cmd parsing error. Strip leading `cmd`/`cmd.exe` `/c`/`/k` wrappers (and an
    outer quote pair around the remaining command, e.g. `cmd /c "dir /b"`).
    Other hosts get the command back unchanged.
    """
    if not _is_windows(platform):
        return command
    original = (command or "").strip()
    cmd = original
    while cmd:
        m = _CMD_WRAPPER_RE.match(cmd)
        if not m:
            break
        rest = cmd[m.end() :].strip()
        if len(rest) >= 2 and rest[0] == '"' and rest[-1] == '"' and _AROUND_ALL.match(rest):
            rest = rest[1:-1].strip()
        cmd = rest
    return cmd or original


# `python - <<'EOF'` is how every model writes a script of several lines, but cmd.exe has no such form.
_SCRIPT = re.compile(
    r"^(?P<before>[^\n]*?\b(?:python|py)(?:3|w)?(?:\.exe)?\"?)(?P<dash>\s+-)?(?P<args>[^\n<]*?)\s*<<-?\s*['\"]?(?P<end>\w+)['\"]?[ \t]*\n"
    r"(?P<script>.*?)(?:\n(?P=end)[ \t]*(?:\n|$|(?=&))(?P<after>.*))?$",
    re.DOTALL | re.IGNORECASE,
)


def split_script(command: str) -> tuple[str, str | None]:
    """The line for cmd.exe and the script that the Python in it reads from its input; None when there is no script."""
    m = _SCRIPT.match(command.replace("\r\n", "\n"))
    if m is None:
        return command, None
    after = " ".join((m["after"] or "").split("\n")).strip()
    line = f"{m['before']} -{m['args'].rstrip()}" + (f" {after}" if after.startswith("&") else f" && {after}" if after else "")
    return line, m["script"].rstrip("\n") + "\n"


def _windows_fallback_encodings() -> tuple[str, ...]:
    """Encodings to try after UTF-8 on Windows: console OEM code page first, then the ANSI code page.

    `cmd.exe` built-ins (dir / type / ...) write piped output in the console code page, which defaults
    to the OEM code page (cp936 on Chinese Windows, cp437/cp850 on Western Windows).
    """
    return ("oem", locale.getpreferredencoding(False) or "utf-8")


def decode_process_output(raw: bytes, *, platform: str | None = None) -> str:
    """Decode subprocess output bytes.

    Non-Windows hosts decode UTF-8 (replacing invalid bytes). On Windows, try strict UTF-8 first,
    then the console OEM and ANSI code pages, so GBK/cp936 output from `cmd.exe` is not mojibake.
    """
    if not raw:
        return ""
    if not _is_windows(platform):
        return raw.decode("utf-8", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    encodings = _windows_fallback_encodings()
    for enc in encodings:
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    for enc in encodings:
        try:
            return raw.decode(enc, errors="replace")
        except LookupError:
            continue
    return raw.decode("utf-8", errors="replace")


@dataclass
class BashExecResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str
    elapsed_ms: float
    timed_out: bool = False
    blocked: bool = False
    block_reason: str = ""
    changes: str = ""  # which files it changed, from context/originals.py
    showed: bool = False  # it brought a window to the screen: the next check gets a picture

    def format_text(self, max_chars: int = 6000) -> str:
        if self.blocked:
            return (
                f"$ {self.command}\n"
                f"[BLOCKED by safety guardrail: {self.block_reason}]\n"
                + _INSTEAD.get(self.block_reason, "Ask the user for explicit confirmation or choose a safe alternative.")
            )
        status = "TIMEOUT" if self.timed_out else f"exit_code={self.exit_code}"
        header = f"$ {self.command}\n[{status} | {self.elapsed_ms:.0f}ms]"
        out = self.stdout.strip()
        err = self.stderr.strip()
        parts = [header]
        if out:
            parts.append("STDOUT:\n" + out)
        if err:
            parts.append("STDERR:\n" + err)
        if not out and not err:
            parts.append("(no output)")
        joined = "\n".join(parts)
        if len(joined) > max_chars:
            joined = joined[: max_chars - 40] + "\n... (output truncated)"
        return f"{joined}\n{self.changes}" if self.changes else joined


def parse_bash_directive(plan: str) -> str | None:
    """Parse `run_bash <cmd>` or `bash <cmd>` from the slow model's `next_action_plan`.

    Preserves multi-line shell scripts and heredocs (e.g. `cat <<'EOF' > app.py\\n...\\nEOF`).
    """
    text = (plan or "").strip()
    if not text:
        return None
    m = re.match(r"^(?:run_bash|bash)\s+(.+)$", text, re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    return clean_command(m.group(1))


def clean_command(command: str) -> str | None:
    """What the model means to run, without the name of the tool and without quotes around the whole of it."""
    cmd = re.sub(r"^run_bash\s+", "", command.strip(), flags=re.IGNORECASE).strip()
    # Unwrap matching outer quotes only if the entire single-line command was wrapped in quotes
    if "\n" not in cmd and len(cmd) >= 2 and ((cmd[0] == '"' and cmd[-1] == '"') or (cmd[0] == "'" and cmd[-1] == "'")):
        inner = cmd[1:-1]
        if cmd[0] not in inner:
            cmd = inner
    return normalize_bash_command(cmd).strip() or None


# Switching the computer off, where it is carried out. The words alone are often only text: "requires a pc reboot".
_POWER = "system power command"
_POWER_WORD = r"(?:shutdown|reboot|halt|poweroff)(?:\.exe)?(?![\w.-])"
_POWER_CALL = re.compile(
    r"\bshutdown(?:\.exe)?(?:[\"']?\s*,\s*[\"']|[\"']?\s+)[/-]\w|\bshutdown(?:\.exe)?/[a-z]\b"
    r"|\b(?:stop|restart)-computer\b|\bExitWindowsEx\b|\bInitiate(?:System)?Shutdown|\bWin32Shutdown\b"
    r"|\b(?:wmic\b[^\n;&|]*|Win32_OperatingSystem\b[\s\S]*)\b(?:reboot|shutdown)\b"
    rf"|\b(?:system|popen|run|call|check_\w+)\s*\(\s*\[?\s*[\"'](?:sudo\s+)?{_POWER_WORD}",
    re.IGNORECASE,
)
_POWER_LINE = re.compile(rf"(?:^|[;&|({{\n]\s*)(?:(?:sudo|systemctl|call)\s+)*(?:\S*[\\/])?{_POWER_WORD}", re.IGNORECASE)
_SHELL_TEXT = re.compile(r"\b(?:powershell|pwsh|cmd|bash|sh)(?:\.exe)?\s(?:[^\n\"']*\s)?[-/](?:l?c|command)\s+([\"'])(.*)\1", re.IGNORECASE | re.DOTALL)
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")


def _switches_off(command: str) -> bool:
    line = split_script(command)[0]
    inner = _SHELL_TEXT.search(line)
    return bool(_POWER_CALL.search(command)) or any(_POWER_LINE.search(_QUOTED.sub("''", text)) for text in (line, inner.group(2) if inner else ""))


def check_bash_safety(command: str, *, platform: str | None = None) -> str | None:
    for pat, reason in _DANGEROUS_PATTERNS:
        if pat.search(command):
            return reason
    if _switches_off(command):
        return _POWER
    if _is_windows(platform):
        if _FORCED_END.search(command):
            return _FORCE
        if _discards(command):
            return _DISCARD
        if _opens_browser(command):
            return _BROWSER
        if _FETCHES.search(command):
            return _FETCH
        for view in (command, _QUOTE_CHARS_RE.sub(";", command)):
            for pat, reason in _WINDOWS_DANGEROUS_PATTERNS:
                if pat.search(view):
                    return reason
    return None


def refused(command: str, reason: str) -> BashExecResult:
    return BashExecResult(command=command, exit_code=-1, stdout="", stderr=reason, elapsed_ms=0.0, blocked=True, block_reason=reason)


async def _end(proc: asyncio.subprocess.Process) -> None:
    """End a command together with what it runs."""
    if proc.returncode is not None:
        return
    try:
        if _is_windows():
            from .end_command import end_tree

            end_tree(proc.pid)
        if proc.returncode is None:
            proc.kill()
        await asyncio.wait_for(proc.wait(), timeout=2.0)
    except (OSError, TimeoutError) as e:
        print(f"[COMMAND] could not be ended: {type(e).__name__}: {e}", flush=True)


_TAIL_S = 0.4  # after a command has ended, for the rest of its output


async def _until_ended(proc: asyncio.subprocess.Process, given: bytes | None) -> tuple[bytes, bytes]:
    """The output of a command until it ends. A program it has started may hold the pipes for hours: that is not waited for."""
    kept: tuple[bytearray, bytearray] = bytearray(), bytearray()

    async def read(stream: asyncio.StreamReader, into: bytearray) -> None:
        while piece := await stream.read(65536):
            into.extend(piece)

    readers = [asyncio.create_task(read(s, k)) for s, k in zip((proc.stdout, proc.stderr), kept, strict=True)]
    try:
        if given is not None:
            try:
                proc.stdin.write(given)
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass  # it ended without reading all of it; its output says why
            proc.stdin.close()
        while proc.returncode is None:
            await asyncio.wait(readers, timeout=0.02)
            if all(r.done() for r in readers):
                await proc.wait()
        await asyncio.wait(readers, timeout=_TAIL_S)
    finally:
        for r in readers:
            r.cancel()
    return bytes(kept[0]), bytes(kept[1])


async def run_safe_bash(
    command: str,
    *,
    cwd: str | Path,
    timeout_s: float = 30.0,
) -> BashExecResult:
    """Execute a shell command asynchronously with safety checks and a timeout."""
    t0 = time.perf_counter()
    command = normalize_bash_command(command)
    reason = check_bash_safety(command)
    if reason is not None:
        return refused(command, reason)

    line, script = split_script(command) if _is_windows() else (command, None)
    proc = await asyncio.create_subprocess_shell(
        line,
        cwd=str(cwd),
        stdin=None if script is None else asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=None if script is None else {**os.environ, "PYTHONUTF8": "1"},
    )
    try:
        given = None if script is None else script.encode("utf-8")
        raw_out, raw_err = await asyncio.wait_for(_until_ended(proc, given), timeout=max(1.0, timeout_s))
        elapsed = (time.perf_counter() - t0) * 1000.0
        # Kept whole for the log; `format_text` cuts what the model gets.
        out = decode_process_output(raw_out)[:_LOG_CHARS]
        err = decode_process_output(raw_err)[:_LOG_CHARS]
        return BashExecResult(
            command=command,
            exit_code=int(proc.returncode or 0),
            stdout=out,
            stderr=err,
            elapsed_ms=elapsed,
        )
    except asyncio.CancelledError:  # the user has said stop
        await _end(proc)
        raise
    except TimeoutError:
        await _end(proc)
        return BashExecResult(
            command=command,
            exit_code=-1,
            stdout="",
            stderr=f"Command timed out after {timeout_s:.1f}s",
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            timed_out=True,
        )
