"""The interactive elements of the window in front, read through UI Automation in one cached call.

elements(hwnd)  -> list of {"ref", "type", "name", "rect": (l, t, r, b), "value", "state"}, top to bottom
resolve(sig, hwnd) -> the live rect of the element a ref named, found again by type + name near its old place,
                      or None when it is gone or ambiguous (the caller must then not act)

Generic: works for any app that exposes UIA, including web pages in Edge and Chrome. No app-specific code.
"""
import ctypes
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import comtypes  # noqa: E402
import comtypes.client  # noqa: E402

UIA = comtypes.client.GetModule("UIAutomationCore.dll")

P_RECT, P_TYPE, P_NAME, P_ENABLED, P_OFFSCREEN, P_CONTROL = 30001, 30003, 30005, 30010, 30022, 30017
P_VALUE, P_EXPAND, P_TOGGLE, P_SELECTED, P_AUTOID = 30045, 30070, 30086, 30079, 30011
TYPES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50007: "listitem",
         50011: "menuitem", 50013: "radio", 50019: "tab", 50024: "treeitem", 50029: "dataitem", 50031: "splitbutton",
         50026: "group"}
INTERACTIVE = {k for k in TYPES if k != 50026}
SCOPE_DESCENDANTS = 4
_local = threading.local()


def _auto():
    a = getattr(_local, "auto", None)
    if a is None:
        comtypes.CoInitialize()
        a = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
        _local.auto = a
    return a


def _walk(hwnd):
    auto = _auto()
    root = auto.ElementFromHandle(hwnd)
    cr = auto.CreateCacheRequest()
    for p in (P_RECT, P_TYPE, P_NAME, P_ENABLED, P_OFFSCREEN, P_VALUE, P_EXPAND, P_TOGGLE, P_SELECTED, P_AUTOID):
        cr.AddProperty(p)
    cond = auto.CreateAndCondition(auto.CreatePropertyCondition(P_CONTROL, True),
                                   auto.CreatePropertyCondition(P_OFFSCREEN, False))
    found = root.FindAllBuildCache(SCOPE_DESCENDANTS, cond, cr)
    wr = ctypes.wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(wr))
    out = []
    for i in range(found.Length if found else 0):
        e = found.GetElement(i)
        ct = e.CachedControlType
        if ct not in INTERACTIVE:
            continue
        b = e.CachedBoundingRectangle
        rect = (b.left, b.top, b.right, b.bottom)
        if rect[2] - rect[0] < 4 or rect[3] - rect[1] < 4:
            continue
        cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        if not (wr.left <= cx < wr.right and wr.top <= cy < wr.bottom):
            continue
        name = (e.CachedName or "").strip().replace("\n", " ")
        state = []
        try:
            if not e.CachedIsEnabled:
                state.append("disabled")
        except Exception:
            pass
        for prop, label in ((P_EXPAND, {0: "collapsed", 1: "expanded"}), (P_TOGGLE, {0: "off", 1: "on"})):
            try:
                v = e.GetCachedPropertyValue(prop)
                if isinstance(v, int) and v in label:
                    state.append(label[v])
            except Exception:
                pass
        try:
            if e.GetCachedPropertyValue(P_SELECTED) is True:
                state.append("selected")
        except Exception:
            pass
        try:
            value = e.GetCachedPropertyValue(P_VALUE)
            value = value.strip()[:60] if isinstance(value, str) else ""
        except Exception:
            value = ""
        if not name and not value and ct not in (50004, 50003):
            continue
        try:
            aid = e.GetCachedPropertyValue(P_AUTOID)
            aid = aid.strip()[:80] if isinstance(aid, str) else ""
        except Exception:
            aid = ""
        out.append({"type": TYPES[ct], "name": name[:80], "rect": rect, "value": value, "state": state, "aid": aid, "_el": e})
    out.sort(key=lambda d: (round(d["rect"][1] / 12), d["rect"][0]))
    return _dedupe(out)


def _inside(a, b):
    return a[0] >= b[0] - 2 and a[1] >= b[1] - 2 and a[2] <= b[2] + 2 and a[3] <= b[3] + 2


def _dedupe(els):
    """Drop a list item that only wraps a link or button with the same name (menus on web pages list both)."""
    keep = []
    for e in els:
        if e["type"] == "listitem" and any(o is not e and o["type"] in ("link", "button", "menuitem") and o["name"] == e["name"]
                                           and _inside(o["rect"], e["rect"]) for o in els):
            continue
        keep.append(e)
    return keep


TIMED_OUT = object()


def _with_timeout(fn, timeout, mark_timeout=False):
    """Run a read in a worker thread. A read that does not answer in time is abandoned (it only reads).
    With mark_timeout, returns TIMED_OUT instead of None so a caller can tell 'slow' from 'nothing'."""
    box = {}

    def work():
        try:
            box["v"] = fn()
        except Exception as e:  # a slow or broken provider must not stall the agent
            box["err"] = f"{type(e).__name__}: {e}"
    th = threading.Thread(target=work, daemon=True)
    th.start(); th.join(timeout)
    if th.is_alive() and mark_timeout:
        return TIMED_OUT
    return box.get("v")


def elements(hwnd, max_n=120, timeout=0.8):
    """The window must be given (the caller checked it is not protected); never falls back to the window in front."""
    if not hwnd:
        return []
    els = _with_timeout(lambda: _walk(hwnd), timeout) or []
    els = [{k: v for k, v in e.items() if k != "_el"} for e in els[:max_n]]   # COM objects stay in their thread
    for i, e in enumerate(els, 1):
        e["ref"] = f"e{i}"
    return els


def describe(els, frame):
    """One line per element for the brain: ref, type, name, value, state, centre as [y, x] in 0-1000 of the image
    it is sent with (frame = (x0, y0, w, h) of that image on the screen)."""
    x0, y0, w, h = frame
    lines = []
    for e in els:
        l, t, r, b = e["rect"]
        cy, cx = round(((t + b) / 2 - y0) / h * 1000), round(((l + r) / 2 - x0) / w * 1000)
        extra = (f" value={e['value']!r}" if e["value"] and e["value"] != e["name"] else "") + \
                (f" [{', '.join(e['state'])}]" if e["state"] else "")
        lines.append(f"{e['ref']} {e['type']} {e['name']!r}{extra} @[{cy},{cx}]")
    return "\n".join(lines)


def resolve(sig, hwnd, timeout=0.8):
    """Find the element again in a fresh read of the same window. None if gone, moved far or ambiguous."""
    e = find(sig, hwnd, timeout)
    return e["rect"] if e else None


def find(sig, hwnd, timeout=0.8):
    if not hwnd:
        return None
    return _match(sig, _with_timeout(lambda: _walk(hwnd), timeout))


MAX_MOVE = 120   # px: farther than this, the page changed under the ref; look again instead of guessing


def _match(sig, els):
    """Same type, name and automation id, near where it was. Gone, moved far, or two plausible candidates: None."""
    if not els:
        return None
    ox, oy = (sig["rect"][0] + sig["rect"][2]) / 2, (sig["rect"][1] + sig["rect"][3]) / 2
    same = [e for e in els if e["type"] == sig["type"] and e["name"] == sig["name"]
            and e.get("aid", "") == sig.get("aid", "")]
    if not same:
        return None
    dist = sorted((abs((e["rect"][0] + e["rect"][2]) / 2 - ox) + abs((e["rect"][1] + e["rect"][3]) / 2 - oy), i)
                  for i, e in enumerate(same))
    if dist[0][0] > MAX_MOVE:
        return None
    if len(dist) > 1 and dist[1][0] - dist[0][0] < 20 and dist[0][0] > 8:
        return None  # two equally plausible matches after the page moved: do not guess
    return same[dist[0][1]]


def element_info_at(px, py, timeout=0.6):
    """[(type, name)] of the control at the point and its two parents, or None when UIA does not answer.
    The caller must have checked that the window at the point is not protected."""
    def work():
        auto = _auto()
        el = auto.ElementFromPoint(UIA.tagPOINT(px, py))
        walker = auto.ControlViewWalker
        out = []
        for _ in range(3):
            if el is None:
                break
            out.append((TYPES.get(el.CurrentControlType, str(el.CurrentControlType)), (el.CurrentName or "").strip()[:80]))
            try:
                el = walker.GetParentElement(el)
            except Exception:
                break
        return out
    r = _with_timeout(work, timeout)
    return r if r else None


def _norm(t):
    return " ".join((t or "").lower().split())


def select_option(sig, option, hwnd, guard=lambda: True, timeout=3.0):
    """Choose `option` in a combo box or list of the given window through UI Automation (expand, select the
    matching item, collapse). Returns (ok, message); ok is None when the result is unknown (UIA did not answer in
    time, so a selection may still happen): the caller must stop. `guard()` is checked before every change and must
    say whether it is still fine to act (nobody touched the machine, the window is still in front).
    Matches the option name exactly (case and spacing ignored), else one unique partial match."""
    import time
    stop = threading.Event()   # set on timeout: the worker makes no further change after that

    def ok_to_act():
        return not stop.is_set() and guard()

    def work():
        e = _match(sig, _walk(hwnd))   # same thread as the COM calls below
        if not e:
            return False, f"{sig['type']} {sig['name']!r} is no longer there"
        el = e["_el"]
        auto = _auto()
        ec = None
        if not ok_to_act():
            return False, "stopped before expanding: the machine was used or the window changed"
        try:
            p = el.GetCurrentPattern(10005)
            if p:
                ec = p.QueryInterface(UIA.IUIAutomationExpandCollapsePattern); ec.Expand()
                time.sleep(0.4)
        except Exception:
            ec = None
        items = el.FindAll(SCOPE_DESCENDANTS, auto.CreatePropertyCondition(P_TYPE, 50007))
        opts = [items.GetElement(i) for i in range(items.Length if items else 0)]
        names = [(o.CurrentName or "").strip() for o in opts]
        exact = [i for i, n in enumerate(names) if _norm(n) == _norm(option)]
        part = [i for i, n in enumerate(names) if _norm(option) in _norm(n)]
        pick = exact[0] if len(exact) == 1 else (part[0] if len(part) == 1 else None)
        if pick is None:
            if ec:
                try: ec.Collapse()
                except Exception: pass
            return False, f"no single option matches {option!r}; options are {names[:30]}"
        if not ok_to_act():
            if ec:
                try: ec.Collapse()
                except Exception: pass
            return False, "stopped before selecting: the machine was used or the window changed"
        try:
            opts[pick].GetCurrentPattern(10010).QueryInterface(UIA.IUIAutomationSelectionItemPattern).Select()
        except Exception as ex:
            return False, f"could not select {names[pick]!r}: {type(ex).__name__}"
        if ec:
            try: ec.Collapse()
            except Exception: pass
        try:
            now = el.GetCurrentPropertyValue(P_VALUE)
        except Exception:
            now = ""
        return True, f"selected {names[pick]!r}" + (f"; the box now shows {now!r}" if now else "")
    if not hwnd:
        return False, "no window to select in"
    r = _with_timeout(work, timeout, mark_timeout=True)
    if r is TIMED_OUT:
        stop.set()
        return None, "UI Automation did not answer in time; it is not known whether an option was selected"
    return r if r else (False, "UI Automation failed; nothing was selected")


WAIT_FOR_MAX = 2.5   # seconds; MiniSkydive caps its wait at 2.5 s and lets the model look again instead


def wait_for(hwnd, text, timeout, keep_going, poll=0.2, settled=lambda: False):
    """Poll the window's controls (names, values) and its title until `text` appears (case and spacing ignored).
    Returns (found, seconds). Stops early when keep_going() turns False (the caller checks touch and window), and
    when settled() turns True: the screen changed after the call and has gone still again, so the text is not
    coming and the model should look rather than wait. At most WAIT_FOR_MAX seconds whatever timeout says.
    Idea from Windows-MCP's WaitFor (CursorTouch, MIT); bound to one checked window, read-only.
    Short wait that wakes on a screen change: MiniSkydive's runtime `wait`."""
    import time
    want = _norm(text)
    timeout = min(timeout, WAIT_FOR_MAX)
    t0 = time.time()
    buf = ctypes.create_unicode_buffer(512)
    while time.time() - t0 < timeout and keep_going():
        last = settled()   # read before the check, so a page that settled with the text in it still counts
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, 512)
        hay = [_norm(buf.value)]
        for e in _with_timeout(lambda: _walk(hwnd), 0.8) or []:
            hay.append(_norm(e["name"])); hay.append(_norm(e["value"]))
        if any(want in x for x in hay if x):
            return True, round(time.time() - t0, 2)
        if last:
            break
        time.sleep(poll)
    return False, round(time.time() - t0, 2)


DOC_LIMIT = 400000


def document_text(hwnd, timeout=1.5):
    """All text of the window's main document (a web page, a Word or Notepad document) through the UIA TextPattern,
    at most DOC_LIMIT characters (the caller says so when the limit is reached)."""
    if not hwnd:
        return None

    def work():
        auto = _auto()
        root = auto.ElementFromHandle(hwnd)
        found = root.FindAll(SCOPE_DESCENDANTS, auto.CreatePropertyCondition(30040, True))   # IsTextPatternAvailable
        cands = [found.GetElement(i) for i in range(found.Length if found else 0)]
        if not cands:
            return None

        def area(e):
            r = e.CurrentBoundingRectangle
            return max(0, r.right - r.left) * max(0, r.bottom - r.top)
        el = max(cands, key=lambda e: (e.CurrentControlType == 50030, area(e)))   # prefer a Document, then the largest
        tp = el.GetCurrentPattern(10014).QueryInterface(UIA.IUIAutomationTextPattern)
        return tp.DocumentRange.GetText(DOC_LIMIT)
    return _with_timeout(work, timeout)


def find_in_text(text, query, max_hits=8, ctx_chars=220):
    """Snippets around each match of any query word (case-insensitive); a phrase in quotes matches as a whole."""
    import re
    terms = re.findall(r'"([^"]+)"|(\S+)', query)
    terms = [a or b for a, b in terms if (a or b).strip()]
    if not terms:
        return "give one or more words to find"
    flat = text.replace("\xa0", " ")
    pat = re.compile("|".join(re.escape(t) for t in terms), re.I)
    hits, last_end = [], -1
    for m in pat.finditer(flat):
        if m.start() < last_end:
            continue
        a, z = max(0, m.start() - ctx_chars), min(len(flat), m.end() + ctx_chars)
        hits.append(" ".join(flat[a:z].split())); last_end = z
        if len(hits) >= max_hits:
            break
    total = len(pat.findall(flat))
    cut = (f"; ONLY the first {DOC_LIMIT} characters were searched, the document is longer"
           if len(text) >= DOC_LIMIT else "")
    if not hits:
        return f"no match for {terms} in the document ({len(flat)} characters{cut})"
    return (f"{total} matches for {terms} in the document ({len(flat)} characters{cut}); first {len(hits)}:\n"
            + "\n".join(f"[{i + 1}] ...{h}..." for i, h in enumerate(hits)))


if __name__ == "__main__":
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time(); els = elements(ctypes.windll.user32.GetForegroundWindow(), timeout=3.0); dt = time.time() - t0
    sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    print(f"{len(els)} elements in {dt:.2f} s")
    print(describe(els, (0, 0, sw, sh)))
