"""Windows test (CI): a stand-in "Roblox" window is killed while the macro runs; the macro must notice, open it again
and carry on, without ever clicking on the desktop."""
import logging
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GAME = """
import tkinter as tk, ctypes, sys
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = tk.Tk(); r.title("Roblox"); r.geometry(sys.argv[1]); r.configure(bg="#203040")
if sys.argv[2] == "max": r.state("zoomed")
if sys.argv[3] != "0":
    r.after(int(sys.argv[3]), lambda: tk.Frame(r, bg="#ff00ff").place(x=0, y=0, width=80, height=80))
if len(sys.argv) > 4: r.protocol("WM_DELETE_WINDOW", lambda: None)       # (hangs: doesn't close when asked)
r.mainloop()
"""


def window(size="800x500+40+40", state="normal", loads_after=3000, hangs=False):
    return subprocess.Popen([sys.executable, "-c", GAME, size, state, str(loads_after)] + ["hangs"] * hangs)


def wait(what, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.1)
    return False


def main():
    import hidden as H
    import ps99lib as L
    import sniper as S
    import winplat as W
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    L.notify = lambda *a, **k: None
    opened = []

    def open_game(own=False):
        opened.append(window())
        join(plays_as[0])
    H.open_game = open_game
    plays_as = [111]

    game = window(state="max", loads_after=300)
    assert wait(W.roblox_open), "the stand-in window wasn't found"
    s = S.Sniper.__new__(S.Sniper)
    s.S, s.log, s.screen = dict(S.DEFAULTS), logging.getLogger("sniper"), L.Screen()
    s.stopped, s._favs_open, s._tiles, s._park = False, True, 1, 1

    def loaded(name, img=None, **k):                          # the pink corner stands for the Supercomputer icon
        if name != "supercomputer_icon":
            return None
        b, g, r = (int(v) for v in img[40, 40])
        return (b, g, r) == (255, 0, 255) or None
    s.visible = loaded
    s._find_roblox_dialog = lambda *a, **k: None
    assert wait(lambda: L.W.roblox_rect() and W._ROBLOX["zoomed"]), "maximized wasn't seen"
    assert wait(s._in_game), "the game's picture wasn't seen"
    assert s.handle_closed() is False, "said closed while it was open"
    assert L.game_picture()[1] != "Roblox is closed"

    # who is playing, from Roblox's log (names and numbers made up)
    import tempfile
    W.ROBLOX_LOGS = tempfile.mkdtemp()

    def join(number, name="", ago=0.0):
        file = f"0.1_{time.strftime('%Y%m%dT%H%M%S', time.gmtime(time.time() - ago))}Z_Player_{number}_last.log"
        with open(os.path.join(W.ROBLOX_LOGS, file), "a", encoding="utf-8") as f:
            f.write(f"x [FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:1, sid:a, userid:{number}, \n")
            if name:
                f.write(f'x doTeleport: "UserId"%3a{number}%2c"UserName"%3a"{name}"%2c\n')
    game.kill()
    game.wait()
    game = window(state="max", loads_after=300)
    join(111, "MainAccount")
    join(333, "OtherDesktop", ago=60)                         # a second Roblox, on the normal desktop, begun earlier
    assert wait(lambda: W.roblox_open() and W.roblox_account() != ("", ""))
    assert W.roblox_account() == ("111", "MainAccount"), W.roblox_account()
    s.account = W.roblox_account()

    game.kill()                                               # the crash
    game.wait()
    box = window("260x120+300+300", loads_after=0)            # ... and the little box it leaves behind
    time.sleep(2)
    assert not W.roblox_open(), "the crash box was taken for the game"
    assert L.game_picture()[1] == "Roblox is closed", L.game_picture()[1]
    assert W.roblox_at(700, 500)[0] is False, "it would have clicked on the desktop"
    t = time.time()
    assert s.handle_closed() is True
    assert len(opened) == 1 and opened[0].poll() is None, "not opened exactly once"
    assert box.poll() is not None, "the crash box is still there"
    assert W.roblox_open() and W._ROBLOX["zoomed"], "not maximized again"
    assert s._favs_open is False
    assert s._outage and not s._outage["pinged"]
    s._back()
    # open for too long: closed and opened again, once
    s.S["restart_hours"], s._next_age_look = 1, 0.0
    assert 0 < time.time() - W.roblox_started() < 120, "its age is wrong"
    assert s.restart_if_old() is False and len(opened) == 1, "restarted too early"
    s.S["restart_hours"], s._next_age_look = 1 / 3600, 0.0
    old = W.roblox_started()
    assert s.restart_if_old() is True
    assert len(opened) == 2 and opened[0].poll() is not None and opened[1].poll() is None, "not closed and opened once"
    assert W.roblox_started() > old and W._ROBLOX["zoomed"], "not a new one, or not maximized again"
    s._back()
    assert s.restart_if_old() is False, "looked again right away"
    s.S["restart_hours"], s._next_age_look = 0, 0.0
    assert s.restart_if_old() is False and len(opened) == 2, "restarted although it's off"
    # too much memory: the same, although it hasn't been open for long
    used, pc = W.roblox_memory()
    print(f"the stand-in uses {used * 1024:.0f} MB, this PC has {pc:.1f} GB")
    assert 0.003 < used < 0.5 and 2 < pc < 2000
    s.S.update(restart_hours=6, restart_gb=used * 2)
    s.MEMORY_REST, s._next_age_look = 0, 0.0
    assert s.restart_if_old() is False and len(opened) == 2, "restarted with little memory in use"
    s.S["restart_gb"], s._next_age_look = used / 2, 0.0
    s.MEMORY_REST = 600
    assert s.restart_if_old() is False and len(opened) == 2, "restarted again right after it was opened"
    s.MEMORY_REST, s._next_age_look = 0, 0.0
    assert s.restart_if_old() is True and len(opened) == 3 and opened[1].poll() is not None and opened[2].poll() is None
    s._back()
    s.S["restart_hours"] = 0
    print("Restarted because it was open for too long, and because of its memory: OK")
    # a game that gives no answers any more and doesn't close when it is asked to
    for g in opened:
        g.kill()
        g.wait()
    opened[:] = [None]
    time.sleep(1)
    hung = window(state="max", loads_after=300, hangs=True)
    assert wait(W.roblox_open)
    s.pets, s.STUCK_AFTER, s._ticked = [], 1.0, 0.0
    try:
        for _ in range(100):
            s.check_stop()
            time.sleep(0.1)
        raise AssertionError("the stuck alarm didn't go off")
    except S.Stuck:
        s._unstick()
    assert hung.poll() is not None, "the hung game is still there"
    assert len(opened) == 2 and opened[1].poll() is None and W.roblox_open(), "not opened again once"
    s.STUCK_AFTER = 600.0
    s._answered()
    s._back()
    assert s._unstuck == 0
    print("Stuck: the hung game was ended and opened again: OK")
    opened.pop(0)
    opened[0].kill()
    opened[0].wait()
    plays_as[0] = 222                                         # the next time it opens as somebody else
    time.sleep(1)
    try:
        s.handle_closed()
        raise AssertionError("went on with the wrong account")
    except S.Stop:
        assert s.stopped and "different account than MainAccount" in s.stop_reason, s.stop_reason
    opened[1].kill()
    print("Another account after reopening: stopped OK")
    print(f"Roblox crashed and was opened again: OK ({time.time() - t:.0f} s)")


def startup_apps():
    """The hidden desktop closes what Windows opened there by itself, and nothing else."""
    import shutil
    import tempfile
    import winreg
    import comtypes.client
    import winplat as W
    folder = os.path.realpath(tempfile.mkdtemp(prefix="strt_"))
    cmd = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
    run, going = r"Software\Microsoft\Windows\CurrentVersion\Run", {}
    link = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "strt_test.lnk")
    try:
        for name in (r"Chat\Update.exe", r"Chat\app-1\Chat.exe", r"Tray\Tray.exe", r"Mine\Mine.exe", r"Browser\chrome.exe"):
            path = os.path.join(folder, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copy2(cmd, path)
            if not name.endswith("Update.exe"):
                going[name] = subprocess.Popen([path, "/k"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run) as k:
            winreg.SetValueEx(k, "strt_chat", 0, winreg.REG_SZ, f'"{folder}\\Chat\\Update.exe" --processStart Chat.exe')
            winreg.SetValueEx(k, "strt_web", 0, winreg.REG_SZ, f"{folder}\\Browser\\chrome.exe --hidden")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        s = comtypes.client.CreateObject("WScript.Shell", dynamic=True).CreateShortcut(link)
        s.TargetPath = os.path.join(folder, "Tray", "Tray.exe")
        s.Save()
        time.sleep(1)
        names = W.close_startup_apps()
        time.sleep(1)
        left = {n for n, p in going.items() if p.poll() is None}
        assert left == {r"Mine\Mine.exe", r"Browser\chrome.exe"}, (left, names, W.startup_programs())
        assert {"Chat", "Tray"} <= set(names), names
        print(f"Startup apps closed, the others go on: OK ({names})")
    finally:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run) as k:
            for v in ("strt_chat", "strt_web"):
                try:
                    winreg.DeleteValue(k, v)
                except OSError:
                    pass
        if os.path.exists(link):
            os.remove(link)
        for p in going.values():
            p.kill()


if __name__ == "__main__":
    startup_apps()
    main()
