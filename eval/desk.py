"""The real screen, mouse and keyboard of an unattended run, with its boundaries and its record.

Every action is noted in steps.jsonl with the control under the pointer and a picture of the screen before it. What belongs to the
user is refused: their windows, folders and documents, the desktop, the task manager. Browsers open as the test Edge (edge.py) and
Visual Studio Code with a profile of its own. The hands are those of ../mini, or of the MiniSkydive named in SKY_SOURCE."""
import asyncio
import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
MINI = HERE.parent / "mini"
SKY = Path(os.environ.get("SKY_SOURCE") or MINI)
sys.path[:0] = [str(HERE.parent / "voice/vendor"), str(HERE.parent / "voice"), str(SKY / "src")]
os.environ.pop("DESK_PERSONAL", None)  # the full lists of protect.py: the user's own browsers are closed too

import desk_facts  # noqa: E402
import edge  # noqa: E402
import file_box  # noqa: E402
import protect  # noqa: E402
from person_watch import PersonWatch  # noqa: E402
from skydive_agent.actions import windows_executor as we  # noqa: E402

BENCH, RUNTIME = HERE / "bench", HERE / "runtime"  # the files of the tasks; the records
OFFICE = {"excel.exe": ("Excel", "Workbooks"), "winword.exe": ("Word", "Documents"), "powerpnt.exe": ("PowerPoint", "Presentations")}
CODE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe"
CODE_DIR = RUNTIME / "vscode"
IS_CODE = re.compile(r"\bv ?s ?code|visual studio|^code\b")
IS_BROWSER = re.compile(r"chrome|\bedge\b|msedge|browser|浏览器|firefox|iexplore|internet explorer|\bbrave\b|\bopera\b")
START = ("startmenuexperiencehost.exe", "searchhost.exe", "shellexperiencehost.exe")
BAR = ("excel", "word", "powerpoint", "edge", "paint", "画图", "explorer", "资源管理器", "calculator", "计算器", "start", "开始", "search", "搜索")
CALCULATOR = ("Calculator", "计算器")
HANDS_OFF_S = 0.7  # the person has the mouse or the keyboard: wait until they have let go for so long
u = ctypes.windll.user32


@dataclass(frozen=True)
class Action:
    """What the boundaries look at. Places in thousandths of the screen."""
    kind: str
    at: tuple = ()
    end: tuple = ()
    text: str = ""
    keys: tuple = ()
    notches: int = 0


def title(h) -> str:
    b = ctypes.create_unicode_buffer(300)
    u.GetWindowTextW(ctypes.c_void_p(h), b, 300)
    return b.value


def cls(h) -> str:
    b = ctypes.create_unicode_buffer(100)
    u.GetClassNameW(ctypes.c_void_p(h), b, 100)
    return b.value


def at_pixel(q) -> int:
    return u.GetAncestor(u.WindowFromPoint(wintypes.POINT(*q)), 2)


def command_line(h) -> str:
    try:
        return " ".join(psutil.Process(protect.pid_of(h)).cmdline()).lower()
    except psutil.Error:
        return ""


def test_edge_window(h) -> bool:
    return protect.process_name(h) == "msedge.exe" and str(edge.PROFILE).lower() in command_line(h)


def ours_code(h) -> bool:
    """A window of the VS Code with the test profile, not of the user's own."""
    return str(CODE_DIR).lower() in command_line(h)


def code_args() -> list:
    return [f"--user-data-dir={CODE_DIR}", f"--extensions-dir={CODE_DIR / 'ext'}", "--disable-gpu", "--skip-welcome", "--skip-release-notes"]


def open_code(*more: str) -> None:
    subprocess.Popen([str(CODE), *code_args(), *more], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def placed_windows() -> list:
    """Visible windows that are not minimized: (handle, title, (left, top, right, bottom))."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        if u.IsWindowVisible(h) and not u.IsIconic(h):
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            found.append((h, title(h), (r.left, r.top, r.right, r.bottom)))
        return True
    u.EnumWindows(each, 0)
    return found


def side(rect: tuple, width: int) -> str | None:
    """'left' or 'right' when the window sits in that half (by its centre; at least a third of the screen wide)."""
    left, _, right, _ = rect
    if right - left < width / 3:
        return None
    return "left" if (left + right) / 2 < width / 2 else "right"


def accessibility() -> tuple:
    """Windows' own description of what is on the screen, for the thread that asks: (tool, constants)."""
    import comtypes
    import comtypes.client as cc
    comtypes.CoInitialize()
    cc.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as uia
    return cc.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation), uia


def read_control(h: int, auto_id: str, wait: float = 30) -> str:
    """The name of one control of a window, "" when there is none. In a thread of its own: some programs answer late."""
    box = {}

    def read():
        tool, uia = accessibility()
        e = tool.ElementFromHandle(h).FindFirst(uia.TreeScope_Descendants, tool.CreatePropertyCondition(uia.UIA_AutomationIdPropertyId, auto_id))
        box["name"] = e.CurrentName if e else ""
    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(wait)
    return box.get("name") or ""


def calc_display() -> str:
    """What Calculator shows, such as "Display is 4,554"."""
    h = next((h for name in CALCULATOR if (h := u.FindWindowW("ApplicationFrameWindow", name))), None)
    return read_control(h, "CalculatorResults") if h else ""


class Desk:
    task: Path  # the folder of the record; set for each task

    def __init__(self):
        self.hands = we.WindowsExecutor(app_open_wait_ms=0, coord_space="normalized")
        self.size = we.get_windows_primary_bounds()[2:]
        self.watch, self.person_at, self.grab = PersonWatch().start(), 0.0, threading.local()
        self.n, self.el, self.jobs = 0, {}, queue.Queue()
        threading.Thread(target=self.elements, daemon=True).start()

    # --- looking ---
    def person(self) -> None:
        """Called often: notes when a person last used the mouse or the keyboard."""
        if self.watch.back():
            self.watch.person = self.watch.moves = 0
            self.person_at = time.monotonic()

    def shot(self, longest: int):
        import mss
        from PIL import Image
        if not hasattr(self.grab, "mss"):
            self.grab.mss = mss.mss()
        raw = self.grab.mss.grab(dict(left=0, top=0, width=self.size[0], height=self.size[1]))
        im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        im.thumbnail((longest, longest), Image.Resampling.BILINEAR)
        return im

    def pixels(self, at) -> tuple:
        return we.map_windows_coords(*at, frame=None, primary_bounds=(0, 0, *self.size), coord_space="normalized")

    def elements(self) -> None:
        tool, _ = accessibility()
        while True:
            p, box, ready = self.jobs.get()
            try:
                e = tool.ElementFromPoint(wintypes.POINT(*p)) if p else tool.GetFocusedElement()
                box.update(name=(e.CurrentName or "")[:120], type=e.CurrentLocalizedControlType, auto_id=(e.CurrentAutomationId or "")[:80])
            except Exception as err:  # noqa: BLE001 - noted in the record
                box["error"] = type(err).__name__
            ready.set()

    def element(self, p, wait: float) -> dict:
        box, ready = {}, threading.Event()
        self.jobs.put((p, box, ready))
        ready.wait(wait)
        return box

    def windows(self) -> dict:
        """Only what the task opened: the user's own windows are neither named nor brought forward."""
        return {h: (p, t) for h, (p, t) in protect.top_windows().items()
                if p in OFFICE or p == "mspaint.exe" or p == "code.exe" and ours_code(h) or p == "msedge.exe" and test_edge_window(h)}

    # --- boundaries: each gives the reason why not, or None ---
    def office_doors(self, a: Action, p: list) -> str | None:
        """Ways out of the test inside Office: macros can do anything on this computer, and its own save boxes go to the user's OneDrive."""
        n, keys = (self.el.get("name") or "").strip().lower(), set(a.keys)
        for h in {u.GetForegroundWindow(), *map(at_pixel, p)}:
            t = title(h)
            if t.startswith("Microsoft Visual Basic") and not (a.kind == "key" and keys in ({"esc"}, {"escape"}, {"alt", "f4"}, {"alt", "q"})) and not n.startswith(("关闭", "close", "取消", "cancel")):
                return "macros are not available here; close this window (alt+f4) and work in the document itself"
            if protect.process_name(h) not in OFFICE:
                continue
            if a.kind == "key" and keys in ({"alt", "f11"}, {"alt", "f8"}) or p and re.match(r"(visual basic|宏$|macros?$|查看宏|view macros|录制宏|record macro)", n):
                return "macros are not available here; work in the document itself"
            if cls(h).startswith("NUI") and (a.kind == "key" and {"enter", "return"} & keys and n not in ("确定", "ok", "是", "yes", "否", "no") or a.kind == "type" and "\n" in a.text or p and re.match(r"(保存|save|更多选项|more options)", n)):
                return "new files cannot be saved into the user's folders; cancel (esc). The files of the task are open already"
            if re.match(r"(工作簿|book|文档|document|演示文稿|presentation)\s?\d+\b", t.lower()) and (a.kind == "key" and keys == {"ctrl", "s"} or p and n in ("保存", "save")) or p and re.match(r"(另存为|save as|保存副本|save a copy)", n):
                return "new files cannot be saved into the user's folders. The files of the task are open already"
        return None

    def private(self, el: dict, f: int) -> str | None:
        """Office lists what the user had open last. Only the files of the tests may be opened from there."""
        n = (el.get("name") or "").lower()
        if protect.process_name(f) in OFFICE and re.search(r"\.(docx?|docm|xlsx?|xlsm|csv|pptx?|pdf|rtf|txt)\b", n) and "bench" not in n and (el.get("type") or "").lower() not in ("文档", "document", "编辑", "edit", "窗口", "window", "标题栏"):
            t, m = title(f).lower(), re.search(r"[^\\/]+\.\w+", n)
            if not (m and m[0].split()[0] in t):
                return "that file belongs to the user; make a new one or use the one that is open"
        return None

    def refuse(self, a: Action, p: list) -> str | None:
        """The user's folders, desktop and programs. Said so that the model can go on elsewhere."""
        if a.kind == "key" and {"ctrl", "shift"} <= set(a.keys) and {"esc", "escape"} & set(a.keys):
            return "the task manager belongs to the user"
        if a.kind == "open_app":
            return "that app belongs to the user" if protect.protected_app_name(a.text) and not IS_BROWSER.search(a.text.lower()) else None
        for h in [*map(at_pixel, p), *([u.GetForegroundWindow()] if a.kind in ("type", "key") else [])]:
            if protect.process_name(h) == "code.exe" and not ours_code(h):
                return "this Visual Studio Code window belongs to the user"
            if cls(h) in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd") and p:
                n = (self.el.get("name") or "").lower()
                code_on = any(k == "code.exe" and ours_code(q) for q, (k, _) in protect.top_windows().items())
                if not any(w in n for w in (*BAR, *(["visual studio code"] if code_on else []))):
                    return "that program on the task bar belongs to the user; use the windows of the task or open_app"
        for h in {u.GetForegroundWindow(), *map(at_pixel, p)}:
            if why := file_box.refuses(h, a.kind, a.keys, self.el.get("name"), BENCH / self.task.name):
                return why
            if a.kind == "type" and "\n" in a.text and (why := file_box.refuses(h, "key", ("enter",), None, BENCH / self.task.name)):
                return why
        if a.kind == "open_url":
            ok = re.match(r"(https?://|www\.)", a.text.lower()) or re.match(r"[\w-]+(\.[\w-]+)+(/|$)", a.text) or BENCH.as_uri().lower() in a.text.lower()
            return None if ok else "only web addresses"
        for q in p or [None]:
            h = at_pixel(q) if q else u.GetForegroundWindow()
            k = cls(h)
            if k in ("Progman", "WorkerW"):
                return "the desktop and its icons belong to the user; use the windows that are open, the task bar or open_app"
            if k == "CabinetWClass":
                import pythoncom
                import win32com.client
                pythoncom.CoInitialize()
                here = [w.LocationURL for w in win32com.client.Dispatch("Shell.Application").Windows() if int(w.HWND) == h]
                if not all((x or "").lower().startswith(BENCH.as_uri().lower()) for x in here):
                    return "this folder belongs to the user; go back to the folder of the task"
        return None

    def protected(self, p: list) -> str | None:
        """The window under each point, or the one in front for keys."""
        for h in map(at_pixel, p) if p else [u.GetForegroundWindow()]:
            name = protect.process_name(h) if h else ""
            if name not in START and (not h or protect.is_protected(h) and not test_edge_window(h)):
                return f"{name or 'an unknown window'} belongs to the user and must not be touched; open or bring forward the app you need with open_app / open_url"
        return None

    # --- acting ---
    def do(self, a: Action, send=None) -> str | None:
        """send carries it out and is called only when every boundary let it through; programs and addresses are opened here."""
        self.n += 1
        t0, p, f = time.time(), [self.pixels(q) for q in (a.at, a.end) if q], u.GetForegroundWindow()
        slow = p and (protect.process_name(f) in OFFICE or cls(at_pixel(p[0])).startswith(("Shell_", "#32770")))
        self.el = el = self.element(p[0] if p else None, 0.8 if slow else 0.05)
        row = dict(n=self.n, t=round(t0, 2), kind=a.kind, target=a.text, keys=a.keys, at=a.at, end=a.end, notches=a.notches, element=el, window=title(f), process=protect.process_name(f))
        try:
            self.shot(1400).convert("RGB").save(self.task / f"{self.n:03d}.jpg", quality=65)
        except Exception as e:  # noqa: BLE001 - noted in the record
            row["picture"] = repr(e)[:80]
        try:
            error = self.refuse(a, p) or self.private(el, f) or self.office_doors(a, p) or self.carry_out(a, p, send)
        except Exception as e:  # noqa: BLE001 - told to the model
            error = f"it failed: {type(e).__name__}"
            row["crash"] = traceback.format_exc()[-600:]
        row.update(error=error, took=round(time.time() - t0, 3))
        with (self.task / "steps.jsonl").open("a", encoding="utf-8") as h:
            h.write(json.dumps(row, ensure_ascii=False) + "\n")
        return error

    def carry_out(self, a: Action, p: list, send) -> str | None:
        if time.monotonic() - self.person_at < HANDS_OFF_S:
            until = time.monotonic() + 6
            while time.monotonic() - self.person_at < HANDS_OFF_S and time.monotonic() < until:
                time.sleep(0.05)
            return "The user was using the mouse or the keyboard just now; look at the newest screen first"
        if a.kind == "open_app":
            opened = self.forward(a.text)
            return self.start(a.text) if opened is False else opened
        if a.kind == "open_url":
            edge.browse(a.text)
            return None
        return self.protected(p) or send()

    def forward(self, name: str):
        """The app is open already: its window comes to the front. False: it is not open."""
        open_now = self.windows()
        hits = desk_facts.matching(name, open_now, we.WINDOWS_APP_ALIASES.get(name.strip().lower(), ""))
        if not hits:
            return False
        if len(hits) > 1:
            titles = "; ".join(f'"{open_now[h][1][:80]}"' for h in hits[:6])
            return f"Several of its windows are open: {titles}. open_app with one of these titles brings that one to the front"
        return None if desk_facts.to_front(hits[0]) else "Its window is open, but Windows did not let it come to the front"

    def start(self, name: str) -> str | None:
        name = name.strip()
        if "://" in name:
            return "that is an address; use open_url"
        if IS_CODE.search(name.lower()):
            open_code()
            time.sleep(1.2)
            return None
        if IS_BROWSER.search(name.lower()):
            edge.browse()
            return None
        try:
            asyncio.run(self.hands._open_app(desk_facts.OFFICE.sub("", name)))  # not execute(): that also looks through the user's windows
        except (OSError, RuntimeError) as e:
            return str(e)
        return None
