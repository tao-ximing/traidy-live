"""Is a person at the computer? Counts mouse and keyboard events that no program made (Windows marks made ones)."""

import ctypes
import ctypes.wintypes as wt
import threading

MOUSE, KEYBOARD = 14, 13
MOVED = 0x0200
MOVES_THAT_COUNT = 5  # a desk that shakes moves the mouse a little


class MouseEvent(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class KeyEvent(ctypes.Structure):
    _fields_ = [("vk", wt.DWORD), ("scan", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class PersonWatch:
    def __init__(self):
        self.person = self.moves = self.programs = 0
        self.ready = threading.Event()
        self.ok = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        if not self.ready.wait(5) or not self.ok:
            raise RuntimeError("cannot watch for the person's input")
        return self

    def back(self):
        return self.person > 0 or self.moves >= MOVES_THAT_COUNT

    def _note(self, what, address):
        if what == MOUSE:
            made = ctypes.cast(address, ctypes.POINTER(MouseEvent)).contents.flags & 0x03
        else:
            made = ctypes.cast(address, ctypes.POINTER(KeyEvent)).contents.flags & 0x12
        return bool(made)

    def _run(self):
        u = ctypes.WinDLL("user32", use_last_error=True)
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_type, wt.HINSTANCE, wt.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
        u.CallNextHookEx.restype = ctypes.c_ssize_t

        def hook(what):
            @proc_type
            def seen(code, message, address):
                if code == 0:
                    if self._note(what, address):
                        self.programs += 1
                    elif what == MOUSE and message == MOVED:
                        self.moves += 1
                    else:
                        self.person += 1
                return u.CallNextHookEx(None, code, message, address)
            return seen

        self.kept = [hook(MOUSE), hook(KEYBOARD)]
        self.ok = all([u.SetWindowsHookExW(k, f, None, 0) for k, f in zip((MOUSE, KEYBOARD), self.kept)])
        self.ready.set()
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
