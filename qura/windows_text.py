"""The front window as text, asked from Windows (UI Automation). Windows only; the rules about names are in `screen_text.py`.

Everything that touches Windows' objects runs in one thread of its own: they belong to the thread that made them. A program that does
not answer costs `PATIENCE_S`, then the thread is left behind and a new one is used.
"""
from __future__ import annotations

import asyncio
import ctypes
import functools
import re
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import PureWindowsPath
from typing import Any

from skydive_agent.actions.windows_executor import get_windows_primary_bounds
from skydive_agent.actions.windows_seen import Window, open_windows, show

from .screen_text import DOCUMENT, FIELD, SLIDER, TEXT, WRITABLE, Control, Reading, Rect, clean, without_repeats

PATIENCE_S = 4.0
ANSWER_MS = 1500  # so long one program may take for one question
MOST_CONTROLS = 900
DOCUMENT_MOST = 1500  # letters of a document that are read at a look
PAGE = "网页"
OUR_BAR = ("TkTopLevel", "MiniSkydive")
_ADDRESS = re.compile(r"(?:https?|file|edge|chrome|about|chrome-extension|devtools):", re.I)
_KINDS = {
    "Button": "按钮", "SplitButton": "按钮", "Hyperlink": "链接", "CheckBox": "勾选", "RadioButton": "单选", "ComboBox": "下拉", "MenuItem": "菜单项",
    "TabItem": "标签", "ListItem": "列表项", "TreeItem": "树项", "DataItem": "单元格", "HeaderItem": "表头", "Edit": FIELD, "Document": DOCUMENT,
    "Slider": SLIDER, "Spinner": "数值框", "Text": TEXT, "Image": "图片",
}


def may_read(window: int) -> bool:
    """Replaced by plug.py: some windows belong to the user alone."""
    return True


def _user32() -> Any:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = user32.GetAncestor.restype = user32.FindWindowW.restype = user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    for name in ("IsWindowVisible", "IsIconic", "GetWindowTextLengthW"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    return user32


def process_of(window: int) -> int:
    from ctypes import wintypes

    number = wintypes.DWORD(0)
    _user32().GetWindowThreadProcessId(window, ctypes.byref(number))
    return number.value


def program_of(window: int) -> str:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    handle = kernel32.OpenProcess(0x1000, False, process_of(window))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return PureWindowsPath(path.value).name if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def title_of(window: int) -> str:
    text = ctypes.create_unicode_buffer(512)
    _user32().GetWindowTextW(window, text, 512)
    return clean(text.value)


def class_of(window: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    _user32().GetClassNameW(window, text, 256)
    return text.value


def is_ours(window: int) -> bool:
    """Our own bar and what belongs to it: the user speaks to us there, it is never the window that is worked in."""
    bar = _user32().FindWindowW(*OUR_BAR)
    return bool(bar) and process_of(window) == process_of(bar)


def root_of(window: int) -> int:
    return _user32().GetAncestor(window, 2) or window  # GA_ROOT


def _rect_of(window: int) -> Rect:
    from ctypes import wintypes

    r = wintypes.RECT()
    _user32().GetWindowRect(window, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _on_main_screen(window: int) -> bool:
    left, top, right, bottom = _rect_of(window)
    _, _, wide, high = get_windows_primary_bounds()
    return 0 <= (left + right) // 2 < wide and 0 <= (top + bottom) // 2 < high


def front_window() -> int:
    """The window that is worked in: the one with the keyboard, or the uppermost on the main screen when that is our bar or on another screen."""
    if sys.platform != "win32":
        return 0
    user32 = _user32()
    window = root_of(user32.GetForegroundWindow() or 0)
    if window and user32.IsWindowVisible(window) and not user32.IsIconic(window) and not is_ours(window) and _on_main_screen(window):
        return window
    return next((w.number for w in open_windows() if w.here and not is_ours(w.number)), 0)


def bring_forward(window: int) -> None:
    """The keyboard goes to the window that is worked in, if our bar has it: the user has just typed to us."""
    front = _user32().GetForegroundWindow() or 0
    if front and front != window and is_ours(root_of(front)):
        show(Window(window, "", True))


def lists_of(window: int) -> list[int]:
    """Menus, drop-down lists and the like that lie above the window: they are windows of their own."""
    from ctypes import wintypes

    user32, mine, out = _user32(), process_of(window), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(other: int, _: int) -> bool:  # the uppermost comes first
        if other == window:
            return False
        kind = class_of(other)
        if user32.IsWindowVisible(other) and kind != "tooltips_class32" and (kind == "#32768" or process_of(other) == mine):
            left, top, right, bottom = _rect_of(other)
            if right - left > 8 and bottom - top > 8 and not is_ours(other):
                out.append(other)
        return True

    user32.EnumWindows(each, 0)
    return out[:6]


def window_at(x: int, y: int) -> int:
    from ctypes import wintypes

    found = _user32().WindowFromPoint(wintypes.POINT(x, y))
    return root_of(found) if found else 0


class _Tool:
    """Windows' own objects. Made and used in one thread only."""

    def __init__(self) -> None:
        kept = getattr(sys, "coinit_flags", None)
        sys.coinit_flags = 0  # COINIT_MULTITHREADED: what is read here may be let go of by any thread
        try:
            import comtypes
            import comtypes.client
        finally:
            if kept is None:
                del sys.coinit_flags
            else:
                sys.coinit_flags = kept
        get_windows_primary_bounds()  # says that we count in real pixels, before the first place is asked for
        comtypes.CoInitializeEx(0)
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia

        self.uia, self.error = uia, comtypes.COMError
        try:
            self.tool = comtypes.client.CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation2)
            self.tool.TransactionTimeout = ANSWER_MS
        except (comtypes.COMError, OSError, AttributeError):
            self.tool = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        self.kinds = {getattr(uia, f"UIA_{name}ControlTypeId"): kind for name, kind in _KINDS.items()}
        of_kind = [self.tool.CreatePropertyCondition(uia.UIA_ControlTypePropertyId, number) for number in self.kinds]
        seen = self.tool.CreatePropertyCondition(uia.UIA_IsOffscreenPropertyId, False)
        self.wanted = self.tool.CreateAndCondition(seen, functools.reduce(self.tool.CreateOrCondition, of_kind))
        self.cache = self.tool.CreateCacheRequest()
        for name in ("Name", "ControlType", "BoundingRectangle", "IsEnabled", "IsPassword", "HasKeyboardFocus", "HelpText", "ValueValue", "RangeValueValue",
                     "RangeValueMinimum", "RangeValueMaximum", "IsRangeValuePatternAvailable", "ToggleToggleState", "SelectionItemIsSelected",
                     "ExpandCollapseExpandCollapseState"):
            self.cache.AddProperty(getattr(uia, f"UIA_{name}PropertyId"))

    # --- reading ---
    def read(self) -> Reading:
        start, window = time.perf_counter(), front_window()
        if not window:
            return Reading()
        app = program_of(window)
        if not may_read(window):
            return Reading(window=window, app=app, private=True, windows=frozenset({window}))
        windows = [w for w in (*lists_of(window), window) if w == window or may_read(w)]
        controls = without_repeats(c for w in windows for c in self.controls_of(w))
        return Reading(window=window, app=app, title=title_of(window), controls=controls, windows=frozenset(windows),
                       ms=round((time.perf_counter() - start) * 1000, 1))

    def controls_of(self, window: int) -> list[Control]:
        try:
            found = self.tool.ElementFromHandle(window).FindAllBuildCache(self.uia.TreeScope_Descendants, self.wanted, self.cache)
            elements = [found.GetElement(i) for i in range(min(found.Length, MOST_CONTROLS))]
        except (self.error, ValueError):  # the window has closed, or its program does not answer
            return []
        out = []
        for element in elements:
            try:
                control = self.control(element)
            except (self.error, ValueError):  # it has gone in the meantime
                continue
            if control is not None:
                out.append(control)
        return [self.with_text(c, out) if c.kind == DOCUMENT and not c.value else c for c in out]

    def control(self, e: Any) -> Control | None:
        uia, get = self.uia, e.GetCachedPropertyValue
        kind = self.kinds.get(e.CachedControlType)
        rect = self.on_screen(e.CachedBoundingRectangle)
        if kind is None or rect is None:
            return None
        name = clean((e.CachedName or "").split("\t")[0])
        password = bool(e.CachedIsPassword)
        value, span, flags = "", None, []
        if kind in WRITABLE or kind == "单元格":
            value = "" if password else clean(str(get(uia.UIA_ValueValuePropertyId) or ""))
        if kind == DOCUMENT and _ADDRESS.match(value):
            kind, value = PAGE, ""
        if kind == SLIDER and get(uia.UIA_IsRangeValuePatternAvailablePropertyId):
            span = tuple(float(get(p) or 0) for p in (uia.UIA_RangeValueValuePropertyId, uia.UIA_RangeValueMinimumPropertyId, uia.UIA_RangeValueMaximumPropertyId))
        if not name and kind not in WRITABLE and kind not in (SLIDER, TEXT):
            name = clean(e.CachedHelpText)
        if not name and kind not in WRITABLE and span is None:
            return None
        if not e.CachedIsEnabled:
            flags.append("禁用")
        chosen = kind != TEXT and (get(uia.UIA_ToggleToggleStatePropertyId) == 1 or bool(get(uia.UIA_SelectionItemIsSelectedPropertyId)))
        if chosen:
            flags.append("已选")
        elif kind == "勾选":
            flags.append("未选")
        if kind in ("下拉", "菜单项", "树项", "按钮") and get(uia.UIA_ExpandCollapseExpandCollapseStatePropertyId) == 1:
            flags.append("展开")
        return Control(kind=kind, name=name, rect=rect, value=value, flags=tuple(flags), span=span, focused=bool(e.CachedHasKeyboardFocus),
                       password=password, quiet=kind == "单元格" and not value and not chosen, element=e)

    @staticmethod
    def on_screen(r: Any) -> Rect | None:
        """The part of it on the main screen, the only one the model sees."""
        _, _, wide, high = get_windows_primary_bounds()
        left, top, right, bottom = max(0, r.left), max(0, r.top), min(wide, r.right), min(high, r.bottom)
        return (left, top, right, bottom) if right - left >= 2 and bottom - top >= 2 else None

    def with_text(self, document: Control, others: list[Control]) -> Control:
        """Word and the editors give their text only when asked for it; a page gives it as separate lines."""
        left, top, right, bottom = document.rect
        inside = sum(1 for c in others if c.kind == TEXT and left <= c.middle[0] < right and top <= c.middle[1] < bottom)
        if inside >= 3 or document.password:
            return document
        text = clean(self.text_of(document.element, DOCUMENT_MOST, seen_only=True))
        return Control(**{**{f: getattr(document, f) for f in document.__dataclass_fields__}, "value": text}) if text else document

    def text_of(self, element: Any, most: int, *, seen_only: bool) -> str:
        pattern = self.pattern(element, "Text")
        if pattern is None:
            return ""
        try:
            if not seen_only:
                return pattern.DocumentRange.GetText(most) or ""
            ranges, out = pattern.GetVisibleRanges(), ""
            for i in range(ranges.Length):
                out += ranges.GetElement(i).GetText(most - len(out)) or ""
                if len(out) >= most:
                    break
            return out
        except (self.error, ValueError):
            return ""

    def pattern(self, element: Any, name: str) -> Any:
        """What a control can do beyond being clicked: `Text`, `RangeValue`; None when it cannot."""
        try:
            found = element.GetCurrentPattern(getattr(self.uia, f"UIA_{name}PatternId"))
            return found.QueryInterface(getattr(self.uia, f"IUIAutomation{name}Pattern")) if found else None
        except (self.error, ValueError):
            return None

    # --- one control ---
    def value_of(self, control: Control) -> str | None:
        """What stands in a field now; None when it cannot be read."""
        if control.password:
            return None
        try:
            value = control.element.GetCurrentPropertyValue(self.uia.UIA_ValueValuePropertyId)
        except (self.error, ValueError):
            return None
        if value and not _ADDRESS.match(str(value)):
            return str(value)
        if control.kind == DOCUMENT or self.pattern(control.element, "Text") is not None:
            return self.text_of(control.element, 20000, seen_only=False)
        return str(value or "") if control.kind in WRITABLE else None

    def has_selection(self, control: Control) -> bool:
        pattern = self.pattern(control.element, "Text")
        if pattern is None:
            return False
        try:
            ranges = pattern.GetSelection()
            return any(ranges.GetElement(i).GetText(1) for i in range(ranges.Length))
        except (self.error, ValueError):
            return False

    def slide(self, control: Control, value: float) -> float | None:
        """Sets a slider and says where it stands then; None when it cannot be set this way."""
        pattern = self.pattern(control.element, "RangeValue")
        if pattern is None:
            return None
        try:
            pattern.SetValue(value)
            return float(pattern.CurrentValue)
        except (self.error, ValueError):
            return None


class WindowText:
    """What the operator asks for. One question at a time."""

    def __init__(self, tool: Callable[[], Any] = _Tool) -> None:
        self._make, self._tool, self._thread = tool, None, None
        self.trouble = ""  # why nothing can be read, told once in the log

    def _in_thread(self, name: str, *args: Any) -> Any:
        if self._tool is None:
            self._tool = self._make()
        return getattr(self._tool, name)(*args)

    async def _ask(self, name: str, *args: Any, otherwise: Any) -> Any:
        if self._thread is None:
            self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="window-text")
        try:
            return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(self._thread, self._in_thread, name, *args), PATIENCE_S)
        except TimeoutError:
            self.trouble = f"{name}: no answer within {PATIENCE_S:g} s"
            self.close()
        except Exception as exc:  # noqa: BLE001 - the operator goes on by the picture alone
            self.trouble = f"{name}: {type(exc).__name__}: {exc}"[:300]
        return otherwise

    async def read(self) -> Reading | None:
        """None when Windows or the program does not answer; `trouble` then says why."""
        return await self._ask("read", otherwise=None)

    async def value_of(self, control: Control) -> str | None:
        return await self._ask("value_of", control, otherwise=None)

    async def has_selection(self, control: Control) -> bool:
        return await self._ask("has_selection", control, otherwise=False)

    async def slide(self, control: Control, value: float) -> float | None:
        return await self._ask("slide", control, value, otherwise=None)

    def close(self) -> None:
        thread, self._thread, self._tool = self._thread, None, None
        if thread is not None:
            thread.shutdown(wait=False, cancel_futures=True)
