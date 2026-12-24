"""hard_run at another screen size: python at_1080.py LABEL ids

Sets the screen to 1920x1080, centred with black around it, for as long as the run lasts and puts the old size back however
it ends (not saved in Windows: a restart also brings it back). Black is never in a screenshot. A task that a run did not
reach is done by the next run; a person at the mouse or keyboard ends everything."""
import json, subprocess, sys, time
from pathlib import Path

import win32api, win32con

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "runtime" / "hard"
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


def main() -> int:
    label, left, before, code = sys.argv[1], sys.argv[2].split(","), now(), 0
    print("screen", before, flush=True)
    try:
        put((1920, 1080, before[2], CENTRE))
        print("screen", now(), flush=True)
        for _ in range(5):
            code = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "hard_run.py"), label, "asked", "typed", "2", ",".join(left)]).returncode
            print("run ended", code, flush=True)
            left = [i for i in left if not ((f := OUT / label / i / "result.json").exists() and json.loads(f.read_text(encoding="utf-8")).get("ok") is not None)]
            if not left or code in (3, 4):
                break
    finally:
        put(before)
        print("screen", now(), "not done:", left, flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
