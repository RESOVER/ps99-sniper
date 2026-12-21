#!/usr/bin/env python3
"""Calibration tool for the PS99 Trade Terminal sniper.

Every step works the same way:
  1. Get the game into the state described, then press Enter in this Terminal window.
  2. Switch to Roblox (Cmd+Tab). A screenshot is taken after a short countdown.
  3. A window opens with that screenshot. Drag a box around the thing asked for,
     then press ENTER or SPACE to confirm (press C to cancel/skip).
     If the window is hidden behind Roblox, Cmd+Tab to "python".

Usage:
  python3 calibrate.py                 # guided setup of everything
  python3 calibrate.py list            # show what is calibrated
  python3 calibrate.py one join_button # redo a single item
  python3 calibrate.py font            # teach/correct the booth price reader (e.g. to learn k and t)
  python3 calibrate.py test            # check every template/region against the current screen
"""
from __future__ import annotations

import os
import sys
import time

import cv2

import ps99lib as L

# name, kind, required, instruction
#   kind: template -> saved as templates/<name>.png (matched on screen)
#         point    -> the CENTER of the box you drag is saved as a click position
#         region   -> the box itself is saved (used for OCR / tile cropping)
ITEMS = [
    # ---- included: cut from your screenshots, matched at any UI size. Redo only if `test` can't see them.
    ("terminal_open", "template", False, "INCLUDED (the terminal's Favourites star - booths don't have it)."),
    ("favourites_button", "template", False, "INCLUDED. Box: the gold-star Favourites button in the terminal."),
    ("supercomputer_icon", "template", False, "INCLUDED. Box: the Supercomputer icon on the left HUD (next to FREE HUGE!)."),
    ("trading_terminal_button", "template", False, "INCLUDED. Box: the 'Trading Terminal' tile inside the Supercomputer."),
    ("interact_prompt", "template", False, "INCLUDED. Box: the big 'E' prompt shown when you stand at a booth."),
    ("close_button", "template", False, "INCLUDED. Box: a red X close button (same on booth / Supercomputer / terminal)."),
    ("booth_open", "template", False, "INCLUDED. Box: the monitor/cat icon top-left of an open booth."),
    ("booth_search", "template", False, "INCLUDED. Box: the empty 'Search' bar of an open booth."),
    ("price_diamond", "template", False, "INCLUDED. Box: ONE blue diamond next to a price under a booth tile."),
    ("yes_button", "template", False, "INCLUDED. The green 'Yes!' (teleport and purchase dialogs)."),
    ("no_button", "template", False, "INCLUDED. The red 'No' (used to back out of a purchase)."),
    ("ok_button", "template", False, "INCLUDED. The green 'Ok!' (not-found and purchase-successful dialogs)."),
    ("no_listings", "template", False, "INCLUDED. 'Unable to locate item!'"),
    ("search_complete", "template", False, "INCLUDED. 'Searching is complete! Teleport to server?'"),
    ("server_full", "template", False, "INCLUDED. Roblox's 'Teleport Failed' title."),
    ("roblox_ok", "template", False, "INCLUDED. The white 'Ok' of the Teleport Failed box."),
    ("buy_button", "template", False, "INCLUDED. The left end (diamond) of the green price button in a booth."),
    ("purchase_success", "template", False, "INCLUDED. 'successful!' from 'Purchase successful!'"),
    # ---- the only things you capture: where your favourites are
    ("tile_1", "region", True,
     "Open the terminal on Favourites (gold star). Box: exactly the FIRST favourite pet tile."),
    ("tile_2", "point", False,
     "Same screen. Box: the SECOND favourite tile (lets you use tile: 2, 3, 4). C to skip."),
    ("tile_5", "point", False,
     "Same screen. Box: the first tile of the SECOND row of favourites (lets you use tile: 5+). C to skip."),
]


def countdown(seconds: int) -> None:
    for i in range(seconds, 0, -1):
        print(f"   capturing in {i}...", end="\r", flush=True)
        time.sleep(1)
    print(" " * 30, end="\r")


def snap(screen: L.Screen, delay: int = 4):
    input("   Press Enter, then switch to Roblox... ")
    countdown(delay)
    img = screen.grab()
    L.beep()
    return img


def select_box(img, title: str):
    """Show the screenshot scaled to fit, let the user drag a box. Returns box in PIXELS."""
    h, w = img.shape[:2]
    disp = min(1.0, 1400 / w, 850 / h)
    shown = cv2.resize(img, None, fx=disp, fy=disp, interpolation=cv2.INTER_AREA)
    win = f"{title}  -  drag a box, ENTER to confirm, C to skip"
    cv2.namedWindow(win, cv2.WINDOW_AUTOSIZE)
    x, y, bw, bh = cv2.selectROI(win, shown, showCrosshair=True, fromCenter=False)
    cv2.destroyAllWindows()
    for _ in range(5):
        cv2.waitKey(1)
    if bw == 0 or bh == 0:
        return None
    return (int(x / disp), int(y / disp), int(bw / disp), int(bh / disp))


def px_to_points(screen: L.Screen, box):
    s = screen.scale
    return [box[0] / s, box[1] / s, box[2] / s, box[3] / s]


def capture(screen: L.Screen, cal: dict, name: str, kind: str, instruction: str) -> bool:
    print(f"\n== {name} ({kind}) ==\n   {instruction}")
    img = snap(screen)
    box = select_box(img, name)
    if box is None:
        print("   skipped.")
        return False
    x, y, w, h = box
    if kind == "template":
        os.makedirs(L.TPL_DIR, exist_ok=True)
        cv2.imwrite(os.path.join(L.TPL_DIR, f"{name}.png"), img[y:y + h, x:x + w])
        print(f"   saved templates/{name}.png ({w}x{h}px)")
    elif kind == "point":
        r = px_to_points(screen, box)
        cal["points"][name] = [r[0] + r[2] / 2, r[1] + r[3] / 2]
        print(f"   saved point {name} = ({cal['points'][name][0]:.0f}, {cal['points'][name][1]:.0f})")
    elif kind == "region":
        cal["regions"][name] = px_to_points(screen, box)
        print(f"   saved region {name} = {[round(v) for v in cal['regions'][name]]}")
    L.save_calibration(cal)
    return True


def have(cal: dict, name: str, kind: str) -> bool:
    if kind == "template":
        return os.path.exists(os.path.join(L.TPL_DIR, f"{name}.png"))
    if kind == "point":
        return name in cal["points"]
    return name in cal["regions"]


def cmd_list(cal: dict) -> None:
    print("\nCalibration status:")
    for name, kind, req, _ in ITEMS:
        mark = "OK " if have(cal, name, kind) else ("MISSING" if req else "-  ")
        print(f"  [{mark:7}] {name:15} {kind:8} {'required' if req else 'optional'}")
    known = sorted(set(L.FONT.y.tolist()))
    print(f"\nPrice font knows: {' '.join(known) if known else '(nothing!)'}"
          f"   missing: {' '.join(sorted(set('0123456789kmbt') - set(known))) or 'none'}")


def cmd_font(screen: L.Screen) -> None:
    """Teach the price reader from a real booth: confirm or correct each reading."""
    import subprocess
    print("\n== teach the price font ==\n   Open a booth with lots of prices (ideally with k and t prices too).")
    img = snap(screen)
    hits = screen.find_auto(os.path.join(L.TPL_DIR, "price_diamond.png"), img, 0.85, max_hits=120, speed=1.0)
    hits.sort(key=lambda h: (round(h.y / max(h.h, 1)), h.x))
    if not hits:
        print("   no prices found - recapture price_diamond with: calibrate.py one price_diamond")
        return
    dbg = img.copy()
    s = screen.scale
    for i, h in enumerate(hits, 1):
        cv2.putText(dbg, str(i), (int(h.x * s) - 10, int(h.y * s) - 4), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 255), 3)
    os.makedirs(L.LOG_DIR, exist_ok=True)
    out = os.path.join(L.LOG_DIR, "font_numbers.png")
    cv2.imwrite(out, dbg)
    subprocess.Popen(["open", out])
    print(f"   Opened {os.path.relpath(out, L.BASE)} with numbers next to each price.\n"
          "   For each one: press Enter if the reading is right, type the correct price (e.g. 1.25t), or 's' to skip.")
    added = 0
    for i, h in enumerate(hits, 1):
        crop = screen.crop_points(img, L.grid_price_region(h))
        text, val = L.FONT.read(crop)
        ans = input(f"   #{i}: reads '{text or '?'}' > ").strip().lower()
        if ans == "s":
            continue
        label = ans or text
        if not label or L.parse_price(label) is None or "?" in label:
            print("      skipped (type the real value)")
            continue
        glyphs, hd = L.segment_glyphs(crop)
        if L.FONT.add(glyphs, hd, label):
            added += 1
        else:
            print("      couldn't split that one cleanly - skipped")
    L.FONT.save()
    print(f"   learned from {added} prices. Known characters: {' '.join(sorted(set(L.FONT.y.tolist())))}")


def cmd_test(screen: L.Screen, cal: dict) -> None:
    import yaml
    cfg = yaml.safe_load(open(L.CFG_PATH)) if os.path.exists(L.CFG_PATH) else {}
    thr = (cfg.get("settings") or {}).get("match_threshold", 0.82)
    print("\nTest: put the game in any state; every template will be scored against it.")
    img = snap(screen)
    os.makedirs(L.LOG_DIR, exist_ok=True)
    dbg = img.copy()
    for name, kind, _, _ in ITEMS:
        if kind != "template" or not have(cal, name, kind):
            continue
        path = os.path.join(L.TPL_DIR, f"{name}.png")
        hits = screen.find_all(path, img, -1, scales=screen.ui_scales, max_hits=1,
                               speed=1.0 if name == "price_diamond" else None)
        m = hits[0] if hits else None
        score = m.score if m else 0
        flag = "VISIBLE" if score >= thr else "not visible"
        size = f" at {m.w * screen.scale / screen.template(path).shape[1]:.2f}x size" if m else ""
        print(f"  {name:24} score {score:.3f}{size}  -> {flag}")
        if m and score >= thr:
            s = screen.scale
            cv2.rectangle(dbg, (int(m.x * s), int(m.y * s)), (int((m.x + m.w) * s), int((m.y + m.h) * s)), (0, 0, 255), 4)
            cv2.putText(dbg, name, (int(m.x * s), int(m.y * s) - 8), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
    if "prompt_price" in cal["regions"]:
        crop = screen.crop_points(img, cal["regions"]["prompt_price"])
        price, raw = L.read_price(crop, os.path.join(L.LOG_DIR, "test_prompt_price.png"))
        print(f"  prompt_price OCR -> {L.fmt_price(price)}   (raw: {raw})")
    hits = screen.find_auto(os.path.join(L.TPL_DIR, "price_diamond.png"), img, 0.85, max_hits=120, speed=1.0)
    if hits:
        hits.sort(key=lambda h: (round(h.y / max(h.h, 1)), h.x))
        reads = [L.FONT.read(screen.crop_points(img, L.grid_price_region(h)))[0] or "?" for h in hits]
        print(f"  booth prices ({len(hits)}): {', '.join(reads)}")
    box = L.find_tooltip(img)
    if box:
        x, y, w, h = box
        info = L.read_tooltip(img[y:y + h, x:x + w])
        print(f"  tooltip: name='{info['name']}'  tags='{info['tags']}'  variants={sorted(info['variants']) or 'none'}")
    out = os.path.join(L.LOG_DIR, "test_matches.png")
    cv2.imwrite(out, dbg)
    print(f"\nAnnotated screenshot: {os.path.relpath(out, L.BASE)}")


def main() -> None:
    screen = L.Screen(speed_scale=1.0)
    cal = L.load_calibration()
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        print(f"Screen: {screen.mon['width']}x{screen.mon['height']} points, {screen.scale:.1f}x pixels per point")
        for name, kind, req, instr in ITEMS:
            if have(cal, name, kind):
                if instr.startswith("INCLUDED"):
                    continue
                again = input(f"\n{name} already calibrated. Redo? [y/N] ").strip().lower()
                if again != "y":
                    continue
            capture(screen, cal, name, kind, instr)
        print("\nNext: python3 calibrate.py font   (teaches the price reader k and t, and checks it on your screen)")
        cmd_list(cal)
    elif args[0] == "list":
        cmd_list(cal)
    elif args[0] == "one" and len(args) > 1:
        item = next((i for i in ITEMS if i[0] == args[1]), None)
        if not item:
            sys.exit(f"Unknown item. Choose from: {', '.join(i[0] for i in ITEMS)}")
        capture(screen, cal, item[0], item[1], item[3])
    elif args[0] == "font":
        cmd_font(screen)
    elif args[0] == "test":
        cmd_test(screen, cal)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
