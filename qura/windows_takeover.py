"""Has the user taken the mouse or the keyboard? Then the agent lets go at once (Windows only).

Windows tells every press together with the device it came from (Raw Input). Our own clicks and keys come from no device, so they are not
mistaken for the user's. No hook: a slow answer of ours never holds up the user's mouse. Known gap: some touchpads name no device either.
"""
from __future__ import annotations

import ctypes
import sys
import threading
from collections.abc import Callable
from typing import Any

from .windows_text import is_ours, root_of, window_at

_WM_INPUT, _WM_QUIT = 0x00FF, 0x0012
_INPUT_SINK = 0x100  # told although another window has the keyboard
_RID_INPUT = 0x10000003
_MOUSE, _KEYBOARD = 0, 1
_PRESSES = 0x1 | 0x4 | 0x10 | 0x40 | 0x100  # a button goes down: left, right, middle, the two at the side
_WHEEL = 0x400 | 0x800
_RELEASED = 0x1
_ALONE = frozenset({0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xAD, 0xAE, 0xAF, 0xFF})  # shift, ctrl, alt, win, loudness


def _structures() -> tuple[Any, Any, Any]:
    from ctypes import wintypes

    class Device(ctypes.Structure):
        _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT), ("flags", wintypes.DWORD), ("window", wintypes.HWND)]

    class Head(ctypes.Structure):
        _fields_ = [("kind", wintypes.DWORD), ("size", wintypes.DWORD), ("device", wintypes.HANDLE), ("wparam", wintypes.WPARAM)]

    class Class(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("proc", ctypes.c_void_p), ("extra", ctypes.c_int), ("window_extra", ctypes.c_int),
                    ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE), ("back", wintypes.HBRUSH),
                    ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]

    return Device, Head, Class


def touched(kind: int, device: int | None, body: bytes) -> str:
    """What the user has done, from what Windows tells of one event: `mouse`, `wheel`, `key`, or nothing that counts."""
    if not device:
        return ""  # sent by a program, ours included
    if kind == _MOUSE and len(body) >= 6:
        buttons = int.from_bytes(body[4:6], "little")
        return "mouse" if buttons & _PRESSES else "wheel" if buttons & _WHEEL else ""
    if kind == _KEYBOARD and len(body) >= 8:
        flags, key = int.from_bytes(body[2:4], "little"), int.from_bytes(body[6:8], "little")
        return "" if flags & _RELEASED or key in _ALONE else "key"
    return ""


class Takeover:
    """Calls `told(what)` from a thread of its own, unless the press was meant for our own bar."""

    def __init__(self, told: Callable[[str], None]) -> None:
        self._told, self._thread, self._number = told, None, 0
        self.trouble = ""

    def start(self) -> None:
        if sys.platform != "win32" or (self._thread is not None and self._thread.is_alive()):
            return
        self._thread = threading.Thread(target=self._watch, name="takeover", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is not None and self._number:
            ctypes.WinDLL("user32").PostThreadMessageW(self._number, _WM_QUIT, 0, 0)
        self._thread, self._number = None, 0

    def _watch(self) -> None:
        try:
            self._listen()
        except Exception as exc:  # noqa: BLE001 - without it the user still has the stop button and the word "stop"
            self.trouble = f"{type(exc).__name__}: {exc}"

    def _listen(self) -> None:
        from ctypes import wintypes

        user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        Device, Head, Class = _structures()
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.DefWindowProcW.argtypes, user32.DefWindowProcW.restype = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], ctypes.c_ssize_t
        user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
        user32.CreateWindowExW.restype = wintypes.HWND
        kernel32.GetModuleHandleW.argtypes, kernel32.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HMODULE

        def on_message(window: int, message: int, wparam: int, lparam: int) -> int:
            if message == _WM_INPUT:
                self._one(user32, Head, lparam)
            return user32.DefWindowProcW(window, message, wparam, lparam)

        proc, here, name = proc_type(on_message), kernel32.GetModuleHandleW(None), f"MiniSkydiveTakeover{id(self)}"
        made = Class(proc=ctypes.cast(proc, ctypes.c_void_p), instance=here, name=name)
        if not user32.RegisterClassW(ctypes.byref(made)):
            raise ctypes.WinError(ctypes.get_last_error())
        window = user32.CreateWindowExW(0, name, name, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, here, None)  # HWND_MESSAGE: never seen
        if not window:
            raise ctypes.WinError(ctypes.get_last_error())
        both = (Device * 2)(Device(1, 2, _INPUT_SINK, window), Device(1, 6, _INPUT_SINK, window))
        if not user32.RegisterRawInputDevices(both, 2, ctypes.sizeof(Device)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._number, message = kernel32.GetCurrentThreadId(), wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(message))
        user32.DestroyWindow(window)
        user32.UnregisterClassW(name, wintypes.HINSTANCE(here))

    def _one(self, user32: Any, head_type: Any, handle: int) -> None:
        from ctypes import wintypes

        size, head = wintypes.UINT(256), ctypes.sizeof(head_type)
        data = ctypes.create_string_buffer(size.value)
        got = user32.GetRawInputData(handle, _RID_INPUT, data, ctypes.byref(size), head)
        if got in (0, 0xFFFFFFFF) or got == -1:
            return
        info = head_type.from_buffer_copy(data.raw[:head])
        what = touched(info.kind, info.device, data.raw[head:got])
        if what and not self._for_us(user32, what):
            self._told(what)

    @staticmethod
    def _for_us(user32: Any, what: str) -> bool:
        """The user speaks to the bar with these: its buttons, its line to type into."""
        from ctypes import wintypes

        if what == "key":
            user32.GetForegroundWindow.restype = wintypes.HWND
            window = user32.GetForegroundWindow()
            return bool(window) and is_ours(root_of(window))
        place = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(place))
        window = window_at(place.x, place.y)
        return bool(window) and is_ours(window)
