"""Streaming agent with a Gemini Live brain: one persistent session, actions as function calls, speech out.

  python live_agent.py --allow "notepad.exe" [--task "..."] [--shop] [--watch] [--model gemini-3.8-live]

Differences from stream_agent.py (which calls the REST endpoint every turn):
- The session keeps the context on the server; each step sends only what is new (result, window, UIA, one frame).
- Actions arrive as function calls and run as soon as each one arrives.
- What the model says is audio; its transcript is logged as SAY (and played with --play).
- A new sentence from the inbox is sent into the session at once; actions not yet run are dropped.
Guards, OCR grounding, review before close/done and brakes are the same as stream_agent.py.
"""
import argparse
import asyncio
import io
import json
import os
import re
import sys
import threading
import time

from google import genai
from google.genai import types

import brain_step as b
import executor as ex
import holo_step as h
from brain_stream import jpeg_b64
from senses import HoloWatcher, Inbox, OcrCache, ScreenWatcher, frame_of

INBOX = os.path.join(b.RUNTIME, "voice_inbox.jsonl")
SESSION = os.path.join(b.RUNTIME, "live_session.json")
STOP_WORDS = re.compile(r"^\s*(stop|cancel|停|停下|别动)\b", re.I)

SYSTEM = """You operate a Windows 11 PC for the user in real time by calling functions. The user can talk to you at any moment; their newest words always win.

After every function you get its result plus the new state: [window] the app and title in front, [uia] the focused document's exact text and formatting when available ([uia] is exact; trust it over the image), [watch] recent screen events, and a fresh image of the screen.

Call one function at a time and look at its result before the next, unless you are sure what the screen will be (e.g. type then press a key in the same field). Apps change what you type (auto-formatting, a format that stays on): check [uia] or the image after typing or formatting.

Speak only to state an assumption you made instead of asking, to report a result, or to answer the user, in one short sentence. Never narrate routine actions.

Rules:
- On Windows 11, to close a document WITHOUT saving: ctrl+w, then "Don't save" (alt+n); then close the app if it is still open.
- Prefer standard Windows keyboard conventions.
- If the result says the screen did not change, do not repeat the action; try something different.
- Never open, save, send or delete the user's own files. Never sign in, add to cart, buy or pay.
- Open-ended tasks (choose, compare, plan): first look at how others have done it, check each choice on the actual site, confirm key facts from a second source, and give the reason and source for each choice when you finish.
- If something you read contradicts what you found earlier, look again instead of explaining it away.
- Before done, check the key facts against the screen once. A close or done is held once for review: when held, compare the screen with every part of the task and the user's later instructions, fix what is wrong, then call it again.
- Call ask_user only when a missing preference would change the whole result (once, at the start), when stuck after several different attempts, or before anything irreversible."""


def declarations():
    S, T = types.Schema, types.Type
    def fn(name, desc, props=None, req=None):
        return types.FunctionDeclaration(name=name, description=desc,
                                         parameters=S(type=T.OBJECT, properties=props or {}, required=req or []))
    st = S(type=T.STRING); it = S(type=T.INTEGER)
    return [
        fn("open_app", "Start an application by name via Start search.", {"name": st}, ["name"]),
        fn("click", "Click a visible element. point: [y, x] of its centre on the latest image, each 0-1000. "
           "target: short description; label: the exact text written on it, or empty. "
           "clicks 2 or 3 optional; modifier shift/ctrl only to extend a selection.",
           {"point": S(type=T.ARRAY, items=it), "target": st, "label": st, "clicks": it, "modifier": st}, ["point", "target", "label"]),
        fn("type_text", "Type text at the cursor. A newline character is Enter, a tab character is Tab.", {"text": st}, ["text"]),
        fn("key", "Press a key or shortcut, e.g. enter, ctrl+b, alt+n; several in order separated by commas.", {"keys": st}, ["keys"]),
        fn("scroll", "Scroll the window in front up or down by mouse-wheel notches.", {"direction": st, "amount": it}, ["direction"]),
        fn("read_text", "All text in the window in front, grouped into blocks with positions (x,y 0-1000). Use for exact values, options, prices."),
        fn("look", "A closer look at the window image to answer a question about small details.", {"question": st}, ["question"]),
        fn("ask_user", "Ask the user and wait for the answer.", {"question": st}, ["question"]),
        fn("wait", "Wait for the screen to settle."),
        fn("done", "Every part of the task is done and the screen confirms it.", {"summary": st}, ["summary"]),
    ]


def to_action(fc):
    a = dict(fc.args or {})
    tool = {"type_text": "type"}.get(fc.name, fc.name)
    a["tool"] = tool
    if tool == "type":   # some models send a literal backslash-n for Enter
        a["text"] = a.get("text", "").replace("\\n", "\n").replace("\\t", "\t")
    if tool == "click":
        a.setdefault("label", a.get("target", ""))
    return a


def log(kind, text):
    print(f"{time.strftime('%H:%M:%S')} {kind:6} {text}", flush=True)


class LiveAgent:
    def __init__(self, args):
        self.args = args
        self.watcher = ScreenWatcher(); self.watcher.start()
        self.ocr = OcrCache(self.watcher)
        self.holo = HoloWatcher(self.watcher) if args.watch else None
        if self.holo:
            self.holo.start()
        self.interrupt = threading.Event()
        self.ctx = {"watcher": self.watcher, "ocr": self.ocr, "allow": re.compile(args.allow, re.I), "shop": args.shop,
                    "expect_tick": [h.last_input_tick()], "interrupt": self.interrupt, "holo": self.holo}
        self.steps = []; self.calls = []; self.reviewed = False; self.review_rounds = 0
        self.task = None; self.finished = None; self.heard_at = None; self.last_send = time.perf_counter(); self.watch_t = time.time()
        self.said = ""; self.audio = bytearray(); self.halted = False; self.nudges = 0; self.called_this_turn = False

    # ---------- inbox (thread) -> asyncio ----------
    def start_inbox(self, loop, queue):
        def on_text(text, source):
            log("HEARD", f"[{source}] {text}")
            self.heard_at = time.perf_counter()
            self.interrupt.set()
            loop.call_soon_threadsafe(queue.put_nowait, text)
        Inbox(INBOX, on_text).start()

    # ---------- state sent with every result ----------
    def state(self):
        proc, title = h.foreground()
        if b.blocked_fg():
            return {"window": f"{proc} is in front (protected app: no image, no title); use open_app"}, None
        st = {"window": f"foreground app {proc}, title '{title}' (exact)"}
        uia = b.uia_obs(timeout=0.8)
        if uia:
            st["uia"] = uia
        if self.holo:
            ev = self.holo.since(self.watch_t)[-6:]; self.watch_t = time.time()
            if ev:
                st["watch"] = " | ".join(f"-{time.time() - t:.1f}s {txt}" for t, _, txt in ev)
        crop, self.ctx["frame"] = frame_of(self.watcher.latest()[0])
        return st, crop

    def response(self, fc, result, st, crop):
        """Function result with the new state as a wire dict; the window image rides inside the response
        (IMAGE_IN_RESULT=1, default) so the model sees exactly the screen that the result describes."""
        r = {"id": fc.id, "name": fc.name, "response": {"result": result, **st}}
        if crop is not None and os.environ.get("IMAGE_IN_RESULT", "1") == "1":
            r["parts"] = [{"inlineData": {"mimeType": "image/jpeg", "data": jpeg_b64(crop)}}]
        return r

    async def send_frame(self, s, crop):
        if crop is not None:
            import base64
            await s.send_realtime_input(video=types.Blob(data=base64.b64decode(jpeg_b64(crop)), mime_type="image/jpeg"))

    def save(self):
        tmp = SESSION + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"task": self.task, "steps": self.steps, "calls": self.calls}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, SESSION)

    # ---------- one function call ----------
    def run_one(self, act):
        if self.halted:
            return "NOT RUN: you were stopped; wait for the user to speak"
        if self.interrupt.is_set():
            return "NOT RUN: the user spoke"
        keys = act.get("keys", "").lower().replace(" ", "")
        closing = act["tool"] == "done" or (act["tool"] == "key" and ("ctrl+w" in keys or "alt+f4" in keys))
        if closing and not self.reviewed:
            self.reviewed = True; self.review_rounds += 1
            msg = ("HELD for review, not run: compare the screen and [uia] with every part of the task and the user's later "
                   "instructions, item by item; fix anything wrong or missing; if all is right, call it again.")
            if self.review_rounds >= 3:
                msg += " Your fixes are not converging: do not start over; ask_user or call done with an honest summary of what is still wrong."
            log("HOLD", json.dumps(act, ensure_ascii=False)[:150]); return msg
        if ex.looping(act, self.steps):
            raise ex.Brake("the same action repeated without effect")
        problem = ex.validate_batch([act])
        if problem:
            return f"NOT RUN: {problem}"
        self.ctx["expect_tick"][0] = h.last_input_tick()
        result, extra = ex.run(act, self.ctx, len(self.steps))
        if act["tool"] not in ex.OBSERVE and not closing and act["tool"] not in ("ask_user", "wait", "done"):
            self.reviewed = False
        self.steps.append({"action": act, "result": result, **{k: v for k, v in extra.items() if k != "window_changed"}})
        return result

    async def on_tool_call(self, s, tool_call):
        responses = []; self.nudges = 0; self.called_this_turn = True
        for fc in tool_call.function_calls:
            act = to_action(fc)
            t_call = round(time.perf_counter() - self.last_send, 2)
            if self.heard_at is not None:
                self.calls.append({"reaction_s": round(time.perf_counter() - self.heard_at, 2)}); self.heard_at = None
            t0 = time.perf_counter()
            try:
                result = await asyncio.to_thread(self.run_one, act)
            except (ex.Brake, ex.Paused) as e:
                log("BRAKE", str(e)); result = f"STOPPED by the safety brake: {e}. Do nothing more; tell the user."
                self.finished = f"brake: {e}"; self.halted = True
            log("ACT", f"{json.dumps(act, ensure_ascii=False)[:150]} -> {result[:110]}")
            self.calls.append({"tool": act["tool"], "brain_s": t_call, "exec_s": round(time.perf_counter() - t0, 2)})
            if act["tool"] == "done" and result == "finished":
                self.finished = act.get("summary", "")
            if act["tool"] == "ask_user" and result == "asked":
                result = "asked: the user's answer will arrive as their next message"
                log("ASK", act.get("question", ""))
            st, crop = await asyncio.to_thread(self.state)
            responses.append(self.response(fc, result, st, crop))
        self.save()
        if os.environ.get("IMAGE_IN_RESULT", "1") != "1":
            st, crop = await asyncio.to_thread(self.state)
            await self.send_frame(s, crop)
        self.last_send = time.perf_counter()
        # the SDK (2.29) does not base64-encode image bytes in tool responses, so send the wire message directly
        await s._ws.send(json.dumps({"tool_response": {"functionResponses": responses}}))

    # ---------- session ----------
    async def receiver(self, s):
        while True:
            async for m in s.receive():
                if m.tool_call:
                    await self.on_tool_call(s, m.tool_call)
                sc = m.server_content
                if sc is None:
                    continue
                if sc.output_transcription and sc.output_transcription.text:
                    self.said += sc.output_transcription.text
                if sc.model_turn and self.args.play:
                    for p in sc.model_turn.parts:
                        if p.inline_data and p.inline_data.data:
                            self.audio.extend(p.inline_data.data)
                if sc.interrupted:
                    log("INTR", "model output interrupted by the user")
                if sc.turn_complete:
                    if self.said.strip():
                        log("SAY", self.said.strip()); self.said = ""
                    if self.audio:
                        play_pcm(bytes(self.audio)); self.audio = bytearray()
                    # Live models often end their turn after a function result: keep the task moving at once
                    if self.called_this_turn and not self.done_or_waiting() and self.nudges < 2 and self.finished is None:
                        self.nudges += 1; self.called_this_turn = False
                        self.last_send = time.perf_counter()
                        await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text="Continue.")]), turn_complete=True)
                        continue
                    self.called_this_turn = False
                    self.turn_done.set()

    async def send_user(self, s, text, first=False, nudge=False):
        self.interrupt.clear()
        if not nudge:
            self.halted = False; self.nudges = 0; self.called_this_turn = False
        st, crop = await asyncio.to_thread(self.state)
        head = f"Task: {text}" if first else f"The user says: {text}"
        parts = [types.Part(text=head + "\n" + json.dumps(st, ensure_ascii=False))]
        if crop is not None:
            import base64
            parts.insert(0, types.Part(inline_data=types.Blob(data=base64.b64decode(jpeg_b64(crop)), mime_type="image/jpeg")))
        self.last_send = time.perf_counter(); self.turn_done.clear()
        await s.send_client_content(turns=types.Content(role="user", parts=parts), turn_complete=True)

    async def run(self):
        loop = asyncio.get_running_loop(); queue = asyncio.Queue(); self.turn_done = asyncio.Event()
        self.start_inbox(loop, queue)
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        cfg = types.LiveConnectConfig(
            response_modalities=["AUDIO"], system_instruction=SYSTEM,
            tools=[types.Tool(function_declarations=declarations())],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()))
        async with client.aio.live.connect(model=self.args.model, config=cfg) as s:
            rx = asyncio.create_task(self.receiver(s))
            pending = self.args.task
            if pending is None:
                pending = await queue.get()
            self.task = pending; log("TASK", pending)
            await self.send_user(s, pending, first=True)
            idle_t = time.time()
            while True:
                if rx.done():
                    rx.result()
                if self.finished is not None:
                    log("DONE", self.finished); self.finished = None; self.save(); idle_t = time.time()
                try:
                    text = await asyncio.wait_for(queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    # the model ended its turn without acting or finishing: nudge it once per quiet turn
                    if self.turn_done.is_set() and not self.done_or_waiting() and self.nudges < 2:
                        self.nudges += 1; log("NUDGE", "the model stopped without done")
                        await self.send_user(s, "(no new words) Continue the task, or call done if it is finished.", nudge=True)
                        idle_t = time.time()
                    elif self.turn_done.is_set() and self.task and time.time() - idle_t > self.args.idle_exit:
                        log("EXIT", "idle"); break
                    continue
                if STOP_WORDS.match(text):
                    self.interrupt.set()
                    await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(
                        text="The user said STOP. Do nothing more until they speak again. Do not call any function.")]), turn_complete=True)
                    log("STOP", "stopped by the user"); self.halted = True; idle_t = time.time(); continue
                await self.send_user(s, text)
                idle_t = time.time()
            rx.cancel()

    def done_or_waiting(self):
        last = self.steps[-1]["action"]["tool"] if self.steps else ""
        return self.halted or last in ("done", "ask_user") or \
            (self.steps and self.steps[-1]["result"] == "finished")


def play_pcm(data, rate=24000):
    """Play 16-bit mono PCM from the Live model on the default speakers (best effort)."""
    try:
        import winsound, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(data)
        winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY)
    except Exception as e:
        log("AUDIO", f"playback failed: {type(e).__name__}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--allow", required=True)
    p.add_argument("--task")
    p.add_argument("--shop", action="store_true")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--play", action="store_true", help="play the model's speech")
    p.add_argument("--model", default=os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live"))
    p.add_argument("--idle-exit", type=float, default=3600)
    asyncio.run(LiveAgent(p.parse_args()).run())


if __name__ == "__main__":
    main()
