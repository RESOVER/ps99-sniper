# PS99 Sniper for Windows

## Install
1. Download **PS99-Sniper-Setup.exe** and double-click it.
2. Windows may say **"Windows protected your PC"** (the app isn't signed by a paid certificate).
   Click **More info → Run anyway**.
3. Click through the installer. Nothing else needs installing: Python, Tesseract and Node are inside the app.
4. Open **PS99 Sniper** from the desktop shortcut or the Start menu.

No admin rights needed. If an antivirus complains, that's because the app controls the mouse and keyboard
(that's what a macro does). Allow it, or use **PS99-Sniper-Portable.zip** instead (unzip, run `PS99 Sniper.exe`).

## Use
1. Open Roblox and join Pet Simulator 99.
2. In the game, open the Trading Terminal → gold-star **Favourites**. Favourite ONLY the Gargantuans you want.
3. In the app: **+ Add pet**, enter the exact name, variant, max price (e.g. `150b`) and its Fav # (1 = top-left).
   **Check Favourites** shows how the app numbers them. Press **Save**.
4. Leave **Dry run** ON for the first test, keep Roblox on the Trading Terminal, press **Start**, don't touch the mouse.
   The log says **WOULD HAVE BOUGHT** when it would have bought. Then turn Dry run off.

Tip: Windows display scaling and Roblox window size don't matter, but keep Roblox big (full screen is best).

## Stop it
- the stop key shown in the app (F8 by default; on some laptops hold **Fn**),
- or shove the mouse into the **top-left corner** of the screen,
- or the **Stop** button.

## Where your stuff is
Settings, logs and purchase screenshots: `%APPDATA%\PS99 Sniper` (paste that into the File Explorer address bar).
Uninstalling the app keeps them.

## Something wrong?
Run a self-check: open Command Prompt and paste

    "%LOCALAPPDATA%\Programs\PS99 Sniper\PS99 Sniper.exe" --selftest

then send `%APPDATA%\PS99 Sniper\logs\selftest.txt` and `sniper.log` from the same folder.
