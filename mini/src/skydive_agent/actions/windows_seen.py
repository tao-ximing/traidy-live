"""Has a file that was opened come up on the screen? Asked from Windows, so nobody has to look for it (Windows only)."""
from __future__ import annotations

import json
import re
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import PurePath
from typing import NamedTuple

_NAMED = 8  # so many windows are named to the model


def titles() -> list[str]:
    """Titles of the visible windows, the front one first."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32, out = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(window: int, _: int) -> bool:
        length = user32.GetWindowTextLengthW(window)
        if length and user32.IsWindowVisible(window) and not user32.IsIconic(window):
            text = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(window, text, length + 1)
            out.append(text.value)
        return True

    user32.EnumWindows(each, 0)
    return out


def shown(names: set[str]) -> dict[str, str]:
    """Which of these files have a window, and its title."""
    seen = titles()
    found = {n: re.compile(rf"(?<!\w){re.escape(PurePath(n).stem)}(?!\w)", re.IGNORECASE) for n in names}
    return {n: title for n, name in found.items() if (title := next((t for t in seen if name.search(t)), None))}


def wait_for(names: set[str], seconds: float = 6.0) -> dict[str, str]:
    end = time.monotonic() + seconds
    while len(found := shown(names)) < len(names) and time.monotonic() < end:
        time.sleep(0.2)
    return found


class Window(NamedTuple):
    number: int
    title: str
    here: bool  # on the main screen, the only one the model sees


def open_windows() -> list[Window]:
    """The programs' windows that can be seen on some screen, the front one first."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32, dwm, out = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi"), []
    user32.MonitorFromWindow.restype = user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes, user32.MonitorFromPoint.argtypes = [wintypes.HWND, wintypes.DWORD], [wintypes.POINT, wintypes.DWORD]
    main = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(window: int, _: int) -> bool:
        length, handle = user32.GetWindowTextLengthW(window), wintypes.HWND(window)
        helper = user32.GetWindowLongW(handle, -20) & 0x80  # WS_EX_TOOLWINDOW: bars and pop-ups, not a program's window
        if length and user32.IsWindowVisible(handle) and not user32.IsIconic(handle) and not helper:
            hidden, text = wintypes.DWORD(0), ctypes.create_unicode_buffer(length + 1)
            dwm.DwmGetWindowAttribute(handle, 14, ctypes.byref(hidden), 4)  # DWMWA_CLOAKED: kept by Windows, not drawn
            user32.GetWindowTextW(handle, text, length + 1)
            if not hidden.value and text.value != "Program Manager":
                out.append(Window(window, _plain(text.value), user32.MonitorFromWindow(handle, 2) == main))
        return True

    user32.EnumWindows(each, 0)
    return out


def _plain(title: str) -> str:
    return " ".join(re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", title).split())


def places() -> dict[int, bool]:
    return {w.number: w.here for w in open_windows()}


def elsewhere(windows: Callable[[], list[Window]] = open_windows) -> str:
    """What is open but not in the picture, for the model. Without this it takes a window on the side screen for not open."""
    away = [w.title for w in windows() if not w.here]
    if not away:
        return ""
    names = ", ".join(json.dumps(t[:90], ensure_ascii=False) for t in away[:_NAMED]) + (f" and {len(away) - _NAMED} more" if len(away) > _NAMED else "")
    return f"Open on the user's other screen, not in the picture: {names}. `open_app` with exactly such a title brings that window here.\n"


def open_now(windows: Callable[[], list[Window]] = open_windows) -> str:
    """What `open_app` can be given besides programs, for a model that has asked for a name nothing has."""
    names = [json.dumps(w.title[:90], ensure_ascii=False) for w in windows()[:_NAMED]]
    return f"Open windows: {', '.join(names)}" if names else "No window is open"


def named(title: str, windows: Callable[[], list[Window]] = open_windows) -> Window | None:
    return next((w for w in windows() if w.title.casefold() == _plain(title).casefold()), None)


def show(window: Window) -> None:
    """Bring a window that is open to the main screen and to the front."""
    import ctypes
    from ctypes import wintypes

    user32, handle = ctypes.WinDLL("user32"), wintypes.HWND(window.number)
    if not window.here:
        to_main_screen(window.number)
    me = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(wintypes.HWND(front()), None)
    user32.AttachThreadInput(me, other, True)  # Windows refuses the front place to a program that is not attached to the current input
    try:
        user32.BringWindowToTop(handle)
        user32.SetForegroundWindow(handle)
    finally:
        user32.AttachThreadInput(me, other, False)


def to_main_screen(window: int) -> None:
    """Move a window to the main screen, no larger than that; a maximized one stays maximized."""
    import ctypes
    from ctypes import wintypes

    user32, room, rect = ctypes.WinDLL("user32"), wintypes.RECT(), wintypes.RECT()
    handle, full = wintypes.HWND(window), bool(user32.IsZoomed(wintypes.HWND(window)))
    if full:
        user32.ShowWindow(handle, 9)  # SW_RESTORE
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(room), 0)  # SPI_GETWORKAREA: the main screen without the taskbar
    user32.GetWindowRect(handle, ctypes.byref(rect))
    wide, high = min(rect.right - rect.left, room.right - room.left), min(rect.bottom - rect.top, room.bottom - room.top)
    x, y = (room.left + room.right - wide) // 2, (room.top + room.bottom - high) // 2
    user32.SetWindowPos(handle, None, x, y, wide, high, 0x4 | 0x10)  # SWP_NOZORDER | SWP_NOACTIVATE
    if full:
        user32.ShowWindow(handle, 3)  # SW_MAXIMIZE


def front() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes
    return ctypes.WinDLL("user32").GetForegroundWindow() or 0


def bring_over(before: Iterable[int], front_before: int, seconds: float = 3.0, windows: Callable[[], dict[int, bool]] = places,
               front: Callable[[], int] = front, move: Callable[[int], None] = to_main_screen) -> list[int]:
    """A program just opened may come up on another screen, where the model cannot see it. Its new windows are moved,
    and the one that opening brought to the front; every other window stays where the user has it."""
    known, end = set(before), time.monotonic() + seconds
    while True:
        seen, first = windows(), front()
        come = [w for w in seen if w not in known or (w == first != front_before)]
        if come or time.monotonic() >= end:
            break
        time.sleep(0.1)
    away = [w for w in come if not seen[w]]
    for window in away:
        move(window)
    return away
