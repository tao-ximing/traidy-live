"""The lean shell on the real computer, driven by voice.

  python live_desktop.py [LABEL] [--lang auto|zh|en] [--edge 1600] [--aloud] [--keep] [--no-card] [--dry]

Starts the local Qwen4, the ears and the bar; ends when the bar is closed or runtime/live_desktop/LABEL/STOP
appears, and stops only what it started. Answers are text in the bar; --aloud also speaks them. --keep: saves
what the microphone heard, one wav file a sentence, next to the log.
--no-card: the recognizer takes no graphics memory (1.5 GB) but hears more slowly. --dry: looks and decides, touches nothing.
Everything stays on this computer. What was heard and done: runtime/live_desktop/LABEL/events.jsonl."""

import argparse
import asyncio
import ctypes
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGENT, SKY = HERE.parent / "desk-agent", HERE.parent / "miniskydive"
CONTEXT = 65536
SILENT_S = 6.0     # no answer for so long is said, not hidden
HANDS_OFF_S = 0.7  # the person has the mouse or the keyboard: wait until they have let go for so long
PRESS_S = 0.04     # games miss a click that is down and up at once


class Desktop:
    """The real screen, mouse and keyboard as the shell's world."""

    def __init__(self, edge, bar_pid, dry=False):
        import desk_facts
        import own_panel
        import protect
        from miniskydive_voice import judge
        from person_watch import PersonWatch
        from skydive_agent.actions import windows_executor as we
        from skydive_agent.types import ActionCommand
        self.facts, self.top_windows, self.elements_of, self.hit = desk_facts, protect.top_windows, desk_facts.Elements(), ""
        self.started = False  # the last action really started something
        self.protected = protect.is_protected
        self.we, self.command, self.judge, self.panel = we, ActionCommand, judge, own_panel
        self.edge, self.bar_pid, self.dry = edge, bar_pid, dry
        self.hands = we.WindowsExecutor(app_open_wait_ms=0, coord_space="normalized")
        self.size = we.get_windows_primary_bounds()[2:]
        self.watch, self.person_at, self.grab = PersonWatch().start(), 0.0, threading.local()

    def person(self) -> None:
        """Called often: notes when a person last used the mouse or the keyboard."""
        if self.watch.back():
            self.watch.person = self.watch.moves = 0
            self.person_at = time.monotonic()

    def where(self) -> str:
        title = ctypes.create_unicode_buffer(300)
        ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), title, 300)
        focus = self.element(None, 0.1)
        return f"Window in front: {title.value or 'none'}. Keyboard focus: {self.facts.called(focus)}"

    def element(self, point, wait=0.2) -> dict:
        return self.elements_of.ask(point, wait)

    def windows(self) -> dict:
        """The windows open_app may bring forward: {handle: (process, title)}."""
        return {h: w for h, w in self.top_windows().items() if not self.protected(h)}

    def forward(self, name):
        """The app is open already: its window comes to the front. False: it is not open."""
        found, open_now = self.we.WINDOWS_APP_ALIASES.get(name.strip().lower(), ""), self.windows()
        hits = self.facts.matching(name, open_now, found)
        if not hits:
            return False
        if len(hits) > 1:
            titles = "; ".join(f'"{open_now[h][1][:80]}"' for h in hits[:6])
            return f"Several of its windows are open: {titles}. open_app with one of these titles brings that one to the front"
        return None if self.facts.to_front(hits[0]) else "Its window is open, but Windows did not let it come to the front"

    def shot(self, edge=None):
        import mss
        from PIL import Image
        if not hasattr(self.grab, "mss"):
            self.grab.mss = mss.mss()
        raw = self.grab.mss.grab(dict(left=0, top=0, width=self.size[0], height=self.size[1]))
        im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        im.thumbnail((edge or self.edge,) * 2, Image.Resampling.BILINEAR)
        return im

    def with_pointer(self, im):
        from live_check import with_pointer
        p = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        inside = 0 <= p.x < self.size[0] and 0 <= p.y < self.size[1]
        return with_pointer(im, (p.x * 1000 / self.size[0], p.y * 1000 / self.size[1]) if inside else None)

    def pixels(self, at):
        return self.we.map_windows_coords(*at, frame=None, primary_bounds=(0, 0, *self.size), coord_space="normalized")

    def do(self, a):
        self.hit, self.started = "", False
        until = time.monotonic() + 6
        waited = False
        while time.monotonic() - self.person_at < HANDS_OFF_S:
            waited = True
            if time.monotonic() > until:
                break
            time.sleep(0.05)
        if waited:
            return "The user was using the mouse or the keyboard just now; look at the newest screen first"
        if self.dry:
            return None
        if a.kind == "open_app":
            opened = self.forward(a.text)
            return self.start(a.text) if opened is False else opened
        if a.kind == "open_url":
            self.started = True
            return self.send(a.kind, text=a.text)
        with self.panel.out_of_the_way():
            if why := self.judge([self.pixels(p) for p in (a.at, a.end) if p], self.bar_pid):
                return why
            if a.at and a.kind != "scroll":
                self.hit = self.facts.called(self.element(self.pixels(a.at)))
            x, y = a.at or (0, 0)
            if a.kind == "left_click":
                error = self.send("mouse_down", x=x, y=y)
                time.sleep(PRESS_S)
                return self.send("mouse_up", x=x, y=y) or error
            if a.kind in ("double_click", "right_click"):
                return self.send(a.kind, x=x, y=y)
            if a.kind == "left_click_drag":
                return self.send("drag", x1=x, y1=y, x2=a.end[0], y2=a.end[1])
            if a.kind == "scroll":
                return self.send("scroll", x=x, y=y, dy=a.notches)
            if a.kind == "type":
                return self.send("type", text=a.text)
            return self.send("hotkey" if len(a.keys) > 1 else "press", keys=list(a.keys))

    def start(self, name):
        self.started = True
        return self.send("open_app", text=self.facts.OFFICE.sub("", name.strip()))

    def send(self, verb, **args):
        result = asyncio.run(self.hands.execute(self.command(verb, args, verb), None))
        return None if result.ok else result.error


class Mouth:
    def __init__(self, log):
        self.said, self.quiet_at = "", 0.0
        self.proc = subprocess.Popen([sys_py(), "-X", "utf8", str(HERE / "live_mouth.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=log, text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            m = json.loads(line)
            if "speaking" in m:
                self.quiet_at = float("inf")
            elif "quiet" in m:
                self.quiet_at = time.monotonic()

    def speak(self, text):
        if text:
            self.said = text
        try:
            self.proc.stdin.write(json.dumps({"say": text} if text else {"cut": True}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            pass  # without a voice the bar still shows the text

    def echoes(self, text):
        """The microphone hears our own voice when there is no headset."""
        from live_shell import plain
        return time.monotonic() - self.quiet_at < 1.0 and len(plain(text)) > 3 and plain(text) in plain(self.said)


def sys_py():
    return os.environ.get("DESK_AGENT_PY", "C:/Python313/python.exe")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label", nargs="?", default=time.strftime("%m%d-%H%M%S"))
    p.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    p.add_argument("--edge", type=int, default=1600)
    p.add_argument("--aloud", action="store_true")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--no-card", action="store_true")
    p.add_argument("--screens", choices=["asked", "always"], default="asked")
    p.add_argument("--dry", action="store_true")
    a = p.parse_args()
    out = HERE / "runtime" / "live_desktop" / a.label
    out.mkdir(parents=True, exist_ok=True)
    for old in ("STOP", "mic_off", "panel.hwnd", "typing", "ui.jsonl", "voice_inbox.jsonl"):
        (out / old).unlink(missing_ok=True)
    os.environ.update(BASALT_MAX_CONTEXT=str(CONTEXT), DESK_PERSONAL="1", DESK_AGENT_RUNTIME=str(out), PYTHONIOENCODING="utf-8")
    sys.path[:0] = [str(AGENT), str(SKY / "src")]
    import psutil
    import ui_feed
    from live_check import ears_on
    from live_client import Live
    from live_shell import SYSTEM, Shell
    from run import service

    with ExitStack() as stack, (out / "events.jsonl").open("a", encoding="utf-8") as events:
        def note(kind, **more):
            events.write(json.dumps({**more, "t": round(time.time(), 2), "kind": kind}, ensure_ascii=False) + "\n")
            events.flush()

        def child(name, *args):
            log = stack.enter_context((out / f"{name}.log").open("w", encoding="utf-8"))
            proc = subprocess.Popen([sys_py(), "-X", "utf8", *args], cwd=AGENT, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
            stack.callback(lambda: proc.poll() is None and proc.kill())
            return proc
        bar = child("panel", "talk_panel.py")
        world = Desktop(a.edge, bar.pid, a.dry)
        live = None
        ears = stack.enter_context(ears_on(out, mic=True, lang=a.lang, keep=out / "heard" if a.keep else None, card=not a.no_card))  # first: the engine then takes what is left of the card
        endpoint = stack.enter_context(service("q4", out, realtime=True))
        live = Live(endpoint, SYSTEM)
        stack.callback(live.close)
        mouth = None
        if a.aloud:
            mouth = Mouth(stack.enter_context((out / "mouth.log").open("w", encoding="utf-8")))
            stack.callback(mouth.proc.kill)
        shell = Shell(world, live, show=ui_feed.put, speak=mouth.speak if mouth else lambda _: None, note=note, screens=a.screens)
        ears.on_state = lambda text: ui_feed.put("state", text)
        ears.on_words = lambda text, final: None if mouth and mouth.echoes(text) else shell.hear(text, final)
        ui_feed.put("state", "listening")
        threads = shell.start()
        print("READY", flush=True)
        inbox, seen, warned = out / "voice_inbox.jsonl", 0, False
        hung = False
        try:
            while bar.poll() is None and not (out / "STOP").exists() and not shell.over.is_set():
                world.person()
                if ctypes.windll.user32.GetAsyncKeyState(0x1B) & 1 and not world.we.recent_synthetic_esc():
                    shell.stop()
                if inbox.exists() and inbox.stat().st_size > seen:  # typed into the bar, or its stop button
                    with inbox.open(encoding="utf-8") as f:
                        f.seek(seen)
                        while (line := f.readline()).endswith("\n"):
                            seen = f.tell()
                            shell.hear(json.loads(line)["text"], True)
                since = shell.asked_at
                stuck = since is not None and time.monotonic() - since > SILENT_S
                if stuck and not warned:
                    free = psutil.virtual_memory().available / 2**30
                    ui_feed.put("say", f"模型没有回应，内存只剩 {free:.1f} GB" + ("，关掉一些程序试试" if free < 1.5 else ""))
                    note("silent", free_gb=round(free, 2))
                warned = stuck
                if shell.acting and time.monotonic() - shell.acting > SILENT_S + 4 and not hung:
                    hung = True
                    note("hung")
                    with (out / "hung.txt").open("w") as f:
                        faulthandler.dump_traceback(f, all_threads=True)
                if ears.proc.poll() is not None:
                    ui_feed.put("state", "no mic")
                time.sleep(0.03)
            print("ended:", shell.failed or "closed", flush=True)
            if shell.failed:
                ui_feed.put("say", "出错停了：" + shell.failed[0][:200])
                time.sleep(8)
        finally:
            shell.end(threads)


if __name__ == "__main__":
    main()
