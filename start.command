#!/bin/bash
# Opens the macro menu. Run:  bash ~/Downloads/ps99-sniper/start.command
cd "$(dirname "$0")"
PY="$HOME/.ps99-sniper-venv/bin/python"
[ -x "$PY" ] || PY=".venv/bin/python"
if [ ! -x "$PY" ]; then echo "Run setup.command first."; exit 1; fi
exec "$PY" menu.py
