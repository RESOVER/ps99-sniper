"""Entry point of the packaged app ("PS99 Sniper.exe" / "PS99 Sniper.app"). From source, run menu.py as before."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402  (also creates the data folder on first run)

# a windowed app has no console: send print()/errors to logs/console.log instead of nowhere
# (a macOS .app has one, but nobody can see it: same there)
def _shorten(path: str, most: int = 2_000_000, keep: int = 500_000) -> None:
    """Past `most` bytes: only the newest `keep` stay, so the file can't grow forever."""
    if os.path.exists(path) and os.path.getsize(path) > most:
        with open(path, "rb") as f:
            f.seek(-keep, os.SEEK_END)
            newest = f.read().split(b"\n", 1)[-1]
        with open(path, "wb") as f:
            f.write(newest)


if sys.stdout is None or sys.stderr is None or (P.FROZEN and P.IS_MAC):
    try:
        _shorten(os.path.join(P.LOG_DIR, "console.log"))
    except OSError:                                          # (another PS99 Sniper has it open: next time)
        pass
    try:
        _f = open(os.path.join(P.LOG_DIR, "console.log"), "a", encoding="utf-8", buffering=1)
    except Exception:
        _f = open(os.devnull, "w")
    sys.stdout = _f if (sys.stdout is None or P.IS_MAC) else sys.stdout
    sys.stderr = _f if (sys.stderr is None or P.IS_MAC) else sys.stderr

def _mac_opencv() -> None:
    """Mac app: OpenCV's own loader can fail to find its compiled part inside the app bundle (it then imports
    itself again and gives up). If that happens, load the compiled module directly - it is all the macro uses."""
    try:
        import cv2  # noqa: F401
        return
    except ImportError:
        pass
    import glob
    import importlib.util
    for k in [k for k in sys.modules if k == "cv2" or k.startswith("cv2.")]:
        del sys.modules[k]
    if hasattr(sys, "OpenCV_LOADER"):
        del sys.OpenCV_LOADER
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for so in glob.glob(os.path.join(base, "cv2", "cv2*.so")) + glob.glob(os.path.join(base, "cv2*.so")):
        spec = importlib.util.spec_from_file_location("cv2", so)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["cv2"] = mod
        spec.loader.exec_module(mod)
        return


if P.FROZEN and P.IS_MAC:
    _mac_opencv()

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        import selftest
        sys.exit(selftest.main())
    if "--check" in sys.argv:                 # Mac updater: "does this new version start on this computer?"
        import cv2, numpy, customtkinter  # noqa: F401
        import ps99lib, sniper, menu, recognizer, updater  # noqa: F401
        if P.IS_MAC:
            import Quartz, Vision, AppKit  # noqa: F401
        sys.__stdout__.write(f"OK {updater.VERSION}\n")
        sys.__stdout__.flush()
        sys.exit(0)
    if "--apply-update" in sys.argv:          # used by the build to test the self-update path
        import updater
        try:
            updater.apply(sys.argv[sys.argv.index("--apply-update") + 1])
        except Exception as e:
            print(f"update failed: {e}")
            sys.exit(1)
        sys.exit(updater.EXIT_AFTER_APPLY)
    if "--game-user" in sys.argv:             # with administrator rights: the macro's own Windows user (gameuser.py)
        import gameuser
        try:
            sys.exit(gameuser.helper(sys.argv[sys.argv.index("--game-user") + 1:]))
        except OSError as e:
            print(f"game user: {e}")
            sys.exit(e.winerror or 1)
    if "--uninstalling" in sys.argv:          # (the app is being removed: its Windows user goes, too)
        import gameuser
        try:
            sys.exit(gameuser.remove()() if gameuser.exists() else 0)
        except OSError:                                      # (you said no to Windows' question)
            sys.exit(1)
    if P.IS_WIN:
        try:   # its own taskbar icon/group instead of "Python"
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PS99Sniper.App")
        except Exception:
            pass
    import menu
    menu.main()
