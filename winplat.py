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
            down = bool(user32.GetAsyncKeyState(_HOTKEY["vk"]) & 0x8000)
            if down and not was and _HOTKEY["cb"]:
                try:
                    _HOTKEY["cb"]()
                except Exception:
                    pass
            was = down
            time.sleep(0.02)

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


def toast(title: str, message: str, sound: str = "Glass") -> None:
    """A Windows notification banner (runs in the background, never slows the macro)."""
    beep(sound)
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
