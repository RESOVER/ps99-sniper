"""Bring the recognizer up to date with the PS99 Trade Calculator (developer tool, not part of the app).

    python tools/update_recognizer.py <folder of the PS99-Trade-Calculator repo>

Copies its engine (core.js) and rebuilds recognizer/library.json from its icon atlases: names, tiers, which variants
exist, and the icons. Pet VALUES are never copied. Pets only the sniper has are kept. Needs Pillow and Node.
recognise.js holds the calculator page's decisions (app.js: pick, status): compare those by hand when they change.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RDIR = os.path.join(ROOT, "recognizer")
LIB = os.path.join(RDIR, "library.json")
JS = r"""
const fs = require('fs'), path = require('path'), [, , rdir, tmp] = process.argv;
const C = require(path.join(rdir, 'core.js')), R = require(path.join(rdir, 'recognise.js'))(C);
const raw = fs.readFileSync(path.join(tmp, 'raw.bin')), idx = JSON.parse(fs.readFileSync(path.join(tmp, 'raw.json')));
const im = (o) => (o ? { data: new Uint8ClampedArray(raw.subarray(o[0], o[0] + o[1] * o[1] * 4)), width: o[1], height: o[1] } : null);
const pets = R.prepareRefs(idx.map((p) => ({ name: p.name, tier: p.tier, allowed: p.allowed || undefined, icon: im(p.n), goldenIcon: im(p.g) })));
fs.writeFileSync(path.join(tmp, 'library.json'), R.packPets(pets));
"""


# (their names in the game: the macro only buys on the exact name)
IN_GAME = {"Titanic Valentines Cat": "Titanic Valentine's Cat", "Titanic Valentines Axolotl": "Titanic Valentine's Axolotl",
           "Titanic Pink Balloon": "Titanic Pink Balloon Cat", "Titanic Pinata Cat": "Titanic Piñata Cat"}


def key(name):
    return " ".join(name.lower().split())


def main(src):
    with open(os.path.join(src, "library.json"), encoding="utf-8") as f:
        pets = [p for p in json.load(f)["pets"] if p.get("icon")]
    shutil.copy(os.path.join(src, "core.js"), os.path.join(RDIR, "core.js"))
    atlases, index, offset = {}, [], 0
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "raw.bin"), "wb") as out:
            for p in pets:
                allowed = list(p["allowed"]) if p.get("allowed") else None
                if allowed and p["tier"] == "Gargantuan":       # (as the calculator does: they exist in the game)
                    allowed += [v for v in ("rainbow", "shinyRainbow") if v not in allowed]
                e = {"name": IN_GAME.get(p["name"], p["name"]), "tier": p["tier"], "allowed": allowed}
                for field, k in (("icon", "n"), ("goldenIcon", "g")):
                    if not p.get(field):
                        continue
                    file, rect = p[field].split("#")
                    x, y, s = (int(v) for v in rect.split(","))
                    if file not in atlases:
                        atlases[file] = Image.open(os.path.join(src, file)).convert("RGBA")
                    data = atlases[file].crop((x, y, x + s, y + s)).tobytes()
                    e[k] = [offset, s]
                    out.write(data)
                    offset += len(data)
                index.append(e)
        with open(os.path.join(tmp, "raw.json"), "w", encoding="utf-8") as f:
            json.dump(index, f)
        with open(os.path.join(tmp, "build.js"), "w", encoding="utf-8") as f:
            f.write(JS)
        subprocess.run(["node", os.path.join(tmp, "build.js"), RDIR, tmp], check=True)
        with open(os.path.join(tmp, "library.json"), encoding="utf-8") as f:
            new = json.load(f)
    with open(LIB, encoding="utf-8") as f:
        old = json.load(f)["pets"]
    have, known = {key(p["name"]) for p in new["pets"]}, {key(p["name"]) for p in old}
    kept = [p for p in old if key(p["name"]) not in have]
    new["pets"] += kept
    with open(LIB, "w", encoding="utf-8") as f:
        json.dump(new, f, separators=(",", ":"))
    print(f"{len(new['pets'])} pets ({sum(key(p['name']) not in known for p in new['pets'])} new, "
          f"{len(kept)} only the sniper had)")


if __name__ == "__main__":
    main(sys.argv[1])
