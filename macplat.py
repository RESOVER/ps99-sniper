"""macOS versions of everything that differs between computers: real mouse/keyboard events, finding the Roblox
window, what's on top of it, the clipboard, the stop key, sounds, notifications, screen capture and text reading.
Same functions (same names, same meaning) as winplat.py, so the macro itself doesn't care which computer it's on.

Uses only what macOS ships with, through PyObjC (Quartz, AppKit, Vision) - nothing extra for the user to install.

Coordinates: macOS "points" (what the mouse uses), global, top-left of the main display = (0, 0). A Retina screen has
2 pixels per point; capture() hands back pictures at the scale the caller asks for.

Permissions (System Settings > Privacy & Security), for the PS99 Sniper app:
  * Accessibility       - to move the mouse / click / type into Roblox
  * Screen Recording    - to see the game (and other windows' names)
  * Input Monitoring    - only for the stop key (the top-left mouse corner always works)
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

import numpy as np

import Quartz
from Quartz import (CGEventCreateKeyboardEvent, CGEventCreateMouseEvent, CGEventCreateScrollWheelEvent,
                    CGEventPost, CGEventSetFlags, CGEventSetIntegerValueField, kCGHIDEventTap)

NO_WINDOW = 0                       # (Windows-only flag; kept so shared code can pass it)


def dpi_aware() -> None:            # (Windows-only; macOS always works in points)
    pass


# --------------------------------------------------------------------------- permissions
def accessibility_ok(prompt: bool = False) -> bool:
    """Is this app allowed to send mouse / keyboard events (Accessibility)? prompt=True shows macOS's request."""
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: bool(prompt)}))
    except Exception:
        try:
            from ApplicationServices import AXIsProcessTrusted
            return bool(AXIsProcessTrusted())
        except Exception:
            return True                     # can't tell: don't block


def screen_recording_ok(prompt: bool = False) -> bool:
    """Is this app allowed to see the screen (Screen Recording)? prompt=True shows macOS's request (once)."""
    try:
        if prompt and hasattr(Quartz, "CGRequestScreenCaptureAccess"):
            return bool(Quartz.CGRequestScreenCaptureAccess())
        if hasattr(Quartz, "CGPreflightScreenCaptureAccess"):
            return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        pass
    return True


def open_privacy_settings(pane: str = "Accessibility") -> None:
    """Open System Settings at the right Privacy list (pane: Accessibility / ScreenCapture / ListenEvent)."""
    url = f"x-apple.systempreferences:com.apple.preference.security?Privacy_{pane}"
    try:
        subprocess.Popen(["open", url])
    except Exception:
        pass


# --------------------------------------------------------------------------- displays
def displays() -> list[tuple[float, float, float, float]]:
    """(left, top, width, height) in points of every active display; the main one first."""
    out = []
    try:
        err, ids, n = Quartz.CGGetActiveDisplayList(16, None, None)
        main = Quartz.CGMainDisplayID()
        for d in sorted(ids[:n], key=lambda d: d != main):
            b = Quartz.CGDisplayBounds(d)
            out.append((b.origin.x, b.origin.y, b.size.width, b.size.height))
    except Exception:
        pass
    if not out:
        b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
        out.append((b.origin.x, b.origin.y, b.size.width, b.size.height))
    return out


def pixels_per_point(display_index: int = 0) -> float:
    """2.0 on a Retina display, 1.0 on a normal one."""
    try:
        err, ids, n = Quartz.CGGetActiveDisplayList(16, None, None)
        main = Quartz.CGMainDisplayID()
        d = sorted(ids[:n], key=lambda d: d != main)[display_index]
        mode = Quartz.CGDisplayCopyDisplayMode(d)
        pw = Quartz.CGDisplayModeGetPixelWidth(mode)
        w = Quartz.CGDisplayModeGetWidth(mode)
        return max(1.0, pw / w) if w else 1.0
    except Exception:
        return 1.0


# --------------------------------------------------------------------------- windows
# CGWindowList: every on-screen window, front to back, with its owner app, title, layer and bounds (points).
_WL = {"t": 0.0, "list": []}
_ROBLOX = {"pid": None, "wid": None}
TITLE_BAR = 28                       # macOS title bar height (points) of a normal (not full-screen) window
_SYSTEM_OWNERS = {"window server", "dock", "systemuiserver", "control center", "controlcenter",
                  "notification center", "notificationcenter", "spotlight", "screenshot", "wallpaper",
                  "textinputmenuagent", "loginwindow"}


def _windows(max_age: float = 0.1) -> list[dict]:
    now = time.time()
    if now - _WL["t"] > max_age:
        opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
        raw = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
        lst = []
        for w in raw:
            b = w.get(Quartz.kCGWindowBounds) or {}
            lst.append({"wid": int(w.get(Quartz.kCGWindowNumber, 0)),
                        "pid": int(w.get(Quartz.kCGWindowOwnerPID, 0)),
                        "owner": str(w.get(Quartz.kCGWindowOwnerName) or ""),
                        "title": str(w.get(Quartz.kCGWindowName) or ""),
                        "layer": int(w.get(Quartz.kCGWindowLayer, 0)),
                        "alpha": float(w.get(Quartz.kCGWindowAlpha, 1.0)),
                        "x": float(b.get("X", 0)), "y": float(b.get("Y", 0)),
                        "w": float(b.get("Width", 0)), "h": float(b.get("Height", 0))})
        _WL["t"], _WL["list"] = now, lst
    return _WL["list"]


def _is_roblox(w: dict) -> bool:
    o = w["owner"].lower()
    return "roblox" in o and "studio" not in o and w["layer"] == 0 and w["w"] >= 300 and w["h"] >= 200


def find_roblox() -> dict | None:
    """The Roblox game window (the biggest normal window of the Roblox app that is on screen), or None."""
    best = None
    for w in _windows():
        if _is_roblox(w) and (best is None or w["w"] * w["h"] > best["w"] * best["h"]):
            best = w
    if best:
        _ROBLOX["pid"], _ROBLOX["wid"] = best["pid"], best["wid"]
    return best


def _full_screen(w: dict) -> bool:
    return any(abs(w["x"] - l) < 2 and abs(w["y"] - t) < 2 and abs(w["w"] - dw) < 2 and abs(w["h"] - dh) < 2
               for l, t, dw, dh in displays())


def roblox_rect():
    """The Roblox game area (inside the window, without its title bar) as (left, top, width, height) in points,
    or None if Roblox isn't on screen (not running, minimised, on another Space) or is tiny."""
    w = find_roblox()
    if not w:
        return None
    x, y, ww, hh = w["x"], w["y"], w["w"], w["h"]
    if not _full_screen(w) and hh > TITLE_BAR + 200:
        y, hh = y + TITLE_BAR, hh - TITLE_BAR
    return x, y, ww, hh


def _covers(w: dict, x: float, y: float) -> bool:
    return w["x"] <= x < w["x"] + w["w"] and w["y"] <= y < w["y"] + w["h"]


def _counts(w: dict) -> bool:
    """A window that would take a click (not invisible system bits: the menu bar's shadows, or the see-through
    full-screen windows the Dock and others keep over everything)."""
    if w["alpha"] <= 0.01 or w["w"] < 2 or w["h"] < 2:
        return False
    if w["layer"] < 0 or w["layer"] >= 1000:
        return False
    if w["layer"] != 0:
        if any(w["w"] >= 0.9 * dw and w["h"] >= 0.9 * dh for _, _, dw, dh in displays()):
            return False                                  # a see-through overlay as big as the screen
        if w["owner"].lower() in _SYSTEM_OWNERS:
            return w["owner"].lower() in ("notification center", "notificationcenter")
    return True


def window_at(x: float, y: float):
    """(window, its title) of the front-most window under point (x, y)."""
    for w in _windows():
        if _covers(w, x, y) and _counts(w):
            return w, (w["title"] or w["owner"])
    return None, ""


def roblox_at(x: float, y: float) -> tuple[bool, str]:
    """Is Roblox the window under (x, y)? -> (yes, title of what IS there)."""
    rb = find_roblox()
    if not rb:
        return True, ""                    # Roblox not found at all: nothing to compare with - don't block
    w, title = window_at(x, y)
    if w is None:
        return True, ""
    return w["pid"] == rb["pid"], title


def roblox_covered_by(rect) -> list[str]:
    """Names of other windows lying on top of the Roblox game area (sampled on a grid). rect: (l, t, w, h)."""
    rb = find_roblox()
    if not rb or not rect:
        return []
    l, t, w, h = rect
    seen: dict[str, int] = {}
    for i in range(1, 8):
        for j in range(1, 6):
            win, title = window_at(l + w * i / 8, t + h * j / 6)
            if win and win["pid"] != rb["pid"]:
                seen[title or "?"] = seen.get(title or "?", 0) + 1
    return [k for k, n in seen.items() if n >= 2]       # (a tiny tooltip on one point doesn't count)


def focus_roblox() -> tuple[bool, str]:
    """Bring the RUNNING Roblox game to the front (never launches it)."""
    try:
        from AppKit import NSApplicationActivationPolicyRegular, NSWorkspace
    except Exception as e:
        return False, f"can't talk to macOS ({e})"
    ws = NSWorkspace.sharedWorkspace()
    best = None
    for app in ws.runningApplications():
        name = str(app.localizedName() or "")
        bid = str(app.bundleIdentifier() or "")
        low = (name + " " + bid).lower()
        if "roblox" not in low or "studio" in low:
            continue
        if app.activationPolicy() != NSApplicationActivationPolicyRegular:
            continue                                  # helpers / background bits, not the game window
        score = 2 if "player" in low else 1
        if best is None or score > best[0]:
            best = (score, app, name)
    if not best:
        return False, "Roblox isn't running"
    app = best[1]
    if app.isHidden():
        app.unhide()
    for opts in ((1 << 1) | (1 << 0), 1 << 1, 0):     # AllWindows | IgnoringOtherApps (older macOS), ...
        try:
            app.activateWithOptions_(opts)
            break
        except Exception:
            continue
    for _ in range(12):
        time.sleep(0.1)
        front = ws.frontmostApplication()
        if front is not None and front.processIdentifier() == app.processIdentifier():
            return True, best[2]
    # macOS 14+ can refuse a background app's activation request: ask through System Events-free AppleScript
    try:
        subprocess.run(["osascript", "-e", f'tell application id "{app.bundleIdentifier()}" to activate'],
                       timeout=3, capture_output=True)
    except Exception:
        pass
    time.sleep(0.3)
    front = ws.frontmostApplication()
    return (front is not None and front.processIdentifier() == app.processIdentifier()), best[2]


# --------------------------------------------------------------------------- real mouse / keyboard input
# Quartz events posted at the HID level look to Roblox exactly like a real mouse and keyboard.
_MOUSE = {"down": False}
_HELD: set[str] = set()              # modifier keys held down right now (their flags go on every key event)


def cursor_pos() -> tuple[float, float]:
    p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return p.x, p.y


def _post_mouse(kind, x: float, y: float, clicks: int = 1) -> None:
    e = CGEventCreateMouseEvent(None, kind, (float(x), float(y)), Quartz.kCGMouseButtonLeft)
    if kind in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        CGEventSetIntegerValueField(e, Quartz.kCGMouseEventClickState, clicks)
    if _HELD:
        CGEventSetFlags(e, _flags())
    CGEventPost(kCGHIDEventTap, e)


def move_to(x: float, y: float) -> None:
    """A real mouse move to point (x, y) on the desktop (any display)."""
    _post_mouse(Quartz.kCGEventLeftMouseDragged if _MOUSE["down"] else Quartz.kCGEventMouseMoved, x, y)


def wiggle(x: float, y: float, px: int = 2) -> None:
    """Move off by a couple of points and back with real moves, so the game surely sees the mouse there."""
    move_to(x + px, y)
    time.sleep(0.02)          # (a frame apart, so the game sees two moves over the button, not one)
    move_to(x, y)


def mouse_down() -> None:
    x, y = cursor_pos()
    _MOUSE["down"] = True
    _post_mouse(Quartz.kCGEventLeftMouseDown, x, y)


def mouse_up() -> None:
    x, y = cursor_pos()
    _MOUSE["down"] = False
    _post_mouse(Quartz.kCGEventLeftMouseUp, x, y)


def scroll(clicks: int) -> None:
    """Mouse wheel: positive = up (like pyautogui.scroll)."""
    step = 1 if clicks > 0 else -1
    for _ in range(abs(int(clicks))):              # one notch at a time, like a real wheel
        e = CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 1, step)
        CGEventPost(kCGHIDEventTap, e)
        time.sleep(0.004)


# macOS virtual key codes (kVK_*)
_KC = {"a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13,
       "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25,
       "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38,
       "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "`": 50,
       "enter": 36, "return": 36, "tab": 48, "space": 49, " ": 49, "backspace": 51, "esc": 53, "escape": 53,
       "delete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
       "left": 123, "right": 124, "down": 125, "up": 126,
       "command": 55, "cmd": 55, "shift": 56, "capslock": 57, "option": 58, "alt": 58, "ctrl": 59, "control": 59,
       "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
       "f10": 109, "f11": 103, "f12": 111}
_SHIFTED = {'!': '1', '@': '2', '#': '3', '$': '4', '%': '5', '^': '6', '&': '7', '*': '8', '(': '9', ')': '0',
            '_': '-', '+': '=', '{': '[', '}': ']', '|': '\\', ':': ';', '"': "'", '<': ',', '>': '.', '?': '/',
            '~': '`'}
_MODS = {"command": Quartz.kCGEventFlagMaskCommand, "shift": Quartz.kCGEventFlagMaskShift,
         "option": Quartz.kCGEventFlagMaskAlternate, "ctrl": Quartz.kCGEventFlagMaskControl}
_MOD_ALIAS = {"cmd": "command", "command": "command", "shift": "shift", "option": "option", "alt": "option",
              "ctrl": "ctrl", "control": "ctrl"}


def _flags() -> int:
    f = 0
    for m in _HELD:
        f |= _MODS[m]
    return f


def _post_key(code: int, down: bool, extra_flags: int = 0) -> None:
    e = CGEventCreateKeyboardEvent(None, code, down)
    CGEventSetFlags(e, _flags() | extra_flags)
    CGEventPost(kCGHIDEventTap, e)


def _code(key: str) -> tuple[int, int]:
    """(key code, extra modifier flags) for a key name or a single character."""
    k = str(key)
    low = k.lower()
    if low in _KC:
        return _KC[low], (Quartz.kCGEventFlagMaskShift if len(k) == 1 and k.isalpha() and k.isupper() else 0)
    if k in _SHIFTED:
        return _KC[_SHIFTED[k]], Quartz.kCGEventFlagMaskShift
    raise ValueError(f"unknown key: {key}")


def key_down(key: str) -> None:
    mod = _MOD_ALIAS.get(str(key).lower())
    code, extra = _code(key)
    if mod:
        _HELD.add(mod)
    _post_key(code, True, extra)


def key_up(key: str) -> None:
    mod = _MOD_ALIAS.get(str(key).lower())
    code, extra = _code(key)
    if mod:
        _HELD.discard(mod)
    _post_key(code, False, extra)


# --------------------------------------------------------------------------- stop key
# A listen-only event tap that only compares key codes (needs Input Monitoring). If macOS refuses it, the key
# state is polled instead (works on some macOS versions without the permission). The mouse corner always works.
MAC_KEYCODES = {f"f{i}": _KC[f"f{i}"] for i in range(1, 13)}
MAC_KEYCODES.update({"escape": 53, "esc": 53})
_MISSION_CONTROL = 160               # a MacBook's F3 key without fn (Mission Control) also stops the macro
_HOTKEY = {"code": None, "cb": None, "started": False, "err": ""}


def _hit(code: int) -> bool:
    want = _HOTKEY["code"]
    return code == want or (want == _KC["f3"] and code == _MISSION_CONTROL)


def start_stop_hotkey(key: str, callback) -> str:
    """Calls callback() when `key` is pressed anywhere. One listener per app; each Start just points it at the
    new run. Returns '' if listening, else why not."""
    code = MAC_KEYCODES.get(str(key).lower())
    if code is None:
        return f"unknown stop key '{key}'"
    _HOTKEY["code"], _HOTKEY["cb"] = code, callback
    if _HOTKEY["started"]:
        return _HOTKEY["err"]
    ready = threading.Event()

    def fire():
        cb = _HOTKEY["cb"]
        if cb:
            try:
                cb()
            except Exception:
                pass

    def tap_cb(proxy, etype, event, refcon):
        try:
            if etype == Quartz.kCGEventKeyDown and \
                    _hit(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)):
                fire()
            elif etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(_HOTKEY.get("tap"), True)     # macOS switched it off: back on
        except Exception:
            pass
        return event

    def poll():
        was = False
        while True:
            try:
                down = bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateHIDSystemState, _HOTKEY["code"]))
            except Exception:
                return
            if down and not was:
                fire()
            was = down
            time.sleep(0.015)

    def run():
        tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                      Quartz.kCGEventTapOptionListenOnly,
                                      Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown), tap_cb, None)
        if not tap:
            _HOTKEY["err"] = ""
            threading.Thread(target=poll, daemon=True).start()
            _HOTKEY["polling"] = True
            ready.set()
            return
        _HOTKEY["tap"] = tap
        src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), src, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        ready.set()
        Quartz.CFRunLoopRun()

    _HOTKEY["started"] = True
    threading.Thread(target=run, daemon=True).start()
    ready.wait(2)
    return _HOTKEY["err"]


def stop_hotkey() -> None:
    _HOTKEY["cb"] = None


def hotkey_mode() -> str:
    """'tap' (event tap: always sees the key), 'poll' (key state polling) or '' (not started)."""
    return "tap" if _HOTKEY.get("tap") else "poll" if _HOTKEY.get("polling") else ""


# --------------------------------------------------------------------------- clipboard
def get_clipboard() -> str | None:
    try:
        from AppKit import NSPasteboard, NSPasteboardTypeString
        s = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
        return None if s is None else str(s)
    except Exception:
        return None


def set_clipboard(text: str) -> bool:
    try:
        from AppKit import NSPasteboard, NSPasteboardTypeString
        pb = NSPasteboard.generalPasteboard()
        pb.clearContents()
        return bool(pb.setString_forType_(str(text), NSPasteboardTypeString))
    except Exception:
        return False


# --------------------------------------------------------------------------- sound + notifications
def beep(kind: str = "Tink") -> None:
    path = f"/System/Library/Sounds/{kind}.aiff"
    if not os.path.exists(path):
        path = "/System/Library/Sounds/Tink.aiff"
    try:
        subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _q(t) -> str:
    return '"' + str(t).replace("\\", "\\\\").replace('"', '\\"') + '"'


def toast(title: str, message: str, sound: str = "Glass") -> None:
    """A macOS notification banner with a sound (never slows the macro)."""
    try:
        subprocess.Popen(["osascript", "-e", f"display notification {_q(str(message)[:250])} with title "
                          f"{_q(str(title)[:120])} sound name {_q(sound)}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        beep(sound)


def remove_tray_icon() -> None:      # (Windows-only)
    pass


def open_folder(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
        subprocess.Popen(["open", path])
    except Exception:
        pass


# --------------------------------------------------------------------------- screen capture
# The plain way (fastcap_mac.py's ScreenCaptureKit stream is the fast way; this is its fallback and its check):
# CGWindowListCreateImage of just the asked-for area (what you see = what gets clicked), through mss (plain ctypes:
# measured 2-3x quicker than going through PyObjC). On a Retina screen the full-resolution picture is shrunk to the
# scale the macro works at; when that scale is 1 or less the half-size ("nominal") picture is taken directly,
# about 4x less work.
_MSS = threading.local()


def capture(box: dict, scale: float):
    """box = {"left", "top", "width", "height"} in points. Returns a BGR picture of
    (round(width*scale) x round(height*scale)) pixels, or None if macOS gave nothing."""
    import cv2
    import mss
    import mss.darwin as md
    m = getattr(_MSS, "m", None)
    if m is None:
        m = _MSS.m = mss.mss()
    full = md.kCGWindowImageBoundsIgnoreFraming | md.kCGWindowImageShouldBeOpaque
    md.IMAGE_OPTIONS = full | (md.kCGWindowImageNominalResolution if scale <= 1.0 else 0)
    shot = m.grab({"left": int(round(box["left"])), "top": int(round(box["top"])),
                   "width": max(1, int(round(box["width"]))), "height": max(1, int(round(box["height"])))})
    arr = np.asarray(shot)
    if arr.size == 0:
        return None
    bgr = arr[:, :, :3]
    tw, th = max(1, int(round(box["width"] * scale))), max(1, int(round(box["height"] * scale)))
    if (bgr.shape[1], bgr.shape[0]) != (tw, th):
        return cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA if bgr.shape[1] > tw else cv2.INTER_LINEAR)
    return np.ascontiguousarray(bgr)


# --------------------------------------------------------------------------- text reading (Apple Vision)
# The same engine as Live Text: fast (Neural Engine on Apple Silicon), accurate, built into macOS 10.15+.
_VISION = {"ok": None}
# (Always Vision's "accurate" level: measured on the hover panel, the quicker level misread "Rainbow" - and a missed
# variant is exactly what must never happen.)


def vision_available() -> bool:
    if _VISION["ok"] is None:
        try:
            import Vision  # noqa: F401
            _VISION["ok"] = hasattr(Vision, "VNRecognizeTextRequest")
        except Exception:
            _VISION["ok"] = False
    return bool(_VISION["ok"])


def ocr_lines(img, fast: bool = False, words: list[str] | None = None) -> list[tuple[float, float, float, str]]:
    """Read the text in a picture (BGR, BGRA or grey numpy array): one Vision request for the whole picture.
    Returns [(top, bottom, left, text)] per line, in the picture's pixels, top to bottom.
    No spelling correction (pet names and prices aren't dictionary words)."""
    import cv2
    import objc
    import Vision
    from Foundation import NSData
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    H, W = img.shape[:2]
    ok, png = cv2.imencode(".png", img)
    if not ok:
        return []
    with objc.autorelease_pool():
        raw = png.tobytes()
        data = NSData.dataWithBytes_length_(raw, len(raw))
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelFast if fast
                                 else Vision.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        try:
            req.setRecognitionLanguages_(["en-US"])
        except Exception:
            pass
        if words:
            try:
                req.setCustomWords_(list(words))
            except Exception:
                pass
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            return []
        boxes = []
        for o in (req.results() or []):
            cands = o.topCandidates_(1)
            if not cands:
                continue
            bb = o.boundingBox()                       # normalised, origin bottom-left
            top = (1.0 - bb.origin.y - bb.size.height) * H
            boxes.append([top, top + bb.size.height * H, bb.origin.x * W, str(cands[0].string())])
    # one line = boxes whose centres are within half a line height of each other; left to right inside it
    boxes.sort(key=lambda b: (b[0] + b[1]) / 2)
    out = []
    for b in boxes:
        c, hgt = (b[0] + b[1]) / 2, b[1] - b[0]
        if out:
            L = out[-1]
            if abs(c - (L[0] + L[1]) / 2) <= max(hgt, L[1] - L[0]) * 0.5:
                L[4].append((b[2], b[3]))
                L[0], L[1], L[2] = min(L[0], b[0]), max(L[1], b[1]), min(L[2], b[2])
                continue
        out.append([b[0], b[1], b[2], None, [(b[2], b[3])]])
    return [(t, bt, lf, " ".join(s for _, s in sorted(parts))) for t, bt, lf, _, parts in out]


def ocr(img, fast: bool = False, words: list[str] | None = None) -> list[str]:
    """The lines of text in a picture, top to bottom (see ocr_lines)."""
    return [t for _, _, _, t in ocr_lines(img, fast, words)]
