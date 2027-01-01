"""Quick check that everything inside the app works on this computer (run: "PS99 Sniper.exe --selftest", or on a
Mac: "PS99 Sniper.app/Contents/MacOS/PS99 Sniper" --selftest).
Used by the automatic Windows and Mac builds, and handy if something seems broken on a friend's computer.
Writes the result to logs/selftest.txt."""
import os
import sys
import time
import traceback

import paths as P


def main() -> int:
    out, ok_all = [], True

    def check(name, fn):
        nonlocal ok_all
        t = time.time()
        try:
            res = fn()
            out.append(f"PASS  {name}  ({time.time() - t:.2f}s)  {res if res is not None else ''}")
        except Exception as e:
            ok_all = False
            out.append(f"FAIL  {name}: {e}\n" + "".join(traceback.format_exc().splitlines(True)[-4:]))

    data = os.path.join(P.APP_DIR, "selftest_data")

    def imports():
        import cv2, numpy, mss, yaml, PIL, customtkinter  # noqa: F401
        if P.IS_MAC:
            import Quartz, AppKit, Vision, objc, macplat  # noqa: F401
        else:
            import pytesseract  # noqa: F401
        import ps99lib, sniper, recognizer, discord_hook, discord_bot, websocket, menu, updater  # noqa: F401
        import card
        pic = card.draw("Cheapest seen", "Last 24 hours", [{"name": "Titanic Trick Or Treat Hippo", "variant": "Golden",
                        "icon": None, "price": "5b", "note": "Bought 9:31 AM", "good": True}], "1 bought for 5b.")
        assert pic[:4] == b"\x89PNG", "the /status picture couldn't be drawn"
        return f"python {sys.version.split()[0]}, opencv {cv2.__version__}"

    def screen():
        import ps99lib as L
        s = L.Screen()
        img = s.grab()
        assert img.shape[0] > 100 and img.shape[1] > 100, img.shape
        res = f"area {img.shape[1]}x{img.shape[0]}, scale {s.scale:.2f}"
        if P.IS_WIN:
            import fastcap
            t = time.time()
            for _ in range(20):
                s.grab()
            fast = (time.time() - t) / 20
            t = time.time()
            for _ in range(20):
                s._grab_mss(dict(s.mon))
            slow = (time.time() - t) / 20
            res += f"; fast capture {fastcap.status()}: {fast * 1000:.1f} ms/grab vs normal {slow * 1000:.1f} ms"
        if P.IS_MAC:
            import cv2
            import numpy as np
            import fastcap_mac
            mon = dict(s.mon)
            t = time.time()
            for _ in range(10):
                b = s._grab_plain_mac(mon, s.scale)
            slow = (time.time() - t) / 10
            a = s.grab()
            diff = float(np.mean(cv2.absdiff(a, b))) if a.shape == b.shape else 99.0
            assert diff < 12, f"capture differs from the plain picture (mean difference {diff:.1f})"
            res += (f"; plain capture {slow * 1000:.1f} ms/grab; fast capture (ScreenCaptureKit) "
                    f"{fastcap_mac.status()}; same picture (mean diff {diff:.1f})")
        return res

    def tesseract():
        import cv2, numpy as np, ps99lib as L
        img = np.full((90, 600, 3), 255, np.uint8)
        cv2.putText(img, "Purchase 12345", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3)
        t = time.time()
        txt = L.ocr_text(img)
        took = time.time() - t
        assert "12345" in txt, f"read {txt!r}"
        if P.IS_MAC and L.W.vision_available():
            t = time.time()
            L.ocr_text(img)
            return f"Apple Vision ({took * 1000:.0f} ms first, {(time.time() - t) * 1000:.0f} ms after)"
        import pytesseract
        return f"tesseract {pytesseract.get_tesseract_version()}"

    def hey_dialogs():
        # the in-game "Hey!" dialogs, read exactly as the macro does (the purchase price check guards your diamonds)
        import cv2, ps99lib as L
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 1.0, {}
        want = {"purchase": ("purchase", 24000000), "teleport": ("teleport", None), "gone": ("gone", None)}
        got = []
        for name, (kind, price) in want.items():
            img = cv2.imread(os.path.join(data, f"dialog_{name}.png"))
            yes = sc.find(os.path.join(L.TPL_DIR, "yes_button.png"), img, 0.8, scales=L.Screen.ui_scales)
            assert yes, f"{name}: no Yes! button"
            d = L.read_dialog(sc, img, yes)
            assert d["kind"] == kind and d["price"] == price, f"{name}: read {d}"
            got.append(f"{kind}{' ' + format(price, ',') if price else ''}")
        # "Would you like to restore your booth listings?" (its seller left as E was pressed): found, and only there
        ask = os.path.join(L.TPL_DIR, "restore_question.png")
        for name in ("booth", *want):
            hit = sc.find(ask, cv2.imread(os.path.join(data, f"dialog_{name}.png")), 0.8, scales=[x / 50 for x in range(30, 125)])
            assert bool(hit) == (name == "booth"), f"restore question in dialog_{name}: {hit}"
        return "read: " + ", ".join(got) + ", restore booth"

    def hover_panel():
        import cv2, ps99lib as L
        tip = cv2.imread(os.path.join(data, "tooltip.png"))
        t = time.time()
        r = L.read_tooltip(tip)
        took = time.time() - t
        assert r and r["name"] == "Huge Wishful Pegasus" and r["variants"] == {"rainbow"}, f"read {r}"
        # a card whose name wraps, with a shorter 2nd line ("Shark" has no letter below the line; it was once missed)
        r = L.read_tooltip(cv2.imread(os.path.join(data, "tooltip_two_lines.png")))
        ok, why = L.tooltip_matches(r, {"name": "Titanic Bead Jelly Shark", "variant": "normal", "shiny": False})
        assert ok, f"two-line name: {why}"
        price = L.FONT.read(cv2.imread(os.path.join(data, "price_485b.png")))      # (once read as "4.?")
        assert price == ("4.85b", 4850000000), f"price tag 4.85b read as {price}"
        # a fresh start has to learn the size of the game's buttons from the Supercomputer icon alone
        import numpy as np
        scr = L.Screen.__new__(L.Screen)
        scr.scale, scr.speed, scr._tpl_cache = 1.0, 0.5, {}
        icon, button = (os.path.join(L.TPL_DIR, n + ".png") for n in ("supercomputer_icon", "trading_terminal_button"))
        rng = np.random.default_rng(1)
        game = cv2.resize(rng.integers(60, 200, (40, 70, 3), np.uint8), (1920, 1009), interpolation=cv2.INTER_CUBIC)
        a = cv2.imread(icon)
        game[500:500 + a.shape[0], 140:140 + a.shape[1]] = a
        assert not scr.find_auto(button, game, 0.82), "saw a button that isn't there"
        assert scr.find_auto(icon, game, 0.82), "the Supercomputer icon wasn't seen"
        b = cv2.resize(cv2.imread(button), None, fx=0.539, fy=0.539, interpolation=cv2.INTER_AREA)
        game[400:400 + b.shape[0], 900:900 + b.shape[1]] = b
        assert scr.find_auto(button, game, 0.82), f"'Trading Terminal' wasn't seen right away (size {scr.ui_factor:.2f})"
        price = L.FONT.read(cv2.imread(os.path.join(data, "price_1t.png")))
        assert price == ("1t", 10 ** 12), f"price tag 1t read as {price}"
        return f"read 'Huge Wishful Pegasus' (Rainbow) in {took * 1000:.0f} ms, and the two-line 'Titanic Bead Jelly / Shark'"

    def mac():
        import macplat as M
        import ps99lib as L
        d = M.displays()[0]
        acc, scr = M.accessibility_ok(), M.screen_recording_ok()
        rb = M.roblox_rect()
        M.cursor_pos()
        M._code("e"), M._code("command"), M._code("V")
        return (f"display {d[2]:.0f}x{d[3]:.0f} pt, {M.pixels_per_point():.0f} px/pt, macro works at "
                f"{L.mac_work_scale(d[2]):.2f} px/pt; Accessibility {'on' if acc else 'OFF'}, Screen Recording "
                f"{'on' if scr else 'OFF'}; Roblox window {'found' if rb else 'not open'}")

    def dialogs():
        import cv2, ps99lib as L
        a = L.find_roblox_dialog(cv2.imread(os.path.join(data, "teleport_failed.png")), 1.0)
        b = L.find_roblox_dialog(cv2.imread(os.path.join(data, "disconnected.png")), 1.0)
        assert a and a["kind"] == "teleport_failed", a
        assert b and b["kind"] == "disconnected", b
        c = L._find_roblox_dialog(cv2.imread(os.path.join(data, "disconnected_273.png")), 1.0)      # (joined on another device)
        assert c and c["kind"] in ("disconnected", "elsewhere") and abs(c["button"][0] - 260) < 20, c
        return "Teleport Failed + Disconnected recognised"

    def favourites():
        import cv2, ps99lib as L
        img = cv2.imread(os.path.join(data, "favourites_titanic.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 0.5, {}
        tiles = L.find_favourites(sc, img)
        assert len(tiles) == 4, f"found {len(tiles)} Titanic tiles, expected 4"
        # a Gargantuan in the first place, 1080p: the search bar and the menu's edge reach into its badge (once missed)
        img = cv2.imread(os.path.join(data, "favourites_garg_1080p.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 0.5, {}
        tiers = [t[3] for t in L.find_favourites_tiers(sc, img)]
        assert tiers == ["Gargantuan"] + ["Titanic"] * 4, f"Gargantuan first: saw {tiers}"
        # one row with Titanics and Gargantuans: the Titanics are found a bit lower (once numbered 3, 4, 1, 2)
        for y in range(100, 160):
            row = [(300, y + 3, 55, "a"), (362, y + 3, 55, "b"), (424, y, 55, "c"), (486, y, 55, "d"), (300, y + 65, 55, "e")]
            order = "".join(t[3] for t in L.reading_order(row[::-1]))
            assert order == "abcde", f"tiles in the order {order}"
        # a first look with no remembered sizes (found 3 of 7 once), and a Rainbow Shiny on a half-black pet (once read as Shiny)
        import recognizer as RZ
        img = cv2.imread(os.path.join(data, "favourites_rainbow_shiny.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 0.5, {}
        tiles = L.find_favourites_tiers(sc, img)
        assert len(tiles) == 7, f"found {len(tiles)} of 7 Favourites tiles"
        r = RZ.Recognizer()
        try:
            got = [(x.get("name"), x.get("variant"), bool(x.get("shiny"))) for x in (r.identify(img, t[:3], t[3]) for t in tiles)]
        finally:
            r.close()
        want = [("Titanic Spookmas Cat", "rainbow", True), ("Titanic Candycane", "normal", False),
                ("Titanic Trick Or Treat Hippo", "normal", False), ("Titanic Trick Or Treat Hippo", "golden", False),
                ("Titanic Bead Jelly Shark", "golden", False), ("Titanic Bead Jelly Shark", "normal", False),
                ("Gargantuan Santa Dominus", "normal", False)]
        assert got == want, f"Favourites read as {got}"
        return "every Favourites tile found and read, with its variant"

    def prices():
        import cv2, ps99lib as L
        img = cv2.imread(os.path.join(data, "booth.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 1.0, {}
        hits = sc.find_auto(os.path.join(L.TPL_DIR, "price_diamond.png"), img, 0.85, max_hits=20, speed=1.0)
        assert hits, "no price tag found"
        txt = L.FONT.read(sc.crop_points(img, L.grid_price_region(hits[0])))[0]
        assert txt == "110b", f"read {txt!r}"
        return "booth price read as 110b"

    def recog():
        import cv2, ps99lib as L, recognizer as RZ
        img = cv2.imread(os.path.join(data, "booth.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 1.0, {}
        d = sc.find_auto(os.path.join(L.TPL_DIR, "price_diamond.png"), img, 0.85, max_hits=20, speed=1.0)[0]
        r = RZ.Recognizer()
        try:
            res = r.identify(img, L.booth_tile_box(d))
            n = len(r.names())
        finally:
            r.close()
        assert res.get("name") == "Gargantuan Black Balloon Cat" and res.get("status") == "ok", res
        return f"recognizer OK ({n} pets in library)"

    checks = [("imports", imports), ("screen capture", screen), ("text reading (OCR)", tesseract),
              ("Roblox pop-ups", dialogs), ("Hey! dialogs", hey_dialogs), ("hover panel", hover_panel),
              ("Favourites tiles", favourites), ("price reader", prices), ("recognizer (node)", recog)]
    if P.IS_MAC:
        checks.insert(1, ("macOS", mac))
    for name, fn in checks:
        check(name, fn)
    if P.IS_MAC:
        try:
            import fastcap_mac
            fastcap_mac.stop()
        except Exception:
            pass
    out.append("ALL OK" if ok_all else "SOMETHING FAILED")
    text = "\n".join(out)
    try:
        os.makedirs(P.LOG_DIR, exist_ok=True)
        with open(os.path.join(P.LOG_DIR, "selftest.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass
    try:
        print(text)
    except Exception:
        pass
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
