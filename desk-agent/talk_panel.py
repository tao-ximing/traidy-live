"""The floating bar and the conversation above it: what was heard and what the agent answers, as text only.
Reads runtime/ui.jsonl; typed text and Stop go to runtime/voice_inbox.jsonl. Look and behaviour follow the panel the
user tried on MiniSkydive (windows/talk_panel.py). Closing the bar ends the session."""
import ctypes
import json
import os
import sys
import time
import tkinter as tk

import own_panel
import protect
import voice_sense
import voice_stream as vs

BG, USER, AGENT, DIM = "#0F172A", "#93C5FD", "#F8FAFC", "#64748B"
STATES = {"starting": ("启动中…", "#F59E0B"), "listening": ("在听", "#22C55E"), "thinking": ("在干活", "#3B82F6"),
          "mic off": ("麦克风已关", "#64748B"), "mic silent": ("麦克风没声音", "#EF4444"), "no mic": ("没找到麦克风", "#EF4444"),
          "error": ("大脑没响应", "#EF4444")}
KEEP, HIDE_AFTER_S, WIDTH = 8, 60.0, 620
user32 = ctypes.windll.user32


def add(lines, who, text, final):
    """Words still being spoken replace their own earlier, unfinished version."""
    kept = tuple(l for l in lines if l[2] or l[0] != who)
    return (*kept, (who, text.strip(), final))[-KEEP:] if text.strip() else kept


def status(mic, busy):
    """A microphone problem matters more than what the agent is doing."""
    return mic if mic != "listening" else busy or "listening"


def top(widget):
    return int(user32.GetAncestor(widget.winfo_id(), 2) or 0)


class Panel:
    def __init__(self, ui_path):
        self.path, self.pos = ui_path, os.path.getsize(ui_path) if os.path.exists(ui_path) else 0
        self.lines, self.last, self.mic, self.busy = (), 0.0, "starting", ""
        self.other, self.focus_at = user32.GetForegroundWindow(), 0.0
        r = self.root = tk.Tk()
        self.s = max(1.0, r.winfo_fpixels("1i") / 96)
        r.overrideredirect(True); r.attributes("-topmost", True); r.attributes("-alpha", 0.95); r.configure(bg=BG)
        font = ("Microsoft YaHei UI", 11)
        self.badge = tk.Label(r, text="", font=font, fg="white", bg=DIM, padx=10, pady=6); self.badge.pack(side="left", padx=(8, 4), pady=6)
        self.entry = tk.Entry(r, font=font, bg="#1E293B", fg="white", insertbackground="white", relief="flat", width=30)
        self.entry.pack(side="left", padx=4, ipady=5, fill="x", expand=True); self.entry.bind("<Return>", self.submit)
        for text, cmd, colour in (("发送", self.submit, "#1D4ED8"), ("停", self.stop, "#B91C1C"), ("麦克风", self.toggle, "#334155"),
                                  ("✕", self.close, "#334155")):
            tk.Button(r, text=text, command=cmd, font=font, fg="white", bg=colour, relief="flat", padx=8).pack(side="left", padx=3)
        self.badge.bind("<Button-1>", lambda e: setattr(self, "grab", (e.x_root - r.winfo_x(), e.y_root - r.winfo_y())))
        self.badge.bind("<B1-Motion>", lambda e: r.geometry(f"+{e.x_root - self.grab[0]}+{e.y_root - self.grab[1]}"))
        r.update_idletasks()
        w, h = int(WIDTH * self.s), r.winfo_reqheight()
        r.geometry(f"{w}x{h}+{(r.winfo_screenwidth() - w) // 2}+{r.winfo_screenheight() - h - int(70 * self.s)}")
        t = self.talk = tk.Toplevel(r)
        t.overrideredirect(True); t.attributes("-topmost", True); t.attributes("-alpha", 0.93); t.configure(bg=BG)
        self.box = tk.Frame(t, bg=BG); self.box.pack(fill="both", expand=True, padx=14, pady=10)
        r.update()
        self.hwnd, talk = top(r), top(t)
        style = user32.GetWindowLongW(talk, -20)
        user32.SetWindowLongW(talk, -20, style | 0x80000 | 0x20 | 0x80 | 0x08000000)   # clicks go through; never takes focus
        for h_ in (self.hwnd, talk):   # keep our windows out of the pictures the model gets (Windows 10 2004+)
            user32.SetWindowDisplayAffinity(h_, 0x11)
        t.withdraw()
        with open(own_panel.FILE, "w") as f:
            f.write(f"{self.hwnd} {os.getpid()}")
        self.badge_now = None
        r.after(200, self.give_back)   # a new window takes the focus: return it
        self.tick()

    def send(self, text, source="typed"):
        vs.write({"t": time.time(), "text": text, "final": True, "source": source})

    def submit(self, _=None):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end"); self.show("you", text, True); self.send(text)
        self.give_back()

    def stop(self):
        self.send("stop"); self.give_back()

    def toggle(self):
        if os.path.exists(voice_sense.MIC_OFF):
            os.remove(voice_sense.MIC_OFF)
        else:
            open(voice_sense.MIC_OFF, "w").close()
        self.give_back()

    def give_back(self):
        """Hand the keyboard back to the window the person was in."""
        if self.other and user32.IsWindow(self.other):
            user32.SetForegroundWindow(self.other)

    def close(self):
        self.root.destroy()

    def show(self, who, text, final):
        self.lines, self.last = add(self.lines, who, text, final), time.monotonic()
        for c in self.box.winfo_children():
            c.destroy()
        if not self.lines:
            self.talk.withdraw(); return
        width = self.root.winfo_width()
        for who, text, final in self.lines:
            tk.Label(self.box, text=("你：" if who == "you" else "") + text, fg=(USER if final else DIM) if who == "you" else AGENT,
                     bg=BG, anchor="w", justify="left", wraplength=width - 32, font=("Microsoft YaHei UI", 11)).pack(fill="x", pady=2)
        self.talk.update_idletasks()
        h = self.box.winfo_reqheight() + 20
        x, y = self.root.winfo_x(), self.root.winfo_y() - h - 8
        self.talk.geometry(f"{width}x{h}+{x}+{y if y >= 0 else self.root.winfo_y() + self.root.winfo_height() + 8}")
        self.talk.deiconify()

    def handle(self, d):
        if d["kind"] == "heard":
            self.show("you", d["text"], d.get("final", True))
        elif d["kind"] == "say":
            self.show("agent", d["text"], True)
        elif d["text"] in ("mic off", "mic silent", "no mic", "listening"):
            self.mic = d["text"]
        else:
            self.busy = "" if d["text"] == "idle" else d["text"]

    def tick(self):
        fg = user32.GetForegroundWindow()
        if fg and protect.pid_of(fg) != os.getpid():
            self.other, self.focus_at = fg, time.monotonic()
        typing = bool(self.entry.get())
        if typing != os.path.exists(own_panel.TYPING):
            open(own_panel.TYPING, "w").close() if typing else os.remove(own_panel.TYPING)
        if self.busy and not typing and time.monotonic() - self.focus_at > 3:   # left focused without typing
            self.focus_at = time.monotonic(); self.give_back()
        if os.path.exists(self.path) and os.path.getsize(self.path) > self.pos:
            with open(self.path, encoding="utf-8") as f:
                f.seek(self.pos)
                while (line := f.readline()).endswith("\n"):   # a half-written line waits for the next tick
                    self.pos = f.tell()
                    try:
                        self.handle(json.loads(line))
                    except (ValueError, KeyError) as e:
                        print("bad ui line:", e, flush=True)
        if (now := status(self.mic, self.busy)) != self.badge_now:
            self.badge_now = now
            text, colour = STATES.get(now, (now, DIM)); self.badge.configure(text=text, bg=colour)
        if self.lines and not self.busy and time.monotonic() - self.last > HIDE_AFTER_S:
            self.lines = (); self.talk.withdraw()
        self.root.after(80, self.tick)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # physical pixels, like the screenshots
    import ui_feed
    Panel(ui_feed.PATH).root.mainloop()


if __name__ == "__main__":
    main()
