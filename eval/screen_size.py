"""The screen at 1920x1080 for a run, centred with black around it. Not saved in Windows: a restart also brings the old size back.
Black is never in a picture."""
import time

import win32api
import win32con

FIXED, CENTRE = 0x20000000, 2  # DM_DISPLAYFIXEDOUTPUT, DMDFO_CENTER


def now() -> tuple:
    m = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
    return m.PelsWidth, m.PelsHeight, m.DisplayFrequency, m.DisplayFixedOutput


def put(size: tuple) -> None:
    m = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
    m.PelsWidth, m.PelsHeight, m.DisplayFrequency, m.DisplayFixedOutput = size
    m.Fields = win32con.DM_PELSWIDTH | win32con.DM_PELSHEIGHT | win32con.DM_DISPLAYFREQUENCY | FIXED
    if (code := win32api.ChangeDisplaySettings(m, 0)) != win32con.DISP_CHANGE_SUCCESSFUL:
        raise RuntimeError(f"the screen stayed as it was: {code}")
    time.sleep(4)
