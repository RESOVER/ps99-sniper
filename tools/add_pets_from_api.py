"""Build step: add the pets in recognizer/extra_pets.txt to recognizer/library.json from the BIG Games API.
Pets already in the library are skipped. Exits 1 if one can't be found (and prints close names)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import recognizer as RZ  # noqa: E402

names = [l.strip() for l in open(os.path.join(ROOT, "recognizer", "extra_pets.txt"), encoding="utf-8")
         if l.strip() and not l.lstrip().startswith("#")]
rec = RZ.Recognizer()
try:
    todo = [n for n in names if not rec.has(n)]
    print("already in the library:", [n for n in names if n not in todo])
    added = rec.fetch_from_api(todo, log=print) if todo else []
    missing = [n for n in todo if RZ.norm(n) not in {RZ.norm(a) for a in added}]
    print("library now has", len(rec.names()), "pets")
finally:
    rec.close()
if missing:
    print("NOT FOUND:", missing)
    sys.exit(1)
