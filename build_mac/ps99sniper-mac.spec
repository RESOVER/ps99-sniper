# PyInstaller recipe for the macOS engine ("PS99 Sniper Core.app"). Built by .github/workflows/build-windows.yml
# (job "mac"); build_mac/assemble.sh then puts it inside the launcher app "PS99 Sniper.app".
import os
from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VENDOR = os.path.join(ROOT, "vendor")          # node, put there by the build
VERSION = os.environ.get("PS99_VERSION", "0.0.0")
MIN_MACOS = os.environ.get("PS99_MIN_MACOS", "12.0")      # (checked by the build: "Lowest macOS it runs on")


def tree(src, dest):
    out = []
    for d, _, files in os.walk(src):
        for f in files:
            if f.endswith((".pyc",)) or f == ".DS_Store":
                continue
            out.append((os.path.join(d, f), os.path.join(dest, os.path.relpath(d, src))))
    return out


datas = []
datas += tree(os.path.join(ROOT, "templates"), "templates")
datas += tree(os.path.join(ROOT, "selftest_data"), "selftest_data")
for f in ("bridge.js", "core.js", "recognise.js", "library.json"):
    datas.append((os.path.join(ROOT, "recognizer", f), "recognizer"))
datas.append((os.path.join(ROOT, "config.default.yaml"), "."))
datas.append((os.path.join(ROOT, "assets", "ps99sniper.png"), "assets"))
datas += collect_data_files("customtkinter")
binaries = [(os.path.join(VENDOR, "node", "node"), "node")]

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT],
    datas=datas,
    binaries=binaries,
    hiddenimports=["menu", "sniper", "ps99lib", "recognizer", "discord_hook", "prices", "timespent", "card", "changelog", "overlay", "paths", "macplat", "selftest",
                   "updater", "_version", "mss.darwin", "PIL._tkinter_finder",
                   "Quartz", "AppKit", "Foundation", "Vision", "ApplicationServices", "objc",
                   "fastcap_mac", "ScreenCaptureKit", "CoreMedia", "dispatch"],
    excludes=["pyautogui", "pymsgbox", "pytweening", "pyscreeze", "mouseinfo", "pygetwindow", "pyrect",
              "pynput", "bettercam", "comtypes", "winplat", "fastcap", "pytesseract", "tkinter.test",
              "mss.linux", "mss.windows",           # (Mac-only app)
              "matplotlib", "scipy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PS99 Sniper Core", console=False,
          argv_emulation=False, upx=False, codesign_identity=None)
coll = COLLECT(exe, a.binaries, a.datas, name="PS99 Sniper Core", upx=False)
app = BUNDLE(
    coll,
    name="PS99 Sniper Core.app",
    icon=os.path.join(ROOT, "build_mac", "ps99sniper.icns"),
    bundle_identifier="com.resover.ps99sniper.core",
    version=VERSION,
    info_plist={
        "CFBundleName": "PS99 Sniper",
        "CFBundleDisplayName": "PS99 Sniper",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": MIN_MACOS,
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "LSApplicationCategoryType": "public.app-category.utilities",
    },
)
