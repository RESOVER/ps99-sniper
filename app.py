"""Entry point of the packaged app ("PS99 Sniper.exe"). From source, run menu.py as before."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402  (also creates the data folder on first run)

# a windowed app has no console: send print()/errors to logs/console.log instead of nowhere
if sys.stdout is None or sys.stderr is None:
    try:
        _f = open(os.path.join(P.LOG_DIR, "console.log"), "a", encoding="utf-8", buffering=1)
    except Exception:
        _f = open(os.devnull, "w")
    sys.stdout = sys.stdout or _f
    sys.stderr = sys.stderr or _f

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        import selftest
        sys.exit(selftest.main())
    if "--apply-update" in sys.argv:          # used by the build to test the self-update path
        import updater
        updater.apply(sys.argv[sys.argv.index("--apply-update") + 1])
        sys.exit(0)
    if P.IS_WIN:
        try:   # its own taskbar icon/group instead of "Python"
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PS99Sniper.App")
        except Exception:
            pass
    import menu
    menu.main()
