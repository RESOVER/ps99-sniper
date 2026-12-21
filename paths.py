"""Where things live.

APP_DIR  - the program's own files (templates, recognizer engine). Read-only in the Windows app.
DATA_DIR - your files (config.yaml, logs, the icon library you add to). Writable.

Run from the folder (Mac, or Windows from source): both are this folder, as before.
Installed Windows app: APP_DIR is inside the install, DATA_DIR is %APPDATA%\\PS99 Sniper.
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
LIBRARY = os.path.join(LIB_DIR, "library.json")
NEW_ICONS = os.path.join(LIB_DIR, "new_icons")


def ensure_data() -> None:
    """First run of the installed app: make the data folder and give it the starting icon library."""
    for d in (DATA_DIR, LOG_DIR, os.path.join(LOG_DIR, "purchases"), LIB_DIR, NEW_ICONS):
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(LIBRARY):
        for src in (os.path.join(ENGINE_DIR, "library.json"), os.path.join(ENGINE_DIR, "base-library.json")):
            if os.path.exists(src) and os.path.abspath(src) != os.path.abspath(LIBRARY):
                shutil.copy(src, LIBRARY)
                break
    if FROZEN and not os.path.exists(CFG_PATH):
        src = os.path.join(APP_DIR, "config.default.yaml")
        if os.path.exists(src):
            shutil.copy(src, CFG_PATH)


def bundled(*parts) -> str | None:
    """A helper program shipped inside the Windows app (node, tesseract), or None."""
    p = os.path.join(APP_DIR, *parts)
    return p if os.path.exists(p) else None


try:
    ensure_data()
except Exception:
    pass
