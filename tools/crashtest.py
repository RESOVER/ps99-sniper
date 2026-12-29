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
r.mainloop()
"""


def window(size="800x500+40+40", state="normal", loads_after=3000):
    return subprocess.Popen([sys.executable, "-c", GAME, size, state, str(loads_after)])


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


def own_browser():
    """The macro's own browser: it opens next to other Edge windows, only its own windows are closed, nothing stays."""
    import tempfile
    import hidden as H
    exe, mine = H.browser_exe(), tempfile.mkdtemp()
    assert exe, "no Edge or Chrome found"
    H.BROWSER_FOLDER = tempfile.mkdtemp()
    yours = subprocess.Popen([exe, f"--user-data-dir={mine}", "--no-first-run", "about:blank"])
    own, H.BROWSER_FOLDER = H.BROWSER_FOLDER, mine
    assert wait(H.browser_windows, 40), "the other browser didn't open"
    H.BROWSER_FOLDER = own
    assert not H.browser_windows(), "took the other browser for the macro's"
    for _ in range(2):                                        # (the second one joins the browser that is already open)
        H.open_browser("about:blank")
        assert wait(H.browser_windows, 40), "the macro's browser didn't open"
        time.sleep(3)
    n = len(H.browser_windows())
    H.close_browser()
    assert wait(lambda: not H.browser_windows(), 20), "the macro's browser stayed open"
    H.open_browser("about:blank")                             # and again with the folder it already has
    assert wait(H.browser_windows, 40), "didn't open a second time"
    time.sleep(2)
    H.close_browser()
    assert wait(lambda: not H.browser_windows(), 20), "stayed open the second time"
    H.BROWSER_FOLDER = mine
    assert H.browser_windows(), "closed the other browser too"
    H.close_browser()
    yours.wait(20)
    print(f"The macro's own browser ({os.path.basename(exe)}, {n} windows closed): OK")


if __name__ == "__main__":
    main()
    own_browser()
