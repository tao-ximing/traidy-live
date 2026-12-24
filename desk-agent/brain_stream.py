"""Streaming brain: the window image and readouts go in; the reply streams out with the actions first,
so the agent can start acting while the brain is still writing its notes.

Reply format (JSON): {"actions": [...1-8...], "say": "...", "notes": "PLAN...FACTS..."}
`on_actions(list)` is called as soon as the actions array is complete; the call returns the whole reply.
A set `abort` event closes the stream; the call then returns None.
"""
import base64
import io
import json
import os
import threading
import time

import json_repair
import requests

import protect
import talk

# BRAIN_URL and BRAIN_MODEL point the brain at another OpenAI-compatible server (a local model on loopback,
# no key); unset, the brain is Gemini as before.
GEMINI_URL = os.environ.get("BRAIN_URL", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
FAST_MODEL = os.environ.get("BRAIN_MODEL") or os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")   # every turn
STRONG_MODEL = os.environ.get("BRAIN_MODEL") or os.environ.get("GEMINI_STRONG", "gemini-3.7-flash")     # planning, trouble


def auth_headers():
    """The Gemini key only goes to Gemini; a BRAIN_URL server must be on loopback and gets no key."""
    if "BRAIN_URL" not in os.environ:
        return {"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]}
    from urllib.parse import urlparse
    if urlparse(GEMINI_URL).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("BRAIN_URL must be a loopback address")
    return {}
HTTP = requests.Session()  # one kept-alive connection saves the TLS handshake on every turn (about 0.25 s here)

SYSTEM = """You operate a Windows 11 PC for the user, in real time. The user may talk to you at any moment; their newest words always win.

Each turn you get: [window] the exact app and title in front; an image of that window (when it is not a protected app); [uia] the focused document's text and formatting read from the app itself, when the app exposes it ([uia] is exact; trust it over the image); recent actions with their results; and your notes.

Tools (one JSON object each, key "tool"):
- open_app(name): start an app by name via Start search.
- click(ref, target, label, point, clicks, modifier): when the element is in [elements], give its ref (e.g. "e12") - the most reliable way, checked again right before the click. Otherwise target = short description of the element; label = the exact text written on it, or "" if none; point = [y, x] of the element's centre on the image you were given, each 0-1000. clicks 2 or 3 optional; modifier shift/ctrl only to extend a selection.
- drag(point, to): press the left button at point, move and release at to; both [y, x] 0-1000 on the image you were given, in the same window. For handles, sliders, moving items onto a place and drawing links.
- select(ref, option): choose an option in a combobox or list from [elements] without opening it by hand, e.g. {"tool": "select", "ref": "e58", "option": "Price: Low - High"}. If the option name does not match, you are told the real options.
- type(text): type at the cursor; \\n is Enter, \\t is Tab.
- key(keys): a key or shortcut, e.g. enter, ctrl+b, alt+n; several in order separated by commas.
- scroll(direction, amount): up/down by mouse-wheel notches (default 5).
- Any action may carry "expect" (see batches).
- find_text(query): search the whole document in the window (a web page, a Word or Notepad document - also the parts scrolled out of view) for the words in query; returns the passages around each match. This is the first tool for finding a fact on a page (it is faster and sees the whole page); it can follow the action that opens the page in the same batch. E.g. {"tool": "find_text", "query": "population"}; put a phrase in double quotes to match it whole.
- read_text(): the text visible on screen now, with positions (x,y 0-1000 on screen), grouped into blocks. Use it when position or layout matters (which price belongs to which product card, what is visible right now).
- look(question): a closer look at the window image, for details too small to see.
- ask_user(question): ask the user and wait for the answer. Only when a missing preference would change the whole result (ask once, at the start), when you are stuck after several different attempts, when sources contradict each other and you cannot settle it, or before anything irreversible.
- wait(): wait for the screen to settle.
- wait_for(text, timeout): a short wait (at most 2.5 s) until text shows up in the window's controls or title, e.g. after a click that loads a page: [click, wait_for "Results", find_text ...] in one batch. It ends as soon as the text appears, or as soon as the screen has changed and settled without it; then the rest of the batch is not run and you see the new screen next turn.
- done(summary): every part of the task is done and the screen confirms it.

Acting in batches: "actions" holds 1 to 8 actions run in order. Work like a fast expert: plan the shortest path and do several steps per reply.
- Give an action that changes the page or opens something an "expect": a short exact text that will be visible on screen (or in the window title) once it worked, e.g. {"tool": "key", "keys": "enter", "expect": "results for"}. The harness waits until that text appears, then runs the next action; if it does not appear, the rest of the batch is not run and you are told. Choose text that is NOT on screen yet and that you are confident will appear (a heading, a selected option, a count), not a guess at a value you are looking for.
- In a browser, go to an address with key ctrl+l then type the URL ending in "\n"; do not click the address bar.
- Shortest path: when you know a URL that leads straight to what you need (a site's search URL with the query, an article URL), type it into the address bar instead of clicking through menus. Use what is already on screen before navigating.
- Batch every step you can already predict from what you see now (open the page, wait for it, search it; fill all the cells; type, select, format). The harness checks each step against the live window right before it runs and stops the batch as soon as the window in front changes, so a longer batch is safe. After a step that loads or opens something, put wait_for with a text that will then appear, then the steps that need it.
- Apps change what you type (auto-formatting, auto-complete, a format that stays on): after typing or formatting, check [uia] or the image before building on it. The harness stops the batch when the window in front changes or the user speaks, and tells you what was not run. read_text, look, ask_user, open_app and done must be the last action of a batch.

Talking: "say" is one short sentence spoken aloud to the user, usually "". Use it only to state an assumption you made instead of asking ("I'll assume a budget of about 2000 dollars"), to report a result, or to answer the user. Never narrate what you are doing or about to do.

Rules:
- On Windows 11, closing a window can keep unsaved text. To close a document WITHOUT saving: ctrl+w, then "Don't save" (alt+n); then close the app if it is still open. A Windows 11 Notepad tab closed with alt+f4 gives no prompt.
- Prefer standard Windows keyboard conventions (Home / shift+End, ctrl+a, ctrl+b, ctrl+w, alt+n).
- If an action result says the screen did not change, do not repeat it; try something different.
- Never open, save, send or delete the user's own files. Never sign in, add to cart, buy or pay.
- Open-ended tasks (choose, compare, plan): first look at how others have done it (a guide, review or example list), then check each choice on the actual site (price, availability), then confirm key facts from a second source. Give the reason and source for each choice in your final summary.

Notebook ("notes"), rewritten in full each turn and never trimmed:
- PLAN: the steps as a checklist, [x] done / [ ] to do.
- FACTS: confirmed facts with exact values (names, prices, settings, sources). Write a fact in the same reply in which a readout shows it, copied character for character from that readout, with where it came from. Never fill in a value from memory: older readouts are shortened, so a value that is not in FACTS or in the recent actions must be looked up again.
When the notes already answer the task, stop searching. If something you read now contradicts your notes, look again instead of explaining it away. Before done, check the key facts against the screen once.

Checking before you finish: "check" is "" in most replies. In a reply whose actions close an app or call done, first write in "check", for each part of the task (and each later instruction of the user), what [uia] or the image shows NOW that proves it, e.g. "B1 =AVERAGE(A1:A5) shows 5: ok; B2 shows 9: ok". If any part is not proven, do not close or finish: fix it or look. Put the close or done before any other step that changes the screen in that reply, so the check matches what it closes.

Reply with JSON only, keys in this order: {"check": "...", "actions": [...], "say": "...", "notes": "..."}"""

if os.environ.get("DESK_EXPECT", "0") != "1":   # off by default: no speed gain measured (CHANGELOG v1.3); DESK_EXPECT=1 turns it on
    SYSTEM = "\n".join(l for l in SYSTEM.split("\n") if '"expect"' not in l or l.startswith("- Without"))
    SYSTEM = SYSTEM.replace('- Without "expect", only batch', "- Only batch")
if protect.PERSONAL:
    SYSTEM = talk.live_system(SYSTEM)



def jpeg_b64(im, max_w=1280, quality=80):
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)))
    buf = io.BytesIO(); im.convert("RGB").save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def history_text(steps, keep=20):
    recent = steps[-keep:]
    lines = []
    for i, st in enumerate(recent, 1):
        res = st.get("result", "")
        observe = st["action"].get("tool") in ("find_text", "read_text", "look")
        limit = 2000 if observe and i > len(recent) - 8 else 300   # readouts stay readable for a few turns
        if i < len(recent) - 1 and len(res) > limit:
            res = res[:limit] + " ...(older readout trimmed)"
        lines.append(f"{i}. {json.dumps(st['action'], ensure_ascii=False)} -> {res}")
    earlier = len(steps) - len(recent)
    return (f"({earlier} earlier actions not shown)\n" if earlier > 0 else "") + ("\n".join(lines) or "(none)")


def build_messages(task, notes, steps, obs_text, image):
    """History before the fresh state, so the unchanged prefix can be served from the provider's cache
    (browser-use, "Speed Matters", 2025)."""
    past = (f"Task: {task}\n\nYour notes:\n{notes or '(empty: write your plan first)'}\n\n"
            f"Recent actions:\n{history_text(steps)}")
    content = [{"type": "text", "text": past}]
    if image is not None:
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + jpeg_b64(image)}})
    content.append({"type": "text", "text": f"Now:\n{obs_text}\n\nNext actions?"})
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]


def quick(messages, max_tokens=200):
    """One short reply without thinking, next to the running task (sorting what the user just said)."""
    r = requests.post(GEMINI_URL, timeout=20, headers=auth_headers(), json={
        "model": FAST_MODEL, "messages": messages, "temperature": 0.0, "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False}})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"] or ""


class Batch(list):
    """The actions of one reply, with the "check" the model wrote before them (empty when none)."""
    def __init__(self, actions, check=""):
        super().__init__(actions); self.check = (check or "").strip()


def check_of(text):
    """The "check" string written before "actions" in a streamed reply."""
    import re
    m = re.search(r'"check"\s*:\s*("(?:[^"\\]|\\.)*")', text[:text.find('"actions"')] if '"actions"' in text else text)
    try:
        return json.loads(m.group(1)) if m else ""
    except ValueError:
        return ""


def parse_span(span):
    """The complete, bracket-balanced actions array. A slip inside it (a trailing comma) is repaired; the array
    itself is never guessed from a cut-off text, because actions_span only returns it once it is closed."""
    try:
        return json.loads(span)
    except json.JSONDecodeError:
        fixed = json_repair.loads(span)
        return fixed if isinstance(fixed, list) else []


def actions_span(text):
    """Return the JSON text of the complete "actions" array, or None while it is still streaming."""
    k = text.find('"actions"')
    if k < 0:
        return None
    start = text.find("[", k)
    if start < 0:
        return None
    depth = 0; in_str = False; esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "[" or c == "{":
            depth += 1
        elif c == "]" or c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


TOOL_NAMES = ("open_app", "open_url", "click", "drag", "select", "type", "key", "scroll", "read_text", "find_text", "wait_for", "look", "ask_user", "wait", "done")


def normalize(actions):
    """Keep well-formed actions. Common slips are repaired: {"action": "click", ...} or {"click": {...}}.
    Anything else is kept as {"tool": "invalid", "raw": ...} so the harness can tell the brain, never dropped silently."""
    out = []
    for a in actions if isinstance(actions, list) else [actions]:
        if isinstance(a, dict) and "tool" not in a:
            if isinstance(a.get("action"), str):
                a = {**{k: v for k, v in a.items() if k != "action"}, "tool": a["action"]}
            elif len(a) == 1 and next(iter(a)) in TOOL_NAMES and isinstance(next(iter(a.values())), dict):
                k = next(iter(a)); a = {**a[k], "tool": k}
        if not (isinstance(a, dict) and "tool" in a):
            out.append({"tool": "invalid", "raw": str(a)[:200]}); continue
        if isinstance(a, dict) and "tool" in a:
            if a["tool"] == "click":
                a.setdefault("label", a.get("target", ""))
            out.append(a)
    return out


class RateLimited(Exception):
    pass


def think(messages, on_actions, abort, effort="low", model=None, retries=2):
    """think_once with rate-limit handling: wait as the server asks and retry; a limited strong model
    falls back to the fast one. Nothing has been sent to the desktop when a call is retried."""
    model = model or FAST_MODEL
    for attempt in range(retries + 1):
        try:
            reply, timing = think_once(messages, on_actions, abort, effort, model)
            if attempt:
                timing["retries"] = attempt
            return reply, timing
        except RateLimited as e:
            if attempt == retries or abort.is_set():
                raise
            if model != FAST_MODEL:
                model = FAST_MODEL
            else:
                abort.wait(float(e.args[0]))


def think_once(messages, on_actions, abort, effort="low", model=None):
    """Stream one reply. Returns (reply_dict, timing) or (None, timing) when aborted."""
    model = model or FAST_MODEL
    body = {"model": model, "messages": messages, "temperature": 0.0, "reasoning_effort": effort, "stream": True}
    t0 = time.perf_counter(); timing = {"model": model, "effort": effort}
    r = HTTP.post(GEMINI_URL, json=body, timeout=(10, 60), stream=True, headers=auth_headers())
    if r.status_code == 429:
        wait = r.headers.get("Retry-After", "2")
        body = r.text[:400]; r.close()
        if "spending cap" in body or "quota" in body.lower() and "exceeded" in body.lower() and "minute" not in body.lower():
            raise RuntimeError("Gemini spending cap or quota exhausted; retrying will not help: " + body[:160])
        raise RateLimited(min(float(wait) if wait.replace(".", "", 1).isdigit() else 2.0, 10.0))
    r.raise_for_status()
    r.encoding = "utf-8"  # the event stream carries no charset; requests would otherwise decode it as Latin-1
    finished = threading.Event()

    def closer():  # closes the stream from outside when the user interrupts during the model's silent thinking
        while not finished.is_set():
            if abort.wait(0.1):
                r.close(); return
    threading.Thread(target=closer, daemon=True).start()
    text = ""; sent = False
    try:
        for raw in r.iter_lines(decode_unicode=True):
            if abort.is_set():
                return None, timing
            if not raw or not raw.startswith("data:"):
                continue
            data = raw[5:].strip()
            if data == "[DONE]":
                break
            delta = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
            if delta and "first_token_s" not in timing:
                timing["first_token_s"] = round(time.perf_counter() - t0, 2)
            text += delta
            if not sent:
                span = actions_span(text)
                if span is not None:
                    sent = True; timing["actions_s"] = round(time.perf_counter() - t0, 2)
                    on_actions(Batch(normalize(parse_span(span)), check_of(text)))
    except (requests.RequestException, AttributeError, ValueError):
        if abort.is_set():
            return None, timing
        raise
    finally:
        finished.set()
    timing["total_s"] = round(time.perf_counter() - t0, 2)
    body_text = text[text.find("{"):text.rfind("}") + 1]
    try:
        reply = json.loads(body_text) if body_text else {}
    except json.JSONDecodeError:   # a slip in the model's JSON (trailing comma, cut-off notes): repair, do not fail the turn
        reply = json_repair.loads(body_text)
        reply = reply if isinstance(reply, dict) else {}
    reply["actions"] = normalize(reply.get("actions", []))
    if not sent:
        on_actions(Batch(reply["actions"], reply.get("check") if isinstance(reply.get("check"), str) else ""))
    return reply, timing
