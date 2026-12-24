"""End a command together with the programs it runs (Windows), in a few milliseconds.

`start` makes the program it opens a child of the command. So only what works for a shell is ended, never Word or a browser.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_WORKERS = {"cmd", "python", "pythonw", "py", "node", "powershell", "pwsh", "git", "robocopy", "xcopy", "curl", "ffmpeg", "findstr", "tar", "timeout", "ping"}
_SNAPSHOT_PROCESSES = 0x2
_TERMINATE, _QUERY = 0x1, 0x1000


class _Entry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260),
    ]


def _kernel() -> ctypes.WinDLL:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4]
    return k


def _children(k: ctypes.WinDLL) -> dict[int, list[tuple[int, str]]]:
    snapshot, entry, out = k.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0), _Entry(size=ctypes.sizeof(_Entry)), {}
    more = k.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        out.setdefault(entry.parent, []).append((entry.pid, entry.name.lower().removesuffix(".exe")))
        more = k.Process32NextW(snapshot, ctypes.byref(entry))
    k.CloseHandle(snapshot)
    return out


def _born(k: ctypes.WinDLL, handle: int) -> int:
    times = [wintypes.FILETIME() for _ in range(4)]
    k.GetProcessTimes(handle, *map(ctypes.byref, times))
    return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime


def end_tree(pid: int) -> None:
    """The process itself and every worker below it. A number that Windows gave out again is told apart by its age."""
    k = _kernel()
    children = _children(k)

    def end(pid: int, not_before: int) -> None:
        handle = k.OpenProcess(_TERMINATE | _QUERY, False, pid)
        if not handle:
            return
        try:
            born = _born(k, handle)
            if born < not_before:
                return
            k.TerminateProcess(handle, 1)
            for child, name in children.get(pid, []):
                if name in _WORKERS:
                    end(child, born)
        finally:
            k.CloseHandle(handle)
    end(pid, 0)
