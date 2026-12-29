"""Windows test (CI) of the overlay: it is really on screen, the macro's own pictures don't have it, clicks go through it,
it never takes the focus, it hides under other windows, and it leaves nothing behind.
--outside <folder>: can the overlay in the hidden desktop be seen in that desktop's window? (called from outside)"""
import os
import subprocess
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402

GAME = """
import tkinter as tk, ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = tk.Tk(); r.title("Roblox"); r.geometry("960x600+20+20"); r.configure(bg="#203040")
r.bind("<Button-1>", lambda e: r.configure(bg="#604020"))
r.attributes("-topmost", True); r.after(500, lambda: r.attributes("-topmost", False)); r.focus_force(); r.mainloop()
"""


def has_marker(img) -> bool:
    b, g, r = (img[:, :, i].astype(int) for i in range(3))
    return int(((r > 200) & (b > 200) & (g < 70)).sum()) > 25


def start(marker=False, span="session"):
    """An overlay with a pretend macro. marker: with a pet icon in pure pink, easy to find in a picture."""
    from PIL import Image

    import overlay
    import prices
    names = ("Titanic Bead Jelly Shark", "Gargantuan Santa Dominus", "Titanic Trick Or Treat Hippo")
    pets = [{"name": n, "variant": "normal", "shiny": False, "max_price": 5 * 10 ** 9} for n in names]
    kept = prices.Prices(os.path.join(os.environ.get("TEMP", "."), "no-such-folder"))
    kept.seen(prices.key(names[0]), 6_980_000_000)
    kept.seen(prices.key(names[1]), 4_500_000_000)
    sn = types.SimpleNamespace(pets=pets, prices=kept, paused=False, _outage=None, S={"stop_key": "f3"},
                               stats={"started": time.time() - 4320}, doing=(prices.key(names[0]), "Searching", ""))
    icons = {n.lower(): {"n": Image.new("RGB", (64, 64), "#ff00ff")} for n in names} if marker else {}
    return overlay.Overlay(sn, icons, span, log=print)


def wait(what, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


def outside(folder):
    import mss
    import mss.tools
    with mss.mss() as m:
        s = m.grab(m.monitors[0])
        if has_marker(np.array(s)):
            open(os.path.join(folder, "overlay_outside.txt"), "w").close()
            mss.tools.to_png(s.rgb, s.size, output=os.path.join(folder, "dist", "outside.png"))


def main():
    import ctypes

    import mss
    import mss.tools

    import fastcap
    import prices
    import ps99lib as L
    import winplat as W
    W.dpi_aware()
    game = subprocess.Popen([sys.executable, "-c", GAME])
    assert wait(W.roblox_open), "the stand-in window wasn't found"
    time.sleep(1.5)
    x, y, w, h = W.roblox_rect()
    front = W.user32.GetForegroundWindow()
    o = start(marker=True)
    assert wait(lambda: o.shown or o.why), "nothing happened"
    assert o.shown, f"not shown: {o.why}"
    time.sleep(1.0)
    box = {"left": x + w // 2, "top": y, "width": w // 2, "height": h}
    with mss.mss() as m:
        plain = lambda: np.array(m.grab(box))[:, :, :3]      # noqa: E731
        assert not has_marker(plain()), "the normal capture has the overlay in it"
        assert np.abs(plain().astype(int) - (0x40, 0x30, 0x20)).max() < 6, "the normal capture isn't the bare game"
        fast = fastcap.grab(box, lambda _b: plain())
        assert not has_marker(fast), "the fast capture has the overlay in it"
        assert np.abs(fast.astype(int) - (0x40, 0x30, 0x20)).max() < 6, "the fast capture isn't the bare game"
        print("captures without the overlay: OK, fast capture", fastcap.status())
        # switch the hiding off for a moment: is it really there?
        u = ctypes.windll.user32
        find = u.FindWindowW
        find.restype, find.argtypes = ctypes.c_void_p, (ctypes.c_wchar_p, ctypes.c_wchar_p)
        assert find("PS99SniperOverlay", None), "its window is gone"
        assert W.roblox_at(x + w - 60, y + 60)[0], "the macro would think another window covers the game"
        assert W.roblox_covered_by((x, y, w, h)) == [], "the macro would say the game is covered"
        assert W.user32.GetForegroundWindow() == front, "it took the focus"
        L.click(x + w - 60, y + 60)
        assert wait(lambda: np.abs(plain().astype(int) - (0x20, 0x40, 0x60)).max() < 6, 5), "the click didn't go through"
        print("the click went through: OK")
        # it moves on softly, and that is cheap
        n, t = o.frames, time.time()
        for k in range(12):
            o.sniper.doing = (prices.key(o.sniper.pets[k % 3]["name"]), f"Searching {k}", "")
            time.sleep(0.5)
        fps, ms = (o.frames - n) / (time.time() - t), 1000 * o.busy / o.frames
        print(f"{fps:.0f} pictures a second while it moves, {ms:.1f} ms each")
        assert fps > 25, "not smooth"
        n = o.frames
        time.sleep(2)
        assert o.frames - n <= 2, "it keeps drawing when nothing changes"
        # another window on top: it hides
        cover = subprocess.Popen([sys.executable, "-c", f"import tkinter as tk; r = tk.Tk(); r.title('Other'); "
                                  f"r.geometry('{w}x{h}+{x}+{y}'); r.attributes('-topmost', True); r.mainloop()"])
        assert wait(lambda: not o.shown), "it stayed on top of another window"
        cover.kill()
        assert wait(lambda: o.shown), "it didn't come back"
    o.close()
    o.thread.join(5)
    assert not o.thread.is_alive() and not o.why, o.why
    gdi = W.user32.GetGuiResources
    me = W.kernel32.GetCurrentProcess
    me.restype, gdi.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_uint)
    before = gdi(me(), 0)
    for _ in range(12):
        o = start()
        assert wait(lambda: o.shown), o.why
        o.close()
        o.thread.join(5)
    print("window handles before and after 12 more:", before, gdi(me(), 0))
    assert gdi(me(), 0) <= before + 3, "it leaves things behind"
    # and what it looks like: this time without hiding it from captures
    import overlay
    real = overlay.Window.__init__

    def visible(self):
        real(self)
        self.u.SetWindowDisplayAffinity(self.hwnd, 0)
    overlay.Window.__init__ = visible
    o = start(marker=True)
    assert wait(lambda: o.shown), o.why
    time.sleep(1.2)
    with mss.mss() as m:
        s = m.grab(box)
        assert has_marker(np.array(s)), "it isn't really on the screen"
        os.makedirs("dist", exist_ok=True)
        mss.tools.to_png(s.rgb, s.size, output="dist/overlay.png")
        import base64
        print("OVERLAYPNG " + base64.b64encode(open("dist/overlay.png", "rb").read()).decode())
    o.close()
    o.thread.join(5)
    game.kill()
    print("Overlay: OK")


if __name__ == "__main__":
    if "--outside" in sys.argv:
        outside(sys.argv[-1])
    else:
        main()
