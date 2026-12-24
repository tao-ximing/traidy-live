"""What can be known about the desktop without a model: the control at a spot, what has the focus, which windows are open."""
import ctypes
import queue
import re
import threading
from ctypes import wintypes

OFFICE = re.compile(r"^microsoft\s+(?=(excel|word|powerpoint|outlook|onenote|access|paint)$)", re.I)

PROCESS = {"word": "winword", "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "onenote": "onenote"}


class Elements:
    """Asks Windows about controls in a thread of its own: some programs answer late, and nobody waits for them."""

    def __init__(self):
        self.jobs = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            import comtypes
            import comtypes.client as cc
            comtypes.CoInitialize()
            cc.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia
            tool = cc.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        except Exception:  # noqa: BLE001 - then every control is unknown, and the model is told so
            tool = None
        while True:
            point, box, ready = self.jobs.get()
            try:
                e = tool.ElementFromPoint(wintypes.POINT(*point)) if point else tool.GetFocusedElement()
                box.update(name=(e.CurrentName or "")[:120], type=e.CurrentLocalizedControlType or "")
            except Exception as err:  # noqa: BLE001 - unknown is an answer
                box["error"] = type(err).__name__
            ready.set()

    def ask(self, point=None, wait=0.2) -> dict:
        box, ready = {}, threading.Event()
        self.jobs.put((point, box, ready))
        return dict(box) if ready.wait(wait) else {}


def called(element: dict) -> str:
    """A control in words; unknown when Windows gave no name."""
    name = " ".join((element.get("name") or "").split())[:60]
    return f'{element.get("type") or "control"} "{name}"' if name else "unknown"


def app(name: str) -> str:
    return re.sub(r"^microsoft\s+", "", re.sub(r"[\u200b-\u200f]", "", name).strip().lower())


def matching(name: str, windows: dict, stem: str = "") -> list:
    """Windows {handle: (process, title)} that are meant by the name of an app or, when none is, by a whole title.
    A known app goes by its process: any page or file can be called "Word"."""
    windows = {h: w for h, w in windows.items() if w[0].lower() != "explorer.exe"}  # folders carry any name
    stem = PROCESS.get(app(name)) or stem.lower().removesuffix(".exe")
    if stem:
        hits = [h for h, (p, _) in windows.items() if p.lower().removesuffix(".exe") == stem]
    else:
        hits = [h for h, (p, t) in windows.items() if app(name) in (app(t.split(" - ")[-1]), p.lower().removesuffix(".exe"))]
    return hits or [h for h, (_, t) in windows.items() if t.strip().lower() == name.strip().lower()]


def to_front(h) -> bool:
    """Bring a window forward as it is; True when it really is in front."""
    import time
    u, h = ctypes.windll.user32, ctypes.c_void_p(h)
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    other, me = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None), ctypes.windll.kernel32.GetCurrentThreadId()
    u.mouse_event(1, 0, 0, 0, 0)  # a move by nothing: Windows lets only the sender of the last input change the front window
    u.AttachThreadInput(me, other, True)
    u.SetForegroundWindow(h)
    u.AttachThreadInput(me, other, False)
    for _ in range(10):
        if u.GetForegroundWindow() == h.value:
            return True
        time.sleep(0.05)
    return False
