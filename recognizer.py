"""Python side of the pet recogniser (the PS99 Trade Calculator engine, run by Node).

Used as an optional SECOND opinion: the hover panel still decides; when the recogniser is
switched on it must also say "this is the pet" before anything is bought.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import threading
import unicodedata

import cv2
import numpy as np

import paths as P

RDIR = P.ENGINE_DIR                 # the engine (js files)
LIBRARY = P.LIBRARY                 # your icon library (grows when you add icons)
NEW_ICONS = P.NEW_ICONS
API_PETS = "https://ps99.biggamesapi.io/api/collection/Pets"
API_IMAGE = "https://ps99.biggamesapi.io/image/"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[-_]", " ", re.sub(r"['’‘`´]", "", s.lower())).split())


def find_node() -> str | None:
    for p in (P.bundled("node", "node.exe"), P.bundled("node", "node"), shutil.which("node"),
              "/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if p and os.path.exists(p):
            return p
    return None


class Recognizer:
    def __init__(self, library: str = LIBRARY, shipped: str | None = None):
        if library == LIBRARY and shipped is None and P.two_libraries():
            shipped = P.SHIPPED_LIBRARY
        node = find_node()
        if not node:
            raise RuntimeError("Node.js not found (it ships inside the app - reinstall it).")
        self.proc = subprocess.Popen([node, os.path.join(RDIR, "bridge.js"), library] + ([shipped] if shipped else []),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, bufsize=1, encoding="utf-8",
                                     creationflags=0x08000000 if P.IS_WIN else 0)
        hello = json.loads(self.proc.stdout.readline() or "{}")
        if not hello.get("ready"):
            raise RuntimeError("recogniser didn't start: " + (self.proc.stderr.read() or "?"))
        self.lock = threading.Lock()
        self._names = None

    # ---- plumbing ----------------------------------------------------------
    def _ask(self, req: dict) -> dict:
        with self.lock:
            self.proc.stdin.write(json.dumps(req) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("recogniser stopped: " + (self.proc.stderr.read() or "?"))
        return json.loads(line)

    def _raw(self, bgr: np.ndarray, tag: str = "") -> tuple[str, int, int]:
        """The picture as raw RGBA bytes, base64 - sent straight down the pipe (no temp files on disk)."""
        if bgr.ndim == 2:
            bgr = cv2.cvtColor(bgr, cv2.COLOR_GRAY2BGR)
        rgba = cv2.cvtColor(bgr, cv2.COLOR_BGRA2RGBA if bgr.shape[2] == 4 else cv2.COLOR_BGR2RGBA)
        return base64.b64encode(np.ascontiguousarray(rgba).tobytes()).decode("ascii"), rgba.shape[1], rgba.shape[0]

    def close(self):
        try:
            self.proc.terminate()
        except Exception:
            pass

    # ---- reading -----------------------------------------------------------
    def identify(self, bgr: np.ndarray, box: tuple[float, float, float], tier: str = "Gargantuan") -> dict:
        """Read the ONE tile at box=(x, y, size) in pixels (a guess is fine: it snaps to the tile's frame).
        Returns {name, variant, shiny, status, score, box} or {} when nothing could be read."""
        x, y, s = box
        pad = int(s * 0.35)
        x0, y0 = max(0, int(x - pad)), max(0, int(y - pad))
        x1, y1 = min(bgr.shape[1], int(x + s + pad)), min(bgr.shape[0], int(y + s + pad))
        crop = np.ascontiguousarray(bgr[y0:y1, x0:x1])
        raw, w, h = self._raw(crop, "tile")
        r = self._ask({"cmd": "identify", "b64": raw, "width": w, "height": h, "tier": tier,
                       "box": {"x": x - x0, "y": y - y0, "size": s}})
        if not r.get("ok"):
            raise RuntimeError(r.get("error"))
        p = dict(r.get("pet") or {})
        b = r["box"]
        p["box"] = {"x": b["x"] + x0, "y": b["y"] + y0, "size": b["size"]}
        p["refined"] = r.get("refined")
        return p

    def names(self) -> list[str]:
        if self._names is None:
            self._names = self._ask({"cmd": "names"})["names"]
        return self._names

    def has(self, name: str) -> bool:
        return norm(name) in {norm(n) for n in self.names()}

    def canonical(self, name: str) -> str | None:
        for n in self.names():
            if norm(n) == norm(name):
                return n
        return None

    # ---- adding new pets -----------------------------------------------------
    def add_icon(self, name: str, icon_bgr: np.ndarray, golden_bgr: np.ndarray | None = None) -> int:
        req = {"cmd": "add", "name": name}
        req["b64"], req["width"], req["height"] = self._raw(icon_bgr, "icon")
        if golden_bgr is not None:
            req["gb64"], req["gwidth"], req["gheight"] = self._raw(golden_bgr, "gicon")
        r = self._ask(req)
        if not r.get("ok"):
            raise RuntimeError(r.get("error"))
        self._names = None
        return r["count"]

    def add_from_folder(self, folder: str = NEW_ICONS, log=print) -> list[str]:
        """Add every '<Gargantuan/Titanic Name>.png' (+ optional '<Name> golden.png') in new_icons/."""
        added = []
        if not os.path.isdir(folder):
            return added
        files = {f for f in os.listdir(folder) if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))}
        for f in sorted(files):
            stem = os.path.splitext(f)[0]
            if stem.lower().endswith(" golden"):
                continue
            name = " ".join(stem.split())
            if not name.lower().startswith(("gargantuan ", "titanic ")):
                log(f"   skipped {f}: the file name must be the full name, e.g. 'Gargantuan Dumpling Dragon.png'")
                continue
            icon = _read_icon(os.path.join(folder, f))
            gold_file = next((g for g in files if os.path.splitext(g)[0].lower() == (stem + " golden").lower()), None)
            golden = _read_icon(os.path.join(folder, gold_file)) if gold_file else None
            if icon is None:
                log(f"   couldn't read {f}")
                continue
            self.add_icon(name, icon, golden)
            added.append(name)
            done = os.path.join(folder, "added")
            os.makedirs(done, exist_ok=True)
            for x in [f] + ([gold_file] if gold_file else []):
                os.replace(os.path.join(folder, x), os.path.join(done, x))
            log(f"   added {name}" + (" (+ golden icon)" if golden is not None else ""))
        return added

    @staticmethod
    def _api_pets() -> dict:
        """Every Titanic and Gargantuan at BIG Games: {its name there: (name in the game, icon link, golden link, tradable)}"""
        import urllib.request
        with urllib.request.urlopen(_req(API_PETS), timeout=30) as r:
            j = json.loads(r.read().decode("utf-8"))
        rows = j if isinstance(j, list) else j.get("data", [])
        aliases = {"Titanic Cowboy Dog": "Titanic Yee-haw Dog"}
        table = {}
        for row in rows:
            cfg = row.get("configData") or {}
            raw = row.get("configName") or cfg.get("name") or ""
            nm = aliases.get(raw) or cfg.get("name") or raw
            if not (cfg.get("gargantuan") or cfg.get("titanic") or nm.lower().startswith(("gargantuan ", "titanic "))):
                continue
            ids = [re.search(r"(\d+)", str(cfg.get(k) or "")) for k in ("thumbnail", "goldenThumbnail")]
            pet = (nm, *[API_IMAGE + m.group(1) if m else None for m in ids], cfg.get("tradable") is not False)
            table[norm(raw)] = pet
            table[norm(nm)] = pet
        return table

    def fetch_new(self, log=print) -> list[str]:
        """Add every tradable pet at BIG Games that the library doesn't have yet. -> their names"""
        table = self._api_pets()
        known, new = {norm(n) for n in self.names()}, {}
        for pet in table.values():
            if pet[3] and pet[1] and not any(k in known for k, v in table.items() if v is pet):
                new[pet[0]] = None
        return self.fetch_from_api(list(new), log, table) if new else []

    def fetch_from_api(self, names: list[str], log=print, table: dict | None = None) -> list[str]:
        """Download plain + golden icons from the BIG Games API for these names and add them."""
        table = table or self._api_pets()
        added = []
        for want in names:
            hit = table.get(norm(want))
            if not hit:
                words = set(norm(want).split()) - {"gargantuan", "titanic"}
                close = [v[0] for k, v in table.items() if words and words <= set(k.split())]
                log(f"   {want}: not in the BIG Games API yet (add its icon to new_icons/ yourself)"
                    + (f" - did you mean: {', '.join(close[:5])}?" if close else ""))
                continue
            nm, icon_url, gold_url, _ = hit
            if not icon_url:
                log(f"   {nm}: the API has no icon for it yet (add its icon to new_icons/ yourself)")
                continue
            icon = _download(icon_url)
            golden = _download(gold_url) if gold_url else None
            self.add_icon(nm, icon, golden)
            added.append(nm)
            log(f"   added {nm} from the BIG Games API" + (" (+ golden icon)" if golden is not None else ""))
        return added


def _req(url: str):
    """Requests to the BIG Games API, named after this app (Python's default name gets HTTP 403)."""
    import urllib.request
    return urllib.request.Request(url, headers={"User-Agent": "ps99-sniper/1.0 (+https://github.com/RESOVER/ps99-sniper)"})


def _read_icon(path: str) -> np.ndarray | None:
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    return _flatten(img)


def _download(url: str) -> np.ndarray:
    import urllib.request
    with urllib.request.urlopen(_req(url), timeout=30) as r:
        data = np.frombuffer(r.read(), np.uint8)
    img = _flatten(cv2.imdecode(data, cv2.IMREAD_UNCHANGED))
    if img is None:
        raise RuntimeError("couldn't decode " + url)
    return img


def _flatten(img):
    """Keep the alpha channel (the engine reads RGBA, like a browser canvas would)."""
    if img is None:
        return None
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    if img.shape[2] == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    return img
