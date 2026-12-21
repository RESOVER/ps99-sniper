#!/bin/bash
# One-time setup. Run:  bash ~/Downloads/ps99-sniper/setup.command
cd "$(dirname "$0")"
mkdir -p logs
exec > >(tee logs/setup.log) 2>&1      # everything is also saved to logs/setup.log
set -e
# find Homebrew even if it isn't on the PATH yet (Apple Silicon / Intel locations)
for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
  if [ -x "$b" ]; then eval "$("$b" shellenv)"; break; fi
done
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is needed first. Install it from https://brew.sh then run this again."; exit 1
fi
echo "== Installing Python 3.12 (with Tk), Tesseract, Node and uv =="
# Python pinned to 3.12: the newest Homebrew Python is too new for some of the macro's packages.
# uv installs the packages (pip itself breaks on this Mac).
brew install python@3.12 python-tk@3.12 tesseract node uv
PY="$(brew --prefix python@3.12)/bin/python3.12"
"$PY" --version
uv --version

# the macro's own Python environment lives outside Downloads
VENV="$HOME/.ps99-sniper-venv"
rm -rf .venv "$VENV"
unset PYTHONPATH PYTHONHOME PYTHONUSERBASE
echo "== Creating the macro's Python environment in $VENV =="
# Python's own venv (uv refuses this Mac's Python until the macOS-version fix below is in place)
"$PY" -m venv --without-pip "$VENV"

# fix for macOS builds where Python can't read the macOS version: see tools/ps99_macfix.py
# (loaded through a .pth file, because Homebrew's Python already has its own sitecustomize)
SITE="$("$VENV/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
cp tools/ps99_macfix.py "$SITE/ps99_macfix.py"
echo "import ps99_macfix" > "$SITE/ps99_macfix.pth"
echo "macOS version: $("$VENV/bin/python" -c 'import platform; print(platform.mac_ver()[0])')  (sw_vers: $(/usr/bin/sw_vers -productVersion))"

echo "== Installing the macro's packages =="
uv pip install --python "$VENV/bin/python" -r requirements.txt

echo "== Checking =="
"$VENV/bin/python" -c "import cv2, numpy, mss, pyautogui, pytesseract, yaml, customtkinter, PIL, tkinter; print('all packages import OK - OpenCV', cv2.__version__)"
node -v
chmod +x start.command 2>/dev/null || true
echo
echo "Done. Next:"
echo "  1) System Settings > Privacy & Security: give Terminal  Accessibility, Screen Recording and Input Monitoring."
echo "  2) Open the menu:  bash ~/Downloads/ps99-sniper/start.command"
