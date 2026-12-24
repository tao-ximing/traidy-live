"""Start an installed app by name without typing into Start search.

Approach adopted from Windows-MCP (MIT, desktop/service.py launch_app) and Microsoft's documented
Get-StartApps / shell:AppsFolder method: list the apps the Start menu shows with their AppUserModelID,
match the requested name, and launch by ID. Nothing the model wrote reaches a shell: the ID goes to
explorer.exe as one argv entry after a plausibility check.
"""
import difflib
import json
import os
import re
import subprocess
import threading

from protect import PROTECTED_APP_NAMES as PROTECTED
_FORBIDDEN = set('"\'`<>|&;$ \t\r\n')
_cache = {"apps": None}
_lock = threading.Lock()


def start_apps():
    """[(name, app_id)] from Get-StartApps, read once per process (about 1 s)."""
    with _lock:
        if _cache["apps"] is None:
            cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                   "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                                     timeout=20, creationflags=0x08000000).stdout.decode("utf-8", "replace")
                rows = json.loads(out) if out.strip() else []
                rows = rows if isinstance(rows, list) else [rows]
                _cache["apps"] = [(r["Name"].strip(), r["AppID"].strip()) for r in rows
                                  if isinstance(r, dict) and r.get("Name") and r.get("AppID")]
            except Exception:
                _cache["apps"] = []
        return _cache["apps"]


def prefetch():
    threading.Thread(target=start_apps, daemon=True).start()


NAME_OK = re.compile(r"^[\w][\w .+&'()\-]{0,39}$")   # letters (any script), digits, spaces and a few marks; no control chars


def valid_name(name):
    return isinstance(name, str) and bool(NAME_OK.match(name.strip())) and name == name.strip()


def match(name):
    """The installed app the name surely means: exact, one unique prefix, or a typo of one name. Anything less sure
    (no match, several candidates, duplicate names) returns None; the caller then decides what to do."""
    if not valid_name(name):
        return None
    want = " ".join(name.lower().split())
    by = {}
    for n, a in start_apps():
        by.setdefault(n.lower(), set()).add((n, a))

    def one(key):
        hits = by[key]
        return next(iter(hits)) if len(hits) == 1 else None   # two apps with the same name: do not guess
    if want in by:
        return one(want)
    prefix = [n for n in by if n.startswith(want)]
    if len(prefix) == 1:
        return one(prefix[0])
    if prefix:
        return None
    close = difflib.get_close_matches(want, list(by), n=2, cutoff=0.9)   # typos only ("notpad"), not a different app
    return one(close[0]) if len(close) == 1 else None


def launch(name, allowed=None):
    """Returns (ok, message). ok=False with an empty message means 'no sure match'.
    Refuses protected apps (by the requested and by the resolved name), and with `allowed` (lower-case words)
    any app whose resolved name or id contains none of them."""
    if not valid_name(name):
        return False, f"refused: {name!r} is not a plain app name"
    if PROTECTED.search(name):
        return False, f"refused: {name!r} is a protected app"
    hit = match(name)
    if not hit:
        return False, ""
    app_name, app_id = hit
    if PROTECTED.search(app_name) or PROTECTED.search(app_id):
        return False, f"refused: {app_name!r} is a protected app"
    if allowed is not None and not any(w and (w in app_name.lower() or w in app_id.lower()) for w in allowed):
        return False, f"refused: {app_name!r} is not one of the allowed apps"
    if os.path.isabs(app_id) and os.path.exists(app_id):
        os.startfile(app_id)
    else:
        if any(c in _FORBIDDEN for c in app_id):
            return False, f"refused: unexpected app id for {app_name!r}"
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], creationflags=0x08000000)
    return True, f"launched {app_name!r} by its app id"


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for q in sys.argv[1:] or ["Excel", "word", "notepad", "Settings", "wechat", "calc"]:
        print(q, "->", match(q), "| protected" if PROTECTED.search(q) else "")
