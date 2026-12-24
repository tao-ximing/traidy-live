"""The always-on parts of the streaming agent: eyes on the screen, ears on the inbox, and OCR done ahead of time.

ScreenWatcher  grabs the screen continuously; others ask it for the latest frame or wait until the screen is calm.
Inbox          tails runtime/voice_inbox.jsonl (spoken or typed sentences) and hands each new sentence to a callback.
OcrCache       OCRs the window in front while the brain thinks, so a click can be placed without waiting for OCR.
"""
import base64
import io
import json
import os
import threading
import time

import requests
from PIL import ImageChops

import brain_step as b
import holo_step as h


def changed_pixels(a, c):
    """Pixels that changed clearly between two grayscale frames of the same size."""
    return ImageChops.difference(a, c).point(lambda v: 255 if v > 40 else 0).histogram()[255]


class ScreenWatcher(threading.Thread):
    """Grabs the screen every `period` seconds. A frame counts as calm when it differs from the one before
    in fewer than `small_px` pixels (a blinking caret or a clock changes far fewer, a page load far more)."""

    def __init__(self, period=0.12, small_px=250):
        super().__init__(daemon=True)
        self.period, self.small_px = period, small_px
        self.lock = threading.Lock()
        self.frames = 0          # frames grabbed so far
        self.calm = 0            # calm frames in a row
        self.moves = 0           # frames that moved
        self.full = self.small = None
        self.fps = 0.0
        self.running = True

    def run(self):
        prev = None; n = 0; t0 = time.time()
        while self.running:
            try:
                full, small = h.grab()
            except OSError:      # the desktop can be briefly unavailable (secure desktop, lock screen)
                time.sleep(0.5); continue
            g = small.convert("L")
            moved = changed_pixels(prev, g) if prev is not None else 0
            with self.lock:
                self.full, self.small = full, small
                self.frames += 1
                if moved >= self.small_px:
                    self.moves += 1; self.calm = 0
                else:
                    self.calm += 1
            prev = g; n += 1
            if time.time() - t0 >= 2.0:
                self.fps = round(n / (time.time() - t0), 1); n = 0; t0 = time.time()
            time.sleep(self.period)

    def latest(self):
        with self.lock:
            return self.full, self.small

    def settled_since(self):
        """A callable that turns True once the screen has moved after this call and then held still for two frames
        (a page that loaded or a dialog that opened). It stays False while nothing changes."""
        with self.lock:
            moves0 = self.moves

        def settled():
            with self.lock:
                return self.moves > moves0 and self.calm >= 2
        return settled

    def wait_calm(self, min_s=0.3, max_s=2.0, cancel=None):
        """Return the seconds waited until two calm frames in a row were grabbed after this call."""
        t0 = time.time()
        with self.lock:
            start = self.frames
        while time.time() - t0 < max_s:
            if cancel is not None and cancel.is_set():
                break
            with self.lock:
                fresh = self.frames - start
                calm = self.calm
            if fresh >= 2 and calm >= 2 and time.time() - t0 >= min_s:
                break
            time.sleep(0.03)
        return round(time.time() - t0, 2)


class Inbox(threading.Thread):
    """Calls on_text(text, source, final, utt) for every line appended to the inbox after start.
    final is False for the words so far of a sentence still being spoken (voice_stream.py)."""

    def __init__(self, path, on_text):
        super().__init__(daemon=True)
        self.path, self.on_text = path, on_text
        self.pos = os.path.getsize(path) if os.path.exists(path) else 0
        self.running = True

    def run(self):
        while self.running:
            if os.path.exists(self.path):
                size = os.path.getsize(self.path)
                if size < self.pos:   # the file was replaced
                    self.pos = 0
                if size > self.pos:
                    with open(self.path, encoding="utf-8") as f:
                        f.seek(self.pos); data = f.read(); self.pos = f.tell()
                    for line in data.splitlines():
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        if d.get("text", "").strip():
                            self.on_text(d["text"].strip(), d.get("source", "voice"), d.get("final", True), d.get("utt"))
            time.sleep(0.08)


class OcrCache:
    """OCR of the window in front, computed in the background. Results are tied to the window rectangle
    and the watcher's move counter, so a stale result is never used to place a click."""

    def __init__(self, watcher):
        self.watcher = watcher
        self.lock = threading.Lock()
        self.key = None
        self.result = None     # (origin_x, origin_y, lines) in full-resolution pixels
        self.thread = None

    def _key(self):
        hw = h.user32.GetForegroundWindow()
        r = h.wintypes.RECT(); h.user32.GetWindowRect(hw, h.ctypes.byref(r))
        with self.watcher.lock:
            moves = self.watcher.moves
        return (hw, r.left, r.top, r.right, r.bottom, moves)

    def prefetch(self):
        if b.blocked_fg():
            return
        key = self._key()
        with self.lock:
            if self.key == key and (self.result is not None or (self.thread and self.thread.is_alive())):
                return
            self.key, self.result = key, None
        full, _ = self.watcher.latest()

        def work():
            crop, (x0, y0) = b.fg_crop(full)
            if crop is None:
                return
            try:
                rr = requests.post(b.OCR, data=base64.b64decode(b.b64png(crop)), timeout=30); rr.raise_for_status()
            except requests.RequestException:
                return
            with self.lock:
                if self.key == key:
                    self.result = (x0, y0, rr.json()["lines"])

        self.thread = threading.Thread(target=work, daemon=True); self.thread.start()

    def lines(self, wait_s=2.0):
        """Current OCR lines if they still match the screen; computes them if needed."""
        key = self._key()
        with self.lock:
            fresh = self.key == key
        if not fresh:
            self.prefetch()
        t = self.thread
        if t is not None:
            t.join(wait_s)
        with self.lock:
            return self.result if self.key == key else None

    def match(self, label):
        """Pixel of the one OCR line whose text equals label; None when absent or ambiguous."""
        label = label or ""
        if not label.strip():
            return None
        res = self.lines() or self.ocr_now(self.watcher.latest()[0])
        if not res:
            return None
        x0, y0, lines = res
        hits = [l for l in lines if b.norm(l["text"]) == b.norm(label)]
        if len(hits) != 1:
            return None
        bx = hits[0]["box"]
        return x0 + (bx[0] + bx[2]) // 2, y0 + (bx[1] + bx[3]) // 2

    def ocr_now(self, full):
        """OCR of the window in front in this exact frame, no cache (the page may still be moving)."""
        crop, (x0, y0) = b.fg_crop(full)
        if crop is None:
            return None
        rr = requests.post(b.OCR, data=base64.b64decode(b.b64png(crop)), timeout=30); rr.raise_for_status()
        return x0, y0, rr.json()["lines"]

    def read_text(self, max_blocks=90):
        full, _ = self.watcher.latest()
        res = self.lines(wait_s=2.0) or self.ocr_now(full)
        if not res:
            return "(no readable window in front)"
        x0, y0, lines = res
        blocks = b.group_blocks(lines)
        out = []
        for bl in sorted(blocks, key=lambda q: (round(q["box"][1] / 20), q["box"][0]))[:max_blocks]:
            bx = bl["box"]
            cx = round((x0 + (bx[0] + bx[2]) / 2) / full.width * 1000); cy = round((y0 + (bx[1] + bx[3]) / 2) / full.height * 1000)
            out.append(f"({cx},{cy}) " + " / ".join(f'"{t}"' for t in bl["lines"]))
        return (f"{len(blocks)} text blocks in the window, top to bottom; lines of one block are joined by ' / ' "
                "(a block is one card, menu, paragraph or label group). To click a line, use that one line's exact text as label.\n"
                + "\n".join(out))


WATCH_SYSTEM = ("You watch a live Windows screen, one frame at a time. For each new frame, compare it with the previous one and "
                "reply in exactly this form: STATE; what changed in at most 12 words. Example: dialog; a save prompt appeared over Notepad. "
                "state is one of: loading (page or app still loading, spinner, blank area filling in), "
                "dialog (a dialog, pop-up, banner or menu is open over the content), ready (nothing pending). "
                "If nothing meaningful changed, write the state and: no change. Example: ready; no change.")


class HoloWatcher(threading.Thread):
    """Local streaming eyes: whenever the screen moved, Holo looks at the newest frame inside one running
    conversation (llama-server reuses the cached prefix, so each frame costs only its own image tokens)
    and reports a one-line event. The conversation restarts every `window` frames to bound the context."""

    def __init__(self, watcher, width=960, window=12, min_gap=0.25):
        super().__init__(daemon=True)
        self.watcher, self.width, self.window, self.min_gap = watcher, width, window, min_gap
        self.lock = threading.Lock()
        self.events = []         # (time, state, text)
        self.state = "ready"
        self.frames_seen = 0; self.fps = 0.0; self.last_ms = 0
        self.running = True

    def _image(self, im):
        im = im.resize((self.width, round(im.height * self.width / im.width)))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
        return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}

    def run(self):
        msgs = [{"role": "system", "content": WATCH_SYSTEM}]
        seen_moves = -1; last_t = 0.0; n = 0; t0 = time.time(); last_move_t = 0.0; final_done = True
        while self.running:
            now = time.time()
            with self.watcher.lock:
                moves = self.watcher.moves
            if now - last_t < self.min_gap or b.blocked_fg():
                time.sleep(0.05); continue
            if moves != seen_moves:                              # the screen is moving: look now
                seen_moves, last_move_t, final_done = moves, now, False
            elif not final_done and now - last_move_t >= 0.6:  # one more look once it has stopped
                final_done = True
            elif self.state != "ready" and now - last_t >= 1.0: # something pending: keep checking
                pass
            else:
                time.sleep(0.05); continue
            full, _ = self.watcher.latest()
            if full is None:
                time.sleep(0.1); continue
            if len(msgs) > 1 + 2 * self.window:
                msgs = msgs[:1]
            msgs.append({"role": "user", "content": [self._image(full), {"type": "text", "text": "New frame."}]})
            t = time.perf_counter()
            try:
                r = requests.post(b.HOLO, json={"messages": msgs, "temperature": 0, "max_tokens": 24, "cache_prompt": True,
                                                "chat_template_kwargs": {"enable_thinking": False}}, timeout=10)
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"].strip().splitlines()[0][:120]
            except (requests.RequestException, KeyError, IndexError, ValueError):
                msgs.pop(); time.sleep(0.5); continue
            msgs.append({"role": "assistant", "content": text})
            head = text.split(";")[0].lower()
            state = next((w for w in ("loading", "dialog", "ready") if w in head), "ready")
            with self.lock:
                self.last_ms = round((time.perf_counter() - t) * 1000)
                self.state = state; self.frames_seen += 1
                if "no change" not in text.lower():
                    self.events.append((time.time(), state, text))
                    self.events = self.events[-40:]
            last_t = time.time(); n += 1
            if time.time() - t0 >= 3.0:
                self.fps = round(n / (time.time() - t0), 1); n = 0; t0 = time.time()

    def since(self, t):
        with self.lock:
            return [e for e in self.events if e[0] >= t]

    def wait_ready(self, max_s=3.0, cancel=None):
        """Wait while Holo still sees loading; returns seconds waited."""
        t0 = time.time()
        while time.time() - t0 < max_s:
            if cancel is not None and cancel.is_set():
                break
            with self.lock:
                if self.state != "loading":
                    break
            time.sleep(0.05)
        return round(time.time() - t0, 2)


def frame_of(full):
    """Where the window image sent to the brain sits on the screen: the window handle and rectangle,
    and the crop (x, y, width, height) in full-resolution pixels. Points are mapped back through this."""
    hw = h.user32.GetForegroundWindow(); r = h.wintypes.RECT(); h.user32.GetWindowRect(hw, h.ctypes.byref(r))
    crop, (x0, y0) = b.fg_crop(full)
    if crop is None:
        return None, None
    return crop, {"hwnd": hw, "win": (r.left, r.top, r.right, r.bottom), "crop": (x0, y0, crop.width, crop.height)}
