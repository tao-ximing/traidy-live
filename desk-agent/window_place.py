"""Keep the app being worked on inside the screen the agent can see.

The screenshot, OCR and click coordinates all cover the primary monitor only (holo_step.grab). An app that reopens
on a second monitor is therefore invisible to the brain while its keys still land in it (Hard20 20, run w1)."""
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
SW_MAXIMIZE, SW_RESTORE = 3, 9
SWP_NOZORDER_NOACTIVATE = 0x0004 | 0x0010
OFF_SCREEN = "the window in front is on another monitor, which I cannot see; open_app it again to bring it to the main screen"


def seen_share(rect, width, height):
    """The share of a window rectangle (left, top, right, bottom) that lies on the primary monitor, 0 to 1."""
    left, top, right, bottom = rect
    area = (right - left) * (bottom - top)
    if area <= 0:
        return 0.0
    w = min(right, width) - max(left, 0)
    h = min(bottom, height) - max(top, 0)
    return max(0, w) * max(0, h) / area


def placed(rect, width, height):
    """The same size (cut to the screen if larger), centred on the primary monitor: (x, y, w, h)."""
    w = min(rect[2] - rect[0], width)
    h = min(rect[3] - rect[1], height)
    return (width - w) // 2, (height - h) // 2, w, h


def rect_of(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def bring_to_main_screen(hwnd):
    """Move the window to the primary monitor when most of it is elsewhere. Returns whether it was moved.
    The caller has checked that the window is allowed and not protected."""
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    if seen_share(rect_of(hwnd), width, height) >= 0.5:
        return False
    maximized = bool(user32.IsZoomed(hwnd))
    if maximized:   # a maximized window is bound to its monitor: restore, move, maximize again
        user32.ShowWindow(hwnd, SW_RESTORE)
    x, y, w, h = placed(rect_of(hwnd), width, height)
    user32.SetWindowPos(hwnd, 0, x, y, w, h, SWP_NOZORDER_NOACTIVATE)
    if maximized:
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
    return seen_share(rect_of(hwnd), width, height) >= 0.5
