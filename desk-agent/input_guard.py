"""The person keeps their mouse; the agent borrows the pointer only for the instant of a click.

Ported from Opensky (Saad Kamal and contributors, MIT): app/input-guard.js (windowsKeys, waitForRelease) and
app/pointer.js (Pointer.borrow). Nothing here sits in the input path: no hooks, only polling with
GetAsyncKeyState and GetCursorPos, so a busy agent can never slow the person's mouse or keyboard.

- Moving the mouse is not taking over: the agent puts the pointer back where the hand would have left it.
- Holding a key or a mouse button is taking over (Opensky: "Paused · You took control").
- While the agent's own input is going out, the poll ignores what it sees.
"""
import contextlib
import ctypes
import ctypes.wintypes as wt
import threading
import time

user32 = ctypes.windll.user32
user32.GetAsyncKeyState.restype = ctypes.c_short
POLL_S = 0.045          # Opensky polls every 45 ms
GRACE_S = 0.12          # after our own SendInput, the keys we pressed may still read as down for a moment


def _held(vk):
    return user32.GetAsyncKeyState(vk) < 0


def held_keys():
    """windowsKeys(): every key down, VK 8..222, without the gamepad states 0xC3..0xDA."""
    return [vk for vk in range(8, 223) if not (0xC3 <= vk <= 0xDA) and _held(vk)]


def typing():
    return bool(held_keys())


def pressing():
    """A mouse button is down (left, right, middle): never click in the middle of somebody's drag."""
    return any(_held(b) for b in (1, 2, 4))


def cursor():
    p = wt.POINT(); user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def talking_to_us():
    """The person is typing in our own bar or clicking on it (live sessions only): not a takeover."""
    import protect
    if not protect.PERSONAL:
        return False
    import own_panel
    return own_panel.in_use()


class TookControl(Exception):
    pass


class _Monitor:
    def __init__(self):
        self.touches = 0
        self.kind = ""
        self.own_depth = 0
        self.own_until = 0.0
        self.lock = threading.Lock()
        self.thread = None

    def own_now(self):
        return self.own_depth > 0 or time.monotonic() < self.own_until

    def poll(self):
        if self.own_now():
            return
        kind = "keyboard" if typing() else "mouse button" if pressing() else ""
        if kind and talking_to_us():
            return
        if kind and not self.own_now():   # re-check: our input may have started while we read the keys
            with self.lock:
                self.touches += 1; self.kind = kind

    def _run(self):
        while True:
            try:
                self.poll()
            except Exception:
                with self.lock:
                    self.touches += 1; self.kind = "unknown (the input check failed)"
            time.sleep(POLL_S)

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="input-guard", daemon=True)
            self.thread.start()
        return True


_m = _Monitor()


def start():
    return _m.start()


def healthy():
    return _m.thread is not None and _m.thread.is_alive()


def physical_count():
    """How many polls found a person holding a key or a mouse button (only ever grows)."""
    return _m.touches


def last_physical():
    return None, _m.kind


def note_own_input():
    """Called by every SendInput: the next moments of held keys are ours."""
    _m.own_until = max(_m.own_until, time.monotonic() + GRACE_S)


@contextlib.contextmanager
def own():
    """The agent's own input is going out (a modifier held across clicks, a whole typed string)."""
    with _m.lock:
        _m.own_depth += 1
    try:
        yield
    finally:
        note_own_input()
        with _m.lock:
            _m.own_depth -= 1


def borrow(px, py, check, act, delay=time.sleep):
    """Pointer.borrow(): wait until no button is held, move the pointer to the target, pin it there with
    ClipCursor so a hand on the mouse cannot move it, check once more, send the input, then put the pointer
    back where the hand would have left it."""
    for _ in range(100):
        check()
        if not pressing():
            break
        delay(0.05)
    else:
        raise TookControl("a mouse button stayed down")
    home = cursor()
    user32.SetCursorPos(px, py)
    try:
        area = wt.RECT(px, py, px + 1, py + 1)
        user32.ClipCursor(ctypes.byref(area))
        delay(0.015)   # apps need a moment to notice what is under the pointer
        check()
        if cursor() != (px, py):
            user32.SetCursorPos(px, py)
        with own():
            act()
        delay(0.03)
    finally:
        user32.ClipCursor(None)
        now = cursor()
        hand = (now[0] - px, now[1] - py)
        if (hand[0] ** 2 + hand[1] ** 2) ** 0.5 > 200:   # no hand gets that far this fast: stale position
            hand = (0, 0)
        user32.SetCursorPos(home[0] + hand[0], home[1] + hand[1])
