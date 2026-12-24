"""Above the bar: on the left everything the user said, on the right what the agent answers, does and is busy with (Windows only).

It only shows messages that arrive anyway and asks no model. The mouse goes through it and no screenshot contains it, so the model
and every check of the window under a click see what is behind it. Because of that it is scrolled with the wheel over the bar.
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Any

BACK, EDGE, HEAD, PLAIN, DIM, LIVE = "#111622", "#2A3548", "#94A3B8", "#F8FAFC", "#7C8BA3", "#7DD3FC"
FONT = "Microsoft YaHei UI"
ALPHA = 0.93
WIDTH, HEIGHT, GAP = 980, 210, 8  # before the scale of the screen
LONGEST = 160  # letters of a command or a plan
STATES = {
    "listening": "在听", "hearing": "听到你在说", "action": "正在做", "working": "正在做", "planning": "看结果，想下一步", "tool": "正在运行命令",
    "search": "在翻之前的记录", "paused": "麦克风关着", "idle": "空闲", "offline": "没连上", "reconnecting": "正在重连", "connecting": "正在连接",
}
VERBS = {
    "click": "点", "double_click": "双击", "right_click": "右键点", "drag": "拖", "scroll": "滚动", "move": "移动鼠标", "type": "输入", "press": "按", "hotkey": "按",
}
TOLD_ELSEWHERE = {"say", "done", "noop", "wait", "escalate", "open_app", "open_url", "pen", "marker", "label", "caption", "clear"}


def shorten(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= LONGEST else line[:LONGEST] + "…"


def doing(what: str, text: str) -> str:
    """One line for the right side; empty when it is shown anyway or says nothing to the user."""
    line = shorten(text)
    if not line:
        return ""
    if what == "action":
        verb, _, rest = line.partition(" ")
        return "" if verb in TOLD_ELSEWHERE else f"{VERBS.get(verb, verb)} {rest.removesuffix(' left')}".strip()
    return {"command": "运行命令：", "plan": "打算：", "failed": "没做成：", "brain": "现在回答的是："}.get(what, "") + line


class TalkPanel:
    def __init__(self, tk: Any, root: Any, scale: float, screen: tuple[int, int]) -> None:
        self._scale, self._screen, self._follow = scale, screen, True
        self.window = win = tk.Toplevel(root)
        win.title("MiniSkydive")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", ALPHA)
        win.configure(bg=EDGE)
        self.width = min(self._px(WIDTH), screen[0] - self._px(32))
        self.height = self._px(HEIGHT)
        self.said, self._said_head = self._column(tk, 0, "你说的")
        self.answers, self._state = self._column(tk, 1, "它")
        win.grid_rowconfigure(0, weight=1)
        win.update_idletasks()
        _behind_the_mouse(win)

    def _px(self, n: int) -> int:
        return max(1, round(n * self._scale))

    def _column(self, tk: Any, place: int, title: str) -> tuple[Any, Any]:
        side = tk.Frame(self.window, bg=BACK)
        side.grid(row=0, column=place, sticky="nsew", padx=(1, 1 if place else 0), pady=1)
        self.window.grid_columnconfigure(place, weight=1, uniform="side")
        side.grid_propagate(False)
        head = tk.Label(side, text=title, fg=HEAD, bg=BACK, font=(FONT, 9, "bold"), anchor="w")
        head.pack(fill="x", padx=self._px(12), pady=(self._px(6), self._px(2)))
        box = tk.Text(side, bg=BACK, fg=PLAIN, font=(FONT, 11), wrap="word", relief="flat", bd=0, highlightthickness=0, width=1, height=1,
                      spacing1=self._px(3), state="disabled", cursor="arrow")
        box.pack(fill="both", expand=True, padx=self._px(12), pady=(0, self._px(8)))
        box.tag_configure("time", foreground=DIM, font=(FONT, 8))
        box.tag_configure("live", foreground=LIVE)
        box.tag_configure("does", foreground=DIM, font=(FONT, 9))
        return box, head

    def place(self, bar_x: int, bar_y: int, bar_width: int) -> None:
        """Above the bar and in the middle of it, or below it when there is no room."""
        x = min(max(0, bar_x + (bar_width - self.width) // 2), max(0, self._screen[0] - self.width))
        y = bar_y - self.height - self._px(GAP)
        if y < 0:
            y = bar_y + self._px(54 + GAP)
        self.window.geometry(f"{self.width}x{self.height}+{x}+{y}")

    def heard(self, text: str, *, final: bool) -> None:
        """The sentence so far takes the place of what was shown of it; the whole one stays."""
        self._write(self.said, text, "said" if final else "live")

    def says(self, text: str) -> None:
        self._write(self.answers, text, "says")

    def does(self, what: str, text: str) -> None:
        self._write(self.answers, doing(what, text), "does")

    def state(self, name: str) -> None:
        self._state.configure(text=f"它 · {STATES.get(name.lower(), name)}")

    def scroll(self, lines: int) -> None:
        for box in (self.said, self.answers):
            box.yview_scroll(lines, "units")
        self._follow = all(box.yview()[1] >= 0.999 for box in (self.said, self.answers))

    def _write(self, box: Any, text: str, tag: str) -> None:
        if not text.strip():
            return
        box.configure(state="normal")
        if box is self.said and box.tag_ranges("live"):
            box.delete("live.first", "live.last")
        now = time.strftime("%H:%M ")
        box.insert("end", now, ("time", tag), text.strip() + "\n", tag)
        box.configure(state="disabled")
        if self._follow:
            box.see("end")


def _behind_the_mouse(win: Any) -> None:
    """Clicks go to what is behind it, it never takes the keyboard, and it is missing from every screenshot."""
    if sys.platform != "win32":
        return
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    window = wintypes.HWND(user32.GetParent(wintypes.HWND(win.winfo_id())) or win.winfo_id())
    layered, through, tool, no_focus = 0x80000, 0x20, 0x80, 0x8000000
    user32.SetWindowLongW(window, -20, user32.GetWindowLongW(window, -20) | layered | through | tool | no_focus)
    user32.SetLayeredWindowAttributes(window, 0, round(ALPHA * 255), 2)
    user32.SetWindowDisplayAffinity(window, 0x11)  # WDA_EXCLUDEFROMCAPTURE
