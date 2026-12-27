# PyInstaller recipe for the Windows app. Built by .github/workflows/build-windows.yml
import os
from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VENDOR = os.path.join(ROOT, "vendor")          # node.exe + tesseract, put there by the build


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
datas.append((os.path.join(ROOT, "assets", "ps99sniper.ico"), "assets"))
datas += tree(os.path.join(VENDOR, "node"), "node")
datas += tree(os.path.join(VENDOR, "tesseract"), "tesseract")
datas += collect_data_files("customtkinter")

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=["menu", "sniper", "ps99lib", "recognizer", "discord_hook", "paths", "winplat", "selftest", "updater", "_version",
                   "fastcap", "bettercam", "comtypes", "mss.windows", "PIL._tkinter_finder"],
    excludes=["pyautogui", "pymsgbox", "pytweening", "pyscreeze", "mouseinfo", "pygetwindow", "pyrect",
              "Quartz", "AppKit", "Vision", "ScreenCaptureKit", "CoreMedia", "dispatch", "objc", "macplat",
              "fastcap_mac", "pynput", "matplotlib", "scipy", "pandas"],
    noarchive=False,
)
# Leave out what the app never uses (about 190 MB unpacked):
#  - second copies of Tesseract's files at the top level (PyInstaller collects them as "dependencies" although
#    tesseract.exe has them right beside it in tesseract/)
#  - OpenCV's video decoder and Pillow's AVIF support
_tess = os.path.normcase(os.path.join(VENDOR, "tesseract"))


def _needed(entry):
    dest, src = os.path.normpath(entry[0]), os.path.normcase(os.path.abspath(entry[1] or ""))
    name = os.path.basename(dest).lower()
    if src.startswith(_tess) or "tesseract-ocr" in src:
        return os.path.dirname(dest).lower().startswith("tesseract")
    return not (name.startswith("opencv_videoio_ffmpeg") or name.startswith("_avif."))


a.binaries = [b for b in a.binaries if _needed(b)]
a.datas = [d for d in a.datas if _needed(d)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PS99 Sniper", console=False,
          icon=os.path.join(ROOT, "assets", "ps99sniper.ico"), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PS99 Sniper", upx=False)
