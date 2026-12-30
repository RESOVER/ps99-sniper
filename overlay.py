"""The overlay in the game's free top-right corner (Windows): which pet the macro is looking for right now, what it is
doing, and the cheapest price seen of every pet.

It is only a picture on top of Roblox: clicks go straight through it, and Windows leaves it out of every screen capture,
so the macro never sees it. If Windows can't do that, it isn't shown at all."""
import ctypes
import threading
import time

BACK, TEXT, MUTED, GOOD, BAD, GOLD = "#101113", "#ededf0", "#a9aab3", "#7fd6a8", "#f28b82", "#f0c65a"
DOING, GLOW = "#b3a8ff", "#9d90ff"
COLOURS = {"": DOING, "good": GOOD, "bad": BAD, "quiet": MUTED}
SPANS = {"15": ("Last 15 minutes", "15 min"), "30": ("Last 30 minutes", "30 min"), "60": ("Last hour", "1 hour"),
         "session": ("This session", "")}

WIDTH, PAD, TOP, ROW, MORE, FOOT, MOST = 388, 16, 44, 38, 16, 24, 6     # in the pixels of a 1920 x 1009 game
MARGIN = 14
GLIDE, FADE = 0.45, 0.28                     # seconds: the highlight moves on / a text changes


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x * x * x if x < 0.5 else 1 - (2 - 2 * x) ** 3 / 2


def short_name(name: str) -> str:
    first, _, rest = name.partition(" ")
    return rest if rest and first.lower() in ("titanic", "gargantuan", "huge") else name


class Fading:
    """Something shown on the board that changes softly: the old one fades out while the new one fades in."""

    def __init__(self, value=None):
        self.value, self.old, self.t = value, None, -9.0

    def set(self, value, now):
        if value != self.value:
            self.old, self.value, self.t = self.value, value, now

    def parts(self, now):
        k = ease((now - self.t) / FADE)
        return ((self.old, 1 - k), (self.value, k)) if k < 1 else ((self.value, 1.0),)

    def moving(self, now):
        return now - self.t < FADE + 0.05


class Board:
    """The picture. pets: [{"key", "name", "variant", "icon" (a PIL picture or None)}] in the list's order."""

    def __init__(self, pets, scale=1.0, stop_key="F8"):
        self.pets, self.s, self.stop_key = pets, scale, stop_key.upper()
        self.at = {p["key"]: i for i, p in enumerate(pets)}
        self.rows = min(MOST, len(pets))
        self.size = (self._px(WIDTH), self._px(TOP + ROW * self.rows + MORE + FOOT))
        self.head, self.span = Fading(("Running", GOOD)), Fading("")
        self.clock = ""
        self.price = [Fading(("", MUTED, "")) for _ in pets]
        self.doing = [Fading(("", DOING)) for _ in pets]
        self.frm = self.to = 0.0
        self.t, self.dur = -9.0, GLIDE
        self.lit = Fading(False)                             # (nothing is highlighted before the first search)
        self._texts, self._fonts, self._icons, self._base = {}, {}, {}, None
        self._names = self._short_names()

    def _px(self, v):
        return round(v * self.s)

    # ---- what it shows ----
    def set_doing(self, key, text, kind, now):
        i = self.at.get(key)
        if i is None:
            return
        self.doing[i].set((text, COLOURS.get(kind, DOING)), now)
        if not self.lit.value:
            self.frm = self.to = float(i)
            self.lit.set(True, now)
        elif i != self.to:
            self.frm, self.to, self.t = self.focus(now), float(i), now
            self.dur = GLIDE + 0.05 * max(0.0, abs(self.to - self.frm) - 1)

    def set_price(self, i, price, colour, when, now):
        self.price[i].set((price, colour, when), now)

    def focus(self, now) -> float:
        return self.frm + (self.to - self.frm) * ease((now - self.t) / self.dur)

    def moving(self, now) -> bool:
        return now - self.t < self.dur + 0.05 or any(f.moving(now) for f in (self.head, self.span, self.lit, *self.price, *self.doing))

    # ---- drawing ----
    def _font(self, size, bold):
        if (size, bold) not in self._fonts:
            import card
            self._fonts[size, bold] = card._font(size * self.s / card.K, bold)
        return self._fonts[size, bold]

    def _width(self, text, size, bold=False) -> float:
        return self._font(size, bold).getlength(text) / self.s

    def _short_names(self):
        """Each name as long as it fits: "Golden Trick Or Treat Hippo" -> "Golden Hippo"."""
        room = WIDTH - 2 * PAD - 28 - 12 - 12 - 128            # (128: a price and its time)
        full = [(p["variant"] + " " if p["variant"] != "Normal" else "") + short_name(p["name"]) for p in self.pets]
        out = []
        for p, name in zip(self.pets, full):
            if self._width(name, 15, True) > room:
                last = (p["variant"] + " " if p["variant"] != "Normal" else "") + p["name"].split()[-1]
                same = [q for q in self.pets if q["variant"] == p["variant"] and q["name"].split()[-1] == p["name"].split()[-1]]
                if len(same) == 1 and last != name:
                    name = last
                while self._width(name, 15, True) > room and len(name) > 4:
                    name = name.rstrip("…")[:-1].rstrip() + "…"
            out.append(name)
        return out

    def _text(self, text, size, colour, bold=False):
        """A line of text as its own little picture (kept: most of them stay the same for a long time)."""
        from PIL import Image, ImageDraw
        k = (text, size, colour, bold)
        if k not in self._texts:
            if len(self._texts) > 250:
                self._texts.clear()
            f = self._font(size, bold)
            mask = Image.new("L", (max(1, round(f.getlength(text)) + 4), self._px(size * 1.5)), 0)
            ImageDraw.Draw(mask).text((1, mask.height * 0.74), text, font=f, fill=255, anchor="ls")
            im = Image.new("RGBA", mask.size, colour)
            im.putalpha(mask)
            self._texts[k] = im
        return self._texts[k]

    def _put(self, on, im, x, y, alpha=1.0, right=False, middle=True):
        """x, y in design pixels; y: the middle of the line (or its top edge)."""
        if alpha <= 0.004 or im is None:
            return
        if alpha < 0.996:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
        px, py = round(x * self.s) - (im.width if right else 0), round(y * self.s - (im.height / 2 if middle else 0))
        if py >= on.height or py + im.height <= 0:
            return
        if py < 0:
            im, py = im.crop((0, -py, im.width, im.height)), 0
        on.alpha_composite(im, (max(0, px), py))

    def _icon(self, i):
        from PIL import Image, ImageDraw
        if i not in self._icons:
            n, pic, im = self._px(28), self.pets[i].get("icon"), None
            if pic is not None:
                im = pic.convert("RGB").resize((n, n), Image.LANCZOS).convert("RGBA")
                if "shiny" in self.pets[i]["variant"].lower():
                    import card
                    im = card.shine(pic.convert("RGB").resize((n * 3, n * 3), Image.LANCZOS), n * 3 // 5).resize(
                        (n, n), Image.LANCZOS).convert("RGBA")
                mask = Image.new("L", (n * 4, n * 4), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, n * 4 - 1, n * 4 - 1), radius=n * 4 // 5, fill=255)
                im.putalpha(mask.resize((n, n), Image.LANCZOS))
            self._icons[i] = im
        return self._icons[i]

    def _box(self, w, h, r, colour, alpha):
        from PIL import Image, ImageDraw
        w, h, r = self._px(w), self._px(h), self._px(r)
        mask = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius=r * 4, fill=round(255 * alpha))
        im = Image.new("RGBA", (w, h), colour)
        im.putalpha(mask.resize((w, h), Image.LANCZOS))
        return im

    def draw(self, now):
        from PIL import Image
        if self._base is None:
            self._base = Image.new("RGBA", self.size)
            self._base.alpha_composite(self._box(WIDTH, self.size[1] / self.s, 14, BACK, 0.93))
            self._put(self._base, self._text(f"{self.stop_key} to stop", 12, MUTED), WIDTH - PAD, self.size[1] / self.s - 14, 0.6,
                      right=True)
            self._glow = self._box(WIDTH - 2 * PAD + 16, ROW + MORE, 10, GLOW, 0.24)
        im = self._base.copy()
        # the top line
        for (word, colour), a in self.head.parts(now):
            self._put(im, self._dot(colour), PAD, 24, a)
            t = self._text(word, 15, TEXT, True)
            self._put(im, t, PAD + 17, 24, a)
            self._put(im, self._text(self.clock, 15, MUTED), PAD + 17 + t.width / self.s + 5, 24, a)
        for span, a in self.span.parts(now):
            self._put(im, self._text("Cheapest seen" + (f", {span}" if span else ""), 14, MUTED), WIDTH - PAD, 24, a, right=True)
        # the pets: the highlighted one is taller, and the others make room while the highlight glides past them
        lit = sum(a for on, a in self.lit.parts(now) if on)
        f = self.focus(now)
        n = len(self.pets)
        scroll = min(max(0.0, f - (self.rows - 1) / 2), n - self.rows) * ROW if n > self.rows else 0.0
        part = Image.new("RGBA", (self.size[0], self._px(ROW * self.rows + MORE)))
        self._put(part, self._glow, PAD - 8, f * ROW - scroll, lit, middle=False)
        y = -scroll
        for i in range(n):
            k = max(0.0, 1 - abs(i - f)) * lit
            h = ROW + MORE * k
            if -h < y < ROW * self.rows + MORE:
                self._row(part, i, y + h / 2, k, now)
            y += h
        im.alpha_composite(part, (0, self._px(TOP)))
        return im

    def _dot(self, colour):
        from PIL import Image, ImageDraw
        k = ("dot", colour)
        if k not in self._texts:
            n = max(5, self._px(9))
            mask = Image.new("L", (n * 8, n * 8), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, n * 8 - 1, n * 8 - 1), fill=255)
            im = Image.new("RGBA", (n, n), colour)
            im.putalpha(mask.resize((n, n), Image.LANCZOS))
            self._texts[k] = im
        return self._texts[k]

    def _row(self, on, i, mid, k, now):
        x = PAD + 28 + 12
        self._put(on, self._icon(i), PAD, mid)
        up = mid - 9.5 * k                                   # (the name moves up, what it is doing comes in below it)
        self._put(on, self._text(self._names[i], 15, TEXT), x, up, 1 - k)
        self._put(on, self._text(self._names[i], 15, TEXT, True), x, up, k)
        for (price, colour, when), a in self.price[i].parts(now):
            self._put(on, self._text(when, 14, MUTED), WIDTH - PAD, mid, a, right=True)
            self._put(on, self._text(price, 15, colour, True), WIDTH - PAD - (72 if when else 0), mid, a, right=True)
        for (text, colour), a in self.doing[i].parts(now):
            if k > 0.02 and text:
                self._put(on, self._text(self._fit(text), 14, colour), x, mid + 9.5, a * k)

    def _fit(self, text):
        room = WIDTH - 2 * PAD - 28 - 12 - 126
        while self._width(text, 14) > room and len(text) > 4:
            text = text.rstrip("…")[:-1].rstrip() + "…"
        return text


class Overlay:
    """Shows the board while the macro runs. It has its own thread, and nothing that goes wrong in it can reach the macro."""

    def __init__(self, sniper, icons, span="session", log=None):
        self.sniper, self.icons, self.span, self.log = sniper, icons, span if span in SPANS else "session", log or (lambda _t: None)
        self._quit, self.why, self.shown = False, "", False
        self.frames, self.busy = 0, 0.0                      # (how much work it is, for the build's check)
        self.thread = threading.Thread(target=self._run, daemon=True, name="overlay")
        self.thread.start()

    def close(self):
        self._quit = True

    def _run(self):
        try:
            self._loop()
        except Exception as e:
            self.why = f"{type(e).__name__}: {e}"
            self.log(f"(The overlay stopped: {self.why})")

    def _pets(self):
        import prices
        out = []
        for p in self.sniper.pets:
            shiny = p["shiny"] is True
            imgs = self.icons.get(" ".join(p["name"].lower().split())) or {}
            out.append({"key": prices.key(p["name"], p["variant"], shiny), "name": p["name"], "variant": prices.words(p["variant"], shiny).capitalize(),
                        "icon": imgs.get("g" if p["variant"] == "golden" else "n") or imgs.get("n"), "max": p["max_price"]})
        return out

    def _look(self, board, now):
        """What the macro says it is doing, the prices and the time -> onto the board."""
        import prices
        import ps99lib as L
        sn = self.sniper
        d = sn.doing
        if d:
            board.set_doing(*d, now)
        board.head.set(("Paused", GOLD) if sn.paused else ("Reconnecting", GOLD) if sn._outage else ("Running", GOOD), now)
        board.span.set(SPANS[self.span][1], now)
        mins = int(time.time() - sn.stats["started"]) // 60
        clock = f"{mins // 60}h {mins % 60}m" if mins >= 60 else f"{mins}m"
        changed, board.clock = clock != board.clock, clock
        for i, p in enumerate(board.pets):
            e = sn.prices.lowest(p["key"], self.span) if sn.prices else None
            if e:
                board.set_price(i, L.fmt_price(e[0]), GOOD if e[0] <= p["max"] else BAD, prices.clock(e[1]), now)
            else:
                board.set_price(i, "none yet" if self.span == "session" else "none", MUTED, "", now)
        return changed

    _hwnd = None

    def _game(self, W):
        """Roblox's game area (left, top, width, height) in desktop pixels, or None. (Its own look: winplat's remembered
        window belongs to the macro.)"""
        from ctypes import wintypes as T
        u = W.user32
        if not self._hwnd or not u.IsWindow(self._hwnd):
            self._hwnd = W.find_roblox()
        r, p = T.RECT(), T.POINT(0, 0)
        if not self._hwnd or u.IsIconic(self._hwnd) or not u.GetClientRect(self._hwnd, ctypes.byref(r)) or r.right < 300 or r.bottom < 200:
            return None
        u.ClientToScreen(self._hwnd, ctypes.byref(p))
        return p.x, p.y, r.right, r.bottom

    def _loop(self):
        import winplat as W
        win = Window()
        try:
            if not win.hidden_from_capture:
                self.why = "this Windows version can't keep it out of the macro's screenshots"
                self.log(f"(No overlay: {self.why}. It needs Windows 10 version 2004 or newer.)")
                return
            board, place, alpha, last = None, None, 0.0, 0.0
            dirty, step = True, time.perf_counter()
            while True:
                win.pump()
                now = time.perf_counter()
                if now - last > 0.25:
                    last = now
                    r = self._game(W) if not self._quit else None
                    if r:
                        s = min(2.0, max(0.65, min(r[2] / 1920, r[3] / 1009)))
                        if board is None or abs(board.s - s) > 0.01:
                            board, dirty = Board(self._pets(), s, str(self.sniper.S.get("stop_key", "f8"))), True
                        spot = (round(r[0] + r[2] - board.size[0] - MARGIN * s), round(r[1] + MARGIN * s))
                        dirty, place = dirty or spot != place, spot
                    # only where Roblox itself is on top (not over your other windows)
                    top = W.window_at(place[0] + board.size[0] / 2, place[1] + board.size[1] / 2)[0] if r else None
                    want = bool(top) and int(top) == int(self._hwnd)
                    if want and self.shown:
                        win.on_top()                         # (a click can lift a full-screen game above it)
                if board is None:
                    if self._quit:
                        return
                    time.sleep(0.1)
                    continue
                dirty = self._look(board, now) or dirty
                goal = 1.0 if want and not self._quit else 0.0
                if alpha != goal:
                    d = (now - step) / 0.3
                    alpha, dirty = (min(goal, alpha + d) if goal > alpha else max(goal, alpha - d)), True
                step = now
                if alpha <= 0 and goal <= 0:
                    if self.shown:
                        win.show(False)
                        self.shown = False
                    if self._quit:
                        return
                    time.sleep(0.1)
                    dirty = True
                    continue
                if dirty or board.moving(now):
                    t = time.perf_counter()
                    win.paint(board.draw(now), place, ease(alpha))
                    if not self.shown:
                        win.show(True)
                        self.shown = True
                    dirty = False
                    self.frames, self.busy = self.frames + 1, self.busy + time.perf_counter() - t
                    time.sleep(max(0.002, 1 / 60 - (time.perf_counter() - now)))
                else:
                    time.sleep(0.05)
        finally:
            win.close()


class Window:
    """A see-through window on top of the others: clicks go through it, it never takes the focus, and screen captures
    don't have it (hidden_from_capture)."""
    _proc = None

    def __init__(self):
        from ctypes import wintypes as W
        self.u, self.g, self.k = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "gdi32", "kernel32"))
        u, g = self.u, self.g
        Proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = (W.HWND, W.UINT, W.WPARAM, W.LPARAM), ctypes.c_ssize_t
        u.CreateWindowExW.restype = W.HWND
        u.CreateWindowExW.argtypes = (W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, *(ctypes.c_int,) * 4, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
        u.SetWindowDisplayAffinity.argtypes = (W.HWND, W.DWORD)
        u.UpdateLayeredWindow.argtypes = (W.HWND, W.HDC, W.LPVOID, W.LPVOID, W.HDC, W.LPVOID, W.DWORD, W.LPVOID, W.DWORD)
        u.SetWindowPos.argtypes = (W.HWND, W.HWND, *(ctypes.c_int,) * 4, W.UINT)
        u.ShowWindow.argtypes, u.DestroyWindow.argtypes = (W.HWND, ctypes.c_int), (W.HWND,)
        u.PeekMessageW.argtypes = (W.LPVOID, W.HWND, W.UINT, W.UINT, W.UINT)
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = W.HDC, (W.HDC,)
        g.CreateDIBSection.restype = W.HBITMAP
        g.CreateDIBSection.argtypes = (W.HDC, W.LPVOID, W.UINT, W.LPVOID, W.HANDLE, W.DWORD)
        g.SelectObject.restype, g.SelectObject.argtypes = W.HGDIOBJ, (W.HDC, W.HGDIOBJ)
        g.DeleteObject.argtypes, g.DeleteDC.argtypes = (W.HGDIOBJ,), (W.HDC,)
        self.k.GetModuleHandleW.restype, self.k.GetModuleHandleW.argtypes = W.HMODULE, (W.LPCWSTR,)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [("style", W.UINT), ("proc", Proc), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", W.HINSTANCE),
                        ("icon", W.HANDLE), ("cursor", W.HANDLE), ("brush", W.HANDLE), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]
        inst = self.k.GetModuleHandleW(None)
        if Window._proc is None:                             # (kept for good: Windows calls it as long as the class exists)
            Window._proc = Proc(lambda h, m, w, p: u.DefWindowProcW(h, m, w, p))
            wc = WNDCLASS(0, Window._proc, 0, 0, inst, None, None, None, None, "PS99SniperOverlay")
            u.RegisterClassW(ctypes.byref(wc))
        # layered, click-through, always on top, not in the taskbar, never active
        self.hwnd = u.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, "PS99SniperOverlay", "PS99 Sniper overlay", 0x80000000,
                                      0, 0, 10, 10, None, None, inst, None)
        if not self.hwnd:
            raise OSError(f"no window ({ctypes.get_last_error()})")
        self.hidden_from_capture = bool(u.SetWindowDisplayAffinity(self.hwnd, 0x11))       # WDA_EXCLUDEFROMCAPTURE
        self._size, self._bmp, self._bits = None, None, None
        self._dc = g.CreateCompatibleDC(None)

    def pump(self):
        from ctypes import wintypes as W
        m = W.MSG()
        while self.u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1):
            self.u.DispatchMessageW(ctypes.byref(m))

    def show(self, on):
        self.u.ShowWindow(self.hwnd, 8 if on else 0)         # (shown without taking the focus)
        if on:
            self.on_top()

    def on_top(self):
        self.u.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def paint(self, im, place, alpha):
        import numpy as np
        from ctypes import wintypes as W
        w, h = im.size
        if self._size != (w, h):
            class HEAD(ctypes.Structure):
                _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD), ("bits", W.WORD),
                            ("comp", W.DWORD), ("img", W.DWORD), ("x", W.LONG), ("y", W.LONG), ("used", W.DWORD), ("imp", W.DWORD)]
            head, bits = HEAD(ctypes.sizeof(HEAD), w, -h, 1, 32), ctypes.c_void_p()
            bmp = self.g.CreateDIBSection(None, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
            if not bmp:
                raise OSError("no bitmap")
            old = self.g.SelectObject(self._dc, bmp)
            if self._bmp:
                self.g.DeleteObject(self._bmp)
            else:
                self._first = old
            self._bmp, self._size = bmp, (w, h)
            self._bits = np.ctypeslib.as_array((ctypes.c_uint8 * (w * h * 4)).from_address(bits.value)).reshape(h, w, 4)
        a = np.asarray(im)                                   # Windows wants BGRA with the colours times the alpha
        k = a[:, :, 3:].astype(np.uint16)
        self._bits[:, :, :3] = (a[:, :, 2::-1] * k + 127) // 255
        self._bits[:, :, 3] = a[:, :, 3]
        pos, size, src = W.POINT(*place), W.SIZE(w, h), W.POINT(0, 0)
        blend = (ctypes.c_ubyte * 4)(0, 0, round(255 * alpha), 1)
        if not self.u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self._dc, ctypes.byref(src), 0,
                                          ctypes.byref(blend), 2):
            raise OSError(f"couldn't draw ({ctypes.get_last_error()})")

    def close(self):
        self.u.DestroyWindow(self.hwnd)
        if self._bmp:
            self.g.SelectObject(self._dc, self._first)
            self.g.DeleteObject(self._bmp)
        self.g.DeleteDC(self._dc)
