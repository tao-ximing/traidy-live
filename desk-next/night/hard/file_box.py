"""Open and save boxes of Windows: only the folder of the tests may be used through them."""
import ctypes,re
from ctypes import wintypes
u=ctypes.windll.user32; u.SendMessageTimeoutW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,ctypes.c_void_p,wintypes.UINT,wintypes.UINT,ctypes.c_void_p]
GO=re.compile(r"^(打开|保存|选择文件夹|open|save|select folder)\b|^(打开|保存|选择文件夹)",re.I)
def text(h):
    b=ctypes.create_unicode_buffer(600); r=ctypes.c_size_t(); u.SendMessageTimeoutW(h,0x0D,600,ctypes.cast(b,ctypes.c_void_p),2,300,ctypes.byref(r)); return b.value
def cls(h): b=ctypes.create_unicode_buffer(80); u.GetClassNameW(h,b,80); return b.value
def read(h):
    """(folder shown, name typed) of a file box, None for any other window."""
    if not h or cls(h)!="#32770": return None
    folder,name=None,""
    @ctypes.WINFUNCTYPE(ctypes.c_bool,wintypes.HWND,wintypes.LPARAM)
    def each(c,_):
        nonlocal folder,name
        k=cls(c)
        if k=="ToolbarWindow32" and re.match(r"(地址|Address)\s*[::]",t:=text(c)): folder=re.split(r"[::]\s*",t,maxsplit=1)[1]
        elif k=="Edit" and not name: name=text(c)
        return True
    u.EnumChildWindows(h,each,0); return None if folder is None else (folder,name)
def refuses(h,kind,keys,element,bench):
    """Why a step in the file box h must not be done, or None. Looking and cancelling are free, going into other folders is not."""
    box=read(h)
    if not box: return None
    inside=lambda t:t.strip('" ').lower().replace("/","\\").startswith(str(bench).lower())
    folder,name=box; elsewhere=re.match(r'"?([a-z]:|\\\\|~|%|\.\.)',name.strip().lower()) and not inside(name)
    if (inside(folder) or inside(name)) and not elsewhere: return None
    if kind=="double_click" or kind=="key" and ({"enter","return"}&set(keys) or "alt" in keys and {"s","o"}&set(keys) or "space" in keys and GO.match(element or "")) or kind=="left_click" and GO.match(element or ""): return f"this folder belongs to the user; only files below {bench} may be opened or saved here"
