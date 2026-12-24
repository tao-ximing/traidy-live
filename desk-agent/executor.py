"""Runs one action on the desktop with every guard checked right before input.

run(act, ctx) -> result text. Raises Brake(reason) when the task must stop for a person to look,
and Paused when someone else used the keyboard or mouse.
ctx: watcher, ocr, allow (compiled regex), shop (bool), expect_tick (list of one int, refreshed after our own input).
"""
import ctypes
import json
import os
import re
import time

import brain_step as b
import uia_elements as ue
import window_place
import apps
import protect
import input_guard as ig
import holo_step as h
from senses import changed_pixels

OBSERVE = {"read_text", "look", "find_text", "wait_for"}
ENDS_BATCH = {"read_text", "look", "ask_user", "open_app", "open_url", "done"}
OPENERS = ("open_app", "open_url")
URL_OK = re.compile(r"^(https?://[^\s]+|steam://(rungameid|run|open|nav)/[\w/]+)$", re.I)
HOLD_S = 0.05 if protect.PERSONAL else 0.0   # games read input once per frame; a press and release in one instant can go unseen
SHOP_WORDS = re.compile(r"cart|checkout|check out|place order|sign in|log in|login|sign up|register|"
                        r"购物车|结算|下单|支付|登录|注册", re.I)
# words that are a purchase only on a button-like control, not inside an article title or link ("What keyboard should I buy?")
SHOP_BUTTON_WORDS = re.compile(r"\bbuy\b|purchase|\bpay\b|account|购买", re.I)


def shopping(act, names=()):
    """True when the action looks like buying, signing in or opening an account. `names` are the live UIA names
    of the control the action will really hit (the element a ref resolves to, the element under the point)."""
    a = {k: v for k, v in public(act).items() if k != "expect"}
    if SHOP_WORDS.search(json.dumps(a, ensure_ascii=False)) or any(SHOP_WORDS.search(n) for n in names):
        return True
    for v in [str(a.get(k, "")) for k in ("target", "label", "text", "name")] + list(names):
        if SHOP_BUTTON_WORDS.search(v) and len(v.split()) <= 4:
            return True
    return False


SAVE_NAMES = re.compile(r"^(save|save as|save as\.\.\.|save changes|保存|另存为|另存为\.\.\.)$", re.I)
SAVE_KEYS = re.compile(r"(^|[,;\n])\s*(ctrl\+s|ctrl\+shift\+s|shift\+ctrl\+s|f12)\s*($|[,;\n])", re.I)
START_PROCS = ("startmenuexperiencehost.exe", "searchhost.exe")


class Brake(Exception):
    pass


class Paused(Exception):
    pass


class Stale(Exception):
    """A point refers to an image that no longer matches the screen; nothing was done."""


class CloseHeld(Exception):
    """A click turned out to hit a Close button while no review has happened yet; nothing was done."""


class Unknown(Exception):
    """Input may have gone out but its result is not known (a timed-out UI Automation call); stop and look."""


def public(act):
    return {k: v for k, v in act.items() if not k.startswith("_")}


def key_sequence(keys):
    seq = [c.strip() for c in re.split(r"[\n,;]+", keys) if c.strip()]
    for c in seq:  # validate everything before the first key goes out
        [h.vk_of(k) for k in c.replace(" ", "").split("+")]
    return seq


def validate_batch(actions):
    """Reject the whole batch before any input when an action is malformed."""
    for a in actions:
        if not isinstance(a, dict):
            return f"an action is not an object: {a!r}"
        t = a.get("tool")
        if not isinstance(t, str):
            return f"tool must be a string, got {t!r}"
        for k in ("keys", "text", "name", "url", "option", "ref", "query", "target", "label", "summary", "question", "modifier", "direction"):
            if k in a and a[k] is not None and not isinstance(a[k], str):
                return f"{t}: {k} must be a string, got {type(a[k]).__name__}"
        for k, lo, hi in (("clicks", 1, 3), ("amount", 1, 30)):
            if k in a and a[k] is not None and not (isinstance(a[k], int) and not isinstance(a[k], bool) and lo <= a[k] <= hi):
                return f"{t}: {k} must be a whole number from {lo} to {hi}"
        if t == "invalid":
            return f"an action has no \"tool\" field: {a.get('raw')}"
        if t not in {"wait_for", "find_text", "open_app", "open_url", "click", "drag", "select", "type", "key", "scroll", "read_text", "look", "ask_user", "wait", "done"}:
            return f"unknown tool {t!r}"
        if t == "drag" and not drag_points(a):
            return "drag needs point and to, each [y, x] from 0 to 1000 on the image"
        if t == "key":
            if not str(a.get("keys", "")).strip():
                return 'key action without "keys"'
            try:
                key_sequence(a.get("keys", ""))
            except ValueError as e:
                return f"invalid keys {a.get('keys')!r} ({e})"
        if t == "click" and not a.get("target") and not point_of(a) and not a.get("ref"):
            return "click without ref, target or point"
        if t == "type":
            bad = sorted({hex(ord(c)) for c in a.get("text") or "" if (ord(c) < 32 and c not in "\n\t") or 0x7f <= ord(c) <= 0x9f})
            if bad:
                return (f"type text contains control characters {bad}: type only writes text (\\n = Enter, \\t = Tab); "
                        "press arrow keys and shortcuts with a key action")
        if t == "wait_for" and not (a.get("text") or "").strip():
            return "wait_for needs text"
        if t == "wait_for" and "timeout" in a and not (isinstance(a["timeout"], (int, float)) and 0 < a["timeout"] <= 10):
            return "wait_for timeout must be a number of seconds from 0 to 10"
        if t == "select" and not (a.get("ref") and (a.get("option") or "").strip()):
            return "select needs ref and option"
        if t == "open_url" and not (protect.PERSONAL and URL_OK.match(a.get("url") or "")):
            return f"open_url needs an https:// address or steam://rungameid/<id>, got {a.get('url')!r}"
        if t == "open_app" and not apps.valid_name(a.get("name") or ""):
            return f"open_app needs a plain app name (letters, digits, spaces; at most 40 characters), got {a.get('name')!r}"
    return None


def check_input(ctx):
    """Stop when the person takes control: a key or a mouse button held (Opensky's rule; moving the mouse is not
    taking over, the agent borrows the pointer only for the click). The poll in input_guard latches what it saw
    since the baseline; this also looks right now, unless our own input is going out."""
    if not ig.healthy():
        raise Brake("the takeover check is not running, so a person's input could go unnoticed")
    if ig.physical_count() != ctx["phys_base"][0]:
        raise Paused(f"you took control ({ig.last_physical()[1] or 'input'})")
    if not ig._m.own_now() and (ig.typing() or ig.pressing()) and not ig.talking_to_us():
        raise Paused("you took control (" + ("keyboard" if ig.typing() else "mouse button") + ")")


def input_ok(ctx):
    try:
        check_input(ctx)
        return True
    except Paused:
        return False


def mark_own_input(ctx):
    """Kept for callers; the takeover poll ignores the agent's own input by itself."""


def point_of(act):
    """The brain's point as (y, x) in 0-1000 of its image; accepts [y, x], {"y":..,"x":..} or "y,x"."""
    p = act.get("point")
    if isinstance(p, str):
        p = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", p)[:2]]
    if isinstance(p, dict):
        p = [p.get("y"), p.get("x")]
    if isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p) \
            and all(0 <= v <= 1000 for v in p):
        return float(p[0]), float(p[1])
    return None


CLOSE_NAMES = re.compile(r"^(close|close window|关闭|关闭窗口|×|✕)$", re.I)


def is_close(act, ctx, names=()):
    """Closing a window: alt+f4 / ctrl+w, or a click on a button named Close (the title bar X), known from the ref,
    the label, or the live names of the control under the point."""
    if act["tool"] == "key":
        keys = (act.get("keys") or "").lower().replace(" ", "")
        return "alt+f4" in keys or "ctrl+w" in keys
    if act["tool"] == "click":
        el = ctx.get("elements", {}).get(str(act.get("ref", "")))
        cand = [el["name"]] if el and el["type"] in ("button", "splitbutton") else []
        cand += [str(act.get("label") or "")] if not el else []
        return any(CLOSE_NAMES.match(n.strip()) for n in list(cand) + list(names))
    return False


def by_ref(act, ctx):
    """The live rect of the element a ref named in the last observation, found again now; Stale when gone."""
    sig = ctx.get("elements", {}).get(str(act["ref"]))
    if not sig:
        raise Stale(f"there is no element {act['ref']!r} in the latest [elements]; use a ref from the newest list")
    hwnd = ctx.get("elements_hwnd")
    if not hwnd or ctypes.windll.user32.GetForegroundWindow() != hwnd:
        raise Stale("the window in front is not the one the [elements] list was read from; look at the new list")
    if protect.is_protected(hwnd):
        raise Refused("the window the refs belong to is protected")
    rect = ue.resolve(sig, hwnd)
    if not rect:
        raise Stale(f"{sig['type']} {sig['name']!r} ({act['ref']}) is no longer where it was; look at the new [elements]")
    return sig, rect


def frame_point(yx, ctx):
    """Screen pixel of a (y, x) 0-1000 point on the image the brain was given; Stale when that window moved."""
    frame = ctx.get("frame")
    if not frame:
        raise Stale("there is no image to point at; look at the window first")
    hw = ctypes.windll.user32.GetForegroundWindow(); r = ctypes.wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hw, ctypes.byref(r))
    if hw != frame["hwnd"] or (r.left, r.top, r.right, r.bottom) != frame["win"]:
        raise Stale("the window moved or changed since the image you pointed at; look at the new image and point again")
    x0, y0, w, h_ = frame["crop"]
    return round(x0 + yx[1] / 1000 * w), round(y0 + yx[0] / 1000 * h_)


def drag_points(act):
    """(start, end) as (y, x) 0-1000 points, or None when either is missing or malformed."""
    start, end = point_of(act), point_of({"point": act.get("to")})
    return (start, end) if start and end else None


def place_click(act, ctx):
    """A ref from [elements] first, then an exact OCR text match, then the brain's own point, then Holo."""
    if act.get("ref"):
        _, r = by_ref(act, ctx)
        return (r[0] + r[2]) // 2, (r[1] + r[3]) // 2, "ref"
    pt = ctx["ocr"].match(act.get("label") or "")
    if pt:
        return pt[0], pt[1], "ocr"
    yx = point_of(act)
    if yx and ctx.get("frame"):
        return (*frame_point(yx, ctx), "point")
    full, small = ctx["watcher"].latest()
    g = b.ground(small, act["target"])
    return round(g["x"] / 1000 * full.width), round(g["y"] / 1000 * full.height), "holo"


READONLY_WORDS = re.compile(r"%|scale|缩放|dropdown|combo|toggle|switch|开关|slider|apply|应用|reset|重置|uninstall|卸载", re.I)


STATEFUL_TYPES = {"checkbox", "combobox", "radio", "slider", "spinner", "toggle", "splitbutton", "edit"}


def check_readonly(act, ctx, names=(), types=()):
    if not ctx.get("readonly"):
        return
    if act["tool"] in ("type", "select", "drag"):
        raise Refused(f"read-only task: {act['tool']} is not allowed")
    if act["tool"] == "click" and (READONLY_WORDS.search(f"{act.get('target', '')} {act.get('label', '')}")
                                   or any(READONLY_WORDS.search(n) for n in names)
                                   or any(t in STATEFUL_TYPES for t in types)):
        raise Refused("read-only task: this looks like changing a setting: " + json.dumps(public(act), ensure_ascii=False)
                    + (f" (control: {', '.join(types)} {names[:1]})" if names or types else ""))
    if act["tool"] == "key" and any(k in act.get("keys", "").lower() for k in ("space", "enter", "delete", "del")) \
            and not act.get("keys", "").lower().startswith("win"):
        raise Refused("read-only task: keys that can toggle or confirm a setting are not allowed")


def allowed_words(ctx):
    """The allowed-app words from --allow (excel|notepad|...), for checking a resolved app name."""
    return [re.sub(r"\.exe$", "", p.strip().lower()) for p in ctx["allow"].pattern.split("|") if p.strip() and "msedge" not in p]


def target_window(px=None, py=None):
    """(root hwnd, process, title) of what the input will hit: the window under the point, else the window in front."""
    u = ctypes.windll.user32
    hwnd = u.WindowFromPoint(ctypes.wintypes.POINT(px, py)) if px is not None else u.GetForegroundWindow()
    root = protect.root_of(hwnd) if hwnd else 0
    return root, protect.process_name(root) if root else "", h.title_of(root) if root else ""


def check_window(act, ctx, px=None, py=None):
    """Protection and allowed-app checks on the window the input will hit. Never reads UIA. Returns the root hwnd."""
    hwnd, proc, title = target_window(px, py)
    if title == "Program Manager":
        raise Refused("the target is the desktop")
    if protect.is_protected(hwnd):
        raise Refused(f"the target belongs to a protected or unidentified app ({proc or 'unknown'})")
    if act["tool"] not in OBSERVE and act["tool"] not in ("done", "ask_user", "wait") and not ctx["allow"].search(proc) \
            and proc not in START_PROCS:
        raise Refused(f"the target app {proc} is outside the allowed apps")
    return hwnd


def live_names(act, ctx, px, py, sig=None):
    """Names and types of the control the action really hits: the ref's element and the element under the point
    with two parents. Only called after check_window passed for that point."""
    names, types = [], []
    if sig:
        names.append(sig["name"]); types.append(sig["type"])
    if px is not None:
        info = ue.element_info_at(px, py)
        if info is None and (ctx["shop"] or ctx.get("readonly")) and not sig:
            raise Brake("could not identify the control under the point, and this task has a shop or read-only brake")
        for t, n in info or []:
            names.append(n); types.append(t)
    return [n for n in names if n], types


def check_target(act, ctx, px=None, py=None, names=(), types=()):
    check_readonly(act, ctx, names, types)
    if ctx["shop"] and shopping(act, names):
        raise Brake("shopping brake: " + json.dumps(public(act), ensure_ascii=False) + (f" (control: {names[:2]})" if names else ""))
    if act["tool"] == "key" and SAVE_KEYS.search(act.get("keys") or ""):
        raise Brake(f"saving files is not allowed ({act.get('keys')})")
    if act["tool"] == "click" and names and SAVE_NAMES.match(names[0].strip()):
        raise Brake(f"clicking {names[0]!r} would save a file")
    if act["tool"] in OPENERS:
        return None
    return check_window(act, ctx, px, py)


def eval_snapshot(ctx, step_no):
    """UIA text and a screenshot before a close or done; for scoring by a person, never shown to a model."""
    if protect.PERSONAL:
        return "not kept: live session"
    if b.blocked_fg():
        return "not read: a protected window is in front"
    try:
        import uia_text
        runs = uia_text.runs()
    except Exception as e:
        runs = f"uia failed: {type(e).__name__}"
    if not b.blocked_fg():
        ctx["watcher"].latest()[0].save(f"{b.RUNTIME}/eval_{step_no}.png")
    return runs


def raise_app_window(names, ctx):
    """Bring the launched app's own window to the front, as a person would from the taskbar, when Windows kept the
    previous window in front (it refuses a launch the foreground for focus-stealing reasons). Only an allowed,
    unprotected window whose title names the app. Returns whether it is now in front."""
    user32 = ctypes.windll.user32
    for hwnd, (proc, title) in protect.top_windows().items():
        if not any(n and n in (title or "").lower() for n in names):
            continue
        if protect.is_protected(hwnd) or not ctx.get("allow") or not ctx["allow"].search(proc or ""):
            continue
        fg = user32.GetForegroundWindow()
        ft = user32.GetWindowThreadProcessId(fg, None); me = ctypes.windll.kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(me, ft, True)   # SetForegroundWindow is refused unless attached to the current input
        try:
            user32.ShowWindow(hwnd, 6); user32.ShowWindow(hwnd, 9)   # minimize then restore: Windows activates a restored window
            user32.SetForegroundWindow(hwnd)
        finally:
            user32.AttachThreadInput(me, ft, False)
        time.sleep(0.3)
        return user32.GetForegroundWindow() == hwnd
    return False


def do_open_app(act, ctx):
    """Open the app or address, then make sure its window is on the monitor the brain sees."""
    result = launch_app(act, ctx) if act["tool"] == "open_app" else launch_url(act, ctx)
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    if hwnd and not protect.is_protected(hwnd) and ctx.get("allow") and ctx["allow"].search(h.process_of(hwnd) or "") \
            and window_place.bring_to_main_screen(hwnd):
        result += "; it had opened on another monitor and was moved to the main screen"
    return result


def launch_url(act, ctx):
    """The default browser (or Steam) opens the address; wait until a window or its title changes."""
    before = h.foreground()
    os.startfile(act["url"])
    t0 = time.time()
    while time.time() - t0 < 6.0 and h.foreground() == before and not ctx["interrupt"].is_set():
        time.sleep(0.1)
    return f"opened {act['url']}" + ("" if h.foreground() != before else "; nothing new came to the front within 6 s")


def launch_app(act, ctx):
    before = ctypes.windll.user32.GetForegroundWindow()
    name = act.get("name") or ""
    ok, msg = apps.launch(name, allowed=allowed_words(ctx) if ctx["shop"] else None)
    if msg.startswith("refused"):
        raise Brake(msg)
    if ok:   # wait for the app's window to come to the front (a launch by id returns at once)
        names = {name.lower(), *(m.lower() for m in re.findall(r"'([^']+)'", msg))}

        def in_front():
            now = ctypes.windll.user32.GetForegroundWindow()
            # a store app's frame window can be reused, so the handle alone may not change: its title tells
            return now != before or any(n and n in (h.title_of(now) or "").lower() for n in names)
        t0, raised = time.time(), False
        while time.time() - t0 < 6.0 and not in_front():
            if ctx["interrupt"].is_set():
                break
            if time.time() - t0 > 1.0 and raise_app_window(names, ctx):   # its window opened behind the one in front
                raised = True; break
            time.sleep(0.1)
        if raised:
            return msg + f"; its window opened behind another one and was brought to the front after {time.time() - t0:.1f} s"
        return msg + (f"; its window is in front after {time.time() - t0:.1f} s" if in_front()
                      else "; no new window came to the front within 6 s")
    if ctx["shop"]:
        raise Brake(f"open_app {name!r}: no sure match among the installed apps, and a browser test may not use Start search")
    if not apps.valid_name(name) or protect.protected_app_name(name):
        raise Brake(f"open_app {name!r} is not a plain, allowed app name")
    check_input(ctx)
    h.press("win"); time.sleep(0.8)   # not a sure match: Start search, which also knows localized names
    mark_own_input(ctx)
    start = h.foreground()[0]
    if start not in START_PROCS:
        raise Brake(f"Start did not take focus (foreground is {start}); nothing typed")
    check_input(ctx)
    h.type_text(name); mark_own_input(ctx); time.sleep(0.9)
    check_input(ctx)
    if h.foreground()[0] != start:
        raise Brake("focus left Start search before Enter")
    h.press("enter"); mark_own_input(ctx)
    t0 = time.time()
    while time.time() - t0 < 6.0 and h.foreground()[0] in START_PROCS:
        time.sleep(0.1)
    if protect.is_protected(ctypes.windll.user32.GetForegroundWindow()):
        if protect.PERSONAL:
            return f"opened {name!r}; it is view-only for you"
        raise Brake(f"Start search for {name!r} opened a protected app ({h.foreground()[0]}); stopped")
    return f"launched '{name}' via Start search"


def do_keys(act, ctx):
    seq = key_sequence(act.get("keys", ""))
    first = ctypes.windll.user32.GetForegroundWindow(); pressed = []
    for c in seq:
        check_input(ctx)
        if ctx["interrupt"].is_set() and pressed:
            return f"pressed {' then '.join(pressed)}; STOPPED before '{c}': the user spoke"
        if pressed and ctypes.windll.user32.GetForegroundWindow() != first:
            return f"pressed {' then '.join(pressed)}; STOPPED before '{c}': the window in front changed to {h.foreground()[0]}"
        h.press(c); pressed.append(c); time.sleep(0.1); mark_own_input(ctx)
    return "pressed " + " then ".join(seq)


def do_scroll(act, ctx, target_hwnd):
    r = ctypes.wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(target_hwnd, ctypes.byref(r))
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    n = act.get("amount") or 5; d = -120 if act.get("direction", "down") == "down" else 120
    done = [0]

    def wheel():
        for _ in range(n):
            pre_input(act, ctx, cx, cy, target_hwnd)   # the wheel goes to the window under the pointer: check that one
            h.send(h.mouse_event(0x0800, ctypes.c_ulong(d & 0xFFFFFFFF).value)); done[0] += 1; time.sleep(0.03)
    borrowed(cx, cy, lambda: pre_input(act, ctx, cx, cy, target_hwnd), wheel)
    return f"scrolled {act.get('direction', 'down')} {done[0]}"


def borrowed(px, py, check, act):
    """Borrow the person's pointer for one action and give it back (Opensky's Pointer.borrow)."""
    try:
        ig.borrow(px, py, check, act)
    except ig.TookControl as e:
        raise Paused(f"you took control ({e})")


def observe_tool(act, ctx):
    if b.blocked_fg():
        return "refused: the window in front is a protected app"
    try:
        if act["tool"] == "read_text":
            return ctx["ocr"].read_text()
        if act["tool"] == "wait_for":
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            settled = ctx["watcher"].settled_since()
            found, secs = ue.wait_for(hwnd, act["text"], float(act.get("timeout") or ue.WAIT_FOR_MAX),
                                      keep_going=lambda: input_ok(ctx) and not ctx["interrupt"].is_set()
                                      and ctypes.windll.user32.GetForegroundWindow() == hwnd, settled=settled)
            if found:
                return f"{act['text']!r} appeared after {secs} s"
            if not input_ok(ctx):
                raise Paused("someone used the keyboard or mouse")
            if settled():
                return f"NOT DONE: the screen changed and settled after {secs} s, but {act['text']!r} is not in this window; look at the new screen"
            return f"NOT DONE: {act['text']!r} did not appear within {secs} s (or the window changed); look at the screen"
        if act["tool"] == "find_text":
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            text, t0 = ue.document_text(hwnd), time.time()
            prev = None
            while (not text or len(text) != prev) and time.time() - t0 < 4 and input_ok(ctx) \
                    and ctypes.windll.user32.GetForegroundWindow() == hwnd:   # a loading page: wait until it stops growing
                prev = len(text) if text else None
                time.sleep(0.35); text = ue.document_text(hwnd)
            if not text:
                return "find_text: this window exposes no document text; use read_text"
            return ue.find_in_text(text, str(act.get("query", "")))
        return "answer: " + b.look(ctx["watcher"].latest()[0], act.get("question", ""))
    except (Paused, Brake):
        raise
    except Exception as e:  # network or OCR failure goes back to the brain
        return f"{act['tool']} failed ({type(e).__name__}); try another way"


def pre_input(act, ctx, px, py, target_hwnd):
    """The last check, right before input goes out: nobody touched the machine, and the input still lands on the
    window that was checked (under the point for a click, in front otherwise)."""
    check_input(ctx)
    if target_hwnd is None:
        return
    now, _, _ = target_window(px, py)
    if now != target_hwnd or protect.is_protected(now):
        raise Brake("the window under the input changed after it was checked; nothing was pressed")


def do_click(act, ctx, px, py, target_hwnd):
    clicks = act.get("clicks") or 1; mod = act.get("modifier") or "none"
    mvk = {"shift": 0x10, "ctrl": 0x11}.get(mod)
    done = [0]

    def press_buttons():
        if mvk:
            h.send(h.key_down_up(mvk, False))
        try:
            for i in range(clicks):
                pre_input(act, ctx, px, py, target_hwnd)   # again before every click of a double or triple click
                if HOLD_S:
                    h.send(h.mouse_event(0x0002))
                    try:
                        time.sleep(HOLD_S)
                    finally:
                        h.send(h.mouse_event(0x0004))
                else:
                    h.send(h.mouse_event(0x0002), h.mouse_event(0x0004))
                done[0] += 1; time.sleep(0.06)
        finally:
            if mvk:
                h.send(h.key_down_up(mvk, True))
    borrowed(px, py, lambda: pre_input(act, ctx, px, py, target_hwnd), press_buttons)
    return f"clicked x{done[0]}" + (f" with {mod}" if mod != "none" else "")


def do_drag(act, ctx, start, end, target_hwnd):
    """Press at start, move in small steps to end, release. The button is always released, and the pointer
    goes back to start so borrowing returns it to where the person left it."""
    u = ctypes.windll.user32
    (px, py), (qx, qy) = start, end

    def hold_and_move():
        pre_input(act, ctx, px, py, target_hwnd)
        h.send(h.mouse_event(0x0002))
        try:
            for i in range(1, 16):
                x, y = round(px + (qx - px) * i / 15), round(py + (qy - py) * i / 15)
                u.ClipCursor(ctypes.byref(ctypes.wintypes.RECT(x, y, x + 1, y + 1)))
                u.SetCursorPos(x, y)
                time.sleep(0.02)
            time.sleep(0.05)
        finally:
            h.send(h.mouse_event(0x0004))
            u.ClipCursor(None)
            u.SetCursorPos(px, py)
    borrowed(px, py, lambda: pre_input(act, ctx, px, py, target_hwnd), hold_and_move)
    return f"dragged from {list(point_of(act))} to {list(point_of({'point': act.get('to')}))}"


class Refused(Exception):
    """The input would land on a window it may not touch. Nothing was read or pressed; the task goes on, so the
    brain can see that (for example, its app already closed) and finish or try another way."""


def run(act, ctx, step_no):
    try:
        if protect.PERSONAL and act["tool"] in ("click", "drag", "select", "scroll"):
            import own_panel
            with own_panel.out_of_the_way():
                return _run(act, ctx, step_no)
        return _run(act, ctx, step_no)
    except Refused as e:
        if ctx.get("_input_sent"):
            raise Brake(f"{e}, after input had started")
        return f"NOT RUN: {e}; nothing was pressed. Look at what is in front now", {}


def _run(act, ctx, step_no):
    """Execute one action. Returns (result, extra) where extra may hold _eval and timing.
    ctx["_input_sent"] tells the caller, after an exception, whether input may already have gone out."""
    tool = act["tool"]; extra = {}
    ctx["_input_sent"] = False
    if tool in OBSERVE:
        return observe_tool(act, ctx), extra
    if tool in ("done", "ask_user"):  # touch nothing, so no target to check
        if tool == "done":
            extra["_eval"] = eval_snapshot(ctx, step_no)
        return ("finished" if tool == "done" else "asked"), extra
    px = py = None; sig = None
    try:
        if tool == "click":
            px, py, src = place_click(act, ctx)
            extra["ground"] = src
            if src == "ref":
                sig = ctx["elements"][str(act["ref"])]
        elif tool == "select":
            sig, r = by_ref(act, ctx)
            px, py = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        elif tool == "drag":
            start, end = drag_points(act)
            (px, py), (qx, qy) = frame_point(start, ctx), frame_point(end, ctx)
            extra["ground"] = "point"
    except Stale as e:
        return f"NOT RUN: {e}", extra
    names, types = [], []
    if px is not None:
        start_hwnd = check_window(act, ctx, px, py)   # protection first: no UIA read of a window we may not touch
        if tool == "drag" and check_window(act, ctx, qx, qy) != start_hwnd:
            raise Refused("a drag must start and end in the same window")
        names, types = live_names(act, ctx, px, py, sig)
    target_hwnd = check_target(act, ctx, px, py, names, types)
    closing = is_close(act, ctx, names)
    if closing and not ctx.get("reviewed", True):
        raise CloseHeld(f"this click hits {names[:1] or act.get('label')!r}, a Close button")
    if act.get("expect"):
        ctx["_expect_base"] = expect_baseline(act, ctx)
    if closing:
        extra["_eval"] = eval_snapshot(ctx, step_no)
    before = ctx["watcher"].latest()[1].convert("L")
    fg_before = ctypes.windll.user32.GetForegroundWindow()
    if tool in OPENERS:
        check_input(ctx); ctx["_input_sent"] = True
        result = do_open_app(act, ctx)
    else:
        pre_input(act, ctx, px, py, target_hwnd)
        ctx["_input_sent"] = True
        if tool == "click":
            result = do_click(act, ctx, px, py, target_hwnd) + f" ({extra['ground']})"
        elif tool == "drag":
            result = do_drag(act, ctx, (px, py), (qx, qy), target_hwnd)
        elif tool == "select":
            hwnd = ctx["elements_hwnd"]
            ok, msg = ue.select_option(sig, act["option"], hwnd, guard=lambda: input_ok(ctx) and
                                       ctypes.windll.user32.GetForegroundWindow() == hwnd)
            if ok is None:
                raise Unknown(msg)
            result = msg if ok else f"NOT DONE: {msg}"
        elif tool == "type":
            with ig.own():
                h.type_text(act["text"])
            result = "typed"
        elif tool == "key":
            result = do_keys(act, ctx)
        elif tool == "scroll":
            result = do_scroll(act, ctx, target_hwnd)
        else:
            time.sleep(1.0); result = "waited"
    mark_own_input(ctx)
    stale_expect = ctx.pop("_expect_base", False)
    extra["expect_stale"] = bool(act.get("expect") and stale_expect)
    if act.get("expect") and not stale_expect:   # wait for what the brain said it will see, not for a calm screen
        found, settle = wait_expect(act, ctx, max_s=8.0 if tool in OPENERS else 6.0)
        extra["expect_ok"] = found
    else:
        quick = (tool == "type" and "\n" not in act.get("text", "")) or tool == "key" and "enter" not in (act.get("keys") or "").lower()
        settle = ctx["watcher"].wait_calm(max_s=4.0 if tool in OPENERS else (0.8 if quick else 2.0))
    after = ctx["watcher"].latest()[1].convert("L")
    moved = changed_pixels(before, after) if before.size == after.size else 999
    result += f"; screen changed: {'yes' if moved > 60 else 'NO'}"
    if act.get("expect") and stale_expect:
        result += f"; expected {act['expect']!r} was already visible before the action, so it proves nothing (waited for a calm screen instead)"
    elif act.get("expect"):
        result += (f"; expected {act['expect']!r}: seen after {settle} s" if extra.get("expect_ok")
                   else f"; expected {act['expect']!r}: NOT seen within {settle} s")
    if tool == "click":
        hw, _, _ = target_window(px, py)
        if not protect.is_protected(hw):   # never describe what a protected window shows under the old point
            info = ue.element_info_at(px, py)
            if info:
                result += f"; element under pointer: {info[0][0]} {info[0][1][:60]!r}"
    extra["settle_s"] = settle
    extra["window_changed"] = ctypes.windll.user32.GetForegroundWindow() != fg_before
    return result, extra


def looping(act, steps):
    """True when the brain is stuck: the same action ran 3 times in the last 8 (12 for scroll) without
    changing the screen, or 4 times in a row. Repeating a useful action (enter, ctrl+l) is not a loop."""
    if act["tool"] in OBSERVE or act["tool"] in ("done", "ask_user", "wait"):
        return False
    sig = json.dumps(public(act), sort_keys=True)
    same = [s for s in steps[-(12 if act["tool"] == "scroll" else 8):] if json.dumps(s["action"], sort_keys=True) == sig]
    idle = [s for s in same if "screen changed: NO" in s["result"] or s["result"].startswith("NOT RUN")]
    in_row = 0
    for s in reversed(steps):
        if json.dumps(s["action"], sort_keys=True) != sig:
            break
        in_row += 1
    return len(idle) >= 3 or in_row >= 4


def visible_text(ctx, typed="", cached=False):
    """Window title plus OCR of the window in front, normalized, without lines that only echo what was typed."""
    echo = b.norm(typed)
    parts = [b.norm(h.foreground()[1])]
    try:
        res = (ctx["ocr"].lines() if cached else None) or ctx["ocr"].ocr_now(ctx["watcher"].latest()[0])
    except Exception:
        res = None
    for l in (res[2] if res else []):
        t = b.norm(l["text"])
        if echo and t and (t in echo or echo in t):
            continue
        parts.append(t)
    return " ".join(parts)


def expect_baseline(act, ctx):
    """True when the expected text is already visible before the action, so seeing it later proves nothing."""
    return b.norm(act["expect"]) in visible_text(ctx, act.get("text", ""), cached=True)


def wait_expect(act, ctx, max_s=6.0):
    """Poll until the expected text is visible; returns (found, seconds). Stops early when the user speaks."""
    want = b.norm(act["expect"])
    t0 = time.time()
    time.sleep(0.15)
    while time.time() - t0 < max_s:
        if ctx["interrupt"].is_set():
            break
        if want in visible_text(ctx, act.get("text", "")):
            return True, round(time.time() - t0, 2)
        time.sleep(0.25)
        if time.time() - t0 > 1.5 and ctx["watcher"].calm >= 6:   # about 1.2 s without change: it is not coming
            break
    return False, round(time.time() - t0, 2)
