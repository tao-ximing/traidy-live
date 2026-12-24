"""Isolated test browser: Edge with a throwaway profile under runtime/, never the user's own browser.

The harness blocks every browser process by name; only windows owned by the PID written to
runtime/test_browser.pid are allowed (brain_step.is_test_window).
Usage: python test_browser.py [--fresh]   # launch (or reuse) it, bring it to the front, open about:blank;
       --fresh closes the running test Edge first
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

import brain_step as b
import holo_step as h

EDGE = os.environ.get("TEST_EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
PROFILE = os.path.join(b.RUNTIME, "edge-test-profile")
PREFS = os.path.join(PROFILE, "Default", "Preferences")
READY = os.path.join(PROFILE, "signed-out")   # written when prepare() has finished
FLAGS = [f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble"]
TRY_S, TRIES = 15, 5   # seconds of one start out of sight; how often it may be started
u, k = ctypes.windll.user32, ctypes.windll.kernel32


def windows_of(pid):
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(w, _):
        if b.pid_of(w) == pid and u.IsWindowVisible(w) and h.title_of(w):
            out.append(w)
        return True

    u.EnumWindows(cb, 0)
    return out


def bring_to_front(hwnd):
    """SetForegroundWindow is refused while another app holds the foreground; attaching to its input thread is allowed."""
    fg = u.GetForegroundWindow()
    ft = u.GetWindowThreadProcessId(fg, None)
    me = k.GetCurrentThreadId()
    u.AttachThreadInput(me, ft, True)
    u.ShowWindow(hwnd, 3)
    u.SetForegroundWindow(hwnd)
    u.AttachThreadInput(me, ft, False)


def profile_browser():
    """PID of the Edge main process running the test profile, or None.

    Edge allows one main process per profile: a second launch hands its URL to the running one and exits,
    so the PID of our own Popen is not the window owner when the test Edge was already open."""
    import psutil
    want = os.path.normcase(os.path.abspath(PROFILE))
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() != "msedge.exe":
                continue
            args = p.info["cmdline"] or []
            if any(a.startswith("--type=") for a in args):
                continue
            dirs = [a.split("=", 1)[1].strip('"') for a in args if a.startswith("--user-data-dir=")]
            if any(os.path.normcase(os.path.abspath(d)) == want for d in dirs):
                return p.pid
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None


def accounts():
    """How many accounts the test profile is signed in to, as Edge wrote it when it last closed."""
    try:
        with open(PREFS, encoding="utf-8") as f:
            return len(json.load(f).get("account_info") or [])
    except FileNotFoundError:
        return 0


def forbid_sign_in():
    try:
        with open(PREFS, encoding="utf-8") as f:
            prefs = json.load(f)
    except FileNotFoundError:
        prefs = {}
    os.makedirs(os.path.dirname(PREFS), exist_ok=True)
    signin = {**prefs.get("signin", {}), "allowed": False, "allowed_on_next_startup": False}
    with open(PREFS, "w", encoding="utf-8") as f:
        json.dump({**prefs, "signin": signin}, f)


def run_out_of_sight():
    """One start and a normal close, so that Edge writes its settings."""
    subprocess.Popen([EDGE, *FLAGS, "--window-position=-32000,-32000", "--window-size=800,600", "about:blank"])
    time.sleep(TRY_S)
    pid = profile_browser()
    if pid is None:
        sys.exit("test browser did not start")
    subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True)
    time.sleep(3)
    stop()


def prepare():
    """A test profile that is signed in to nobody. Call it before every start of the test Edge.

    On its first start a new profile signs in by itself with the account of this Windows, and that person's extensions
    come along. The setting against it counts only from the second start on (tried 2026-12-24). So the profile is
    started out of sight until two starts in a row end signed out."""
    if os.path.exists(READY) and not accounts():
        return
    stop()
    forbid_sign_in()
    clean = 0
    for _ in range(TRIES):
        run_out_of_sight()
        clean = 0 if accounts() else clean + 1
        if clean == 2:
            open(READY, "w").close()
            return
    sys.exit("the test Edge keeps signing in to an account: delete runtime/edge-test-profile and look into it before testing")


def start():
    pid = b.test_pid()
    if not (pid and windows_of(pid)):
        pid = profile_browser()
        if not (pid and windows_of(pid)):
            prepare()
            subprocess.Popen([EDGE, *FLAGS, "--start-maximized", "about:blank"])
            time.sleep(5)
            pid = profile_browser()
        if pid is None:
            sys.exit("test browser did not start")
        open(b.TEST_PID_FILE, "w").write(str(pid))
    wins = windows_of(pid)
    if not wins:
        sys.exit("test browser has no window")
    for attempt in range(4):   # Windows sometimes refuses the switch right after launch: retry, then minimize/restore
        bring_to_front(wins[0]); time.sleep(0.6)
        if b.is_test_window(u.GetForegroundWindow()):
            break
        if attempt >= 1:
            u.ShowWindow(wins[0], 6); time.sleep(0.4); u.ShowWindow(wins[0], 3); u.SetForegroundWindow(wins[0]); time.sleep(0.6)
            if b.is_test_window(u.GetForegroundWindow()):
                break
        time.sleep(1.0)
    if not b.is_test_window(u.GetForegroundWindow()):
        sys.exit("test browser is not in front; nothing typed")
    h.press("ctrl+l"); time.sleep(0.3); h.type_text("about:blank\n"); time.sleep(1.0)
    print("test browser ready, pid", pid)


def stop():
    """Close the test Edge (only the process tree running the test profile) so the next start is fresh.

    A long session keeps every renderer it ever opened; on this machine that memory is what the local
    model's RAM guard runs short of."""
    import psutil
    pid = profile_browser()
    if pid is None:
        return
    try:
        root = psutil.Process(pid)
        procs = [root] + root.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for p in procs:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=10)
    try:
        os.remove(b.TEST_PID_FILE)
    except OSError:
        pass


if __name__ == "__main__":
    if "--fresh" in sys.argv:
        stop()
    start()
