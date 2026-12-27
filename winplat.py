"""Windows versions of the few things that are different from the Mac:
bringing Roblox forward, the stop key, the clipboard, sounds and notifications.
Only plain ctypes - nothing extra to install."""
from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

NO_WINDOW = 0x08000000                     # CREATE_NO_WINDOW: helper programs don't flash a console


def dpi_aware() -> None:
    """Screenshots and mouse positions in the same real pixels, whatever Windows' display scaling is."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)        # per-monitor aware
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


# --------------------------------------------------------------------------- Roblox window
_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _exe(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def find_roblox():
    """The Roblox game window (RobloxPlayerBeta.exe, or the Microsoft Store version), or None."""
    found = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            exe = _exe(hwnd)
            title = _title(hwnd)
            if ("robloxplayer" in exe or exe == "windows10universal.exe") and title.strip().lower().startswith("roblox"):
                found.append(hwnd)
            elif title.strip() == "Roblox" and "studio" not in exe:
                found.append(hwnd)
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return found[0] if found else None


_ROBLOX = {"hwnd": None}


def roblox_rect():
    """The Roblox game area (the window's inside, without its title bar) as (left, top, width, height) in
    desktop pixels, or None if Roblox isn't running / is minimised / is tiny."""
    hwnd = _ROBLOX["hwnd"]
    if not hwnd or not user32.IsWindow(hwnd):
        hwnd = _ROBLOX["hwnd"] = find_roblox()
    if not hwnd or user32.IsIconic(hwnd):
        return None
    r = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 300 or h < 200:
        return None
    return pt.x, pt.y, w, h


def window_at(x: float, y: float):
    """(top-level window, its title) under desktop pixel (x, y)."""
    user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    h = user32.WindowFromPoint(wintypes.POINT(int(round(x)), int(round(y))))
    root = user32.GetAncestor(h, 2) if h else None          # GA_ROOT
    return root, (_title(root) if root else "")


def roblox_at(x: float, y: float) -> tuple[bool, str]:
    """Is Roblox the window under (x, y)? -> (yes, title of what IS there)."""
    root, title = window_at(x, y)
    rb = _ROBLOX["hwnd"]
    if not rb or not user32.IsWindow(rb):
        rb = _ROBLOX["hwnd"] = find_roblox()
    if not rb:
        return True, ""                    # Roblox not found at all: nothing to compare with - don't block
    return bool(root) and int(root) == int(rb), title


def roblox_covered_by(rect) -> list[str]:
    """Titles of other windows lying on top of the Roblox game area (sampled on a grid). rect: (l, t, w, h)."""
    l, t, w, h = rect
    rb = _ROBLOX["hwnd"]
    if not rb:
        return []
    seen = {}
    for i in range(1, 8):
        for j in range(1, 6):
            root, title = window_at(l + w * i / 8, t + h * j / 6)
            if root and int(root) != int(rb):
                seen[title or "?"] = seen.get(title or "?", 0) + 1
    return [k for k, n in seen.items() if n >= 2]       # (a tiny tooltip on one point doesn't count)


def focus_roblox() -> tuple[bool, str]:
    hwnd = find_roblox()
    if not hwnd:
        return False, "Roblox isn't running"
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                         # SW_RESTORE
    # Windows only lets the foreground app hand over focus: a tap of Alt unlocks it
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd, "Roblox"


# --------------------------------------------------------------------------- stop key
VK = {f"f{i}": 0x6F + i for i in range(1, 13)}
VK.update({"escape": 0x1B, "esc": 0x1B})
_HOTKEY = {"vk": None, "cb": None, "started": False}


def start_stop_hotkey(key: str, callback) -> str:
    vk = VK.get(str(key).lower())
    if vk is None:
        return f"unknown stop key '{key}'"
    _HOTKEY["vk"], _HOTKEY["cb"] = vk, callback
    if _HOTKEY["started"]:
        return ""

    def run():
        was = False
        while True:
            st = user32.GetAsyncKeyState(_HOTKEY["vk"])
            down = bool(st & 0x8000)
            tapped = bool(st & 0x0001)          # pressed (and maybe already released) since the last check
            if (down and not was or tapped) and _HOTKEY["cb"]:
                try:
                    _HOTKEY["cb"]()
                except Exception:
                    pass
            was = down
            time.sleep(0.015)

    _HOTKEY["started"] = True
    threading.Thread(target=run, daemon=True).start()
    return ""


def stop_hotkey() -> None:
    _HOTKEY["cb"] = None


# --------------------------------------------------------------------------- clipboard
CF_UNICODETEXT = 13
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE


def _open_clipboard() -> bool:
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def get_clipboard() -> str | None:
    if not _open_clipboard():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str) -> bool:
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(0x0002, size)              # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        user32.CloseClipboard()


# --------------------------------------------------------------------------- sound + notifications
def beep(kind: str = "Tink") -> None:
    try:
        import winsound
        winsound.MessageBeep(0x10 if kind == "Basso" else 0x40 if kind in ("Hero", "Glass") else 0)
    except Exception:
        pass


_TOAST = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$t = [System.Security.SecurityElement]::Escape($env:PS99_T)
$m = [System.Security.SecurityElement]::Escape($env:PS99_M)
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$t</text><text>$m</text></binding></visual></toast>")
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


# ---- native notification: a "PS99 Sniper" tray icon whose balloon Windows 10/11 shows as a normal notification.
# (No PowerShell started per message; the PowerShell way is only the fallback.)
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD), ("guidItem", _GUID), ("hBalloonIcon", wintypes.HICON)]


_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


_TRAY = {"hwnd": None, "added": False, "ready": threading.Event(), "last": None, "proc": None}
_NIM_ADD, _NIM_MODIFY, _NIM_DELETE = 0, 1, 2
_NIF_ICON, _NIF_TIP, _NIF_INFO = 0x2, 0x4, 0x10


def _tray_thread():
    """A hidden window (needed for a tray icon) with its own message loop."""
    try:
        user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        proc = _TRAY["proc"] = _WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))
        hinst = kernel32.GetModuleHandleW(None)
        wc = _WNDCLASSW(lpfnWndProc=proc, hInstance=hinst, lpszClassName="PS99SniperTray")
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        _TRAY["hwnd"] = user32.CreateWindowExW(0, "PS99SniperTray", "PS99 Sniper", 0, 0, 0, 0, 0,
                                               None, None, hinst, None)
    finally:
        _TRAY["ready"].set()
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def _app_icon():
    import sys
    shell32 = ctypes.windll.shell32
    shell32.ExtractIconW.restype = wintypes.HICON
    h = shell32.ExtractIconW(kernel32.GetModuleHandleW(None), sys.executable, 0)
    if not h or h == 1:
        user32.LoadIconW.restype = wintypes.HICON
        h = user32.LoadIconW(None, ctypes.c_void_p(32512))          # IDI_APPLICATION
    return h


def native_toast(title: str, message: str) -> bool:
    """Show a notification through the tray icon. Returns False if Windows refused (caller falls back)."""
    if _TRAY["hwnd"] is None and not _TRAY["ready"].is_set():
        threading.Thread(target=_tray_thread, daemon=True).start()
        _TRAY["ready"].wait(3)
    if not _TRAY["hwnd"]:
        return False
    shell32 = ctypes.windll.shell32
    nid = _NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
    nid.hWnd, nid.uID = _TRAY["hwnd"], 1
    nid.uFlags = _NIF_ICON | _NIF_TIP | _NIF_INFO
    nid.hIcon = _app_icon()
    nid.szTip = "PS99 Sniper"
    nid.szInfoTitle = str(title)[:63]
    nid.szInfo = str(message)[:255]
    nid.dwInfoFlags = 0x4 | 0x10                     # NIIF_USER (app icon) | NIIF_NOSOUND (we beep ourselves)
    ok = bool(shell32.Shell_NotifyIconW(_NIM_MODIFY if _TRAY["added"] else _NIM_ADD, ctypes.byref(nid)))
    if not ok and _TRAY["added"]:                    # Explorer restarted and dropped the icon: add it again
        ok = bool(shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(nid)))
    if ok and not _TRAY["added"]:
        _TRAY["added"] = True
        import atexit
        atexit.register(remove_tray_icon)
    _TRAY["last"] = ok
    return ok


def remove_tray_icon() -> None:
    if _TRAY["added"] and _TRAY["hwnd"]:
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd, nid.uID = _TRAY["hwnd"], 1
        ctypes.windll.shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid))
        _TRAY["added"] = False


def toast(title: str, message: str, sound: str = "Glass") -> None:
    """A Windows notification banner (never slows the macro)."""
    beep(sound)
    try:
        if native_toast(title, message):
            return
    except Exception:
        pass
    env = dict(os.environ, PS99_T=str(title)[:120], PS99_M=str(message)[:250])
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _TOAST],
                         env=env, creationflags=NO_WINDOW,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def open_folder(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
        os.startfile(path)
    except Exception:
        pass


# --------------------------------------------------------------------------- real mouse / keyboard input
# pyautogui on Windows "teleports" the cursor (SetCursorPos) and sends keys as virtual-key codes. Roblox reads
# the mouse from real input events and keys by scan code, so it ignores both: the cursor sits on a tile but
# Roblox clicks where it last saw the mouse really move. Everything here goes through SendInput, exactly like
# a real mouse and keyboard.
ULONG_PTR = ctypes.c_size_t


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT

_MOVE, _LDOWN, _LUP, _WHEEL, _VIRTUALDESK, _ABSOLUTE = 0x0001, 0x0002, 0x0004, 0x0800, 0x4000, 0x8000
_KEYUP, _SCANCODE, _EXTENDED = 0x0002, 0x0008, 0x0001


def _send(*items) -> int:
    arr = (_INPUT * len(items))(*items)
    return user32.SendInput(len(items), arr, ctypes.sizeof(_INPUT))


def _mouse(flags, dx=0, dy=0, data=0) -> _INPUT:
    return _INPUT(0, _INPUTUNION(mi=_MOUSEINPUT(dx, dy, ctypes.c_ulong(data & 0xFFFFFFFF).value, flags, 0, 0)))


def cursor_pos() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move_to(x: float, y: float) -> None:
    """A real mouse move to screen pixel (x, y) (the whole desktop, all monitors)."""
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)      # virtual screen left / top
    vw, vh = max(2, user32.GetSystemMetrics(78)), max(2, user32.GetSystemMetrics(79))
    nx = int(round((x - vx) * 65535 / (vw - 1)))
    ny = int(round((y - vy) * 65535 / (vh - 1)))
    _send(_mouse(_MOVE | _ABSOLUTE | _VIRTUALDESK, nx, ny))
    if cursor_pos() != (int(round(x)), int(round(y))):        # rounding: put it on the exact pixel
        user32.SetCursorPos(int(round(x)), int(round(y)))


def wiggle(x: float, y: float, px: int = 2) -> None:
    """Move off by a couple of pixels and back with real moves, so the game surely sees the mouse there."""
    move_to(x + px, y)
    time.sleep(0.02)          # (a frame apart, so the game sees two moves over the button, not one)
    move_to(x, y)


def mouse_down() -> None:
    _send(_mouse(_LDOWN))


def mouse_up() -> None:
    _send(_mouse(_LUP))


def scroll(clicks: int) -> None:
    """Mouse wheel: positive = up (like pyautogui.scroll)."""
    _send(_mouse(_WHEEL, data=int(clicks) * 120))


# ---- touch and pen input: a pointer of its own, separate from the mouse (so far only used by the touch test) ----
class _POINTERINFO(ctypes.Structure):
    _fields_ = [("pointerType", ctypes.c_uint32), ("pointerId", ctypes.c_uint32), ("frameId", ctypes.c_uint32),
                ("pointerFlags", ctypes.c_uint32), ("sourceDevice", wintypes.HANDLE), ("hwndTarget", wintypes.HWND),
                ("ptPixelLocation", wintypes.POINT), ("ptHimetricLocation", wintypes.POINT),
                ("ptPixelLocationRaw", wintypes.POINT), ("ptHimetricLocationRaw", wintypes.POINT),
                ("dwTime", wintypes.DWORD), ("historyCount", ctypes.c_uint32), ("InputData", ctypes.c_int32),
                ("dwKeyStates", wintypes.DWORD), ("PerformanceCount", ctypes.c_uint64),
                ("ButtonChangeType", ctypes.c_int32)]


class _TOUCHINFO(ctypes.Structure):
    _fields_ = [("p", _POINTERINFO), ("touchFlags", ctypes.c_uint32), ("touchMask", ctypes.c_uint32),
                ("rcContact", wintypes.RECT), ("rcContactRaw", wintypes.RECT), ("orientation", ctypes.c_uint32),
                ("pressure", ctypes.c_uint32)]


class _PENINFO(ctypes.Structure):
    _fields_ = [("p", _POINTERINFO), ("penFlags", ctypes.c_uint32), ("penMask", ctypes.c_uint32),
                ("pressure", ctypes.c_uint32), ("rotation", ctypes.c_uint32), ("tiltX", ctypes.c_int32),
                ("tiltY", ctypes.c_int32)]


class _POINTERUNION(ctypes.Union):
    _fields_ = [("touch", _TOUCHINFO), ("pen", _PENINFO)]


class _POINTERTYPEINFO(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _POINTERUNION)]


class OwnPointer:
    """A touch finger or a pen that Windows treats as its own device: programs that handle touch themselves get
    it without the mouse cursor moving. Needs Windows 10 (1809) or newer. Screen pixels."""
    _IN_RANGE, _IN_CONTACT, _DOWN, _UPDATE, _UP = 0x2, 0x4, 0x10000, 0x20000, 0x40000

    def __init__(self, kind: str):
        self.type = {"touch": 2, "pen": 3}[kind]
        make = user32.CreateSyntheticPointerDevice             # (AttributeError on an older Windows)
        make.restype, make.argtypes = ctypes.c_void_p, (ctypes.c_uint32, ctypes.c_ulong, ctypes.c_uint32)
        self._inject = user32.InjectSyntheticPointerInput
        self._inject.argtypes = (ctypes.c_void_p, ctypes.POINTER(_POINTERTYPEINFO), ctypes.c_uint32)
        self.dev = make(self.type, 1, 3)
        if not self.dev:
            raise OSError(f"Windows gave no {kind} device (error {ctypes.get_last_error()})")

    def _send(self, x, y, flags) -> bool:
        x, y = int(round(x)), int(round(y))
        t = _POINTERTYPEINFO(type=self.type)
        if self.type == 2:
            d = t.u.touch
            d.touchMask, d.orientation, d.pressure = 7, 90, 32000
            d.rcContact = wintypes.RECT(x - 2, y - 2, x + 2, y + 2)
        else:
            d = t.u.pen
            d.penMask, d.pressure = 1, 512 if flags & self._IN_CONTACT else 0
        d.p.pointerType, d.p.pointerFlags, d.p.ptPixelLocation = self.type, flags, wintypes.POINT(x, y)
        return bool(self._inject(self.dev, ctypes.byref(t), 1))

    def hover(self, x, y) -> bool:
        return self._send(x, y, self._IN_RANGE | self._UPDATE)

    def leave(self, x, y) -> bool:
        return self._send(x, y, self._UPDATE)

    def tap(self, x, y, hold=0.08) -> bool:
        ok = self._send(x, y, self._IN_RANGE | self._IN_CONTACT | self._DOWN)
        time.sleep(hold / 2)
        self._send(x, y, self._IN_RANGE | self._IN_CONTACT | self._UPDATE)
        time.sleep(hold / 2)
        if self.type == 2:
            return self._send(x, y, self._UP) and ok
        ok = self._send(x, y, self._IN_RANGE | self._UP) and ok
        return self.leave(x, y) and ok

    def close(self):
        if self.dev:
            user32.DestroySyntheticPointerDevice(ctypes.c_void_p(self.dev))
            self.dev = None


_VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "return": 0x0D,
       "esc": 0x1B, "escape": 0x1B, "space": 0x20, " ": 0x20, "tab": 0x09, "backspace": 0x08, "delete": 0x2E,
       "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23,
       "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D}
_VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
_EXT_VK = {0x25, 0x26, 0x27, 0x28, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x2E}


def _vk(key: str) -> int:
    k = str(key).lower()
    if k in _VK:
        return _VK[k]
    if len(k) == 1 and (k.isalpha() or k.isdigit()):
        return ord(k.upper())
    vk = user32.VkKeyScanW(ctypes.c_wchar(k[0])) & 0xFF if len(k) == 1 else 0xFF
    if vk == 0xFF:
        raise ValueError(f"unknown key: {key}")
    return vk


def _key(key: str, up: bool) -> _INPUT:
    vk = _vk(key)
    scan = user32.MapVirtualKeyW(vk, 0)                       # MAPVK_VK_TO_VSC
    flags = _SCANCODE | (_KEYUP if up else 0) | (_EXTENDED if vk in _EXT_VK else 0)
    return _INPUT(1, _INPUTUNION(ki=_KEYBDINPUT(0, scan, flags, 0, 0)))


def key_down(key: str) -> None:
    _send(_key(key, False))


def key_up(key: str) -> None:
    _send(_key(key, True))
