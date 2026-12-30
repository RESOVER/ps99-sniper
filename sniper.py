#!/usr/bin/env python3
"""PS99 Trade Terminal sniper (Windows).

Loop:  search pet in terminal -> listing found? -> Join -> press E at booth ->
       find the pet in the booth -> open purchase prompt -> OCR price ->
       buy if price <= max_price -> back to terminal -> next pet.

Stop:  press the stop key (default F8), Ctrl+C in this window,
       or slam the mouse into the top-left corner of the screen.
"""
from __future__ import annotations

import csv
import logging
import logging.handlers
import os
import sys
import threading
import time
from datetime import datetime

import cv2
import yaml

import ps99lib as L
from discord_hook import FOUND_ROLE

MAC_TOOLTIP_TIMEOUT = 10.0      # (macOS: at least this long for the hover panel reads, see Sniper.__init__)

DEFAULTS = {
    "dry_run": True,
    "max_total_spend": 0,
    "interact_key": "e",
    "match_threshold": 0.82,
    "diamond_threshold": 0.85,
    "favourites_timeout": 2.0,
    "use_recognizer": False,
    "recognizer_checks_variant": False,
    "click_favourites_each_search": True,
    "type_in_terminal_search": False,
    "max_scrolls": 12,
    "scroll_amount": -8,           # mouse-wheel lines per step in the Supercomputer (bigger = faster)
    "scroll_pause": 0.08,
    "type_interval": 0.003,        # seconds between letters when typing in the booth search
    "booth_paste": True,           # paste the name into the booth search (instant) instead of typing it
    "use_booth_search": True,
    "booth_search_settle": 0.15,
    "tooltip_timeout": 3.0,        # two reads of the hover panel must agree within this time
    "max_hovers": 12,
    "tile_from_diamond": [1.3, -2.85],
    "speed_scale": 0.5,
    "poll_interval": 0.05,
    "search_settle": 0.1,
    "result_timeout": 12,          # some pets take the game >6 s to answer "found" / "Unable to locate item"
    "teleport_min_wait": 2.5,
    "teleport_timeout": 30,
    "booth_load_wait": 3.0,         # the grid empties for a moment while the booth search filters
    "prompt_timeout": 3,
    "purchase_timeout": 6,
    "loop_delay": 0.1,
    "tiles_per_row": 4,
    "overpriced_pause": 0,         # seconds to leave a pet alone after a booth had only overpriced listings
    "auto_order": True,            # find every pet's Favourites tile by its picture (any order), instead of trusting Fav #
    "buy_all": True,               # after buying: buy every other listing of that pet at or under its max price in the booth too
    "second_visit": True,          # after a booth visit without a purchase: search the same pet once more, then the next one
    "stop_key": "f8",
    "save_purchase_screenshots": True,
    "overlay": True,               # Windows: show what the macro is doing in the game's top-right corner
    "overlay_span": "session",     # its cheapest price: of the last "15", "30" or "60" minutes, or this "session"
    "restart_hours": 6,            # Windows: close and reopen Roblox when it has been open this long (0 = never) ...
    "restart_gb": 10,              # ... or uses this much memory (less on a PC with less than 25 GB)
    "own_roblox": False,           # Windows: the hidden desktop uses a Roblox login of its own (gameuser.py)
    "reopen_roblox": True,         # Windows: if Roblox closes or crashes, open it again and carry on
    "discord_webhook": "",         # Discord webhook link: notifications (and optionally the log) go to that channel
    "discord_full_log": False,     # also send every log line (batched every few seconds)
    "discord_ping_role": "",       # role ID to @ping on every purchase (e.g. your "Bought" role)
    "discord_found_role": FOUND_ROLE,   # role ID to @ping when a pet with "Ping if found" is listed
    "discord_ping_dry_run": False, # also ping for dry-run "would have bought" finds (handy to test the ping)
}


class Stop(Exception):
    pass


class Stuck(Exception):
    """The game gives no answers any more (see _watch)."""


class ConfigError(Exception):
    pass


class Sniper:
    stop_reason = "Stop button"
    rec = None        # the recogniser, when switched on
    _park = None      # where the mouse rests in the current booth
    _favs_open = False  # the terminal is already showing Favourites (no need to click the star again)
    _tiles = None       # Favourites tile positions from the last look (reused while Favourites stays open)
    _ordered = None     # how many Favourites tiles there were when the pets were matched to them
    on_order = None     # the menu: called with the pets when their Fav #s were found
    external = None
    def __init__(self, cfg: dict, cal: dict):
        self.S = {**DEFAULTS, **(cfg.get("settings") or {})}
        if L.P.IS_MAC:
            # macOS reads text with Apple Vision: very accurate, but one hover-panel read can take a few seconds on an
            # older / busy Mac. Two reads must agree - give them time (only a limit: it moves on as soon as they agree).
            self.S["tooltip_timeout"] = max(float(self.S["tooltip_timeout"]), MAC_TOOLTIP_TIMEOUT)
        self.S["recognizer_checks_variant"] = False    # removed: the recognizer checks the pet's identity only
        self.cal = cal
        self.reopen_steps = cfg.get("reopen_terminal") or []
        self.pets = self._load_pets(cfg.get("pets") or [])
        self.screen = L.Screen(self.S["speed_scale"])
        self.max_total = L.parse_price(self.S["max_total_spend"]) or 0
        self.spent = 0
        self.stopped = False
        self.last_text = ""
        self.stats = {"searches": 0, "seen": 0, "bought": 0, "spent": 0, "started": time.time(), "ended": None}
        self._setup_logging()
        self._sizes_path = os.path.join(L.LOG_DIR, "template_sizes.json")
        n = self.screen.load_sizes(self._sizes_path)
        if n:
            self.log.info(f"(remembered the size of {n} screen pictures from last time)")
        self._cleanup_old_files()
        self._check_calibration()
        self.external = self._load_external(cfg.get("external_check"))
        self.rec = self._start_recognizer() if any(p["recognizer"] for p in self.pets) else None
        self._setup_stop_key()

    # ------------------------------------------------------------------ setup
    def _load_pets(self, raw):
        pets = []
        for p in raw:
            if not p or not p.get("name"):
                continue
            if p.get("enabled") is False:                 # switched off in the menu: skipped, not deleted
                continue
            mp = L.parse_price(p.get("max_price"))
            if not mp:
                raise ConfigError(f"'{p['name']}' needs a max price like 25m, 1.5b or 750k")
            name = " ".join(str(p["name"]).split())
            if not name.lower().startswith(("gargantuan ", "titanic ")):
                raise ConfigError(f"'{name}': this macro is for Gargantuans and Titanics - use the full name, "
                                  f"e.g. 'Gargantuan {name}' or 'Titanic {name}'")
            variant = str(p.get("variant", "normal")).lower()
            if variant not in ("normal", "golden", "rainbow", "shiny"):
                raise ConfigError(f"'{name}': variant must be normal, golden, rainbow or shiny")
            # (Gargantuans never come as rainbow-shiny or golden-shiny, so "shiny" means plain shiny)
            shiny = variant == "shiny"
            if variant == "shiny":
                variant = "normal"
            pets.append({
                "name": name,
                "tile": int(p.get("tile", 1)),
                "max_price": mp,
                "max_buys": 0,          # no limit: keeps buying as long as listings are at or under max_price
                "variant": variant,
                "shiny": shiny,
                "bought": 0,
                "cooldown_until": 0.0,
                "ping": p.get("ping", True) is not False,          # Discord ping (one) when this pet is bought
                # second check: the picture must match too before buying (older configs: one switch for every pet)
                "recognizer": p.get("recognizer", self.S["use_recognizer"]) is True,
                "ping_found": p.get("ping_found") is True,         # ... and when it's listed, even above max_price
                "ping_near": p["ping_near"] if p.get("ping_near") in (5, 10, 15) else 0,      # ... at most this % above it
            })
        if not pets:
            raise ConfigError("No pets switched on" if raw else "No pets set up yet")
        return pets

    def _start_recognizer(self):
        import recognizer as RZ
        self.log.info("Starting the pet recogniser (second check)...")
        try:
            rec = RZ.Recognizer()
        except Exception as e:
            raise ConfigError(f"Recogniser can't start: {e}")
        rec.add_from_folder(log=self.log.info)
        checked = [p for p in self.pets if p["recognizer"]]
        missing = [p["name"] for p in checked if not rec.has(p["name"])]
        if missing:
            rec.close()
            raise ConfigError("The recogniser has no icon for: " + ", ".join(missing) +
                              ". Add it (menu: 'Fetch missing icons' or drop the PNG into recognizer/new_icons/), "
                              "or switch the recognizer check off for that pet (click its card).")
        for p in checked:
            p["name"] = rec.canonical(p["name"])
        self.log.info(f"   recogniser ready ({len(rec.names())} pets known), checks: " + ", ".join(
            f"{p['name']} ({p['variant']})" for p in checked))
        return rec

    def _load_external(self, ext):
        """Optional: your own recogniser as a second opinion. Both must agree before buying."""
        if not ext or not ext.get("file"):
            return None
        import importlib.util
        path = os.path.expanduser(ext["file"])
        sys.path.insert(0, os.path.dirname(path))
        spec = importlib.util.spec_from_file_location("external_check", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = getattr(mod, ext.get("function", "check"))
        print(f"External check loaded: {path}:{ext.get('function', 'check')}")
        return fn

    def _cleanup_old_files(self, keep_days=14, keep_max=300):
        """Dry-run screenshots older than two weeks (or past the newest 300) are deleted.
        Screenshots of REAL purchases are never deleted (they're your receipts)."""
        try:
            folder = os.path.join(L.LOG_DIR, "purchases")
            dry = sorted((os.path.join(folder, f) for f in os.listdir(folder) if "_DRY_" in f),
                         key=os.path.getmtime, reverse=True)
            old = time.time() - keep_days * 86400
            gone = [f for i, f in enumerate(dry) if i >= keep_max or os.path.getmtime(f) < old]
            for f in gone:
                os.remove(f)
            if gone:
                self.log.info(f"(cleaned up {len(gone)} old dry-run screenshots)")
        except Exception:
            pass

    def _setup_logging(self):
        os.makedirs(os.path.join(L.LOG_DIR, "purchases"), exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s  %(message)s",
            datefmt="%H:%M:%S",
            handlers=[logging.StreamHandler(sys.stdout),
                      logging.handlers.RotatingFileHandler(os.path.join(L.LOG_DIR, "sniper.log"), encoding="utf-8",
                                                           maxBytes=2_000_000, backupCount=3)],
        )
        self.log = logging.getLogger("sniper")

    def _setup_stop_key(self):
        key = str(self.S.get("stop_key") or "").lower()
        if not key:
            return

        def stop():
            if not self.stopped:
                self.stop_reason = f"{key.upper()} pressed"
                self.stopped = True
                self.log.info(f"Stop key ({key.upper()}) pressed - stopping after this step.")
        err = L.start_stop_hotkey(key, stop)

        def corner():
            if not self.stopped:
                self.stop_reason = "mouse moved to the top-left corner"
                self.stopped = True
                self.log.info("Mouse in the top-left corner - stopping.")
        L.start_corner_watch(corner)
        L.STOP_CHECK = self.check_stop
        if err:
            self.log.info(f"(stop key off: {err}. Use the Stop button or the top-left mouse corner.)")
        else:
            self.log.info(f"Stop key: {key.upper()}")

    def _check_calibration(self):
        need_t = ["terminal_open", "favourites_button", "yes_button", "no_button", "ok_button", "no_listings",
                  "server_full", "roblox_ok", "booth_open", "buy_button", "purchase_success", "price_diamond", "item_gone",
                  "close_button", "supercomputer_icon", "trading_terminal_button"]
        missing = [n for n in need_t if not self.has(n)]
        missing += [] if os.path.exists(L.CROWN_TPL) else ["garg_crown"]
        if missing:
            raise ConfigError(f"Missing screen pictures: {', '.join(missing)} - reinstall / re-download the macro")
        if len(L.FONT.y) == 0:
            raise ConfigError("templates/font/glyphs.npz is missing - prices can't be read. Reinstall the macro.")
        # Gargantuans/Titanics are always priced in m or b (no k; 1t+ can't be bought), so only those matter
        missing_chars = sorted(set("0123456789bm") - set(L.FONT.y.tolist()))
        if missing_chars:
            self.log.info(f"NOTE: price font hasn't learned {' '.join(missing_chars)} yet - prices using them are "
                          f"skipped as unreadable.")

    # ---------------------------------------------------------------- helpers
    def tpl(self, name):
        return os.path.join(L.TPL_DIR, f"{name}.png")

    def has(self, name):
        return os.path.exists(self.tpl(name))

    def event(self, kind, text):
        """A line for the app's Activity feed. kind: buy / would / seen / warn / bad / info."""
        import collections
        import datetime
        ev = self.__dict__.setdefault("events", collections.deque(maxlen=300))
        ev.append((kind, datetime.datetime.now().strftime("%H:%M:%S"), text))

    def _stat(self, key, add=1):
        st = self.__dict__.setdefault("stats", {"searches": 0, "seen": 0, "bought": 0, "spent": 0,
                                                "started": time.time(), "ended": None})
        st[key] += add

    # ---- the stuck alarm: something is wrong that nothing else here noticed ----
    STUCK_AFTER = 600.0             # s of work without one answer from the terminal, or without one price
    BLIND = 6                       # (without a price: only after so many booths in a row with nothing to read)
    _ticked = _quiet = _unread = 0.0
    _blind = _unstuck = 0           # booths in a row without a price; how often it was reopened for this in a row
    _stuck_by = ""
    _helping = False                # Roblox is being opened: that has its own waiting times

    def _watch(self):
        """Counts only time in which the macro really works (not a pause, not a PC that sleeps)."""
        now = time.time()
        gap, self._ticked = min(max(now - self._ticked, 0.0), 30.0) if self._ticked else 0.0, now
        if self.paused or self._helping:
            return
        self._quiet, self._unread = self._quiet + gap, self._unread + gap
        limit = self.STUCK_AFTER * min(2 ** self._unstuck, 6)            # 10, 20, 40 minutes, then every hour
        if self._quiet >= limit:
            self._stuck_by = "The game hasn't answered a search"
        elif self._blind > self.BLIND and self._unread >= limit:
            self._stuck_by = "I couldn't read a price in any booth"
        else:
            return
        raise Stuck()

    def _answered(self):
        """The terminal answered a search."""
        self._quiet = 0.0
        if "search" in self._stuck_by:
            self._unstuck, self._stuck_by = 0, ""

    def _read_price(self):
        self._unread, self._blind, self._unstuck, self._stuck_by = 0.0, 0, 0, ""

    def _unstick(self):
        """Close Roblox and open it again. If that didn't help the last time: ping as well."""
        minutes = round(max(self._quiet, self._unread) / 60)
        again, self._unstuck = self._unstuck > 0, self._unstuck + 1
        can = bool(L.P.IS_WIN and L.NATIVE and self.S.get("reopen_roblox", True) is not False)
        what = f"{self._stuck_by} for {minutes} minutes"
        self.log.info(f"!! {what}" + (" - closing Roblox and opening it again" if can else ""))
        self.event("bad", what + (" - opening Roblox again" if can else ""))
        self._quiet = self._unread = 0.0
        self._blind = 0
        for p in self.pets:
            p.pop("second_visit", None)
        if again or not can:
            L.notify("PS99 Sniper needs you", f"{what}" + (", although I reopened Roblox. I'm reopening it again." if can
                                                            else ". Please have a look at the game."), "Basso", ping="trouble")
            if self._outage:
                self._outage["pinged"] = True                # (one ping is enough)
        else:
            L.notify("PS99 Sniper: stuck", f"{what}. Reopening Roblox…", "Basso")
        if not can:
            return
        if not self._outage:
            self._outage = {"since": time.time(), "what": self._stuck_by, "help": "", "said": True, "pinged": again}
        self._count_time(None)
        self._helping = True
        try:
            L.W.end_roblox()
            if L.W.roblox_open():
                self.log.info("   it didn't close - going on with it")
            else:
                self._rest(3.0)
                self._bring_back()
        finally:
            self._helping = False
            self._favs_open, self._park, self._tiles = False, None, None

    def _watch_the_macro(self):
        """The macro's own thread can hang, too (in Windows or a driver): then nothing above runs any more. Only a ping
        can help there."""
        last, same = None, 0
        while not self.stats.get("ended"):
            time.sleep(30)
            same = same + 1 if self._ticked == last else 0
            last = self._ticked
            if same == 20 and not self.stats.get("ended"):   # (10 min)
                self.log.info("!! the macro itself hangs - pinging you on Discord")
                L.notify("PS99 Sniper needs you", "The macro has hung for 10 minutes and can't get going again by itself. "
                         "Close the app and open it again.", "Basso", ping="trouble")

    # ---- how long it works on each pet ----
    times = None                    # timespent.TimeSpent
    _turn = None                    # (pet key, since when)

    def _count_time(self, pet, visits=0):
        """pet: the one that is worked on from now on (None: a pause, or Roblox is gone)."""
        import prices
        now, turn = time.time(), self._turn
        if self.times and turn:
            self.times.add(turn[0], max(0.0, now - turn[1]), visits)
        self._turn = (prices.key(pet["name"], pet["variant"], pet["shiny"] is True), now) if pet else None

    def check_stop(self):
        if self.stopped:
            raise Stop()
        self._watch()
        o = self._outage
        if o and not o["pinged"]:
            if self.paused:                                   # (you're there: not counted)
                o["since"] = time.time()
            elif time.time() - o["since"] >= self.PING_AFTER:
                o["pinged"] = True
                mins = round(self.PING_AFTER / 60)
                self.log.info(f"!! not back for {mins} min - pinging you on Discord")
                L.notify("PS99 Sniper needs you", o["help"] or f"{o['what']}, and it has been {mins} minutes. "
                         "I keep trying.", "Basso", ping="trouble")

    # ---- the game is gone (crashed, disconnected, the terminal can't be reached) ----
    PING_AFTER = 300.0              # s: back sooner = no ping
    _outage = None                  # {"since", "what", "help", "said", "pinged"} until the terminal is open again
    trouble = False                 # it had to stop because something is wrong: that message pings too

    def _lost(self, what, doing="", help=""):
        """The macro can't search right now. doing: what it does about it (said on Discord without a ping).
        help: it can't do anything itself - ping right away with these words."""
        self._count_time(None)
        if self._outage:
            return
        self._outage = {"since": time.time() - (self.PING_AFTER if help else 0), "what": what, "help": help,
                        "said": bool(doing), "pinged": False}
        if doing:
            L.notify(f"PS99 Sniper: {what}", doing, "Basso")
        self.check_stop()

    def _back(self):
        """The Trading Terminal is open: everything works again."""
        o, self._outage = self._outage, None
        if o and (o["said"] or o["pinged"]):
            mins = max(1, round((time.time() - o["since"]) / 60))
            self.event("info", "Back to searching")
            L.notify("PS99 Sniper: reconnected", f"Back to searching after about {mins} min.", "Glass")

    doing = None                    # (pet key, words, "" / good / bad / quiet): what the overlay shows

    def _do(self, pet, words, kind=""):
        import prices
        self.doing = (prices.key(pet["name"], pet["variant"], pet["shiny"] is True), words, kind)

    paused = False                  # set from the app or Discord; takes effect before the next search
    resting = False                 # it is paused and really does nothing now

    def wait_if_paused(self):
        """Paused: stay here (nothing is clicked) until it's switched off again."""
        if not self.paused:
            return
        self.log.info("Paused - not clicking anything until you start it again.")
        self.event("warn", "Paused")
        for o in self.orders:
            self._end_order(o, False, "The macro was paused.")
        self.resting = True
        try:
            while self.paused:
                self.check_stop()
                time.sleep(0.2)
        finally:
            self.resting = False
        self.log.info("Going on.")
        self.event("info", "Going on")
        L.focus_roblox()
        time.sleep(0.8)
        self._tiles, self._favs_open = None, False       # you may have used the game meanwhile: look afresh

    ROBLOX_DIALOGS = ("server_full", "roblox_ok", "disconnected", "reconnect_button")

    def visible(self, name, img=None, origin=(0.0, 0.0), quick_only=False):
        """Is this picture on screen? Returns its Match in whole-screen points, or None.
        img: a screenshot (whole screen, or a part of it whose top-left corner is `origin`, in points)."""
        if img is None:
            img = self.screen.grab()
            origin = (0.0, 0.0)
        ox, oy = origin
        if name in self.ROBLOX_DIALOGS:
            # Roblox's own grey pop-ups: found by shape + OCR, whatever size they are on screen.
            # Only the ones the macro knows (Teleport Failed, Disconnected) count - anything else is never clicked.
            d = L.find_roblox_dialog(img, self.screen.scale)
            if not d or d["kind"] == "other":
                return None
            if (d["kind"] in ("disconnected", "elsewhere")) != (name in ("disconnected", "reconnect_button")):
                return None
            if name in ("roblox_ok", "reconnect_button"):
                bx, by = d["button"]
                return L.Match(1.0, bx - 5 + ox, by - 5 + oy, 10, 10)
            x, y, w, h = d["box"]
            return L.Match(1.0, x + ox, y + oy, w, h)
        if not self.has(name):
            return None
        tpl, thr = self.tpl(name), self.S["match_threshold"]
        # quick look first: right where this picture was last seen, at the size it was found at.
        # (Not there? Then the normal whole-image search runs, so a "no" answer is exactly as before.)
        seen = self.__dict__.setdefault("_seen", {})       # where each picture was last found (whole-screen points)
        last, lock = seen.get(name), getattr(self.screen, "_locks", {}).get(tpl)
        if last and lock:
            lx, ly, lw, lh = last
            pad = max(lw, lh) * 0.6
            sc = self.screen.scale
            x0 = max(0, int((lx - pad - ox) * sc))
            y0 = max(0, int((ly - pad - oy) * sc))
            x1 = min(img.shape[1], int((lx + lw + pad - ox) * sc))
            y1 = min(img.shape[0], int((ly + lh + pad - oy) * sc))
            if x1 - x0 > lw * sc and y1 - y0 > lh * sc:
                hits = self.screen.find_all(tpl, img[y0:y1, x0:x1], thr, [lock], None, 1, None)
                if hits:
                    m = hits[0]
                    self.screen._last_hit = time.time()
                    return L.Match(m.score, m.x + x0 / sc + ox, m.y + y0 / sc + oy, m.w, m.h)
        if quick_only:
            return None
        hits = self.screen.find_auto(tpl, img, thr)
        if not hits:
            return None
        m = hits[0]
        m = L.Match(m.score, m.x + ox, m.y + oy, m.w, m.h)
        seen[name] = (m.x, m.y, m.w, m.h)
        return m

    def teleport_yes(self, timeout=0.6):
        """The Yes! button of the "Searching is complete! Teleport to server?" dialog: looked for only in the
        area right under that text. None if that dialog isn't showing."""
        sc = self.visible("search_complete")
        if not sc:
            return None
        # (the text template is the right-hand part of the question; Yes! is below it, further left)
        region = (max(0.0, sc.x - 1.3 * sc.w), sc.y + 0.5 * sc.h, 3.6 * sc.w, 8.0 * sc.h)
        _, m = self.wait_for(["yes_button"], timeout, region=region)
        return m

    def answer_full_question(self, timeout: float = 0.0, img=None) -> bool:
        """The game's own "That server is closed or full! Search for another one?" (Yes!/No), which follows Roblox's
        "server is full": always answered No (the macro carries on with its own cycle). Only the No right under
        that question is ever clicked - never another No on screen (e.g. a trade request's). Waits up to `timeout`
        for it to appear (img: a screenshot to look at first). True if it was there and answered."""
        return self._answer_no("server_full_question", "That server is closed or full! Search for another one?", timeout, img)

    def answer_restore_question(self, img=None) -> bool:
        """ "Would you like to restore your booth listings?": the seller left just as E was pressed, so the E took the
        empty booth instead of opening it. Always No."""
        return self._answer_no("restore_question", "Would you like to restore your booth listings?", 0.0, img)

    def _answer_no(self, name, text, timeout, img) -> bool:
        end = time.time() + timeout
        while True:
            q = self.visible(name, img)
            img = None
            if q:
                # (one line of the question; its Yes!/No buttons are 4-6 lines further down, No on the right)
                region = (max(0.0, q.x - 0.25 * q.w), q.y + 1.0 * q.h, 1.5 * q.w, 8.0 * q.h)
                _, no = self.wait_for(["no_button"], 1.0, region=region)
                if no:
                    self.log.info(f"   the game asks '{text}' - clicking No")
                    for attempt in range(3):
                        L.click(*no.center, careful=attempt > 0)
                        self._wait_gone(name, 1.2)
                        if not self.visible(name):
                            break
                        if attempt < 2:
                            self.log.info("   No didn't register - clicking it again")
                    self._favs_open = False            # (look at the terminal afresh)
                    return True
            if time.time() >= end:
                return False
            self.check_stop()
            time.sleep(0.1)

    def dialog_region(self):
        """The middle of the screen, where the terminal's pop-ups (and Roblox's) always appear, in points.
        Looking only there is quicker than the whole screen."""
        w, h = self.screen.mon["width"], self.screen.mon["height"]
        return (w * 0.10, h * 0.05, w * 0.80, h * 0.90)

    SETTLE_GAP = 0.08          # seconds between the two looks that must agree before something is clicked
    SETTLE_TRIES = 15          # ... at most this many (~1.2 s): windows open / pop up / bounce with an animation

    @staticmethod
    def _same_spot(a, b) -> bool:
        tol = max(2.0, 0.03 * max(a.w, a.h))
        (ax, ay), (bx, by) = a.center, b.center
        return abs(ax - bx) <= tol and abs(ay - by) <= tol and abs(a.w - b.w) <= max(2.0, 0.04 * a.w)

    def settled(self, name, m, region=None):
        """Only act on things that have STOPPED moving. Windows (the terminal, the booth, pop-ups) slide / pop in
        with a short animation, and the screen is captured fast enough to catch them mid-way: clicking then
        hits whatever ends up under that spot (e.g. Ultimates instead of Favourites). So look again a moment
        later: same place (and size) = settled. Returns the settled match, or None if it vanished / kept moving."""
        for _ in range(self.SETTLE_TRIES):
            time.sleep(self.SETTLE_GAP)
            self.check_stop()
            m2 = self._look_again(name, m, region)
            if not m2:
                return None
            if self._same_spot(m, m2):
                return m2
            m = m2
        return None

    def _look_again(self, name, m, region=None):
        """Is `name` still around where `m` was, at the same size? Looks only at that small area (cheap, and not
        held back by the slow-search timers)."""
        if name in self.ROBLOX_DIALOGS:                   # found by shape, not by picture
            org = region[:2] if region else (0.0, 0.0)
            return self.visible(name, self.screen.grab(region), org)
        tpl = self.tpl(name)
        t = self.screen.template(tpl)
        if t is None:
            return None
        sc = self.screen.scale
        pad = 0.6 * max(m.w, m.h)
        x0, y0 = max(0.0, m.x - pad), max(0.0, m.y - pad)
        img = self.screen.grab((x0, y0, m.w + 2 * pad, m.h + 2 * pad))
        size = m.w * sc / t.shape[1]
        hits = self.screen.find_all(tpl, img, self.S["match_threshold"], [size * f for f in (0.97, 1.0, 1.03)],
                                    None, 1, None)
        if not hits:
            return None
        h = hits[0]
        return L.Match(h.score, h.x + x0, h.y + y0, h.w, h.h)

    def wait_for(self, names, timeout, region=None):
        """Poll until one of the templates appears (all checked on the same screenshot).
        Returns (name, Match) or (None, None). region: look only there (points); the match is returned
        in whole-screen points as usual."""
        names = [n for n in names if self.has(n)]
        end = time.time() + timeout
        while True:
            self.check_stop()
            img = self.screen.grab(region)
            org = region[:2] if region else (0.0, 0.0)
            for quick in (True, False):        # first where each was last seen (fast), then everywhere
                for n in names:
                    if quick and n in self.ROBLOX_DIALOGS:
                        continue
                    m = self.visible(n, img, org, quick_only=quick)
                    if m:
                        m = self.settled(n, m, region)      # still moving (opening animation)? look again
                        if m:
                            return n, m
            if time.time() >= end:
                return None, None
            time.sleep(self.S["poll_interval"])

    # ---- Roblox "Disconnected (Error Code: 277)" ----------------------------------------
    def _find_roblox_dialog(self, name, img, speed=None):
        return self.visible(name, img)

    def _check_unknown_popup(self, img, give_up_after=15.0):
        """A Roblox pop-up the macro doesn't know (e.g. "You were kicked", whose only button is Leave) is never
        clicked. If it is still there after a while, the macro stops and tells you what it says."""
        d = L.find_roblox_dialog(img, self.screen.scale)
        if not d or d["kind"] != "other":
            self._unknown_since = None
            return
        now = time.time()
        if not getattr(self, "_unknown_since", None):
            self._unknown_since = now
            self.log.info(f"   Roblox pop-up the macro doesn't know: '{d['title']}' - not clicking it")
            return
        if now - self._unknown_since >= give_up_after:
            self.stop_reason = f"Roblox shows a pop-up the macro doesn't know ('{d['title']}') - stopped without clicking it"
            self.event("bad", self.stop_reason)
            self.log.info("!! " + self.stop_reason)
            self.trouble = self.stopped = True
            raise Stop()

    def handle_disconnect(self, img=None) -> bool:
        """If Roblox says Disconnected: click Reconnect (again every 10 s while it's still there), wait for the
        game to load, then the normal flow goes back through the Supercomputer. True if it happened."""
        if img is None:
            img = self.screen.grab()
        self._check_unknown_popup(img)
        if not self._find_roblox_dialog("disconnected", img):
            return False
        d = L.find_roblox_dialog(img, self.screen.scale)
        what = "Your account joined on another device" if d and d["kind"] == "elsewhere" else "Disconnected from Roblox"
        self.log.info(f"!! {what} - clicking Reconnect")
        self.event("bad", f"{what} - clicking Reconnect")
        self._lost("Roblox disconnected", ("Your account joined on another device (Error 273). " if d and d["kind"] == "elsewhere"
                                           else "") + "Clicking Reconnect…")
        last_click = 0.0
        loaded_by = None
        while True:
            self.check_stop()
            img = self.screen.grab()
            if self._find_roblox_dialog("disconnected", img):
                loaded_by = None
                if time.time() - last_click >= 10:
                    btn = self._find_roblox_dialog("reconnect_button", img, speed=1.0)
                    if btn:
                        if last_click:
                            self.log.info("   still disconnected after 10 s - clicking Reconnect again")
                        L.click(*btn.center)
                        last_click = time.time()
                time.sleep(0.5)
                continue
            # dialog gone: wait for the game to finish loading (the Supercomputer icon shows up)
            if loaded_by is None:
                loaded_by = time.time() + 90
            if self.visible("supercomputer_icon", img) or self.visible("terminal_open", img):
                self.log.info("   reconnected - back to the Trading Terminal")
                time.sleep(0.5)
                break
            if time.time() >= loaded_by:
                self.log.info("   reconnected, but the game hasn't shown the Supercomputer yet - carrying on")
                break
            time.sleep(0.3)
        self._favs_open = False
        self._park = None
        self._tiles = None
        return True

    def click_if_visible(self, name, img=None):
        m = self.visible(name, img)
        if m:
            m = self.settled(name, m)                   # never click something that is still moving
            if m:
                L.click(*m.center)
                return True
        return False

    def _tile_untouched(self, n, target) -> bool:
        """After clicking tile n: is the Favourites grid still showing, unchanged, with that tile right where it
        was and no search dialog anywhere? (Then the click did nothing.)"""
        img = self.screen.grab()
        for name in ("search_complete", "yes_button", "no_listings", "server_full"):
            if self.visible(name, img):
                return False
        if not self.visible("terminal_open", img):
            return False
        tiles = L.find_favourites(self.screen, img)
        if len(tiles) < n:
            return False
        x, y, size = tiles[n - 1]
        return abs(x + size / 2 - target[0]) <= max(3, size * 0.08) and abs(y + size / 2 - target[1]) <= max(3, size * 0.08)

    def favourites_active(self, img=None):
        """Is the terminal's Favourites tab the selected one? Its label is cyan when selected, white when not.
        None if the Favourites button can't be seen."""
        img = self.screen.grab() if img is None else img
        m = self.visible("favourites_button", img)
        if not m:
            return None
        lab = self.screen.crop_points(img, (m.x, m.y + m.h * 0.72, m.w, m.h * 0.28))
        if lab.size == 0:
            return None
        b, g, r = (lab[..., i].astype(int) for i in range(3))
        cyan = int(((b > 200) & (g > 180) & (r < 150)).sum())
        white = int(((b > 220) & (g > 220) & (r > 220)).sum())
        return cyan >= 20 and cyan > 0.08 * (cyan + white)

    def ensure_favourites_tab(self) -> bool:
        """Make sure Favourites is the selected tab (click it if another tab is selected). True when it is."""
        for attempt in range(3):
            active = self.favourites_active()
            if active:
                return True
            if active is False:
                self.log.info("   another terminal tab is selected - clicking Favourites")
                self._tiles, self._favs_open = None, False
            if not self.click_if_visible("favourites_button"):
                time.sleep(0.3)
            time.sleep(0.4)
        return bool(self.favourites_active())

    def favourite_tile(self, n, reuse=False):
        """Centre of the n-th Favourites tile, found on screen (no calibration needed).
        reuse=True: Favourites is still open from the last search, so the tiles haven't moved - use the
        positions from last time instead of looking again."""
        if reuse and self._tiles and len(self._tiles) >= n:
            x, y, size = self._tiles[n - 1]
            return x + size / 2, y + size / 2
        end = time.time() + self.S["favourites_timeout"]
        tiles = []
        while True:
            self.check_stop()
            tiles = L.find_favourites(self.screen, self.screen.grab())
            if len(tiles) >= n:
                # the terminal may still be sliding open: the tiles must be in the same places a moment later
                time.sleep(self.SETTLE_GAP)
                again = L.find_favourites(self.screen, self.screen.grab())
                if len(again) == len(tiles) and all(
                        self._same_spot(L.Match(1, *a[:2], a[2], a[2]), L.Match(1, *b[:2], b[2], b[2]))
                        for a, b in zip(tiles, again)):
                    tiles = again
                    break
                tiles = again if len(again) < n else tiles
            if time.time() >= end:
                break
            time.sleep(0.15)
        self._tiles = tiles or None
        if len(tiles) >= n:
            x, y, size = tiles[n - 1]
            return x + size / 2, y + size / 2
        # (no fallback to old calibrated positions: the tiles are centred, so they move when the count changes)
        self.log.info(f"   only {len(tiles)} Favourites tile(s) on screen - there's no Fav #{n}. "
                      f"Fix this pet's Fav # in the menu (Check Favourites shows the numbers).")
        return None

    @classmethod
    def for_setup(cls, cfg):
        """A Sniper that only opens the Terminal's Favourites (for the menu's setup): needs no pets, can't buy, and
        sends nothing to Discord."""
        import discord_hook as D
        D.configure(None)
        st = {**(cfg.get("settings") or {}), "dry_run": True, "use_recognizer": False, "discord_webhook": ""}
        return cls({**cfg, "settings": st, "external_check": None,
                    "pets": [{"name": "Titanic Setup", "max_price": "1"}]}, L.load_calibration())

    def open_favourites(self, give_up_after=45.0):
        """Bring Roblox to the front, open the Trading Terminal's Favourites by itself and return a picture of it
        (None: couldn't get there in time). Clicks only its way there - never a pet, booth or purchase."""
        ok, what = L.focus_roblox()
        if not ok:
            raise ConfigError("Roblox isn't open. Join Pet Simulator 99 first, then press the button again.")
        self.log.info("Opening your Favourites in the Trading Terminal - hands off the mouse for a moment…")
        time.sleep(0.8)
        end = time.time() + give_up_after

        def too_long():
            if time.time() >= end and not self.stopped:
                self.stop_reason, self.stopped = "timeout", True
            if self.stopped:
                raise Stop()
        self.check_stop = too_long
        L.STOP_CHECK = too_long
        try:
            self.ensure_terminal()
            if not self.ensure_favourites_tab():
                return None
            self._mouse_out_of_the_way()               # no hover panel over the tiles
            prev = None
            while True:                                # the tiles pop in: the same ones in the same places twice
                too_long()
                time.sleep(0.25)
                img = self.screen.grab()
                tiles = [tuple(round(v / 4) for v in t) for t in L.find_favourites(self.screen, img)]
                if tiles == prev and (tiles or time.time() > end - give_up_after + 6):
                    return img
                prev = tiles
        except Stop:
            if self.stop_reason == "timeout":
                return None
            raise ConfigError("Stopped.")
        finally:
            del self.check_stop
            L.stop_watchers()
            L.STOP_CHECK = None

    def match_favourites(self):
        """Look at the Favourites tiles and give every pet the number of the tile that shows it, so the order in the
        game doesn't matter. Only a sure reading changes anything; a pet is left out only when its picture is on no
        tile at all and its old number is surely another pet."""
        self._ordered = len(self._tiles or [])
        rec = self.rec
        try:
            img = self.screen.grab()
            tiles = L.find_favourites_tiers(self.screen, img)
            if len(tiles) != self._ordered:
                self._ordered = None                    # still moving: next time
                return
            if rec is None:
                import recognizer as RZ
                rec = RZ.Recognizer()
            sc = self.screen.scale
            seen = [rec.identify(img, (x * sc, y * sc, s * sc), tier) for x, y, s, tier in tiles]
        except Exception as e:
            self.log.info(f"   (couldn't check the Favourites order: {e} - using the Fav #s as they are)")
            return
        finally:
            if rec is not None and rec is not self.rec:
                rec.close()
        sure = [r if r.get("status") == "ok" and r.get("name") else None for r in seen]

        def names(r):
            # golden look-alikes share one picture: such a tile can be any of them
            return {L.norm_name(n) for n in [r["name"]] + ((r.get("rivals") or []) if r["variant"] == "golden" else [])}
        moved, missing = [], []
        for p in self.pets:
            want = L.norm_name(p["name"])
            same = [k for k, r in enumerate(sure, 1) if r and want in names(r)]
            exact = [k for k in same if sure[k - 1]["variant"] == p["variant"]
                     and (p["shiny"] == "any" or bool(sure[k - 1].get("shiny")) == bool(p["shiny"]))]
            p["missing"] = False
            if len(exact) == 1:
                if exact[0] != p["tile"]:
                    moved.append(f"{p['name']} ({p['variant']}) #{p['tile']} -> #{exact[0]}")
                    p["tile"] = exact[0]
            elif not same and all(sure) and not (p["tile"] <= len(sure) and want in names(sure[p["tile"] - 1])):
                missing.append(p)
        if missing and len(missing) < len(self.pets):   # (never leave out every pet: then the reading is what's wrong)
            for p in missing:
                p["missing"] = True
                self.log.info(f"!! {p['name']} ({p['variant']}) isn't in your Favourites (it sees {len(tiles)} tiles) - skipping it")
                self.event("warn", f"{p['name']} ({p['variant']}) isn't in your Favourites - skipped")
        self.log.info("   Favourites order: " + (", ".join(moved) if moved else f"all {len(tiles)} tiles checked, the Fav #s are right"))
        if moved and self.on_order:
            self.on_order([dict(p) for p in self.pets])

    def tile_box(self, n):
        x, y, w, h = self.cal["regions"]["tile_1"]
        cx, cy = x + w / 2, y + h / 2
        per = self.S["tiles_per_row"]
        col, row = (n - 1) % per, (n - 1) // per
        dx = (self.cal["points"]["tile_2"][0] - cx) if "tile_2" in self.cal["points"] else 0
        dy = (self.cal["points"]["tile_5"][1] - cy) if "tile_5" in self.cal["points"] else 0
        cx, cy = cx + col * dx, cy + row * dy
        return cx - w / 2, cy - h / 2, w, h

    # --------------------------------------------------------------- terminal
    def run_reopen_steps(self):
        for step in self.reopen_steps:
            self.check_stop()
            if "key" in step:
                L.press(str(step["key"]))
            elif "click_template" in step:
                _, m = self.wait_for([step["click_template"]], step.get("timeout", 2))
                if m:
                    L.click(*m.center)
            elif "click_point" in step:
                L.click(*step["click_point"])
            elif "hold" in step:
                L.key_down(step["hold"])
                time.sleep(float(step.get("seconds", 0.5)))
                L.key_up(step["hold"])
            elif "wait" in step:
                time.sleep(float(step["wait"]))

    def close_windows(self, max_closes=3):
        """Close whatever game window is open (booth, prompt, Supercomputer) with its red X."""
        for _ in range(max_closes):
            img = self.screen.grab()
            if self.visible("terminal_open", img):
                return
            if self.visible("search_complete", img):      # a listing was found: never X this one
                return
            if self.visible("item_gone", img):            # listing vanished: answer No
                self.click_if_visible("no_button", img)
                time.sleep(0.35)
                continue
            if not (self.click_if_visible("prompt_close", img) or self.click_if_visible("close_button", img)):
                return
            time.sleep(0.2)

    def navigate_to_terminal(self) -> bool:
        """Supercomputer icon -> scroll to 'Trading Terminal' -> Favourites."""
        self.close_windows()
        time.sleep(0.4)                       # (a window that is still closing swallows the next click)
        found = False
        t = None
        for attempt in range(4):
            _, m = self.wait_for(["supercomputer_icon"], 3)
            if not m:
                self.log.info("   can't see the Supercomputer icon")
                return False
            # (the game sometimes ignores a quick click on it: the retries rest the mouse on it first)
            L.click(*m.center, careful=attempt > 0)
            # the list pops open in ~0.3 s: as soon as it is open (its X shows) we know the click counted.
            # "Trading Terminal" is usually visible right away; if not, scroll for it (but not while it is
            # still opening - that pushed it out of view)
            name, t = self.wait_for(["trading_terminal_button", "close_button"], 1.2)
            if name == "trading_terminal_button":
                break
            if name == "close_button" or self.visible("terminal_open"):
                _, t = self.wait_for(["trading_terminal_button"], 0.8)
                break
            if attempt < 3:
                self.log.info("   the Supercomputer didn't open (the game missed the click) - clicking it again")
        w, h = self.screen.mon["width"], self.screen.mon["height"]          # (points)
        if t:
            found = self._click_trading_terminal(t)
        # otherwise scroll down step by step, looking for it after every step;
        # if it went past it, come back up the same way
        for direction in ((1, -1) if not found else ()):
            for _ in range(self.S["max_scrolls"]):
                self.check_stop()
                t = self.visible("trading_terminal_button", self.screen.grab())
                if t:
                    t = self.settled("trading_terminal_button", t) or \
                        self.wait_for(["trading_terminal_button"], 1.5)[1]   # the list may still be coasting
                if t:
                    found = self._click_trading_terminal(t)
                    break
                L.move_to(w / 2, h / 2, wiggle=2)        # over the Supercomputer list
                L.scroll(self.S["scroll_amount"] * direction)
                time.sleep(self.S["scroll_pause"])
            if found:
                break
        if not found:
            self.log.info(f"   couldn't find 'Trading Terminal' in the Supercomputer (button size {getattr(self.screen, 'ui_factor', 0):.2f})")
            try:
                cv2.imwrite(os.path.join(L.LOG_DIR, "no_terminal.png"), self.screen.grab())      # for troubleshooting
            except Exception:
                pass
            return False
        _, f = self.wait_for(["favourites_button"], 3)
        if not f:
            return False
        L.click(*f.center)
        time.sleep(0.25)
        self._favs_open = True
        return True

    def _click_trading_terminal(self, t) -> bool:
        """Click 'Trading Terminal'; if the game missed the click (the list is still there, no terminal after
        a moment), click it again, carefully."""
        for attempt in range(3):
            L.click(*t.center, careful=attempt > 0)
            if self.wait_for(["favourites_button"], 1.2)[1]:
                return True
            again = self.visible("trading_terminal_button")
            if not again:
                return True               # the list went away: the terminal is (slowly) opening
            self.log.info("   'Trading Terminal' click was missed - clicking it again")
            t = again
        return True

    # ---- Roblox itself closed or crashed (after ~1,850 teleports in 12 hours it ran out of graphics memory) ----
    LOAD_TIME = 150                  # s for Roblox to open and the game to show its buttons

    def handle_closed(self) -> bool:
        """If Roblox isn't there any more: open Pet Simulator 99 again and wait until it has loaded. The normal way
        (Supercomputer -> Trading Terminal) works from where the game puts you. True if that happened."""
        if not (L.P.IS_WIN and L.NATIVE) or L.W.roblox_open():
            return False
        time.sleep(1.5)                                       # (between two windows for a moment?)
        if L.W.roblox_open():
            return False
        reopen = self.S.get("reopen_roblox", True) is not False
        self.log.info("!! Roblox closed" + (" - opening it again" if reopen else ""))
        self.event("bad", "Roblox closed" + (" - opening it again" if reopen else ". Open it again to go on"))
        if reopen:
            self._lost("Roblox closed", "Opening it again…")
        else:
            self._lost("Roblox closed", help="Roblox closed. Open it again and the macro goes on.")
        self._bring_back(reopen)
        return True

    _next_age_look = 0.0
    _memory_said = 0                # the last full hour for which its memory is in the log
    MEMORY_REST = 2700              # s it must have been open before its memory counts (so it can't restart all the time)

    def restart_if_old(self) -> bool:
        """Roblox fills up its memory with every server it joins (15 GB after 4 hours and 588 servers), and crashes in the
        end. So between two searches: when it uses 10 GB, or has been open for 6 hours, close it and open it again. True
        if that happened."""
        hours, now = float(self.S.get("restart_hours") or 0), time.time()
        if not (L.P.IS_WIN and L.NATIVE) or hours <= 0 or now < self._next_age_look or self.orders:
            return False
        self._next_age_look = now + 60
        since = L.W.roblox_started()
        if not since:
            return False
        age, (used, pc) = now - since, L.W.roblox_memory()
        limit = min(float(self.S.get("restart_gb") or 1e9), 0.4 * pc if pc else 1e9)
        if int(age // 3600) != self._memory_said:
            self._memory_said = int(age // 3600)
            self.log.info(f"(Roblox uses {used:.1f} GB after {age / 3600:.1f} hours)")
        full = used >= limit and age >= self.MEMORY_REST
        if not full and age < hours * 3600:
            return False
        what = f"used {used:.1f} GB of memory after {age / 3600:.1f} hours" if used else f"was open for {age / 3600:.1f} hours"
        self.log.info(f"Roblox {what} - restarting it, so your PC's memory doesn't fill up")
        L.W.close_roblox()
        if L.W.roblox_open():                                 # (never open a second one next to it)
            self.log.info("   it didn't close - going on, and trying again in 30 min")
            self._next_age_look = time.time() + 1800
            return False
        self.event("info", "Restarting Roblox, so its memory doesn't fill up")
        self._lost("Roblox is restarting", f"It {what}. This keeps your PC's memory from filling up.")
        self._rest(3.0)                                       # (let it finish closing)
        self._bring_back()
        return True

    def _bring_back(self, reopen=True):
        """Roblox is closed: open the game, as often as it takes (reopen=False: wait until you do)."""
        self._helping, was = True, self._helping
        try:
            self._open_until_it_works(reopen)
        finally:
            self._helping = was

    def _open_until_it_works(self, reopen):
        began, tries = time.time(), 0
        while not L.W.roblox_open() or tries:
            self.check_stop()
            self.wait_if_paused()
            if not reopen:
                time.sleep(1.0)
                continue
            if tries:                                         # it didn't come up: 1, 2, 4 ... at most 10 minutes later
                wait = min(600, 60 * 2 ** (tries - 1))
                self.log.info(f"   the game didn't load - trying again in {wait // 60} min")
                if self._rest(wait, self._in_game):           # (you opened it yourself, or it was just slow)
                    break
            tries += 1
            if self._open_game():
                break
        self._same_account()
        mins = max(1, round((time.time() - began) / 60))
        self.log.info(f"   back in the game after {mins} min")
        self.event("info", "Roblox is open again")
        self._favs_open, self._park, self._tiles = False, None, None

    account = ("", "")                                      # (user number, name) the macro was started with

    def _same_account(self):
        """Roblox came back logged in as somebody else (another account was played on this PC): stop,
        so nothing is bought from the wrong account."""
        now = L.W.roblox_account()
        if not now[0] or not self.account[0] or now[0] == self.account[0]:
            return
        self.stop_reason = ("Roblox opened with a different account"
                            + (f" than {self.account[1]}" if self.account[1] else "") + " - stopped, nothing was bought from it. "
                            "Switch accounts in " + ("that Roblox" if self.S.get("own_roblox") is True else
                                                     "the Roblox app (Start menu)") + ", then press Start")
        self.event("bad", self.stop_reason)
        self.log.info("!! " + self.stop_reason)
        self.trouble = self.stopped = True
        raise Stop()

    def _rest(self, seconds, until=None) -> bool:
        end, look = time.time() + seconds, 0.0
        while time.time() < end:
            self.check_stop()
            if until and time.time() - look > 5:
                look = time.time()
                if until():
                    return True
            time.sleep(0.5)
        return False

    def _in_game(self) -> bool:
        if not L.W.roblox_open():
            return False
        img = self.screen.grab()
        return bool(self.visible("supercomputer_icon", img) or self.visible("terminal_open", img))

    def _open_game(self) -> bool:
        """Open Pet Simulator 99 and wait for its buttons. False: it didn't load."""
        import hidden as H
        big = L.W._ROBLOX["zoomed"]
        L.W.close_roblox()                                    # (a crash box, or a game that got stuck)
        L.W._ROBLOX["hwnd"] = None
        try:
            H.open_game(self.S.get("own_roblox") is True)
        except OSError as e:
            self.log.info(f"   Windows couldn't open Roblox ({e})")
            return False
        end, front = time.time() + self.LOAD_TIME, 0.0
        while time.time() < end:
            self._rest(1.0)
            if not L.W.roblox_open():
                continue
            if time.time() - front > 20:                      # in front, and as big as it was
                front = time.time()
                if big:
                    L.W.maximize_roblox()
                L.focus_roblox()
                self.screen._mon_t, self.screen._locks = 0.0, {}
            if self._in_game():
                self._rest(3.0)                               # (it is still putting windows and pets in place)
                return True
            btn = self._find_roblox_dialog("reconnect_button", self.screen.grab())
            if btn:
                L.click(*btn.center)
        if self.S.get("own_roblox") is True and H.in_room():
            import gameuser
            why = gameuser.state()[0]
            if why.startswith("failed"):
                self.log.info(f"   opening the separate Roblox {why}")
        return False

    def ensure_terminal(self):
        ok = self._reach_terminal()
        self._back()
        return ok

    def _reach_terminal(self):
        self.handle_closed()
        self.check_covered()
        img = self.screen.grab()
        self._check_unknown_popup(img)                  # a pop-up we don't know: never clicked; stops if it stays
        if self.visible("server_full", img):              # a leftover "Teleport Failed" in front: Ok it first
            self.log.info("   closing a leftover Roblox 'Teleport Failed' pop-up")
            self.click_if_visible("roblox_ok", img)
            self._wait_gone("server_full", 0.8)
            img = self.screen.grab()
        if self.answer_full_question(img=img):
            img = self.screen.grab()                     # (a leftover "Search for another one?": answered No)
        if self.visible("terminal_open", img):
            return True
        if self.answer_restore_question(img):
            img = self.screen.grab()
        if self.handle_disconnect(img):
            img = self.screen.grab()
        if self.visible("search_complete", img):
            # a "Teleport to server?" offer left over from an earlier search - decline it so we start clean
            self.log.info("   a teleport offer was still open - clicking No and starting the search again")
            self.click_if_visible("no_button", img)
            time.sleep(0.4)
            img = self.screen.grab()
            if self.visible("terminal_open", img):
                return True
        for n in ("dismiss_button", "back_button"):
            if self.click_if_visible(n, img):
                time.sleep(0.3)
                if self.visible("terminal_open"):
                    return True
        for attempt in range(2):
            if self.reopen_steps:
                self.close_windows()
                self.run_reopen_steps()
            else:
                self.navigate_to_terminal()
            if self.wait_for(["terminal_open"], 3)[1]:
                return True
        self.screen._locks = {}   # window may have been resized: re-learn UI sizes
        L.beep("Glass")
        self.log.info(">> Couldn't reach the Trade Terminal - trying again every 15 s (or open it yourself: the "
                      "macro continues as soon as it sees it).")
        self.event("warn", "Couldn't reach the Trade Terminal - retrying every 15 s")
        self._lost("I can't get to the Trading Terminal")
        retry_at = time.time() + 15
        while True:
            self.check_stop()
            if self.handle_closed() or self.handle_disconnect():
                return self._reach_terminal()
            if self.wait_for(["terminal_open"], 2)[1]:
                time.sleep(0.3)
                return True
            if time.time() >= retry_at:            # close whatever is in the way and take the usual route again
                self._check_unknown_popup(self.screen.grab())
                self.close_windows()
                self.navigate_to_terminal()
                retry_at = time.time() + 15

    def search(self, pet):
        """Click the pet in the terminal's Favourites. Returns (status, match): found/none/full/timeout."""
        self.ensure_terminal()
        if self.S["click_favourites_each_search"]:
            # after "Oops! Unable to locate item!" (or Server full) the terminal is still on Favourites:
            # don't click the star again - only when we don't know, or the pet's tile isn't there
            if not (self._favs_open and self._tiles and len(self._tiles) >= pet["tile"]):
                self.click_if_visible("favourites_button")
                time.sleep(self.S["search_settle"])
                self._favs_open = False
        # never click a tile unless the FAVOURITES tab is the selected one (a stray click on another tab - e.g.
        # Ultimates - would otherwise search whatever is on that tab; the game also remembers that tab next time)
        if not self.ensure_favourites_tab():
            self.log.info("   the Favourites tab isn't selected and couldn't be selected - not clicking any tile")
            self._tiles = None
            return "timeout", None
        reuse = self._favs_open
        self._favs_open = False
        if self.S["type_in_terminal_search"] and "search_box" in self.cal["points"]:
            L.click(*self.cal["points"]["search_box"])
            time.sleep(0.12)
            L.key_down(L.MOD)
            L.press("a", 0.02)
            L.key_up(L.MOD)
            for _ in range(len(pet["name"]) + 3):
                L.press("backspace", 0.005)
            L.type_text(pet["name"])
            time.sleep(self.S["search_settle"])

        target = self.favourite_tile(pet["tile"], reuse=reuse)
        if self.S["auto_order"] and self._tiles and len(self._tiles) != self._ordered:
            self.match_favourites()                    # first look, or a favourite was added / removed
            if pet.get("missing"):
                return "not in your Favourites", None
            target = self.favourite_tile(pet["tile"], reuse=True)
        if not target:
            self._tiles = None
            return "no_tile", None
        self._do(pet, "Searching")
        L.click(*target)
        name, m = self.wait_for(["yes_button", "no_listings", "server_full"], 2.5, region=self.dialog_region())
        if name is None and self._tile_untouched(pet["tile"], target):
            # no answer and nothing changed: the game missed the click (the mouse just hovers there) - again
            self.log.info("   the tile click was missed - clicking it again")
            L.click(*target, careful=True)
        if name is None:
            name, m = self.wait_for(["yes_button", "no_listings", "server_full"],
                                    max(1.0, self.S["result_timeout"] - 2.5), region=self.dialog_region())
        if name is None:                                   # one last look before giving up
            img = self.screen.grab()
            for n in ("yes_button", "no_listings", "server_full"):
                m = self.visible(n, img)
                if m:
                    name = n
                    break
        if name == "yes_button":
            if self.answer_full_question():                # "That server is closed or full! ..." -> No
                return "full", None
            # only ever the Yes! INSIDE the "Searching is complete! Teleport to server?" dialog - never another
            # Yes! on screen (e.g. a "Trade from @someone - Do you accept? Yes!/No" request at the top)
            tm = self.teleport_yes()
            if tm:
                return "found", tm
            if not self.visible("search_complete"):
                d = L.read_dialog(self.screen, self.screen.grab(), m)
                if d["kind"] == "full":                    # (that question, recognised by its words instead)
                    self.log.info("   the game asks if it should search another server - clicking No")
                    self.click_if_visible("no_button") or self.click_if_visible("close_button")
                    return "full", None
                if d["kind"] != "teleport":
                    self.log.info(f"   unexpected dialog: '{d['text']}' - closing it")
                    self.click_if_visible("no_button") or self.click_if_visible("close_button")
                    return "timeout", None
            return "found", m
        if name == "no_listings":
            self.click_if_visible("ok_button") or self.click_if_visible("close_button")
            self._wait_gone("no_listings")
            self._favs_open = True
            return "none", None
        if name == "server_full":
            self.click_if_visible("roblox_ok")
            self._wait_gone("server_full")
            self._favs_open = True
            self.answer_full_question(3.0)                 # the game's "Search for another one?" follows: No
            return "full", None
        self._tiles = None                         # nothing happened: look for the tiles again next time
        return "timeout", None

    def _wait_gone(self, name, timeout=0.6):
        """Wait (briefly) until a dialog has closed, so the next click doesn't land on it."""
        end = time.time() + timeout
        quick = name not in self.ROBLOX_DIALOGS and name in self.__dict__.get("_seen", {})
        # (a pop-up doesn't move: not where it was = gone)
        while time.time() < end and self.visible(name, quick_only=quick):
            time.sleep(0.03)

    # ------------------------------------------------------------------ booth
    def join_and_open_booth(self, yes_match):
        """Click Yes! -> (black loading screen) -> at the booth: wait for the E prompt, press E."""
        L.click(*yes_match.center)
        self._mouse_out_of_the_way()
        end = time.time() + self.S["teleport_timeout"]
        start, last_press, last_dc = time.time(), 0.0, 0.0
        yes_at, yes_tries = time.time(), 1
        while time.time() < end:
            self.check_stop()
            img = self.screen.grab()
            # the "Teleport to server?" question is still there a moment later: the click on Yes! didn't count
            if time.time() - yes_at > 2.0 and yes_tries < 4 and self.visible("search_complete", img):
                again = self.teleport_yes(0.5)
                if again:
                    self.log.info("   Yes! didn't register - clicking it again")
                    L.click(*again.center, careful=True)
                    self._mouse_out_of_the_way()
                    yes_at, yes_tries = time.time(), yes_tries + 1
                    end = max(end, time.time() + self.S["teleport_timeout"])
                    continue
            if self.visible("server_full", img):           # Roblox "Teleport Failed - Server is full"
                time.sleep(0.2)
                self.click_if_visible("roblox_ok") or self.click_if_visible("roblox_ok")
                self._wait_gone("server_full", 0.5)
                self._favs_open = True                       # still on the terminal's Favourites
                self.answer_full_question(3.0)               # then the game asks "Search for another one?": No
                return "full"
            if self.answer_full_question(img=img):           # (the question on its own, without Roblox's box)
                return "full"
            if self.visible("item_gone", img):              # "Item is no longer available here ... re-search?"
                self.click_if_visible("no_button", img) or self.click_if_visible("close_button", img)
                time.sleep(0.4)
                return "gone"
            if self.visible("booth_open", img):
                return "open"                               # straight on to the search box
            if last_press and self.answer_restore_question(img):      # (the seller left as E was pressed)
                return "gone"
            if time.time() - last_dc >= 1.0:                # Roblox "Disconnected" while teleporting
                last_dc = time.time()
                if self.handle_disconnect(img):
                    return "disconnected"
            if time.time() - start < self.S["teleport_min_wait"]:
                time.sleep(0.2)                              # still loading - just keep watching
                continue
            if self.visible("interact_prompt", img) or time.time() - last_press > 1.0:
                # (also pressed when the prompt can't be seen: another player's label can cover it)
                self._mouse_out_of_the_way()
                L.press(self.S["interact_key"])
                last_press = time.time()
                time.sleep(0.2)
            else:
                time.sleep(0.15)
        return "no_booth"

    def _mouse_out_of_the_way(self):
        """Mouse up near the top of the game, away from the players: you arrive at the booth in the middle of
        the screen, and a player standing on you shows a "Double click for profile" label when the mouse is
        over them - right on top of the E prompt. (Not the top-left corner: that's the stop gesture.)"""
        w, h = self.screen.mon["width"], self.screen.mon["height"]          # (points)
        L.move_to(w * 0.75, h * 0.07, wiggle=2)

    # ---- booth scanning -----------------------------------------------------
    def park_spot(self):
        """Where the mouse rests in a booth: on the search box, or else on the window's X (only resting, no click).
        Both are solid parts of the window. Not on the title / booth sign: they stick out over the game world, and an
        item in a booth BEHIND the window then opens its own info panel, right on top of the first tiles."""
        img = self.screen.grab()
        for name in ("booth_search", "close_button"):
            m = self.visible(name, img)
            if m:
                return m.center
        sign = self.visible("booth_open", img)
        return sign.center if sign else None

    def park_on_x(self):
        """Something still covers the tiles: rest on the window's X instead."""
        m = self.visible("close_button")
        if m:
            self._park = m.center
            L.move_to(*self._park, wiggle=2)

    def park_mouse(self):
        """Move the pointer off the tiles so no hover panel covers the grid."""
        spot = self._park or self.park_spot()
        if spot:
            self._park = spot
            L.move_to(*spot, wiggle=2)

    def clean_frame(self, timeout=0.8):
        """Park the mouse and return a screenshot with no hover panel on it (or None)."""
        self.park_mouse()
        end = time.time() + timeout
        while True:
            img = self.screen.grab()
            if L.find_tooltip(img) is None:
                return img
            if time.time() >= end:
                return None
            time.sleep(0.04)

    def _slot_spots(self):
        """Where the listings' price tags are right now (rounded), to notice when the booth changes."""
        _, slots = self.scan_booth(read_prices=False)
        return sorted((round(d.x / 4), round(d.y / 4)) for _, _, d in slots)

    def scan_booth(self, read_prices=True):
        """Every listing in the booth: [(price|None, text, diamond_match)], plus the screenshot."""
        img = self.screen.grab()
        top = 0
        s = self.visible("booth_search", img) or self.visible("booth_open", img)
        if s:
            top = s.y + s.h * 0.5
        hits = self.screen.find_auto(self.tpl("price_diamond"), img, self.S["diamond_threshold"],
                                     max_hits=120, speed=0.6)
        slots = []
        for d in hits:
            if d.y < top:
                continue
            crop = self.screen.crop_points(img, L.grid_price_region(d)) if read_prices else None
            text, price = L.FONT.read(crop) if read_prices else ("", None)
            if read_prices and price is None:
                self._save_unreadable_price(crop, text)
            slots.append((price, text, d))
        slots = L.reading_order(slots, lambda t: (t[2].x, t[2].y, 2 * t[2].h))      # (a new row: a tag's height lower)
        return img, slots

    def _save_unreadable_price(self, crop, text):
        """Keep the last few price tags it couldn't read (logs/unreadable_prices/), to teach the reader."""
        try:
            folder = os.path.join(L.LOG_DIR, "unreadable_prices")
            os.makedirs(folder, exist_ok=True)
            n = self.__dict__.get("_unread_n", 0) % 40
            self._unread_n = n + 1
            safe = "".join(c if c.isalnum() or c in ".-" else "_" for c in (text or "blank"))[:12]
            for old in [f for f in os.listdir(folder) if f.startswith(f"{n:02d}_")]:
                os.remove(os.path.join(folder, old))
            cv2.imwrite(os.path.join(folder, f"{n:02d}_{safe}.png"), crop)
        except Exception:
            pass

    def tile_point(self, d):
        ox, oy = self.S["tile_from_diamond"]
        return d.x + d.w * (0.5 + ox), d.y + d.h * (0.5 + oy)

    def tile_box_px(self, d):
        """The tile above a price tag, (x, y, size) in screen pixels (snapped to the frame by the recogniser)."""
        sc = self.screen.scale
        return tuple(v * sc for v in L.booth_tile_box(d))

    def identify_tile(self, img, d, pet=None):
        """The recogniser's reading of the tile above this price tag (None on error)."""
        tier = "Titanic" if pet and pet["name"].lower().startswith("titanic ") else "Gargantuan"
        try:
            r = self.rec.identify(img, self.tile_box_px(d), tier)
        except Exception as e:
            self.log.info(f"   recogniser error: {e}")
            return None
        try:
            b = r["box"]
            cv2.imwrite(os.path.join(L.LOG_DIR, "last_recognizer_tile.png"),
                        img[max(0, b["y"]):b["y"] + b["size"], max(0, b["x"]):b["x"] + b["size"]])
        except Exception:
            pass
        return r if r.get("name") or r.get("status") else None

    def tile_crop(self, img, d):
        cx, cy = self.tile_point(d)
        w, h = d.w * 3.7, d.h * 4.6
        return self.screen.crop_points(img, (cx - w / 2, cy - h / 2, w, h))

    def hover_and_read(self, x, y):
        """Hover a tile, wait for the info panel, read it twice; both reads must agree."""
        L.move_to(x, y, wiggle=3)
        near = (x * self.screen.scale, y * self.screen.scale)
        t0 = time.time()
        end = t0 + self.S["tooltip_timeout"]
        reads, prev_box = [], None
        old = self.__dict__.get("_last_tip_box")        # the previous tile's panel (it can linger a moment)

        def agree(a, b):
            return (L.name_matches(a["name"], b["name"]) or L.name_matches(b["name"], a["name"])) \
                and a["variants"] == b["variants"] and a["unknown_tags"] == b["unknown_tags"]

        while time.time() < end:
            self.check_stop()
            img = self.screen.grab()
            box = L.find_tooltip(img, near)
            # the panel fades / pops in: read it only once it is the same size in the same place twice in a row
            steady = box is not None and prev_box is not None and \
                all(abs(p - q) <= 3 for p, q in zip(box, prev_box))
            prev_box = box
            if steady and old and time.time() - t0 < 1.0 and all(abs(p - q) <= 3 for p, q in zip(box, old)):
                steady = False                  # still the LAST tile's panel: a new one shows up elsewhere
            if not steady:
                time.sleep(0.04)
                continue
            bx, by, bw, bh = box
            self._last_tip_box = box
            info = L.read_tooltip(img[by:by + bh, bx:bx + bw])
            if not info:
                continue
            if not reads:
                cv2.imwrite(os.path.join(L.LOG_DIR, "last_tooltip.png"), img[by:by + bh, bx:bx + bw])
            # two separate reads must agree (any two of them, so one bad read doesn't throw the tile away)
            for r in reads:
                if agree(r, info):
                    return r
            reads.append(info)
        return None

    def external_ok(self, img, d, pet):
        fn = self.external
        if not fn:
            return True, ""
        try:
            r = fn(self.tile_crop(img, d), dict(pet))
        except Exception as e:
            return False, f"external check error: {e}"
        if isinstance(r, tuple):
            name, variant = r[0], (r[1] if len(r) > 1 else "normal")
            ok = L.norm_name(str(name)) == L.norm_name(pet["name"]) and str(variant).lower() == pet["variant"]
            return ok, f"external says {name} / {variant}"
        return bool(r), "external check rejected" if not r else ""

    def rec_for_slot(self, found, d):
        """The recogniser's reading for the tile above this price (boxes are in pixels)."""
        tx, ty = self.tile_point(d)
        px, py = tx * self.screen.scale, ty * self.screen.scale
        best = None
        for r in found:
            b = r["box"]
            cx, cy = b["x"] + b["size"] / 2, b["y"] + b["size"] / 2
            dist = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
            if dist < 0.6 * b["size"] and (best is None or dist < best[0]):
                best = (dist, r)
        return best[1] if best else None

    @staticmethod
    def _rival(r, pet) -> bool:
        """Does this pet's picture fit the tile just as well as the one the recogniser named?"""
        return L.norm_name(pet["name"]) in {L.norm_name(n) for n in r.get("rivals") or []}

    def recognizer_agrees(self, r, pet):
        if not r:
            return False, "it couldn't find a pet box there"
        if r["status"] == "other_tier":
            return False, f"it sees a {r['tier']} crown there"
        if r["status"] != "ok":
            return False, f"unsure ({r['status']}: {r['name']})"
        if L.norm_name(r["name"]) != L.norm_name(pet["name"]):
            # golden look-alikes (Easter / Keyboard / Pineapple Cat ...) have the same picture: no icon can tell them
            # apart, and the hover panel has already read this pet's exact name
            if not (r.get("variant") == "golden" and self._rival(r, pet)):
                return False, f"it reads {r['name']}"
        if self.S["recognizer_checks_variant"]:
            if r["variant"] != pet["variant"] or (pet["shiny"] != "any" and bool(r["shiny"]) != pet["shiny"]):
                return False, f"it reads {r['variant']}{' shiny' if r['shiny'] else ''}"
        return True, "agrees"

    def close_prompt(self):
        self.click_if_visible("prompt_close")
        time.sleep(0.15)

    MAX_IN_ONE_BOOTH = 60          # (a stop for the loop below, far more than a booth holds)

    def shop_all(self, pet):
        """Buy the pet in this booth, then every other listing of it at or under the max price. Each one goes through
        all the same checks as the first. -> (result, how many were bought)"""
        result, n = self.shop(pet), 0
        while result == "bought":
            n += 1
            if not self.S["buy_all"] or n >= self.MAX_IN_ONE_BOOTH or (pet["max_buys"] and pet["bought"] >= pet["max_buys"]):
                break
            state = self.booth_again()
            if not state:
                self.log.info("   (the booth didn't come back after the purchase - moving on)")
                break
            self.log.info(f"   checking this booth for another {pet['name']}")
            self._do(pet, "Looking for another one")
            # still open: its search is still on this pet. Opened again: search it again
            more = self.shop(pet, again=state == "open")
            if more in ("bought", "budget"):
                result = more
                continue
            break                                        # nothing left at the right price (or it wasn't clear): done
        return result, n

    def booth_again(self):
        """After a purchase the booth window comes back by itself ("open"), or it closed and we are still standing at
        the booth: press E ("reopened"). None if neither happens.
        E is also pressed when its prompt can't be seen, as on arrival: another player's label can cover it (without
        this, 8 of 13 booths weren't looked at again)."""
        end, pressed = time.time() + 6.0, 0.0
        start = time.time()
        while time.time() < end:
            self.check_stop()
            img = self.screen.grab()
            if self.visible("booth_open", img):
                time.sleep(0.3)                          # (the sold listing goes away)
                return "reopened" if pressed else "open"
            if self.visible("purchase_success", img):    # the Ok! click didn't count
                self.click_if_visible("ok_button", img)
            elif pressed and self.answer_restore_question(img):      # (the seller left: E took the empty booth)
                return None
            elif time.time() - start > 0.8 and time.time() - pressed > 1.2 \
                    and (time.time() - start > 1.6 or self.visible("interact_prompt", img)):
                self._mouse_out_of_the_way()
                L.press(self.S["interact_key"])
                pressed = time.time()
            time.sleep(0.15)
        try:                       # for diagnosis (one picture, always the last time)
            cv2.imwrite(os.path.join(L.LOG_DIR, "booth_not_back.png"), self.screen.grab())
        except Exception:
            pass
        return None

    _maybe = None                    # (pet, price) of a listing that fits, while it is being bought

    def shop(self, pet, again=False):
        """again: the booth is still open and searched from the purchase just before."""
        self._maybe, result, self._moved = None, None, []
        try:
            for _ in range(self.LOOKS):
                result = self._shop(pet, again)
                if result != "moved":
                    break
                # sellers change their prices while you look: read the whole booth again, with the prices of now (the
                # booth is still open and searched). Every check is made again, too.
                self.log.info("   the booth changed - looking at it again")
                again = True
            else:
                result = "too_expensive"
            return result
        finally:
            if self._maybe and result != "bought":     # it fitted, but wasn't bought (sold, unclear, dry run ...)
                self._price_seen(*self._maybe)
            self._maybe = None

    LOOKS, SAME_SPOT = 8, 3          # looks at one booth when its prices keep moving; so often for the same place in it
    _moved = ()                      # where in the booth a price moved, (x, y) each time

    def _it_moved(self, d) -> str:
        self._moved = [*self._moved, (d.x, d.y)]
        return "moved"

    def _shop(self, pet, again=False):
        self._park = None
        # 1) filter the booth to this pet with the booth's own search bar
        if self.S["use_booth_search"] and not again:
            _, m = self.wait_for(["booth_search"], 1.5)      # (waits until the booth has stopped opening)
            if m:
                self._park = m.center             # the mouse stays here (once a name is typed, the box looks different)
                for attempt in range(2):
                    before = self._slot_spots()
                    L.click(*m.center)
                    time.sleep(0.12)              # let Roblox put the cursor in the box before typing
                    if not (self.S["booth_paste"] and L.paste_text(pet["name"])):
                        L.type_text(pet["name"], interval=self.S["type_interval"])
                    time.sleep(self.S["booth_search_settle"])
                    # the booth filters a moment after typing: wait until its listings change (or ~1.5 s if they
                    # don't - e.g. the booth only has this pet), so the prices aren't read from the unfiltered booth
                    end_f = time.time() + 1.5
                    changed = not before
                    while not changed and time.time() < end_f:
                        self.check_stop()
                        changed = self._slot_spots() != before
                        if not changed:
                            time.sleep(0.1)
                    # nothing changed and the box still shows its grey "Search": the name never got in
                    m2 = None if changed or attempt else self.visible("booth_search")
                    if not m2:
                        break
                    self.log.info("   the booth's search box is still empty - typing the name again")
                    m = m2
                self.log.info(f"   booth search: {pet['name']}")
            else:
                self.log.info("   (booth search bar not seen - checking every listing; picture saved as "
                              "logs/no_booth_search.png)")
                try:
                    cv2.imwrite(os.path.join(L.LOG_DIR, "no_booth_search.png"), self.screen.grab())
                except Exception:
                    pass
        self.park_mouse()

        # 2) read every asking price under the tiles
        end = time.time() + (min(1.5, self.S["booth_load_wait"]) if again else self.S["booth_load_wait"])
        other_spot_at = time.time() + 0.4 * self.S["booth_load_wait"]
        last = None
        while True:
            if other_spot_at and time.time() > other_spot_at:      # nothing (clear) seen so far: maybe a panel is in the way
                other_spot_at = None
                self.park_on_x()
                time.sleep(0.1)
            img, slots = self.scan_booth()
            if slots:
                # the booth may still be opening: the price tags must be in the same places a moment later
                time.sleep(self.SETTLE_GAP)
                img2, slots2 = self.scan_booth()
                if len(slots2) == len(slots) and all(self._same_spot(a[2], b[2]) for a, b in zip(slots, slots2)):
                    img, slots = img2, slots2
                    break
                last = (img2, slots2) if slots2 else (img, slots)
                slots = []
            if time.time() >= end:
                if last:                  # never agreed twice in time (e.g. a tag read once, missed once)
                    img, slots = last
                break
            time.sleep(0.15)
        if not slots and again:
            return "not_in_booth"      # (that was the last one)
        if not slots:
            try:                       # for diagnosis: what the booth looked like when nothing was found
                cv2.imwrite(os.path.join(L.LOG_DIR, "not_in_booth.png"), self.screen.grab())
            except Exception:
                pass
            return "not_in_booth"
        if any(p is not None for p, _t, _d in slots):
            self._read_price()
        self.log.info("   listings: " + ", ".join(t if p is not None else f"{t or '?'}(unreadable)"
                                                    for p, t, _ in slots[:12]))
        cands = sorted([s for s in slots if s[0] is not None and s[0] <= pet["max_price"]      # (not one that never holds still)
                        and sum(abs(x - s[2].x) < s[2].w and abs(y - s[2].y) < s[2].h for x, y in self._moved) < self.SAME_SPOT],
                       key=lambda s: (s[0], s[2].y, s[2].x))
        if not cands:
            self.see_prices(pet, slots)
            return "too_expensive"
        check = bool(self.rec and pet.get("recognizer"))     # the picture check is switched on per pet
        if check and not self.S["dry_run"]:
            # live: skip tiles the recogniser is SURE are another pet (saves hovering them).
            # dry run: don't filter - the recogniser is being TESTED on the pet the macro picks.
            def surely_other(r):
                return bool(r) and r.get("status") == "ok" and L.norm_name(r["name"]) != L.norm_name(pet["name"]) \
                    and not self._rival(r, pet)          # (a look-alike: hover it, the panel says its name)
            cands = [c for c in cands if not surely_other(self.identify_tile(img, c[2], pet))]
            if not cands:
                return "not_in_booth"

        # 3) cheapest first: hover -> tooltip must say exactly this pet + variant
        for price, text, d in cands[:self.S["max_hovers"]]:
            self.check_stop()
            tx, ty = self.tile_point(d)
            info = self.hover_and_read(tx, ty)
            if info is None:           # no panel came (or it couldn't be read): off the tile and onto it once more
                self.park_mouse()
                time.sleep(0.3)
                info = self.hover_and_read(tx, ty)
            ok, why = L.tooltip_matches(info, pet)
            if not ok:
                self.log.info(f"   {text}: not it ({why})")
                continue
            pet.setdefault("price_is_it", {})[price] = True
            self._maybe = (pet, price)                 # (skipped, unless it is bought in a moment)
            ok, why = self.external_ok(img, d, pet)
            if not ok:
                self.log.info(f"   {text}: {why}")
                continue
            # 4) mouse off the tile, wait for the hover panel to go: a clean look at the tile and its price
            fresh = self.clean_frame()
            if fresh is None:
                self.log.info("   hover panel won't close - skip")
                continue
            if check:
                r = self.identify_tile(fresh, d, pet)
                ok, why = self.recognizer_agrees(r, pet)
                r = r or {}
                seen = f"{r.get('name') or 'nothing'} ({r.get('status', '-')}, {r.get('score', 0):.2f})"
                if ok:
                    self.log.info(f"   recogniser check PASSED for {pet['name']} - it sees {seen}")
                    L.notify("Recognizer check passed ✓", f"{pet['name']} at {text}: it sees {seen}", "Glass")
                else:
                    self.log.info(f"   recogniser check FAILED for {pet['name']}: {why}"
                                  + (" (dry run: carrying on anyway)" if self.S["dry_run"] else " - skip"))
                    L.notify("Recognizer check FAILED ✗", f"{pet['name']} at {text}: {why}", "Basso")
                    self.event("warn", f"Recognizer check failed for {pet['name']} at {text}: {why}")
                    if not self.S["dry_run"]:
                        continue

            # re-read that price on the clean frame; must be identical
            hits = [h for h in self.screen.find_auto(self.tpl("price_diamond"), fresh, self.S["diamond_threshold"],
                                                     max_hits=120, speed=0.6)
                    if abs(h.x - d.x) < d.w / 2 and abs(h.y - d.y) < d.h / 2]
            if not hits:
                self.log.info("   listing vanished (sold?)")
                return self._it_moved(d)
            _, p2 = L.FONT.read(self.screen.crop_points(fresh, L.grid_price_region(hits[0])))
            if p2 != price:
                self.log.info(f"   price changed/unclear on re-read ({text} before, {L.fmt_price(p2)} now)")
                return self._it_moved(d)
            if self.max_total and self.spent + price > self.max_total:
                self.log.info(f"   {L.fmt_price(price)} would pass max_total_spend - skip")
                return "budget"

            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            label = f"{pet['name']} [{pet['variant']}{', shiny' if pet['shiny'] is True else ''}]"

            # 5) select the tile -> the green price button appears at the bottom
            L.click(tx, ty)
            self.park_mouse()           # the hover panel would cover the green button
            _, btn = self.wait_for(["buy_button"], 1.5)
            if not btn:                 # the click didn't count (it happens): select the tile once more
                L.click(tx, ty)
                self.park_mouse()
                _, btn = self.wait_for(["buy_button"], self.S["prompt_timeout"])
            if not btn:
                self.log.info("   price button didn't appear")
                continue
            for _ in range(4):         # (it pops in: a picture from the middle of that can read as another price)
                btn_text, btn_price = L.FONT.read(self.screen.crop_points(
                    self.screen.grab(), (btn.x + btn.w * 0.95, btn.y, btn.w * 2.4, btn.h)))
                if btn_price is None or btn_price == price:
                    break
                time.sleep(0.2)
                btn = self.visible("buy_button") or btn
            if btn_price is not None and btn_price != price:
                self.log.info(f"   button says {btn_text}, tile said {text}")
                return self._it_moved(d)

            # 6) "Purchase this item for 24,000,000 diamonds?" - the exact price, read before anything is paid
            L.click(*btn.center)
            _, yes = self.wait_for(["yes_button"], 1.5)
            if not yes:                 # the click didn't count: the green button is still there - press it again
                again = self.visible("buy_button")
                if again:
                    L.click(*again.center, careful=True)
                    _, yes = self.wait_for(["yes_button"], self.S["prompt_timeout"])
            if not yes:
                self.log.info("   confirmation didn't appear")
                continue
            shot = self.screen.grab()
            dlg = L.read_dialog(self.screen, shot, yes)
            exact = dlg["price"]
            ok = (dlg["kind"] == "purchase" and exact is not None and exact <= pet["max_price"]
                  and abs(exact - price) <= 0.02 * price)
            if not ok:
                self.log.info(f"   confirmation reads '{dlg['text']}' -> {L.fmt_price(exact)}; "
                              f"tile {text}, max {L.fmt_price(pet['max_price'])} - NO")
                self.click_if_visible("no_button") or self.click_if_visible("close_button")
                time.sleep(0.4)                          # (the booth comes back)
                return self._it_moved(d)
            if self.max_total and self.spent + exact > self.max_total:
                self.log.info(f"   {L.fmt_price(exact)} would pass max_total_spend - NO")
                self.click_if_visible("no_button") or self.click_if_visible("close_button")
                return "budget"
            if self.S["dry_run"]:
                self.log.info(f"   ✅ DRY RUN — WOULD HAVE BOUGHT {label} for {exact:,} diamonds "
                              f"(max {L.fmt_price(pet['max_price'])}; hover panel: {info['name']} / {info['tags'] or 'no variant tag'}). "
                              f"Clicking No instead.")
                shot_path = os.path.join(L.LOG_DIR, "purchases", f"{stamp}_DRY_{L.slug(pet['name'])}.png")
                cv2.imwrite(shot_path, shot)
                self.event("would", f"Would have bought {label} for {L.fmt_price(exact)} (dry run)")
                L.notify("Dry run: WOULD HAVE BOUGHT", f"{label} for {L.fmt_price(exact)} "
                         f"(max {L.fmt_price(pet['max_price'])})", "Hero", image=shot_path,
                         ping=bool(self.S.get("discord_ping_dry_run") and pet.get("ping", True)))
                self._do(pet, f"Would buy for {L.fmt_price(exact)}", "good")
                self.click_if_visible("no_button") or self.click_if_visible("close_button")
                return "dry_run"

            L.click(*yes.center)
            self._do(pet, f"Buying for {L.fmt_price(exact)}")
            _, done = self.wait_for(["purchase_success"], 2.5)
            if not done:
                # Still the SAME question, for the SAME price, 2.5 s later? Then the click on Yes! didn't count
                # (an accepted click closes it straight away) - press Yes! once more. Anything else: don't touch.
                shot2 = self.screen.grab()
                y2 = self.visible("yes_button", shot2)
                d2 = L.read_dialog(self.screen, shot2, y2) if y2 else None
                if d2 and d2["kind"] == "purchase" and d2["price"] == exact:
                    self.log.info("   Yes! didn't register - clicking it again (same purchase, same price)")
                    L.click(*y2.center, careful=True)
                _, done = self.wait_for(["purchase_success"], self.S["purchase_timeout"])
            if not done:
                self.log.info("   no 'Purchase successful!' seen - not counting it (check the game)")
                L.notify("Pressed Yes! but saw no confirmation", f"{label} for {L.fmt_price(exact)} - check your "
                         "inventory (someone else may have been faster)", "Basso")          # (no ping)
                self.close_windows()
                return "unknown"
            shot_path = None
            if self.S["save_purchase_screenshots"]:
                shot_path = os.path.join(L.LOG_DIR, "purchases", f"{stamp}_{L.slug(pet['name'])}.png")
                cv2.imwrite(shot_path, self.screen.grab())
            self.click_if_visible("ok_button") or self.click_if_visible("close_button")
            pet["bought"] += 1
            self._bought_here = True
            if self._held and self._held[0] is pet:
                self._held = None                        # (it got its "bought" ping: no "found" ping as well)
            self.spent += exact
            self._stat("bought")
            self._stat("spent", exact)
            self.event("buy", f"Bought {label} for {L.fmt_price(exact)}")
            self._do(pet, f"Bought for {L.fmt_price(exact)}", "good")
            with open(os.path.join(L.LOG_DIR, "purchases.csv"), "a", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow([datetime.now().isoformat(timespec="seconds"), pet["name"],
                                        pet["variant"], pet["shiny"], exact])
            self.log.info(f"   BOUGHT {label} for {exact:,}  (total spent {L.fmt_price(self.spent)})")
            L.notify("PS99 Sniper bought a pet", f"{label} for {L.fmt_price(exact)} "
                     f"(total spent {L.fmt_price(self.spent)})", "Hero", image=shot_path, ping=bool(pet.get("ping", True)))
            L.beep("Hero")
            return "bought"
        if not self._maybe:          # the cheap ones were all another variant: is this one here above the max price?
            self.see_prices(pet, [s for s in slots if s[0] is not None and s[0] > pet["max_price"]])
        return "too_expensive"

    FOUND_AGAIN_AFTER = 3600       # seconds a listing must be out of sight before it's reported a second time

    prices = None                    # prices.Prices, while the macro runs

    def _price_seen(self, pet, price):
        """For "Cheapest" in the window and /status: this pet and variant was listed at this price and not bought."""
        if self.prices is not None:
            import prices
            pet.setdefault("price_is_it", {})[price] = True
            pet["lowest_now"] = min(price, pet.get("lowest_now") or price)
            self.prices.seen(prices.key(pet["name"], pet["variant"], pet["shiny"] is True), price)

    NOT_IT_TIMES, NOT_IT_REST = 3, 600       # this often another pet: look again after so many seconds

    def see_prices(self, pet, slots):
        """Nothing here was cheap enough: remember the lowest price of this pet. Another variant can be in the same
        booth, so a price that is new for this pet is checked once with its hover panel."""
        slots = sorted((s for s in slots if s[0] is not None), key=lambda s: (s[0], s[2].y, s[2].x))
        if self.prices is None or not slots or len(slots) > 6:         # (> 6: the booth's search didn't filter)
            return
        known, hovered = pet.setdefault("price_is_it", {}), 0
        wrong = pet.setdefault("price_not_it", {})     # price -> [times in a row its panel said another pet, when]
        for k in [k for k, w in wrong.items() if time.time() - w[1] > self.FOUND_AGAIN_AFTER]:
            del wrong[k]
        for price, _text, d in slots:
            w = wrong.get(price)
            if price not in known and w and w[0] >= self.NOT_IT_TIMES and time.time() - w[1] < self.NOT_IT_REST:
                continue                                       # (another variant at this price)
            new = price not in known
            if new:
                if hovered == 3:
                    break
                hovered += 1
                self.check_stop()
                info = self.hover_and_read(*self.tile_point(d))
                if info is None:                                  # (couldn't be read: another time)
                    continue
                ok, why = L.tooltip_matches(info, pet)
                if ok:
                    known[price] = True
                    wrong.pop(price, None)
                else:                                          # (one bad reading must not count for the whole session)
                    wrong[price] = [(w[0] if w else 0) + 1, time.time()]
                    self.log.info(f"   {_text}: not counted for Cheapest ({why})")
            if known.get(price):
                self._price_seen(pet, price)
                hovered += self.report_near(pet, price, d, new)
                break
        if hovered:
            self.clean_frame()

    FULL_TRIES = 3                   # full servers in a row on the first visit before the next pet
    _bought_here = False             # something was bought in this booth
    _held = None                     # (pet, text, picture): a "found" ping that waits for the second visit

    def _send_held(self):
        held, self._held = self._held, None
        if held:
            L.notify("Pet found", held[1], "Glass", image=held[2], ping="found")

    def report_near(self, pet, price, d, panel_open) -> bool:
        """"Ping if close": this pet is listed at most ping_near % above its max price. Once per price, like "Ping if
        found" (which already says it for every price). panel_open: its hover panel was read a moment ago.
        True if the mouse went over a tile."""
        top, limit = pet["max_price"], pet.get("ping_near") or 0
        if not limit or pet.get("ping_found") or self._bought_here or not top < price <= top * (1 + limit / 100):
            return False
        now, seen = time.time(), pet.setdefault("near_at", {})
        for k in [k for k, t in seen.items() if now - t > self.FOUND_AGAIN_AFTER]:
            del seen[k]
        if price in seen:                              # (still the same listing)
            seen[price] = now
            return False
        if not panel_open and not L.tooltip_matches(self.hover_and_read(*self.tile_point(d)), pet)[0]:
            return True                                # (another variant at the same price, or not readable this time)
        seen[price] = now
        shot = os.path.join(L.LOG_DIR, "last_near.png")
        cv2.imwrite(shot, self.screen.grab())
        over = max(0.1, round((price / top - 1) * 100, 1))
        text = (f"{pet['name']} ({'shiny' if pet['shiny'] is True else pet['variant']}) for {L.fmt_price(price)}, "
                f"{over:g}% over your max of {L.fmt_price(top)}")
        self.log.info(f"   ping if close: {text}")
        self.event("seen", f"Close: {text}")
        import discord_bot as B
        import prices
        key = prices.key(pet["name"], pet["variant"], pet["shiny"] is True)
        L.notify("Pet close to your price", text, "Glass", image=shot, ping="found",
                 buttons=B.buy_button(price, L.fmt_price(price), key))
        return True

    # ---- the Buy button under that ping: go back and buy it, although it is over the max price ----
    # The terminal doesn't offer a listing while you are in its server ("Unable to locate item!" in more than 90% of such
    # searches), nor for about a minute afterwards. So when the pet isn't listed, another pet gets a normal turn first:
    # that leads to another server.
    BUY_SERVERS, BUY_FULL, BUY_GONE = 8, 12, 300.0       # booths; a full server in a row; s without being listed
    orders = ()                     # {"key", "price", "finish", "servers", "full", "last", "away": other pets first, "seen"}

    def order(self, key, price, who, finish) -> str:
        """The button was pressed. -> "" or why it can't be done"""
        import prices
        if not any(prices.key(p["name"], p["variant"], p["shiny"] is True) == key for p in self.pets):
            return "That pet isn't switched on in the macro any more."
        if self.stopped:
            return "The macro is stopping."
        if any(o["key"] == key for o in self.orders):
            return "I'm already going back for that pet."
        self.log.info(f"Buy pressed by {who} (Discord): {key.split('|')[0].title()} for up to {L.fmt_price(price)}")
        self.event("info", f"Buy pressed in Discord: up to {L.fmt_price(price)}")
        self.orders = [*self.orders, {"key": key, "price": price, "finish": finish, "servers": 0, "full": 0, "last": "",
                                      "away": False, "seen": time.time()}]
        return ""

    def _end_order(self, o, ok, text="", again=True):
        import prices
        self.orders = [x for x in self.orders if x is not o]
        for p in self.pets:                                  # (listed at that price again: worth a new ping, with its button)
            if prices.key(p["name"], p["variant"], p["shiny"] is True) == o["key"]:
                p.get("near_at", {}).pop(o["price"], None)
        if not ok:
            self.log.info(f"   buying failed: {text}")
            self.event("bad", f"Buying failed: {text}")
        o["finish"](ok, text, again)

    def _ordered_now(self, pet) -> bool:
        import prices
        return bool(self.orders) and any(o["key"] == prices.key(pet["name"], pet["variant"], pet["shiny"] is True)
                                         for o in self.orders)

    def _do_orders(self):
        """Before every turn: the way back for each order. It is over, or it needs a turn of another pet first."""
        import prices
        for o in self.orders:
            pet = next(p for p in self.pets if prices.key(p["name"], p["variant"], p["shiny"] is True) == o["key"])
            pet.setdefault("price_is_it", {})
            # a tag shows 5.25b for 5,254,000,000, too: up to one step of its third digit is still "5.25b"
            cap = o["price"] + 10 ** max(0, len(str(o["price"])) - 3) - 1
            wanted = {**pet, "max_price": max(cap, pet["max_price"]), "ping_near": 0, "ping_found": False}
            self._count_time(pet)
            try:
                self._go_back(o, wanted)
            finally:
                pet["bought"] = wanted["bought"]
            self._count_time(None)

    def _go_back(self, o, pet):
        """Search the pet. Every booth it leads to is checked; the first one at or under the price is bought, once.
        (After the stuck alarm it goes on where it was: the counts are in the order.)"""
        asked, o["away"] = L.fmt_price(o["price"]), False
        while True:
            if o["servers"] >= self.BUY_SERVERS:
                return self._end_order(o, False, f"I checked {self.BUY_SERVERS} servers and didn't find it for {asked} or less. {o['last']}")
            if o["full"] >= self.BUY_FULL:
                return self._end_order(o, False, f"The seller's server was full {self.BUY_FULL} times in a row.")
            if time.time() - o["seen"] >= self.BUY_GONE:
                return self._end_order(o, False, f"It hasn't been listed for {round(self.BUY_GONE / 60)} minutes, so it's most "
                                                 f"likely sold. {o['last']}".strip())
            self.check_stop()
            if self.paused:
                return self._end_order(o, False, "The macro was paused.")
            self._do(pet, "Going back to buy it")
            status, m = self.search(pet)
            if status in ("found", "none", "full"):
                self._answered()
            self.log.info(f"   going back for {pet['name']} (server {o['servers'] + 1} of {self.BUY_SERVERS}): {status}")
            if status not in ("found", "full"):
                o["away"] = True
                if len(self.pets) == 1:
                    self._rest(5.0)
                return None
            o["seen"] = time.time()
            joined = self.join_and_open_booth(m) if status == "found" else status
            if joined == "full":
                o["full"] += 1
                continue
            o["servers"] += 1
            if joined != "open":
                o["last"] = ("The last one was sold before I got there." if joined == "gone" else
                             "The last time, I couldn't get to the booth.")
                continue
            o["full"] = 0
            pet.pop("lowest_now", None)
            self._bought_here = False
            self._blind += 1
            result = self.shop(pet)
            self.leave_booth()
            self.last_text = ""
            if result == "bought":
                return self._end_order(o, True)
            if result == "dry_run":
                return self._end_order(o, False, "Dry run is on, so I clicked No. Everything else worked.")
            if result == "budget":
                return self._end_order(o, False, "It would go over your \"Stop after spending\" limit.")
            if result == "unknown":                      # (never a second try: it may have worked)
                return self._end_order(o, False, "I pressed Yes, but the game didn't confirm it. Check your inventory.", again=False)
            low = pet.get("lowest_now")
            o["last"] = f"The last one was {L.fmt_price(low)}." if low else "The last booth didn't have it any more."

    def report_found(self, pet, why=""):
        """"Ping if found": tell Discord that this pet is listed although it wasn't bought - once per price, not on
        every visit. why: it never got into the booth (then without a price). Otherwise the booth is still open."""
        if not pet.get("ping_found"):
            return
        now, seen = time.time(), pet.setdefault("found_at", {})
        for k in [k for k, t in seen.items() if now - t > self.FOUND_AGAIN_AFTER]:
            del seen[k]
        label = f"{pet['name']} ({'shiny' if pet['shiny'] is True else pet['variant']})"
        limit = f"your max is {L.fmt_price(pet['max_price'])}"
        shot = None
        if why:
            if seen:                                   # (reported already: most likely the same listing)
                return
            seen["unclear"] = now
            key, price = "unclear", None
            text = f"{label} was listed, but {why}. Price unknown."
        else:
            self.park_mouse()
            _, slots = self.scan_booth()
            slots.sort(key=lambda s: (s[0] is None, s[0] or 0))
            booth = "booth " + ",".join(s[1] for s in slots)
            if slots and booth in seen:                # the same booth as before: nothing new, don't hover it again
                for k in seen:
                    seen[k] = now
                return
            text = None
            for price, txt, d in slots[:8]:            # which of them is this pet and variant? The hover panel says so
                self.check_stop()
                info = self.hover_and_read(*self.tile_point(d))
                if L.tooltip_matches(info, pet)[0]:
                    shot = os.path.join(L.LOG_DIR, "last_found.png")
                    cv2.imwrite(shot, self.screen.grab())
                    asked = L.fmt_price(price) if price is not None else "a price I couldn't read"
                    key = f"price {price}"
                    text = f"{label} for {asked} ({limit})"
                    break
            else:
                key = "unclear"
            self.clean_frame()
            seen[booth] = now
            known = key in seen or (key == "unclear" and any(k.startswith("price") for k in seen))
            seen[key] = now
            if known:
                return
            text = text or f"{label} was listed, but it was gone when I got to the booth. Price unknown."
        self.log.info(f"   ping if found: {text}")
        self.event("seen", f"Found {text}")
        if pet.get("second_visit") and (key == "unclear" or price is None or price <= pet["max_price"]):
            self._held = (pet, text, shot)             # it can still be bought on the second visit: one ping, not two
            return
        L.notify("Pet found", text, "Glass", image=shot, ping="found")

    def leave_booth(self):
        self.close_windows()
        # make sure the booth really closed (a missed click leaves it open, and nothing else works behind it)
        for _ in range(2):
            if not self.visible("booth_open"):
                return
            time.sleep(0.4)
            self.close_windows()

    def check_covered(self):
        """Warn (once a minute at most) when another window lies on top of Roblox: the macro can't see under it,
        and won't click through it."""
        if not L.NATIVE or time.time() - self.__dict__.get("_covered_at", 0) < 60:
            return
        try:
            r = L.W.roblox_rect()
            titles = L.W.roblox_covered_by(r) if r else []
        except Exception:
            titles = []
        if titles:
            self._covered_at = time.time()
            msg = (f"Another window is on top of Roblox: {', '.join(titles)[:80]}. The macro can't see under it - "
                   f"minimise it or move it off the Roblox screen.")
            self.log.info("!! " + msg)
            self.event("warn", msg)

    # ------------------------------------------------------------------- main
    def run(self):
        mode = "DRY RUN (nothing will be bought)" if self.S["dry_run"] else "LIVE - WILL SPEND DIAMONDS"
        import discord_hook as D
        hook = str(self.S.get("discord_webhook") or "").strip()
        if D.configure(hook, self.S.get("discord_ping_role"), self.S.get("discord_found_role")):
            D.attach_log(self.log, bool(self.S.get("discord_full_log")))
            D.event("PS99 Sniper started", f"**{mode}**\n" + "\n".join(
                f"• {p['name']} · {p['variant']}{' shiny' if p['shiny'] else ''} · max {L.fmt_price(p['max_price'])}"
                for p in self.pets), D.PURPLE)
        elif hook:
            self.log.info("(Discord: that webhook link doesn't look right - not sending anything)")
        self.log.info(f"Starting - {mode}")
        import prices
        self.prices = prices.Prices(L.LOG_DIR)
        self.prices.new_run()
        import timespent
        self.times = timespent.TimeSpent(L.LOG_DIR)
        self.stats = {"searches": 0, "seen": 0, "bought": 0, "spent": 0, "started": time.time(), "ended": None}
        self.event("info", f"Started · {len(self.pets)} pet{'s' if len(self.pets) != 1 else ''} on · "
                           + ("dry run" if self.S["dry_run"] else "LIVE - buying"))
        for p in self.pets:
            self.log.info(f"  {p['name']:28} {p['variant']:7} shiny={p['shiny']!s:5} Fav #{p['tile']}  max {L.fmt_price(p['max_price'])}")
        ok, what = L.focus_roblox()
        if ok:
            self.log.info(f"Switched to {what}.")
            time.sleep(0.8)
        else:
            self.log.info(f"Couldn't bring Roblox to the front ({what}). CLICK INTO THE ROBLOX WINDOW NOW - starting in 5 s.")
            L.beep("Glass")
            for _ in range(10):
                self.check_stop()
                time.sleep(0.5)
        if L.P.IS_WIN and L.NATIVE:
            now = L.W.roblox_account()
            self.account = now if now[0] else self.account    # (closed: whoever the app expects, see _same_account)
            if self.account[1]:
                self.log.info(f"Roblox account: {self.account[1]}")
        self.searches = 0
        self._ticked = self._quiet = self._unread = 0.0
        threading.Thread(target=self._watch_the_macro, daemon=True).start()
        try:
            while True:
                try:
                    self._search_all()
                    break
                except Stuck:
                    self._unstick()
        except (Stop, KeyboardInterrupt):
            self.log.info("Stopped.")
        except Exception as e:
            if e.__class__.__name__ == "FailSafeException":
                self.stop_reason = "mouse moved to the top-left corner"
                self.log.info("Stopped (mouse in corner).")
            else:
                self.stop_reason, self.trouble = f"error: {e}", True
                raise
        finally:
            L.stop_watchers()
            L.STOP_CHECK = None
            self._count_time(None)
            if self.times:
                self.times.save()
            self.stopped = True                              # (no more orders from now on)
            for o in self.orders:
                self._end_order(o, False, "The macro was stopped first.")
            self._send_held()
            if getattr(self, "_sizes_path", None):
                self.screen.save_sizes(self._sizes_path)
            if self.rec:
                self.rec.close()
            self.log.info(f"Searches: {self.searches}   spent: {L.fmt_price(self.spent)}")
            self.stats["ended"] = time.time()
            self.event("info", f"Stopped: {self.stop_reason}")
            bought = sum(p["bought"] for p in self.pets)
            L.notify("PS99 Sniper stopped",
                     f"{self.stop_reason} · {self.searches} searches · "
                     + (f"bought {bought} for {L.fmt_price(self.spent)}" if bought else "nothing bought"),
                     "Basso", ping="trouble" if self.trouble else False)
            try:
                D.flush()
                D.attach_log(self.log, False)
            except Exception:
                pass

    def _search_all(self):
        """One pet after the other, over and over, until something ends it."""
        while True:
            active = [p for p in self.pets if not p["max_buys"] or p["bought"] < p["max_buys"]]
            if not active:
                self.log.info("All pets reached max_buys. Done.")
                self.stop_reason = "every pet reached its Buys limit"
                break
            ready = [p for p in active if p["cooldown_until"] <= time.time() and not p.get("missing")]
            if not ready:
                self.check_stop()
                if any(p["cooldown_until"] > time.time() for p in active):
                    self._answered()                         # (it only waits)
                time.sleep(0.2)
                continue
            queue = list(ready)
            while queue:
                self._count_time(None)
                self.wait_if_paused()
                if self.orders:
                    self._do_orders()
                    queue = [p for p in queue if not self._ordered_now(p)]     # (that one has its own way)
                    if not queue:
                        break
                pet = queue.pop(0)
                if pet.get("missing"):
                    continue
                second = pet.pop("second_visit", False)     # (this is the repeat after a visit without a purchase)
                self.check_stop()
                if self._held and not (second and self._held[0] is pet):
                    self._send_held()
                self.restart_if_old()
                self._count_time(pet)
                status, m = self.search(pet)
                tries = 0
                # first visit: three full servers in a row and it's the next pet's turn. Second visit: one is enough
                retries = 0 if second else self.FULL_TRIES - 1
                while status == "full" and tries < retries:
                    tries += 1
                    status, m = self.search(pet)
                if status in ("found", "none", "full"):
                    self._answered()
                self.searches += 1
                self._stat("searches")
                if self.searches % 40 == 0 and getattr(self, "_sizes_path", None):
                    self.screen.save_sizes(self._sizes_path)
                if status != "found":
                    self._do(pet, {"none": "Not listed", "full": "Server full"}.get(status, "No answer, trying again"
                                                                                     if status == "timeout" else
                                                                                     "Not in your Favourites"), "quiet")
                    self.log.info(f"[{self.searches}] {pet['name']}: {status}")
                    if status == "no_tile":
                        time.sleep(1.0)
                    time.sleep(self.S["loop_delay"])
                    continue

                if any(not o["away"] for o in self.orders):  # (Buy was pressed: that first, then this pet again)
                    if second:
                        pet["second_visit"] = True
                    queue.insert(0, pet)
                    continue
                self.log.info(f"[{self.searches}] {pet['name']}: LISTING FOUND - joining")
                self._stat("seen")
                self.event("seen", f"{pet['name']} is listed - joining the server")
                self._do(pet, "Teleporting to the booth")
                joined = self.join_and_open_booth(m)
                while joined == "full" and tries < retries and not self.orders:
                    tries += 1
                    self.log.info(f"   server full - clicking the pet again ({tries}/{retries})")
                    self.event("info", "Server full - trying again")
                    self._do(pet, "Server full, trying again", "quiet")
                    status, m = self.search(pet)
                    if status == "full":
                        continue                     # (the game says it with one of two pop-ups)
                    if status != "found":
                        break
                    self._do(pet, "Teleporting to the booth")
                    joined = self.join_and_open_booth(m)
                if joined == "gone":
                    self._do(pet, "Sold before I got there", "quiet")
                    self.log.info("   the listing was sold or left before we got there - clicked No, back to the terminal")
                    self.event("info", f"{pet['name']} was sold before we got there")
                    self.report_found(pet, "it was sold or the seller left before I got there")
                    continue
                if joined != "open":
                    self._blind += joined != "full"
                    self._do(pet, "Server full" if joined == "full" else "Couldn't get to the booth", "quiet")
                    self.log.info("   server full on the second search - next pet" if second and joined == "full"
                                  else f"   {joined}")
                    self.report_found(pet, "the seller's server is full" if joined == "full"
                                      else "I couldn't get to the booth")
                    continue
                self._do(pet, "Checking the price")
                pet.pop("lowest_now", None)
                self._bought_here = False
                self._blind += 1                             # (0 again as soon as a price is read)
                result, n_bought = self.shop_all(pet)
                self._count_time(pet, visits=1)
                if result == "too_expensive" and not n_bought:
                    low = pet.get("lowest_now")
                    self._do(pet, f"{L.fmt_price(low)}, over your max" if low else "Over your max", "bad")
                elif result == "not_in_booth" and not n_bought:
                    self._do(pet, "Sold before I got there", "quiet")
                nice = {"dry_run": "WOULD HAVE BOUGHT (dry run)", "bought": "BOUGHT",
                        "too_expensive": "nothing bought - no matching listing at or under the max price",
                        "not_in_booth": "nothing bought - not in this booth any more (sold before we got there?)",
                        "budget": "nothing bought - spending cap reached",
                        "recogniser_error": "nothing bought - recogniser error"}.get(result, result)
                if n_bought and result == "budget":
                    nice = "BOUGHT - spending cap reached"
                if n_bought > 1:
                    nice = nice.replace("BOUGHT", f"BOUGHT {n_bought} of them", 1)
                self.log.info(f"   result: {nice}")
                if result == "too_expensive":
                    self.event("warn", f"{pet['name']}: only listed above your max ({L.fmt_price(pet['max_price'])})")
                elif result == "not_in_booth":
                    self.event("warn", f"{pet['name']}: gone from that booth (sold before we got there?)")
                if result in ("too_expensive", "dry_run") and self.S["overpriced_pause"] > 0:
                    # optional: the terminal can keep returning the same listing; give that pet a rest
                    pet["cooldown_until"] = time.time() + self.S["overpriced_pause"]
                    self.log.info(f"   pausing {pet['name']} for {self.S['overpriced_pause']} s (overpriced pause setting)")
                if result not in ("bought", "dry_run", "budget") and not second and self.S["second_visit"] and not self.orders \
                        and pet["cooldown_until"] <= time.time():
                    # been in a booth and bought nothing: search this pet once more before the next one
                    # (once only, so never more than two visits in a row)
                    pet["second_visit"] = True
                    queue.insert(0, pet)
                    self.log.info(f"   searching {pet['name']} once more before the next pet")
                if not n_bought and result not in ("bought", "dry_run"):
                    self.report_found(pet)
                self.leave_booth()
                self.last_text = ""
                if result == "budget":
                    self.log.info("max_total_spend reached. Stopping.")
                    self.stop_reason = "spending cap reached"
                    return
                if pet["max_buys"] and pet["bought"] >= pet["max_buys"]:
                    self.log.info(f"   {pet['name']} reached max_buys")


def main():
    if not os.path.exists(L.CFG_PATH):
        sys.exit("config.yaml not found")
    with open(L.CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    try:
        sn = Sniper(cfg, L.load_calibration())
    except ConfigError as e:
        sys.exit(f"Setup problem: {e}")
    sn.run()


if __name__ == "__main__":
    main()
