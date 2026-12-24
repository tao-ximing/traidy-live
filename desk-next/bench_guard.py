"""What an unattended desktop run may close, and when it must stop touching the computer for good."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from pathlib import Path

import psutil

DOCUMENT_APPS = ("winword.exe", "excel.exe", "notepad.exe", "calculatorapp.exe")
Seen = frozenset[tuple[int, float]]


class Halted(RuntimeError):
    """The person is back or a protected window came to the front: nothing more may be done."""


def running(names: Iterable[str] = DOCUMENT_APPS) -> Seen:
    """Processes by (pid, start time): a pid alone can be used again by a program of the person's."""
    wanted, found = set(names), set()
    for p in psutil.process_iter(["name", "create_time"]):
        if (p.info["name"] or "").lower() in wanted:
            found.add((p.pid, p.info["create_time"]))
    return frozenset(found)


def end_new(name: str, before: Seen, halted: Callable[[], bool]) -> list[int]:
    """End the processes of `name` that started after `before` was taken. None once the run is halted."""
    ended = []
    for pid, started in sorted(running([name]) - before):
        if halted():
            break
        try:
            p = psutil.Process(pid)
            if p.create_time() == started:
                p.kill()
                ended.append(pid)
        except psutil.NoSuchProcess:
            continue
    return ended


def close_windows(name: str, before: Seen, halted: Callable[[], bool], ask: Callable[[int], None], wait: float = 3.0) -> list[str]:
    """Ask the new processes of `name` to close, as the X does, and never end them: they may hold text."""
    for pid, _ in sorted(running([name]) - before):
        if halted():
            break
        ask(pid)
    end = time.monotonic() + wait
    while running([name]) - before and time.monotonic() < end and not halted():
        time.sleep(0.1)
    return [f"{name}: did not close"] if running([name]) - before else []


def ask_to_close(pid: int) -> None:
    import win32con
    import win32gui
    import win32process

    def each(window: int, _: object) -> bool:
        if win32gui.IsWindowVisible(window) and win32process.GetWindowThreadProcessId(window)[1] == pid:
            win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
        return True

    win32gui.EnumWindows(each, None)


def close_office(before: Seen, halted: Callable[[], bool], connect: Callable[[str], object], keep: Path) -> list[str]:
    """Close the new, never saved documents of Word and Excel after saving each into `keep`: nobody can tell for
    certain that the run made them. One that cannot be saved stays open. A document with a file behind it is
    somebody's: it stays open, and so does its app. `connect` returns the running app or raises."""
    left = []
    for name, prog, kind, ending in (("excel.exe", "Excel.Application", "Workbooks", "xlsx"),
                                     ("winword.exe", "Word.Application", "Documents", "docx")):
        now = running([name])
        if not now or halted():
            continue
        if now & before:
            left.append(f"{name}: was open before the run")
            continue
        try:
            app = connect(prog)
            for doc in list(getattr(app, kind)):
                if halted():
                    return [*left, f"{name}: the run was halted"]
                if doc.Path:
                    left.append(f"{name}: a saved document is open")
                else:
                    keep.mkdir(parents=True, exist_ok=True)
                    copy = keep / f"{time.time_ns()}.{ending}"
                    (doc.SaveAs if kind == "Workbooks" else doc.SaveAs2)(str(copy))
                    if not copy.is_file():
                        raise OSError("not saved")
                    doc.Close(False)
            if not halted() and not len(list(getattr(app, kind))):
                app.Quit()
        except Exception as err:  # COM raises its own types; what stays open is reported
            left.append(f"{name}: {type(err).__name__}")
    return left


def clean_up(before: Seen, halted: Callable[[], bool], keep: Path) -> list[str]:
    """After a case. Returns what was left open and why."""
    import win32com.client

    if halted():
        return ["the run was halted: every window stays as it is"]
    left = close_office(before, halted, win32com.client.GetActiveObject, keep)
    left += close_windows("notepad.exe", before, halted, ask_to_close)
    end_new("calculatorapp.exe", before, halted)   # holds nothing to lose
    return left


