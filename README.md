# PS99 Sniper (Windows)

Keeps checking Pet Simulator 99's Trading Terminal for the Gargantuans and Titanics you list. When one is listed,
it teleports to the booth and buys it, but only if it's exactly the right pet and variant at or below your price.

## Install
1. Download **PS99-Sniper-Setup.exe** from the latest release and double-click it.
2. Windows may say **"Windows protected your PC"** (the app isn't signed with a paid certificate).
   Click **More info → Run anyway**.
3. Click through the installer. Nothing else needs installing: Python, Tesseract and Node are inside the app.
4. Open **PS99 Sniper** from the desktop shortcut or the Start menu.

No admin rights needed. The app updates itself (Settings → Updates; "check for updates" at the top).
If an antivirus complains, that's because the app controls the mouse and keyboard (that's what a macro does).

## Use
1. Open Roblox and join Pet Simulator 99. Keep Roblox big (full screen is best).
2. In the game, open the Trading Terminal → gold-star **Favourites**. Favourite ONLY the pets you want.
3. In the app press **Check Favourites**: it names every tile and can fill the pet list for you, in order.
   Type a max price on each card (e.g. `150b`). Click a card to change it.
4. Leave **Dry run** on for the first test, keep Roblox on the Trading Terminal, press **Start** and don't
   touch the mouse. The Activity feed says **Would have bought** when it would have bought. Then turn Dry run off.

## What it does, in a loop
1. **Terminal:** it clicks your pet in **⭐ Favourites**.
   - "Unable to locate item!" → **Ok!**, next pet.
   - "Searching is complete! Teleport to server?" → **Yes!**. "Teleport Failed – Server is full" → **Ok**, and the
     pet is clicked again.
2. **At the booth:** it presses **E** and types the pet's name into the booth's search bar.
3. **Checking each tile:** it reads every asking price. From the cheapest at or below your max, it **hovers** the tile
   and reads the info panel: the **exact name** and **variant** (Rainbow / Golden / Shiny) must match.
4. **Buying:** tile → green price button. On "Purchase this item for 24,000,000 diamonds?" it reads that exact number
   and clicks **Yes!** only if it's ≤ your max. (Dry run clicks **No**.)
5. **Back:** it closes the booth, goes **Supercomputer → Trading Terminal → ⭐ Favourites** and starts again.

Roblox pop-ups it doesn't know are never clicked: if one stays up, the macro stops and tells you what it says.

## Stop it
- the stop key shown in the app (F8 by default; on some laptops hold **Fn**),
- shove the mouse into the **top-left corner** of the screen,
- or the **Stop** button.

## Settings
- **Recognizer second check:** the pet's picture must ALSO match (your Trade Calculator engine,
  `recognizer/core.js` + `recognise.js`). The **Test Recognizer** tab shows whether it reads your pet.
- **Stop after spending:** a spending cap for one run.
- **Discord:** a channel webhook gets buys, finds, disconnects and stops; a role can be pinged.
- **Updates:** install updates automatically, or only when you press "check for updates".

New pets: the hover panel needs nothing. The recognizer needs the pet's icon; the app downloads missing icons from
the BIG Games API by itself, or use **Settings → Add icon from file…**.

## Where your stuff is
Settings, logs and purchase screenshots: `%APPDATA%\PS99 Sniper` (paste that into the File Explorer address bar).
Updates and uninstalling keep them.
- `logs/sniper.log`: every search and decision. `logs/purchases.csv`: every purchase.
- `logs/purchases/`: a screenshot of every purchase and dry-run "would buy".
- `logs/last_tooltip.png`: the last info panel it read.

## Something wrong?
Run a self-check: open Command Prompt and paste

    "%LOCALAPPDATA%\Programs\PS99 Sniper\PS99 Sniper.exe" --selftest

then send `%APPDATA%\PS99 Sniper\logs\selftest.txt` and `sniper.log` from the same folder.

| Problem | What to do |
|---|---|
| "not it (name …)" for the right pet | The name must match the hover panel exactly; compare with `logs/last_tooltip.png` |
| It clicks the wrong favourite | **Check Favourites** and compare the numbers with each card's Fav # |
| It doesn't switch to Roblox | Roblox must already be running; otherwise the log gives you 5 s to click into it |

## Building (developers)
Every push to `main` builds the app on GitHub Actions (`.github/workflows/build-windows.yml`): input test,
PyInstaller, self-test, Inno Setup installer, install + update tests, then a release.
