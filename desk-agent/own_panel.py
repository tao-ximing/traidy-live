"""Our own bar on the screen (talk_panel.py): the agent must neither type into it nor be blocked by it.
The bar writes its window handle to runtime/panel.hwnd."""
import contextlib
import ctypes
import ctypes.wintypes as wt
import os

import protect

FILE = os.path.join(protect.RUNTIME, "panel.hwnd")
TYPING = os.path.join(protect.RUNTIME, "typing")   # exists while there is unsent text in the bar
user32 = ctypes.windll.user32
GWL_EXSTYLE, TRANSPARENT, LAYERED = -20, 0x20, 0x80000


def hwnd():
    """The bar's window, or 0. The pid is stored too, so a reused handle of another program does not count."""
    try:
        with open(FILE) as f:
            h, pid = (int(v) for v in f.read().split())
    except (OSError, ValueError):
        return 0
    return h if user32.IsWindow(h) and protect.pid_of(h) == pid else 0


def being_typed_in():
    """Unsent text and the keyboard are in the bar: the agent must not take the focus away now."""
    h = hwnd()
    return bool(h) and user32.GetForegroundWindow() == h and os.path.exists(TYPING)


def in_use():
    """The person is typing in the bar or pointing at it: their keys and buttons are for us, not a takeover."""
    h = hwnd()
    if not h:
        return False
    if user32.GetForegroundWindow() == h:
        return True
    p, r = wt.POINT(), wt.RECT()
    user32.GetCursorPos(ctypes.byref(p)); user32.GetWindowRect(h, ctypes.byref(r))
    return r.left <= p.x < r.right and r.top <= p.y < r.bottom


@contextlib.contextmanager
def out_of_the_way():
    """While the agent points somewhere, the bar lets clicks through to the app behind it."""
    h = hwnd()
    if not h:
        yield; return
    style = user32.GetWindowLongW(h, GWL_EXSTYLE)
    user32.SetWindowLongW(h, GWL_EXSTYLE, style | LAYERED | TRANSPARENT)
    try:
        yield
    finally:
        user32.SetWindowLongW(h, GWL_EXSTYLE, (style | LAYERED) & ~TRANSPARENT)
