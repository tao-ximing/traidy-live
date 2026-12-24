"""Streaming desktop agent: looking, listening, thinking and acting run at the same time.

  python stream_agent.py --allow "notepad.exe" [--task "..."] [--shop] [--max 60] [--idle-exit 30]

Sentences arrive through runtime/voice_inbox.jsonl (voice_listen.py for the microphone, tell.py for typing).
A finished sentence joins the task: the task is every instruction so far, numbered. It does not drop the brain
call already running (with instructions a second apart, nothing would ever get planned); that call's batch
still runs, except done and what cannot be undone, which wait for a re-plan with the new words.
"stop" / "停" stops at once (drops the call and the batch) and waits. Partial words of a sentence still being
spoken (voice_stream.py) start the work early on what they already make certain; see voice_turns.py. After done, a sentence within
--follow seconds continues the same task (notes kept); later ones start a new task.
"""
import argparse
import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

import brain_step as b
import brain_stream as bs
import executor as ex
import uia_elements as ue
import protect
import input_guard as ig
import apps
import holo_step as h
import own_panel
import talk
import ui_feed
import voice_turns as vt
from senses import HoloWatcher, Inbox, OcrCache, ScreenWatcher, frame_of

INBOX = os.path.join(b.RUNTIME, "voice_inbox.jsonl")
SESSION = os.path.join(b.RUNTIME, "stream_session.json")
LIVE = protect.PERSONAL   # the user is at the computer: replies go to the panel, sentences are sorted (talk.py)
CONTINUE = re.compile(r"^\W*(继续|接着|continue|go on|resume|carry on)", re.I)
STOP_MARK = object()   # queued where a stop was said
STOP_WORDS = re.compile(r"^\s*(stop|cancel|停|停下|别动)\b", re.I)
LI_PY = os.path.join(os.environ.get("LIVE_INTERPRETER", os.path.expanduser(r"~\work\live-interpreter")), ".venv", "Scripts", "python.exe")


def log(kind, text):
    print(f"{time.strftime('%H:%M:%S')} {kind:6} {text}", flush=True)


NUM = re.compile(r"\d+(?:[.,]\d+)*")


def ungrounded(summary, seen):
    """Numbers in the answer (3+ digits, or with a decimal point) that appear in nothing read during the task.
    Thousands separators and spaces are ignored on both sides. Catches values filled in from memory."""
    hay = re.sub(r"[,\s\u202f\u2009]", "", " ".join(seen))
    out = []
    for n in NUM.findall(summary or ""):
        key = n.replace(",", "")
        if (len(re.sub(r"\D", "", key)) >= 3 or "." in key) and key not in hay and n not in out:
            out.append(n)
    return out


class Agent:
    def __init__(self, args):
        self.args = args
        self.watcher = ScreenWatcher(); self.watcher.start()
        self.ocr = OcrCache(self.watcher)
        self.holo = None
        if args.watch:   # local streaming eyes
            self.holo = HoloWatcher(self.watcher, width=args.watch_width); self.holo.start()
        self.turn_t = time.time()
        self.msgs = queue.Queue()
        self.interrupt = threading.Event()
        self.stop_now = threading.Event()
        self.task = None; self.notes = ""; self.steps = []; self.turns = []
        self.done_at = 0.0; self.heard_at = None; self.review_rounds = 0; self.ref_seq = 0
        self.speaking = vt.Speaking(); self.task_utt = None   # the sentence still being spoken; the one the task came from
        self.new_words = threading.Event()   # any words arrived
        self.heard = threading.Event()       # a finished sentence arrived since this turn's plan started
        self.instructions = ()               # every finished instruction of this task, in order
        apps.prefetch()   # Get-StartApps takes about a second: read it before the first open_app
        self.ctx = {"watcher": self.watcher, "ocr": self.ocr, "allow": re.compile(args.allow, re.I),
                    "shop": args.shop, "readonly": args.readonly, "expect_tick": [h.last_input_tick()], "interrupt": self.interrupt, "holo": self.holo,
                    "reviewed": False, "elements_hwnd": 0, "phys_base": [0]}
        self.busy = threading.Event(); self.asking = False; self.quiet = False; self.unfinished = False
        self.lines, self.context = (), ()     # the conversation so far; the part shown to the brain in this task
        self.to_sort = queue.Queue()
        if LIVE:
            threading.Thread(target=self.sort_speech, daemon=True).start()
        ig.start()   # polls for a person taking control; never sits in the input path
        Inbox(INBOX, self.on_text).start()

    # ---------- ears ----------
    def on_text(self, text, source, final=True, utt=None):
        if LIVE:
            return self.hear_live(text, source, final)
        heard, now = vt.Heard(text, final, utt), time.perf_counter()
        self.speaking = self.speaking.hear(heard, now)
        if self.heard_at is None:
            self.heard_at = now
        if not final:   # queued, not an interrupt: a brain call on the earlier words finishes first (MiniSkydive queues too)
            log("HEARING", f"[{source}] {text}")
            self.msgs.put(heard); self.new_words.set(); return
        log("HEARD", f"[{source}] {text}")
        if STOP_WORDS.match(text):
            self.msgs.put(STOP_MARK)   # in order: words before it are dropped, words after it are kept
            self.stop_now.set(); self.interrupt.set()   # only stop drops the running call and the batch
        else:
            self.msgs.put(heard); self.heard.set()
        self.new_words.set()

    # ---------- live conversation ----------
    def hear_live(self, text, source, final):
        if not final:
            return
        log("HEARD", f"[{source}] {text}")
        if talk.is_stop(text):
            if self.busy.is_set():
                self.halt()
        elif self.busy.is_set() and not self.asking:
            self.to_sort.put(text)
        else:
            self.deliver(text)

    def deliver(self, text):
        if self.heard_at is None:
            self.heard_at = time.perf_counter()
        self.msgs.put(vt.Heard(text)); self.heard.set(); self.new_words.set()

    def halt(self):
        self.msgs.put(STOP_MARK); self.stop_now.set(); self.interrupt.set(); self.new_words.set()

    def sort_speech(self):
        """What a sentence said during a task means; the task keeps running meanwhile."""
        while True:
            text = self.to_sort.get(); t0 = time.perf_counter()
            try:
                got = talk.parse(bs.quick(self.talk_messages(text)))
            except Exception as e:   # unsorted words still reach the task
                log("ERROR", f"sorting: {type(e).__name__}: {e}"); got = talk.Sorted("steer")
            log("TALK", f"{text!r} -> {got.kind} {got.reply} ({time.perf_counter() - t0:.1f} s)")
            if got.kind == "ignore" or (got.kind == "stop" and not self.busy.is_set()):
                continue
            if got.kind == "answer":
                self.context = talk.add_line(self.context, "user", text); self.lines = talk.add_line(self.lines, "user", text)
                self.say(got.reply); self.context = talk.add_line(self.context, "you", got.reply)
            elif got.kind == "stop":
                self.halt()
            else:
                if got.kind == "new" and self.busy.is_set():
                    self.quiet = True; self.halt()
                self.deliver(text)

    def talk_messages(self, text):
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        image = None if protect.is_protected(hwnd) else frame_of(self.watcher.latest()[0])[0]
        msgs = bs.build_messages(self.task, self.notes, list(self.steps), "", image)
        front = "a window you cannot see (protected, or your own bar)" if image is None else "%s, title %r" % h.foreground()
        msgs[1]["content"][-1] = {"type": "text", "text": f"[window] in front: {front}\n" + talk.conversation(self.context) + talk.prompt(text)}
        return msgs

    def acted(self):
        """Something was done on the desktop in this task (a plain answer needs no review)."""
        skip = ex.OBSERVE | {"user_message", "done", "ask_user", "wait", "none", "batch"}
        return any(s["action"]["tool"] not in skip and not s["result"].startswith("NOT RUN") for s in self.steps)

    def still_speaking(self):
        return self.task_utt is not None or self.speaking.open(time.perf_counter())

    def say(self, text):
        if not text:
            return
        log("SAY", text)
        if LIVE:
            self.lines = talk.add_line(self.lines, "you", text); ui_feed.put("say", text)
        with open(os.path.join(b.RUNTIME, "say.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "text": text}, ensure_ascii=False) + "\n")
        if self.args.speak and os.path.exists(LI_PY):
            subprocess.Popen([LI_PY, os.path.join(b.HERE, "speak.py"), text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ---------- session ----------
    def save(self):
        tmp = SESSION + ".tmp"   # write then rename, so a reader never sees a half-written file
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"task": self.task, "notes": self.notes, "steps": self.steps, "turns": self.turns}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, SESSION)

    def add_step(self, act, result, **extra):
        if hasattr(self, "seen"):
            self.seen.append(f"{act.get('text', '')} {result}")   # readouts and what the agent typed (a computed cell)
        self.steps.append({"action": ex.public(act), "result": result, **extra}); self.save()

    def take_messages(self, until_stop=False):
        """Queued words into the task. until_stop: only those said before the stop (the ones after it stay queued:
        "Stop." then "Continue." a second later must not lose the "Continue.")."""
        got = []
        while not self.msgs.empty():
            m = self.msgs.get()
            if m is STOP_MARK:
                if until_stop:
                    break
                continue
            got.append(m)
        for m in got:
            heard = m if isinstance(m, vt.Heard) else vt.Heard(m)
            if heard.utt is not None and heard.utt == self.task_utt:   # more words of the sentence the task came from
                self.instructions = self.instructions[:-1] + (str(heard),)
                if heard.final:
                    self.task_utt = None
            else:
                self.steps = vt.merge_message(self.steps, heard); self.save()
                if heard.final:
                    self.instructions = self.instructions + (str(heard),)
            self.task = vt.instructions_text(self.instructions, self.task_utt is not None)
            if hasattr(self, "seen"):
                self.seen.append(str(heard))
        return got

    # ---------- eyes ----------
    def observe(self):
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        proc, title = h.foreground()
        self.ctx["elements"], self.ctx["elements_hwnd"] = {}, 0
        if protect.is_protected(hwnd):
            return (f"[window] {proc or 'an unidentified app'} is in front (protected: no image, no title). Use open_app to start an app.", None)
        obs = f"[window] foreground app {proc}, title '{title}' (exact)"
        if self.holo is not None:
            ev = self.holo.since(self.turn_t)[-6:]
            if ev:
                self.last_watch = " | ".join(f"-{time.time() - t:.1f}s {txt}" for t, _, txt in ev)
                obs += "\n[watch] what the screen did since your last turn (local vision, can be wrong): " + self.last_watch
        t_u = time.perf_counter()
        tmo = float(os.environ.get("UIA_TIMEOUT", "0.8"))   # big web pages can take seconds; skip them
        full, small = self.watcher.latest()
        crop, self.ctx["frame"] = frame_of(full)
        box = {}
        want_els = os.environ.get("DESK_ELEMENTS", "1") == "1" and self.ctx["frame"]
        th = threading.Thread(target=lambda: box.update(els=ue.elements(hwnd, timeout=tmo)), daemon=True)
        if want_els:
            th.start()   # the element list and the text runs are read at the same time
        uia = b.uia_obs(timeout=tmo)
        if want_els:
            th.join(tmo + 0.2)
        self.last_uia_s = round(time.perf_counter() - t_u, 2)
        if ctypes.windll.user32.GetForegroundWindow() != hwnd:   # the window changed while reading: drop the reads
            return (f"[window] the window in front changed while it was being read; look again", None)
        if uia:
            obs += f"\n[uia] {uia}"
        if want_els:
            els = box.get("els")
            if els:
                for e in els:   # refs never repeat within a run, so a ref from an older list cannot hit a new control
                    self.ref_seq += 1; e["ref"] = f"e{self.ref_seq}"
                self.ctx["elements"], self.ctx["elements_hwnd"] = {e["ref"]: e for e in els}, hwnd
                obs += ("\n[elements] controls in the window (UI Automation): ref, type, name, value, state, centre [y,x] on the image. "
                        "Act on them by ref.\n" + ue.describe(els, self.ctx["frame"]["crop"]))
        if os.environ.get("EYES") == "holo":   # local eyes: a text description instead of the image, so no points
            self.ctx["frame"] = None
            return obs + "\n[vision] " + b.describe(small), None
        return obs, crop

    # ---------- one turn ----------
    def effort(self):
        if all(s["action"]["tool"] == "user_message" for s in self.steps):
            return "strong"  # plan once at the start of a task
        last = self.steps[-3:]
        trouble = any("screen changed: NO" in s["result"] and s["action"]["tool"] not in ex.OBSERVE for s in last[-1:]) \
            or any(s["result"].startswith(("NOT RUN", "NOT DONE", "FAILED", "RESULT UNKNOWN")) or "STOPPED" in s["result"]
                   or "failed" in s["result"] for s in last[-1:])   # a review or a cut batch is not trouble
        sigs = [json.dumps(s["action"], sort_keys=True) for s in self.steps if s["action"]["tool"] not in ex.OBSERVE]
        repeated = len(sigs) >= 2 and sigs[-1] == sigs[-2]
        return "strong" if trouble or repeated else "fast"

    def wants_image(self):
        """The last step needs eyes: a NOT RUN/failed result, or the brain asked to look."""
        last = self.steps[-1] if self.steps else None
        return bool(last) and (last["action"]["tool"] == "look" or any(w in last["result"] for w in ("NOT RUN", "NOT DONE", "failed")))

    def think(self, obs, image):
        """Start the brain in a thread; return (actions or None if interrupted, thread, holder)."""
        got = queue.Queue(); holder = {}; abort = threading.Event()
        mode = self.effort()
        self.sent_image = image is not None
        if image is not None and os.environ.get("DESK_IMAGE", "always") == "auto" and mode != "strong" \
                and len(self.ctx.get("elements", {})) >= 8 and not self.wants_image():
            image, self.sent_image = None, False   # the element list is enough this turn
            obs += "\n[image] not attached this turn (the [elements] list stands in for it); call look or read_text if you need to see the screen"
        msgs = bs.build_messages(self.task, self.notes, self.steps, obs, image)
        model = bs.STRONG_MODEL if mode == "strong" else bs.FAST_MODEL

        def work():
            try:
                holder["reply"], holder["timing"] = bs.think(msgs, got.put, abort, self.args.effort, model)
            except Exception as e:
                holder["error"] = f"{type(e).__name__}: {e}"
                got.put(None)
        th = threading.Thread(target=work, daemon=True); th.start()
        while True:
            if self.interrupt.is_set():
                abort.set(); return None, th, holder
            try:
                return got.get(timeout=0.03), th, holder
            except queue.Empty:
                if not th.is_alive() and got.empty():
                    return None, th, holder

    def run_batch(self, actions):
        """Returns 'done', 'ask', 'brake' or 'next'."""
        problem = ex.validate_batch(actions)
        if problem:
            self.add_step({"tool": "batch", "actions": actions}, f"NOT RUN: {problem}; nothing was pressed"); return "next"
        sig = json.dumps([ex.public(a) for a in actions if a["tool"] not in ex.OBSERVE], sort_keys=True)
        progress = LIVE and (all(a["tool"] == "wait" for a in actions)      # waiting for a turn, or the same tile again
                             or bool(self.steps) and "screen changed: yes" in self.steps[-1]["result"])
        if sig != "[]" and self.batches.count(sig) >= 2 and not progress:
            self.add_step({"tool": "batch", "actions": actions}, "NOT RUN: you already sent this exact batch twice and it did "
                          "not get you further. Do something different (another source, another query, look at the screen).")
            self.batches.append(sig); return "next"
        self.batches.append(sig)
        for i, act in enumerate(actions):
            rest = actions[i + 1:]
            while LIVE and own_panel.being_typed_in() and not self.interrupt.wait(0.1):
                pass   # the user is typing to us; the bar gives the focus back when they press Enter
            if self.interrupt.is_set():
                self.add_step(act, "NOT RUN: the user said stop"); return "next"
            if vt.hold_for_new_words(self.heard.is_set(), act, ex.is_close(act, self.ctx)):
                self.add_step(act, vt.HELD_FOR_NEW_WORDS); log("HOLD", "new instruction arrived; re-plan first")
                return "next"
            if ex.looping(act, self.steps):
                self.say("同一步试了几次都没用，我先停了。要怎么做？" if LIVE else "I keep repeating the same action, so I stopped. What should I do?")
                self.add_step(act, "NOT RUN: repeated too often"); return "brake"
            checked = getattr(actions, "check", "") and all(a["tool"] in ex.OBSERVE for a in actions[:i])
            if checked and (act["tool"] == "done" or ex.is_close(act, self.ctx)):
                self.ctx["reviewed"] = True   # checked item by item in this reply, against the screen it acts on
                log("CHECK", actions.check[:300])
            if act["tool"] == "done" and self.still_speaking():
                self.add_step(act, vt.NOT_FINISHED); log("HOLD", "the user is still speaking")
                self.new_words.wait(vt.QUIET_S); return "next"
            if self.still_speaking() and vt.irreversible(act, ex.is_close(act, self.ctx)):
                self.add_step(act, vt.WAIT_FOR_SENTENCE); log("HOLD", "irreversible while the user is still speaking")
                self.new_words.wait(vt.QUIET_S); return "next"
            if act["tool"] == "done" and not self.told_ungrounded and (not LIVE or self.acted()):
                missing = ungrounded(act.get("summary", ""), self.seen)
                if missing:   # objective: these values were never on screen in this task
                    self.told_ungrounded = True
                    self.add_step(act, "HELD, not run: these values in your summary do not appear in anything read during this "
                                  f"task: {', '.join(missing[:8])}. Copy values exactly as the page or app shows them; look them "
                                  "up again. If a value is your own calculation from values you read, say so in the summary and send done again.")
                    log("HOLD", "ungrounded: " + ", ".join(missing[:8])); return "next"
            if act["tool"] == "done" and not self.told_open and not LIVE:   # live: the user wants what was opened left open
                left = [f"{p} '{t}'" for hw, (p, t) in protect.top_windows().items()
                        if hw not in self.start_windows and not protect.is_protected(hw)]
                if left:   # objective, from the window list: the brain decides whether the task wanted them closed
                    self.told_open = True
                    self.add_step(act, "HELD, not run: windows you opened during this task are still open: " + "; ".join(left)[:400]
                                  + ". If the task asked to close them, close them first; otherwise send done again.")
                    log("HOLD", "open windows: " + "; ".join(left)[:200]); return "next"
            if self.needs_review(act):
                self.ctx["reviewed"] = True; self.review_rounds += 1
                msg = ("HELD for review, not run: before closing or finishing, compare what is on screen and in [uia] "
                       "with every part of the task and the user's later instructions, item by item. If anything is wrong or missing, "
                       "fix it first. If all of it is right, send this action again.")
                if self.review_rounds >= 3:
                    msg += (f" This is review number {self.review_rounds}: your fixes are not converging. Do not start over again. "
                            "Either ask_user, or send done with an honest summary that says exactly what is still wrong.")
                self.add_step(act, msg); log("HOLD", f"review {self.review_rounds}: {json.dumps(ex.public(act), ensure_ascii=False)}")
                return "next"
            t0 = time.perf_counter()
            if self.heard_at is not None:
                self.turns.append({"reaction_s": round(t0 - self.heard_at, 2)}); self.heard_at = None
            try:
                result, extra = ex.run(act, self.ctx, len(self.steps))
            except ex.CloseHeld as e:
                self.ctx["reviewed"] = True; self.review_rounds += 1
                self.add_step(act, f"HELD for review, not run: {e}. Before closing, compare what is on screen with every part "
                                   "of the task, item by item; fix anything wrong first. If all of it is right, send this action again.")
                log("HOLD", f"review {self.review_rounds}: {json.dumps(ex.public(act), ensure_ascii=False)}")
                return "next"
            except ex.Unknown as e:
                log("BRAKE", f"result unknown: {e}"); self.add_step(act, f"BRAKE: result unknown ({e})"); return "brake"
            except ex.Brake as e:
                log("BRAKE", str(e)); self.add_step(act, f"BRAKE: {e}")
                if LIVE:
                    self.say(f"我停下了：{e}")
                return "brake"
            except ex.Paused as e:
                log("PAUSE", str(e)); self.add_step(act, f"PAUSED: {e}")
                if LIVE:
                    self.say("你在用电脑，我先停了。说“继续”我就接着做。")
                return "brake"
            except Exception as e:   # a harness bug must not kill the agent; stop this batch and tell the brain
                log("ERROR", f"{type(e).__name__}: {e}")
                if self.ctx.get("_input_sent"):
                    self.add_step(act, f"RESULT UNKNOWN: the harness failed after input started ({type(e).__name__}); "
                                       "look at the screen before doing anything, and do not simply repeat this action")
                else:
                    self.add_step(act, f"FAILED inside the harness before any input ({type(e).__name__}: {str(e)[:120]}); nothing was pressed")
                return "next"
            extra["exec_s"] = round(time.perf_counter() - t0, 2)
            log("ACT", f"{json.dumps(ex.public(act), ensure_ascii=False)[:160]} -> {result[:120]}")
            self.add_step(act, result, **{k: v for k, v in extra.items() if k != "window_changed"})
            if act["tool"] not in ex.OBSERVE and not ex.is_close(act, self.ctx) \
                    and act["tool"] not in ("done", "ask_user", "wait"):
                self.ctx["reviewed"] = False
            if act["tool"] == "done":
                return "done"
            if act["tool"] == "ask_user":
                return "ask"
            if act["tool"] in ex.ENDS_BATCH:
                return "next"
            if rest and result.startswith(("NOT RUN", "NOT DONE", "FAILED")):   # later steps relied on this one
                self.steps[-1]["result"] += f"; so these were NOT RUN: {json.dumps(rest, ensure_ascii=False)}"
                return "next"
            popped = self.holo is not None and any(st == "dialog" for _, st, _ in self.holo.since(time.time() - extra.get("exec_s", 0) - 0.2))
            if popped and rest:
                self.steps[-1]["result"] += f"; a dialog or pop-up appeared, so these were NOT RUN: {json.dumps(rest, ensure_ascii=False)}"
                return "next"
            if act.get("expect") and not extra.get("expect_ok") and not extra.get("expect_stale") and rest:
                self.steps[-1]["result"] += f"; so these were NOT RUN: {json.dumps(rest, ensure_ascii=False)}"
                return "next"
            if extra.get("window_changed") and rest and not extra.get("expect_ok"):
                self.steps[-1]["result"] += f"; the window in front changed, so these were NOT RUN: {json.dumps(rest, ensure_ascii=False)}"
                return "next"
        return "next"

    def needs_review(self, act):
        """A close or done gets one review turn (strong model) since the last change to the screen."""
        closing = act["tool"] == "done" or ex.is_close(act, self.ctx)
        return closing and not self.ctx["reviewed"] and (not LIVE or act["tool"] != "done" or self.acted())

    def repeat_count(self, act):
        if act["tool"] in ex.OBSERVE:
            return 0
        sig = json.dumps(ex.public(act), sort_keys=True)
        recent = self.steps[-(12 if act["tool"] == "scroll" else 8):]   # a loop, not normal reuse (enter, ctrl+l, ...)
        return sum(1 for s in recent if json.dumps(s["action"], sort_keys=True) == sig)

    def ask(self, question):
        """Returns False when the task must not go on (a live session without an answer: it may be about paying)."""
        self.asking = True
        try:
            answered = self._ask(question)
        finally:
            self.asking = False
        self.ctx["phys_base"][0] = ig.physical_count()   # what the person did while we waited is not a takeover
        return answered or not LIVE

    def _ask(self, question):
        self.say(question)
        try:
            answer = self.msgs.get(timeout=self.args.ask_timeout)
            while answer is STOP_MARK or (isinstance(answer, vt.Heard) and not answer.final):   # wait for the whole answer
                answer = self.msgs.get(timeout=vt.QUIET_S)
        except queue.Empty:
            self.steps[-1]["result"] = "no answer; continue with your best assumption and say it"; return False
        self.interrupt.clear()
        self.steps[-1]["result"] = f"the user answered: {answer}"; self.save()
        self.lines = talk.add_line(self.lines, "user", str(answer))
        return True

    def run_task(self):
        """True when the task was finished."""
        n_actions, empty_turns = 0, 0
        self.quiet = False
        self.ctx["phys_base"][0] = ig.physical_count()   # touches before the task started do not count
        self.start_windows = set(protect.top_windows()); self.told_open = False
        self.seen = [self.task or ""]; self.told_ungrounded = False
        self.batches = []
        while n_actions < self.args.max:
            if self.stop_now.is_set():
                self.stop_now.clear(); self.interrupt.clear(); self.take_messages(until_stop=True)
                if not (LIVE and self.quiet):   # quiet: a new request replaced this one
                    self.say("停了。" if LIVE else "Stopped.")
                self.add_step({"tool": "user_message", "text": "stop"}, "STOPPED by the user"); return
            self.interrupt.clear(); self.new_words.clear(); self.heard.clear()
            got = self.take_messages()
            if got:   # the person's keys that typed a message are expected
                self.ctx["phys_base"][0] = ig.physical_count()
            elif self.still_speaking() and self.steps and self.steps[-1]["action"]["tool"] == "wait":
                self.new_words.wait(1.5); continue   # no new words since the brain chose to wait: do not re-plan
            t_turn = time.perf_counter()
            self.last_uia_s, self.last_watch = 0.0, ""
            settle = self.watcher.wait_calm(min_s=0.0, max_s=2.0, cancel=self.interrupt)
            if self.holo is not None:
                settle += self.holo.wait_ready(max_s=3.0, cancel=self.interrupt)
            obs, image = self.observe(); t_obs = time.perf_counter() - t_turn - settle; self.turn_t = time.time()
            if LIVE:
                obs = talk.conversation(self.context) + obs
            self.seen.append(obs)
            self.ocr.prefetch()
            if not ig.healthy():   # fallback only: the hook count is never re-baselined between turns
                self.ctx["expect_tick"][0] = h.last_input_tick()
            actions, th, holder = self.think(obs, image)
            if actions is None:
                if "error" in holder:
                    log("ERROR", holder["error"]); self.say("大脑这次没响应，我停了，再说一遍试试。" if LIVE else "My brain call failed, so I stopped."); return
                continue   # interrupted: re-plan with the new words
            t_act = time.perf_counter()
            if not actions:
                empty_turns += 1
                self.add_step({"tool": "none"}, 'NOT RUN: your reply had no actions. Send at least one action (done or ask_user when finished or stuck).')
                if empty_turns >= 3:
                    self.say("我没想出下一步，先停了。" if LIVE else "I could not decide on an action, so I stopped."); log("BRAKE", "three replies without actions"); return
                outcome = "next"
            else:
                empty_turns = 0
                outcome = self.run_batch(actions)
            n_actions += len(actions)
            th.join(30)
            reply = holder.get("reply") or {}
            if isinstance(reply.get("notes"), str) and reply["notes"].strip():
                self.notes = reply["notes"].strip()[:2500]
            question = next((a.get("question", "") for a in actions if a["tool"] == "ask_user"), "") if actions else ""
            failed = self.steps and self.steps[-1]["result"].startswith(("NOT RUN", "NOT DONE", "FAILED", "HELD", "PAUSED", "BRAKE", "RESULT UNKNOWN"))
            if LIVE and actions and failed:
                log("UNSAID", reply.get("say", ""))   # written before the action ran, and the action did not work
            elif not (LIVE and outcome == "ask" and question):   # one question, not the same thing twice
                self.say(reply.get("say", ""))
            self.turns.append({"settle_s": settle, "obs_s": round(t_obs, 2), **holder.get("timing", {}),
                               "to_first_action_s": round(t_act - t_turn, 2), "turn_s": round(time.perf_counter() - t_turn, 2),
                               "n_actions": len(actions), "image": getattr(self, "sent_image", None), "fps": self.watcher.fps, "uia_s": self.last_uia_s, "watch": self.last_watch,
                               **({"holo_fps": self.holo.fps, "holo_ms": self.holo.last_ms} if self.holo else {})})
            self.save()
            if outcome == "done":
                summary = next((a.get("summary", "") for a in actions if a["tool"] == "done"), "")
                log("DONE", summary)
                if LIVE and not reply.get("say"):
                    self.say(summary)
                return True
            if outcome == "brake":
                return
            if outcome == "ask":
                if not self.ask(question):
                    if self.stop_now.is_set():
                        self.say("停了。")
                    return
        self.say("步数到上限了，我先停了。说“继续”我就接着做。" if LIVE else "I reached the action limit and stopped.")

    def loop(self, first_task):
        pending = first_task
        log("READY", "listening")
        while True:
            if pending is None:
                try:
                    pending = self.msgs.get(timeout=self.args.idle_exit)
                except queue.Empty:
                    log("EXIT", "idle"); return
                if pending is STOP_MARK:
                    pending = None; continue
                self.interrupt.clear(); self.stop_now.clear()
            heard = pending if isinstance(pending, vt.Heard) else vt.Heard(pending)
            follow = self.task is not None and time.time() - self.done_at < self.args.follow
            if LIVE:   # each request is a task of its own that knows the conversation; "continue" picks up an unfinished one
                follow = follow and self.unfinished and bool(CONTINUE.match(heard))
                self.context = self.lines
                self.lines = talk.add_line(self.lines, "user", str(heard))
            if follow:
                self.steps = vt.merge_message(self.steps, heard); self.save()
                if heard.final:
                    self.instructions = self.instructions + (str(heard),)
                    self.task = vt.instructions_text(self.instructions)
                log("FOLLOW", heard)
            else:
                self.notes, self.steps, self.turns = "", [], []
                self.instructions = (str(heard),)
                self.task_utt = None if heard.final else heard.utt
                self.task = vt.instructions_text(self.instructions, self.task_utt is not None)
                self.ctx["reviewed"], self.review_rounds = False, 0
                log("TASK", heard)
            pending = None
            if LIVE:
                self.busy.set(); ui_feed.put("state", "thinking")
            try:
                self.unfinished = not self.run_task()
            finally:
                self.busy.clear()
                if LIVE:
                    ui_feed.put("state", "idle")
            self.done_at = time.time()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--allow", required=True, help="regex of processes the agent may act on")
    p.add_argument("--task")
    p.add_argument("--shop", action="store_true", help="browser test: brake on cart, checkout, sign-in, and starting apps not allowed")
    p.add_argument("--readonly", action="store_true", help="brake on typing and on anything that looks like changing a setting")
    p.add_argument("--max", type=int, default=60, help="action limit per task")
    p.add_argument("--effort", default="low")
    p.add_argument("--follow", type=float, default=300, help="seconds after done in which a sentence continues the task")
    p.add_argument("--idle-exit", type=float, default=3600)
    p.add_argument("--ask-timeout", type=float, default=180)
    p.add_argument("--speak", action="store_true", help="speak 'say' lines with live-interpreter's TTS")
    p.add_argument("--watch", action="store_true", help="local streaming eyes: Holo reports screen events")
    p.add_argument("--watch-width", type=int, default=960)
    args = p.parse_args()
    os.makedirs(b.RUNTIME, exist_ok=True)
    Agent(args).loop(args.task)


if __name__ == "__main__":
    main()
