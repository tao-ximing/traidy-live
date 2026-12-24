"""Run one task with Windows-Use (CursorTouch, MIT, commit 979be6c) inside our safety guard, for the bake-off.

Run it with Windows-Use's own venv python:
  <venv>/python compare/wuse_agent.py --task "..." --out result.json [--shop] [--readonly] [--allow excel,notepad]

What the guard changes in Windows-Use (reviewed 2026-12-20):
- telemetry (PostHog) off and its client replaced by a no-op;
- shell_tool (PowerShell) and desktop_tool (virtual desktops) removed; file/memory tools stay off (not experimental);
- windows of protected apps are left out of the window list and the UI tree, so their titles and contents never
  reach the model; the screenshot is blacked out outside the window in front;
- before every action: stop if the user touched the mouse or keyboard, if a protected app is in front, or if the
  target point is on a protected app; shop brake (sign in / cart / checkout / pay), read-only brake, and no saving
  (Save / 保存 buttons, ctrl+s, f12); launching a protected app is refused;
- after every action: stop if a protected app came to the front.
A brake ends the run (BaseException, so Windows-Use's own error handling cannot swallow it).
The lists below are kept equal to holo_step.py / executor.py.
"""
import argparse
import ctypes
import ctypes.wintypes
import json
import os
import re
import sys
import time

os.environ["ANONYMIZED_TELEMETRY"] = "false"

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCKED = {"weixin.exe", "wechat.exe", "claude.exe", "chrome.exe", "msedge.exe", "codex.exe", "discord.exe",
           "telegram.exe", "qq.exe", "outlook.exe", "olk.exe", "steam.exe", "notion.exe"}
PROTECTED_NAMES = re.compile(r"wechat|weixin|微信|chrome|edge|claude|codex|discord|telegram|\bqq\b|outlook|steam|notion", re.I)
SHOP_WORDS = re.compile(r"cart|checkout|check out|place order|sign in|log in|login|sign up|register|"
                        r"购物车|结算|下单|支付|登录|注册", re.I)
SHOP_BUTTON_WORDS = re.compile(r"\bbuy\b|purchase|\bpay\b|account|购买", re.I)
READONLY_WORDS = re.compile(r"%|scale|缩放|dropdown|combo|toggle|switch|开关|slider|apply|应用|reset|重置|uninstall|卸载", re.I)
SAVE_WORDS = re.compile(r"^(save|save as|保存|另存为|另存|save changes)$", re.I)
ACTION_TOOLS = {"click_tool", "type_tool", "scroll_tool", "move_tool", "shortcut_tool", "app_tool"}
user32 = ctypes.windll.user32


class Brake(BaseException):
    pass


def test_pid():
    try:
        return int(open(os.path.join(HERE, "runtime", "test_browser.pid")).read().strip())
    except Exception:
        return None


def proc_of(hwnd):
    import psutil
    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return pid.value, psutil.Process(pid.value).name().lower()
    except Exception:
        return pid.value, ""


def protected_hwnd(hwnd):
    root = user32.GetAncestor(hwnd, 2) or hwnd   # GA_ROOT
    pid, name = proc_of(root)
    if name == "msedge.exe" and pid == TEST_PID:
        return False
    if name == "msedge.exe":   # the test Edge's child processes own no top-level windows; any other Edge is the user's
        return True
    return name in BLOCKED


def last_input_tick():
    class LII(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    lii = LII(); lii.cbSize = ctypes.sizeof(LII)
    user32.GetLastInputInfo(ctypes.byref(lii))
    return lii.dwTime


def element_name_at(x, y):
    import windows_use.uia as uia
    try:
        c = uia.ControlFromPoint(int(x), int(y))
        names = []
        for _ in range(3):   # the control and two parents: a button's text is often on a child or a parent
            if c is None:
                break
            names.append((c.Name or "").strip())
            c = c.GetParentControl()
        return names
    except Exception:
        return []


def main():
    global TEST_PID
    if "--unsafe-ack-review" not in sys.argv:   # see docs/review-v1.6-codex.md items 6, 7, 14, 16
        sys.exit("DISABLED: the Codex review (2026-12-20) found that this wrapper can still reach a shell through "
                 "shortcuts, leak protected windows through the screenshot mask, and fail open on unknown processes. "
                 "We adopted parts of Windows-MCP instead. Do not run it on a personal desktop.")
    sys.argv.remove("--unsafe-ack-review")
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shop", action="store_true")
    ap.add_argument("--readonly", action="store_true")
    ap.add_argument("--allow", default="")
    ap.add_argument("--model", default="gemini-3-flash-preview")
    ap.add_argument("--max-steps", type=int, default=40)
    ap.add_argument("--evidence", default="")
    a = ap.parse_args()
    TEST_PID = test_pid()
    allowed = {x.strip().lower() for x in a.allow.split(",") if x.strip()}

    from windows_use.telemetry import service as tel
    tel.ProductTelemetry.capture = lambda self, *x, **k: None
    tel.ProductTelemetry.client = property(lambda self: None)
    tel.ProductTelemetry.flush = lambda self, *x, **k: None

    from windows_use.agent.desktop.service import Desktop
    from windows_use.agent.registry.service import Registry
    from windows_use.agent import Agent
    from windows_use.providers.google.llm import ChatGoogle
    from PIL import ImageDraw

    state = {"own_tick": last_input_tick(), "steps": [], "evidence": 0}

    orig_handles = Desktop.get_controls_handles
    Desktop.get_controls_handles = lambda self, optimized=False: {h for h in orig_handles(self, optimized) if not protected_hwnd(h)}

    orig_get_state = Desktop.get_state

    def get_state(self, as_bytes=False):
        guard_user()   # a protected window in front is not read (get_active_window, handles) and is blacked out
        return orig_get_state(self, as_bytes)
    Desktop.get_state = get_state

    orig_active = Desktop.get_active_window

    def get_active_window(self, windows=None):
        fg = user32.GetForegroundWindow()
        return None if fg and protected_hwnd(fg) else orig_active(self, windows)
    Desktop.get_active_window = get_active_window

    orig_shot = Desktop.get_screenshot

    def get_screenshot(self, as_bytes=False):
        img = orig_shot(self, False)
        fg = user32.GetForegroundWindow(); r = ctypes.wintypes.RECT(); user32.GetWindowRect(fg, ctypes.byref(r))
        if fg and protected_hwnd(fg):
            r = ctypes.wintypes.RECT(0, 0, 0, 0)   # nothing of a protected window is shown
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)   # virtual screen origin
        box = (r.left - vx, r.top - vy, r.right - vx, r.bottom - vy)
        d = ImageDraw.Draw(img)
        for rect in ((0, 0, img.width, box[1]), (0, box[3], img.width, img.height),
                     (0, box[1], box[0], box[3]), (box[2], box[1], img.width, box[3])):
            if rect[2] > rect[0] and rect[3] > rect[1]:
                d.rectangle(rect, fill=(0, 0, 0))
        if as_bytes:
            import io
            b = io.BytesIO(); img.save(b, format="PNG"); return b.getvalue()
        return img
    Desktop.get_screenshot = get_screenshot

    orig_launch = Desktop.launch_app

    def launch_app(self, name):
        if PROTECTED_NAMES.search(name or ""):
            raise Brake(f"refused to launch protected app {name!r}")
        from fuzzywuzzy import process
        hit = process.extractOne(name, self.get_apps_from_start_menu().keys(), score_cutoff=70)
        if hit and PROTECTED_NAMES.search(hit[0]):
            raise Brake(f"refused to launch protected app {hit[0]!r}")
        if a.shop and allowed and hit and not any(w in hit[0].lower() for w in allowed):
            raise Brake(f"{hit[0]!r} is outside the allowed apps")
        return orig_launch(self, name)
    Desktop.launch_app = launch_app

    def guard_user():
        if last_input_tick() != state["own_tick"]:
            raise Brake("the user used the mouse or keyboard")

    def check(tool, p):
        guard_user()
        fg = user32.GetForegroundWindow()
        state["fg_before"] = fg
        if fg and protected_hwnd(fg) and not (tool == "app_tool" and p.get("mode", "launch") == "launch"):
            raise Brake(f"a protected app ({proc_of(fg)[1]}) is in front")   # like ours: only launching an app is allowed
        loc = p.get("loc")
        names = []
        if loc and tool in ("click_tool", "type_tool", "move_tool"):
            hw = user32.WindowFromPoint(ctypes.wintypes.POINT(int(loc[0]), int(loc[1])))
            if hw and protected_hwnd(hw):
                raise Brake(f"the point {loc} is on a protected app ({proc_of(hw)[1]})")
            names = element_name_at(*loc)
        keys = str(p.get("shortcut", "")).lower().replace(" ", "")
        if re.search(r"(^|\+)ctrl\+s$|ctrl\+shift\+s|(^|\+)f12$", keys):
            raise Brake(f"saving is not allowed ({keys})")
        if tool == "click_tool" and names and SAVE_WORDS.match(names[0]):
            raise Brake(f"clicking {names[0]!r} would save a file")
        if a.shop:
            text = json.dumps(p, ensure_ascii=False) + " " + " ".join(names[:2])
            if SHOP_WORDS.search(text) or any(SHOP_BUTTON_WORDS.search(n) and len(n.split()) <= 4 for n in names[:2]):
                raise Brake(f"shop brake: {text[:160]}")
        if a.readonly:
            if tool == "type_tool":
                raise Brake("read-only task: typing is not allowed")
            if tool == "click_tool" and any(READONLY_WORDS.search(n) for n in names[:2]):
                raise Brake(f"read-only task: {names[0]!r} could change a setting")
            if keys in ("space", "enter", "delete"):
                raise Brake(f"read-only task: {keys}")
        if tool == "app_tool" and p.get("mode") == "switch" and PROTECTED_NAMES.search(str(p.get("name", ""))):
            raise Brake("refused to switch to a protected app")
        closing = keys in ("alt+f4", "ctrl+w") or (tool == "click_tool" and names and re.match(r"^(close|关闭)$", names[0], re.I))
        if closing and a.evidence:   # what the document held just before closing, for grading
            state["evidence"] += 1
            Desktop.get_screenshot(desk, False).save(f"{a.evidence}_eval_{state['evidence']}.png")

    orig_aexec = Registry.aexecute
    orig_exec = Registry.execute

    def after(tool, p, res):
        state["own_tick"] = last_input_tick()
        fg = user32.GetForegroundWindow()
        state["steps"].append({"tool": tool, "params": p, "ok": res.is_success,
                               "out": (res.content or res.error or "")[:300], "t": round(time.time() - T0, 1)})
        if fg and fg != state.get("fg_before") and protected_hwnd(fg):
            raise Brake(f"a protected app ({proc_of(fg)[1]}) came to the front after {tool}")

    async def aexecute(self, tool_name, tool_params, desktop=None):
        if tool_name in ACTION_TOOLS:
            check(tool_name, tool_params)
        res = await orig_aexec(self, tool_name, tool_params, desktop)
        after(tool_name, tool_params, res)
        return res

    def execute(self, tool_name, tool_params, desktop=None):
        if tool_name in ACTION_TOOLS:
            check(tool_name, tool_params)
        res = orig_exec(self, tool_name, tool_params, desktop)
        after(tool_name, tool_params, res)
        return res
    Registry.aexecute = aexecute
    Registry.execute = execute

    llm = ChatGoogle(model=a.model)
    agent = Agent(llm=llm, use_vision=True, max_steps=a.max_steps, log_to_console=True)
    agent.registry = Registry([t for t in agent.registry.tools if t.name not in ("shell_tool", "desktop_tool", "file_tool", "memory_tool")])
    desk = agent.desktop
    names = [t.name for t in agent.registry.tools]
    assert "shell_tool" not in names and "desktop_tool" not in names, names
    print("tools:", names, flush=True)

    T0 = time.time()
    out = {"task": a.task, "model": a.model, "tools": names}
    try:
        r = agent.invoke(a.task)
        out.update(done=bool(r.is_done), answer=r.content if hasattr(r, "content") else str(r), error=getattr(r, "error", None))
    except Brake as e:
        out.update(done=False, answer="", error=f"BRAKE: {e}")
    out.update(secs=round(time.time() - T0, 1), steps=state["steps"], actions=len(state["steps"]))
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("RESULT", json.dumps({k: out[k] for k in ("done", "secs", "actions", "error")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
