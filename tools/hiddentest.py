"""Build check, runs INSIDE the hidden desktop: a test window is seen with the app's own capture and clicked with the
app's own mouse input, before and while the hidden desktop's window is minimized. --verdict (outside): judge its notes."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
out = sys.argv[-1]
notes = os.path.join(out, "hidden_probe.txt")

if sys.argv[1] == "--verdict":
    lines = open(notes).read().splitlines() if os.path.exists(notes) else []
    # the window is minimized (with the file hidden.minimize() makes) from ~25 s to ~55 s after the first click
    good = [ln for ln in lines if " ok=True" in ln]
    times = [float(ln.split()[0]) for ln in good]
    ok = len(good) >= 20 and max(times) > 55 and len(good) >= 0.9 * len(lines)
    clip = open(os.path.join(out, "hidden_clip.txt")).read() if os.path.exists(os.path.join(out, "hidden_clip.txt")) else ""
    print(f"what was copied outside arrives inside: {clip == 'copied-outside'} ({clip[:40]!r})")
    ok = ok and clip == "copied-outside"
    shown = os.path.exists(os.path.join(out, "overlay_outside.txt"))
    print(f"the overlay can be seen in the hidden desktop's window: {shown}")
    ok = ok and shown
    said = open(os.path.join(out, "hd.txt"), errors="replace").read() if os.path.exists(os.path.join(out, "hd.txt")) else ""
    print(f"it minimized itself when it was asked to: {'minimized: True' in said}")
    ok = ok and "minimized: True" in said
    print(f"{len(good)} of {len(lines)} clicks seen and landed, the last after {max(times or [0]):.0f} s: {'OK' if ok else 'FAILED'}")
    sys.exit(0 if ok else 1)

import winplat as W  # noqa: E402

W.dpi_aware()
import tkinter as tk  # noqa: E402

import numpy as np  # noqa: E402

import ps99lib as L  # noqa: E402

root = tk.Tk()
root.title("Roblox")
root.geometry("500x300+60+60")
root.attributes("-topmost", True)
state = {"n": 0}
COLORS = ("#ff0000", "#00ff00", "#0000ff")
RGB = ((255, 0, 0), (0, 255, 0), (0, 0, 255))


def pressed():
    state["n"] += 1
    btn.configure(bg=COLORS[state["n"] % 3], activebackground=COLORS[state["n"] % 3])


btn = tk.Button(root, bg=COLORS[0], activebackground=COLORS[0], relief="flat", command=pressed)
btn.place(x=100, y=60, width=300, height=180)
t0 = time.time()


def pump(t):
    end = time.time() + t
    while time.time() < end:
        root.update()
        time.sleep(0.01)


pump(1)
import hidden  # noqa: E402
import overlaytest  # noqa: E402

over = overlaytest.start(marker=True)                             # on top of the button that is clicked and looked at below
pump(2)

W.set_clipboard("Titanic Pet Name")                               # (the inner clipboard, as the macro leaves it)
with open(os.path.join(out, "hidden_clip.txt"), "w") as f:
    f.write(hidden.pc_clipboard().strip())
while time.time() - t0 < 120:
    n = state["n"]
    L.click(btn.winfo_rootx() + 250, btn.winfo_rooty() + 50)      # its colour changes when the click lands
    pump(0.7)
    img = L.capture_screen()
    b, g, r = img[btn.winfo_rooty() + 30 - int(L.ORIGIN[1]), btn.winfo_rootx() + 200 - int(L.ORIGIN[0])][:3]
    want = RGB[(n + 1) % 3]
    seen_it = overlaytest.has_marker(img)                           # (the macro's own picture must not have the overlay)
    ok = over.shown and not seen_it and state["n"] == n + 1 and np.abs(np.array([int(r), int(g), int(b)]) - want).max() < 12
    with open(notes, "a") as f:
        f.write(f"{time.time() - t0:6.1f} clicks={state['n']} seen=({r},{g},{b}) want={want} overlay={over.shown} {over.why} "
                f"in the capture={seen_it} ok={ok}\n")
    if state["n"] == 12:
        import mss
        import mss.tools
        with mss.mss() as m:
            s = m.grab(m.monitors[1])
            mss.tools.to_png(s.rgb, s.size, output=os.path.join(out, "dist", "room.png"))
    pump(0.5)
