"""The hidden desktop (Windows): Roblox and the macro in a second desktop that can be minimized.
The window itself is hidden_desktop/HiddenDesktop.cs; this is the app's side of it."""
import ctypes
import os
import shutil
import subprocess
import sys
import time

import paths as P

NAME = "PS99 Hidden Desktop.exe"
SHIPPED = os.path.join(P.APP_DIR, "hidden_desktop", NAME)
FOLDER = os.path.join(P.DATA_DIR, "hidden_desktop")          # it runs from here, so updating the app can't close it
SESSION = os.path.join(FOLDER, "session.txt")
GAME = "roblox://placeId=8737899170"                         # Pet Simulator 99


def in_room() -> bool:
    """Is this app running inside the hidden desktop?"""
    if not P.IS_WIN:
        return False
    if "--room" in sys.argv:
        return True
    try:                                                     # (reopened after an update: no --room)
        sid = ctypes.c_ulong()
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
        with open(SESSION) as f:
            return int(f.read()) == sid.value
    except (OSError, ValueError):
        return False


def available() -> bool:
    return P.IS_WIN and P.FROZEN and os.path.exists(SHIPPED) and not in_room()


def is_open() -> bool:
    """Is the hidden desktop's window open (on this desktop)?"""
    if not P.IS_WIN:
        return False
    k = ctypes.windll.kernel32
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x100000, False, "Local\\PS99SniperHiddenDesktop")
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
    return bool(h)


def open_window() -> None:
    os.makedirs(FOLDER, exist_ok=True)
    exe = os.path.join(FOLDER, NAME)
    shutil.copy2(SHIPPED, exe)                               # (always this version's; the old one is replaced)
    subprocess.Popen([exe, sys.executable, SESSION], cwd=FOLDER, close_fds=True)


def pc_clipboard() -> str:
    """What was copied on the normal desktop (asked for only when you paste in here). "" if there is no text."""
    for _ in range(3):
        try:
            with open(r"\\.\pipe\PS99SniperClipboard", "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:                                      # (busy for a moment, or an older window without this)
            time.sleep(0.1)
    return ""


# ---- a login of its own for the macro's Roblox ----
# A roblox:// link plays on whatever account the Roblox app still holds, and playing on another account anywhere on the PC
# changes that. The website's Play always uses the account that browser is logged in to. So the macro can have a browser
# of its own: Edge with its own folder. You log in there once, on Roblox's own page; this app never sees or stores the
# password or the login.
BROWSER_FOLDER = os.path.join(P.DATA_DIR, "browser")
START_PAGE = "https://www.roblox.com/games/start?placeId=8737899170"
LOGIN_PAGE = "https://www.roblox.com/login"


def browser_exe() -> str:
    """Edge (it is on every Windows PC), or Chrome."""
    if not P.IS_WIN:
        return ""
    import winreg
    for name in ("msedge.exe", "chrome.exe"):
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                path = winreg.QueryValue(root, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + name).strip('"')
            except OSError:
                continue
            if os.path.exists(path):
                return path
    return ""


def open_browser(page: str) -> None:
    """The macro's own browser window, apart from the one you use."""
    exe = browser_exe()
    if not exe:
        raise OSError("Microsoft Edge wasn't found")
    os.makedirs(BROWSER_FOLDER, exist_ok=True)
    end = time.time() + 15
    while _browser_mark() and not browser_windows() and time.time() < end:
        time.sleep(0.2)                                      # (still closing: it would swallow the new window)
    subprocess.Popen([exe, f"--user-data-dir={BROWSER_FOLDER}", "--no-first-run", "--no-default-browser-check",
                      "--hide-crash-restore-bubble", "--disable-background-mode", "--disk-cache-size=50000000",
                      "--new-window", page], close_fds=True)


def _browser_mark():
    """A running Edge or Chrome has a hidden window named after its folder: the macro's own, None if it isn't running."""
    from ctypes import wintypes as W
    find = ctypes.windll.user32.FindWindowExW
    find.restype, find.argtypes = W.HWND, (W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
    return find(W.HWND(-3), None, "Chrome_MessageWindow", BROWSER_FOLDER)      # (-3: among the hidden windows)


def browser_windows() -> list:
    """The windows of the macro's own browser on this desktop (never those of the browser you use)."""
    from ctypes import wintypes as W
    user, mark = ctypes.windll.user32, _browser_mark()
    if not mark:
        return []
    owner, found = W.DWORD(), []
    user.GetWindowThreadProcessId(W.HWND(mark), ctypes.byref(owner))

    def each(hwnd, _):
        pid = W.DWORD()
        user.GetWindowThreadProcessId(W.HWND(hwnd), ctypes.byref(pid))
        if pid.value == owner.value and user.IsWindowVisible(W.HWND(hwnd)):
            found.append(hwnd)
        return True
    user.EnumWindows(ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)(each), 0)
    return found


def close_browser() -> None:
    """Close the macro's own browser (politely, so it keeps its login)."""
    if P.IS_WIN:
        for hwnd in browser_windows():
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)            # WM_CLOSE


def open_game(own_login=False) -> None:
    """Open Pet Simulator 99. own_login: through the macro's own browser, so always on that account."""
    if own_login:
        open_browser(START_PAGE)
    else:
        os.startfile(GAME)
