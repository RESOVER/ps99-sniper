"""Windows input check (run by the build): clicks, keys, paste and scroll sent the way the macro sends them
to Roblox (SendInput) must reach a real window at the right spot."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import winplat as W  # noqa: E402

W.dpi_aware()
import tkinter as tk  # noqa: E402

import ps99lib as L  # noqa: E402

root = tk.Tk()
root.geometry("600x400+200+150")
root.attributes("-topmost", True)
got = {"a": 0, "b": 0, "red": 0, "wheel": 0, "down_at": None}
ba = tk.Button(root, text="A", width=10, height=3, command=lambda: got.__setitem__("a", got["a"] + 1))
ba.place(x=40, y=40)
bb = tk.Button(root, text="B", width=10, height=3, command=lambda: got.__setitem__("b", got["b"] + 1))
bb.place(x=300, y=40)
ent = tk.Entry(root, width=40, font=("Segoe UI", 14))
ent.place(x=40, y=180)
red = tk.Button(root, text="", bg="#ff0000", activebackground="#ff0000", width=6, height=2, relief="flat",
                command=lambda: got.__setitem__("red", got["red"] + 1))
red.place(x=480, y=170)
pad = tk.Frame(root, width=200, height=100, bg="grey")
pad.place(x=300, y=260)
pad.bind("<MouseWheel>", lambda e: got.__setitem__("wheel", got["wheel"] + e.delta))
root.bind_all("<Button-1>", lambda e: got.__setitem__("down_at", (e.x_root, e.y_root)), add="+")
results = []


def centre(w):
    return w.winfo_rootx() + w.winfo_width() / 2, w.winfo_rooty() + w.winfo_height() / 2


def check(name, ok, info=""):
    results.append(ok)
    print(("OK   " if ok else "FAIL ") + name + (f"  ({info})" if info else ""), flush=True)


def pump(t):
    end = time.time() + t
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def run():
    root.lift()
    root.focus_force()
    pump(1.0)
    x, y = centre(ba)
    L.click(x, y)
    pump(0.4)
    check("click lands on button A", got["a"] == 1 and got["b"] == 0, f"a={got['a']} b={got['b']} at={got['down_at']} want=({x:.0f},{y:.0f})")
    check("cursor really moved there", W.cursor_pos() == (round(x), round(y)), f"{W.cursor_pos()}")
    x, y = centre(bb)
    L.click(x, y)
    pump(0.4)
    check("click lands on button B", got["a"] == 1 and got["b"] == 1, f"a={got['a']} b={got['b']}")
    L.click(*centre(ent))
    pump(0.3)
    L.press("e")
    L.press("backspace")
    L.press("g")
    pump(0.2)
    L.paste_text(" Titanic Bead Jelly Shark")
    pump(0.6)
    check("keys + paste reach the text box", ent.get() == "g Titanic Bead Jelly Shark", repr(ent.get()))
    L.move_to(*centre(pad), wiggle=2)
    pump(0.2)
    L.scroll(-3)
    pump(0.4)
    check("mouse wheel reaches the window under the mouse", got["wheel"] < 0, f"delta={got['wheel']}")

    # the touch test's own pointers (an ordinary window like this one gets them as mouse clicks)
    for kind, w, key in (("touch", ba, "a"), ("pen", bb, "b")):
        n, p = got[key], W.OwnPointer(kind)
        p.tap(*centre(w))
        pump(0.6)
        p.close()
        check(f"{kind} tap lands on its button", got[key] == n + 1, f"{got[key] - n} press(es), at={got['down_at']}")

    # capture only "Roblox" (this test window stands in for it), find a button in that picture, click it
    import ctypes
    import numpy as np
    hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
    W.find_roblox = lambda: hwnd
    W._ROBLOX["hwnd"] = None
    root.geometry("600x400+260+190")              # moved: the capture must follow the window
    pump(0.5)
    scr = L.Screen()
    img = scr.grab()
    want = (root.winfo_width(), root.winfo_height())
    check("captures only the game window", (img.shape[1], img.shape[0]) == want,
          f"{img.shape[1]}x{img.shape[0]} vs window {want[0]}x{want[1]}; origin {L.ORIGIN}")
    ys, xs = np.where((img[:, :, 2] > 200) & (img[:, :, 1] < 60) & (img[:, :, 0] < 60))     # the red button
    if len(xs):
        L.click(xs.mean() / scr.scale, ys.mean() / scr.scale)
        pump(0.4)
    check("click on something found in the window picture lands on it", got["red"] == 1,
          f"red={got['red']}, found {len(xs)} red px")
    # another window on top of "Roblox": noticed, and never clicked through
    cover = tk.Toplevel(root)
    cover.title("Cover window")
    cover.attributes("-topmost", True)
    cover.geometry(f"260x200+{red.winfo_rootx() - 40}+{red.winfo_rooty() - 40}")
    pump(0.6)
    covered = W.roblox_covered_by(W.roblox_rect())
    check("notices a window lying on top of the game", "Cover window" in covered, f"{covered}")
    rx, ry = red.winfo_rootx() + red.winfo_width() / 2, red.winfo_rooty() + red.winfo_height() / 2
    ok, title = W.roblox_at(rx, ry)
    check("won't click through it", not ok and title == "Cover window", f"{ok} {title!r}")
    cover.destroy()
    pump(0.3)
    import fastcap
    print("     fast capture: " + fastcap.status(), flush=True)
    check("notification shown natively (tray icon)", W.native_toast("PS99 Sniper test", "Input test notification"))
    W.remove_tray_icon()
    root.destroy()


root.after(300, run)
root.mainloop()
print("INPUT TEST: " + ("ALL OK" if results and all(results) else "SOMETHING FAILED"))
sys.exit(0 if results and all(results) else 1)
