"""Throwaway human-reviewed step runner for testing Holo 3.1 multi-step ability.

Not a harness: every action is proposed, reviewed by a person (Claude), then executed
by a separate command. Nothing runs automatically.

  python holo_step.py new "task"        start a session
  python holo_step.py propose [--fast]  screenshot -> model -> pending action + review images
  python holo_step.py exec              run the pending action (with a window guard)
  python holo_step.py reject "why"      drop the pending action, tell the model why
  python holo_step.py log               print the step log
"""
import base64, ctypes, io, json, os, sys, time
from ctypes import wintypes
import requests
from PIL import Image, ImageDraw, ImageGrab

ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels for grab and cursor alike

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime")); os.makedirs(RUNTIME, exist_ok=True)
SESSION = os.path.join(RUNTIME, "session.json")
URL = os.environ.get("HOLO_URL", "http://127.0.0.1:18090/v1/chat/completions")
MAX_SIDE = 1920
from protect import BLOCKED_PROCESSES  # noqa: E402  (one policy for the whole harness)

TOOLS = [
    {"type": "object", "description": "Click once at (x, y)", "properties": {
        "tool_name": {"const": "click"}, "element": {"type": "string", "description": "Detailed description of the target UI element"},
        "x": {"type": "integer", "description": "X coordinate as integer in [0, 1000]"},
        "y": {"type": "integer", "description": "Y coordinate as integer in [0, 1000]"}},
     "required": ["tool_name", "element", "x", "y"]},
    {"type": "object", "description": "Double-click at (x, y), e.g. to open a file or select a word", "properties": {
        "tool_name": {"const": "double_click"}, "element": {"type": "string"},
        "x": {"type": "integer", "description": "X coordinate as integer in [0, 1000]"},
        "y": {"type": "integer", "description": "Y coordinate as integer in [0, 1000]"}},
     "required": ["tool_name", "element", "x", "y"]},
    {"type": "object", "description": "Type text into the currently focused element without clicking first. Use \\n for a new line.", "properties": {
        "tool_name": {"const": "write"}, "content": {"type": "string"},
        "press_enter": {"type": "boolean", "description": "Whether to press Enter after typing"}},
     "required": ["tool_name", "content"]},
    {"type": "object", "description": "Press a key or key combination, e.g. enter, esc, ctrl+a, ctrl+b, alt+f4, win", "properties": {
        "tool_name": {"const": "key"}, "keys": {"type": "string"}},
     "required": ["tool_name", "keys"]},
    {"type": "object", "description": "Scroll the window under the mouse by about three quarters of a screen", "properties": {
        "tool_name": {"const": "scroll"}, "direction": {"enum": ["up", "down"]}},
     "required": ["tool_name", "direction"]},
    {"type": "object", "description": "Wait about two seconds for the screen to settle", "properties": {
        "tool_name": {"const": "wait"}}, "required": ["tool_name"]},
    {"type": "object", "description": "Finish the task and report the result", "properties": {
        "tool_name": {"const": "answer"}, "content": {"type": "string"}},
     "required": ["tool_name", "content"]},
]
FULL = {"type": "object", "properties": {
    "note": {"type": ["string", "null"], "description": "Task-relevant information from the previous observation, null if nothing new."},
    "thought": {"type": "string", "description": "Reasoning about next steps"},
    "tool_call": {"oneOf": TOOLS}}, "required": ["note", "thought", "tool_call"]}
FAST = {"type": "object", "properties": {"tool_call": {"oneOf": TOOLS}}, "required": ["tool_call"]}
INTRO = ("You are a computer-use agent operating a Windows 11 desktop with a mouse and keyboard. "
         "Each turn you see the current screen and return exactly one next action. "
         "Check the screen to confirm each step worked before moving on. "
         "When the whole task is done, call answer. "
         "On Windows 11 the window close button can keep unsaved text for next time; to close a document "
         "without saving, press ctrl+w and choose Don't save in the prompt that appears.")


def system_prompt(schema):
    return INTRO + "\n\n<output_format>\n```json\n" + json.dumps(schema) + "\n```\n</output_format>"


def load():
    with open(SESSION, encoding="utf-8") as f:
        return json.load(f)


def save(s):
    with open(SESSION, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False)


def trim_images(messages, n=3):
    seen = 0
    out = []
    for msg in reversed(messages):
        if msg["role"] == "user" and isinstance(msg["content"], list):
            chunks = []
            for c in msg["content"]:
                if c.get("type") == "image_url":
                    seen += 1
                    if seen > n:
                        c = {"type": "text", "text": "[screenshot evicted]"}
                chunks.append(c)
            msg = {**msg, "content": chunks}
        out.append(msg)
    return list(reversed(out))


def grab():
    full = ImageGrab.grab().convert("RGB")
    scale = min(1.0, MAX_SIDE / max(full.size))
    small = full.resize((round(full.width * scale), round(full.height * scale)), Image.LANCZOS)
    return full, small


# ---------- window guard ----------
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def process_of(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)
    if not h:
        return "?"
    buf = ctypes.create_unicode_buffer(512)
    size = wintypes.DWORD(512)
    kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(h)
    return os.path.basename(buf.value).lower()


def title_of(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def window_at(px, py):
    hwnd = user32.WindowFromPoint(wintypes.POINT(px, py))
    root = user32.GetAncestor(hwnd, 2)
    return process_of(root), title_of(root)


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def last_input_tick():
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


def foreground():
    hwnd = user32.GetForegroundWindow()
    return process_of(hwnd), title_of(hwnd)


# ---------- input ----------
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def send(*inputs):
    import input_guard   # the takeover poll must not read our own keys as the person's
    input_guard.note_own_input()
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    input_guard.note_own_input()


def key_event(vk=0, scan=0, flags=0):
    return INPUT(1, _U(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def mouse_event(flags, data=0):
    return INPUT(0, _U(mi=MOUSEINPUT(0, 0, data, flags, 0, 0)))


VK = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "enter": 0x0D, "return": 0x0D,
      "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "space": 0x20,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "f2": 0x71, "f4": 0x73, "f5": 0x74}


def vk_of(name):
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    if len(name) == 1 and name.isalnum():
        return ord(name.upper())
    raise ValueError(f"unknown key {name!r}")


EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}  # nav keys, ins/del, win


def key_down_up(vk, up):
    # Navigation keys must carry the extended flag, or Windows treats them as numpad keys and
    # (with NumLock on) Shift+End moves without selecting.
    flags = (2 if up else 0) | (1 if vk in EXTENDED_VKS else 0)
    return key_event(vk, user32.MapVirtualKeyW(vk, 0), flags)


def press(keys):
    vks = [vk_of(k) for k in keys.replace(" ", "").split("+")]
    send(*[key_down_up(v, False) for v in vks])
    time.sleep(0.03)
    send(*[key_down_up(v, True) for v in reversed(vks)])


def type_text(text):
    for ch in text:
        if ch == "\n":
            press("enter")
        elif ch == "\t":
            press("tab")
        else:
            code = ord(ch)
            send(key_event(0, code, 4), key_event(0, code, 4 | 2))
        time.sleep(0.01)


def click_at(px, py, double=False):
    user32.SetCursorPos(px, py)
    time.sleep(0.05)
    for _ in range(2 if double else 1):
        send(mouse_event(0x0002), mouse_event(0x0004))
        time.sleep(0.06)


# ---------- commands ----------
def cmd_new(task):
    save({"task": task, "messages": [], "pending": None, "log": [], "step": 0})
    print("new session:", task)


def cmd_propose(fast):
    s = load()
    if s["pending"]:
        sys.exit("a pending action exists: exec or reject it first")
    schema = FAST if fast else FULL
    full, small = grab()
    buf = io.BytesIO(); small.save(buf, "PNG")
    obs = {"role": "user", "content": [
        {"type": "text", "text": "<observation>\n"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}},
        {"type": "text", "text": "\n</observation>"}]}
    history = s["messages"] + [obs]
    history = trim_images(history)
    messages = [{"role": "system", "content": system_prompt(schema)}, {"role": "user", "content": s["task"]}] + history
    body = {"messages": messages, "temperature": 0.0 if fast else float(os.environ.get("HOLO_TEMP", "0.8")), "max_tokens": 2048,
            "response_format": {"type": "json_schema", "json_schema": {"name": "step", "schema": schema}},
            "chat_template_kwargs": {"enable_thinking": not fast}}
    t0 = time.perf_counter()
    r = requests.post(URL, json=body, timeout=300)
    wall = time.perf_counter() - t0
    r.raise_for_status()
    data = r.json()
    msg = data["choices"][0]["message"]
    t = data.get("timings", {})
    step = json.loads(msg["content"])
    tc = step["tool_call"]
    s["step"] += 1
    s["messages"] = history + [{"role": "assistant", "content": json.dumps(step, ensure_ascii=False)}]
    info = {"step": s["step"], "wall": round(wall, 2), "prompt_n": t.get("prompt_n"), "prompt_ms": round(t.get("prompt_ms", 0)),
            "gen_n": t.get("predicted_n"), "gen_ms": round(t.get("predicted_ms", 0)), "action": tc}
    print(json.dumps(info, ensure_ascii=False))
    if step.get("thought"):
        print("thought:", step["thought"])
    if step.get("note"):
        print("note:", step["note"])
    if "x" in tc:
        px, py = round(tc["x"] / 1000 * full.width), round(tc["y"] / 1000 * full.height)
        proc, title = window_at(px, py)
        tc["_px"], tc["_py"] = px, py
        print(f"target pixel ({px},{py}) on window: {proc} | {title}")
        crop = full.crop((max(0, px - 220), max(0, py - 160), px + 220, py + 160))
        d = ImageDraw.Draw(crop)
        cx, cy = px - max(0, px - 220), py - max(0, py - 160)
        d.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], outline=(255, 0, 0), width=3)
        crop.save(os.path.join(RUNTIME, "review_zoom.png"))
        ov = small.copy(); dd = ImageDraw.Draw(ov)
        sx, sy = tc["x"] / 1000 * ov.width, tc["y"] / 1000 * ov.height
        dd.ellipse([sx - 14, sy - 14, sx + 14, sy + 14], outline=(255, 0, 0), width=4)
        ov.resize((ov.width * 2 // 3, ov.height * 2 // 3)).save(os.path.join(RUNTIME, "review.png"))
    else:
        small.resize((small.width * 2 // 3, small.height * 2 // 3)).save(os.path.join(RUNTIME, "review.png"))
        print("foreground:", *foreground())
    tc["_input_tick"] = last_input_tick()
    s["pending"] = tc
    s["log"].append(info)
    save(s)


def cmd_exec():
    s = load()
    tc = s["pending"]
    if not tc:
        sys.exit("nothing pending")
    name = tc["tool_name"]
    if last_input_tick() != tc["_input_tick"]:
        sys.exit("REFUSED: someone used the keyboard or mouse after the proposal. Propose again.")
    if "_px" in tc:
        proc, title = window_at(tc["_px"], tc["_py"])
    else:
        proc, title = foreground()
    if proc in BLOCKED_PROCESSES:
        sys.exit(f"REFUSED: target window belongs to {proc} ({title})")
    if name in ("click", "double_click"):
        try:
            import uia_text
            hit = uia_text.element_at(tc["_px"], tc["_py"])
        except Exception as e:  # accessibility info is a hint, never a reason to skip the check above
            hit = f"unknown ({type(e).__name__})"
        click_at(tc["_px"], tc["_py"], double=name == "double_click")
        result = f"{name} done. The element under the pointer was: {hit}"
    elif name == "write":
        type_text(tc["content"])
        if tc.get("press_enter"):
            press("enter")
        result = "typed"
    elif name == "key":
        press(tc["keys"])
        result = f"pressed {tc['keys']}"
    elif name == "scroll":
        send(mouse_event(0x0800, ctypes.c_uint32(-600 if tc["direction"] == "down" else 600).value))
        result = "scrolled"
    elif name == "wait":
        result = "waited"
    elif name == "answer":
        result = "answered"
    else:
        sys.exit(f"unknown tool {name}")
    time.sleep(1.2 if name != "wait" else 2.0)
    s["messages"].append({"role": "user", "content": f'<tool_output tool="{name}">\n{result}\n</tool_output>'})
    s["log"][-1]["executed"] = True
    s["pending"] = None
    save(s)
    print(result, "| on", proc, "|", title)


def cmd_reject(why):
    s = load()
    name = s["pending"]["tool_name"]
    s["messages"].append({"role": "user", "content": f'<tool_output tool="{name}">\nNot executed: {why}\n</tool_output>'})
    s["log"][-1]["rejected"] = why
    s["pending"] = None
    save(s)
    print("rejected")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "new":
        cmd_new(sys.argv[2])
    elif cmd == "propose":
        cmd_propose("--fast" in sys.argv)
    elif cmd == "exec":
        cmd_exec()
    elif cmd == "reject":
        cmd_reject(sys.argv[2])
    elif cmd == "log":
        for e in load()["log"]:
            print(json.dumps(e, ensure_ascii=False))
