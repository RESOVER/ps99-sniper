"""Where things live.

APP_DIR  - the program's own files (templates, recognizer engine). Read-only in the installed apps.
DATA_DIR - your files (config.yaml, logs, the icon library you add to). Writable.

Run from the source folder: both are this folder.
Installed Windows app: APP_DIR is inside the install, DATA_DIR is %APPDATA%\\PS99 Sniper.
Mac app: APP_DIR is inside PS99 Sniper Core.app, DATA_DIR is ~/Library/Application Support/PS99 Sniper.
"""
import os
import shutil
import sys

FROZEN = bool(getattr(sys, "frozen", False))
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

APP_DIR = (getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.executable))) if FROZEN \
    else os.path.dirname(os.path.abspath(__file__))

if FROZEN:
    _root = os.environ.get("APPDATA") if IS_WIN else os.path.expanduser("~/Library/Application Support")
    DATA_DIR = os.path.join(_root or os.path.expanduser("~"), "PS99 Sniper")
else:
    DATA_DIR = APP_DIR

TPL_DIR = os.path.join(APP_DIR, "templates")
ENGINE_DIR = os.path.join(APP_DIR, "recognizer")          # core.js, recognise.js, bridge.js
LOG_DIR = os.path.join(DATA_DIR, "logs")
CFG_PATH = os.path.join(DATA_DIR, "config.yaml")
CAL_PATH = os.path.join(DATA_DIR, "calibration.json")
LIB_DIR = os.path.join(DATA_DIR, "recognizer")
SHIPPED_LIBRARY = os.path.join(ENGINE_DIR, "library.json")   # the icons that come with the app
LIBRARY = os.path.join(LIB_DIR, "library.json")             # installed app: only the pets YOU added; from source: the same file
NEW_ICONS = os.path.join(LIB_DIR, "new_icons")


def ensure_data() -> None:
    """First run of the installed app: make the data folder."""
    for d in (DATA_DIR, LOG_DIR, os.path.join(LOG_DIR, "purchases"), LIB_DIR, NEW_ICONS):
        os.makedirs(d, exist_ok=True)
    tidy_library()
    if FROZEN and not os.path.exists(CFG_PATH):
        src = os.path.join(APP_DIR, "config.default.yaml")
        if os.path.exists(src):
            shutil.copy(src, CFG_PATH)


def _key(p) -> str:
    return " ".join(p["name"].lower().split())


def two_libraries() -> bool:
    """Installed app: the shipped icons and your own are separate files (from source there is just one)."""
    return os.path.abspath(SHIPPED_LIBRARY) != os.path.abspath(LIBRARY)


def library_pets() -> list[dict]:
    """Every pet the recognizer knows: the shipped ones plus yours (yours win if the name is the same)."""
    import json
    pets = {}
    for path in ([SHIPPED_LIBRARY, LIBRARY] if two_libraries() else [LIBRARY]):
        try:
            with open(path, encoding="utf-8") as f:
                pets.update((_key(p), p) for p in json.load(f)["pets"])
        except Exception:
            pass
    return list(pets.values())


def tidy_library() -> int:
    """Once per version: your own library file keeps only pets the app doesn't ship with. (Older versions kept a full
    copy of all icons there; pets you added yourself stay.) Returns how many pets were dropped from it."""
    import json
    if not two_libraries() or not os.path.exists(LIBRARY) or not os.path.exists(SHIPPED_LIBRARY):
        return 0
    stamp = os.path.join(LIB_DIR, ".merged")
    try:
        sig = f"2:{os.path.getsize(SHIPPED_LIBRARY)}:{int(os.path.getmtime(SHIPPED_LIBRARY))}"
        if os.path.exists(stamp) and open(stamp).read() == sig:
            return 0
        with open(SHIPPED_LIBRARY, encoding="utf-8") as f:
            shipped = {_key(p) for p in json.load(f)["pets"]}
        with open(LIBRARY, encoding="utf-8") as f:
            mine = json.load(f)
        keep = [p for p in mine["pets"] if _key(p) not in shipped]
        dropped = len(mine["pets"]) - len(keep)
        if dropped:
            mine["pets"] = keep
            with open(LIBRARY + ".tmp", "w", encoding="utf-8") as f:
                json.dump(mine, f)
            os.replace(LIBRARY + ".tmp", LIBRARY)
        with open(stamp, "w") as f:
            f.write(sig)
        return dropped
    except Exception:
        return 0


def bundled(*parts) -> str | None:
    """A helper program shipped inside the app (node; on Windows also tesseract), or None."""
    p = os.path.join(APP_DIR, *parts)
    return p if os.path.exists(p) else None


try:
    ensure_data()
except Exception:
    pass
