"""Build step: delete the DLLs in a folder that a program there never loads (Tesseract's installer also brings the
libraries of its training tools, about half of it).   python tools/trim_dlls.py <folder> <program.exe>"""
import os
import sys

import pefile

folder, program = sys.argv[1], sys.argv[2]
have = {f.lower(): f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))}


def imports(name):
    pe = pefile.PE(os.path.join(folder, have[name]), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                           pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
    out = {e.dll.decode().lower() for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
           for e in getattr(pe, kind, [])}
    pe.close()
    return out


needed, todo = set(), [program.lower()]
while todo:
    f = todo.pop()
    if f in needed:
        continue
    needed.add(f)
    todo += [d for d in imports(f) if d in have]
gone = [f for f in have if f.endswith(".dll") and f not in needed]
mb = sum(os.path.getsize(os.path.join(folder, have[f])) for f in gone) / 1e6
for f in gone:
    os.remove(os.path.join(folder, have[f]))
print(f"kept {len(needed)} files, removed {len(gone)} unused libraries ({mb:.0f} MB)")
