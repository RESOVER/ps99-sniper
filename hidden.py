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
MINIMIZE = os.path.join(FOLDER, "minimize")                  # (its window looks for this file)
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
    """The app in there gets --go: it opens the game and starts the macro (App.room_go)."""
    os.makedirs(FOLDER, exist_ok=True)
    exe = os.path.join(FOLDER, NAME)
    shutil.copy2(SHIPPED, exe)                               # (always this version's; the old one is replaced)
    subprocess.Popen([exe, sys.executable, SESSION, "--go"], cwd=FOLDER, close_fds=True)


def minimize() -> None:
    """(called in the hidden desktop) Its window on the normal desktop minimizes itself."""
    try:
        with open(MINIMIZE, "w"):
            pass
    except OSError:
        pass


def pc_clipboard() -> str:
    """What was copied on the normal desktop (asked for only when you paste in here). "" if there is no text."""
    for _ in range(3):
        try:
            with open(r"\\.\pipe\PS99SniperClipboard", "rb") as f:
                return f.read().decode("utf-8", "replace")
        except OSError:                                      # (busy for a moment, or an older window without this)
            time.sleep(0.1)
    return ""


def open_game(own=False) -> None:
    """own: as the macro's own Windows user, with its own Roblox login (only in here; see gameuser.py)."""
    if own and in_room():
        import gameuser                                      # (never the normal login instead: that's another account)
        gameuser.open_game(GAME)
    else:
        os.startfile(GAME)
