"""Streaming hands: Holo keeps one running conversation and only ever appends to it.

llama-server reuses the cached prefix (cache_prompt), so each step costs only the new frame's image tokens plus
the short action it writes. The old harness (holo_step.trim_images) rewrote earlier messages every step, which
throws the cache away and recomputes the whole history: that was most of its ~4 s per step.

Each action goes through executor.run, so every guard of the main agent applies (protected apps, allowed apps,
the takeover check, shop and read-only brakes, the last check before input).

  python holo_stream.py --allow notepad.exe --goal "Open Notepad and type hello"     # one sub-goal
"""
import argparse
import base64
import io
import json
import re
import threading
import time

import requests

import executor as ex
import holo_step as hs
import input_guard as ig
from senses import ScreenWatcher, frame_of

URL = hs.URL
PIXELS = 1280 * 560   # image area sent to Holo (about 700 image tokens), whatever the window's shape
BUDGET = 11000        # tokens in one conversation before it restarts (llama-server runs with -c 16384)
INTRO = ("You are the hands of a desktop agent on Windows 11. You get one sub-goal at a time from a planner. "
         "Each turn you see the window in front and the result of your last action; return exactly one next action. "
         "Check the screen to confirm each step worked. When the sub-goal is done, call answer with what you see that "
         "proves it (copy any value exactly as shown). If it cannot be done, call answer starting with FAILED and say why. "
         "To start an app, use open_app.")


OPEN_APP = {"type": "object", "description": "Start an app by its name, e.g. Notepad, Excel, Calculator", "properties": {
    "tool_name": {"const": "open_app"}, "name": {"type": "string"}}, "required": ["tool_name", "name"]}
FIND = {"type": "object", "description": "Search the whole page or document in the window for words and get the passages "
        "around them, also the parts scrolled out of view. Use it to find a fact instead of scrolling.", "properties": {
    "tool_name": {"const": "find_text"}, "query": {"type": "string"}}, "required": ["tool_name", "query"]}
SCHEMA = {"type": "object", "properties": {"tool_call": {"oneOf": hs.TOOLS + [OPEN_APP, FIND]}}, "required": ["tool_call"]}


class NoOCR:
    def match(self, label):
        return None   # Holo points itself; no OCR snapping in this experiment


def _img(im):
    s = min(1.0, (PIXELS / (im.width * im.height)) ** 0.5)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()}}


class StreamHolo:
    def __init__(self, goal):
        self.goal = goal
        self.system = INTRO + "\n\n<output_format>\n```json\n" + json.dumps(SCHEMA) + "\n```\n</output_format>"
        self.done_lines = []
        self.reset()

    def reset(self):
        """A new conversation: the goal and a text summary of what was done so far (never an edit of the old one)."""
        head = f"Sub-goal: {self.goal}"
        if self.done_lines:
            head += "\nAlready done:\n" + "\n".join(self.done_lines[-12:])
        self.msgs = [{"role": "system", "content": self.system}, {"role": "user", "content": head}]
        self.used = 0

    def step(self, image, feedback):
        if self.used >= BUDGET:
            self.reset()
        parts = [{"type": "text", "text": feedback}]
        if image is not None:
            parts.insert(0, _img(image))
        self.msgs.append({"role": "user", "content": parts})
        body = {"messages": self.msgs, "temperature": 0.0, "max_tokens": 200, "cache_prompt": True,
                "response_format": {"type": "json_schema", "json_schema": {"name": "step", "schema": SCHEMA}},
                "chat_template_kwargs": {"enable_thinking": False}}
        t0 = time.perf_counter()
        r = requests.post(URL, json=body, timeout=60); r.raise_for_status()
        d = r.json(); wall = time.perf_counter() - t0
        content = d["choices"][0]["message"]["content"]
        self.msgs.append({"role": "assistant", "content": content})
        t = d.get("timings", {})
        self.used = d.get("usage", {}).get("total_tokens") or (self.used + (t.get("prompt_n") or 0) + (t.get("predicted_n") or 0))
        timing = {"wall_s": round(wall, 2), "prompt_n": t.get("prompt_n"), "cached_n": t.get("cache_n"),
                  "prompt_ms": round(t.get("prompt_ms", 0)), "gen_n": t.get("predicted_n"), "gen_ms": round(t.get("predicted_ms", 0))}
        return json.loads(content)["tool_call"], timing


def to_act(tc):
    """Holo's tool call -> one action for executor.run."""
    n = tc["tool_name"]
    if n in ("click", "double_click"):
        return {"tool": "click", "point": [tc["y"], tc["x"]], "target": tc.get("element", ""), "label": "",
                "clicks": 2 if n == "double_click" else 1}
    if n == "write":
        return {"tool": "type", "text": tc["content"] + ("\n" if tc.get("press_enter") else "")}
    if n == "key":
        return {"tool": "key", "keys": tc["keys"]}
    if n == "scroll":
        return {"tool": "scroll", "direction": tc["direction"], "amount": 5}
    if n == "find_text":
        return {"tool": "find_text", "query": tc["query"]}
    if n == "open_app":
        return {"tool": "open_app", "name": tc["name"]}
    if n == "wait":
        return {"tool": "wait"}
    return {"tool": "done", "summary": tc.get("content", "")}


def make_ctx(watcher, allow, shop=False, readonly=False):
    return {"watcher": watcher, "ocr": NoOCR(), "allow": re.compile(allow, re.I), "shop": shop, "readonly": readonly,
            "expect_tick": [hs.last_input_tick()], "interrupt": threading.Event(), "holo": None, "reviewed": True,
            "elements": {}, "elements_hwnd": 0, "phys_base": [ig.physical_count()], "frame": None}


def run_goal(goal, ctx, max_steps=15, log=print):
    """Execute one sub-goal. Returns (answer or None, steps, timings)."""
    holo = StreamHolo(goal)
    feedback, timings, recent = "This is the screen now.", [], []
    for i in range(max_steps):
        ctx["watcher"].wait_calm(max_s=2.0)
        full, _ = ctx["watcher"].latest()
        fg = ex.ctypes.windll.user32.GetForegroundWindow()
        crop, frame = (None, None) if ex.protect.is_protected(fg) else frame_of(full)
        if crop is None:   # a protected window is in front: Holo gets no picture of it
            feedback += " (No image: the window in front is a protected app you may not see or touch. Start the app you need with open_app.)"
        ctx["frame"] = frame
        tc, t = holo.step(crop, feedback)
        timings.append(t)
        act = to_act(tc)
        if act["tool"] == "done":
            log(f"  [{i+1}] answer: {act['summary'][:160]}  ({t['wall_s']} s, prompt {t['prompt_n']} tok)")
            return act["summary"], i + 1, timings
        if crop is None and act["tool"] == "click":
            feedback = "Result of your last action: NOT RUN: you cannot click without an image. Use open_app."
            continue
        try:
            result, _ = ex.run(act, ctx, i)
        except (ex.Brake, ex.Paused) as e:
            log(f"  [{i+1}] STOP {type(e).__name__}: {e}")
            return None, i + 1, timings
        line = f"{json.dumps(act, ensure_ascii=False)} -> {result[:120]}"
        holo.done_lines.append(line)
        sig = json.dumps(act, sort_keys=True)
        recent.append((sig, "screen changed: NO" in result or result.startswith("NOT RUN")))
        if sum(1 for s, _ in recent[-4:] if s == sig) >= 3 or (len(recent) >= 2 and all(x for _, x in recent[-2:])):
            log(f"  [{i+1}] {line[:200]}")
            log(f"  STUCK: the same action again, or nothing changed twice; handing back to the planner")
            return "STUCK: " + line[:200], i + 1, timings
        log(f"  [{i+1}] {line[:200]}  ({t['wall_s']} s, prompt {t['prompt_n']} tok, out {t['gen_n']} tok)")
        feedback = f"Result of your last action: {result[:1500] if act['tool'] == 'find_text' else result[:200]}"
    return None, max_steps, timings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", required=True)
    ap.add_argument("--allow", required=True)
    ap.add_argument("--max", type=int, default=15)
    a = ap.parse_args()
    ig.start()
    w = ScreenWatcher(); w.start(); time.sleep(0.5)
    ans, n, ts = run_goal(a.goal, make_ctx(w, a.allow), a.max)
    print(json.dumps({"answer": ans, "steps": n, "mean_wall_s": round(sum(t["wall_s"] for t in ts) / len(ts), 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
