"""macOS input check (run by the build on a Mac): clicks, keys, paste and scroll sent the way the macro sends them to
Roblox (Quartz events) must reach a real window at the right spot; the capture must follow the game window; a window
on top of the game must be noticed and never clicked through.

If macOS hasn't given this program Accessibility (the build machine may not have), events are silently dropped:
then the event checks are reported as SKIPPED instead of failing, and everything else is still checked."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import macplat as M  # noqa: E402
import tkinter as tk  # noqa: E402

import ps99lib as L  # noqa: E402

root = tk.Tk()
root.title("PS99 input test")
root.geometry("600x400+200+150")
root.attributes("-topmost", True)
got = {"a": 0, "b": 0, "red": 0, "wheel": 0, "down_at": None}
ba = tk.Button(root, text="A", width=10, height=3, command=lambda: got.__setitem__("a", got["a"] + 1))
ba.place(x=40, y=40)
bb = tk.Button(root, text="B", width=10, height=3, command=lambda: got.__setitem__("b", got["b"] + 1))
bb.place(x=300, y=40)
ent = tk.Entry(root, width=40)
ent.place(x=40, y=180)
red = tk.Label(root, text="", bg="#ff0000", width=6, height=2)
red.place(x=480, y=170)
red.bind("<Button-1>", lambda e: got.__setitem__("red", got["red"] + 1))
pad = tk.Frame(root, width=200, height=100, bg="grey")
pad.place(x=300, y=260)
pad.bind("<MouseWheel>", lambda e: got.__setitem__("wheel", got["wheel"] + e.delta))
root.bind_all("<Button-1>", lambda e: got.__setitem__("down_at", (e.x_root, e.y_root)), add="+")
results, skipped = [], []
TRUSTED = M.accessibility_ok()


def centre(w):
    return w.winfo_rootx() + w.winfo_width() / 2, w.winfo_rooty() + w.winfo_height() / 2


def check(name, ok, info="", needs_events=False):
    if needs_events and not ok and not TRUSTED:
        skipped.append(name)
        print("SKIP " + name + "  (no Accessibility permission on this machine: macOS drops the events)"
              + (f"  ({info})" if info else ""), flush=True)
        return
    results.append(ok)
    print(("OK   " if ok else "FAIL ") + name + (f"  ({info})" if info else ""), flush=True)


def pump(t):
    end = time.time() + t
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def run():
    try:
        from AppKit import NSApplication
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:
        pass
    root.lift()
    root.focus_force()
    pump(1.0)
    print(f"     Accessibility: {'yes' if TRUSTED else 'no'}; Screen Recording: "
          f"{'yes' if M.screen_recording_ok() else 'no'}; {M.pixels_per_point():.0f} px/pt", flush=True)
    # (the macro's coordinates are relative to the captured area; nothing captured yet = the desktop)
    L.ORIGIN[0] = L.ORIGIN[1] = 0.0
    x, y = centre(ba)
    L.click(x, y)
    pump(0.4)
    check("cursor really moved there", tuple(round(v) for v in M.cursor_pos()) == (round(x), round(y)),
          f"{M.cursor_pos()} want ({x:.0f},{y:.0f})", needs_events=True)
    check("click lands on button A", got["a"] == 1 and got["b"] == 0,
          f"a={got['a']} b={got['b']} at={got['down_at']} want=({x:.0f},{y:.0f})", needs_events=True)
    x, y = centre(bb)
    L.click(x, y)
    pump(0.4)
    check("click lands on button B", got["b"] == 1, f"a={got['a']} b={got['b']}", needs_events=True)
    L.click(*centre(ent))
    pump(0.3)
    L.press("e")
    L.press("backspace")
    L.press("g")
    pump(0.2)
    clip_before = "my own clipboard text"
    M.set_clipboard(clip_before)
    L.paste_text(" Titanic Bead Jelly Shark")
    pump(0.8)
    check("keys + Cmd+V paste reach the text box", ent.get() == "g Titanic Bead Jelly Shark", repr(ent.get()),
          needs_events=True)
    check("your clipboard is put back afterwards", M.get_clipboard() == clip_before, repr(M.get_clipboard()))
    L.move_to(*centre(pad), wiggle=2)
    pump(0.2)
    L.scroll(-3)
    pump(0.5)
    check("mouse wheel reaches the window under the mouse", got["wheel"] != 0, f"delta={got['wheel']}",
          needs_events=True)

    # capture only "Roblox" (this test window stands in for it), find something in that picture, click it
    import numpy as np
    me = os.getpid()
    # (this window is "always on top", which macOS puts on a higher layer than a normal game window)
    M._is_roblox = lambda w: w["pid"] == me and w["w"] >= 300 and w["h"] >= 200 and w["title"] == "PS99 input test"
    root.geometry("600x400+260+190")              # moved: the capture must follow the window
    pump(0.8)
    scr = L.Screen()
    img = scr.grab()
    want = (round(root.winfo_width() * scr.scale), round(root.winfo_height() * scr.scale))
    got_wh = (img.shape[1], img.shape[0])
    check("captures only the game window (inside, without the title bar)",
          abs(got_wh[0] - want[0]) <= 2 and abs(got_wh[1] - want[1]) <= 2,
          f"{got_wh[0]}x{got_wh[1]} vs window {want[0]}x{want[1]} at {scr.scale} px/pt; origin {L.ORIGIN}, "
          f"window at {root.winfo_rootx()},{root.winfo_rooty()}")
    check("origin = top-left of the window's inside", abs(L.ORIGIN[0] - root.winfo_rootx()) <= 1
          and abs(L.ORIGIN[1] - root.winfo_rooty()) <= 1, f"{L.ORIGIN} vs {root.winfo_rootx()},{root.winfo_rooty()}")
    ys, xs = np.where((img[:, :, 2] > 200) & (img[:, :, 1] < 60) & (img[:, :, 0] < 60))     # the red label
    check("the red patch is in the picture where it is on screen", len(xs) > 0 and
          abs(xs.mean() / scr.scale - (red.winfo_rootx() - root.winfo_rootx() + red.winfo_width() / 2)) < 4,
          f"found {len(xs)} red px")
    if len(xs):
        L.click(xs.mean() / scr.scale, ys.mean() / scr.scale)
        pump(0.4)
    check("click on something found in the window picture lands on it", got["red"] == 1,
          f"red={got['red']}, found {len(xs)} red px", needs_events=True)

    # another window on top of "Roblox": noticed, and never clicked through
    cover = tk.Toplevel(root)
    cover.title("Cover window")
    cover.attributes("-topmost", True)
    cover.geometry(f"300x220+{red.winfo_rootx() - 60}+{red.winfo_rooty() - 60}")
    pump(0.8)
    M._WL["t"] = 0
    # (both windows belong to this one program here, so tell them apart by window, like two apps would be)
    rb = M.find_roblox()
    M._is_roblox = lambda w: w["wid"] == rb["wid"]
    M.roblox_at.__globals__["find_roblox"] = lambda: rb
    rx, ry = centre(red)
    win, title = M.window_at(rx, ry)
    check("finds the window on top at a point", win is not None and win["wid"] != rb["wid"],
          f"{title!r} wid={win and win['wid']} roblox wid={rb['wid']}")
    orig_at = M.roblox_at

    def roblox_at_by_window(x, y):
        w, t = M.window_at(x, y)
        return (w is None or w["wid"] == rb["wid"]), t
    M.roblox_at = roblox_at_by_window
    ok, t = M.roblox_at(rx, ry)
    check("won't click through it", not ok, f"{ok} {t!r}")
    before = got["red"]
    class FastClock:                             # (the macro waits up to 15 s for the window to go: skip ahead)
        n = 0

        @staticmethod
        def time():
            FastClock.n += 1
            return FastClock.n * 20.0
    FastClock.sleep = staticmethod(time.sleep)
    L._roblox_is_there.__globals__["time"] = FastClock
    L.click(xs.mean() / scr.scale if len(xs) else 0, ys.mean() / scr.scale if len(xs) else 0)
    L._roblox_is_there.__globals__["time"] = time
    pump(0.4)
    check("the macro's click is held back while it's covered", got["red"] == before, f"red={got['red']}")
    M.roblox_at = orig_at
    cover.destroy()
    pump(0.3)

    # fast capture (ScreenCaptureKit stream) vs the plain way, on a window that keeps changing (like the game)
    import fastcap_mac
    anim = tk.Canvas(root, width=120, height=60, highlightthickness=0)
    anim.place(x=40, y=260)
    box = {"left": root.winfo_rootx(), "top": root.winfo_rooty(), "width": 500, "height": 380}
    plain_t, fast_t, diffs = [], [], []
    for i in range(40):
        anim.configure(bg=f"#{(i * 37) % 256:02x}{(i * 91) % 256:02x}80")
        pump(0.03)
        t0 = time.time()
        f = fastcap_mac.grab(box, scr.scale, M.capture)
        fast_t.append(time.time() - t0)
        t0 = time.time()
        p = M.capture(box, scr.scale)
        plain_t.append(time.time() - t0)
        if f is not None and p is not None and f.shape == p.shape:
            diffs.append(float(np.mean(np.abs(f.astype(np.int16) - p.astype(np.int16)))))
    st = fastcap_mac.status()
    med = lambda v: sorted(v)[len(v) // 2] * 1000
    print(f"     fast capture: {st}; median {med(fast_t):.1f} ms/grab vs plain {med(plain_t):.1f} ms; "
          f"median picture difference {sorted(diffs)[len(diffs) // 2] if diffs else -1:.1f}", flush=True)
    check("fast capture (ScreenCaptureKit) works and matches the plain picture",
          st.startswith("on") and diffs and sorted(diffs)[len(diffs) // 2] < 12, st)
    check("fast capture is faster than the plain way", med(fast_t) < med(plain_t),
          f"{med(fast_t):.1f} vs {med(plain_t):.1f} ms")

    # stop key listener starts (event tap if Input Monitoring is allowed, else key polling)
    err = M.start_stop_hotkey("f3", lambda: None)
    check("stop key listener", err == "", f"{err or M.hotkey_mode()}")
    t = time.time()
    lines = M.ocr(np.full((60, 400, 3), 255, np.uint8)) if M.vision_available() else ["(no Vision)"]
    check("Vision text reader answers", isinstance(lines, list), f"{(time.time() - t) * 1000:.0f} ms")
    root.destroy()


def safe_run():
    try:
        run()
    except Exception:
        import traceback
        traceback.print_exc()
        results.append(False)
        print("FAIL the test itself crashed", flush=True)
        try:
            root.destroy()
        except Exception:
            pass


root.after(300, safe_run)
root.mainloop()
print(f"INPUT TEST: {'ALL OK' if results and all(results) else 'SOMETHING FAILED'}"
      + (f" ({len(skipped)} event checks skipped: no Accessibility on this machine)" if skipped else ""))
sys.exit(0 if results and all(results) else 1)
