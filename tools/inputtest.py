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
got = {"a": 0, "b": 0, "wheel": 0, "down_at": None}
ba = tk.Button(root, text="A", width=10, height=3, command=lambda: got.__setitem__("a", got["a"] + 1))
ba.place(x=40, y=40)
bb = tk.Button(root, text="B", width=10, height=3, command=lambda: got.__setitem__("b", got["b"] + 1))
bb.place(x=300, y=40)
ent = tk.Entry(root, width=40, font=("Segoe UI", 14))
ent.place(x=40, y=180)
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
    root.destroy()


root.after(300, run)
root.mainloop()
print("INPUT TEST: " + ("ALL OK" if results and all(results) else "SOMETHING FAILED"))
sys.exit(0 if results and all(results) else 1)
