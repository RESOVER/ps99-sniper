"""Quick check that everything inside the app works on this computer (run: "PS99 Sniper.exe --selftest").
Used by the automatic Windows build, and handy if something seems broken on a friend's PC.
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
        import cv2, numpy, mss, yaml, PIL, pytesseract, customtkinter  # noqa: F401
        import ps99lib, sniper, recognizer, discord_hook, menu  # noqa: F401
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
        return res

    def tesseract():
        import cv2, numpy as np, pytesseract
        img = np.full((90, 600, 3), 255, np.uint8)
        cv2.putText(img, "Purchase 12345", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3)
        txt = pytesseract.image_to_string(img)
        assert "12345" in txt, f"read {txt!r}"
        return f"tesseract {pytesseract.get_tesseract_version()}"

    def dialogs():
        import cv2, ps99lib as L
        a = L.find_roblox_dialog(cv2.imread(os.path.join(data, "teleport_failed.png")), 1.0)
        b = L.find_roblox_dialog(cv2.imread(os.path.join(data, "disconnected.png")), 1.0)
        assert a and a["kind"] == "teleport_failed", a
        assert b and b["kind"] == "disconnected", b
        return "Teleport Failed + Disconnected recognised"

    def favourites():
        import cv2, ps99lib as L
        img = cv2.imread(os.path.join(data, "favourites_titanic.png"))
        sc = L.Screen.__new__(L.Screen)
        sc.scale, sc.speed, sc._tpl_cache = 1.0, 0.5, {}
        tiles = L.find_favourites(sc, img)
        assert len(tiles) == 4, f"found {len(tiles)} Titanic tiles, expected 4"
        return "4 Titanic Favourites tiles found"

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
        return f"recognizer OK ({n} Gargantuans in library)"

    for name, fn in [("imports", imports), ("screen capture", screen), ("tesseract OCR", tesseract),
                     ("Roblox pop-ups", dialogs), ("Favourites tiles", favourites), ("price reader", prices), ("recognizer (node)", recog)]:
        check(name, fn)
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
