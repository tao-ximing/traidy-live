"""Brain + hands runner: Qwen (text) decides, Holo describes the screen and grounds clicks, optional OCR.

Usage: brain_step.py new "<task>" [--ocr] | propose | exec | reject "<why>" | log
Every action is proposed first and executed only by an explicit `exec` (human review in between).
"""
import base64, ctypes, ctypes.wintypes, io, json, os, sys, time
import requests
from PIL import Image, ImageChops, ImageDraw
import holo_step as h
import protect
import window_place

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime")); os.makedirs(RUNTIME, exist_ok=True)
SESSION = os.path.join(RUNTIME, "brain_session.json")
HOLO = os.environ.get("HOLO_URL", "http://127.0.0.1:18090/v1/chat/completions")
QWEN = "http://127.0.0.1:18092/v1/chat/completions"
OCR = os.environ.get("OCR_URL", "http://127.0.0.1:18093/ocr")
MAX_OCR_LINES = 120

ACTIONS = [
    {"type": "object", "properties": {"tool": {"const": "open_app"}, "name": {"type": "string"}}, "required": ["tool", "name"]},
    {"type": "object", "properties": {"tool": {"const": "click"}, "target": {"type": "string"},
                                      "label": {"type": "string"},
                                      "clicks": {"type": "integer", "enum": [1, 2, 3]},
                                      "modifier": {"type": "string", "enum": ["none", "shift", "ctrl"]}},
     "required": ["tool", "target", "label"]},
    {"type": "object", "properties": {"tool": {"const": "type"}, "text": {"type": "string"}}, "required": ["tool", "text"]},
    {"type": "object", "properties": {"tool": {"const": "key"}, "keys": {"type": "string"}}, "required": ["tool", "keys"]},
    {"type": "object", "properties": {"tool": {"const": "scroll"}, "direction": {"type": "string", "enum": ["up", "down"]},
                                      "amount": {"type": "integer", "minimum": 1, "maximum": 15}}, "required": ["tool", "direction"]},
    {"type": "object", "properties": {"tool": {"const": "read_text"}}, "required": ["tool"]},
    {"type": "object", "properties": {"tool": {"const": "look"}, "question": {"type": "string"}}, "required": ["tool", "question"]},
    {"type": "object", "properties": {"tool": {"const": "wait"}}, "required": ["tool"]},
    {"type": "object", "properties": {"tool": {"const": "done"}, "summary": {"type": "string"}}, "required": ["tool", "summary"]},
]
SCHEMA = {"type": "object", "properties": {"thought": {"type": "string"}, "action": {"oneOf": ACTIONS}},
          "required": ["thought", "action"]}

BRAIN_SYSTEM = """You control a Windows 11 PC for the user. You cannot see the screen. Each turn you get [window]: the exact foreground app and window title (a document window title normally includes the document name), a short description of the screen from a vision assistant (it can be wrong), and, when the app exposes it, [uia]: the text of the focused document read from the app itself, split into runs with their formatting (BOLD or plain). [uia] is exact; trust it over the vision description. Decide exactly ONE next action.

Tools:
- open_app(name): start an application by name (Windows key, type the name, Enter). Use it to open apps instead of hunting for icons.
- click(target, label, clicks, modifier): target = a precise description of the visible element to click and where it is; label = the exact text written on that element, or "" if it has no text. Optional: clicks 2 or 3 (3 selects a whole paragraph in most editors); modifier shift or ctrl ONLY to extend an existing selection. A normal click needs neither.
- type(text): type text at the cursor. Use \\n for Enter.
- key(keys): a key or shortcut, e.g. enter, ctrl+b, shift+end, home, ctrl+w, alt+n, alt+f4. Several in order: separate them with commas, e.g. "ctrl+home, shift+end".
- scroll(direction, amount): scroll the window in front up or down by amount mouse-wheel notches (default 5).
- read_text(): returns all text visible in the window in front, line by line with positions (x,y from 0 to 1000 on the screen). Use it whenever you need to know exactly what is written: menu or list options, values, prices, labels, results. Then click an item by putting its exact text in label.
- look(question): shows you a picture of the window in front and answers your question about it. Use it when text is not enough: icons, colours, on/off state, layout. It is slower; prefer read_text.
- wait(): wait for the screen to settle.
- done(summary): call it as soon as every part of the task has been done and the screen confirms it. Never start the task over.

Rules:
- On Windows 11, closing a window (X button or alt+f4) can keep unsaved text and restore it the next time the app opens. To close a document WITHOUT saving, press ctrl+w and choose "Don't save" in the prompt; do this for each open document, then close the app if it is still open.
- Prefer standard Windows keyboard conventions: Home / shift+End select a line, ctrl+a selects all, ctrl+b bold, ctrl+w closes a document, alt+n chooses "Don't save" in a save prompt.
- Each action result says whether the screen changed. If an action did not change the screen, do not repeat it; try something different.
- After every action, check the new description. If it does not show the expected change, do not assume success; try another way.
- Never open, save, send or delete the user's own files. Only touch content created for this task.
Notebook: you keep your own notes. Every reply rewrites them in full; they are shown back to you every turn and never trimmed, while older screen readouts are trimmed. Keep them short:
- PLAN: the steps of this task as a checklist, marked [x] done / [ ] to do.
- FACTS: things you have confirmed, with exact values (names, prices, settings, what is selected or sorted).
Update them as soon as you learn or finish something. When the notes already answer the task, stop searching.
If something you read now contradicts a fact in your notes, do not explain it away as a misread: go back and look again (scroll back, read_text) and keep whichever the screen confirms.
Before done: check the key facts in your notes against the screen ONCE (read_text or the readouts), then call done. Do not keep re-checking.
Reply as JSON, for example {{"notes": "PLAN: ...\nFACTS: ...", "thought": "...", "action": {{"tool": "key", "keys": "ctrl+b"}}}}"""

DESCRIBE_PROMPT = ("Describe this Windows screen for an operator who cannot see it, in at most 4 short sentences: "
                   "which application window is in front and what it shows, any open menu, panel or dialog and its buttons, "
                   "where the text cursor or the selection is, and the formatting of any selected text if visible. "
                   "Say only what you can see.")

GROUND_SCHEMA = {"type": "object", "properties": {"x": {"type": "integer", "minimum": 0, "maximum": 1000},
                                                  "y": {"type": "integer", "minimum": 0, "maximum": 1000}},
                 "required": ["x", "y"]}


TEST_PID_FILE = os.path.join(RUNTIME, "test_browser.pid")


def test_pid():
    try:
        return int(open(TEST_PID_FILE).read().strip())
    except Exception:
        return None


def pid_of(hwnd):
    pid = ctypes.wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_test_window(hwnd):
    return protect.is_test_window(hwnd)


def blocked_fg():
    """The window in front is protected, or its owner is unknown (fail closed)."""
    return protect.is_protected(ctypes.windll.user32.GetForegroundWindow())


def load():
    with open(SESSION, encoding="utf-8") as f:
        return json.load(f)


def save(s):
    with open(SESSION, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)


def b64png(im):
    b = io.BytesIO(); im.save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


def holo(messages, schema=None, max_tokens=200):
    body = {"messages": messages, "temperature": 0.0, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    if schema:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "r", "schema": schema}}
    r = requests.post(HOLO, json=body, timeout=120); r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def describe(small):
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64png(small)}}
    return holo([{"role": "user", "content": [img, {"type": "text", "text": DESCRIBE_PROMPT}]}], max_tokens=180).strip()


def ground(small, target):
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64png(small)}}
    q = f"Give the point to click on this element, as x and y from 0 to 1000 relative to the image: {target}"
    return json.loads(holo([{"role": "user", "content": [img, {"type": "text", "text": q}]}], GROUND_SCHEMA, 60))


def ocr_lines(full):
    r = requests.post(OCR, data=base64.b64decode(b64png(full)), timeout=60); r.raise_for_status()
    d = r.json(); W, H = full.size
    lines = []
    for l in d["lines"]:
        x0, y0, x1, y1 = l["box"]
        lines.append({"text": l["text"], "cx": round((x0 + x1) / 2 / W * 1000), "cy": round((y0 + y1) / 2 / H * 1000),
                      "px": ((x0 + x1) // 2, (y0 + y1) // 2)})
    lines.sort(key=lambda l: (l["cy"], l["cx"]))
    return lines[:MAX_OCR_LINES], d["sec"]


def uia_obs(timeout=2.0):
    import threading
    box = {}
    def work():
        import uia_text  # puts the vendored comtypes on sys.path
        import comtypes
        comtypes.CoInitialize()
        try:
            box["runs"] = uia_text.runs(40)
            try:
                box["sel"] = uia_text.selection()
            except Exception:
                box["sel"] = None
        except Exception as e:
            box["err"] = type(e).__name__
    th = threading.Thread(target=work, daemon=True); th.start(); th.join(timeout)
    runs = box.get("runs")
    if not runs:
        return None
    text = " | ".join(("BOLD " if r["bold"] else "plain ") + repr(r["text"].replace("\r", "\n")) for r in runs)
    sel = "".join(box.get("sel") or [])
    text += f"\n[selection] {sel!r}" if sel else "\n[selection] nothing selected (only a text cursor)"
    return text[:1400]


def norm(t):
    import unicodedata, re
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", t)).lower()


def fg_crop(full):
    hw = ctypes.windll.user32.GetForegroundWindow()
    r = ctypes.wintypes.RECT(); ctypes.windll.user32.GetWindowRect(hw, ctypes.byref(r))
    x0, y0 = max(r.left, 0), max(r.top, 0); x1, y1 = min(r.right, full.width), min(r.bottom, full.height)
    if x1 - x0 < 50 or y1 - y0 < 50:
        return None, (0, 0)
    return full.crop((x0, y0, x1, y1)), (x0, y0)


def group_blocks(lines):
    """Group OCR lines into layout blocks: a line joins the block above it when their x ranges
    overlap and the vertical gap is under about one line height (a card, a menu, a paragraph)."""
    lines = sorted(lines, key=lambda l: (l["box"][1], l["box"][0]))
    blocks = []
    for l in lines:
        x0, y0, x1, y1 = l["box"]; hgt = max(y1 - y0, 8)
        best = None
        for b in blocks:
            bx0, by0, bx1, by1 = b["box"]
            overlap = min(x1, bx1) - max(x0, bx0)
            if overlap > 0.3 * min(x1 - x0, bx1 - bx0) and 0 <= y0 - b["last_y1"] < 2.0 * hgt:
                best = b; break
        if best is None:
            blocks.append({"lines": [l["text"]], "box": [x0, y0, x1, y1], "last_y1": y1})
        else:
            best["lines"].append(l["text"]); bb = best["box"]
            best["box"] = [min(bb[0], x0), min(bb[1], y0), max(bb[2], x1), max(bb[3], y1)]; best["last_y1"] = y1
    return blocks


def read_text(full, max_blocks=90):
    crop, (x0, y0) = fg_crop(full)
    if crop is None:
        return f"({window_place.OFF_SCREEN})"
    rr = requests.post(OCR, data=base64.b64decode(b64png(crop)), timeout=60); rr.raise_for_status()
    blocks = group_blocks(rr.json()["lines"])
    out = []
    for b in sorted(blocks, key=lambda b: (round(b["box"][1] / 20), b["box"][0]))[:max_blocks]:
        bx = b["box"]; cx = round((x0 + (bx[0] + bx[2]) / 2) / full.width * 1000); cy = round((y0 + (bx[1] + bx[3]) / 2) / full.height * 1000)
        out.append(f"({cx},{cy}) " + " / ".join(f'"{t}"' for t in b["lines"]))
    return (f"{len(blocks)} text blocks in the window, top to bottom; lines of one block are joined by ' / ' "
            "(a block is one card, menu, paragraph or label group). To click a line, use that one line's exact text as label.\n" + "\n".join(out))


def look(full, question):
    crop, _ = fg_crop(full)
    if crop is None:
        return f"({window_place.OFF_SCREEN})"
    if crop.width > 1600:
        crop = crop.resize((1600, round(crop.height * 1600 / crop.width)))
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64png(crop)}}
    import brain_stream as bs   # same endpoint as the brain: Gemini, or the local BRAIN_URL model
    body = {"model": bs.FAST_MODEL, "temperature": 0.0,
            "messages": [{"role": "user", "content": [img, {"type": "text", "text": "Answer briefly and precisely from this window image: " + question}]}]}
    r = requests.post(bs.GEMINI_URL, json=body, timeout=30, headers=bs.auth_headers())
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def ocr_match(full, label):
    """Find the label among OCR lines of the foreground window; return a pixel only for a unique exact match."""
    hw = ctypes.windll.user32.GetForegroundWindow()
    r = ctypes.wintypes.RECT(); ctypes.windll.user32.GetWindowRect(hw, ctypes.byref(r))
    x0, y0 = max(r.left, 0), max(r.top, 0); x1, y1 = min(r.right, full.width), min(r.bottom, full.height)
    if x1 - x0 < 50 or y1 - y0 < 50:
        return None, 0.0
    crop = full.crop((x0, y0, x1, y1))
    rr = requests.post(OCR, data=base64.b64decode(b64png(crop)), timeout=60); rr.raise_for_status()
    d = rr.json()
    hits = [l for l in d["lines"] if norm(l["text"]) == norm(label)]
    if len(hits) != 1:
        return None, d["sec"]
    bx = hits[0]["box"]
    return (x0 + (bx[0] + bx[2]) // 2, y0 + (bx[1] + bx[3]) // 2), d["sec"]


def brain(s, obs_text):
    hist = []
    recent = s["steps"][-20:]
    for i, st in enumerate(recent, 1):
        res = st.get('result', 'pending')
        if i < len(recent) - 1 and len(res) > 300:
            res = res[:300] + " ...(older observation trimmed)"
        hist.append(f"{i}. {json.dumps(st['action'], ensure_ascii=False)} -> {res}")
    notes = s.get("notes") or "(empty: write your plan first)"
    earlier = len(s["steps"]) - len(recent)
    user = (f"Task: {s['task']}\n\nYour notes:\n{notes}\n\n" +
            (f"({earlier} earlier actions not shown)\n" if earlier > 0 else "") +
            "Recent actions:\n" + ("\n".join(hist) or "(none)") +
            f"\n\nCurrent screen:\n{obs_text}\n\nNext action?")
    system = BRAIN_SYSTEM.format()
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if os.environ.get("BRAIN") == "gemini":  # cloud brain via the OpenAI-compatible endpoint; key from the environment
        body = {"model": os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview"), "messages": msgs, "temperature": 0.0,
                "reasoning_effort": os.environ.get("BRAIN_EFFORT", "low")}
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", json=body, timeout=180,
                          headers={"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]})
        r.raise_for_status()
        c = r.json()["choices"][0]["message"]["content"]
        out = json.loads(c[c.find("{"):c.rfind("}") + 1])
        act = out.get("action", {})
        if act.get("tool") == "click":
            act.setdefault("label", act.get("target", ""))
        return out
    if os.environ.get("BRAIN") == "deepseek":  # cloud brain: text only, key read from the environment
        body = {"model": "deepseek-flash", "messages": msgs, "temperature": 0.0, "max_tokens": 4000,
                "response_format": {"type": "json_object"}}
        r = requests.post("https://api.deepseek.com/chat/completions", json=body, timeout=180,
                          headers={"Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
        r.raise_for_status()
        c = r.json()["choices"][0]["message"]["content"]
        out = json.loads(c[c.find("{"):c.rfind("}") + 1])
        act = out.get("action", {})
        if act.get("tool") == "click":
            act.setdefault("label", act.get("target", ""))
        return out
    if os.environ.get("BRAIN_THINK") == "1":
        body = {"messages": msgs, "temperature": 0.6, "top_p": 0.95, "top_k": 20, "max_tokens": 4000,
                "chat_template_kwargs": {"enable_thinking": True}}
        r = requests.post(QWEN, json=body, timeout=300); r.raise_for_status()
        m = r.json()["choices"][0]["message"]; c = m["content"]
        c = c[c.rfind("</think>") + 8:] if "</think>" in c else c
        out = json.loads(c[c.find("{"):c.rfind("}") + 1])
        out["_reasoning_chars"] = len(m.get("reasoning_content") or "")
        act = out.get("action", {})
        if "tool" not in act and len(act) >= 1:
            k = next(iter(act)); v = act.pop(k)
            main = {"open_app": "name", "type": "text", "key": "keys", "click": "target", "done": "summary"}.get(k)
            if isinstance(v, dict):
                act.update(v)
            elif main:
                act[main] = v
            act["tool"] = k
        if act.get("tool") == "click":
            act.setdefault("label", act.get("target", ""))
        out["action"] = act
        return out
    body = {"messages": msgs, "temperature": 0.0, "max_tokens": 400, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "step", "schema": SCHEMA}}}
    r = requests.post(QWEN, json=body, timeout=120); r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def save_review(full, px, py):
    im = full.copy(); d = ImageDraw.Draw(im)
    d.ellipse((px - 14, py - 14, px + 14, py + 14), outline="red", width=4)
    im.crop((px - 330, py - 240, px + 330, py + 240)).save(os.path.join(RUNTIME, "review_zoom.png"))


def cmd_new(task, ocr):
    save({"task": task, "ocr": ocr, "steps": [], "pending": None})
    print("new session:", task, "| ocr:", ocr)


def cmd_propose():
    s = load()
    if s["pending"]:
        sys.exit("a pending action exists")
    t0 = time.perf_counter()
    full, small = h.grab()
    tick = h.last_input_tick()
    desc = describe(small); t_desc = time.perf_counter() - t0
    fproc, ftitle = h.foreground()
    shown_title = "(protected app, title hidden)" if blocked_fg() else ftitle
    obs = f"[window] foreground app {fproc}, title '{shown_title}' (exact)\n[vision] {desc}"
    t_u = time.perf_counter()
    uia = uia_obs() if not blocked_fg() else None  # never read protected apps
    t_uia = time.perf_counter() - t_u
    if uia:
        obs += f"\n[uia] {uia}"
    t_ocr = 0.0
    t1 = time.perf_counter()
    step = brain(s, obs); t_brain = time.perf_counter() - t1
    if isinstance(step.get("notes"), str) and step["notes"].strip():
        s["notes"] = step["notes"].strip()[:2000]
    act = step["action"]; info = {"desc_s": round(t_desc, 2), "uia_s": round(t_uia, 2), "brain_s": round(t_brain, 2)}
    if act["tool"] == "click":
        t2 = time.perf_counter(); src = "holo"
        pt = None
        if s["ocr"] and act.get("label", "").strip():
            pt, t_ocr = ocr_match(full, act["label"]); info["ocr_s"] = t_ocr
        if pt:
            px, py = pt; src = "ocr"
        else:
            g = ground(small, act["target"])
            px, py = round(g["x"] / 1000 * full.width), round(g["y"] / 1000 * full.height)
        info["ground_s"] = round(time.perf_counter() - t2, 2); info["ground_src"] = src
        act["_px"], act["_py"] = px, py
        save_review(full, px, py)
        proc, title = h.window_at(px, py)
        print(f"target pixel ({px},{py}) via {src} on window: {proc} | {title}")
    else:
        proc, title = h.foreground(); print("foreground:", proc, title)
    act["_tick"] = tick
    s["pending"] = {"action": act, "desc": desc, "thought": step["thought"], "timing": info}
    save(s)
    print("vision:", desc)
    print("uia:", (uia or "-")[:300])
    print("thought:", step["thought"])
    print("ACTION:", json.dumps({k: v for k, v in act.items() if not k.startswith("_")}, ensure_ascii=False))
    print("timing:", json.dumps(info))


def wait_stable(max_s=2.0, small_px=250):
    """Wait until two frames 0.12 s apart differ in fewer than small_px pixels (1920-wide);
    a blinking caret or a ticking clock changes far fewer, page loads and menus far more."""
    prev = h.grab()[1].convert("L"); t0 = time.time(); calm = 0
    while time.time() - t0 < max_s:
        time.sleep(0.12)
        cur = h.grab()[1].convert("L")
        moved = ImageChops.difference(prev, cur).point(lambda v: 255 if v > 40 else 0).histogram()[255]
        calm = calm + 1 if moved < small_px else 0
        # two calm frames in a row and at least 0.3 s, so a page that starts loading late is not missed
        if calm >= 2 and time.time() - t0 >= 0.3:
            return round(time.time() - t0, 2)
        prev = cur
    return max_s


def click_mod(px, py, clicks, modifier):
    mvk = {"shift": 0x10, "ctrl": 0x11}.get(modifier)
    if mvk:
        h.send(h.key_down_up(mvk, False))
    try:
        ctypes.windll.user32.SetCursorPos(px, py); time.sleep(0.05)
        for _ in range(clicks):
            h.send(h.mouse_event(0x0002), h.mouse_event(0x0004)); time.sleep(0.06)
    finally:
        if mvk:
            h.send(h.key_down_up(mvk, True))


def cmd_exec():
    s = load(); p = s["pending"]
    if not p:
        sys.exit("nothing pending")
    act = p["action"]
    if h.last_input_tick() != act["_tick"]:
        sys.exit("REFUSED: someone used the keyboard or mouse after the proposal. Propose again.")
    proc, title = h.window_at(act["_px"], act["_py"]) if "_px" in act else h.foreground()
    tool = act["tool"]
    act.setdefault("clicks", 1); act.setdefault("modifier", "none")
    before = h.grab()[1].convert("L")
    # open_app only presses Win and types after Start has focus, so the current foreground is not its target.
    if "_px" in act:
        target_hwnd = ctypes.windll.user32.WindowFromPoint(ctypes.wintypes.POINT(act["_px"], act["_py"]))
    else:
        target_hwnd = ctypes.windll.user32.GetForegroundWindow()
    if proc in h.BLOCKED_PROCESSES and tool != "open_app" and not is_test_window(target_hwnd):
        sys.exit(f"REFUSED: target window belongs to {proc} ({title})")
    eval_runs = None
    if tool == "done" or (tool == "key" and act["keys"].lower() in ("alt+f4", "ctrl+w")):
        try:  # for scoring only, never shown to the model
            import uia_text
            eval_runs = uia_text.runs()
        except Exception as e:
            eval_runs = f"uia failed: {type(e).__name__}"
        if proc not in h.BLOCKED_PROCESSES:  # evidence for scoring only, never sent to a model
            h.grab()[0].save(os.path.join(RUNTIME, f"eval_{len(s['steps'])}.png"))
    if tool == "open_app":
        h.press("win"); time.sleep(0.8)
        start = h.foreground()[0]
        if start not in ("startmenuexperiencehost.exe", "searchhost.exe"):
            sys.exit(f"REFUSED: Start did not take focus (foreground is {start}); nothing was typed")
        h.type_text(act["name"]); time.sleep(1.0)
        if h.foreground()[0] != start:
            sys.exit("REFUSED: focus left Start search before Enter; Enter not pressed")
        h.press("enter")
        result = f"launched '{act['name']}' via Start search"
    elif tool == "click":
        click_mod(act["_px"], act["_py"], act["clicks"], act["modifier"])
        result = f"clicked x{act['clicks']}" + (f" with {act['modifier']}" if act["modifier"] != "none" else "")
    elif tool == "type":
        h.type_text(act["text"]); result = "typed"
    elif tool == "key":
        import re
        seq = [c for c in re.split(r"[\n,;]+", act["keys"]) if c.strip()]
        try:
            for c in seq:
                [h.vk_of(k) for k in c.replace(" ", "").split("+")]
        except ValueError:
            s["steps"].append({"action": {k: v for k, v in act.items() if not k.startswith("_")},
                               "result": "INVALID keys, nothing was pressed", "thought": p["thought"], "desc": p["desc"], "timing": p["timing"]})
            s["pending"] = None; save(s); print("INVALID keys, nothing pressed"); return
        expect = h.last_input_tick(); first_fg = ctypes.windll.user32.GetForegroundWindow(); pressed = []
        for c in seq:
            if h.last_input_tick() != expect:
                sys.exit("REFUSED mid-sequence: user input detected")
            fg_now = ctypes.windll.user32.GetForegroundWindow()
            if pressed and fg_now != first_fg:  # the window changed (closed, switched): stop, never type into another app
                s["steps"].append({"action": {k: v for k, v in act.items() if not k.startswith("_")},
                                   "result": f"pressed {' then '.join(pressed)}; STOPPED before '{c}': the window in front changed to {h.foreground()[0]}",
                                   "thought": p["thought"], "desc": p["desc"], "timing": p["timing"]})
                s["pending"] = None; save(s); print("sequence stopped: window changed"); return
            pressed.append(c)
            h.press(c); time.sleep(0.12); expect = h.last_input_tick()
        result = "pressed " + " then ".join(seq)
    elif tool == "scroll":
        hw = ctypes.windll.user32.GetForegroundWindow(); r = ctypes.wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hw, ctypes.byref(r))
        ctypes.windll.user32.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2); time.sleep(0.05)
        n = int(act.get("amount", 5)); d = -120 if act.get("direction", "down") == "down" else 120
        for _ in range(n):
            h.send(h.mouse_event(0x0800, ctypes.c_ulong(d & 0xFFFFFFFF).value)); time.sleep(0.04)
        result = f"scrolled {act.get('direction', 'down')} {n}"
    elif tool in ("read_text", "look"):
        if blocked_fg():
            result = "refused: the window in front is a protected app"
        else:
            full_now = h.grab()[0]
            try:
                result = read_text(full_now) if tool == "read_text" else "answer: " + look(full_now, act.get("question", ""))
            except Exception as e:  # network or OCR failure: tell the brain instead of stopping
                result = f"{tool} failed ({type(e).__name__}); try read_text or another way"
        s["steps"].append({"action": {k: v for k, v in act.items() if not k.startswith("_")}, "result": result,
                           "thought": p["thought"], "desc": p["desc"], "timing": p["timing"]})
        s["pending"] = None; save(s); print(result[:300].replace("\n", " | ")); return
    elif tool == "wait":
        time.sleep(1.5); result = "waited"
    else:
        result = "finished"
    settle = wait_stable(4.0 if tool == "open_app" else 2.0)
    after = h.grab()[1].convert("L")
    diff = ImageChops.difference(before, after).point(lambda v: 255 if v > 40 else 0)
    changed_px = diff.histogram()[255]  # 1920-wide image; a few typed characters already change >100 px
    result += f"; screen changed: {'yes' if changed_px > 60 else 'NO'}"
    if tool == "click":
        try:
            import uia_text
            result += f"; element under pointer: {uia_text.element_at(act['_px'], act['_py'])}"
        except Exception:
            pass
    s["steps"].append({"action": {k: v for k, v in act.items() if not k.startswith("_")}, "result": result,
                       "thought": p["thought"], "desc": p["desc"], "timing": {**p["timing"], "settle_s": settle}, "_eval": eval_runs})
    s["pending"] = None; save(s)
    print(result, "| settle", settle, "s | on", proc, "|", title)


def cmd_say(text):
    s = load()
    s["steps"].append({"action": {"tool": "user_message", "text": text}, "result": "NEW INSTRUCTION from the user; it overrides the task where they conflict",
                       "thought": "", "desc": "", "timing": {}})
    save(s); print("user message added")


def cmd_reject(why):
    s = load(); p = s["pending"]
    s["steps"].append({"action": {k: v for k, v in p["action"].items() if not k.startswith("_")},
                       "result": f"NOT EXECUTED: {why}", "thought": p["thought"], "desc": p["desc"], "timing": p["timing"]})
    s["pending"] = None; save(s); print("rejected")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    c = sys.argv[1]
    if c == "new":
        cmd_new(sys.argv[2], "--ocr" in sys.argv)
    elif c == "propose":
        cmd_propose()
    elif c == "exec":
        cmd_exec()
    elif c == "say":
        cmd_say(sys.argv[2])
    elif c == "reject":
        cmd_reject(sys.argv[2])
    elif c == "log":
        for st in load()["steps"]:
            print(json.dumps({"a": st["action"], "r": st["result"], "t": st["timing"]}, ensure_ascii=False))
