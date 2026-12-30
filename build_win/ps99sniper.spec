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
datas.append((os.path.join(VENDOR, "PS99 Hidden Desktop.exe"), "hidden_desktop"))
datas += tree(os.path.join(VENDOR, "node"), "node")
datas += tree(os.path.join(VENDOR, "tesseract"), "tesseract")
datas += collect_data_files("customtkinter")

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=["menu", "sniper", "ps99lib", "recognizer", "discord_hook", "prices", "timespent", "card", "changelog", "overlay", "discord_bot", "websocket", "paths", "hidden", "gameuser", "winplat", "selftest", "updater", "_version",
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
#    (except the few that the app itself loads as well, e.g. zlib1.dll for the window)
_tess = os.path.normcase(os.path.join(VENDOR, "tesseract"))


def _copy_of_tesseract(entry):
    src = os.path.normcase(os.path.abspath(entry[1] or ""))
    return (src.startswith(_tess) or "tesseract-ocr" in src) and \
        not os.path.dirname(os.path.normpath(entry[0])).lower().startswith("tesseract")


def _unused(entry):
    return os.path.basename(entry[0]).lower().startswith(("opencv_videoio_ffmpeg", "_avif."))


def _imports(path):
    import pefile
    try:
        pe = pefile.PE(path, fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                               pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        return {e.dll.decode().lower() for k in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                for e in getattr(pe, k, [])}
    except Exception:
        return set()


def _slim(binaries):
    keep = [b for b in binaries if not _copy_of_tesseract(b) and not _unused(b)]
    copies = {os.path.basename(b[0]).lower(): b for b in binaries if _copy_of_tesseract(b)}
    todo = [b for b in keep if not os.path.normpath(b[0]).lower().startswith("tesseract")]
    while todo:
        for name in _imports(todo.pop()[1]):
            if name in copies:
                b = copies.pop(name)
                keep.append(b)
                todo.append(b)
                print("kept for the app itself:", b[0])
    print(f"left out {len(copies)} second copies of Tesseract's files")
    return keep


a.binaries = _slim(a.binaries)
a.datas = [d for d in a.datas if not _copy_of_tesseract(d) and not _unused(d)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PS99 Sniper", console=False,
          icon=os.path.join(ROOT, "assets", "ps99sniper.ico"), upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PS99 Sniper", upx=False)
