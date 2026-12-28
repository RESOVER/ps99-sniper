#!/usr/bin/env python3
"""PS99 Gargantuan Sniper - control menu (dark theme, matches the PS99 Trade Calculator)."""
from __future__ import annotations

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
from tkinter import filedialog, messagebox, simpledialog

import customtkinter as ctk
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P
from discord_hook import FOUND_ROLE

BASE = P.APP_DIR
CFG = P.CFG_PATH
NEW_ICONS = P.NEW_ICONS
UI_STATE = os.path.join(P.LOG_DIR, "ui_state.json")
WIN = P.IS_WIN


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    if WIN:
        os.startfile(path)
    else:
        subprocess.Popen(["open", path])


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
VARIANTS = ["Normal", "Golden", "Rainbow", "Shiny"]
# function keys only: the macro itself types pet names and presses E, so a letter key would stop it
STOP_KEYS = [f"F{i}" for i in range(1, 13)]

# ---- palette (PS99 Trade Calculator) ------------------------------------------------
BG = "#14131d"         # window
CARD = "#1c1b29"       # outer cards
INNER = "#24233a"      # inner fields / rows
BORDER = "#2f2e46"
TEXT = "#f1f0f7"
MUTED = "#9b99b3"
ACCENT = "#8b7cf6"     # purple button
ACCENT_HOVER = "#7a69f0"
GOLD = "#f5c542"
GOOD = "#4ade80"
BAD = "#f87171"
FAMILY = "Segoe UI" if sys.platform == "win32" else None      # macOS: the system font (San Francisco)


def F(size=14, weight="normal"):
    return ctk.CTkFont(family=FAMILY, size=size, weight=weight) if FAMILY else ctk.CTkFont(size=size, weight=weight)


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
    return " ".join(str(s).lower().split())


# ---- small styled widgets --------------------------------------------------------------
def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=BORDER, **kw)


def primary(parent, text, cmd, **kw):
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#14131d",
                         corner_radius=12, height=40, font=F(15, "bold"), **kw)


def secondary(parent, text, cmd, **kw):
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color="transparent", hover_color=INNER, border_width=1,
                         border_color=BORDER, text_color=TEXT, corner_radius=12, height=38, font=F(14), **kw)


def entry(parent, var, width, **kw):
    return ctk.CTkEntry(parent, textvariable=var, width=width, fg_color=INNER, border_color=BORDER, text_color=TEXT,
                        corner_radius=10, height=34, font=F(14), **kw)


def label(parent, text, size=14, color=TEXT, weight="normal", **kw):
    return ctk.CTkLabel(parent, text=text, text_color=color, font=F(size, weight), **kw)


VARIANT_CHIP = {"Normal": (BORDER, TEXT), "Golden": (GOLD, "#14131d"), "Rainbow": ("#f472b6", "#14131d"),
                "Shiny": ("#7dd3fc", "#14131d")}
ICON_PX = 132
CARD_COLS = 4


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


def name_autofill(app, combo, var, e):
    """Complete the name from the known Gargantuans/Titanics while typing (switchable)."""
    entry, names = combo._entry, app.names
    if e.keysym in ("Return", "KP_Enter", "Tab"):
        entry.select_clear()
        entry.icursor("end")
        return
    typed = entry.get()
    try:
        if entry.selection_present():
            typed = typed[:entry.index("sel.first")]
    except Exception:
        pass
    q = norm(typed)
    if len(q) < 2:
        combo.configure(values=names)
        return
    starts = [n for n in names if norm(n).startswith(q) or norm(n).startswith("gargantuan " + q)
              or norm(n).startswith("titanic " + q)]
    contains = [n for n in names if q in norm(n)]
    combo.configure(values=(starts or contains or names)[:40])
    if not app.autofill.get() or e.keysym in ("BackSpace", "Delete", "Left", "Right", "Up", "Down",
                                              "Shift_L", "Shift_R", "Escape"):
        return
    if not starts:
        return
    best = starts[0]
    keep = len(typed) if norm(best).startswith(q) else len(best.split(" ")[0]) + 1 + len(typed.lstrip())
    if keep >= len(best):
        return
    var.set(best)
    entry.select_range(keep, "end")
    entry.icursor(keep)


def _placeholder(name: str) -> bool:
    """A row Fill made for a tile it couldn't name: just the tier ("Titanic", "Gargantuan") or nothing."""
    return name.strip().lower() in ("", "titanic", "gargantuan", "huge")


class PetRow:
    """One pet, shown as a card: icon + Fav #, name, variant, max price, On / Ping. Click it to edit."""

    def __init__(self, app, parent, data: dict):
        self.app = app
        self.fav = ctk.StringVar(value=str(data.get("tile", 1)))
        self.name = ctk.StringVar(value=data.get("name", "Gargantuan "))
        v = str(data.get("variant", "normal")).lower()
        if data.get("shiny") is True and v == "normal":
            v = "shiny"
        self.variant = ctk.StringVar(value=v.capitalize() if v.capitalize() in VARIANTS else "Normal")
        self.price = ctk.StringVar(value=str(data.get("max_price", "")))
        self.enabled = ctk.BooleanVar(value=data.get("enabled", True) is not False)
        self.ping = ctk.BooleanVar(value=data.get("ping", True) is not False)      # on unless switched off

        self.recognizer = ctk.BooleanVar(value=data.get("recognizer") is True)     # second check, off unless switched on
        self.ping_found = ctk.BooleanVar(value=data.get("ping_found") is True)     # off unless switched on

        self.frame = ctk.CTkFrame(parent, fg_color=INNER, corner_radius=14, border_width=1, border_color=INNER)
        self.pic = ctk.CTkLabel(self.frame, text="", width=ICON_PX, height=ICON_PX, fg_color=BORDER, corner_radius=10)
        self.pic.pack(padx=12, pady=(12, 0))
        self.badge = ctk.CTkLabel(self.frame, text="", fg_color=BG, text_color=TEXT, corner_radius=8,
                                  font=F(12, "bold"), height=22)
        self.badge.place(relx=1.0, x=-18, y=18, anchor="ne")
        self.title = label(self.frame, "", 14, TEXT, "bold", anchor="w", justify="left", wraplength=190, height=40)
        self.title.pack(fill="x", padx=12, pady=(8, 2))
        mid = ctk.CTkFrame(self.frame, fg_color="transparent")
        mid.pack(fill="x", padx=12)
        self.chip = ctk.CTkLabel(mid, text="", corner_radius=8, font=F(12, "bold"), height=22)
        self.chip.pack(side="left")
        self.price_box = ctk.CTkEntry(mid, textvariable=self.price, width=74, height=28, fg_color=CARD,
                                      border_color=BORDER, text_color=TEXT, corner_radius=8, font=F(13),
                                      justify="center")
        self.price_box.pack(side="right")
        label(mid, "max", 12, MUTED).pack(side="right", padx=(0, 6))
        self.warn = label(self.frame, "", 12, BAD, anchor="w")
        self.warn.pack(fill="x", padx=12)
        btns = ctk.CTkFrame(self.frame, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(2, 12))

        def toggle(var):
            var.set(not var.get())
            self.refresh_on()
        self.on_btn = ctk.CTkButton(btns, text="", width=56, height=28, corner_radius=8, font=F(12, "bold"),
                                    command=lambda: toggle(self.enabled))
        self.on_btn.pack(side="left")
        self.ping_btn = ctk.CTkButton(btns, text="", width=80, height=28, corner_radius=8, font=F(12, "bold"),
                                      command=lambda: toggle(self.ping))
        self.ping_btn.pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Edit", width=52, height=28, corner_radius=8, font=F(12), fg_color="transparent",
                      hover_color=BORDER, text_color=MUTED, command=self.edit).pack(side="right")

        # click anywhere on the card (not on its buttons / price box) to edit it
        for w in (self.frame, self.pic, self.badge, self.title, self.chip, mid, btns):
            w.bind("<Button-1>", lambda e: self.edit(), add="+")
            w.bind("<Enter>", lambda e: self.frame.configure(border_color=ACCENT), add="+")
            w.bind("<Leave>", lambda e: self.frame.configure(border_color=INNER), add="+")
        for var in (self.name, self.variant, self.fav):
            var.trace_add("write", lambda *a: self.refresh_icon())
        self.price.trace_add("write", lambda *a: self.refresh_price())
        self.refresh_icon()
        self.refresh_on()

    # ---- display ----------------------------------------------------------------------
    def refresh_on(self):
        """A switched-off pet stays (dimmed) but isn't searched."""
        on, ping = self.enabled.get(), self.ping.get()
        self.on_btn.configure(text="On" if on else "Off", fg_color=ACCENT if on else BORDER,
                              hover_color=ACCENT_HOVER if on else CARD, text_color="#14131d" if on else TEXT)
        self.ping_btn.configure(text="Ping on" if ping else "Ping off", fg_color=ACCENT if ping else BORDER,
                                hover_color=ACCENT_HOVER if ping else CARD, text_color="#14131d" if ping else TEXT)
        self.frame.configure(fg_color=INNER if on else CARD)
        self.title.configure(text_color=TEXT if on else MUTED)
        self.refresh_icon()

    def refresh_price(self):
        empty = not self.price.get().strip()
        bad = not empty and not _price_ok(self.price.get())
        self.price_box.configure(border_color=BAD if (empty or bad) else BORDER)
        self.warn.configure(text="type a max price" if empty else "price like 25m, 1.5b" if bad else "")

    def refresh_icon(self):
        from PIL import Image, ImageEnhance
        name = " ".join(self.name.get().split())
        var = self.variant.get()
        self.title.configure(text=name or "(no name)")
        self.badge.configure(text=f" Fav #{self.fav.get().strip() or '?'}{' 🔔' if self.ping_found.get() else ''} ")
        bg, fg = VARIANT_CHIP.get(var, VARIANT_CHIP["Normal"])
        self.chip.configure(text=f"  {var}  ", fg_color=bg, text_color=fg)
        imgs = self.app.icons.get(norm(name))
        if imgs:
            im = imgs.get("g" if var == "Golden" else "n") or imgs.get("n")
            im = im.resize((ICON_PX, ICON_PX), Image.LANCZOS)
            if not self.enabled.get():
                im = ImageEnhance.Brightness(ImageEnhance.Color(im).enhance(0.2)).enhance(0.6)
            self._img = ctk.CTkImage(light_image=im, dark_image=im, size=(ICON_PX, ICON_PX))
            self.pic.configure(image=self._img, text="")
        else:
            self._img = None
            self.pic.configure(image=None, text="no icon\nyet", text_color=BAD, font=F(13, "bold"))
        self.refresh_price()

    # ---- editing ----------------------------------------------------------------------
    def edit(self):
        app = self.app
        win = app.popup("Edit pet", 560, 480)
        win.transient(app.root)
        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=16)
        name = ctk.StringVar(value=self.name.get())
        fav = ctk.StringVar(value=self.fav.get())
        variant = ctk.StringVar(value=self.variant.get())
        price = ctk.StringVar(value=self.price.get())

        def row(text):
            r = ctk.CTkFrame(body, fg_color="transparent")
            r.pack(fill="x", pady=5)
            label(r, text, 14, MUTED, width=110, anchor="w").pack(side="left")
            return r
        combo = ctk.CTkComboBox(row("Pet name"), variable=name, values=app.names, width=390, height=36,
                                fg_color=INNER, border_color=BORDER, button_color=BORDER, button_hover_color=ACCENT,
                                dropdown_fg_color=CARD, dropdown_hover_color=INNER, text_color=TEXT,
                                corner_radius=10, font=F(14), dropdown_font=F(13))
        combo.pack(side="left")
        combo._entry.bind("<KeyRelease>", lambda e: name_autofill(app, combo, name, e), add="+")
        ctk.CTkOptionMenu(row("Variant"), variable=variant, values=VARIANTS, width=140, height=34, fg_color=INNER,
                          button_color=BORDER, button_hover_color=ACCENT, dropdown_fg_color=CARD,
                          dropdown_hover_color=INNER, text_color=TEXT, corner_radius=10, font=F(14)).pack(side="left")
        r = row("Max price")
        entry(r, price, 120, placeholder_text="25b").pack(side="left")
        label(r, "  like 25m, 1.5b, 750k", 13, MUTED).pack(side="left")
        r = row("Fav #")
        entry(r, fav, 70, justify="center").pack(side="left")
        label(r, "  its place in the terminal's ⭐ Favourites", 13, MUTED).pack(side="left")
        r = row("Ping if found")
        found = ctk.BooleanVar(value=self.ping_found.get())
        ctk.CTkSwitch(r, text="", variable=found, width=46, progress_color=ACCENT, fg_color=BORDER).pack(side="left")
        label(r, "  Discord ping when it's listed, even above your max price", 13, MUTED).pack(side="left")
        r = row("Recognizer")
        check = ctk.BooleanVar(value=self.recognizer.get())
        ctk.CTkSwitch(r, text="", variable=check, width=46, progress_color=ACCENT, fg_color=BORDER).pack(side="left")
        label(r, "  second check: the picture must match too before buying", 13, MUTED).pack(side="left")
        msg = label(body, "", 13, BAD, anchor="w")
        msg.pack(fill="x", pady=(4, 0))
        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", side="bottom")

        def done():
            nm = " ".join(name.get().split())
            if not nm.lower().startswith(("gargantuan ", "titanic ")) or len(nm.split()) < 2:
                msg.configure(text="Use the full name, e.g. 'Gargantuan Black Balloon Cat' or 'Titanic Bead Jelly Shark'.")
                return
            if not fav.get().strip().isdigit() or int(fav.get()) < 1:
                msg.configure(text="Fav # must be a number: 1 for the first Favourites tile, 2 for the next …")
                return
            if price.get().strip() and not _price_ok(price.get()):
                msg.configure(text="Max price like 25m, 1.5b or 750k (or leave it empty for now).")
                return
            self.name.set(nm)
            self.variant.set(variant.get())
            self.price.set(price.get().strip())
            self.recognizer.set(check.get())
            self.ping_found.set(found.get())            # (before the Fav #: that redraws the card's corner label)
            self.fav.set(fav.get().strip())
            app.relayout()
            app.update_status()
            app.save(quiet=True)
            win.destroy()

        def delete():
            if messagebox.askyesno("Remove pet", f"Remove {self.name.get().strip()} ({variant.get()}) from the list?",
                                   parent=win):
                win.destroy()
                app.remove_row(self)
                app.save(quiet=True)
        primary(bar, "Done", done, width=110).pack(side="right")
        secondary(bar, "Cancel", win.destroy, width=90).pack(side="right", padx=8)
        ctk.CTkButton(bar, text="Remove pet", command=delete, fg_color="transparent", hover_color=INNER,
                      border_width=1, border_color=BAD, text_color=BAD, corner_radius=12, height=38,
                      font=F(14), width=120).pack(side="left")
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
                "ping_found": bool(self.ping_found.get()), "recognizer": bool(self.recognizer.get())}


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
        w, h = int(min(1040, sw * 0.95)), int(min(900, sh * 0.86))
        root.geometry(f"{w}x{h}")
        root.minsize(min(980, w), min(760, h))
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

        # header: title, tabs, version
        import updater as U
        self._running = False
        self._update = None                      # (version, installer path) once downloaded
        self._checking = False
        self._events_shown = []
        head = ctk.CTkFrame(root, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(18, 10))
        label(head, "PS99 Sniper", 24, TEXT, "bold").pack(side="left")
        if U.enabled():
            # old update installers left in %TEMP% are deleted a little after start (the one that just
            # installed this version may still be finishing)
            root.after(20000, lambda: threading.Thread(target=U.cleanup, daemon=True).start())
        if U.enabled():
            self.upd_btn = ctk.CTkButton(head, text="check for updates", command=lambda: self.check_updates(manual=True),
                                         fg_color="transparent", hover_color=INNER, text_color="#c9c2ff", width=10,
                                         height=26, corner_radius=8, font=F(12))
            self.upd_btn.pack(side="right")
        self.ver_label = label(head, f"v{U.VERSION}" if U.enabled() else "", 12, MUTED)
        self.ver_label.pack(side="right", padx=(12, 0))
        self.tab_btn = ctk.CTkSegmentedButton(head, values=["Sniper", "Settings", "Test Recognizer"],
                                              command=self.show_tab, selected_color=ACCENT,
                                              selected_hover_color=ACCENT_HOVER, unselected_color=CARD,
                                              unselected_hover_color=INNER, fg_color=CARD, text_color=TEXT,
                                              font=F(14, "bold"), height=34)
        self.tab_btn.pack(side="right", padx=8)
        self.pages = {}
        holder = ctk.CTkFrame(root, fg_color=BG)
        holder.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        for name in ("Sniper", "Settings", "Test Recognizer"):
            self.pages[name] = ctk.CTkFrame(holder, fg_color=BG)
        self.build_sniper(self.pages["Sniper"], st)
        self.build_settings(self.pages["Settings"], st)
        self.build_test(self.pages["Test Recognizer"])
        self.tab_btn.set("Sniper")
        self.show_tab("Sniper")
        self.refresh_library()
        self.root.after(200, self.bind_scrolling)
        if P.IS_WIN:
            root.bind_class("Entry", "<<Paste>>", self._paste)
        root.after(100, self.pump)
        root.after(1500, self.auto_fetch_icons)
        root.after(2000, self.refresh_bot)
        if U.enabled() and st.get("auto_update", True):
            root.after(4000, self.check_updates)

    def show_tab(self, name):
        for n, f in self.pages.items():
            if n == name:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()

    # ================================================================== Sniper tab
    def build_sniper(self, tab, st):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG, scrollbar_button_color=BORDER)
        body.pack(fill="both", expand=True)
        self.body = body

        # status bar: start/stop, what it's doing, dry run, live numbers
        self.bar = ctk.CTkFrame(body, fg_color=CARD, corner_radius=16, border_width=2, border_color=BORDER)
        self.bar.pack(fill="x", pady=(2, 8))
        row1 = ctk.CTkFrame(self.bar, fg_color="transparent")
        row1.pack(fill="x", padx=14, pady=(12, 8))
        self.run_btn = ctk.CTkButton(row1, text="▶  Start", command=self.start_or_stop, width=130, height=40,
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#14131d",
                                     corner_radius=12, font=F(15, "bold"))
        self.run_btn.pack(side="left")
        self.pause_btn = secondary(row1, "Pause", lambda: self.set_paused(not self.is_paused()), width=90)
        col = ctk.CTkFrame(row1, fg_color="transparent")
        col.pack(side="left", padx=14)
        self.status_lbl = label(col, "Idle", 15, TEXT, "bold", anchor="w")
        self.status_lbl.pack(fill="x")
        self.stop_hint = label(col, "", 12, MUTED, anchor="w")
        self.stop_hint.pack(fill="x")
        self.dry = ctk.BooleanVar(value=bool(st.get("dry_run", True)))
        ctk.CTkSwitch(row1, text="", variable=self.dry, progress_color=ACCENT, button_color=TEXT, fg_color=BORDER,
                      width=46, command=self.update_status).pack(side="right")
        label(row1, "Dry run", 14, TEXT).pack(side="right", padx=8)
        import hidden as H
        if H.available():
            secondary(row1, "Run minimized…", self.run_minimized, width=140).pack(side="right", padx=(0, 14))
        stats = ctk.CTkFrame(self.bar, fg_color="transparent")
        stats.pack(fill="x", padx=14, pady=(0, 12))
        self.stat_lbls = {}
        for i, (key, title) in enumerate([("searches", "Searches"), ("seen", "Listings seen"), ("bought", "Bought"),
                                          ("spent", "Spent"), ("uptime", "Running for")]):
            tile = ctk.CTkFrame(stats, fg_color=INNER, corner_radius=10)
            tile.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            stats.grid_columnconfigure(i, weight=1, uniform="stat")
            label(tile, title, 11, MUTED, anchor="w").pack(fill="x", padx=12, pady=(8, 0))
            self.stat_lbls[key] = label(tile, "0" if key != "uptime" else "—", 18,
                                        GOOD if key == "bought" else TEXT, "bold", anchor="w")
            self.stat_lbls[key].pack(fill="x", padx=12, pady=(0, 8))

        if H.in_room():
            room = ctk.CTkFrame(body, fg_color=INNER, corner_radius=12, border_width=1, border_color=ACCENT)
            room.pack(fill="x", pady=(0, 8))
            label(room, "This is the hidden desktop. Open the game, maximize it and go to the Trading Plaza, then press Start. "
                        "After that, minimize the hidden desktop's window: the macro keeps going.", 13, TEXT, anchor="w",
                  justify="left", wraplength=640).pack(side="left", fill="x", expand=True, padx=14, pady=10)
            primary(room, "Open Pet Simulator 99", self.open_game, width=190).pack(side="right", padx=12, pady=10)

        # one-time tip (replaces the big Favourites explainer)
        self.tip = ctk.CTkFrame(body, fg_color=INNER, corner_radius=12)
        if not _ui_state().get("tip_dismissed"):
            self.tip.pack(fill="x", pady=(0, 8))
        label(self.tip, "Tip: only favourite the pets you're sniping. Their order doesn't matter - the macro finds each "
                        "one by its picture when it starts.", 13, "#c9c2ff", anchor="w", justify="left",
              wraplength=860).pack(side="left", fill="x", expand=True, padx=14, pady=10)
        ctk.CTkButton(self.tip, text="✕", width=30, height=28, fg_color="transparent", hover_color=BORDER,
                      text_color=MUTED, command=self.dismiss_tip).pack(side="right", padx=8)

        # pets
        pets = card(body)
        pets.pack(fill="x", pady=(0, 8))
        top = ctk.CTkFrame(pets, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 4))
        label(top, "Pets", 17, TEXT, "bold").pack(side="left")
        label(top, "  Gargantuans & Titanics", 13, MUTED).pack(side="left")
        primary(top, "+  Add pet", self.add_row, width=120).pack(side="right")
        secondary(top, "Save", self.save, width=80).pack(side="right", padx=8)
        secondary(top, "Check Favourites", self.check_favourites).pack(side="right")
        self.icons = pet_icons()
        self.table = ctk.CTkFrame(pets, fg_color="transparent")
        self.table.pack(fill="x", padx=14, pady=(2, 4))
        for c in range(CARD_COLS):
            self.table.grid_columnconfigure(c, weight=1, uniform="pet")
        self.no_pets = ctk.CTkFrame(self.table, fg_color="transparent")      # first setup
        label(self.no_pets, "Set up in 3 steps", 16, TEXT, "bold", anchor="w").pack(fill="x")
        label(self.no_pets, "1.  In Pet Simulator 99, star the pets you want in the Trading Terminal.\n"
                            "2.  Press the button: the app opens your ⭐ Favourites in Roblox and adds every pet.\n"
                            "3.  Type a max price on each card, then press Start (Dry run first is a good idea).",
              14, MUTED, anchor="w", justify="left").pack(fill="x", pady=(4, 10))
        primary(self.no_pets, "Set up from my Favourites", self.check_favourites, width=240).pack(anchor="w")
        for p in sorted(self.cfg.get("pets") or [], key=lambda p: int(p.get("tile", 99) or 99)):
            self.rows.append(PetRow(self, self.table, {"recognizer": st.get("use_recognizer") is True, **p}))   # (older setting)
        self.relayout()
        label(pets, "Click a card to change it.   On / Off: skip a pet without deleting it.   Ping: Discord ping "
                    "when it's bought.", 12, MUTED, anchor="w").pack(fill="x", padx=20, pady=(0, 12))

        # activity: the important things, newest first; the full log behind a link
        act = card(body)
        act.pack(fill="both", expand=True, pady=(0, 4))
        top = ctk.CTkFrame(act, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 4))
        label(top, "Activity", 17, TEXT, "bold").pack(side="left")
        self.log_btn = ctk.CTkButton(top, text="Show full log", command=self.toggle_log, fg_color="transparent",
                                     hover_color=INNER, text_color="#c9c2ff", width=10, height=26, corner_radius=8,
                                     font=F(13, "bold"))
        self.log_btn.pack(side="right")
        self.feed = ctk.CTkFrame(act, fg_color="transparent")
        self.feed.pack(fill="x", padx=16, pady=(0, 8))
        self.feed_empty = label(self.feed, "Nothing yet - press Start.", 13, MUTED, anchor="w")
        self.feed_empty.pack(fill="x", pady=6)
        self.log = ctk.CTkTextbox(act, height=240, fg_color=INNER, text_color=TEXT, corner_radius=12,
                                  font=ctk.CTkFont(family="Consolas" if WIN else "Menlo" if P.IS_MAC else "DejaVu Sans Mono", size=12))
        self.log.configure(state="disabled")
        self._log_shown = False
        self.relayout()

    def dismiss_tip(self):
        self.tip.pack_forget()
        _ui_state_set(tip_dismissed=True)

    def toggle_log(self):
        self._log_shown = not self._log_shown
        if self._log_shown:
            self.log.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        else:
            self.log.pack_forget()
        self.log_btn.configure(text="Hide full log" if self._log_shown else "Show full log")

    EVENT_COLORS = {"buy": GOOD, "would": GOLD, "seen": "#8b7cf6", "warn": GOLD, "bad": BAD, "info": MUTED}

    def add_event(self, kind, text, when=None):
        """One line in the Activity feed (newest on top, last 12 kept)."""
        import datetime as _dt
        when = when or _dt.datetime.now().strftime("%H:%M:%S")
        if self.feed_empty.winfo_ismapped():
            self.feed_empty.pack_forget()
        row = ctk.CTkFrame(self.feed, fg_color="transparent")
        label(row, when, 12, "#6f6d88", width=70, anchor="w").pack(side="left")
        dot = ctk.CTkFrame(row, width=10, height=10, corner_radius=5, fg_color=self.EVENT_COLORS.get(kind, MUTED))
        dot.pack(side="left", padx=(0, 10))
        label(row, text, 14, TEXT if kind in ("buy", "would", "seen") else MUTED, anchor="w", justify="left",
              wraplength=760).pack(side="left", fill="x", expand=True)
        kids = [w for w in self.feed.pack_slaves() if w is not self.feed_empty]      # in on-screen order
        if kids:
            row.pack(fill="x", pady=3, before=kids[0])
        else:
            row.pack(fill="x", pady=3)
        for old in kids[11:]:
            old.destroy()

    def bind_scrolling(self):
        bodies = [self.body, self.settings_body]
        for b in bodies:
            b._parent_canvas.configure(yscrollincrement=1)          # scroll in pixels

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
        win.configure(fg_color=BG)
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
            return "shiny" if r.get("shiny") and r.get("variant") == "normal" else r.get("variant")

        # golden look-alikes share one picture (e.g. the cats): if the tile could be a pet in your list, it's that one
        mine = {(norm(d["name"]), d["variant"]): d["name"] for d in (r.to_dict() for r in self.rows)}
        for r in seen:
            if r and var_of(r) == "golden" and (norm(r["name"]), "golden") not in mine:
                r["name"] = next((mine[norm(n), "golden"] for n in r.get("rivals") or [] if (norm(n), "golden") in mine), r["name"])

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
            primary(win, f"Use these Fav #s ({len(changes)} change{'s' if len(changes) != 1 else ''})", apply,
                    width=260).pack(anchor="w", padx=20, pady=(10, 0))
        elif proposals and len(proposals) == len(self.rows):
            label(win, "Every pet's Fav # is already right.", 14, GOOD, anchor="w").pack(fill="x", padx=20, pady=(8, 0))
        if any(seen):
            n_new = sum(1 for k, r in enumerate(seen, 1)
                        if not (r and any((norm(x.to_dict()["name"]), x.to_dict()["variant"]) == (norm(r["name"]), var_of(r))
                                          for x in self.rows)))
            (secondary if changes else primary)(win, f"Fill the pet list from these {len(tiles)} tiles, in order", lambda: self._fill_from_favourites(
                win, tiles, seen, var_of), width=360).pack(anchor="w", padx=20, pady=(10, 0))
            label(win, "Puts every tile in the list as Fav #1, #2, … with Ping on. Max price is left empty for you to "
                       "fill in (pets already in your list keep theirs)." + (f"  {n_new} new." if n_new else ""),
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
        lbl = ctk.CTkLabel(parent, image=img, text="", fg_color=CARD, corner_radius=12)
        lbl.image = img
        lbl.pack(padx=20, pady=14)

    # ================================================================== Settings tab
    def _switch_row(self, parent, var, title, desc, command=None):
        row = ctk.CTkFrame(parent, fg_color=INNER, corner_radius=12)
        row.pack(fill="x", padx=14, pady=4)
        sw = ctk.CTkSwitch(row, text="", variable=var, progress_color=ACCENT, button_color=TEXT, fg_color=BORDER,
                           width=46, command=command)
        sw.pack(side="left", padx=(14, 4), pady=12)
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True, pady=8)
        label(col, title, 15, TEXT, "bold", anchor="w").pack(fill="x")
        label(col, desc, 13, MUTED, anchor="w", justify="left", wraplength=760).pack(fill="x")
        return row

    def build_settings(self, tab, st):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG, scrollbar_button_color=BORDER)
        body.pack(fill="both", expand=True)
        self.settings_body = body

        # safety
        sec = card(body)
        sec.pack(fill="x", pady=(2, 8))
        label(sec, "Safety", 17, TEXT, "bold", anchor="w").pack(fill="x", padx=18, pady=(14, 4))
        self.total = ctk.StringVar(value=str(st.get("max_total_spend", 0)))
        row = ctk.CTkFrame(sec, fg_color=INNER, corner_radius=12)
        row.pack(fill="x", padx=14, pady=4)
        label(row, "Stop after spending", 15, TEXT).pack(side="left", padx=14, pady=12)
        label(row, "0 = no limit", 13, MUTED).pack(side="left")
        entry(row, self.total, 120, justify="right").pack(side="right", padx=14)
        row = ctk.CTkFrame(sec, fg_color=INNER, corner_radius=12)
        row.pack(fill="x", padx=14, pady=(4, 14))
        label(row, "Stop key", 15, TEXT).pack(side="left", padx=14, pady=12)
        label(row, "press it any time to stop (or slam the mouse into the top-left corner)", 13, MUTED).pack(side="left")
        self.stop_key = ctk.StringVar(value=str(st.get("stop_key", "f8")).upper())
        if self.stop_key.get() not in STOP_KEYS:
            self.stop_key.set("F8")
        ctk.CTkOptionMenu(row, variable=self.stop_key, values=STOP_KEYS, width=100, height=32, fg_color=CARD,
                          button_color=BORDER, button_hover_color=ACCENT, dropdown_fg_color=CARD,
                          dropdown_hover_color=INNER, text_color=TEXT, corner_radius=10, font=F(14),
                          command=lambda _v: self.update_status()).pack(side="right", padx=14)

        # discord
        dc = card(body)
        dc.pack(fill="x", pady=(0, 8))
        label(dc, "Discord", 17, TEXT, "bold", anchor="w").pack(fill="x", padx=18, pady=(14, 0))
        label(dc, "Paste a channel webhook link (Discord: channel settings → Integrations → Webhooks → New Webhook → "
                  "Copy Webhook URL). Buys, finds, disconnects and stops get posted there. Keep the link private: "
                  "anyone with it can post in that channel.", 13, MUTED, anchor="w", justify="left",
              wraplength=860).pack(fill="x", padx=18, pady=(2, 6))
        self.hook = ctk.StringVar(value=str(st.get("discord_webhook") or ""))
        self.full_log = ctk.BooleanVar(value=bool(st.get("discord_full_log", False)))
        self.ping_role = ctk.StringVar(value=str(st.get("discord_ping_role") or ""))
        self.found_role = ctk.StringVar(value=str(st.get("discord_found_role", FOUND_ROLE) or ""))
        self.ping_dry = ctk.BooleanVar(value=bool(st.get("discord_ping_dry_run", False)))
        hrow = ctk.CTkFrame(dc, fg_color=INNER, corner_radius=12)
        hrow.pack(fill="x", padx=14, pady=4)
        label(hrow, "Webhook link", 15, TEXT, "bold", width=120, anchor="w").pack(side="left", padx=(14, 6), pady=12)
        entry(hrow, self.hook, 520, placeholder_text="https://discord.com/api/webhooks/…").pack(
            side="left", padx=(6, 12), pady=10, fill="x", expand=True)
        prow = ctk.CTkFrame(dc, fg_color=INNER, corner_radius=12)
        prow.pack(fill="x", padx=14, pady=4)
        label(prow, "Role to ping", 15, TEXT, "bold", width=120, anchor="w").pack(side="left", padx=(14, 6), pady=12)
        entry(prow, self.ping_role, 230, placeholder_text="Role ID").pack(side="left", padx=6, pady=10)
        label(prow, "pinged on every purchase. Role ID: Discord Settings → Advanced → Developer Mode on, then "
                    "Server Settings → Roles → right-click the role → Copy Role ID.", 12, MUTED, anchor="w",
              justify="left", wraplength=440).pack(side="left", fill="x", expand=True, padx=8)
        frow = ctk.CTkFrame(dc, fg_color=INNER, corner_radius=12)
        frow.pack(fill="x", padx=14, pady=4)
        label(frow, "Found role", 15, TEXT, "bold", width=120, anchor="w").pack(side="left", padx=(14, 6), pady=12)
        entry(frow, self.found_role, 230, placeholder_text="Role ID").pack(side="left", padx=6, pady=10)
        label(frow, "pinged when a pet with \"Ping if found\" is listed, even above its max price (click a pet's card "
                    "to switch that on). Once per price, not on every visit.", 12, MUTED, anchor="w",
              justify="left", wraplength=440).pack(side="left", fill="x", expand=True, padx=8)
        self._switch_row(dc, self.ping_dry, "Ping for dry-run finds too",
                         "Also ping the role on \"WOULD HAVE BOUGHT\" in dry run - handy to check the ping works.")
        self._switch_row(dc, self.full_log, "Send the full log too",
                         "Every log line, grouped into one message every few seconds. Off = only the important events.")
        brow = ctk.CTkFrame(dc, fg_color="transparent")
        brow.pack(fill="x", padx=14, pady=(6, 14))
        self.d_status = label(brow, "", 14, MUTED, anchor="w")
        self.d_status.pack(side="left", fill="x", expand=True, padx=4)
        secondary(brow, "Send test", self.test_discord, width=120).pack(side="right")

        # discord bot: pause / start from Discord
        bc = card(body)
        bc.pack(fill="x", pady=(0, 8))
        label(bc, "Discord bot: /pause, /start and /status", 17, TEXT, "bold", anchor="w").pack(fill="x", padx=18, pady=(14, 0))
        label(bc, "Pause the running macro from Discord, let it go on, or see how it's doing with a picture of the game. It needs your own bot (free):\n"
                  "1.  discord.com/developers/applications → New Application → Bot → Reset Token → Copy.\n"
                  "2.  Press Paste here. Then press Invite bot and add it to your server.\n"
                  "Only members with Manage Server can use the commands. Keep the token private: whoever has it "
                  "controls the bot.", 13, MUTED, anchor="w", justify="left",
              wraplength=860).pack(fill="x", padx=18, pady=(2, 6))
        self.bot_token = ctk.StringVar(value=str(st.get("discord_bot_token") or ""))
        trow = ctk.CTkFrame(bc, fg_color=INNER, corner_radius=12)
        trow.pack(fill="x", padx=14, pady=4)
        label(trow, "Bot token", 15, TEXT, "bold", width=120, anchor="w").pack(side="left", padx=(14, 6), pady=12)
        entry(trow, self.bot_token, 420, placeholder_text="Paste the bot token", show="•").pack(
            side="left", padx=6, pady=10, fill="x", expand=True)
        secondary(trow, "Save", self.save, width=80).pack(side="right", padx=(0, 14))
        secondary(trow, "Paste", self.paste_token, width=80).pack(side="right", padx=(8, 6))
        srow = ctk.CTkFrame(bc, fg_color="transparent")
        srow.pack(fill="x", padx=14, pady=(2, 12))
        self.bot_lbl = label(srow, "Off. Copy your bot token, then press Paste.", 14, MUTED, anchor="w", justify="left",
                             wraplength=700)
        self.bot_lbl.pack(side="left", fill="x", expand=True, padx=4)
        self.invite_btn = primary(srow, "Invite bot", self.invite_bot, width=120)

        # pets & icons
        pc = card(body)
        pc.pack(fill="x", pady=(0, 8))
        label(pc, "Pets & icons", 17, TEXT, "bold", anchor="w").pack(fill="x", padx=18, pady=(14, 4))
        self.autofill = ctk.BooleanVar(value=bool(st.get("autofill_names", True)))
        self._switch_row(pc, self.autofill, "Autofill pet names",
                         "Completes names from the icon library while you type.")
        row = ctk.CTkFrame(pc, fg_color=INNER, corner_radius=12)
        row.pack(fill="x", padx=14, pady=(4, 14))
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True, padx=14, pady=8)
        self.lib_label = label(col, "", 15, TEXT, "bold", anchor="w")
        self.lib_label.pack(fill="x")
        label(col, "Icons for pets you add are downloaded from BIG Games automatically. For a pet BIG Games doesn't "
                   "have yet, add its icon yourself.", 13, MUTED, anchor="w", justify="left",
              wraplength=620).pack(fill="x")
        secondary(row, "Add icon from file…", self.add_icon).pack(side="right", padx=14)

        # updates
        import updater as U
        up = card(body)
        up.pack(fill="x", pady=(0, 8))
        label(up, "Updates", 17, TEXT, "bold", anchor="w").pack(fill="x", padx=18, pady=(14, 4))
        self.auto_update = ctk.BooleanVar(value=bool(st.get("auto_update", True)))
        self._switch_row(up, self.auto_update, "Install updates automatically",
                         "Checks for a new version when the app opens and every 30 minutes, and installs it while the "
                         "macro is stopped. Off: only when you press \"check for updates\" at the top."
                         + ("" if U.enabled() else "  (Only the installed app updates itself.)"))
        ctk.CTkFrame(up, height=10, fg_color="transparent").pack()

        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", pady=(4, 8))
        self.s_status = label(bar, "", 14, MUTED, anchor="w")
        self.s_status.pack(side="left", fill="x", expand=True, padx=6)
        primary(bar, "Save settings", lambda: (self.save(), self.s_status.configure(text="Saved.")),
                width=150).pack(side="right")

    # ================================================================== Test tab
    def build_test(self, tab):
        tab.configure(fg_color=BG)
        c = card(tab)
        c.pack(fill="both", expand=True, pady=4)
        label(c, "Does the recognizer see my pet?", 19, TEXT, "bold", anchor="w").pack(fill="x", padx=20, pady=(16, 2))
        label(c, "Open a booth that has the pet (mouse away from the tiles), then press Test. Or test a screenshot. "
                 "Works! means the recognizer second check would let this pet through.", 14, MUTED, anchor="w",
              justify="left", wraplength=900).pack(fill="x", padx=20, pady=(0, 12))

        row = ctk.CTkFrame(c, fg_color=INNER, corner_radius=12)
        row.pack(fill="x", padx=16, pady=4)
        label(row, "Pet", 14, MUTED).pack(side="left", padx=(14, 6), pady=12)
        self.t_name = ctk.StringVar(value=(self.cfg.get("pets") or [{}])[0].get("name", "Gargantuan "))
        self.t_combo = ctk.CTkComboBox(row, variable=self.t_name, values=self.names, width=360, height=34, fg_color=CARD,
                                       border_color=BORDER, button_color=BORDER, button_hover_color=ACCENT,
                                       dropdown_fg_color=CARD, dropdown_hover_color=INNER, text_color=TEXT,
                                       corner_radius=10, font=F(14), dropdown_font=F(13))
        self.t_combo.pack(side="left", padx=4)
        self.t_src = ctk.CTkSegmentedButton(row, values=["My screen (3 s)", "Screenshot file…"], selected_color=ACCENT,
                                            selected_hover_color=ACCENT_HOVER, unselected_color=CARD,
                                            unselected_hover_color=BORDER, fg_color=CARD, text_color=TEXT, font=F(13))
        self.t_src.set("My screen (3 s)")
        self.t_src.pack(side="left", padx=12)
        self.t_btn = primary(row, "Test Recognizer", self.run_test, width=170)
        self.t_btn.pack(side="right", padx=12, pady=8)

        res = ctk.CTkFrame(c, fg_color=INNER, corner_radius=12)
        res.pack(fill="both", expand=True, padx=16, pady=(8, 16))
        left = ctk.CTkFrame(res, fg_color="transparent", width=330)
        left.pack(side="left", fill="y", padx=16, pady=14)
        left.pack_propagate(False)
        self.t_result = label(left, "—", 44, MUTED, "bold", anchor="w")
        self.t_result.pack(fill="x")
        self.t_detail = label(left, "No test yet.", 13, MUTED, anchor="nw", justify="left", wraplength=300)
        self.t_detail.pack(fill="both", expand=True, pady=(6, 0))
        self.t_preview = ctk.CTkLabel(res, text="", fg_color=CARD, corner_radius=12)
        self.t_preview.pack(side="right", fill="both", expand=True, padx=(0, 14), pady=14)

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
        self.t_btn.configure(state="normal", text="Test Recognizer")
        self.t_result.configure(text="Works!" if ok else "Failed!", text_color=GOOD if ok else BAD)
        self.t_detail.configure(text=detail)
        if shot is not None:
            from PIL import Image
            import cv2
            h, w = shot.shape[:2]
            self.t_preview.update_idletasks()
            pw = max(300, self.t_preview.winfo_width() - 24)
            ph = max(240, self.t_preview.winfo_height() - 24)
            scale = min(pw / w, ph / h)
            im = Image.fromarray(cv2.cvtColor(shot, cv2.COLOR_BGR2RGB)).resize((int(w * scale), int(h * scale)))
            self.preview_img = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            self.t_preview.configure(image=self.preview_img, text="")

    # ================================================================== shared
    def relayout(self):
        """Cards in Fav # order, 4 per row."""
        def fav(r):
            try:
                return int(r.fav.get())
            except ValueError:
                return 999
        self.rows.sort(key=fav)                  # (stable: pets with the same Fav # keep their order)
        for r in self.rows:
            r.frame.grid_forget()
        self.no_pets.grid_forget()
        if not self.rows:
            self.no_pets.grid(row=0, column=0, columnspan=CARD_COLS, sticky="w", padx=6, pady=10)
        for i, r in enumerate(self.rows):
            r.frame.grid(row=i // CARD_COLS, column=i % CARD_COLS, sticky="nsew", padx=5, pady=5)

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

    def refresh_library(self):
        self.names = library_names()
        self.lib_label.configure(text=f"{len(self.names)} pets known")
        self.icons = pet_icons()
        for r in self.rows:
            r.refresh_icon()
        self.t_combo.configure(values=self.names)
        self.update_status()

    def stop_key_text(self):
        k = self.stop_key.get()
        return k

    def update_status(self):
        """The status bar: what the macro is doing, in words and colour."""
        hint = f"Stop: {self.stop_key_text()}, or slam the mouse into the top-left corner"
        n = sum(bool(r.recognizer.get()) for r in self.rows)
        self.stop_hint.configure(text=hint + (f"   ·   recognizer check on {n} pet{'s' * (n != 1)}" if n else ""))
        if self._running:
            live = not (self.sniper and self.sniper.S.get("dry_run", True))
            paused = self.is_paused()
            self.status_lbl.configure(text="Paused" if paused else "Running — LIVE, buying" if live else "Running — dry run",
                                      text_color=TEXT if paused else BAD if live else GOLD)
            self.pause_btn.configure(text="Go on" if paused else "Pause")
            self.pause_btn.pack(side="left", padx=(8, 0), after=self.run_btn)
            self.bar.configure(border_color=BAD if live else GOLD)
            self.run_btn.configure(text="■  Stop", fg_color=BAD, hover_color="#e25c5c")
        else:
            self.pause_btn.pack_forget()
            self.status_lbl.configure(text="Idle" + ("" if self.dry.get() else " - dry run is OFF: Start buys for real"),
                                      text_color=TEXT if self.dry.get() else BAD)
            self.bar.configure(border_color=BORDER)
            self.run_btn.configure(text="▶  Start", fg_color=ACCENT, hover_color=ACCENT_HOVER)

    def collect(self) -> dict:
        cfg = load_cfg()
        st = cfg.get("settings") or {}
        st["dry_run"] = bool(self.dry.get())
        st.pop("use_recognizer", None)                     # (one switch for every pet, now on each pet's card)
        st["max_total_spend"] = self.total.get().strip() or 0
        st["stop_key"] = self.stop_key.get().lower()
        st["autofill_names"] = bool(self.autofill.get())
        st["auto_update"] = bool(self.auto_update.get())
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
            self.root.after(0, lambda: self.d_status.configure(text=text, text_color=GOOD if ok else BAD))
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
                    f"No icon for {n} at BIG Games yet - add it in Settings → Add icon from file"))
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

    def start_or_stop(self):
        if self._running:
            self.stop()
        else:
            self.start()

    def run_minimized(self):
        """Open the hidden desktop; this window closes and opens again in there."""
        import hidden as H
        if self._running or self.__dict__.get("_opening"):
            messagebox.showinfo("Run minimized", "Stop the macro first.")
            return
        if H.is_open():
            messagebox.showinfo("Run minimized", "The hidden desktop is already open: look for its window in the taskbar.")
            return
        if not messagebox.askokcancel(
                "Run minimized", "This opens a second Windows desktop in a window, with its own mouse. Roblox and the macro "
                "run in there, and you can minimize it.\n\n"
                "1.  Close Roblox here first.\n"
                "2.  The first time, Windows asks for permission, and it may ask for your Windows password (not your PIN). "
                "That box belongs to Windows; this app never sees the password.\n"
                "3.  PS99 Sniper opens again inside the new window.\n\nOpen it now?"):
            return
        self.save(quiet=True)
        try:
            H.open_window()
        except OSError as e:
            messagebox.showwarning("Run minimized", f"Couldn't open it: {e}")
            return
        self.root.destroy()

    def open_game(self):
        import hidden as H
        try:
            H.open_game()
        except OSError:
            messagebox.showwarning("Open Pet Simulator 99", "Windows couldn't open Roblox. Open it from the Start menu.")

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
            messagebox.showwarning("No pets on", "Every pet is switched off - tick On for at least one.")
            return
        if not self.mac_permissions():
            return
        if not messagebox.askokcancel("Favourites", "Every pet in the list must be in your Trading Terminal's "
                                      "Favourites tab (any order - the macro finds them by their pictures)."
                                      "\n\nRoblox must be open. Press OK and keep your hands off the mouse."):
            return
        if not cfg["settings"]["dry_run"] and not messagebox.askyesno(
                "Real purchases", "Dry run is OFF - the macro WILL spend diamonds.\n\nStart anyway?", icon="warning"):
            return
        import ps99lib as L
        import sniper as S
        try:
            self.sniper = S.Sniper(cfg, L.load_calibration())
        except S.ConfigError as e:
            messagebox.showerror("Setup problem", str(e))
            return
        self.sniper.on_order = lambda pets: self.root.after(0, lambda: self._set_order(pets))
        logging.getLogger("sniper").addHandler(QueueHandler(self.q))
        self._running = True
        self.update_status()
        threading.Thread(target=self._run, daemon=True).start()

    def _set_order(self, pets):
        """The macro found the pets at other Favourites positions: show (and save) the right Fav # on the cards."""
        new = {(norm(p["name"]), "shiny" if p["shiny"] is True else p["variant"]): p["tile"] for p in pets}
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
            self.root.after(0, lambda: self.ver_label.configure(text=text, text_color=color))

        def done():
            self._checking = False
            if hasattr(self, "upd_btn"):
                self.root.after(0, lambda: self.upd_btn.configure(state="normal"))

        if hasattr(self, "upd_btn"):
            self.upd_btn.configure(state="disabled")
        if manual:
            ui("checking…")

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
                ui(f"v{U.VERSION} · up to date" if manual else f"v{U.VERSION}")
                if manual:
                    self.write(f"You're on the newest version (v{U.VERSION}).")
                    self.root.after(6000, lambda: ui(f"v{U.VERSION}"))
                elif self.auto_update.get():
                    self.root.after(30 * 60 * 1000, self.check_updates)       # look again in 30 min
                return
            try:
                self.write(f"New version v{info['version']} found - downloading…")
                ui(f"downloading update v{info['version']}…", GOLD)
                path = U.download(info, lambda f: ui(f"downloading update v{info['version']} {f:.0%}", GOLD))
            except Exception as e:
                done()
                self.write(f"Update v{info['version']} couldn't be downloaded ({e}) - will try again later.")
                ui(f"v{U.VERSION}")
                if self.auto_update.get():
                    self.root.after(30 * 60 * 1000, self.check_updates)
                return
            self._update = (info["version"], path)
            done()
            ui(f"update v{info['version']} ready", GOOD)
            if hasattr(self, "upd_btn"):
                self.root.after(0, lambda: self.upd_btn.configure(text="Install update"))
            self.root.after(0, self.maybe_apply_update)

        threading.Thread(target=work, daemon=True).start()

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
        self.write(f"Updating to v{version} - the app closes and reopens by itself in a few seconds…")
        self.ver_label.configure(text=f"updating to v{version}…", text_color=GOLD)
        try:
            self.save(quiet=True)                     # keep anything you changed but didn't save
        except Exception:
            pass

        def go():
            import updater as U
            try:
                U.apply(path)
            except Exception as e:
                self.write(f"Update couldn't start ({e}).")
                self._update = None
                return
            self.root.destroy()
            os._exit(U.EXIT_AFTER_APPLY)              # (Mac: 75 = the launcher opens the new version)
        self.root.after(2500, go)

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
            return "The macro isn't running. It has to be started in the app first."
        if self.sniper.paused == on:
            return "It's already paused." if on else "It isn't paused, it's running."
        self.sniper.paused = on
        by = f" by {who} (Discord)" if who else ""
        self.write(f"Pause{by}: it finishes what it's doing first." if on else f"Started again{by}.")
        self.root.after(0, self.update_status)
        return "⏸️ Pausing. It finishes the booth it's in first." if on else "▶️ Going on."

    def status_report(self):
        """/status: is the macro running? -> (words, a JPEG of the game or None)"""
        sn = self.sniper
        if not self._running or not sn:
            last = f" Last stop: {sn.stop_reason}." if sn and sn.stop_reason else ""
            return f"🔴 **Offline.** The app is open, but the macro isn't running.{last}", None
        import ps99lib as L
        st = sn.stats
        secs = int(time.time() - st["started"])
        text = (("⏸️ **Online, paused**" if sn.paused else "🟢 **Online**")
                + (" · dry run" if sn.S.get("dry_run", True) else "")
                + f"\nRunning for {secs // 3600}h {secs // 60 % 60:02d}m · {st['searches']} searches · "
                + f"{st['bought']} bought · {L.fmt_price(st['spent']) if st['spent'] else '0'} spent")
        try:
            picture, why = L.game_picture()
        except Exception as e:
            picture, why = None, f"no picture ({e.__class__.__name__})"
        return text + (f"\n({why})" if why else ""), picture

    def refresh_bot(self):
        """Connect, reconnect or disconnect the Discord bot when its settings changed."""
        want = (self.bot_token.get().strip(), self.hook.get().strip())
        if want == self.__dict__.get("_bot_with"):
            return
        self._bot_with = want
        if self.__dict__.get("bot"):
            self.bot.stop()
            self.bot = None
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
        self.bot = B.Bot(*want, lambda name, who: self.status_report() if name == "status" else self.set_paused(name == "pause", who),
                         lambda state, text: self.root.after(0, lambda: self._bot_status(state, text))).start()

    def _bot_status(self, state, text):
        self._bot_link = text if state == "invite" else None
        if state == "invite":
            text = "The bot isn't in your server yet: press Invite bot, then wait a few seconds."
            self.invite_btn.pack(side="right", padx=14)
        else:
            self.invite_btn.pack_forget()
        self.bot_lbl.configure(text=text or "Off. Copy your bot token, then press Paste.",
                               text_color={"ok": GOOD, "bad": BAD, "invite": GOLD}.get(state, MUTED))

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
        self.root.after(250, self.pump)

    def pump_stats(self):
        sn = self.sniper
        st = getattr(sn, "stats", None) if sn else None
        if not st:
            return
        import ps99lib as L
        self.stat_lbls["searches"].configure(text=str(st["searches"]))
        self.stat_lbls["seen"].configure(text=str(st["seen"]))
        self.stat_lbls["bought"].configure(text=str(st["bought"]))
        self.stat_lbls["spent"].configure(text=L.fmt_price(st["spent"]) if st["spent"] else "0")
        secs = int((st.get("ended") or time.time()) - st["started"])
        self.stat_lbls["uptime"].configure(text=f"{secs // 3600}:{secs // 60 % 60:02d}:{secs % 60:02d}")


# ---- the test itself (no GUI code, so it can be tested on its own) -----------------------
def recognizer_test(img, pet: str, library: list[str]):
    """Returns (works, explanation, annotated screenshot)."""
    import cv2
    import recognizer as RZ
    import ps99lib as L
    shot = img.copy()
    if norm(pet) not in {norm(n) for n in library}:
        return False, (f"{pet} has no icon in the library, so the recognizer can't know it.\n\n"
                       "Add its icon (Sniper tab → Icon library), then test again."), shot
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
    root.mainloop()


if __name__ == "__main__":
    main()
