#!/bin/bash
# Puts the macOS app together (run by the build, on a Mac, after PyInstaller made "dist/PS99 Sniper Core.app"):
#   dist/mac/PS99 Sniper.app                    launcher + the engine inside it
#   dist/mac/PS99-Sniper-Mac-<Chip>.dmg         what people download
#   dist/mac/PS99-Sniper-mac-<arch>-update.zip  what the app's auto-update downloads (just the engine)
# usage: build_mac/assemble.sh <version> <arm64|x86_64> [lowest macOS, default 12.0]
set -euo pipefail
VER="$1"; ARCH="$2"; MINOS="${3:-12.0}"
cd "$(dirname "$0")/.."
CHIP=$([ "$ARCH" = "arm64" ] && echo "AppleSilicon" || echo "Intel")
OUT="dist/mac"
rm -rf "dist/mac"
mkdir -p "$OUT"
CORE="dist/PS99 Sniper Core.app"
APP="$OUT/PS99 Sniper.app"
[ -x "$CORE/Contents/MacOS/PS99 Sniper Core" ] || { echo "engine not built"; exit 1; }

# the launcher (one universal program for both chips; it never changes, so macOS keeps its permissions)
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
clang -O2 -Wall -Wextra -Werror -arch arm64 -arch x86_64 -mmacosx-version-min=11.0 \
      -o "$APP/Contents/MacOS/PS99 Sniper" build_mac/launcher.c
sed "s#<string>12.0</string>#<string>$MINOS</string>#" build_mac/Info.plist > "$APP/Contents/Info.plist"
grep -q "<string>$MINOS</string>" "$APP/Contents/Info.plist"
cp build_mac/ps99sniper.icns "$APP/Contents/Resources/"
ditto "$CORE" "$APP/Contents/Resources/PS99 Sniper Core.app"
echo "$VER" > "$APP/Contents/Resources/runtime-version.txt"

# sign (ad-hoc): the engine, then the whole app around it
codesign --force --sign - --timestamp=none "$APP/Contents/Resources/PS99 Sniper Core.app"
codesign --force --sign - --timestamp=none "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"

# the update: just the engine
ditto -c -k --keepParent "$APP/Contents/Resources/PS99 Sniper Core.app" "$OUT/PS99-Sniper-mac-$ARCH-update.zip"
shasum -a 256 "$OUT/PS99-Sniper-mac-$ARCH-update.zip" | cut -d' ' -f1 | tr -d '\n' > "$OUT/PS99-Sniper-mac-$ARCH-update.zip.sha256"

# the download: a disk image with the app and a shortcut to Applications
STAGE="$(mktemp -d)"
ditto "$APP" "$STAGE/PS99 Sniper.app"
ln -s /Applications "$STAGE/Applications"
cp build_mac/HOW-TO-OPEN.txt "$STAGE/HOW TO OPEN.txt"
for try in 1 2 3 4 5; do          # (hdiutil sometimes says "Resource busy" on build machines: try again)
  hdiutil create -volname "PS99 Sniper" -srcfolder "$STAGE" -ov -format UDZO -fs HFS+ "$OUT/PS99-Sniper-Mac-$CHIP.dmg" && break
  [ $try = 5 ] && exit 1
  sleep 5
done
rm -rf "$STAGE"
ls -la "$OUT"
