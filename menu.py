#!/usr/bin/env python3
"""PS99 Gargantuan Sniper - control menu (dark theme, matches the PS99 Trade Calculator)."""
from __future__ import annotations

import collections
import datetime
import functools
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter
import unicodedata
from tkinter import filedialog, messagebox, simpledialog

import customtkinter as ctk

import prices
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P
from discord_hook import FOUND_ROLE

CFG = P.CFG_PATH
NEW_ICONS = P.NEW_ICONS
UI_STATE = os.path.join(P.LOG_DIR, "ui_state.json")
WIN = P.IS_WIN


def _screenshot_dir() -> str:
    """Where Windows saves your screenshots (Pictures\\Screenshots)."""
    if WIN:
        for d in (os.path.expanduser("~/Pictures/Screenshots"), os.path.expanduser("~/OneDrive/Pictures/Screenshots"),
                  os.path.expanduser("~/Pictures")):
            if os.path.isdir(d):
                return d
        return os.path.expanduser("~")
    try:
        out = subprocess.run(["defaults", "read", "com.apple.screencapture", "location"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        if out and os.path.isdir(os.path.expanduser(out)):
            return os.path.expanduser(out)
    except Exception:
        pass
    return os.path.expanduser("~/Desktop")


def _ui_state() -> dict:
    try:
        with open(UI_STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ui_state_set(**kw) -> None:
    st = _ui_state()
    st.update(kw)
    try:
        os.makedirs(os.path.dirname(UI_STATE), exist_ok=True)
        with open(UI_STATE, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except Exception:
        pass


def pick_file(kind: str, message: str, filetypes, parent=None) -> str:
    """File picker that opens where that kind of file usually is, and then where you last picked one.
    kind: "icon" (starts in Downloads) or "screenshot" (starts where Windows saves screenshots)."""
    try:
        with open(UI_STATE, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}
    start = state.get(kind + "_dir")
    if not start or not os.path.isdir(start):
        start = os.path.expanduser("~/Downloads") if kind == "icon" else _screenshot_dir()
    opts = dict(title=message, initialdir=start, filetypes=filetypes)
    if parent is not None:
        opts["parent"] = parent
    try:
        path = filedialog.askopenfilename(**opts)
    except Exception:
        path = ""
    if path:
        state[kind + "_dir"] = os.path.dirname(path)
        try:
            os.makedirs(os.path.dirname(UI_STATE), exist_ok=True)
            with open(UI_STATE, "w", encoding="utf-8") as f:
                json.dump(state, f)
        except Exception:
            pass
    return path or ""
VARIANTS = ["Normal", "Golden", "Rainbow"]          # each of them can be shiny, too
# function keys only: the macro itself types pet names and presses E, so a letter key would stop it
STOP_KEYS = [f"F{i}" for i in range(1, 13)]

# ---- palette ("Quiet sidebar") -------------------------------------------------------
BG = "#101113"         # window and sidebar
PANEL = "#17181b"      # the page
CARD = "#1a1b1f"       # the macro box in the sidebar
INNER = "#232429"      # selected / hovered, boxes on a page
FIELD = "#101113"      # text fields
LINE = "#26272c"       # thin lines between rows
BORDER = "#34353b"
SWITCH_OFF = "#3a3b42"
TEXT = "#ededf0"
MUTED = "#a9aab3"
ACCENT = "#9d90ff"
ACCENT_HOVER = "#8b7df2"
LINK = "#b3a8ff"
ON_ACCENT = "#14131d"  # text on the accent colour
GOLD = "#f0c65a"
GOOD = "#7fd6a8"
BAD = "#f28b82"
FAMILY = "Segoe UI" if sys.platform == "win32" else None      # macOS: the system font (San Francisco)


@functools.lru_cache(maxsize=None)
def F(size=14, weight="normal"):
    """(one font object per size, shared by every widget: hundreds of them made the window slow to open)"""
    return ctk.CTkFont(family=FAMILY, size=size, weight=weight) if FAMILY else ctk.CTkFont(size=size, weight=weight)


@functools.lru_cache(maxsize=None)
def semibold(size):
    """Between normal and bold."""
    return ctk.CTkFont(family="Segoe UI Semibold", size=size) if WIN else F(size, "bold")


def library_names() -> list[str]:
    try:
        return sorted(p["name"] for p in P.library_pets())
    except Exception:
        return []


def load_cfg() -> dict:
    if os.path.exists(CFG):
        with open(CFG, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def norm(s: str) -> str:
    """To compare names: no capitals, accents or apostrophes (Valentine's = valentines, Piñata = pinata)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(c))
    return " ".join(re.sub(r"['’‘`´]", "", s.lower()).split())


def real_name(name: str, names) -> str:
    """The pet's name as the game writes it (the macro types it into the booth's search)."""
    name = " ".join(str(name).split())
    if norm(name) == "titanic pink balloon":                  # (its name in the app until v2.5.0)
        name = "Titanic Pink Balloon Cat"
    return next((n for n in names if norm(n) == norm(name)), name)


# ---- small styled widgets --------------------------------------------------------------
def primary(parent, text, cmd, **kw):
    kw = {"height": 40, "corner_radius": 10, "font": F(14, "bold"), **kw}
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=ON_ACCENT, **kw)


def secondary(parent, text, cmd, **kw):
    kw = {"height": 40, "corner_radius": 10, "font": F(14), **kw}
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color="transparent", hover_color=INNER, border_width=1,
                         border_color=BORDER, text_color=TEXT, **kw)


def link(parent, text, cmd, **kw):
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color="transparent", hover_color=INNER, text_color=LINK,
                         width=10, height=26, corner_radius=8, font=F(kw.pop("size", 13)), **kw)


def entry(parent, var, width, **kw):
    kw = {"height": 38, **kw}
    return ctk.CTkEntry(parent, textvariable=var, width=width, fg_color=FIELD, border_color=BORDER, border_width=1,
                        text_color=TEXT, corner_radius=9, font=F(14), **kw)


def label(parent, text, size=14, color=TEXT, weight="normal", **kw):
    return ctk.CTkLabel(parent, text=text, text_color=color, font=F(size, weight), **kw)


def line(parent):
    """A thin line between rows."""
    return tkinter.Frame(parent, height=1, bg=LINE, bd=0, highlightthickness=0)


@functools.lru_cache(maxsize=None)
def _switch_pictures():
    """The switch from off to on in 6 steps. Every switch shows these same pictures."""
    from PIL import Image, ImageColor, ImageDraw
    k, w, h, steps = 4, 42, 24, 5
    off, on = ImageColor.getrgb(SWITCH_OFF), ImageColor.getrgb(ACCENT)
    out = []
    for i in range(steps + 1):
        t = i / steps
        im = Image.new("RGBA", (w * k, h * k), (*off, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=h * k // 2,
                            fill=tuple(int(a + (b - a) * t) for a, b in zip(off, on)))
        x = (3 + (w - h) * t) * k
        d.ellipse((x, 3 * k, x + (h - 6) * k, (h - 3) * k), fill="#ffffff")
        out.append(ctk.CTkImage(light_image=im, dark_image=im, size=(w, h)))
    return out


@functools.lru_cache(maxsize=None)
def round_dot(colour, px=9):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (px * 6, px * 6), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, px * 6 - 1, px * 6 - 1), fill=colour)
    return ctk.CTkImage(light_image=im, dark_image=im, size=(px, px))


@functools.lru_cache(maxsize=None)
def gear(colour, px=17):
    """The settings icon."""
    import math
    from PIL import Image, ImageDraw
    n = px * 8
    c = n / 2
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(8):                                    # teeth: wide at the wheel, narrower at the tip
        a = math.pi * i / 4
        d.polygon([(c + r * n * math.cos(a + w), c + r * n * math.sin(a + w))
                   for r, w in ((.34, -.33), (.49, -.19), (.49, .19), (.34, .33))], fill=colour)
    d.ellipse((c - .37 * n, c - .37 * n, c + .37 * n, c + .37 * n), fill=colour)
    d.ellipse((c - .17 * n, c - .17 * n, c + .17 * n, c + .17 * n), fill=(0, 0, 0, 0))
    return ctk.CTkImage(light_image=im, dark_image=im, size=(px, px))


@functools.lru_cache(maxsize=None)
def _strokes(points, colour, w, h):
    from PIL import Image, ImageDraw
    k = 8
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d, p = ImageDraw.Draw(im), [(x * k, y * k) for x, y in points]
    d.line(p, fill=colour, width=int(1.6 * k), joint="curve")
    for x, y in (p[0], p[-1]):
        d.ellipse((x - .8 * k, y - .8 * k, x + .8 * k, y + .8 * k), fill=colour)
    return ctk.CTkImage(light_image=im, dark_image=im, size=(w, h))


def chevron(colour):
    return _strokes(((2, 3), (6, 7), (10, 3)), colour, 12, 10)


def tick(colour):
    return _strokes(((2, 6.5), (4.8, 9.3), (10, 3)), colour, 12, 12)


class Switch(ctk.CTkLabel):
    """An on/off switch for a BooleanVar."""

    def __init__(self, parent, var):
        self.var, self.at, self._job = var, 5 if var.get() else 0, None
        super().__init__(parent, text="", width=42, height=24, image=_switch_pictures()[self.at], cursor="hand2")
        self.bind("<Button-1>", lambda e: self.toggle())
        self._trace = var.trace_add("write", lambda *a: self._step())

    def toggle(self):
        self.var.set(not self.var.get())

    def _step(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        goal = 5 if self.var.get() else 0
        if self.at != goal:
            self.at += 1 if goal > self.at else -1
            self.configure(image=_switch_pictures()[self.at])
            self._job = self.after(16, self._step)

    def destroy(self):
        self.var.trace_remove("write", self._trace)
        if self._job:
            self.after_cancel(self._job)
        super().destroy()


def dropdown(parent, var, values, width, command=None):
    return ctk.CTkOptionMenu(parent, variable=var, values=values, width=width, height=38, fg_color=FIELD,
                             button_color=BORDER, button_hover_color=ACCENT, dropdown_fg_color=INNER,
                             dropdown_hover_color=BORDER, text_color=TEXT, corner_radius=9, font=F(14), command=command)


class Scroll(ctk.CTkScrollableFrame):
    """A scrolling page whose scrollbar is only there when there is something to scroll."""

    def __init__(self, parent):
        super().__init__(parent, fg_color=PANEL, corner_radius=0, scrollbar_button_color=PANEL,
                         scrollbar_button_hover_color=PANEL)
        self._bar_on = False
        self._parent_canvas.configure(yscrollcommand=self._moved, yscrollincrement=1)

    def _moved(self, lo, hi):
        self._scrollbar.set(lo, hi)
        on = float(lo) > 0.001 or float(hi) < 0.999
        if on != self._bar_on:
            self._bar_on = on
            self._scrollbar.configure(button_color=BORDER if on else PANEL, button_hover_color="#4a4b53" if on else PANEL)


def variant_colour(variant) -> str:
    import card
    return card.variant_colour(variant, MUTED)
ICON_PX = 48
# the pet table's columns after the pet itself: title, width
PET_COLS = (("Buy at or under", 108), ("Cheapest", 136), ("Search", 64), ("Ping if found", 94), ("Double check", 94), ("", 40))


NEAR = (5, 10, 15)               # "Ping if close": at most this % over the max price


def pet_columns(frame):
    frame.grid_columnconfigure(0, weight=1)
    for i, (_t, w) in enumerate(PET_COLS, 1):
        frame.grid_columnconfigure(i, minsize=w, weight=0)


@functools.lru_cache(maxsize=None)
def blank(px):
    """An empty picture (a label can't go back to having none)."""
    from PIL import Image
    im = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    return ctk.CTkImage(light_image=im, dark_image=im, size=(px, px))


def thumb(imgs, golden=False, px=ICON_PX, dim=False, shiny=False):
    """A pet's icon with round corners, or None if there is no icon. Shiny: with a silver frame and a sparkle."""
    if not imgs:
        return None
    from PIL import Image, ImageDraw, ImageEnhance
    k = 3
    im = (imgs.get("g" if golden else "n") or imgs.get("n")).convert("RGB").resize((px * k, px * k), Image.LANCZOS)
    if shiny:
        import card
        im = card.shine(im, px * k // 5)
    if dim:
        im = Image.blend(im, Image.new("RGB", im.size, PANEL), 0.5)
        im = ImageEnhance.Color(im).enhance(0.6)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, px * k - 1, px * k - 1), radius=px * k // 5, fill=255)
    im.putalpha(mask)
    return ctk.CTkImage(light_image=im, dark_image=im, size=(px, px))


def pet_icons() -> dict:
    """{norm(name): {"n": PIL image, "g": PIL image}} from the recognizer library's 64x64 icon copies."""
    import base64
    from PIL import Image
    out = {}
    try:
        pets = P.library_pets()
    except Exception:
        return out
    for x in pets:
        imgs = {}
        for k in ("n", "g"):
            v = x.get(k)
            try:
                if isinstance(v, str):
                    import ast
                    v = ast.literal_eval(v)
                raw = base64.b64decode(v["rgb64"])
                imgs[k] = Image.frombytes("RGB", (64, 64), raw)
            except Exception:
                pass
        if imgs:
            out[norm(x.get("name", ""))] = imgs
    return out


@functools.lru_cache(maxsize=4096)
def _words(text) -> tuple:
    return tuple(re.sub(r"[^a-z0-9 ]+", " ", norm(str(text)).replace("'", "")).split())


def _typos(a: str, b: str, most: int) -> int:
    """How many letters are wrong, missing, extra or swapped between a and b (more than `most`: most + 1)."""
    if abs(len(a) - len(b)) > most or sum((collections.Counter(a) - collections.Counter(b)).values()) > most:
        return most + 1                                    # (too many letters that aren't in the other one)
    before, row = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        older, before, row = before, row, [i]
        for j, y in enumerate(b, 1):
            v = min(before[j] + 1, row[-1] + 1, before[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                v = min(v, older[j - 2] + 1)
            row.append(v)
    return row[-1]


@functools.lru_cache(maxsize=20000)
def _word_typos(typed: str, word: str) -> int:
    """Typos in a word that may not be finished yet; 9 = another word."""
    if word.startswith(typed):
        return 0
    most = 0 if len(typed) < 3 else 1 if len(typed) < 6 else 2
    best = min(_typos(typed, word[:n], most) for n in {len(typed) - 1, len(typed), len(typed) + 1} if n > 0)
    return best if best <= most else 9


def suggest(typed: str, names: list[str], n: int = 5) -> list[str]:
    """The n known pets closest to what's typed: names that begin with it, then names with those words in them, then
    names with a few typos. With or without "Gargantuan" / "Titanic" in front."""
    q = _words(typed)
    if not q:
        return []
    line_, glued, found = " ".join(q), "".join(q), []
    for name in names:
        w = _words(name)
        if " ".join(w).startswith(line_):
            found.append((0, 0, name))
        elif " ".join(w[1:]).startswith(line_):
            found.append((0, 1, name))
        elif all(any(x.startswith(t) for x in w) for t in q):
            found.append((1, 0, name))
        elif len(glued) > 2 and glued in "".join(w):
            found.append((2, 0, name))
    if len(found) < n:
        have = {f[2] for f in found}
        for name in names:
            if name in have:
                continue
            w = _words(name)
            cost = sum(min(_word_typos(t, x) for x in w) for t in q)
            if cost >= 9 and len(glued) > 4:                       # (words written together or split)
                most = min(3, len(glued) // 4)
                cost = min((_typos(glued, whole[:k], most) for whole in ("".join(w), "".join(w[1:]))
                            for k in (len(glued) - 1, len(glued), len(glued) + 1)), default=9)
                cost = cost + 1 if cost <= most else 9
            if cost < 9:
                found.append((3, cost, name))
    return [name for _k, _c, name in sorted(found)[:n]]


class PetBox(ctk.CTkFrame):
    """The box for a pet's name: up to 5 suggestions under it while you type (small typos are fine), and the rest of the
    name filled in. Up / Down and Enter, Tab or a click takes a suggestion."""
    ROW = 36

    def __init__(self, app, parent, var, width):
        super().__init__(parent, fg_color="transparent")
        self.app, self.var, self.shown, self.at, self.list, self.rows = app, var, [], 0, None, []
        self.added = ""                          # "Titanic " put in front of what the user typed
        self.box = entry(self, var, width)
        self.box.pack()
        self._entry = self.box._entry
        for key, do in (("<Down>", lambda e: self._move(1)), ("<Up>", lambda e: self._move(-1)), ("<Return>", self._enter),
                        ("<KP_Enter>", self._enter), ("<Tab>", self._tab), ("<Escape>", self._escape)):
            self._entry.bind(key, do, add="+")
        self._entry.bind("<KeyRelease>", self._typed, add="+")
        self._entry.bind("<FocusOut>", lambda e: self.after(120, self._left), add="+")

    def _text(self) -> str:
        """What the user typed, without what was filled in for them."""
        text = self._entry.get()
        try:
            if self._entry.selection_present() and self._entry.index("sel.last") == len(text):
                text = text[:self._entry.index("sel.first")]
        except tkinter.TclError:
            pass
        if self.added and text.startswith(self.added):
            return text[len(self.added):]
        self.added = ""
        return text

    def _typed(self, e):
        if e.keysym in ("Return", "KP_Enter", "Tab", "Escape", "Up", "Down", "Left", "Right", "Home", "End", "Shift_L",
                        "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Caps_Lock") or (e.state & 4 and e.keysym != "v"):
            return
        typed = self._text()
        found = suggest(typed, self.app.names) if len(norm(typed)) > 1 else []
        self.show(found if [norm(f) for f in found] != [norm(typed)] else [])
        if not self.app.autofill.get() or e.keysym in ("BackSpace", "Delete"):
            return
        q, best = typed.lower().lstrip(), found[0] if found else ""
        tier, _, rest = best.partition(" ")
        if q and best.lower().startswith(q):
            added, keep = "", len(q)
        elif q and rest.lower().startswith(q):               # typed without "Gargantuan" / "Titanic"
            added, keep = tier + " ", len(tier) + 1 + len(q)
        else:
            if self.added:                                   # it was the wrong one: only what the user typed stays
                self.added = ""
                self.var.set(typed)
                self._entry.icursor("end")
            return
        self.added = added
        self.var.set(best)
        self._entry.select_clear()
        if keep < len(best):
            self._entry.select_range(keep, "end")
        self._entry.icursor(keep)

    def _left(self):
        """Close the list when the cursor really is somewhere else."""
        try:
            here = self.focus_get() is self._entry
        except KeyError:                                     # (a menu of Tk's own)
            here = False
        if not here:
            self.close()

    # ---- the list ----
    def show(self, names):
        self.shown, self.at = names, 0
        if not names:
            self.close()
            return
        top = self.winfo_toplevel()
        if self.list is None:
            self.list = ctk.CTkFrame(top, fg_color=INNER, corner_radius=10, border_width=1, border_color=BORDER)
            for i in range(5):
                row = ctk.CTkLabel(self.list, text="", anchor="w", compound="left", height=self.ROW - 2, corner_radius=8,
                                   text_color=TEXT, font=F(14), cursor="hand2")
                row.bind("<Button-1>", lambda e, i=i: self.take(i) or "break")      # (break: the cursor stays in the box)
                row.bind("<Enter>", lambda e, i=i: self._mark(i))
                self.rows.append(row)
        for i, row in enumerate(self.rows):
            if i < len(names):
                row.configure(text="   " + names[i], image=self._icon(names[i]))
                row.pack(fill="x", padx=5, pady=(5 if i == 0 else 0, 5 if i == len(names) - 1 else 2))
            else:
                row.pack_forget()
        k = ctk.ScalingTracker.get_widget_scaling(self)
        self.list.configure(width=self.box.winfo_width() / k, height=self.ROW * len(names) + 8)
        self.list.pack_propagate(False)
        self.list.place(x=(self.box.winfo_rootx() - top.winfo_rootx()) / k,
                        y=(self.box.winfo_rooty() - top.winfo_rooty() + self.box.winfo_height()) / k + 4)
        self.list.lift()
        self._mark(0)

    def _icon(self, name):
        cache = self.app.__dict__.setdefault("_small_icons", {})
        if name not in cache:
            cache[name] = thumb(self.app.icons.get(norm(name)), px=24) or blank(24)
        return cache[name]

    def _mark(self, i):
        self.at = i
        for k, row in enumerate(self.rows):
            row.configure(fg_color=BORDER if k == i else "transparent")

    def close(self):
        self.shown = []
        if self.list is not None:
            self.list.place_forget()

    def take(self, i):
        name = self.shown[i]
        self.added = ""
        self.close()
        self.var.set(name)
        self._entry.select_clear()
        self._entry.icursor("end")
        self._entry.focus_set()

    # ---- keys ----
    def _move(self, by):
        if self.shown:
            self._mark((self.at + by) % len(self.shown))
        return "break"

    def _enter(self, e):
        if self.shown:
            self.take(self.at)
            return "break"

    def _tab(self, e):
        if self.shown:
            self.take(self.at)
            return "break"

    def _escape(self, e):
        if self.shown:
            self.close()
            return "break"


def _placeholder(name: str) -> bool:
    """A row Fill made for a tile it couldn't name: just the tier ("Titanic", "Gargantuan") or nothing."""
    return name.strip().lower() in ("", "titanic", "gargantuan", "huge")


class PetRow:
    """One pet, one row: icon, name and variant, max price, and its switches. Every change saves by itself; a click on
    the name (or Edit) opens the rest: name, variant, Fav #, purchase ping, remove."""

    def __init__(self, app, parent, data: dict):
        self.app = app
        self.fav = ctk.StringVar(value=str(data.get("tile", 1)))
        self.name = ctk.StringVar(value=real_name(data["name"], app.names) if data.get("name", "").strip() else "Gargantuan ")
        v, shiny = prices.split(data.get("variant"), data.get("shiny"))
        # "Normal", "Golden", "Shiny", "Rainbow shiny" ... (one word for both in the whole app)
        self.variant = ctk.StringVar(value=prices.words(v if v.capitalize() in VARIANTS else "normal", shiny).capitalize())
        self.price = ctk.StringVar(value=str(data.get("max_price", "")))
        self.enabled = ctk.BooleanVar(value=data.get("enabled", True) is not False)
        self.ping = ctk.BooleanVar(value=data.get("ping", True) is not False)      # on unless switched off
        self.recognizer = ctk.BooleanVar(value=data.get("recognizer") is True)     # second check, off unless switched on
        self.ping_found = ctk.BooleanVar(value=data.get("ping_found") is True)     # off unless switched on
        self.ping_near = ctk.IntVar(value=data["ping_near"] if data.get("ping_near") in NEAR else 0)       # % (0: off)

        self.frame = ctk.CTkFrame(parent, fg_color="transparent", corner_radius=0)
        pet_columns(self.frame)
        line(self.frame).grid(row=0, column=0, columnspan=7, sticky="ew")
        who = ctk.CTkFrame(self.frame, fg_color="transparent")
        who.grid(row=1, column=0, sticky="ew", pady=11)
        self.pic = ctk.CTkLabel(who, text="", width=ICON_PX, height=ICON_PX, fg_color="transparent", font=F(12))
        self.pic.pack(side="left", padx=(0, 14))
        words = ctk.CTkFrame(who, fg_color="transparent")
        words.pack(side="left", fill="x", expand=True)
        self.title = label(words, "", 14, TEXT, "bold", anchor="w", justify="left", height=20,
                           wraplength=app.__dict__.get("_wrap", 300))
        self.title.pack(fill="x")
        self.sub = label(words, "", 13, MUTED, anchor="w", height=18)
        self.sub.pack(fill="x")
        self.price_box = entry(self.frame, self.price, 92)
        self.price_box.grid(row=1, column=1, sticky="w")
        cheap = ctk.CTkFrame(self.frame, fg_color="transparent")
        cheap.grid(row=1, column=2, sticky="w")
        self.cheap = label(cheap, "", 14, TEXT, "bold", anchor="w", height=20)
        self.cheap.pack(fill="x")
        self.cheap_when = label(cheap, "", 12, MUTED, anchor="w", height=16)
        for i, var in enumerate((self.enabled, self.ping_found, self.recognizer), 3):
            Switch(self.frame, var).grid(row=1, column=i, sticky="w")
        link(self.frame, "Edit", self.edit).grid(row=1, column=6, sticky="e")
        for w in (self.pic, self.title, self.sub):
            w.bind("<Button-1>", lambda e: self.edit(), add="+")
            w.configure(cursor="hand2")
        for var in (self.name, self.variant, self.enabled):
            var.trace_add("write", lambda *a: self.refresh_icon())
        self.enabled.trace_add("write", lambda *a: self.app.update_status())
        self.price.trace_add("write", lambda *a: (self.refresh_words(), self.refresh_cheapest()))
        for var in (self.name, self.variant):
            var.trace_add("write", lambda *a: self.refresh_cheapest())
        self.recognizer.trace_add("write", lambda *a: self.app.update_status())
        self.ping_near.trace_add("write", lambda *a: self.refresh_words())
        for var in (self.name, self.variant, self.price, self.enabled, self.ping, self.recognizer, self.ping_found, self.ping_near,
                    self.fav):
            var.trace_add("write", self.app.changed)
        self.refresh_icon()
        self.refresh_cheapest()

    # ---- display ----------------------------------------------------------------------
    def refresh_cheapest(self):
        """What was paid the last time, or the cheapest price seen; green if bought, or at or under the max price."""
        import ps99lib as L
        e = self.app.cheapest.get(prices.key(self.name.get(), self.variant.get()))
        if not e:
            want = ("None skipped" if self.app.skipped else "None seen yet", "", MUTED)
        else:
            top = L.parse_price(self.price.get().strip()) if _price_ok(self.price.get().strip()) else 0
            want = (L.fmt_price(e["price"]), prices.when(e["time"], e["is_bought"]),
                    GOOD if e["is_bought"] or e["price"] <= (top or 0) else TEXT)
        if want == self.__dict__.get("_cheap_shown"):
            return
        self._cheap_shown = want
        self.cheap.configure(text=want[0], text_color=want[2], font=F(14, "bold") if e else F(13))
        self.cheap_when.configure(text=want[1])
        if want[1]:
            self.cheap_when.pack(fill="x")
        else:
            self.cheap_when.pack_forget()

    def refresh_words(self):
        """The name, and under it the variant - or what's still wrong with the price."""
        on, var, price = self.enabled.get(), self.variant.get(), self.price.get().strip()
        wrong = "Type a max price" if not price else "" if _price_ok(price) else "Write the price like 25m or 1.5b"
        self.title.configure(text=" ".join(self.name.get().split()) or "(no name)", text_color=TEXT if on else MUTED)
        near = f", ping +{self.ping_near.get()}%" if self.ping_near.get() else ""
        self.sub.configure(text=wrong or var + (near if on else ", switched off"),
                           text_color=BAD if wrong else variant_colour(var) if on else MUTED)
        self.price_box.configure(border_color=BAD if wrong else BORDER)

    def refresh_icon(self):
        v, shiny = prices.split(self.variant.get())
        key = (norm(self.name.get()), v == "golden", self.enabled.get(), id(self.app.icons), shiny)
        if key != self.__dict__.get("_icon_key"):
            self._icon_key = key
            self._img = thumb(self.app.icons.get(key[0]), key[1], dim=not key[2], shiny=shiny)
            self.pic.configure(image=self._img or blank(ICON_PX), text="" if self._img else "no\nicon", text_color=MUTED,
                               fg_color="transparent" if self._img else INNER, corner_radius=0 if self._img else 10)
        self.refresh_words()

    # ---- editing ----------------------------------------------------------------------
    def edit(self):
        app = self.app
        win = app.popup("Edit pet", 580, 440)
        win.transient(app.root)
        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=20)
        name = ctk.StringVar(value=self.name.get())
        fav = ctk.StringVar(value=self.fav.get())
        v, shiny = prices.split(self.variant.get())
        variant, shiny = ctk.StringVar(value=v.capitalize()), ctk.BooleanVar(value=shiny)
        price = ctk.StringVar(value=self.price.get())
        ping = ctk.BooleanVar(value=self.ping.get())

        def row(text):
            r = ctk.CTkFrame(body, fg_color="transparent")
            r.pack(fill="x", pady=5)
            label(r, text, 14, MUTED, width=130, anchor="w").pack(side="left")
            return r
        combo = PetBox(app, row("Pet"), name, 390)
        combo.pack(side="left")
        asked = set()
        r = row("Variant")
        dropdown(r, variant, VARIANTS, 140).pack(side="left")
        label(r, "Shiny", 14, MUTED).pack(side="left", padx=(24, 10))
        Switch(r, shiny).pack(side="left")
        r = row("Buy at or under")
        entry(r, price, 120).pack(side="left")
        label(r, "  like 25m, 1.5b or 750k", 13, MUTED).pack(side="left")
        r = row("Ping when bought")
        Switch(r, ping).pack(side="left")
        r = row("Ping if close")
        near_on = ctk.BooleanVar(value=self.ping_near.get() > 0)
        near_pct = ctk.StringVar(value=f"{self.ping_near.get() or NEAR[0]}%")
        Switch(r, near_on).pack(side="left")
        near_note = label(r, "", 13, MUTED)
        near_box = dropdown(r, near_pct, [f"{n}%" for n in NEAR], 84)

        def show_near(*_a):
            near_note.pack_forget()
            if near_on.get():
                near_box.pack(side="left", padx=(14, 0))
            else:
                near_box.pack_forget()
            near_note.configure(text="or less over your max price" if near_on.get() else
                                "Pings when it's listed just over your max price.")
            near_note.pack(side="left", padx=(10, 0))
        near_on.trace_add("write", show_near)
        show_near()
        r = row("Place")
        entry(r, fav, 60, justify="center").pack(side="left")
        label(r, "  in your ⭐ Favourites. The macro finds it by itself.", 13, MUTED).pack(side="left")
        msg = label(body, "", 13, BAD, anchor="w")
        msg.pack(fill="x", pady=(4, 0))
        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", side="bottom")

        def done():
            nm = real_name(name.get(), app.names)
            if not nm.lower().startswith(("gargantuan ", "titanic ")) or len(nm.split()) < 2:
                msg.configure(text_color=BAD, text="Use the full name, e.g. 'Gargantuan Black Balloon Cat' or 'Titanic Bead Jelly Shark'.")
                return
            if norm(nm) not in {norm(n) for n in app.names} and norm(nm) not in asked:      # a typo?
                near = suggest(nm, app.names, 1)
                if near and _typos(norm(nm), norm(near[0]), 3) <= 3:
                    asked.add(norm(nm))
                    name.set(near[0])
                    msg.configure(text=f"Changed to {near[0]}. Press Done if that's the one.", text_color=GOLD)
                    return
            if not fav.get().strip().isdigit() or int(fav.get()) < 1:
                msg.configure(text_color=BAD, text="The place must be a number: 1 for the first Favourites tile, 2 for the next …")
                return
            if price.get().strip() and not _price_ok(price.get()):
                msg.configure(text_color=BAD, text="Max price like 25m, 1.5b or 750k (or leave it empty for now).")
                return
            self.name.set(nm)
            self.variant.set(prices.words(variant.get(), shiny.get()).capitalize())
            self.price.set(price.get().strip())
            self.ping.set(ping.get())
            self.ping_near.set(int(near_pct.get().rstrip("%")) if near_on.get() else 0)
            self.fav.set(fav.get().strip())
            app.relayout()
            app.update_status()
            app.save(quiet=True)
            win.destroy()

        def delete():
            if messagebox.askyesno("Remove pet", f"Remove {self.name.get().strip()} ({self.variant.get()}) from the list?",
                                   parent=win):
                win.destroy()
                app.remove_row(self)
                app.save(quiet=True)
        primary(bar, "Done", done, width=110).pack(side="right")
        secondary(bar, "Cancel", win.destroy, width=90).pack(side="right", padx=8)
        ctk.CTkButton(bar, text="Remove pet", command=delete, fg_color="transparent", hover_color=INNER, border_width=1,
                      border_color=BAD, text_color=BAD, corner_radius=10, height=40, font=F(14), width=120).pack(side="left")
        win.bind("<Return>", lambda e: done())
        win.bind("<Escape>", lambda e: win.destroy())
        win.after(150, lambda: (win.grab_set(), combo._entry.focus_set(), combo._entry.icursor("end")))
        return win

    def to_dict(self) -> dict:
        def num(v, d):
            try:
                return int(str(v).strip())
            except ValueError:
                return d
        return {"name": " ".join(self.name.get().split()), "variant": self.variant.get().lower(),
                "tile": num(self.fav.get(), 1), "max_price": self.price.get().strip(),
                "enabled": bool(self.enabled.get()), "ping": bool(self.ping.get()),
                "ping_found": bool(self.ping_found.get()), "ping_near": self.ping_near.get(),
                "recognizer": bool(self.recognizer.get())}


def _price_ok(text) -> bool:
    import ps99lib as L
    try:
        return bool(L.parse_price(str(text).strip()))
    except Exception:
        return False


class QueueHandler(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q
        self.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))

    def emit(self, record):
        self.q.put(self.format(record))


def clock(t) -> str:
    """10:48 AM"""
    return t.strftime("%I:%M %p").lstrip("0")


class NavItem:
    """One line of the sidebar: its name, and a number on the right."""

    def __init__(self, parent, text, go, icon=None):
        self.on, self.icon = False, icon
        self.frame = ctk.CTkFrame(parent, fg_color=BG, corner_radius=9, height=42, width=208)
        self.frame.pack_propagate(False)
        self.name = label(self.frame, text, 14, "#b9bac3", anchor="w")
        if icon:                                 # with an icon: a little bolder, still lighter than the status under it
            self.name.configure(image=icon("#b9bac3"), text="  " + text, compound="left", font=semibold(13))
        self.name.pack(side="left", padx=12)
        self.num = label(self.frame, "", 13, MUTED, anchor="e")
        self.num.pack(side="right", padx=12)
        self.dot = ctk.CTkLabel(self.frame, text="", width=10, height=22, image=round_dot(ACCENT))
        for w in (self.frame, self.name, self.num, self.dot):
            w.bind("<Button-1>", lambda e: go(), add="+")
            w.bind("<Enter>", lambda e: self._paint(True), add="+")
            w.bind("<Leave>", lambda e: self._paint(False), add="+")
            w.configure(cursor="hand2")

    def _paint(self, hover=False):
        self.frame.configure(fg_color=INNER if self.on else "#1c1d21" if hover else BG)

    def select(self, on):
        if on != self.on:
            self.on = on
            colour = "#ffffff" if on else "#b9bac3"
            self.name.configure(text_color=colour, **({"image": self.icon(colour)} if self.icon else {}))
            self._paint()

    def count(self, n):
        t = f"{n:,}" if n else ""
        if t != self.num.cget("text"):
            self.num.configure(text=t)

    def mark(self, on):
        """A dot on the right: there is something new to read."""
        if on:
            self.dot.pack(side="right")
        else:
            self.dot.pack_forget()


class App:
    def __init__(self, root: ctk.CTk):
        self.root = root
        root.title("PS99 Sniper")
        root.configure(fg_color=BG)
        try:   # fit smaller / scaled screens (sizes here are before Windows' display scaling)
            k = ctk.ScalingTracker.get_window_scaling(root) or 1.0
        except Exception:
            k = 1.0
        sw, sh = root.winfo_screenwidth() / k, root.winfo_screenheight() / k
        w, h = int(min(1120, sw * 0.95)), int(min(780, sh * 0.86))
        root.geometry(f"{w}x{h}")
        root.minsize(min(1000, w), min(620, h))
        ico = os.path.join(P.APP_DIR, "assets", "ps99sniper.ico")
        if WIN and os.path.exists(ico):
            root.after(300, lambda: root.iconbitmap(ico))   # CustomTkinter sets its own icon first
        self.cfg = load_cfg()
        self.names = library_names()
        self.rows: list[PetRow] = []
        self.sniper = None
        self.q = queue.Queue()
        self.preview_img = None
        st = self.cfg.get("settings") or {}

        import updater as U
        self._running = False
        self._ready = False                      # (changes before the window is built are not the user's)
        self._update = None                      # (version, installer path) once downloaded
        self._checking = False
        self.icons = pet_icons()
        self.prices = prices.Prices(P.LOG_DIR)
        self.span = "session" if _ui_state().get("cheapest") == "session" else "day"
        self.skipped = _ui_state().get("cheapest_skipped") is True       # without what was bought
        self.prices.changed()
        self.cheapest, self._cheap_at = self.prices.summary(self.span, self.skipped), 0.0
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)
        self.build_sidebar(root, st)
        panel = ctk.CTkFrame(root, fg_color=PANEL, corner_radius=16)
        panel.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        self.holder = ctk.CTkFrame(panel, fg_color=PANEL, corner_radius=0)
        self.holder.pack(fill="both", expand=True, padx=(22, 8), pady=12)
        self.pages, self.scrolls = {}, []
        self.build_settings(st)                  # (first: other pages read its settings)
        self.build_pets(st)
        self.build_activity()
        self.build_discord(st)
        self.build_test()
        self.build_time()
        self.build_changelog()
        self.show_page("Pets")
        for var in (self.dry, self.total, self.stop_key, self.autofill, self.reopen, self.own, self.restart, self.overlay_on, self.overlay_span, self.auto_update, self.hook, self.full_log,
                    self.ping_role, self.found_role, self.ping_dry, self.bot_token):
            var.trace_add("write", self.changed)
        self.dry.trace_add("write", lambda *a: self.update_status())
        self.holder.bind("<Configure>", self._resized, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        if U.enabled():
            # old update installers left in %TEMP% are deleted a little after start (the one that just
            # installed this version may still be finishing)
            root.after(20000, lambda: threading.Thread(target=U.cleanup, daemon=True).start())
        self.refresh_library()
        self.root.after(200, self.bind_scrolling)
        if P.IS_WIN:
            root.bind_class("Entry", "<<Paste>>", self._paste)
        root.after(100, self.pump)
        root.after(1500, self.auto_fetch_icons)
        root.after(2000, self.refresh_bot)
        root.after(5000, self.after_update)
        if U.enabled() and st.get("auto_update", True):
            root.after(4000, self.check_updates)
        self._ready = True
        root.update_idletasks()
        for name in self.pages:
            self._fit_page(name)
        if WIN:
            try:
                self._paint_new_space()
            except Exception as e:
                self.write(f"(window colours: {e})")

    # ---- pages: all of them stay laid out, one on top of the other; a click only brings one to the front.
    # Laying out a page takes a moment, so while the window is being resized only the background follows. The page takes
    # its new size when the mouse rests, and the hidden pages after that.
    def new_page(self, name, title=None):
        """-> (the page's scrolling body, its header row)"""
        page = tkinter.Frame(self.holder, bg=PANEL, bd=0, highlightthickness=0)
        page.place(x=0, y=0, width=600, height=500)          # (_fit_page gives it its real size)
        self.pages[name] = page
        body = Scroll(page)
        body.pack(fill="both", expand=True)
        self.scrolls.append(body)
        head = ctk.CTkFrame(body, fg_color="transparent")
        head.pack(fill="x", padx=(10, 14), pady=(10, 18))
        label(head, title or name, 24, TEXT, "bold").pack(side="left")
        return body, head

    def _fit_page(self, name):
        """-> did the page's size change?"""
        page, size = self.pages[name], (self.holder.winfo_width(), self.holder.winfo_height())
        if (page.winfo_width(), page.winfo_height()) == size:
            return False
        page.place(width=size[0], height=size[1])
        return True

    def _resized(self, e=None):
        if self.__dict__.get("_fit_job"):
            self.root.after_cancel(self._fit_job)
        state = self.root.state()                            # (maximized or back: nobody is dragging)
        jump, self._was_state = state != self.__dict__.get("_was_state", state), state
        self._moved_at = time.time()
        self._fit_job = self.root.after(1 if jump else 60, self._fit_shown)

    def _fit_shown(self):
        if WIN and time.time() - self._moved_at < .35:
            import ctypes
            if ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000:      # still dragging
                self._fit_job = self.root.after(40, self._fit_shown)
                return
        self._fit_page(self.page)
        self._fit_job = self.root.after(300, self._fit_hidden)

    def _fit_hidden(self):
        """One hidden page at a time, so the app stays quick."""
        more = any(self._fit_page(name) for name in self.pages if name != self.page)       # (any: stops at the first)
        self._fit_job = self.root.after(30, self._fit_hidden) if more else None

    def show_page(self, name):
        if name == "Changelog":
            self.read_changelog()
        if name == "Time":
            self.fill_time()
        if self._ready and self._fit_page(name):
            self.root.update_idletasks()
        self.pages[name].lift()
        self.page = name
        for n, item in self.nav.items():
            item.select(n == name or (n == "Settings" and name in ("Test", "Time")))
        if self._ready:
            self.root.update()                   # draw it all now, in one go (else Windows shows it half drawn)

    def _paint_new_space(self):
        """Windows shows new space in a growing window as black until it is drawn: fill it with the right colour."""
        import ctypes
        from ctypes import wintypes as W
        user, gdi, com = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.comctl32
        size, param = ctypes.c_size_t, ctypes.c_ssize_t
        Proc = ctypes.WINFUNCTYPE(param, W.HWND, W.UINT, size, param, size, size)
        com.DefSubclassProc.argtypes, com.DefSubclassProc.restype = [W.HWND, W.UINT, size, param], param
        com.SetWindowSubclass.argtypes = [W.HWND, Proc, size, size]
        com.RemoveWindowSubclass.argtypes = [W.HWND, Proc, size]
        fill, client = ctypes.WINFUNCTYPE(ctypes.c_int, W.HDC, ctypes.POINTER(W.RECT), W.HBRUSH)(("FillRect", user)), user.GetClientRect
        gdi.CreateSolidBrush.restype = W.HBRUSH

        def proc(hwnd, msg, wparam, lparam, _id, brush):
            if msg == 0x0014:                                # WM_ERASEBKGND
                box = W.RECT()
                client(W.HWND(hwnd), ctypes.byref(box))
                fill(wparam, ctypes.byref(box), brush)
                return 1
            if msg == 0x0082:                                # WM_NCDESTROY
                com.RemoveWindowSubclass(hwnd, self._erase, 1)
            return com.DefSubclassProc(hwnd, msg, wparam, lparam)
        self._erase = Proc(proc)                             # (must live as long as the window)

        def brush(colour):
            return gdi.CreateSolidBrush(int(colour[5:7] + colour[3:5] + colour[1:3], 16))
        user.GetParent.argtypes, user.GetParent.restype = [W.HWND], W.HWND
        for hwnd, colour in ((user.GetParent(self.root.winfo_id()), BG), (self.root.winfo_id(), BG),
                             (self.holder.master.winfo_id(), PANEL), (self.holder.winfo_id(), PANEL)):
            com.SetWindowSubclass(hwnd, self._erase, 1, brush(colour))

    # ---- everything saves by itself ----
    def changed(self, *_):
        if not self._ready:
            return
        if self.__dict__.get("_save_job"):
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(600, self.autosave)

    def autosave(self):
        self._save_job = None
        try:
            self.save(quiet=True)
        except OSError as e:
            self.write(f"Couldn't save your settings ({e}).")

    def close(self):
        if self.__dict__.get("_save_job"):
            self.root.after_cancel(self._save_job)
            self.autosave()
        self.root.destroy()

    # ================================================================== sidebar
    def build_sidebar(self, root, st):
        import hidden as H
        import updater as U
        side = ctk.CTkFrame(root, fg_color=BG, corner_radius=0, width=208)
        side.pack_propagate(False)
        side.grid(row=0, column=0, sticky="ns", padx=(12, 12), pady=(18, 12))
        label(side, "PS99 Sniper", 16, TEXT, "bold", anchor="w").pack(fill="x", padx=12)
        ver = ctk.CTkFrame(side, fg_color="transparent")
        ver.pack(fill="x", padx=12, pady=(0, 14))
        self.ver_label = label(ver, f"v{U.VERSION}" if U.enabled() else "", 12, MUTED, anchor="w", height=20)
        self.ver_label.pack(side="left")
        if U.enabled():
            self.upd_btn = link(ver, "check for updates", lambda: self.check_updates(manual=True), size=12)
            self.upd_btn.pack(side="left", padx=(4, 0))
        self.nav = {}
        for n in ("Pets", "Activity", "Discord", "Changelog"):
            self.nav[n] = NavItem(side, n, lambda n=n: self.show_page(n))
            self.nav[n].frame.pack(fill="x", pady=1)

        # bottom: the macro itself, on every page
        box = ctk.CTkFrame(side, fg_color=CARD, corner_radius=14)
        box.pack(side="bottom", fill="x", pady=(10, 0))
        self.nav["Settings"] = NavItem(side, "Settings", lambda: self.show_page("Settings"), gear)
        self.nav["Settings"].frame.pack(side="bottom", fill="x")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(12, 0))
        self.dot = ctk.CTkLabel(row, text="", width=10, height=22, image=round_dot("#6d6e78"))
        self.dot.pack(side="left", padx=(0, 8))
        self.status_lbl = label(row, "Stopped", 14, TEXT, "bold", anchor="w", height=22)
        self.status_lbl.pack(side="left")
        self.stats_lbl = label(box, "", 13, MUTED, anchor="w", justify="left")
        self.stats_lbl.pack(fill="x", padx=14, pady=(6, 10))
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=14)
        self.run_btn = primary(row, "Start", self.main_button, width=90)
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.stop_btn = secondary(row, "Stop", self.stop, width=64)
        self.min_btn = secondary(box, "Run minimized", self.run_minimized, height=36) if H.available() else None
        if self.min_btn:
            self.min_btn.pack(fill="x", padx=14, pady=(8, 0))
        self.foot = ctk.CTkFrame(box, fg_color="transparent")
        self.foot.pack(fill="x", padx=14, pady=(8, 12))
        label(self.foot, "Dry Run: ", 13, MUTED, height=18).pack(side="left")
        self.dry_lbl = label(self.foot, "", 13, BAD, "bold", height=18)
        self.dry_lbl.pack(side="left")
        self.stop_hint = label(self.foot, "", 12, MUTED, height=18)
        self.stop_hint.pack(side="right")

    # ================================================================== Pets
    def build_pets(self, st):
        import hidden as H
        body, head = self.new_page("Pets")
        primary(head, "Add pet", self.add_row, width=96).pack(side="right")
        secondary(head, "Sync with Favourites", self.check_favourites, width=170).pack(side="right", padx=8)
        if H.in_room():
            room = ctk.CTkFrame(body, fg_color=INNER, corner_radius=12)
            room.pack(fill="x", padx=(10, 14), pady=(0, 16))
            self.room_lbl = label(room, self.ROOM_TEXT, 13, TEXT, anchor="w", justify="left", wraplength=480)
            self.room_lbl.pack(side="left", fill="x", expand=True, padx=16, pady=12)
            self.game_btn = primary(room, "Open Pet Simulator 99", self.open_game, width=180,
                                    text_color_disabled=ON_ACCENT)
            self.game_btn.pack(side="right", padx=14)
        self.table = ctk.CTkFrame(body, fg_color="transparent")
        self.table.pack(fill="x", padx=(10, 14))
        self.table.grid_columnconfigure(0, weight=1)
        self._wrap = 300
        self.table.bind("<Configure>", self._fit_names, add="+")
        self.table_head = ctk.CTkFrame(self.table, fg_color="transparent")
        pet_columns(self.table_head)
        label(self.table_head, "Pet", 13, MUTED, anchor="w").grid(row=0, column=0, sticky="w", pady=(0, 4))
        for i, (t, _w) in enumerate(PET_COLS, 1):
            if t == "Cheapest":
                self.span_heading(self.table_head).grid(row=0, column=i, sticky="w", pady=(0, 4))
            else:
                label(self.table_head, t, 13, MUTED, anchor="w").grid(row=0, column=i, sticky="w", pady=(0, 4))
        self.no_pets = ctk.CTkFrame(self.table, fg_color="transparent")      # first setup
        label(self.no_pets, "Set up in 3 steps", 16, TEXT, "bold", anchor="w").pack(fill="x")
        label(self.no_pets, "1.  In Pet Simulator 99, star the pets you want in the Trading Terminal.\n"
                            "2.  Press the button: the app opens your ⭐ Favourites in Roblox and adds every pet.\n"
                            "3.  Type a max price for each one, then press Start.",
              14, MUTED, anchor="w", justify="left").pack(fill="x", pady=(6, 14))
        primary(self.no_pets, "Set up from my Favourites", self.check_favourites, width=220).pack(anchor="w")
        for p in sorted(self.cfg.get("pets") or [], key=lambda p: int(p.get("tile", 99) or 99)):
            self.rows.append(PetRow(self, self.table, {"recognizer": st.get("use_recognizer") is True, **p}))   # (older setting)
        self.pets_note = label(body, "", 13, MUTED, anchor="w", justify="left", wraplength=640)
        self.pets_note.pack(fill="x", padx=(10, 14), pady=(14, 10))
        self.relayout()

    # ---- "Cheapest, 24 h" ----
    SPANS = (("day", "24 h", "Last 24 hours"), ("session", "session", "This session"))

    def span_heading(self, parent):
        """The heading of the Cheapest column; a click on it chooses the time."""
        f = ctk.CTkFrame(parent, fg_color="transparent")
        self.span_word = label(f, "", 13, MUTED)
        self.span_word.pack(side="left")
        self.span_lbl = label(f, "", 13, LINK)
        self.span_lbl.pack(side="left", padx=(4, 0))
        ctk.CTkLabel(f, text="", image=chevron(LINK), width=12).pack(side="left", padx=(4, 0))
        for w in (f, *f.winfo_children()):
            w.bind("<Button-1>", lambda e: self.choose_span() or "break")
            w.configure(cursor="hand2")
        self.span_head = f
        self._show_span()
        return f

    def _show_span(self):
        self.span_word.configure(text="Skipped," if self.skipped else "Cheapest,")
        self.span_lbl.configure(text=next(s[1] for s in self.SPANS if s[0] == self.span))

    def choose_span(self):
        if self.__dict__.get("_span_menu"):
            self.close_span()
            return
        top, at = self.root, self.span_head
        k = ctk.ScalingTracker.get_widget_scaling(at)
        box = self._span_menu = ctk.CTkFrame(top, fg_color=INNER, corner_radius=10, border_width=1, border_color=BORDER)
        rows = [(words, span == self.span, lambda span=span: self.set_span(span)) for span, _short, words in self.SPANS]
        rows.append(("Exclude purchased", self.skipped, lambda: self.set_span(self.span, not self.skipped)))
        for i, (words, on, go) in enumerate(rows):
            if i == len(self.SPANS):
                tkinter.Frame(box, height=1, bg=BORDER, bd=0, highlightthickness=0).pack(fill="x", padx=10, pady=(1, 4))
            row = ctk.CTkLabel(box, text="   " + words, image=tick(TEXT) if on else blank(12), compound="left", anchor="w", width=170,
                               height=34, corner_radius=8, font=F(14), text_color=TEXT, cursor="hand2",
                               fg_color="transparent")
            row.pack(padx=5, pady=(5 if i == 0 else 0, 5 if i == len(rows) - 1 else 2))
            row.bind("<Button-1>", lambda e, go=go: go() or "break")
            row.bind("<Enter>", lambda e, row=row: row.configure(fg_color=BORDER))
            row.bind("<Leave>", lambda e, row=row: row.configure(fg_color="transparent"))
        box.place(x=(at.winfo_rootx() - top.winfo_rootx()) / k - 10, y=(at.winfo_rooty() - top.winfo_rooty() + at.winfo_height()) / k + 4)
        box.lift()
        self._span_click = top.bind("<Button-1>", lambda e: self.close_span(), add="+")

    def close_span(self):
        box, self._span_menu = self.__dict__.get("_span_menu"), None
        if box:
            box.destroy()

    def set_span(self, span, skipped=None):
        self.close_span()
        self.span = span
        if skipped is not None:
            self.skipped = skipped
        _ui_state_set(cheapest=span, cheapest_skipped=self.skipped)
        self._show_span()
        self.refresh_cheapest()

    def refresh_cheapest(self):
        self.cheapest = self.prices.summary(self.span, self.skipped)
        for r in self.rows:
            r.refresh_cheapest()

    def price_card(self, span, skipped=False):
        """For /status: the cheapest price of each pet and what was bought. -> (PNG or None, the same in words)"""
        import card
        import ps99lib as L
        span = "session" if span == "session" else "6h"
        self.prices.load()
        found, rows, lines = self.prices.summary(span, skipped), [], []
        for p in self.collect()["pets"]:
            variant = prices.words(p.get("variant"), p.get("shiny")).capitalize()
            k = prices.key(p["name"], variant)
            e = found.get(k)
            if p.get("enabled", True) is False and not e:
                continue
            imgs = self.icons.get(norm(p["name"])) or {}
            icon = imgs.get("g" if variant.startswith("Golden") else "n") or imgs.get("n")
            cost = L.fmt_price(e["price"]) if e else ""
            note = ("None skipped" if skipped else "Not seen") if not e else prices.when(e["time"], e["is_bought"])
            if skipped:
                e = {**e, "bought": 0} if e else e           # (only what it left there)
            elif e and e["bought"] > 1:
                note += f" ({e['bought']} for {L.fmt_price(e['spent'])})"
            rows.append({"name": p["name"], "variant": variant, "icon": icon, "price": cost, "note": note,
                         "good": bool(e and e["bought"])})
            lines.append(f"- **{cost or '-'}** {'' if variant == 'Normal' else variant + ' '}{p['name']}"
                         + (f" ✅ {note[0].lower() + note[1:]}" if e and e["bought"] else "" if e else f" ({note.lower()})"))
        n, spent = prices.bought_total(self.prices, span)
        foot = f"{n} bought for {L.fmt_price(spent)}." if n else "Nothing bought."
        if skipped and n:
            foot = f"Without the {n} it bought for {L.fmt_price(spent)}."
        title = "Cheapest skipped" if skipped else "Cheapest seen"
        sub = "Last 6 hours"
        if span == "session":
            t = self.prices.started
            sub = f"This session, started {prices.when(t)[0].lower() + prices.when(t)[1:]}" if t else "This session"
        if not rows:
            return None, ""
        plain = f"**{title}** ({sub[0].lower() + sub[1:]})\n" + "\n".join(lines)[:1700] + f"\n{foot}"
        return card.draw(title, sub, rows, foot), plain

    def _fit_names(self, e=None):
        """Long pet names go on to a second line when the window is small."""
        room = self.table.winfo_width() / ctk.ScalingTracker.get_widget_scaling(self.table)
        wrap = max(100, int(room - sum(w for _t, w in PET_COLS) - ICON_PX - 26) // 10 * 10)
        if room > 50 and wrap != self._wrap:
            self._wrap = wrap
            for r in self.rows:
                r.title.configure(wraplength=wrap)

    # ================================================================== Activity
    SHOWN = 8                       # purchases / latest lines on the page

    def build_activity(self):
        body, head = self.new_page("Activity")
        self.log_btn = link(head, "Show full log", self.toggle_log)
        self.log_btn.pack(side="right")
        self.log = ctk.CTkTextbox(body, height=300, fg_color=FIELD, text_color=TEXT, corner_radius=12, wrap="none",
                                  font=ctk.CTkFont(family="Consolas" if WIN else "Menlo" if P.IS_MAC else "DejaVu Sans Mono", size=12))
        self.log.configure(state="disabled")
        self._log_shown = False
        self._log_after = head
        self.bought_box = ctk.CTkFrame(body, fg_color="transparent")
        self.bought_box.pack(fill="x", padx=(10, 14))
        self.no_buys = label(self.bought_box, "Nothing bought yet.", 14, MUTED, anchor="w")
        self.no_buys.pack(fill="x", pady=(0, 6))
        self.latest_title = label(body, "Latest", 16, TEXT, "bold", anchor="w")
        self.latest_title.pack(fill="x", padx=(10, 14), pady=(24, 6))
        self.latest = collections.deque(maxlen=self.SHOWN)
        self.latest_rows = []                                # (the same labels are reused: nothing flickers)
        for _ in range(self.SHOWN):
            row = ctk.CTkFrame(body, fg_color="transparent")
            row.pack(fill="x", padx=(10, 14))
            when = label(row, "", 13, MUTED, width=78, anchor="w", height=26)
            when.pack(side="left")
            text = label(row, "", 14, MUTED, anchor="w", justify="left", height=26, wraplength=600)
            text.pack(side="left", fill="x", expand=True)
            self.latest_rows.append((when, text))
        self.latest_rows[0][0].configure(text="Nothing yet. Press Start.")
        self.load_purchases()

    def load_purchases(self):
        """The newest purchases from logs/purchases.csv, so they are still here after a restart."""
        import csv
        import datetime as dt
        try:
            with open(os.path.join(P.LOG_DIR, "purchases.csv"), encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))[-self.SHOWN:]
        except OSError:
            return
        for r in rows:
            try:
                t, name, variant, shiny, price = dt.datetime.fromisoformat(r[0]), r[1], r[2], r[3] == "True", int(r[4])
            except (ValueError, IndexError):
                continue
            import ps99lib as L
            day = "" if t.date() == dt.date.today() else t.strftime("%b ") + str(t.day)
            self.add_purchase(day or clock(t), name, prices.words(variant, shiny), L.fmt_price(price))

    def add_purchase(self, when, name, variant, price, dry=False):
        """One line in the list of purchases, newest on top."""
        self.no_buys.pack_forget()
        row = ctk.CTkFrame(self.bought_box, fg_color="transparent")
        line(row).pack(fill="x")
        label(row, when, 14, MUTED, width=86, anchor="w").pack(side="left", pady=10)
        row.img = thumb(self.icons.get(norm(name)), variant.startswith("golden"), 40, shiny="shiny" in variant)
        ctk.CTkLabel(row, text="", image=row.img or blank(40), width=40, height=40).pack(side="left", padx=(0, 16))
        label(row, ("Would have bought " if dry else "Bought ") + name + ("" if variant == "normal" else f", {variant}"),
              14, GOLD if dry else TEXT, anchor="w").pack(side="left", fill="x", expand=True)
        label(row, price, 14, TEXT, "bold", anchor="e").pack(side="right")
        kids = [w for w in self.bought_box.pack_slaves()]
        row.pack(fill="x", **({"before": kids[0]} if kids else {}))
        for old in kids[self.SHOWN - 1:]:
            old.destroy()

    def toggle_log(self):
        self._log_shown = not self._log_shown
        if self._log_shown:
            self.log.pack(fill="x", padx=(10, 14), pady=(0, 18), after=self._log_after)
            self.log.see("end")
        else:
            self.log.pack_forget()
        self.log_btn.configure(text="Hide full log" if self._log_shown else "Show full log")

    EVENT_COLORS = {"warn": GOLD, "bad": BAD, "seen": TEXT}

    def add_event(self, kind, text, when=None):
        """Something happened: a purchase goes to the list, anything else to Latest (newest on top)."""
        import datetime as dt
        try:
            t = clock(dt.datetime.strptime(when, "%H:%M:%S")) if when else clock(dt.datetime.now())
        except ValueError:
            t = when
        m = re.match(r"(?:Bought|Would have bought) (.+?) \[(.+?)\] for (\S+)", text) if kind in ("buy", "would") else None
        if m:
            self.add_purchase(t, m[1], m[2], m[3], dry=kind == "would")
            return
        self.latest.appendleft((t, kind, text))
        for (w, x), (t, kind, text) in zip(self.latest_rows, self.latest):
            w.configure(text=t)
            x.configure(text=text, text_color=self.EVENT_COLORS.get(kind, MUTED))

    def bind_scrolling(self):
        bodies = self.scrolls

        def target(e):
            """The scrollable page under the mouse (not the log box, which scrolls by itself)."""
            w = self.root.winfo_containing(e.x_root, e.y_root)
            p = str(w) if w else ""
            if p.startswith(str(self.log)):
                return None
            for b in bodies:
                c = b._parent_canvas
                if p.startswith(str(c)) and c.winfo_ismapped():
                    return c
            return None

        def wheel(e):                                   # mouse wheel (Tk 8.6 and Tk 9)
            c = target(e)
            if c is None:
                return
            d = e.delta
            px = -d * 40 if abs(d) < 60 else -int(d / 120 * 60)
            c.yview_scroll(int(px) or (-1 if d > 0 else 1), "units")

        def touchpad(e):                                # two-finger trackpad scrolling (Tk 9)
            c = target(e)
            if c is None:
                return
            try:
                dx, dy = self.root.tk.call("tk::PreciseScrollDeltas", e.delta)
            except Exception:
                return
            c.yview_scroll(int(-float(dy) * 2), "units")

        self.root.bind_all("<MouseWheel>", wheel)
        try:
            self.root.bind_all("<TouchpadScroll>", touchpad)
        except Exception:
            pass                                        # older Tk: trackpads arrive as <MouseWheel>

    # ---- screen capture shared by the tools (hide the menu, wait, grab) ------------------
    def capture(self, then, seconds=3, note=""):
        self.write(note or "Looking at Roblox…")
        self.root.after(250, self.root.withdraw)

        def to_roblox():                          # bring the game to the front by itself (no alt-tabbing in time)
            try:
                import ps99lib
                ps99lib.focus_roblox()
            except Exception:
                pass
        self.root.after(500, lambda: threading.Thread(target=to_roblox, daemon=True).start())

        def grab():
            img, err = None, ""
            try:
                import cv2
                import ps99lib  # (also makes the Windows app DPI-aware: screenshots in real pixels)
                img = ps99lib.capture_screen()
                os.makedirs(P.LOG_DIR, exist_ok=True)
                cv2.imwrite(os.path.join(P.LOG_DIR, "last_capture.png"), img)   # for troubleshooting
            except Exception as e:
                err = str(e)
            self.root.deiconify()
            self.root.lift()
            if img is None:
                messagebox.showerror("Screen capture", f"Couldn't capture the screen: {err}" + (
                                     "" if WIN else "\nIs Screen Recording switched on for PS99 Sniper "
                                     "(System Settings > Privacy & Security)?"))
                return
            then(img)
        self.root.after(250 + seconds * 1000, grab)

    def popup(self, title, w=920, h=720):
        win = ctk.CTkToplevel(self.root)
        win.title(title)
        win.configure(fg_color=PANEL)
        win.geometry(f"{w}x{h}")
        win.after(100, win.lift)
        return win

    # ---- Check Favourites ----------------------------------------------------------------
    def check_favourites(self):
        """Opens the Trading Terminal's Favourites by itself, looks at it and comes back."""
        def look(sn):
            img = sn.open_favourites()
            if img is None:
                raise RuntimeError("Couldn't get to the Trading Terminal by itself.\n\nMake sure you're in the Trading "
                                   "Plaza with Roblox visible and no other window on top of it, then try again.")
            import cv2
            cv2.imwrite(os.path.join(P.LOG_DIR, "last_capture.png"), img)      # for troubleshooting
            return img
        self.in_game("Favourites", "Opening your Favourites in Roblox - hands off the mouse for a few seconds…",
                     look, self._show_favourites)

    def in_game(self, title, note, job, then):
        """Hide this window, run job(sniper) on the game in the background, come back and pass on what it returned."""
        if self.__dict__.get("_opening"):
            return
        if self._running:
            messagebox.showinfo(title, "The macro is running - stop it first.")
            return
        if not self.mac_permissions():
            return
        self._opening = True
        import ps99lib as L
        import sniper as S
        self.write(note)
        lg = logging.getLogger("sniper")
        handler = QueueHandler(self.q)
        cfg = self.collect()

        def work():
            got, err = None, ""
            try:
                sn = S.Sniper.for_setup(cfg)
                lg.addHandler(handler)
                got = job(sn)
            except Exception as e:
                err = str(e) or e.__class__.__name__
            finally:
                L.stop_watchers()
                L.STOP_CHECK = None
                lg.removeHandler(handler)
            self.root.after(0, lambda: done(got, err))

        def done(got, err):
            self._opening = False
            self.root.deiconify()
            self.root.lift()
            if err:
                messagebox.showwarning(title, err)
            else:
                then(got)
        self.root.after(150, self.root.withdraw)          # (this window must not cover the game)
        self.root.after(500, lambda: threading.Thread(target=work, daemon=True).start())

    def _show_favourites(self, img):
        import cv2
        import ps99lib as L
        scr = L.Screen.__new__(L.Screen)
        scr.scale, scr.speed, scr._tpl_cache = 1.0, 0.5, {}
        tiles = L.find_favourites_tiers(scr, img)
        # the recognizer names every tile, so each pet's Fav # can be filled in for you
        seen, rec_err = [], None
        if tiles:
            try:
                import recognizer as RZ
                rec = RZ.Recognizer()
                try:
                    for x, y, s_, tier in tiles:
                        r = rec.identify(img, (x, y, s_), tier)
                        seen.append(r if r.get("status") == "ok" and r.get("name") else None)
                finally:
                    rec.close()
            except Exception as e:
                rec_err = str(e)
                seen = [None] * len(tiles)
        shot = img.copy()
        t = max(3, img.shape[1] // 400)
        for k, (x, y, s, _tier) in enumerate(tiles, 1):
            x, y, s = int(x), int(y), int(s)
            cv2.rectangle(shot, (x, y), (x + s, y + s), (128, 222, 74), t * 2)
            cv2.circle(shot, (x + s // 2, y + s // 2), int(s * 0.22), (246, 124, 139), -1)
            txt = str(k)
            (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, s / 90, t * 2)
            cv2.putText(shot, txt, (x + s // 2 - tw // 2, y + s // 2 + th // 2), cv2.FONT_HERSHEY_SIMPLEX,
                        s / 90, (255, 255, 255), t * 2, cv2.LINE_AA)

        def var_of(r):
            if not r:
                return None
            return prices.words(r.get("variant"), r.get("shiny"))

        # golden look-alikes share one picture (e.g. the cats): if the tile could be a pet in your list, it's that one
        mine = {(norm(d["name"]), d["variant"]): d["name"] for d in (r.to_dict() for r in self.rows)}
        for r in seen:
            v = var_of(r)
            if r and r.get("variant") == "golden" and (norm(r["name"]), v) not in mine:
                r["name"] = next((mine[norm(n), v] for n in r.get("rivals") or [] if (norm(n), v) in mine), r["name"])

        # match each pet row to the tile showing that pet AND variant
        proposals, lines = {}, []
        for row in self.rows:
            d = row.to_dict()
            if _placeholder(d["name"]):
                # a tile an earlier Fill couldn't name (the app didn't know that pet yet): Fill names it now
                r = seen[d["tile"] - 1] if 1 <= d["tile"] <= len(seen) else None
                lines.append(f"•  #{d['tile']}: unnamed tile from an earlier fill  →  "
                             + (f"it's {r['name']} ({var_of(r)}) - press Fill to name it" if r else
                                "still not recognised - type its name"))
                continue
            want = (norm(d["name"]), d["variant"])
            hits = [k for k, r in enumerate(seen, 1) if r and (norm(r["name"]), var_of(r)) == want]
            label_ = f"{d['name']} ({d['variant']})"
            if len(hits) == 1:
                proposals[row] = hits[0]
                change = "" if hits[0] == d["tile"] else f"   (was #{d['tile']})"
                lines.append(f"✓  {label_}  →  Fav #{hits[0]}{change}")
            elif len(hits) > 1:
                lines.append(f"?  {label_}  →  on several tiles ({', '.join('#' + str(h) for h in hits)}) - left as #{d['tile']}")
            else:
                ok_num = 1 <= d["tile"] <= len(tiles)
                lines.append(f"✗  {label_}  →  not recognised in Favourites - left as #{d['tile']}"
                             + ("" if ok_num else " (no tile with that number!)"))
        if not self.rows and any(seen):            # first setup: nothing to compare with - just fill the list
            self._fill_from_favourites(None, tiles, seen, var_of)
            self.add_event("info", f"Pet list filled from your {len(tiles)} Favourites - type a max price on each card")
            return
        win = self.popup("Favourites")
        ok = len(tiles) > 0
        label(win, f"Found {len(tiles)} Favourites tile{'s' if len(tiles) != 1 else ''}" if ok else
              "No Favourites tiles found", 22, GOOD if ok else BAD, "bold", anchor="w").pack(fill="x", padx=20, pady=(18, 4))
        names = [f"#{k}: {r['name'].replace('Gargantuan ', '').replace('Titanic ', 'Titanic ')} ({var_of(r)})"
                 if r else f"#{k}: ?" for k, r in enumerate(seen, 1)]
        tip = ("Tiles it sees:  " + "   ".join(names)) if ok else \
            "Your ⭐ Favourites tab is empty: star the pets you want in the Trading Terminal, then try again."
        if rec_err:
            tip += f"\n(The recognizer couldn't name the tiles: {rec_err})"
        label(win, tip + ("\n\n" + "\n".join(lines) if lines else ""), 14, MUTED, anchor="w",
              justify="left", wraplength=840).pack(fill="x", padx=20)
        changes = {r: n for r, n in proposals.items() if n != r.to_dict()["tile"]}
        if changes:
            def apply():
                for r, n in changes.items():
                    r.fav.set(str(n))
                self.save(quiet=True)
                self.write(f"Fav # set from your Favourites for {len(changes)} pet(s) and saved.")
                win.destroy()
            primary(win, f"Use these places ({len(changes)} change{'s' if len(changes) != 1 else ''})", apply,
                    width=260).pack(anchor="w", padx=20, pady=(10, 0))
        elif proposals and len(proposals) == len(self.rows):
            label(win, "Every pet is already in the right place.", 14, GOOD, anchor="w").pack(fill="x", padx=20, pady=(8, 0))
        if any(seen):
            n_new = sum(1 for k, r in enumerate(seen, 1)
                        if not (r and any((norm(x.to_dict()["name"]), x.to_dict()["variant"]) == (norm(r["name"]), var_of(r))
                                          for x in self.rows)))
            (secondary if changes else primary)(win, f"Fill the pet list from these {len(tiles)} tiles, in order", lambda: self._fill_from_favourites(
                win, tiles, seen, var_of), width=360).pack(anchor="w", padx=20, pady=(10, 0))
            label(win, "Makes your pet list the same as your Favourites. Pets you already have keep their price and "
                       "switches. New ones need a max price." + (f"  {n_new} new." if n_new else ""),
                  13, MUTED, anchor="w", justify="left", wraplength=840).pack(fill="x", padx=20, pady=(4, 0))
        self._preview(win, shot)

    def _fill_from_favourites(self, win, tiles, seen, var_of):
        """Replace the pet list with exactly what's in Favourites, in tile order."""
        old = {}
        for r in self.rows:                      # keep the max price / on / ping of pets you already had
            d = r.to_dict()
            if _placeholder(d["name"]):
                continue                         # (an unnamed tile from an earlier fill: not a pet to keep)
            old.setdefault((norm(d["name"]), d["variant"]), d)
        wanted, used = [], set()
        for k, ((_x, _y, _s, tier), r) in enumerate(zip(tiles, seen), 1):
            if r:
                key = (norm(r["name"]), var_of(r))
                prev = old.get(key)
                used.add(key)
                wanted.append({"name": r["name"], "variant": var_of(r), "tile": k,
                               "max_price": prev["max_price"] if prev else "",
                               "enabled": prev["enabled"] if prev else True,
                               "ping": prev["ping"] if prev else True,
                               "ping_found": bool(prev and prev.get("ping_found")),
                               "ping_near": prev.get("ping_near", 0) if prev else 0,
                               "recognizer": bool(prev and prev.get("recognizer"))})
            else:                                # the recognizer couldn't name it: you type the name
                wanted.append({"name": f"{tier} ", "variant": "normal", "tile": k, "max_price": "",
                               "enabled": False, "ping": True})
        dropped = [d["name"] + f" ({d['variant']})" for key, d in old.items() if key not in used]
        if dropped and not messagebox.askyesno(
                "Fill the pet list", "These pets aren't in your Favourites, so they'll be removed from the list:\n\n  "
                + "\n  ".join(dropped) + "\n\nContinue?", parent=win):
            return
        for r in self.rows:
            r.frame.destroy()
        self.rows = [PetRow(self, self.table, d) for d in wanted]
        self.relayout()
        self.save(quiet=True)
        empty = sum(1 for d in wanted if not d["max_price"])
        unknown = sum(1 for r in seen if not r)
        self.write(f"Pet list filled from Favourites: {len(wanted)} pet(s) in order."
                   + (f" Type a max price for {empty} of them before Start." if empty else "")
                   + (f" {unknown} tile(s) weren't recognised - type their name and switch them On." if unknown else ""))
        if win:
            win.destroy()

    def _preview(self, parent, shot, maxw=860, maxh=480):
        from PIL import Image
        import cv2
        h, w = shot.shape[:2]
        sc = min(maxw / w, maxh / h)
        im = Image.fromarray(cv2.cvtColor(shot, cv2.COLOR_BGR2RGB)).resize((int(w * sc), int(h * sc)))
        img = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
        lbl = ctk.CTkLabel(parent, image=img, text="", fg_color=INNER, corner_radius=12)
        lbl.image = img
        lbl.pack(padx=20, pady=14)

    # ================================================================== Settings and Discord
    def _section(self, parent, title):
        """The name of a group of rows."""
        label(parent, title, 13, ACCENT, "bold", anchor="w").pack(fill="x", padx=(10, 14), pady=(0 if title == "Buying" else 26, 8))

    def _row(self, parent, title, desc="", wrap=440):
        """A line, then title and explanation on the left. -> the frame for the control on the right"""
        line(parent).pack(fill="x", padx=(10, 14))
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=(10, 14), pady=13)
        right = ctk.CTkFrame(row, fg_color="transparent", width=1, height=1)
        right.pack(side="right")
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True, padx=(0, 16))
        label(col, title, 14, TEXT, "bold", anchor="w", height=22).pack(fill="x")
        if desc:
            right.desc = label(col, desc, 13, MUTED, anchor="w", justify="left", wraplength=wrap)
            right.desc.pack(fill="x")
        return right

    def build_settings(self, st):
        import updater as U
        body, _head = self.new_page("Settings")
        self._section(body, "Buying")
        self.dry = ctk.BooleanVar(value=bool(st.get("dry_run", True)))
        Switch(self._row(body, "Dry run", "Does everything except the purchase. Good for a first try."), self.dry).pack()
        self.total = ctk.StringVar(value=str(st.get("max_total_spend", 0)))
        r = self._row(body, "Stop after spending", "Stops the macro at this total, like 20b. 0 means no limit.")
        entry(r, self.total, 110, justify="right").pack()
        self._section(body, "While it runs")
        self.stop_key = ctk.StringVar(value=str(st.get("stop_key", "f8")).upper())
        if self.stop_key.get() not in STOP_KEYS:
            self.stop_key.set("F8")
        r = self._row(body, "Stop key", "Works any time. So does moving the mouse into the top-left corner.")
        dropdown(r, self.stop_key, STOP_KEYS, 96, lambda _v: self.update_status()).pack()
        import overlay as O
        self.overlay_on = ctk.BooleanVar(value=st.get("overlay", True) is not False)
        self.overlay_span = ctk.StringVar(value=O.SPANS.get(str(st.get("overlay_span")), O.SPANS["session"])[0])
        if WIN:
            r = self._row(body, "Overlay in the game", "Shows what the macro is doing in the game's top-right corner, and the "
                          "cheapest price seen of every pet in this time. Clicks go through it.")
            dropdown(r, self.overlay_span, [names[0] for names in O.SPANS.values()], 164).pack(side="left", padx=(0, 14))
            Switch(r, self.overlay_on).pack(side="left")
            for var in (self.overlay_on, self.overlay_span):
                var.trace_add("write", lambda *_a: self.show_overlay())
        self._section(body, "Roblox")
        self.reopen = ctk.BooleanVar(value=st.get("reopen_roblox", True) is not False)
        if WIN:
            Switch(self._row(body, "Reopen Roblox if it closes", "If Roblox crashes or closes while the macro runs, it opens "
                             "Pet Simulator 99 again and goes on."), self.reopen).pack()
        self.restart = ctk.BooleanVar(value=bool(st.get("restart_hours", 6)))
        if WIN:
            Switch(self._row(body, "Restart Roblox when it uses 10 GB", "It needs more memory with every server it joins, until it "
                             "crashes. This closes and reopens it between two searches, after 6 hours at the latest. It "
                             "takes about a minute."), self.restart).pack()
        self.own = ctk.BooleanVar(value=st.get("own_roblox") is True)
        import hidden as H
        if H.available() or H.in_room():
            self.own_box = self._row(body, "Separate Roblox account", "Roblox in the hidden desktop keeps its own login, so "
                                     "playing on your PC never changes it. Runs as a second Windows user.")
            self.show_own()
        self._section(body, "Pets")
        self.autofill = ctk.BooleanVar(value=bool(st.get("autofill_names", True)))
        Switch(self._row(body, "Complete pet names", "Fills in the rest of a pet's name while you type."), self.autofill).pack()
        r = self._row(body, "Pet icons", "Gets all the new pets from BIG Games. Missing one? Add its picture yourself.", 270)
        self.lib_label = label(r, "", 13, MUTED)
        self.lib_label.pack(side="left", padx=(0, 12))
        self.icons_btn = secondary(r, "Get new icons", self.get_new_icons, width=130)
        self.icons_btn.pack(side="left", padx=(0, 8))
        secondary(r, "Add icon", self.add_icon, width=96).pack(side="left")
        r = self._row(body, "Try the double check", "Shows whether the app recognizes a pet on your screen.")
        secondary(r, "Open", lambda: self.show_page("Test"), width=96).pack()
        self._section(body, "App")
        self.auto_update = ctk.BooleanVar(value=bool(st.get("auto_update", True)))
        r = self._row(body, "Install updates by itself", "Looks for a new version every 30 minutes and installs it while the "
                      "macro is stopped. Off: only when you press \"check for updates\"."
                      + ("" if U.enabled() else " (Only the installed app updates itself.)"))
        Switch(r, self.auto_update).pack()
        r = self._row(body, "Where the time goes", "How long the macro worked on each pet, and what it bought in that time.")
        secondary(r, "View", lambda: self.show_page("Time"), width=96).pack()

    def build_discord(self, st):
        body, _head = self.new_page("Discord")
        self.hook = ctk.StringVar(value=str(st.get("discord_webhook") or ""))
        self.full_log = ctk.BooleanVar(value=bool(st.get("discord_full_log", False)))
        self.ping_role = ctk.StringVar(value=str(st.get("discord_ping_role") or ""))
        self.found_role = ctk.StringVar(value=str(st.get("discord_found_role", FOUND_ROLE) or ""))
        self.ping_dry = ctk.BooleanVar(value=bool(st.get("discord_ping_dry_run", False)))
        self.bot_token = ctk.StringVar(value=str(st.get("discord_bot_token") or ""))

        def fields():
            f = ctk.CTkFrame(body, fg_color="transparent")
            f.pack(fill="x", padx=(10, 14), pady=(0, 14))
            return f
        r = self._hook_row = self._row(body, "Messages", self.HOOK_STEPS)
        secondary(r, "Send test", self.test_discord, width=100).pack()
        f = fields()
        entry(f, self.hook, 300).pack(fill="x")
        self.d_status = label(f, "", 13, MUTED, anchor="w", justify="left", wraplength=600)    # (there once it says something)

        r = self._bot_row = self._row(body, "Bot commands", self.BOT_STEPS)
        secondary(r, "Paste", self.paste_token, width=100).pack()
        f = fields()
        entry(f, self.bot_token, 300, show="•").pack(fill="x")
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        self.bot_lbl = label(row, "Off. Copy your bot token, then press Paste.", 13, MUTED, anchor="w", justify="left",
                             wraplength=480)
        self.bot_lbl.pack(side="left", fill="x", expand=True)
        self.invite_btn = primary(row, "Invite bot", self.invite_bot, width=110)

        self._role_row = self._row(body, "Roles to ping", self.ROLE_STEPS)
        f = fields()
        for i, (title, var) in enumerate((("When a pet is bought or the macro needs you", self.ping_role),
                                          ("For \"Ping if found\" and \"Ping if close\"", self.found_role))):
            f.grid_columnconfigure(i, weight=1, uniform="role")
            label(f, title, 13, MUTED, anchor="w").grid(row=0, column=i, sticky="w", padx=(0 if i == 0 else 16, 0))
            entry(f, var, 200).grid(row=1, column=i, sticky="ew", padx=(0 if i == 0 else 16, 0), pady=(4, 0))
        Switch(self._row(body, "Ping in dry run too", "Also pings for \"would have bought\". Handy to check the ping works."),
               self.ping_dry).pack()
        Switch(self._row(body, "Send the full log", "Every log line, grouped into one message every few seconds."),
               self.full_log).pack()
        for var in (self.hook, self.ping_role, self.found_role):
            var.trace_add("write", self._discord_steps)
        self._discord_steps()

    HOOK_STEPS = ("Purchases, finds and stops go to your channel. Paste its webhook link: channel settings → Integrations → "
                  "Webhooks → New Webhook → Copy Webhook URL. Keep the link private.")
    BOT_STEPS = ("/pause, /start, /status and /update in your server, for members with Manage Server. It needs your own free "
                 "bot: discord.com/developers/applications → New Application → Bot → Reset Token → Copy, then press Paste "
                 "here. Whoever has the token controls the bot.")
    ROLE_STEPS = ("Copy a role's ID with Discord Settings → Advanced → Developer Mode on: Server Settings → Roles → "
                  "right-click the role → Copy Role ID.")
    _bot_works = False

    def _discord_steps(self, *_):
        """The steps for setting something up are there until it is set up."""
        import discord_hook as D
        hook = bool(D.valid(self.hook.get().strip()))
        roles = all(re.fullmatch(r"\d{15,22}", v.get().strip()) for v in (self.ping_role, self.found_role))
        for row, done, steps, short in (
                (self._hook_row, hook, self.HOOK_STEPS, "Purchases, finds and stops go to your channel."),
                (self._bot_row, self._bot_works, self.BOT_STEPS, "/pause, /start, /status and /update, for members with Manage Server."),
                (self._role_row, roles, self.ROLE_STEPS, "The role with this ID gets the ping.")):
            text = short if done else steps
            if row.desc.cget("text") != text:
                row.desc.configure(text=text)

    # ================================================================== Changelog
    def build_changelog(self):
        import changelog as C
        import updater as U
        self.log_page, _head = self.new_page("Changelog")
        self._log_texts, self._log_wrap = [], 0
        self._log_all = C.entries(U.VERSION)
        newest, read = self._log_all[0][0], _ui_state().get("changelog")
        if read is None and not os.path.exists(UI_STATE):     # a first install: nothing is news
            _ui_state_set(changelog=newest)
        elif read != newest:
            self.nav["Changelog"].mark(True)

    def read_changelog(self):
        """Fill the page the first time it is opened, and take the dot away."""
        if _ui_state().get("changelog") != self._log_all[0][0]:
            _ui_state_set(changelog=self._log_all[0][0])
        self.nav["Changelog"].mark(False)
        if self._log_texts:
            return
        colours = {"New": GOOD, "Fixed": GOLD, "Removed": BAD}
        for version, day, items, mine in self._log_all:
            line(self.log_page).pack(fill="x", padx=(10, 14))
            row = ctk.CTkFrame(self.log_page, fg_color="transparent")
            row.pack(fill="x", padx=(10, 14), pady=14)
            left = ctk.CTkFrame(row, fg_color="transparent", width=150, height=44)
            left.pack_propagate(False)
            left.pack(side="left", anchor="n")
            label(left, f"v{version}", 14, TEXT, "bold", anchor="w", height=22).pack(fill="x")
            label(left, day + (" · installed" if mine else ""), 12, LINK if mine else MUTED, anchor="w", height=18).pack(fill="x")
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, anchor="n")
            for kind, text in items:
                r = ctk.CTkFrame(col, fg_color="transparent")
                r.pack(fill="x", pady=(0, 4))
                label(r, kind, 13, colours.get(kind, MUTED), "bold", anchor="w", width=78, height=22).pack(side="left", anchor="n")
                t = label(r, text, 14, TEXT, anchor="w", justify="left", height=22)
                t.pack(side="left", anchor="n")
                self._log_texts.append(t)
        self._fit_log()
        self.log_page.bind("<Configure>", self._fit_log, add="+")

    def _fit_log(self, e=None):
        room = self.holder.winfo_width() / ctk.ScalingTracker.get_widget_scaling(self.holder)
        wrap = max(160, int(room - 150 - 78 - 72) // 10 * 10)
        if room > 50 and wrap != self._log_wrap:
            self._log_wrap = wrap
            for t in self._log_texts:
                t.configure(wraplength=wrap)

    # ================================================================== Where the time goes (opened from Settings)
    def build_time(self):
        import timespent as TS
        self.time_page, head = self.new_page("Time", "Where the time goes")
        secondary(head, "Back", lambda: self.show_page("Settings"), width=80).pack(side="right")
        self.time_span = ctk.StringVar(value="Last 7 days")
        dropdown(head, self.time_span, list(TS.SPANS), 140, lambda _v: self.fill_time()).pack(side="right", padx=10)
        self.time_box = None

    def fill_time(self):
        """Read the numbers and draw the list again (every time the page is opened)."""
        import timespent as TS
        old, self.time_box = self.time_box, ctk.CTkFrame(self.time_page, fg_color="transparent")
        box, t = self.time_box, TS.TimeSpent(P.LOG_DIR)
        rows = t.rows(self.prices, TS.SPANS[self.time_span.get()])
        total, most = sum(r["seconds"] for r in rows), max([r["seconds"] for r in rows] or [1])
        since = datetime.datetime.fromtimestamp(t.since)
        if rows:
            text = f"{TS.words(total)} of searching, counted since {since:%b} {since.day}"
        else:
            text = "Nothing counted yet. Start the macro and look again later."
        label(box, text, 14, MUTED, anchor="w").pack(fill="x", pady=(0, 16))
        table = ctk.CTkFrame(box, fg_color="transparent")
        table.pack(fill="x")
        table.grid_columnconfigure(0, weight=3)
        table.grid_columnconfigure(1, weight=2, minsize=90)
        for i, (title, width) in enumerate((("Time", 74), ("Bought", 66), ("Time per buy", 100)), 2):
            table.grid_columnconfigure(i, minsize=width)
            if rows:
                label(table, title, 13, MUTED, anchor="e").grid(row=0, column=i, sticky="e", pady=(0, 6))
        if rows:
            label(table, "Pet", 13, MUTED, anchor="w").grid(row=0, column=0, sticky="w", pady=(0, 6))
        names = {norm(n): n for n in self.names}
        average = total / max(1, sum(r["bought"] for r in rows))
        for i, r in enumerate(rows):
            name, variant, shiny = r["key"].split("|")
            variant = prices.words(variant, bool(shiny)).capitalize()
            line(table).grid(row=2 * i + 1, column=0, columnspan=5, sticky="ew")
            cell = ctk.CTkFrame(table, fg_color="transparent")
            cell.grid(row=2 * i + 2, column=0, sticky="ew", pady=12)
            pic = thumb(self.icons.get(norm(name)), variant.startswith("Golden"), shiny=bool(shiny))
            ctk.CTkLabel(cell, text="", image=pic or blank(ICON_PX), width=ICON_PX, height=ICON_PX).pack(side="left", padx=(0, 14))
            col = ctk.CTkFrame(cell, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True)
            label(col, names.get(norm(name), name.title()), 14, TEXT, "bold", anchor="w", justify="left", wraplength=190).pack(fill="x")
            if variant != "Normal":
                label(col, variant, 13, variant_colour(variant), anchor="w", height=20).pack(fill="x")
            bar = ctk.CTkProgressBar(table, height=8, width=90, corner_radius=4, fg_color=INNER, progress_color=ACCENT, border_width=0)
            bar.set(r["seconds"] / most)
            bar.grid(row=2 * i + 2, column=1, sticky="ew", padx=(12, 4))
            each = r["seconds"] / r["bought"] if r["bought"] else None
            for c, (text, colour) in enumerate(((TS.words(r["seconds"]), TEXT), (str(r["bought"]), TEXT),
                                                (TS.words(each) if each else "none yet",
                                                 MUTED if not each else BAD if each > 2 * average else GOOD)), 2):
                label(table, text, 14, colour, "bold" if c == 4 else "normal", anchor="e").grid(row=2 * i + 2, column=c, sticky="e")
        if old:
            old.destroy()
        box.pack(fill="x", padx=(10, 14))
        page = self.time_page                                # (the scrollbar isn't always told about its new height)
        self.root.after(100, lambda: page._moved(*page._parent_canvas.yview()))

    # ================================================================== Test (opened from Settings)
    def build_test(self):
        body, head = self.new_page("Test", "Try the double check")
        secondary(head, "Back", lambda: self.show_page("Settings"), width=80).pack(side="right")
        label(body, "Open a booth that has the pet, with the mouse away from the tiles, then press Test. \"Works!\" means a "
                    "purchase with Double check on would go through.", 14, MUTED, anchor="w", justify="left",
              wraplength=640).pack(fill="x", padx=(10, 14), pady=(0, 14))
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", padx=(10, 14))
        self.t_name = ctk.StringVar(value=(self.cfg.get("pets") or [{}])[0].get("name", "Gargantuan "))
        self.t_combo = PetBox(self, row, self.t_name, 280)
        self.t_combo.pack(side="left")
        self.t_src = ctk.CTkSegmentedButton(row, values=["My screen (3 s)", "Screenshot file…"], selected_color=INNER,
                                            selected_hover_color=INNER, unselected_color=FIELD, height=38, corner_radius=9,
                                            unselected_hover_color=INNER, fg_color=FIELD, text_color=TEXT, font=F(13))
        self.t_src.set("My screen (3 s)")
        self.t_src.pack(side="left", padx=10)
        self.t_btn = primary(row, "Test", self.run_test, width=90)
        self.t_btn.pack(side="right")
        self.t_result = label(body, "", 30, MUTED, "bold", anchor="w")
        self.t_result.pack(fill="x", padx=(10, 14), pady=(18, 0))
        self.t_detail = label(body, "No test yet.", 13, MUTED, anchor="nw", justify="left", wraplength=640)
        self.t_detail.pack(fill="x", padx=(10, 14), pady=(4, 12))
        self.t_preview = ctk.CTkLabel(body, text="", fg_color="transparent", corner_radius=12)
        self.t_preview.pack(fill="x", padx=(10, 14), pady=(0, 14))

    def run_test(self):
        pet = " ".join(self.t_name.get().split())
        if self.t_src.get().startswith("Screenshot"):
            path = pick_file("screenshot", "Pick a screenshot of the open booth (mouse off the pets)",
                             [("Images", "*.png *.jpg *.jpeg")], self.root)
            if not path:
                return
            import cv2
            img = cv2.imread(path)
            if img is None:
                self.show_result(False, "Couldn't open that image.", None)
                return
            self._test_image(img, pet)
        else:
            self.t_result.configure(text="…", text_color=MUTED)
            self.t_detail.configure(text="Switch to Roblox — capturing in 3 seconds.")
            self.capture(lambda img: self._test_image(img, pet))

    def _test_image(self, img, pet):
        self.t_btn.configure(state="disabled", text="Testing…")

        def work():
            try:
                ok, detail, shot = recognizer_test(img, pet, self.names)
            except Exception as e:
                ok, detail, shot = False, f"Error: {e}", None
            self.root.after(0, lambda: self.show_result(ok, detail, shot))
        threading.Thread(target=work, daemon=True).start()

    def show_result(self, ok, detail, shot):
        self.t_btn.configure(state="normal", text="Test")
        self.t_result.configure(text="Works!" if ok else "Failed!", text_color=GOOD if ok else BAD)
        self.t_detail.configure(text=detail)
        if shot is not None:
            from PIL import Image
            import cv2
            h, w = shot.shape[:2]
            pw = max(300, int(self.t_preview.winfo_width() / ctk.ScalingTracker.get_widget_scaling(self.t_preview)) - 4)
            scale = min(pw / w, 420 / h)
            im = Image.fromarray(cv2.cvtColor(shot, cv2.COLOR_BGR2RGB)).resize((int(w * scale), int(h * scale)))
            self.preview_img = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            self.t_preview.configure(image=self.preview_img, text="")

    # ================================================================== shared
    def relayout(self):
        """The rows in Favourites order."""
        def fav(r):
            try:
                return int(r.fav.get())
            except ValueError:
                return 999
        self.rows.sort(key=fav)                  # (stable: pets with the same Fav # keep their order)
        order = [id(r) for r in self.rows]
        if order != self.__dict__.get("_shown_order"):          # (only when it really changed: no flicker)
            self._shown_order = order
            self.table_head.grid_forget()
            self.no_pets.grid_forget()
            if self.rows:
                self.table_head.grid(row=0, column=0, sticky="ew")
            else:
                self.no_pets.grid(row=0, column=0, sticky="w", pady=10)
            for i, r in enumerate(self.rows, 1):
                r.frame.grid(row=i, column=0, sticky="ew")
        self.nav["Pets"].count(len(self.rows))
        self.update_status()

    def add_row(self):
        """A newly favourited pet shows up FIRST in Favourites: it becomes Fav #1 and every other pet
        moves down one. Its editor opens right away."""
        for r in self.rows:
            try:
                r.fav.set(str(int(r.fav.get()) + 1))
            except ValueError:
                pass
        row = PetRow(self, self.table, {"tile": 1, "name": "Gargantuan "})
        self.rows.insert(0, row)
        self.relayout()
        win = row.edit()

        def cancelled():
            # closed without a real name: take the empty card out again (and move the others back)
            if not row.name.get().strip().lower().startswith(("gargantuan ", "titanic ")) \
                    or len(row.name.get().split()) < 2:
                if row in self.rows:
                    self.remove_row(row)
        win.bind("<Destroy>", lambda e: e.widget is win and self.root.after(50, cancelled), add="+")

    def remove_row(self, row):
        """Removing a pet = it was unfavourited: every pet after it moves up one place."""
        try:
            gone = int(row.fav.get())
        except ValueError:
            gone = None
        row.frame.destroy()
        self.rows.remove(row)
        if gone is not None:
            for r in self.rows:
                try:
                    f = int(r.fav.get())
                    if f > gone:
                        r.fav.set(str(f - 1))
                except ValueError:
                    pass
        self.relayout()
        self.changed()

    def refresh_library(self):
        self.names = library_names()
        self.lib_label.configure(text=f"{len(self.names)} known")
        self.icons = pet_icons()
        for r in self.rows:
            r.refresh_icon()
        self.__dict__.pop("_small_icons", None)
        self.update_status()

    def stop_key_text(self):
        k = self.stop_key.get()
        return k

    def main_button(self):
        """Start, or while it runs: pause and go on."""
        if self._running:
            self.set_paused(not self.is_paused())
        else:
            self.start()

    def update_status(self):
        """The box in the sidebar: what the macro is doing, in words and colour."""
        if "stop_hint" not in self.__dict__ or "stop_key" not in self.__dict__ or "pets_note" not in self.__dict__:
            return                                             # (the window is still being built)
        running, dry = self._running, self.dry.get()
        if running:
            dry = bool(self.sniper and self.sniper.S.get("dry_run", True))
        words, colour = (("Paused", GOLD) if self.is_paused() else ("Running", GOOD) if running else ("Stopped", "#6d6e78"))
        self.status_lbl.configure(text=words)
        self.dot.configure(image=round_dot(colour))
        self.run_btn.configure(text="Go on" if self.is_paused() else "Pause" if running else "Start")
        self.dry_lbl.configure(text="On" if dry else "Off", text_color=GOOD if dry else BAD)
        self.stop_hint.configure(text=f"{self.stop_key_text()} stops it" if running else "")
        if running != self.__dict__.get("_shown_running"):
            self._shown_running = running
            if running:
                self.stop_btn.pack(side="left", padx=(8, 0))
            else:
                self.stop_btn.pack_forget()
            if self.min_btn:
                if running:
                    self.min_btn.pack_forget()
                else:
                    self.min_btn.pack(fill="x", padx=14, pady=(8, 0), before=self.foot)
        self.pets_note.configure(text="" if not running or not self.rows else
                                 "The macro is running. What you change here counts from the next Start.")
        self.pump_stats()

    def collect(self) -> dict:
        cfg = load_cfg()
        st = cfg.get("settings") or {}
        st["dry_run"] = bool(self.dry.get())
        st.pop("use_recognizer", None)                     # (one switch for every pet, now on each pet's card)
        st["max_total_spend"] = self.total.get().strip() or 0
        st["stop_key"] = self.stop_key.get().lower()
        st["autofill_names"] = bool(self.autofill.get())
        st["auto_update"] = bool(self.auto_update.get())
        st["reopen_roblox"] = bool(self.reopen.get())
        st["own_roblox"] = bool(self.own.get())
        st["restart_hours"] = (st.get("restart_hours") or 6) if self.restart.get() else 0
        st["overlay"] = bool(self.overlay_on.get())
        st["overlay_span"] = self.overlay_time()
        st["discord_webhook"] = self.hook.get().strip()
        st["discord_full_log"] = bool(self.full_log.get())
        st["discord_ping_role"] = self.ping_role.get().strip()
        st["discord_bot_token"] = self.bot_token.get().strip()
        st["discord_found_role"] = self.found_role.get().strip()
        st["discord_ping_dry_run"] = bool(self.ping_dry.get())
        st.pop("expensive_cooldown", None)
        st.pop("recognizer_checks_variant", None)          # removed feature
        cfg["settings"] = st
        cfg["pets"] = [r.to_dict() for r in self.rows]
        return cfg

    def save(self, quiet=False):
        cfg = self.collect()
        with open(CFG, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, sort_keys=False, allow_unicode=True)
        if not quiet:
            self.write("Saved settings.")
        self.root.after(200, self.auto_fetch_icons)
        self.root.after(200, self.refresh_bot)
        return cfg

    def clipboard_text(self) -> str:
        """What you copied. In the hidden desktop: what you copied on your normal desktop (its own clipboard holds the
        pet names the macro pastes)."""
        import hidden as H
        text = H.pc_clipboard() if H.in_room() else ""
        if not text:
            try:
                text = self.root.clipboard_get()
            except Exception:
                text = ""
        return text.strip()

    def _paste(self, event):
        """Ctrl+V in any box of this window."""
        w, text = event.widget, self.clipboard_text()
        try:
            w.delete("sel.first", "sel.last")
        except Exception:
            pass
        w.insert("insert", text)
        return "break"

    def paste_token(self):
        text = self.clipboard_text()
        if not text:
            self._bot_status("bad", "Nothing to paste: copy the bot token first.")
            return
        self.bot_token.set(text)
        self.save(quiet=True)

    def invite_bot(self):
        import webbrowser
        if self.__dict__.get("_bot_link"):
            webbrowser.open(self._bot_link)

    def test_discord(self):
        url = self.hook.get().strip()
        if not url:
            messagebox.showinfo("Discord", "Paste your channel's webhook link first.")
            return
        self.write("Discord: sending a test message…")

        def work():
            import discord_hook as D
            role = self.ping_role.get().strip()
            found = self.found_role.get().strip()
            ok, msg = D.test(url, role, found)
            text = (("Test message sent ✓ - check the channel"
                     + (" (your roles should have been pinged)." if role or found else ".")) if ok else f"Failed - {msg}")
            self.write("Discord: " + text)
            self.root.after(0, lambda: (self.d_status.configure(text=text, text_color=GOOD if ok else BAD),
                                        self.d_status.pack(fill="x", pady=(4, 0))))
            if ok:
                self.root.after(0, lambda: self.save(quiet=True))
        threading.Thread(target=work, daemon=True).start()

    def add_icon(self):
        path = pick_file("icon", "Pick the pet's plain square icon (no crown / frame / ?????)",
                         [("Images", "*.png *.jpg *.jpeg *.webp")], self.root)
        if not path:
            return
        guess = os.path.splitext(os.path.basename(path))[0]
        if not guess.lower().startswith(("gargantuan", "titanic")):
            guess = "Gargantuan " + guess.replace("-", " ").title()
        name = simpledialog.askstring("Pet name", "Exact in-game name:", initialvalue=guess, parent=self.root)
        if not name:
            return
        name = " ".join(name.split())
        os.makedirs(NEW_ICONS, exist_ok=True)
        shutil.copy(path, os.path.join(NEW_ICONS, name + ".png"))
        if messagebox.askyesno("Golden icon", "Do you also have its GOLDEN icon? (optional)"):
            g = pick_file("icon", "Pick the pet's GOLDEN icon", [("Images", "*.png *.jpg *.jpeg *.webp")], self.root)
            if g:
                shutil.copy(g, os.path.join(NEW_ICONS, name + " golden.png"))
        self._run_bg(lambda rec: rec.add_from_folder(log=self.write), "Adding icon")

    def get_new_icons(self):
        """Settings → Get new icons: all the pets BIG Games has and the library doesn't, in a few seconds."""
        if self.__dict__.get("_fetching"):
            return
        self._fetching = True
        self.icons_btn.configure(state="disabled")
        said = ["Couldn't reach BIG Games. Try again in a minute."]
        self.lib_label.configure(text="Looking…")

        def job(rec):
            added = rec.fetch_new(log=lambda m: None)
            said[0] = (f"{len(added)} new pet{'s' if len(added) != 1 else ''} added:\n\n" + "\n".join(sorted(added)) if added
                       else "You already have the icon of every pet.")
            if added:
                self.root.after(0, lambda: self.add_event("info", "New icons: " + ", ".join(sorted(added))))

        def done():
            self._fetching = False
            self.root.after(0, lambda: self.icons_btn.configure(state="normal"))
            self.root.after(50, lambda: messagebox.showinfo("Pet icons", said[0]))    # (after refresh_library)
        self._run_bg(job, "Downloading icons", on_done=done)

    def auto_fetch_icons(self):
        """Icons for pets in the list that the library doesn't have yet are downloaded from BIG Games by
        themselves (once per name per session, in the background)."""
        tried = self.__dict__.setdefault("_icon_tried", set())
        have = {norm(n) for n in self.names}
        want = [n for n in (" ".join(r.name.get().split()) for r in self.rows)
                if n and norm(n) not in have and norm(n) not in tried
                and norm(n).startswith(("gargantuan ", "titanic "))]
        if not want or self.__dict__.get("_fetching"):
            return
        tried.update(norm(n) for n in want)
        self._fetching = True

        def job(rec):
            added = rec.fetch_from_api(want, log=lambda m: None)
            for n in want:
                ok = norm(n) in {norm(a) for a in added}
                self.root.after(0, lambda n=n, ok=ok: self.add_event(
                    "info" if ok else "warn", f"Icon for {n} downloaded" if ok else
                    f"No icon for {n} at BIG Games yet - add it in Settings → Add icon"))
        self._run_bg(job, "Downloading icons", on_done=lambda: setattr(self, "_fetching", False))

    def _run_bg(self, job, label_, on_done=None):
        def work():
            try:
                import recognizer as RZ
                rec = RZ.Recognizer()
                try:
                    job(rec)
                finally:
                    rec.close()
            except Exception as e:
                self.write(f"{label_} failed: {e}")
            finally:
                if on_done:
                    on_done()
            self.root.after(0, self.refresh_library)
        threading.Thread(target=work, daemon=True).start()

    def run_minimized(self):
        """Open the hidden desktop; this window closes and opens again in there."""
        import hidden as H
        if self._running or self.__dict__.get("_opening"):
            messagebox.showinfo("Run minimized", "Stop the macro first.")
            return
        if H.is_open():
            messagebox.showinfo("Run minimized", "The hidden desktop is already open: look for its window in the taskbar.")
            return
        cfg, own = self.save(quiet=True), bool(self.own.get())
        import ps99lib as L
        close = not own and L.W.roblox_open()                 # (the same login can't play twice)
        if self._can_go(cfg):
            text = ("Opens a second desktop in its own window, then Pet Simulator 99, and starts the macro. The window minimizes "
                    "itself once the macro is searching.")
            if not cfg["settings"]["dry_run"]:
                text += "\n\nDry run is OFF: the macro WILL spend diamonds."
        else:
            text = ("Opens a second desktop in its own window, and Pet Simulator 99 in it. " +
                    ("Log in to the macro's account there" if own else "Wait until the game has loaded") +
                    ", then press Start. The next time, it does all of that by itself.")
        if close:
            text += "\n\nRoblox on this desktop is closed first."
        text += ("\n\nWindows may ask for permission or for your Windows password (not your PIN). That box belongs to Windows; "
                 "this app never sees the password.")
        if not messagebox.askokcancel("Run minimized", text):
            return
        if close:
            L.W.end_roblox()
        try:
            H.open_window()
        except OSError as e:
            messagebox.showwarning("Run minimized", f"Couldn't open it: {e}")
            return
        self.root.destroy()

    ROOM_TEXT = ("This is the hidden desktop. Open the game and press Start. You can minimize this window: the macro keeps "
                 "going.")
    _tuck = False                                             # minimize the hidden desktop as soon as the macro searches

    def _can_go(self, cfg) -> bool:
        """Can the hidden desktop start the macro by itself? Not before it ran once on this Roblox login: you may have to
        log in first, and it stops when somebody else is playing."""
        ui = _ui_state()
        return bool(ui.get("account") and (ui.get("account_own") is True) == bool(self.own.get()) and self.reopen.get()
                    and any(p.get("enabled", True) is not False for p in cfg["pets"]))

    def room_go(self):
        """The hidden desktop was opened with Run minimized: open the game and start the macro, without a click."""
        threading.Thread(target=self._close_extras, daemon=True).start()
        self._tuck = True
        cfg = self.save(quiet=True)
        if self._running:
            return
        if not self._can_go(cfg):
            self.room_lbl.configure(text=("Log in to the macro's account" if self.own.get() else "Wait until the game has loaded")
                                    + ", then press Start. This window minimizes itself once the macro is searching.")
            self.open_game()
            return
        why = self._start_alone(cfg)
        if why:
            self.room_lbl.configure(text=f"The macro didn't start: {why}")
            self.write(f"The macro didn't start: {why}")
            return
        self.room_lbl.configure(text="Opening the game and starting the macro. This window minimizes itself once it is searching.")

    def _close_extras(self):
        """Windows opens your startup apps in the hidden desktop, too, some of them a little later: close them there."""
        import winplat as W
        names = []
        for wait in (1, 6, 12, 20, 30):
            time.sleep(wait)
            try:
                names += [n for n in W.close_startup_apps() if n not in names]
            except Exception as e:
                self.write(f"(couldn't close the startup apps in here: {e})")
                return
        if names:
            self.write("Closed startup apps in the hidden desktop: " + ", ".join(names))

    def open_game(self):
        import hidden as H
        own = bool(self.own.get())
        try:
            H.open_game(own)
        except OSError as e:
            messagebox.showwarning("Open Pet Simulator 99", f"Roblox didn't open: {e}." if own else
                                   "Windows couldn't open Roblox. Open it from the Start menu.")
            return
        if own:
            self.game_btn.configure(state="disabled", text="Opening…")
            self.root.after(500, self._game_opening)

    def _game_opening(self, waited=0):
        """The separate Roblox is opening (or being installed, the first time): the button says so."""
        import gameuser as G
        how = G.state()[0]
        if how == "installing":
            self.game_btn.configure(text="Installing Roblox…")
        if how in ("", "installing", "opening") and waited < (480 if how == "installing" else 90):
            self.root.after(1000, lambda: self._game_opening(waited + 1))
            return
        self.game_btn.configure(state="normal", text="Open Pet Simulator 99")
        if how != "open":
            messagebox.showwarning("Open Pet Simulator 99", "Roblox didn't open: "
                                   + (how[8:] if how.startswith("failed") else "it took too long") + ".")

    # ---- the separate Roblox account of the hidden desktop (gameuser.py) ----
    def show_own(self, text=""):
        """The right side of its row in Settings. text: something is being done."""
        import gameuser as G
        for w in self.own_box.winfo_children():
            w.destroy()
        if text:
            label(self.own_box, text, 13, MUTED).pack()
        elif G.ready():
            link(self.own_box, "Remove", self.remove_own).pack(side="left", padx=(0, 10))
            Switch(self.own_box, self.own).pack(side="left")
        else:
            self.own.set(False)
            secondary(self.own_box, "Set up", self.set_up_own, width=96).pack()

    def _own_possible(self, title) -> bool:
        import hidden as H
        if self._running or H.in_room() or H.is_open():
            messagebox.showinfo(title, "Close the hidden desktop first, then do this in the normal window.")
            return False
        return True

    def _own_helper(self, title, start, text, done):
        """Windows asks for permission, then the helper works while the row says so."""
        import gameuser as G
        try:
            finish = start(self.root.winfo_id())
        except OSError as e:
            messagebox.showinfo(title, f"Nothing was changed. {G.explain(e.winerror or 0)}")
            return
        self.show_own(text)

        def work():
            try:
                why = finish()
                why = G.explain(why) if why else ""
            except OSError as e:
                why = str(e)

            def after():
                self.show_own()
                if why:
                    messagebox.showwarning(title, f"That didn't work. {why}")
                else:
                    done()
            self.root.after(0, after)
        threading.Thread(target=work, daemon=True).start()

    def set_up_own(self):
        import gameuser as G
        title = "Separate Roblox account"
        if not self._own_possible(title) or not messagebox.askokcancel(
                title, "This makes a second Windows user on this PC, called " + G.USER + ". Roblox in the hidden desktop then "
                "runs as that user, with its own login. Your own Roblox stays as it is.\n\n"
                "•  It has no administrator rights and isn't shown on the sign-in screen.\n"
                "•  Its password is random and is only kept in Windows' Credential Manager.\n"
                "•  \"Remove\" deletes it again, with its Roblox.\n\nWindows asks for permission now. Go on?"):
            return

        def done():
            self.own.set(True)
            self.show_own()
            self.save(quiet=True)
            messagebox.showinfo(title, "It's ready. Now:\n\n"
                                "1.  Press Run minimized, then Open Pet Simulator 99 in the hidden desktop. The first time, it "
                                "installs Roblox there, which takes about a minute.\n"
                                "2.  Log in to the macro's account, then press Open Pet Simulator 99 again.\n"
                                "3.  That account needs its own diamonds, and your pets in its Favourites.")
        self._own_helper(title, G.set_up, "Setting up…", done)

    def remove_own(self):
        import gameuser as G
        title = "Separate Roblox account"
        if self._own_possible(title) and messagebox.askokcancel(
                title, f"Delete the Windows user {G.USER} with its Roblox and its login? The Roblox account itself isn't "
                "touched. The hidden desktop uses your own Roblox again."):
            def done():
                self.own.set(False)
                self.save(quiet=True)
            self._own_helper(title, G.remove, "Removing…", done)

    def start(self):
        if self.__dict__.get("_opening"):
            return
        import hidden as H
        if H.is_open():
            messagebox.showinfo("Start", "The hidden desktop is open: press Start in its window instead.")
            return
        cfg = self.save(quiet=True)
        if not cfg["pets"]:
            messagebox.showwarning("No pets", "Add at least one pet first.")
            return
        if not any(p.get("enabled", True) is not False for p in cfg["pets"]):
            messagebox.showwarning("No pets on", "Every pet is switched off. Switch on Search for at least one.")
            return
        if not self.mac_permissions():
            return
        if not messagebox.askokcancel("Favourites", "Every pet in the list must be in your Trading Terminal's "
                                      "Favourites tab (any order - the macro finds them by their pictures)."
                                      "\n\nRoblox must be open. Press OK and keep your hands off the mouse."):
            return
        me, who = self.roblox_account()
        last = _ui_state().get("account")
        if me and last and me != last and not messagebox.askyesno(
                "Different Roblox account", f"Roblox is playing as {who}. Last time the macro ran on {self.account_name(last)}."
                "\n\nTo change it, " + ("switch accounts in that Roblox." if self.own.get() else
                                         "open the Roblox app from the Start menu and switch accounts there.") +
                "\n\nStart on this account anyway?", icon="warning"):
            return
        if not cfg["settings"]["dry_run"] and not messagebox.askyesno(
                "Real purchases", "Dry run is OFF - the macro WILL spend diamonds" + (f" of {who}" if me else "")
                + ".\n\nStart anyway?", icon="warning"):
            return
        why = self._go(cfg, me)
        if why:
            messagebox.showerror("Setup problem", why)

    def _go(self, cfg, me, expect=("", "")) -> str:
        """Start the macro without asking anything. -> "" or why it can't"""
        if me:
            self._played_as(me)
        import ps99lib as L
        import sniper as S
        try:
            self.sniper = S.Sniper(cfg, L.load_calibration())
        except S.ConfigError as e:
            return str(e)
        self.sniper.account = expect                          # (known only once Roblox is open)
        self.sniper.on_order = lambda pets: self.root.after(0, lambda: self._set_order(pets))
        logging.getLogger("sniper").addHandler(QueueHandler(self.q))
        self._running = True
        self.update_status()
        threading.Thread(target=self._run, daemon=True).start()
        self.show_overlay()
        return ""

    def _played_as(self, account):
        """The account the macro runs on, and whether that is the hidden desktop's own login."""
        import hidden as H
        _ui_state_set(account=account, account_own=bool(self.own.get()) and H.in_room())

    # ---- the overlay in the game (Windows) ----
    overlay = None

    def overlay_time(self) -> str:
        import overlay as O
        return next((k for k, names in O.SPANS.items() if names[0] == self.overlay_span.get()), "session")

    def show_overlay(self):
        """Matches the overlay to the settings and to whether the macro runs; both can change at any time."""
        want = WIN and self._running and bool(self.overlay_on.get()) and self.sniper is not None
        if self.overlay and (not want or self.overlay.sniper is not self.sniper):
            self.overlay.close()
            self.overlay = None
        if want and not self.overlay:
            import overlay as O
            self.overlay = O.Overlay(self.sniper, self.icons, log=lambda t: self.root.after(0, lambda: self.write(t)))
        if self.overlay:
            self.overlay.span = self.overlay_time()

    def account_name(self, number) -> str:
        return (_ui_state().get("accounts") or {}).get(number) or f"user {number}"

    def roblox_account(self) -> tuple:
        """Who is playing in Roblox right now -> (user number, name to show), or ("", "")."""
        if not WIN:
            return "", ""
        try:
            import winplat as W
            number, name = W.roblox_account()
        except Exception:
            return "", ""
        if name:                                             # (a fresh game only logs the number: remember the name)
            _ui_state_set(accounts={**(_ui_state().get("accounts") or {}), number: name})
        return number, self.account_name(number) if number else ""

    def _set_order(self, pets):
        """The macro found the pets at other Favourites positions: remember the right places."""
        new = {(norm(p["name"]), prices.words(p["variant"], p["shiny"])): p["tile"] for p in pets}
        for r in self.rows:
            d = r.to_dict()
            n = new.get((norm(d["name"]), d["variant"]))
            if n:
                r.fav.set(str(n))
        self.relayout()
        self.save(quiet=True)

    # ---- macOS permissions ----------------------------------------------------------------
    def mac_permissions(self, quiet: bool = False) -> bool:
        """macOS: the app may only click / type into Roblox with Accessibility, and only see the game with
        Screen Recording. Checks both; if one is missing, explains where to switch it on and opens that page."""
        if not P.IS_MAC:
            return True
        try:
            import macplat as M
        except Exception:
            return True
        acc = M.accessibility_ok(prompt=not quiet)
        scr = M.screen_recording_ok()
        if acc and scr:
            return True
        if quiet and self.__dict__.get("_perm_told"):
            return False
        self._perm_told = True
        if not scr:
            M.screen_recording_ok(prompt=True)            # puts PS99 Sniper in the Screen Recording list
        missing = [n for n, ok in (("Accessibility", acc), ("Screen Recording", scr)) if not ok]
        messagebox.showwarning(
            "Allow PS99 Sniper", "macOS needs your OK before the macro can work:\n\n"
            + "\n".join(f"  •  {n}" for n in missing)
            + "\n\nSystem Settings > Privacy & Security > " + " / ".join(missing)
            + ": switch PS99 Sniper ON (if it's already on, switch it off and on again)."
            + ("\n\nThen QUIT PS99 Sniper (Cmd+Q) and open it again - macOS only lets it see the screen after "
               "a restart." if not scr else "")
            + "\n\nOptional: Input Monitoring lets the stop key work (on a MacBook hold fn with it). Moving "
              "the mouse into the top-left corner always stops it.")
        M.open_privacy_settings("Accessibility" if not acc else "ScreenCapture")
        return False

    # ---- auto-update -------------------------------------------------------------------
    def check_updates(self, manual=False):
        import updater as U
        if self._update:                                     # already downloaded: install it now
            if manual:
                self.maybe_apply_update()
            return
        if self._checking:
            return
        self._checking = True

        def ui(text, color=MUTED):
            self.root.after(0, lambda: self.show_version(text, color))

        def done():
            self._checking = False
            if hasattr(self, "upd_btn"):
                self.root.after(0, lambda: self.upd_btn.configure(state="normal"))

        if hasattr(self, "upd_btn"):
            self.upd_btn.configure(state="disabled")
        if manual:
            ui("Checking…")

        def work():
            try:
                info = U.check()
            except Exception as e:
                err = str(e)                      # (e itself is gone once this block ends)
                done()
                if manual:
                    ui(f"v{U.VERSION}")
                    self.write(f"Couldn't check for updates ({err}).")
                    self.root.after(0, lambda: messagebox.showwarning(
                        "Updates", f"Couldn't reach GitHub to check for updates.\n\n{err}"))
                elif self.auto_update.get():
                    self.root.after(30 * 60 * 1000, self.check_updates)
                return
            if not info:
                done()
                ui(f"v{U.VERSION}, up to date" if manual else f"v{U.VERSION}")
                if manual:
                    self.write(f"You're on the newest version (v{U.VERSION}).")
                    self.root.after(6000, lambda: ui(f"v{U.VERSION}"))
                elif self.auto_update.get():
                    self.root.after(30 * 60 * 1000, self.check_updates)       # look again in 30 min
                return
            try:
                self.write(f"New version v{info['version']} found - downloading…")
                ui(f"Getting v{info['version']}…", GOLD)
                path = U.download(info, lambda f: ui(f"Getting v{info['version']}… {f:.0%}", GOLD))
            except Exception as e:
                done()
                self.write(f"Update v{info['version']} couldn't be downloaded ({e}) - will try again later.")
                ui(f"v{U.VERSION}")
                if self.auto_update.get():
                    self.root.after(30 * 60 * 1000, self.check_updates)
                return
            self._update = (info["version"], path)
            done()
            ui(f"v{info['version']} is ready", GOOD)
            self.root.after(0, self.maybe_apply_update)

        threading.Thread(target=work, daemon=True).start()

    def show_version(self, text, color=MUTED):
        """The version line in the sidebar, with its button when there is something to press."""
        import updater as U
        self.ver_label.configure(text=text, text_color=color)
        if hasattr(self, "upd_btn"):
            self.upd_btn.configure(text="Install" if self._update else "check for updates")
            if text == f"v{U.VERSION}" or (self._update and text.endswith("ready")):
                self.upd_btn.pack(side="left", padx=(4, 0))
            else:
                self.upd_btn.pack_forget()

    def maybe_apply_update(self):
        if not self._update:
            return
        version, path = self._update
        if self.__dict__.get("_opening"):                 # (setting up from the Favourites: a moment later)
            self.root.after(5000, self.maybe_apply_update)
            return
        if self._running:
            self.write(f"Update v{version} is ready - it installs as soon as the macro stops.")
            return
        if self.__dict__.get("_applying"):                # (two reasons to install it came together)
            return
        self._applying = True
        self.write(f"Updating to v{version} - the app closes and reopens by itself in a few seconds…")
        self.show_version(f"Updating to v{version}…", GOLD)
        try:
            self.save(quiet=True)                     # keep anything you changed but didn't save
        except Exception:
            pass

        def go():
            import updater as U
            note = self.__dict__.get("_note")                 # (/update: what to do when the app is open again)
            if note:
                _ui_state_set(updating={**note, "at": time.time()})
            try:
                U.apply(path)
            except Exception as e:
                self.write(f"Update couldn't start ({e}).")
                self._update = None
                self._applying = False
                if note:
                    self.after_update()
                return
            self.root.destroy()
            os._exit(U.EXIT_AFTER_APPLY)              # (Mac: 75 = the launcher opens the new version)
        self.root.after(2500, go)

    # ---- /update from Discord: nobody is at the PC, so it asks nothing, and the macro goes on afterwards
    def update_now(self, who) -> str:
        import updater as U
        if not U.enabled():
            return "Only the installed app can update itself."
        if self._checking or self.__dict__.get("_note"):
            return "I'm already getting an update. Try again in a few minutes."
        if self.__dict__.get("_opening"):
            return "The app is reading your Favourites right now. Try again in a minute."
        self._checking = True
        try:
            if not self._update:
                info = U.check()
                if not info:
                    return f"v{U.VERSION} is already the newest version."
                self.write(f"/update by {who} (Discord): getting v{info['version']}…")
                self._update = (info["version"], U.download(info))
        except Exception as e:
            return f"I couldn't get the update ({e}). " + ("The macro keeps running." if self._running else "Try again later.")
        finally:
            self._checking = False
        running = bool(self._running and self.sniper)
        self._note = {"from": U.VERSION, "running": running, "paused": bool(running and self.sniper.paused)}
        self.root.after(0, lambda: self._make_way(self.sniper, time.time()) if running
                        else self.root.after(4000, self.maybe_apply_update))
        return (f"⬇️ Updating v{U.VERSION} to v{self._update[0]}. "
                + ("The macro finishes what it's doing first, then goes on in the new version. "
                   if running and not self._note["paused"] else "") + "I'll write here when it's done.")

    def _make_way(self, sn, since):
        """Let the macro finish its booth, then stop it (_finished installs the update)."""
        if not self._running or sn is not self.sniper or sn.stopped:
            self._note["running"] = False                     # (you stopped it yourself meanwhile: it stays off)
            if not self._running:
                self.maybe_apply_update()
            return
        sn.paused = True
        if not sn.resting and time.time() - since < 300:
            self.root.after(300, lambda: self._make_way(sn, since))
            return
        sn.stop_reason, sn.stopped = f"updating to v{self._update[0]}", True

    def after_update(self):
        """The app is open again after /update: say so in Discord, and start the macro if it was running."""
        import updater as U
        note, self._note = _ui_state().get("updating"), None
        if not isinstance(note, dict):
            return
        _ui_state_set(updating=None)
        if time.time() - float(note.get("at") or 0) > 1200:   # (the PC was off in between: too long ago to just start)
            return
        cfg = self.save(quiet=True)
        st = cfg["settings"]
        import discord_hook as D
        D.configure(str(st.get("discord_webhook") or ""), st.get("discord_ping_role"), st.get("discord_found_role"))
        done = f"PS99 Sniper updated to v{U.VERSION}"
        if U.VERSION == note.get("from"):
            done = f"The update didn't install, it's still v{U.VERSION}"
        if not note.get("running"):
            D.event(done, "The macro wasn't running, so it stays off.", D.PURPLE)
            return
        why = "" if self._running else self._start_alone(cfg)
        if not why and note.get("paused"):
            self.sniper.paused = True
            self.update_status()
        if why:
            self.write(f"The macro didn't start again after the update: {why}")
            D.event(done, f"The macro didn't start again: {why}", D.RED, ping="trouble")
        else:
            D.event(done, "The macro is still paused." if note.get("paused") else "The macro is going on.", D.GREEN)

    def _start_alone(self, cfg) -> str:
        """Start with nobody at the PC to answer questions (/start, /update). -> "" or why it doesn't"""
        me, who = self.roblox_account()
        last = _ui_state().get("account")
        if me and last and me != last:
            return f"Roblox is playing as {who} now, not as {self.account_name(last)}."
        if not any(p.get("enabled", True) is not False for p in cfg["pets"]):
            return "No pet is switched on."
        # (Roblox is closed: the macro opens it, and stops if somebody else is logged in there)
        return self._go(cfg, me, expect=(last, self.account_name(last)) if last else ("", ""))

    def start_now(self, who) -> str:
        """/start while the macro is off (called from the bot's thread)."""
        answer, done = [], threading.Event()

        def go():
            import hidden as H
            try:
                if self._running:
                    why = ""
                elif self.__dict__.get("_opening") or self._checking or self.__dict__.get("_note"):
                    why = "The app is busy right now. Try again in a minute."
                elif H.is_open():
                    why = "The hidden desktop is open, and the macro belongs in there."
                else:
                    self.write(f"Started by {who} (Discord).")
                    why = self._start_alone(self.save(quiet=True))
                answer.append(why)
            except Exception as e:
                answer.append(f"{e}")
            done.set()
        self.root.after(0, go)
        if not done.wait(30):
            return "The app doesn't answer. Maybe a window with a question is open on the PC."
        if answer[0]:
            self.write(f"/start: {answer[0]}")
            return f"The macro didn't start. {answer[0]}"
        dry = self.sniper.S.get("dry_run", True)
        return "▶️ Started." + (" Dry run is on, so it won't buy anything." if dry else "")

    def _run(self):
        try:
            self.sniper.run()
        except Exception as e:
            self.write(f"Stopped with an error: {e}")
        finally:
            self.root.after(0, self._finished)

    def _finished(self):
        lg = logging.getLogger("sniper")
        for h in list(lg.handlers):
            if isinstance(h, QueueHandler):
                lg.removeHandler(h)
        self._running = False
        self.show_overlay()
        self.update_status()
        self.pump_stats()
        if self._update:
            self.root.after(3000, self.maybe_apply_update)
        if self.sniper:
            self.write(f"■ Macro stopped: {self.sniper.stop_reason}")
        self.root.deiconify()
        self.root.lift()                               # bring the menu back so you see it stopped

    # ---- pause (button and Discord bot) ------------------------------------------------
    def is_paused(self) -> bool:
        return bool(self._running and self.sniper and self.sniper.paused)

    def set_paused(self, on: bool, who: str = "") -> str:
        """Pause the running macro or let it go on. -> what happened, in words (the bot's answer in Discord)"""
        if not self._running or not self.sniper:
            return "The macro isn't running."
        if self.sniper.paused == on:
            return "It's already paused." if on else "It isn't paused, it's running."
        self.sniper.paused = on
        by = f" by {who} (Discord)" if who else ""
        self.write(f"Pause{by}: it finishes what it's doing first." if on else f"Started again{by}.")
        self.root.after(0, self.update_status)
        return "⏸️ Pausing. It finishes the booth it's in first." if on else "▶️ Going on."

    def on_command(self, name, who, options):
        """A command from Discord."""
        if name == "status":
            return self.status_report(options.get("prices"), options.get("exclude") == "purchased")
        if name == "update":
            return self.update_now(who)
        if name == "start" and not self._running:
            return self.start_now(who)
        return self.set_paused(name == "pause", who)

    def on_buy(self, key, price, who, finish) -> str:
        """The green button under "Pet close to your price". -> "" (the macro goes back for it) or why not"""
        if not self._running or not self.sniper:
            return "The macro isn't running. Use /start, then press the button again."
        if self.sniper.paused:
            return "The macro is paused. Use /start, then press the button again."
        return self.sniper.order(key, price, who, finish)

    def status_report(self, span=None, skipped=False):
        """/status: is the macro running, the game, the cheapest prices and what was bought.
        -> (words, pictures, words without the pictures)"""
        import ps99lib as L
        sn, pictures = self.sniper, []
        if not self._running or not sn:
            last = f" Last stop: {sn.stop_reason}." if sn and sn.stop_reason else ""
            text = f"🔴 **Offline.** The app is open, but the macro isn't running.{last}"
        else:
            st = sn.stats
            secs = int(time.time() - st["started"])
            closed = P.IS_WIN and not L.W.roblox_open()
            text = (("⏸️ **Online, paused**" if sn.paused else "🟠 **Roblox is closed**" + (
                     ", opening it again" if sn.S.get("reopen_roblox", True) is not False else "") if closed else
                     "🟠 **Trying to get back into the game**" if sn._outage else "🟢 **Online**")
                    + (" · dry run" if sn.S.get("dry_run", True) else "")
                    + f"\nRunning for {secs // 3600}h {secs // 60 % 60:02d}m · {st['searches']} searches · "
                    + f"{st['bought']} bought · {L.fmt_price(st['spent']) if st['spent'] else '0'} spent")
            try:
                game, why = L.game_picture()
            except Exception as e:
                game, why = None, f"no picture ({e.__class__.__name__})"
            pictures += [game] if game else []
            text += f"\n({why})" if why else ""
        try:
            card, plain = self.price_card(span, skipped)
        except Exception as e:
            self.write(f"(the prices for /status couldn't be made: {e})")
            card, plain = None, ""
        return text, pictures + ([card] if card else []), text + (f"\n\n{plain}" if plain else "")

    def refresh_bot(self):
        """Connect, reconnect or disconnect the Discord bot when its settings changed."""
        want = (self.bot_token.get().strip(), self.hook.get().strip())
        if want == self.__dict__.get("_bot_with"):
            return
        self._bot_with = want
        import discord_hook as D
        if self.__dict__.get("bot"):
            self.bot.stop()
            self.bot = D.sender = None
        self._bot_status("off", "")
        if not want[0]:
            return
        if not re.fullmatch(r"[\w-]{20,40}\.[\w-]{4,12}\.[\w-]{20,80}", want[0]):
            self._bot_status("bad", f"That isn't a bot token. A token is about 70 characters with two dots in it; this is "
                                    f"{len(want[0])} characters. Copy it again and press Paste.")
            return
        try:
            import discord_bot as B
            import websocket  # noqa: F401
        except ImportError as e:
            self._bot_status("bad", f"This version can't run the bot ({e.name} is missing).")
            return
        self.bot = B.Bot(*want, self.on_command,
                         lambda state, text: self.root.after(0, lambda: self._bot_status(state, text)))
        self.bot.on_buy = self.on_buy
        D.sender = self.bot.send
        self.bot.start()

    def _bot_status(self, state, text):
        self._bot_link = text if state in ("invite", "rights") else None
        self._bot_works = state in ("ok", "rights")
        self._discord_steps()
        if self._bot_link:
            text = ("The bot isn't in your server yet: press Invite bot, then wait a few seconds." if state == "invite" else
                    "Connected, but it may not write in your channel, so \"Ping if close\" has no Buy button. Press Invite "
                    "bot once more and allow it, then wait a few seconds.")
            self.invite_btn.pack(side="right")
        else:
            self.invite_btn.pack_forget()
        self.bot_lbl.configure(text=text or "Off. Copy your bot token, then press Paste.",
                               text_color={"ok": GOOD, "bad": BAD, "invite": GOLD, "rights": GOLD}.get(state, MUTED))

    def stop(self):
        if self.sniper:
            self.sniper.stop_reason = "Stop button"
            self.sniper.stopped = True
            self.write("Stopping after the current step…")

    def write(self, msg):
        self.q.put(msg)

    def pump(self):
        try:
            while True:
                line = self.q.get_nowait()
                self.log.configure(state="normal")
                self.log.insert("end", line + "\n")
                self.log.see("end")
                self.log.configure(state="disabled")
        except queue.Empty:
            pass
        sn = self.sniper
        if sn is not None:
            ev = getattr(sn, "events", None)
            while ev:
                try:
                    kind, when, text = ev.popleft()
                except IndexError:
                    break
                self.add_event(kind, text, when)
            if self._running:
                self.pump_stats()
        if time.time() - self._cheap_at > 2:                 # new prices (or an old one is out of the 24 hours)
            self._cheap_at = time.time()
            if self.prices.changed() or int(self._cheap_at) % 60 < 2:
                self.refresh_cheapest()
        self.root.after(250, self.pump)

    def pump_stats(self):
        """The numbers of the run under the status."""
        sn = self.sniper
        st = getattr(sn, "stats", None) if sn else None
        if st:
            if self._tuck and self._running and st["searches"]:
                import hidden as H
                self._tuck = False
                self.room_lbl.configure(text=self.ROOM_TEXT)
                H.minimize()
            import ps99lib as L
            secs = int((st.get("ended") or time.time()) - st["started"])
            text = (f"{st['searches']:,} search{'es' * (st['searches'] != 1)}, {st['bought']} bought\n"
                    f"{L.fmt_price(st['spent']) if st['spent'] else '0'} spent in {secs // 3600}h {secs // 60 % 60:02d}m")
            self.nav["Activity"].count(st["bought"])
        else:
            on = sum(bool(r.enabled.get()) for r in self.rows)
            text = f"{on} pet{'s' * (on != 1)} to search for" if self.rows else "Add a pet to begin"
        if text != self.__dict__.get("_stats_text"):             # (redrawn only when it changed)
            self._stats_text = text
            self.stats_lbl.configure(text=text)


# ---- the test itself (no GUI code, so it can be tested on its own) -----------------------
def recognizer_test(img, pet: str, library: list[str]):
    """Returns (works, explanation, annotated screenshot)."""
    import cv2
    import recognizer as RZ
    import ps99lib as L
    shot = img.copy()
    if norm(pet) not in {norm(n) for n in library}:
        return False, (f"{pet} has no icon in the library, so the recognizer can't know it.\n\n"
                       "Add its icon (Settings → Add icon), then test again."), shot
    # booth tiles are found from their price tags (a booth tile's crown is hidden by the booth sign,
    # so the recognizer's own tile search can miss them); anything else falls back to a whole-screen read
    scr = L.Screen.__new__(L.Screen)
    scr.scale, scr.speed, scr._tpl_cache = 1.0, 1.0, {}
    diamonds = scr.find_auto(os.path.join(L.TPL_DIR, "price_diamond.png"), img, 0.85, max_hits=120, speed=1.0)
    if L.find_tooltip(img) is not None:
        return False, ("A hover panel is open on this screen and covers the tiles.\n\n"
                       "Move the mouse off the pets (e.g. onto the booth's title) and test again."), shot
    # Only real pet tiles are read - a booth's tiles (found from their price tags) or the terminal's
    # Favourites tiles (found from their crowns). Nothing else on screen (HUD, buttons, the world) is looked at.
    rec = RZ.Recognizer()
    found, prices, where = [], [], ""
    tier = "Titanic" if norm(pet).startswith("titanic ") else "Gargantuan"
    try:
        # the terminal open on Favourites: only its tiles (a Top Sales board or booth in the world behind it
        # also shows pet tiles with prices - never read those then)
        scr2 = L.Screen.__new__(L.Screen)
        scr2.scale, scr2.speed, scr2._tpl_cache = 1.0, 0.5, {}
        star = scr2.find_auto(os.path.join(L.TPL_DIR, "terminal_open.png"), img, 0.8)
        if star:
            m = star[0]                         # only tiles inside the open terminal's grid
            tiles = [t for t in L.find_favourites_tiers(scr2, img)
                     if m.x + 2 * m.w < t[0] and t[0] + t[2] < m.x + 15 * m.w and m.y - 0.5 * m.h < t[1] < m.y + 9 * m.h]
            for x, y, sz, t in tiles:
                r = rec.identify(img, (x, y, sz), t)
                r.setdefault("box", {"x": int(x), "y": int(y), "size": int(sz)})
                found.append(r if r.get("name") else {**r, "name": None, "status": r.get("status") or "unreadable"})
                prices.append(None)
            where = "Favourites" if found else ""
        else:
            for d in diamonds:
                price = L.FONT.read(scr.crop_points(img, L.grid_price_region(d)))[0]
                if not price:                   # a diamond with no price under it isn't a booth tile (e.g. the HUD)
                    continue
                r = rec.identify(img, L.booth_tile_box(d), tier)
                if r.get("name"):
                    found.append(r)
                    prices.append(price)
            where = "booth" if found else ""
    finally:
        rec.close()
    if not found:
        return False, ("No pet tiles found on this screen - nothing was read.\n\n"
                       "Open a booth (mouse off the pets), or the Trading Terminal on the ⭐ Favourites tab, "
                       "and test again."), shot
    garg = [f for f in found if f["name"]]
    mine = [f for f in garg if norm(f["name"]) == norm(pet)]
    sure = [f for f in mine if f["status"] == "ok"]

    def price_for(b):
        for f, p in zip(found, prices):
            if f["box"] is b:
                return p
        return None

    for f in found:
        b = f["box"]
        hit = f in mine
        col = (128, 222, 74) if hit and f["status"] == "ok" else (66, 197, 245) if hit else (150, 140, 160)
        t = max(3, img.shape[1] // 250)
        cv2.rectangle(shot, (b["x"], b["y"]), (b["x"] + b["size"], b["y"] + b["size"]), col, t * 3 if hit else t)
    lines = []
    if sure:
        f = sure[0]
        var = f["variant"] + (" shiny" if f["shiny"] else "")
        p = price_for(f["box"])
        lines.append(f"Found {f['name']} — confident (score {f['score']}).")
        lines.append(f"Variant it reads: {var}." + ("  (The hover panel decides the variant.)" if var != "normal" else ""))
        if p:
            lines.append(f"Asking price under it: {p}.")
        if len(sure) > 1:
            lines.append(f"{len(sure)} copies found.")
    elif mine:
        f = mine[0]
        lines.append(f"Found something that might be {pet}, but the recognizer is unsure "
                     f"({f['status']}, score {f['score']}). With the second check on, it would NOT buy.")
    else:
        lines.append(f"{pet} was not found on this screen.")
        lines.append("Make sure the booth is open, the pet is visible and the mouse isn't over a tile.")
    if garg:
        lines.append("\nEverything it read:")
        for f in garg[:12]:
            lines.append(f"• {f['name'].replace('Gargantuan ', '').replace('Titanic ', 'Titanic ')} · {f['variant']}{' shiny' if f['shiny'] else ''} · {f['status']}")
    others = len([f for f in found if not f["name"]])
    if others:
        lines.append(f"(+{others} tile{'s' if others != 1 else ''} it couldn't read)")
    lines.append(f"\n(Read only the {len(found)} {where} tile{'s' if len(found) != 1 else ''} - nothing else on screen.)")
    return bool(sure), "\n".join(lines), shot


def main():
    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    app = App(root)
    if P.IS_MAC:
        root.after(1500, app.mac_permissions)          # first run: ask for Accessibility / Screen Recording
    if "--go" in sys.argv:
        import hidden
        if hidden.in_room():
            root.after(2500, app.room_go)
    root.mainloop()


if __name__ == "__main__":
    main()
