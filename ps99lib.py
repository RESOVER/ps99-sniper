"""Shared helpers for the PS99 Trade Terminal sniper (Windows and macOS).

Coordinates:
  * "points"  = where the mouse goes (Windows: real pixels - the app is DPI-aware; macOS: points)
  * "pixels"  = what screenshots contain. Windows: the same as points. macOS: Screen.scale pixels per point
                (Retina pictures are shrunk to about the detail of a 1080p screen - the size everything is tuned on)
Everything saved in calibration.json is in POINTS. Templates are saved as
screenshots, so they are in PIXELS, and matching is always done in pixels.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass

import paths as P

W = None                               # the computer-specific layer (winplat / macplat); None in the dev sims
if P.IS_WIN:
    import winplat as W
    W.dpi_aware()                      # before anything measures the screen
elif P.IS_MAC:
    import macplat as W
NATIVE = W is not None
MOD = "command" if P.IS_MAC else "ctrl"     # the key for select-all / paste

import cv2
import mss
import numpy as np

BASE = P.APP_DIR
CAL_PATH = P.CAL_PATH
CFG_PATH = P.CFG_PATH
TPL_DIR = P.TPL_DIR
PET_DIR = os.path.join(TPL_DIR, "pets")  # (unused, kept for compatibility)
LOG_DIR = P.LOG_DIR

# Windows app: use the Tesseract that ships inside it
if P.IS_WIN:
    _tess = P.bundled("tesseract", "tesseract.exe")
    if _tess:
        try:
            import pytesseract as _pt
            _pt.pytesseract.tesseract_cmd = _tess
            os.environ["TESSDATA_PREFIX"] = os.path.join(os.path.dirname(_tess), "tessdata")
        except Exception:
            pass

def _dev():
    """Only when running the code on a computer that is neither Windows nor a Mac (the developer's test
    simulations): pyautogui stands in for the input functions. The apps never import it."""
    import pyautogui
    pyautogui.FAILSAFE, pyautogui.PAUSE = False, 0
    return pyautogui


# --------------------------------------------------------------------------- #
# small utilities
# --------------------------------------------------------------------------- #
def beep(sound: str = "Tink") -> None:
    if NATIVE:
        W.beep(sound)


def activate_roblox() -> bool:
    """Bring the running Roblox game forward (never launches anything)."""
    try:
        return focus_roblox()[0]
    except Exception:
        return False


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def load_json(path: str, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_calibration() -> dict:
    return load_json(CAL_PATH, {"points": {}, "regions": {}})


def save_calibration(cal: dict) -> None:
    save_json(CAL_PATH, cal)


# --------------------------------------------------------------------------- #
# price parsing
# --------------------------------------------------------------------------- #
_SUFFIX = {"": 1, "k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}


def parse_price(value) -> int | None:
    """'25m' -> 25_000_000, '1.5b' -> 1_500_000_000, '250,000' -> 250000.

    Returns None if nothing sensible was found."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().lower().replace(" ", "")
    # common OCR confusions
    text = text.replace("o", "0").replace("l", "1").replace("i", "1").replace("s", "5")
    m = re.search(r"(\d[\d.,]*)([kmbt]?)", text)
    if not m:
        return None
    num, suf = m.group(1).rstrip(".,"), m.group(2)
    if suf:
        # with a suffix, "1,5m" means 1.5m; strip thousands separators otherwise
        if num.count(",") == 1 and "." not in num and len(num.split(",")[1]) <= 2:
            num = num.replace(",", ".")
        num = num.replace(",", "")
    else:
        num = num.replace(",", "")
        if num.count(".") > 1 or (num.count(".") == 1 and len(num.split(".")[1]) == 3):
            num = num.replace(".", "")  # "250.000" style thousands
    try:
        return int(round(float(num) * _SUFFIX[suf]))
    except ValueError:
        return None


def fmt_price(v: int | None) -> str:
    if v is None:
        return "?"
    for suf, mult in (("t", 1e12), ("b", 1e9), ("m", 1e6), ("k", 1e3)):
        if v >= mult:
            # (cut, not rounded, like the game: 4,998,888,888 is 4.99b - "5b" would look like it paid more)
            return f"{int(v * 100 // mult) / 100:.2f}".rstrip("0").rstrip(".") + suf
    return str(v)


# --------------------------------------------------------------------------- #
# screen capture + template matching
# --------------------------------------------------------------------------- #
# Size each template appears at on YOUR screen (measured on your screenshots / screen capture).
# Several values = it has shown up at more than one size. Anything else starts at 1.0.
TEMPLATE_SIZES = {
    "terminal_open": [1.01], "favourites_button": [1.01], "garg_crown": [1.0], "titanic_crown": [1.0], "close_button": [0.95],
    "price_diamond": [1.4, 1.0], "booth_search": [1.0, 0.7], "booth_open": [1.0],
    "trading_terminal_button": [1.0, 0.85], "supercomputer_icon": [1.856],   # (cut from a 1080p screen, where the UI is 0.539 of the reference)
    "garg_badge": [1.856],                    # (cut from a 1080p screen)
    "server_full_question": [1.887],          # (cut from a screen where the UI is 0.53 of the reference)
    "restore_question": [2.381],              # (... 0.42 of the reference)
}
ANCHORS = ("terminal_open", "favourites_button", "garg_crown")
# pictures that tell how big the game's buttons are: the surer one counts. (Before the terminal was seen even once, the
# Supercomputer icon has to do - else "Trading Terminal" was looked for at about twice its size.)
SURE = {**{n: 3 for n in ANCHORS}, "supercomputer_icon": 2, "close_button": 1}
SWEEP_EVERY = 6.0   # seconds between slow full-range searches for one template (already found at some size)
SWEEP_NEW = 1.0     # never found on this screen yet: sizes near the expected one, every second
SWEEP_FULL_NEW = 30.0  # ... and the whole size range, as a safety net, this often
LOST_AFTER = 20.0   # nothing recognised for this long -> search the full size range again


@dataclass
class Match:
    score: float
    x: float      # box in POINTS
    y: float
    w: float
    h: float

    @property
    def center(self):
        return self.x + self.w / 2, self.y + self.h / 2


# Where the captured area's top-left corner is on the desktop (points). Everything the macro finds is relative to
# the captured area (the Roblox window), so clicks add this.
ORIGIN = [0.0, 0.0]

WORK_WIDTH = 1920       # macOS: pictures are worked on at about this many pixels across the screen


def capture_screen() -> np.ndarray:
    """The whole main screen as a BGR picture, at the same pixels-per-point the macro works at (the menu's
    Check Favourites / Test Recognizer use this, so they see exactly what the macro sees)."""
    with mss.mss() as m:
        mon = dict(m.monitors[1])
        if P.IS_MAC:
            sc = mac_work_scale(mon["width"])
            try:
                img = W.capture(mon, sc)
                if img is not None:
                    return img
            except Exception:
                pass
            img = cv2.cvtColor(np.array(m.grab(mon)), cv2.COLOR_BGRA2BGR)
            return cv2.resize(img, (max(1, round(mon["width"] * sc)), max(1, round(mon["height"] * sc))),
                              interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(np.array(m.grab(mon)), cv2.COLOR_BGRA2BGR)


def game_picture() -> tuple:
    """A JPEG of the Roblox window only, for /status. -> (bytes or None, why there is none). Never a picture of
    another window: if something lies on top of Roblox, there is no picture."""
    if not P.IS_WIN:
        return None, "pictures only work on Windows"
    rect = W.roblox_rect()
    if not rect:
        return None, "Roblox is minimized" if W.roblox_open() else "Roblox is closed"
    if W.roblox_covered_by(rect):
        return None, "another window is on top of Roblox, so no picture"
    left, top, w, h = (int(v) for v in rect)
    with mss.mss() as m:
        img = cv2.cvtColor(np.array(m.grab({"left": left, "top": top, "width": w, "height": h})), cv2.COLOR_BGRA2BGR)
    if w > 1600:
        img = cv2.resize(img, None, fx=1600 / w, fy=1600 / w, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return (buf.tobytes(), "") if ok else (None, "the picture couldn't be made")


def mac_work_scale(display_width_points: float) -> float:
    """Pixels per point the macro works at on a Mac: as much detail as a 1080p screen (what every picture,
    size and threshold here is tuned on), never more than the display really has (Retina: 2), never less than 1.
    Fewer pixels than full Retina = much faster matching; text stays as sharp as on the 1080p PC."""
    try:
        native = W.pixels_per_point()
    except Exception:
        native = 1.0
    want = WORK_WIDTH / max(1.0, float(display_width_points))
    return round(min(native, max(1.0, want)), 4)


def _tpl_sig(path: str) -> str:
    """A short fingerprint of a template picture file."""
    import hashlib
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:12]
    except OSError:
        return ""


class Screen:
    """What the macro looks at: only the Roblox game area (the inside of its window, on whichever monitor it
    is), followed if the window moves or changes size. Falls back to the main monitor if Roblox can't be
    found. Smaller pictures = faster searches, and other windows / monitors can't confuse it."""

    def __init__(self, speed_scale: float = 0.5):
        self.sct = mss.mss()
        self._full = dict(self.sct.monitors[1])
        self._mon, self._mon_t = dict(self._full), 0.0
        if P.IS_MAC:
            self.scale = mac_work_scale(self._full["width"])
        else:
            shot = np.array(self.sct.grab(self._full))
            # pixels per point (1.0 on Windows: the app is DPI-aware)
            self.scale = shot.shape[1] / self._full["width"]
        self.speed = speed_scale
        self._tpl_cache: dict[str, np.ndarray] = {}

    @property
    def mon(self) -> dict:
        now = time.time()
        if NATIVE and now - self._mon_t > 0.5:          # follow the window (cheap; twice a second at most)
            self._mon_t = now
            try:
                r = W.roblox_rect()
            except Exception:
                r = None
            if r:
                old = self.__dict__.get("_game_size")
                if old and max(abs(r[2] / old[0] - 1), abs(r[3] / old[1] - 1)) > 0.06:
                    # the window has another size now: so do the game's buttons
                    self._locks, self._last_sweep, self._last_near = {}, {}, {}
                    self._ui_known, self._ui_sure = False, 0
                self._game_size = (r[2], r[3])
            self._mon = {"left": r[0], "top": r[1], "width": r[2], "height": r[3]} if r else dict(self._full)
            # (mon is in desktop points: Windows' points are its pixels, macOS hands out points)
            ORIGIN[0], ORIGIN[1] = self._mon["left"], self._mon["top"]
        return self._mon

    # ---- capture -----------------------------------------------------------
    def grab(self, region=None) -> np.ndarray:
        """region = (left, top, width, height) in POINTS inside the captured area, or None for all of it.
        Returns a BGR image in PIXELS."""
        mon = self.mon
        if region is None:
            box = dict(mon)
        else:
            l, t, w, h = region
            box = {"left": int(mon["left"] + l), "top": int(mon["top"] + t),
                   "width": max(1, int(w)), "height": max(1, int(h))}
        if P.IS_WIN:
            import fastcap
            return fastcap.grab(box, self._grab_mss)
        if P.IS_MAC:
            import fastcap_mac
            return fastcap_mac.grab(box, self.scale, self._grab_plain_mac)
        return self._grab_mss(box)

    def _grab_plain_mac(self, box, scale) -> np.ndarray:
        """macOS without the fast stream: a fresh picture of the area, at the working scale."""
        img = W.capture(box, scale)
        if img is None:
            raise RuntimeError("macOS gave no picture (is Screen Recording on for PS99 Sniper?)")
        return img

    def _grab_mss(self, box) -> np.ndarray:
        return cv2.cvtColor(np.array(self.sct.grab(box)), cv2.COLOR_BGRA2BGR)

    # ---- templates ---------------------------------------------------------
    def template(self, path: str) -> np.ndarray | None:
        if path not in self._tpl_cache:
            if not os.path.exists(path):
                return None
            self._tpl_cache[path] = cv2.imread(path, cv2.IMREAD_COLOR)
        return self._tpl_cache[path]

    def find(self, tpl_path: str, img: np.ndarray | None = None, threshold: float = 0.82,
             scales=(1.0,), region=None) -> Match | None:
        """Best match of a template on screen (or inside `region`, in points)."""
        res = self.find_all(tpl_path, img, threshold, scales, region, max_hits=1)
        return res[0] if res else None

    def best_score(self, tpl_path: str, img=None, scales=(1.0,), region=None) -> float:
        res = self.find_all(tpl_path, img, -1.0, scales, region, max_hits=1)
        return res[0].score if res else 0.0

    def find_all(self, tpl_path: str, img: np.ndarray | None = None, threshold: float = 0.82,
                 scales=(1.0,), region=None, max_hits: int = 8, speed: float | None = None) -> list[Match]:
        tpl = self.template(tpl_path)
        if tpl is None:
            return []
        if img is None:
            img = self.grab(region)
        off_x = region[0] if region else 0
        off_y = region[1] if region else 0

        sp = self.speed if speed is None else speed
        hay = cv2.resize(img, None, fx=sp, fy=sp, interpolation=cv2.INTER_AREA) if sp != 1 else img
        hits: list[Match] = []
        for s in scales:
            f = s * sp
            t = cv2.resize(tpl, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f != 1 else tpl
            th, tw = t.shape[:2]
            if th < 6 or tw < 6 or th > hay.shape[0] or tw > hay.shape[1]:
                continue
            res = cv2.matchTemplate(hay, t, cv2.TM_CCOEFF_NORMED)
            for _ in range(max_hits):
                _, mx, _, loc = cv2.minMaxLoc(res)
                if mx < threshold or not np.isfinite(mx):
                    break
                px, py = loc[0] / sp, loc[1] / sp
                hits.append(Match(float(mx), off_x + px / self.scale, off_y + py / self.scale,
                                  tw / sp / self.scale, th / sp / self.scale))
                # suppress this peak so we can find more copies
                x0, y0 = max(0, loc[0] - tw // 2), max(0, loc[1] - th // 2)
                res[y0:loc[1] + th // 2 + 1, x0:loc[0] + tw // 2 + 1] = -1
        hits.sort(key=lambda m: -m.score)
        # merge overlapping hits from different scales
        kept: list[Match] = []
        for h in hits:
            if all(abs(h.center[0] - k.center[0]) > k.w / 2 or abs(h.center[1] - k.center[1]) > k.h / 2
                   for k in kept):
                kept.append(h)
        return kept[:max_hits]

    # ---- size-independent matching -----------------------------------------
    # Roblox scales its whole UI with the window size, so a template captured at one
    # size must be searched at several. The first confident hit locks that template's
    # size; after that only sizes right around it are tried (fast).
    ui_scales = [round(s, 2) for s in np.arange(0.35, 2.01, 0.05)]   # small window ... big fullscreen
    _locks: dict

    def find_auto(self, tpl_path: str, img: np.ndarray, threshold: float, max_hits: int = 1,
                  speed: float | None = None) -> list[Match]:
        """Fast path: the size this template is known to appear at on your screen (one size per
        check). Slow full-range search only now and then, in case the Roblox window was resized."""
        if not hasattr(self, "_locks"):
            self._locks = {}
        if not hasattr(self, "_last_sweep"):
            self._last_sweep = {}
        if not hasattr(self, "ui_factor"):
            self.ui_factor = 1.0
        if not hasattr(self, "_last_near"):
            self._last_near = {}
        name = os.path.splitext(os.path.basename(tpl_path))[0]
        lock = self._locks.get(tpl_path)
        cands = [lock] if lock else [x * self.ui_factor for x in TEMPLATE_SIZES.get(name, [1.0])]
        for c in cands:
            hits = self.find_all(tpl_path, img, threshold, [c], None, max_hits, speed)
            if hits:
                self._remember(tpl_path, name, c, hits[0].score >= threshold + 0.04)
                return hits
        # not at its usual size: search other sizes, at most every few seconds per template.
        # - found before on THIS screen: only sizes near that one (it's almost always just not showing now).
        # - never found yet, UI size known: sizes within about +-22% of the expected one, every second (parts
        #   of the game don't all grow by exactly the same amount with the screen - on a 1080p screen the Oops
        #   text is ~7% smaller than the terminal would suggest - but never by much). The whole size range
        #   is still searched every 30 s as a safety net.
        # - nothing recognised for a while (window resized?) or UI size unknown: the whole range.
        # Sizes are tried 4-5% apart: 10% steps miss long thin pictures such as "Unable to locate item!".
        now = time.time()
        lost = now - getattr(self, "_last_hit", 0) > LOST_AFTER
        known = getattr(self, "_ui_known", False) and not lost
        full_due = now - self._last_sweep.get(tpl_path, 0) >= (SWEEP_EVERY if (lock or not known) else SWEEP_FULL_NEW)
        if lock and not lost:
            if not full_due:
                return []
            scales = [lock * f for f in (0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.13)]
        elif known and not full_due:
            if now - self._last_near.get(tpl_path, 0) < SWEEP_NEW:
                return []
            self._last_near[tpl_path] = now
            g = TEMPLATE_SIZES.get(name, [1.0])[0] * self.ui_factor
            scales = [g * f for f in (0.78, 0.82, 0.86, 0.9, 0.94, 0.97, 1.0, 1.03, 1.06, 1.1, 1.14, 1.18, 1.23)]
        else:
            if not full_due:
                return []
            scales = self.ui_scales
        if scales is self.ui_scales or lock:
            self._last_sweep[tpl_path] = now
        size = self._refine(tpl_path, img, threshold, scales, speed)
        if size is None:
            return []
        hits = self.find_all(tpl_path, img, threshold, [size], None, max_hits, speed)
        if hits:
            self._remember(tpl_path, name, size, hits[0].score >= threshold + 0.04)
        return hits

    def _refine(self, tpl_path, img, threshold, scales, speed=None):
        """Two-stage size search. A rough pass (quarter resolution) keeps a few weak 'maybe' spots - a
        picture of text only scores high within ~2% of its true size, so a rough pass can score it as low
        as 0.5 between two sizes. Each maybe is then checked properly in a small area around it, at sizes
        1% apart. Returns the size it really matches at (>= threshold), or None."""
        coarse = self.find_all(tpl_path, img, max(0.55, threshold - 0.25), scales, None, 2, 0.25)
        if not coarse:
            return None
        tpl = self.template(tpl_path)
        th, tw = tpl.shape[:2]
        H, W = img.shape[:2]
        best = None
        for c in coarse:
            guess = c.w * self.scale / tw
            pad = 0.5 * max(c.w, c.h) * self.scale
            x0, y0 = max(0, int(c.x * self.scale - pad)), max(0, int(c.y * self.scale - pad))
            x1, y1 = min(W, int((c.x + c.w) * self.scale + pad)), min(H, int((c.y + c.h) * self.scale + pad))
            sub = img[y0:y1, x0:x1]
            fine = [guess * (1 + k / 100) for k in range(-7, 8)]
            hits = self.find_all(tpl_path, sub, threshold, fine, None, 1, speed)
            if hits and (best is None or hits[0].score > best[0]):
                best = (hits[0].score, hits[0].w * self.scale / tw)
        return best[1] if best else None

    def _remember(self, path, name, size, confident):
        self._last_hit = time.time()
        if not confident:
            return
        before = self._locks.get(path)
        self._locks[path] = size
        # the main windows tell us how big the whole UI is right now: scale every other template's guess
        if name in SURE and name in TEMPLATE_SIZES and SURE[name] >= getattr(self, "_ui_sure", 0):
            if before and abs(size / before - 1) > 0.06 and name in ANCHORS:
                # this main window is now a different size: the Roblox window was resized, so every other
                # picture's remembered size is wrong too - forget them (they're found again at the new size)
                self._locks = {path: size}
            factor = size / TEMPLATE_SIZES[name][0]
            if not getattr(self, "_ui_known", False) or abs(factor / self.ui_factor - 1) > 0.06:
                # now we know better where to look: look for everything else again right away
                self._last_near, self._last_sweep = {}, {}
            self.ui_factor, self._ui_known, self._ui_sure = factor, True, SURE[name]

    def _screen_key(self) -> str:
        return f"{self.mon['width']}x{self.mon['height']}@{round(self.scale, 3)}"

    @staticmethod
    def _read_sizes(path) -> dict:
        """{screen: its sizes}. (Until v1.0.85 the file held one screen only.)"""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if isinstance(data.get("screens"), dict):
            return data["screens"]
        w, h, k = data.get("screen") or (0, 0, 0)
        return {f"{w}x{h}@{k}": data}

    def save_sizes(self, path: str) -> None:
        """Remember the sizes the templates were found at, so the next run doesn't have to search for them. One set for
        each size of the Roblox window (normal desktop, hidden desktop ...), the newest 8."""
        try:
            screens, key = self._read_sizes(path), self._screen_key()
            screens.pop(key, None)
            locks = getattr(self, "_locks", {})
            screens[key] = {"ui_factor": getattr(self, "ui_factor", 1.0), "sure": getattr(self, "_ui_sure", 0),
                            "locks": {os.path.basename(k): v for k, v in locks.items()},
                            # which picture each size belongs to: an update that replaces a picture makes its size invalid
                            "pictures": {os.path.basename(k): _tpl_sig(k) for k in locks}}
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"screens": dict(list(screens.items())[-8:])}, f)
            os.replace(path + ".tmp", path)
        except Exception:
            pass

    def load_sizes(self, path: str) -> int:
        """Load remembered sizes (only if the screen is the same). A wrong one costs nothing: when a template
        isn't found at its remembered size, the normal full search still runs."""
        try:
            data = self._read_sizes(path).get(self._screen_key())
            if not data:
                return 0
            if not hasattr(self, "_locks"):
                self._locks = {}
            if not hasattr(self, "_last_sweep"):
                self._last_sweep = {}
            sigs = data.get("pictures") or {}
            for base, size in (data.get("locks") or {}).items():
                p = os.path.join(TPL_DIR, base)
                if os.path.exists(p) and sigs.get(base) == _tpl_sig(p):     # (a replaced picture: found afresh)
                    self._locks[p] = float(size)
            # how big the buttons are: worked out again from the surest picture (the number alone could be a guess)
            known = {os.path.splitext(os.path.basename(p))[0]: v for p, v in self._locks.items()}
            best = max((n for n in SURE if n in known and n in TEMPLATE_SIZES), key=lambda n: SURE[n], default=None)
            if best:
                self.ui_factor, self._ui_sure = known[best] / TEMPLATE_SIZES[best][0], SURE[best]
                self._ui_known = True
                self._last_hit = time.time()
            return sum(1 for b in (data.get("locks") or {}) if os.path.join(TPL_DIR, b) in self._locks)
        except Exception:
            return 0

    def crop_points(self, img: np.ndarray, region) -> np.ndarray:
        """Crop a full-screen pixel image with a region given in points."""
        l, t, w, h = (int(round(v * self.scale)) for v in region)
        return img[max(0, t):t + h, max(0, l):l + w]


# --------------------------------------------------------------------------- #
# OCR
# --------------------------------------------------------------------------- #
_OCR_CFG = "--psm 7 -c tessedit_char_whitelist=0123456789.,kmbtKMBT"


def ocr_text(img: np.ndarray, config: str = "--psm 6") -> str:
    """Read the text in a picture. Windows: Tesseract (shipped inside the app). macOS: Apple's own text reader
    (Vision - built in, fast, accurate); Tesseract only if Vision isn't there. `config` is Tesseract's: --psm 7 =
    one line, --psm 6 = a block; a tessedit_char_whitelist keeps only those characters (both engines)."""
    m = re.search(r"tessedit_char_whitelist=(\S+)", config)
    allowed = m.group(1) if m else None
    if P.IS_MAC and W.vision_available():
        lines = W.ocr(img)
        txt = (" " if "--psm 7" in config else "\n").join(lines)
        if allowed:
            txt = "".join(c for c in txt if c in allowed or c == " ")
        return txt
    import pytesseract
    return pytesseract.image_to_string(img, config=config)


def _ocr_variants(img: np.ndarray):
    big = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    hsv = cv2.cvtColor(big, cv2.COLOR_BGR2HSV)
    # PS99 prices are bright text with a dark outline
    white = cv2.inRange(hsv, (0, 0, 190), (180, 70, 255))
    yield "white", cv2.bitwise_not(white)
    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield "otsu", otsu
    yield "otsu_inv", cv2.bitwise_not(otsu)


def read_price(img: np.ndarray, debug_path: str | None = None) -> tuple[int | None, str]:
    """OCR a price from a small image. If the preprocessing variants disagree,
    the HIGHEST reading wins, so an OCR mistake makes the macro skip a deal
    rather than overpay."""
    readings = []
    raw = []
    gtxt, gval = FONT.read(img)
    if gval is not None:
        readings.append(gval)
    raw.append(f"glyph:{gtxt!r}")
    for name, var in _ocr_variants(img):
        txt = ocr_text(var, config=_OCR_CFG).strip()
        raw.append(f"{name}:{txt!r}")
        p = parse_price(txt)
        if p is not None and p > 0:
            readings.append(p)
        if debug_path:
            cv2.imwrite(debug_path.replace(".png", f"_{name}.png"), var)
    if debug_path:
        cv2.imwrite(debug_path, img)
    if not readings:
        return None, " ".join(raw)
    return max(readings), " ".join(raw)


# --------------------------------------------------------------------------- #
# input that Roblox actually registers: real mouse moves and scan-code keys (SendInput, see winplat.py)
# --------------------------------------------------------------------------- #
def move_to(x: float, y: float, wiggle: int = 0) -> None:
    """Put the mouse at (x, y) in points. wiggle: also move a few px off and back, so the game surely
    registers the mouse there (Roblox ignores clicks/hovers that arrive without a real mouse move)."""
    x, y = x + ORIGIN[0], y + ORIGIN[1]               # captured-area points -> desktop
    if NATIVE:
        W.wiggle(x, y, wiggle) if wiggle else W.move_to(x, y)
    else:
        _dev().moveTo(x, y)


def key_down(key: str) -> None:
    W.key_down(key) if NATIVE else _dev().keyDown(key)


def key_up(key: str) -> None:
    W.key_up(key) if NATIVE else _dev().keyUp(key)


def scroll(clicks: int) -> None:
    W.scroll(clicks) if NATIVE else _dev().scroll(clicks)


CLICK_DWELL = 0.06     # after moving onto a button, before pressing: Roblox handles input once per frame, and
                       # a press that lands in the same frame as the move is ignored by its buttons (at 30 fps a
                       # frame is 33 ms - 20 ms was sometimes too little)
CLICK_HOLD = 0.07      # button held down across at least one more frame


def _roblox_is_there(x: float, y: float) -> bool:
    """Only ever click on Roblox: if another window covers that spot (a chat app, the Claude window, a
    notification ...), wait for it to go (up to 15 s), saying so once in the log; then give up on this click."""
    dx, dy = x + ORIGIN[0], y + ORIGIN[1]
    end, said = time.time() + 15, False
    while True:
        try:
            ok, title = W.roblox_at(dx, dy)
        except Exception:
            return True
        if ok:
            return True
        if title == "Roblox is closed":
            return False
        if not said:
            said = True
            import logging
            logging.getLogger("sniper").info(f"   another window ('{title or '?'}') is covering Roblox where the macro "
                                             f"wants to click - waiting for it to go (not clicking it)")
        if time.time() >= end:
            return False
        _gate()
        time.sleep(0.3)


def click(x: float, y: float, hold: float = CLICK_HOLD, careful: bool = False) -> None:
    """careful=True: for a click the game ignored once - rest the mouse on the button for a few frames and
    move it a little inside it before pressing (Roblox only takes the click once it has seen the mouse
    over the button; a busy game frame can miss the quick version)."""
    _gate()
    if NATIVE and not _roblox_is_there(x, y):
        return
    if careful and NATIVE:
        move_to(x + 4, y + 2)
        time.sleep(0.15)
        move_to(x + 1, y)
        time.sleep(0.05)
    move_to(x, y, wiggle=2)
    if not NATIVE:
        _dev().click()
        return
    time.sleep(CLICK_DWELL * (2 if careful else 1))
    W.mouse_down()
    time.sleep(hold)
    W.mouse_up()


def press(key: str, hold: float = 0.05) -> None:
    _gate()
    key_down(key)
    time.sleep(hold)
    key_up(key)


def paste_text(text: str) -> bool:
    """Put text on the clipboard and press Ctrl+V (Cmd+V on a Mac): one keystroke however long the name is.
    Your own clipboard is put back afterwards."""
    if not NATIVE:
        return False
    old = W.get_clipboard()
    if not W.set_clipboard(text):
        return False
    W.key_down(MOD)
    time.sleep(0.02)
    W.key_down("v")
    time.sleep(0.02)
    W.key_up("v")
    time.sleep(0.02)
    W.key_up(MOD)

    def restore():                         # give Roblox a moment to read it, then put yours back
        time.sleep(0.4)
        if old is not None:
            W.set_clipboard(old)
    import threading
    threading.Thread(target=restore, daemon=True).start()
    return True


def type_text(text: str, interval: float = 0.003) -> None:
    """Type a name: one paste if possible, otherwise key by key."""
    if paste_text(text):
        return
    for ch in text:
        press(ch, 0.005)
        time.sleep(interval)


# --------------------------------------------------------------------------- #
# PS99 price font reader (white digits with a thick dark outline)
# Learns from examples: templates/font/glyphs.npz
# --------------------------------------------------------------------------- #
FONT_PATH = os.path.join(TPL_DIR, "font", "glyphs.npz")
_PRICE_RE = re.compile(r"^\d+(\.\d+)?[kmbt]?$")


def segment_glyphs(crop: np.ndarray):
    """Split a price image into glyphs. Returns (list of (x, y, w, h, mask), digit_height)."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, (0, 0, 185), (180, 70, 255))
    n, lab, st, _ = cv2.connectedComponentsWithStats(white, connectivity=4)
    H, W = white.shape
    comps = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if x == 0 or y == 0 or x + w >= W or y + h >= H or a < 6:
            continue  # background, clipped pieces, specks
        comps.append((int(x), int(y), int(w), int(h), (lab[y:y + h, x:x + w] == i).astype(np.uint8) * 255))
    if not comps:
        return [], 0
    hd = max(c[3] for c in comps)
    base = np.median([c[1] + c[3] for c in comps if c[3] > 0.6 * hd])
    comps = sorted([c for c in comps if abs(c[1] + c[3] - base) < 0.25 * hd], key=lambda c: c[0])
    if not comps:
        return [], hd
    out = [comps[0]]
    for c in comps[1:]:
        if c[0] - (out[-1][0] + out[-1][2]) > 0.8 * hd:
            break
        out.append(c)
    return out, hd


def glyph_feature(g) -> np.ndarray:
    m = cv2.resize(g[4], (20, 28), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    return np.concatenate([m.ravel(), [g[2] / g[3]]]).astype(np.float32)


def is_dot(g, hd) -> bool:
    return g[3] < 0.33 * hd and g[2] < 0.4 * hd


class GlyphFont:
    MAX_DIST = 0.20      # farther than this from every known example -> unknown character
    MIN_MARGIN = 1.5     # 2nd-best class must be this many times farther than the best

    def __init__(self, path: str = FONT_PATH):
        self.path = path
        self.X = np.zeros((0, 561), np.float32)
        self.y = np.array([], dtype="<U1")
        if os.path.exists(path):
            d = np.load(path)
            self.X, self.y = d["X"], d["y"]

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        np.savez_compressed(self.path, X=self.X, y=self.y)

    def add(self, glyphs, hd, label: str) -> bool:
        """Learn from a correctly-labelled price. Returns False if it didn't segment cleanly."""
        label = label.strip().lower()
        if len(glyphs) < len(label):
            return False
        feats, labs = [], []
        for g, ch in zip(glyphs, label):
            if ch == ".":
                if not is_dot(g, hd):
                    return False
                continue
            feats.append(glyph_feature(g))
            labs.append(ch)
        if feats:
            self.X = np.vstack([self.X, np.array(feats)])
            self.y = np.concatenate([self.y, np.array(labs)])
        return True

    def classify(self, g):
        f = glyph_feature(g)
        d = np.abs(self.X - f).mean(1)
        best = {}
        for dist, ch in zip(d, self.y):
            if dist < best.get(ch, 9):
                best[ch] = dist
        r = sorted((v, k) for k, v in best.items())
        if not r or r[0][0] > self.MAX_DIST:
            return None
        if len(r) > 1 and r[1][0] < self.MIN_MARGIN * max(r[0][0], 1e-3):
            return None
        return r[0][1]

    def read(self, crop: np.ndarray):
        """Returns (text, value). value is None unless every character is confidently known.
        If the tag can't be read, it is read once more without its top strip: in a booth the white "????"
        circles of the tile above can reach into the crop and confuse the digits (e.g. 7.8b read as '7?')."""
        text, value = self._read(crop)
        if value is None and crop is not None and crop.shape[0] > 8:
            t2, v2 = self._read(crop[int(crop.shape[0] * 0.3):])
            if v2 is not None:
                return t2, v2
        return text, value

    def _read(self, crop: np.ndarray):
        if len(self.y) == 0:
            return "", None
        if 0 < crop.shape[0] < PRICE_READ_HEIGHT:          # 1080p: small digits - enlarge first
            f = PRICE_READ_HEIGHT / crop.shape[0]
            crop = cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        glyphs, hd = segment_glyphs(crop)
        text = ""
        for g in glyphs:
            if is_dot(g, hd):
                ch = "."
            else:
                ch = self.classify(g)
                if ch is None:
                    return text + "?", None
            text += ch
            if ch in "kmbt":
                break  # the suffix ends the number (the next 💎 can overlap it)
        if not _PRICE_RE.match(text):
            return text, None
        return text, parse_price(text)


PRICE_READ_HEIGHT = 64
FONT = GlyphFont()


def grid_price_region(d: "Match"):
    """Where the price sits relative to its 💎 icon in a booth (points)."""
    return (d.x + d.w * 0.9, d.y - d.h * 0.45, d.w * 4.2, d.h * 1.75)


# --------------------------------------------------------------------------- #
# hover tooltip reader (name + variant tags)
# --------------------------------------------------------------------------- #
VARIANT_WORDS = ("rainbow", "golden", "shiny")


_RBX_GREY = np.array([61, 59, 57], np.int16)       # Roblox's own dialog panel colour (BGR)
_rbx_cache: dict = {}


def find_roblox_dialog(img: np.ndarray, scale: float = 1.0) -> dict | None:
    """Roblox's own grey pop-ups ("Teleport Failed", "Disconnected"), found by shape and colour, then read
    with OCR - so their size on screen doesn't matter (they don't grow and shrink with PS99's UI).
    Returns {"kind": "teleport_failed" | "disconnected" | "elsewhere" | "other", "title", "button": (x, y) in points,
    "box"} or None. "button" is the white filled button (Ok / Reconnect), never Leave."""
    key = (img.shape, hash(img[::53, ::47].tobytes()))   # same screenshot -> same answer (OCR once)
    if key in _rbx_cache:
        return _rbx_cache[key]
    res = None
    try:
        res = _find_roblox_dialog(img, scale)
    except Exception:
        res = None
    _rbx_cache.clear()
    _rbx_cache[key] = res
    return res


def _find_roblox_dialog(img, scale):
    h, w = img.shape[:2]
    f = 0.25
    small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_NEAREST)[:, :, :3].astype(np.int16)
    grey = (np.abs(small - _RBX_GREY).sum(2) < 14).astype(np.uint8)
    if grey.mean() < 0.005:                         # cheap exit: no grey panel anywhere
        return None
    grey = cv2.morphologyEx(grey, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(grey, 8)
    best = None
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw < small.shape[1] * 0.08 or bh < small.shape[0] * 0.08 or bw < 45:
            continue
        if not (1.1 <= bw / bh <= 2.8) or area < 0.55 * bw * bh:
            continue
        if best is None or area > best[4]:
            best = (x, y, bw, bh, area)
    if best is None:
        return None
    x, y, bw, bh = (int(v / f) for v in best[:4])
    panel = img[y:y + bh, x:x + bw, :3]
    # the filled white button (Ok / Reconnect) in the lower part; "Leave" is only an outline
    lower_y = int(bh * 0.5)
    white = (panel[lower_y:].min(axis=2) > 235).astype(np.uint8)
    n2, _, st2, _ = cv2.connectedComponentsWithStats(white, 8)
    btn = None
    for i in range(1, n2):
        bx, by, bbw, bbh, ba = st2[i]
        if bbw < bw * 0.25 or bbh < bh * 0.06 or ba < 0.8 * bbw * bbh:
            continue
        if btn is None or ba > btn[4]:
            btn = (bx, by, bbw, bbh, ba)
    if btn is None:
        return None
    bx, by, bbw, bbh = btn[:4]
    button = ((x + bx + bbw / 2) / scale, (y + lower_y + by + bbh / 2) / scale)
    # title: white text on the grey panel, top of the panel
    top = cv2.cvtColor(panel[: int(bh * 0.2)], cv2.COLOR_BGR2GRAY)
    txt_mask = cv2.threshold(top, 150, 255, cv2.THRESH_BINARY_INV)[1]
    big = cv2.resize(txt_mask, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    title = " ".join(ocr_text(big, config="--psm 6").split())
    t = title.lower()
    if "disconn" in t or "connect" in t:
        kind = "disconnected"
        # "Same account launched experience from different device ... (Error Code: 273)": you joined somewhere else.
        # Reconnect takes the game back (and closes it there)
        body = cv2.cvtColor(panel[int(bh * 0.2): lower_y + int(bh * 0.1)], cv2.COLOR_BGR2GRAY)
        btxt = " ".join(ocr_text(
            cv2.threshold(body, 150, 255, cv2.THRESH_BINARY_INV)[1], config="--psm 6").split()).lower()
        def elsewhere(txt):
            return any(k in txt for k in ("different device", "another device", "273", "same account"))
        if not elsewhere(btxt) and not ("internet" in btxt or "277" in btxt):
            # (the body text is grey: read it once more with a lower cut-off, enlarged)
            m2 = cv2.resize(cv2.threshold(body, 105, 255, cv2.THRESH_BINARY_INV)[1], None, fx=2, fy=2,
                            interpolation=cv2.INTER_CUBIC)
            btxt += " " + " ".join(ocr_text(m2, config="--psm 6").split()).lower()
        if elsewhere(btxt):
            kind = "elsewhere"
    elif "teleport" in t or "fail" in t:
        kind = "teleport_failed"
    else:
        body = cv2.cvtColor(panel[int(bh * 0.2): lower_y + int(bh * 0.1)], cv2.COLOR_BGR2GRAY)
        btxt = " ".join(ocr_text(
            cv2.threshold(body, 150, 255, cv2.THRESH_BINARY_INV)[1], config="--psm 6").split()).lower()
        kind = ("teleport_failed" if "full" in btxt or "teleport" in btxt
                else "disconnected" if "internet" in btxt or "connection" in btxt else "other")
        title = title or btxt[:60]
    if kind == "other" and (bw < w * 0.15 or bh < h * 0.15):
        return None                                  # (small on a big screen: only if its words are known ones)
    return {"kind": kind, "title": title, "button": button,
            "box": (x / scale, y / scale, bw / scale, bh / scale)}


def booth_tile_box(d):
    """The booth tile above a price-tag diamond match: (x, y, size), same units as the match."""
    cx, cy = d.x + d.w * (0.5 + 0.88), d.y + d.h * (0.5 - 2.86)
    size = d.w * 3.85
    return (cx - size / 2, cy - size / 2, size)


def find_tooltip(img: np.ndarray, near_px=None):
    """Find the lavender info panel. Returns (x, y, w, h) in pixels or None."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    fill = cv2.inRange(hsv, (124, 5, 240), (136, 16, 255))
    m = cv2.morphologyEx(fill, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    cands = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if w < 140 or h < 140:
            continue
        sub = fill[y:y + h, x:x + w] > 0
        cols = np.where(sub.mean(0) > 0.35)[0]
        rows = np.where(sub.mean(1) > 0.35)[0]
        if len(cols) < 110 or len(rows) < 110:
            continue
        box = (int(x + cols[0]), int(y + rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))
        if near_px:
            cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
            score = -((cx - near_px[0]) ** 2 + (cy - near_px[1]) ** 2)
        else:
            score = box[2] * box[3]
        cands.append((score, box))
    return max(cands)[1] if cands else None


def _bands(mask, min_px):
    prof = (mask > 0).sum(1) >= min_px
    out, start = [], None
    for r, v in enumerate(prof):
        if v and start is None:
            start = r
        if not v and start is not None:
            if r - start > 4:
                out.append((start, r))
            start = None
    if start is not None and len(prof) - start > 4:
        out.append((start, len(prof)))
    return out


def _ocr_line(img_mask: np.ndarray) -> str:
    big = cv2.resize(cv2.bitwise_not(img_mask), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    big = cv2.copyMakeBorder(big, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    return ocr_text(big, config="--psm 7").strip()


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 3]


def _like(word: str, target: str, cut: float = 0.78) -> bool:
    import difflib
    return difflib.SequenceMatcher(None, word, target).ratio() >= cut


TIP_READ_WIDTH = 760


def read_tooltip(tip: np.ndarray) -> dict | None:
    """Read the hover panel - first just its top part (name, tags, Exclusive line live there; much less to
    process). If the Exclusive line isn't inside that part, the WHOLE panel is read, exactly as before, so a
    tall name/nametag/signature block can never cause a miss or a different reading."""
    H, W = tip.shape[:2]
    if W < TIP_READ_WIDTH:
        # the reader was tuned on panels ~780-980 px wide; on a 1080p screen it's ~300 px and the
        # letters are too small to read reliably - enlarge it first
        f = TIP_READ_WIDTH / W
        tip = cv2.resize(tip, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        H, W = tip.shape[:2]
    cut = int(W * 0.6)
    if H > cut * 1.15:
        info = _read_tooltip(tip[:cut])
        if info and info["found_exclusive_line"] and info["lines"]:
            excl = next(i for i, t in enumerate(info["lines"]) if any(_like(w, "exclusive") for w in _words(t)))
            # use the quick read ONLY if the line UNDER Exclusive (where Rainbow/Golden/Shiny can be) was
            # read too, and ended well inside the top part; otherwise read the whole panel
            if len(info["lines"]) > excl + 1 and info.get("_last_bottom", cut) < cut - 4:
                return info
    return _read_tooltip(tip)


def _read_tooltip(tip: np.ndarray) -> dict | None:
    """Read the hover panel:
         Gargantuan 1x1x1x1          <- name (first line)
         "1b"                        <- nametag            (ignored)
         ✍ chickenputty              <- seller's signature (ignored)
         Exclusive ★ Golden Shiny    <- variants are on the Exclusive line ...
         Rainbow                     <- ... or the line right under it
    Text is found by how much it differs from the panel colour, so pale tags like Shiny count too."""
    H, W = tip.shape[:2]
    top = tip
    # "ink" = differs from the panel colour of ITS OWN column (median of the column: text covers only a few rows
    # of any column). On a small 1080p panel the right side has a shading gradient; compared with one panel colour
    # it counted as ink on every row and merged all lines into one block.
    col_bg = np.median(top, axis=0).astype(np.int16)
    diff = np.abs(top.astype(np.int16) - col_bg[None, :, :]).sum(axis=2)
    ink = (diff > 45).astype(np.uint8) * 255                       # anything that isn't panel
    rc = max(2, int(0.05 * W))                     # the panel's rounded top corners are not text
    ink[:rc, :rc] = 0
    ink[:rc, W - rc:] = 0
    hsv_all = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
    # the letters' FILL (not their dark outline): differs from the panel and isn't dark.
    # Catches purple Exclusive, gold Golden, rainbow, and pale pink/white Shiny alike.
    fill = ((diff > 45) & (hsv_all[..., 2] > 120)).astype(np.uint8) * 255
    bands = _bands(ink, max(3, W // 160))
    # the panel's rounded top corner touches the top edge and can form a short "line" of its own: the name
    # never touches the top edge (the panel has padding above it), so skip such a band
    if len(bands) > 1 and bands[0][0] == 0 and (bands[0][1] - bands[0][0]) < 0.6 * (bands[1][1] - bands[1][0]):
        bands = bands[1:]
    if not bands:
        return None
    # name: first line, read from its dark letters
    a, b = bands[0]
    lh = b - a
    dark_all = cv2.inRange(hsv_all, (0, 0, 0), (180, 90, 110))

    def read_name_line(a, b):
        pad = lh // 4
        name_mask = dark_all[max(0, a - pad):b + pad].copy()
        # drop dark shapes touching the panel's edge (its rounded corners read as stray letters)
        n, lab, st, _ = cv2.connectedComponentsWithStats(name_mask)
        hh, ww = name_mask.shape
        for i in range(1, n):
            x, y, w, h, _a = st[i]
            # (near the sides only small specks go: the end of a long name can sit close to the edge)
            if x == 0 or y == 0 or x + w >= ww or ((x < ww * 0.04 or x + w > ww * 0.96) and h < 0.45 * lh):
                name_mask[lab == i] = 0
        return _ocr_line(name_mask)

    name = read_name_line(a, b)
    # a long name wraps onto a 2nd (3rd) line on a small panel ("Huge Wishful / Pegasus", "Titanic Trick Or /
    # Treat Hippo"). Such a line looks exactly like the name: same height, dark, colourless - unlike the nametag,
    # signature or Exclusive lines under it (about half the height, and coloured or pale).
    # Height depends on the letters: "Shark" (no letter below the line) is 0.79 of "Titanic Bead Jelly" (y below it),
    # and the other way round 1.27 - so a wide range here; the colour is what tells the other lines apart.
    first = 1
    name_unread = []
    while first < len(bands) and first < 3:
        c, d = bands[first]
        m = ink[c:d] > 0
        if c - b > 0.6 * lh or not m.any():
            break
        v = hsv_all[c:d][..., 2][m]
        sat = hsv_all[c:d][..., 1][m]
        if (v < 110).mean() < 0.5 or np.median(sat) > 80:
            break
        if not 0.68 * lh <= d - c <= 1.45 * lh:
            break
        more = read_name_line(c, d)
        if not norm_name(more):
            # a line of the name that can't be read must never count as "the name ends here":
            # "Titanic Candycane / Kitsune" is not a Titanic Candycane
            name_unread.append("a second line of the name that couldn't be read")
            break
        name = f"{name} {more}".strip()
        b = d
        first += 1
    # the following lines, until the description text starts
    lines = []
    last_bottom = b
    for c, d in bands[first:first + 6]:
        if c > b + 9 * lh:
            break
        last_bottom = d
        pad = (d - c) // 4
        rows = slice(max(0, c - pad), d + pad)
        k = max(2, (d - c) // 10)
        solid = cv2.morphologyEx(fill[rows], cv2.MORPH_OPEN, np.ones((k, k), np.uint8))   # drop the thin glow rings
        colour = cv2.inRange(hsv_all[rows], (0, 70, 130), (180, 255, 255))               # strongly coloured letters
        best = ""
        for m in (solid, colour, dark_all[rows]):          # first method that reads any words wins
            t = _ocr_line(m)
            if _words(t):
                best = t
                break
        lines.append(best)
        # stop once we have the Exclusive line and the one right under it (variants live there)
        hits = [i for i, t in enumerate(lines) if any(_like(w, "exclusive") for w in _words(t))]
        if hits and len(lines) - 1 > hits[0]:
            break
    excl = next((i for i, t in enumerate(lines) if any(_like(w, "exclusive") for w in _words(t))), None)
    variants, unknown, tag_text, tag_lines = set(), [], "", []
    if excl is not None:
        tag_lines = [lines[excl]]
        nxt = lines[excl + 1] if excl + 1 < len(lines) else ""
        nw = _words(nxt)
        # the line under Exclusive counts only if it is a short line of variant words (not the description)
        if nw and len(nw) <= 3 and all(any(_like(w, v) for v in VARIANT_WORDS) for w in nw):
            tag_lines.append(nxt)
        tag_text = " | ".join(tag_lines)
        for w in _words(" ".join(tag_lines)):
            hit = [v for v in VARIANT_WORDS if _like(w, v)]
            if hit:
                variants.update(hit)
            elif not _like(w, "exclusive", 0.7):
                unknown.append(w)
    # Variant guard: text we can SEE but couldn't READ must never count as "no variant".
    #  - "Exclusive ★" alone is about 5.5 line-heights wide; anything clearly wider has more words after it
    #    (Rainbow / Golden / Shiny) - if no variant word was read from that line, refuse.
    #  - a COLOURED short line right under it is a variant line (the description under it is grey) - if it
    #    wasn't read as variant words, refuse.
    unread = list(name_unread)
    if excl is not None and first + excl < len(bands):
        c, d = bands[first + excl]
        lh2 = max(1, d - c)
        cols = np.where((ink[c:d] > 0).sum(0) > 0)[0]
        width = (cols[-1] - cols[0]) / lh2 if len(cols) else 0
        excl_variants = {v for w in _words(lines[excl]) for v in VARIANT_WORDS if _like(w, v)}
        if width > 7.5 and not excl_variants:
            unread.append(f"more text after 'Exclusive' ({width:.1f} line-heights wide) that couldn't be read")
        if first + 1 + excl < len(bands):
            c2, d2 = bands[first + 1 + excl]
            sat = hsv_all[c2:d2][..., 1][ink[c2:d2] > 0]
            coloured = len(sat) > 0 and float(np.median(sat)) > 60
            close = c2 - d < 1.5 * lh2
            read_as_tags = len(tag_lines) > 1
            if close and coloured and not read_as_tags:
                unread.append("a coloured line under 'Exclusive' that couldn't be read as Rainbow/Golden/Shiny")
    return {"name": name, "tags": tag_text, "variants": variants, "unknown_tags": unknown,
            "found_exclusive_line": excl is not None, "lines": lines, "other_color": 0.0,
            "unread_tags": unread, "_last_bottom": last_bottom}


def norm_name(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def name_matches(read: str, want: str) -> bool:
    """Exact name, allowing only a stray 1-2 character OCR scrap at either end
    ('r Gargantuan Black Balloon Cat' is fine; 'Gargantuan Black Balloon Cat King' is not)."""
    got, target = norm_name(read).split(), norm_name(want).split()
    if got == target:
        return True
    n = len(target)
    for i in range(len(got) - n + 1):
        if got[i:i + n] == target:
            extra = got[:i] + got[i + n:]
            return all(len(w) <= 2 for w in extra)
    return False


def tooltip_matches(info: dict, pet: dict) -> tuple[bool, str]:
    """Strict check: exact name, exact variant, shiny rule. Returns (ok, reason)."""
    if not info:
        return False, "no tooltip text"
    if not name_matches(info["name"], pet["name"]):
        return False, f"name '{info['name']}'"
    v = info["variants"]
    want = pet["variant"]
    if want in ("rainbow", "golden"):
        other = "golden" if want == "rainbow" else "rainbow"
        if want not in v or other in v:
            return False, f"variant tags '{info['tags']}'"
    else:  # normal
        if "rainbow" in v or "golden" in v:
            return False, f"variant tags '{info['tags']}'"
    shiny = pet["shiny"]
    if shiny is True and "shiny" not in v:
        return False, "not shiny"
    if shiny is False and "shiny" in v:
        return False, "is shiny"
    # anything on the variant line we couldn't read is treated as a mismatch, never as a pass
    if not info.get("found_exclusive_line", True):
        return False, f"couldn't find the 'Exclusive' line (read: {info.get('lines')})"
    if info["unknown_tags"]:
        return False, f"unreadable word(s) on the variant line {info['unknown_tags']}"
    if info.get("unread_tags"):
        return False, "; ".join(info["unread_tags"])
    return True, "match"


# --------------------------------------------------------------------------- #
# "Hey!" dialogs: read the dark body text above the Yes! button
# --------------------------------------------------------------------------- #
def read_dialog(screen: "Screen", img: np.ndarray, yes: "Match") -> dict:
    """Returns {'text', 'kind': 'teleport' | 'purchase' | 'gone' | 'full' | 'unknown', 'price': int | None}."""
    x0, x1 = yes.x - 0.15 * yes.w, yes.x + 2.25 * yes.w
    y0, y1 = yes.y - 5.3 * yes.h, yes.y - 0.1 * yes.h
    crop = screen.crop_points(img, (x0, y0, x1 - x0, y1 - y0))
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    dark = cv2.inRange(hsv, (0, 0, 0), (180, 90, 90))
    text = " ".join(ocr_text(cv2.bitwise_not(dark), config="--psm 6").split())
    low = text.lower()
    kind, price = "unknown", None
    if "purchase" in low:
        kind = "purchase"
        m = re.search(r"(\d[\d,\. ]*\d)\s*diamond", text, re.I)
        if m:
            price = parse_price(m.group(1).replace(" ", ""))
    elif "no longer" in low or "re-search" in low or "available here" in low:
        kind = "gone"                      # "Item is no longer available here. Do you want to re-search?"
    elif "closed or full" in low or ("server" in low and "full" in low):
        kind = "full"                      # "That server is closed or full! Search for another one?" (-> No)
    elif "search" in low or "teleport" in low:
        kind = "teleport"
    return {"text": text, "kind": kind, "price": price}


# --------------------------------------------------------------------------- #
# Favourites tiles: found on screen every time (no calibration)
# Every Gargantuan tile carries the same paw-crown badge on its top-left corner;
# the tile sits at a fixed offset from it (measured on your Favourites screenshots).
# --------------------------------------------------------------------------- #
CROWN_TPL = os.path.join(TPL_DIR, "garg_crown.png")
_TILE_DX, _TILE_DY, _TILE_SIZE = 0.264, 0.226, 2.755   # in crown widths
# ... and only the badge's big middle part: the whole one is easily missed on a 1080p screen, and in the first column
# and the top row, where the menu's edge and the search bar reach into it
BADGE_TPL = os.path.join(TPL_DIR, "garg_badge.png")
_BADGE_SIZE = 3.674                                    # in badge widths (its corner is the tile's corner)
# Titanic tiles wear a gold crown with a blue gem instead, sticking out above the tile's top-left corner
TITANIC_TPL = os.path.join(TPL_DIR, "titanic_crown.png")
_TIT_DX, _TIT_DY, _TIT_SIZE = 0.162, 0.243, 1.973       # in titanic-crown widths


def find_favourites(screen: "Screen", img: np.ndarray, threshold: float = 0.8) -> list[tuple]:
    """Favourite tiles (Gargantuan and Titanic) in reading order (left->right, top->bottom): [(x, y, size)] in points."""
    return [t[:3] for t in find_favourites_tiers(screen, img, threshold)]


def find_favourites_tiers(screen: "Screen", img: np.ndarray, threshold: float = 0.8) -> list[tuple]:
    """Like find_favourites, with each tile's kind: [(x, y, size, "Gargantuan"|"Titanic")]."""
    tiles = []
    for path, dx, dy, size, tier in ((BADGE_TPL, 0.0, 0.0, _BADGE_SIZE, "Gargantuan"),
                                     (CROWN_TPL, _TILE_DX, _TILE_DY, _TILE_SIZE, "Gargantuan"),
                                     (TITANIC_TPL, _TIT_DX, _TIT_DY, _TIT_SIZE, "Titanic")):
        if not os.path.exists(path):
            continue
        for m in screen.find_auto(path, img, threshold, max_hits=40):
            t = (m.x + dx * m.w, m.y + dy * m.w, size * m.w, tier)
            # never count one tile twice
            if all(abs(t[0] - u[0]) > 0.3 * t[2] or abs(t[1] - u[1]) > 0.3 * t[2] for u in tiles):
                tiles.append(t)
    return reading_order(tiles)


def reading_order(tiles: list, spot=lambda t: t[:3]) -> list:
    """Left to right, top to bottom. The tiles of one row aren't at exactly the same height (a Titanic's is found a bit
    lower than a Gargantuan's), so a new row begins where the next tile is at least half a tile lower.
    spot: gives (x, y, size) of a tile."""
    rows, half = [], float(np.median([spot(t)[2] for t in tiles])) * 0.5 if tiles else 0.0
    for t in sorted(tiles, key=lambda t: spot(t)[1]):
        if rows and spot(t)[1] - spot(rows[-1][0])[1] < half:
            rows[-1].append(t)
        else:
            rows.append([t])
    return [t for r in rows for t in sorted(r, key=lambda t: spot(t)[0])]


# --------------------------------------------------------------------------- #
# bring the RUNNING Roblox game to the front (never launches anything)
# --------------------------------------------------------------------------- #
def focus_roblox() -> tuple[bool, str]:
    if NATIVE:
        return W.focus_roblox()
    return False, "not on Windows or a Mac"


# --------------------------------------------------------------------------- #
# stop hotkey + top-left-corner stop
# --------------------------------------------------------------------------- #
def start_stop_hotkey(key: str, callback) -> str:
    """Calls callback() when `key` is pressed anywhere. Returns '' if listening, else why not."""
    if NATIVE:
        return W.start_stop_hotkey(key, callback)
    return "stop key only works on Windows and macOS"


_CORNER = {"cb": None, "started": False}


def start_corner_watch(callback, margin: int = 12, every: float = 0.03) -> None:
    """Calls callback() as soon as the mouse is in the top-left corner (checked ~30x a second,
    not only when the macro itself moves the mouse)."""
    _CORNER["cb"] = callback
    if _CORNER["started"]:
        return
    import threading

    def run():
        while True:
            cb = _CORNER["cb"]
            if cb:
                try:
                    x, y = W.cursor_pos() if NATIVE else _dev().position()
                    if x <= margin and y <= margin:
                        cb()
                except Exception:
                    pass
            time.sleep(every)

    _CORNER["started"] = True
    threading.Thread(target=run, daemon=True).start()


def stop_watchers() -> None:
    """Detach the hotkey and corner watcher from a finished run."""
    _CORNER["cb"] = None
    if NATIVE:
        W.stop_hotkey()


# every mouse/keyboard action asks this first, so a stop takes effect before the next click
STOP_CHECK = None


def _gate():
    if STOP_CHECK:
        STOP_CHECK()


# --------------------------------------------------------------------------- #
# notification (Windows / macOS banner + sound) and the same message in Discord
# --------------------------------------------------------------------------- #
def notify(title: str, message: str, sound: str = "Glass", image: str | None = None, ping: bool | str = False,
           buttons: list | None = None) -> None:
    try:
        import discord_hook as D
        if D.enabled():
            t = title.lower()
            color = (D.GREEN if "bought a pet" in t or "passed" in t or "reconnected" in t
                     else D.GOLD if "would have" in t
                     else D.RED if sound == "Basso" else D.PURPLE)
            D.event(title, message, color, image, ping, buttons)
    except Exception:
        pass
    if NATIVE:
        W.toast(title, message, sound)
