"""The one protection policy every part of the harness uses: which windows the agent may never read or touch,
and which apps it may never start. Unknown owners count as protected (fail closed).

The isolated test Edge (its PID in runtime/test_browser.pid) is the only exception to the browser rule.
"""
import ctypes
import ctypes.wintypes
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime"))

# A live session with the user at the computer (desk-next/shell_voice.py). The user opened these up for it on 2026-12-21:
# their own browsers and Steam may be used, and any app may be opened. Unattended runs keep the full lists.
PERSONAL = os.environ.get("DESK_PERSONAL") == "1"
LIVE_ALLOWED = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "steam.exe", "steamwebhelper.exe"})

# personal apps (chats, mail, notes, games, the user's browsers, the AI apps), and shells / system editors
BLOCKED_PROCESSES = frozenset({
    "weixin.exe", "wechat.exe", "wechatappex.exe", "qq.exe", "telegram.exe", "discord.exe", "slack.exe",
    "outlook.exe", "olk.exe", "notion.exe", "steam.exe", "steamwebhelper.exe",
    "chrome.exe", "msedge.exe", "firefox.exe", "claude.exe", "codex.exe",
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe", "conhost.exe", "openconsole.exe",
    "regedit.exe", "mmc.exe", "taskmgr.exe",
})
# names the agent may not start, in English and Chinese (matched against the requested and the resolved app name)
PROTECTED_APP_NAMES = re.compile(
    r"wechat|weixin|微信|\bqq\b|telegram|discord|slack|outlook|notion|steam|chrome|\bedge\b|firefox|claude|codex|"
    r"terminal|powershell|command prompt|\bcmd\b|命令提示符|终端|registry|regedit|注册表|task manager|任务管理器|"
    r"\brun\b|运行", re.I)
if PERSONAL:
    BLOCKED_PROCESSES = BLOCKED_PROCESSES - LIVE_ALLOWED
    PROTECTED_APP_NAMES = re.compile(r"(?!)")   # opening is never refused; acting inside a protected app still is

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def pid_of(hwnd):
    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_name(hwnd):
    """Lower-case exe name of the window's owner, or "" when it cannot be read."""
    h = kernel32.OpenProcess(0x1000, False, pid_of(hwnd))
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512); size = ctypes.wintypes.DWORD(512)
        if not kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(h)


def test_pid():
    try:
        with open(os.path.join(RUNTIME, "test_browser.pid")) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def root_of(hwnd):
    return user32.GetAncestor(hwnd, 2) or hwnd   # GA_ROOT


def is_test_window(hwnd):
    tp = test_pid()
    return bool(hwnd) and tp is not None and pid_of(root_of(hwnd)) == tp


def top_windows():
    """Visible, titled top-level windows: {hwnd: (process, title)}."""
    import ctypes.wintypes as wt
    out = {}

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h) and not user32.GetWindow(h, 4):   # GW_OWNER: skip owned pop-ups
            n = user32.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1); user32.GetWindowTextW(h, b, n + 1)
                out[h] = (process_name(h), b.value)
        return True
    user32.EnumWindows(cb, 0)
    return out


def is_protected(hwnd):
    """True for a window of a protected app, or one whose owner cannot be identified."""
    if not hwnd:
        return True
    root = root_of(hwnd)
    if is_test_window(root):
        return False
    if PERSONAL:
        import own_panel
        if root == own_panel.hwnd():
            return True   # our own bar
    name = process_name(root)
    return not name or name in BLOCKED_PROCESSES


def protected_app_name(name):
    return bool(PROTECTED_APP_NAMES.search(name or ""))
