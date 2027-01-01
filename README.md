# PS99 Sniper (Windows and Mac)

Keeps checking Pet Simulator 99's Trading Terminal for the Gargantuans and Titanics you list. When one is listed,
it teleports to the booth and buys it, but only if it's exactly the right pet and variant at or below your price.

## Install on Windows
1. Download **PS99-Sniper-Setup.exe** from the latest release and double-click it.
2. Windows may say **"Windows protected your PC"** (the app isn't signed with a paid certificate).
   Click **More info → Run anyway**.
3. Click through the installer. Nothing else needs installing: Python, Tesseract and Node are inside the app.
4. Open **PS99 Sniper** from the desktop shortcut or the Start menu.

No admin rights needed. The app updates itself (Settings → Updates; "check for updates" at the top left).
If an antivirus complains, that's because the app controls the mouse and keyboard (that's what a macro does).

## Install on a Mac
The Mac version is no longer updated.
1. From [version 2.3.6](https://github.com/RESOVER/ps99-sniper/releases/tag/v2.3.6) download **PS99-Sniper-Mac-AppleSilicon.dmg** (M1/M2/M3/M4 Macs) or
   **PS99-Sniper-Mac-Intel.dmg** (older Intel Macs). Not sure? Apple menu → About This Mac → "Chip".
2. Open it and drag **PS99 Sniper** onto **Applications**.
3. Double-click PS99 Sniper in Applications. macOS says it can't check it (the app isn't from the App Store):
   click **Done**, then **System Settings → Privacy & Security** → scroll down → **Open Anyway** (type your password).
   On older macOS: right-click the app → **Open** → **Open**.
4. Allow it in **System Settings → Privacy & Security**: **Accessibility** (to click and type in Roblox) and
   **Screen Recording** (to see the game). Then quit it (**Cmd+Q**) and open it again.
   Optional: **Input Monitoring** makes the stop key work.

Needs macOS 12 or newer (Apple Silicon or Intel). Nothing else to install. macOS keeps the permissions through
updates (the app you allowed never changes; updates swap the engine inside
`~/Library/Application Support/PS99 Sniper/runtime`).

## Use
1. Open Roblox and join Pet Simulator 99. Keep Roblox big (full screen is best).
2. In the game, star the pets you want in the Trading Terminal (**Favourites**) - ONLY those. The order doesn't matter.
3. In the app press **Set up from my Favourites**: it opens your Favourites by itself and adds every pet.
   Type a max price in each row (e.g. `150b`). Everything saves by itself; **Edit** changes the name or variant, or removes the pet.
4. Switch **Dry run** on in Settings for the first test, keep Roblox on the Trading Terminal, press **Start** and don't
   touch the mouse. The Activity page says **Would have bought** when it would have bought. Then turn Dry run off.

## Run it minimized (Windows)
**Run minimized** (bottom left) opens a second Windows desktop in a window. It has its own screen and its own
mouse: Roblox and the macro run in there while you use your PC. Then minimize that window.
- It opens the game, starts the macro, and minimizes itself as soon as the macro is searching. The first time on a Roblox
  login, you log in there (if needed) and press **Start** yourself. After that it is one click.
- Without a separate Roblox account (below), Roblox on your normal desktop is closed first.
- Apps that start with Windows are closed in there (not on your normal desktop).
- The first time, Windows asks for permission (it switches on the Windows feature "child sessions") and may ask for your
  Windows password, not your PIN. An account without a password can't use this.
- **Minimize** it to keep it running. Closing it (X) stops Roblox and the macro and brings the normal app back.
- The stop key and the top-left corner work inside that window only. The hidden game has no sound.

**A Roblox account just for the macro:** Roblox keeps one login per Windows user, so playing on another account changes it for
the macro, too. **Settings → Separate Roblox account → Set up** makes a second Windows user, `PS99Macro`, and Roblox in the
hidden desktop runs as that user with its own login. It has no administrator rights, isn't on the sign-in screen, and its
random password is only in Windows' Credential Manager. **Remove** (or uninstalling the app) deletes it with its Roblox.

## Overlay in the game (Windows)
While the macro runs, a small panel in the game's top-right corner shows which pet it is looking for, what it is doing and
the cheapest price seen of every pet (green: at or below your max). Clicks go through it and the macro's own screenshots
don't have it. In **Settings** you choose the time for the cheapest price (15 or 30 minutes, an hour, this session) or
switch it off. It needs Windows 10 version 2004 or newer.

## What it does, in a loop
1. **Terminal:** it clicks your pet in **⭐ Favourites**.
   - "Unable to locate item!" → **Ok!**, next pet.
   - "Searching is complete! Teleport to server?" → **Yes!**. "Teleport Failed – Server is full" → **Ok**, and the
     pet is clicked again.
2. **At the booth:** it presses **E** and types the pet's name into the booth's search bar.
3. **Checking each tile:** it reads every asking price. From the cheapest at or below your max, it **hovers** the tile
   and reads the info panel: the **exact name** and **variant** (Rainbow / Golden / Shiny) must match.
4. **Buying:** tile → green price button. On "Purchase this item for 24,000,000 diamonds?" it reads that exact number
   and clicks **Yes!** only if it's ≤ your max. (Dry run clicks **No**.) Then it buys every other listing of that pet in the booth that is at or below your max, with the same checks.
5. **Back:** it closes the booth, goes **Supercomputer → Trading Terminal → ⭐ Favourites** and starts again.
6. **If Roblox closes or crashes** (Windows), it opens Pet Simulator 99 again and carries on. Switch it off in Settings:
   **Reopen Roblox if it closes**. When Roblox uses 10 GB of memory (less on a PC with less than 25 GB) or has been
   open for 6 hours, the macro restarts it between two searches (Settings: **Restart Roblox when it uses 10 GB**).
   If Roblox comes back on a different account, the macro stops and tells you. (Pressing Play on
   the website with another account can change it: switch back in the Roblox app itself.)

Roblox pop-ups it doesn't know are never clicked: if one stays up, the macro stops and tells you what it says.

## Stop it
- the stop key shown in the app (on laptops hold **Fn**; on a Mac this needs Input Monitoring),
- shove the mouse into the **top-left corner** of the screen,
- or the **Stop** button.

## Settings
- **Double check** (per pet, off by default: the switch in its row): the pet's picture must ALSO match (your Trade Calculator engine,
  `recognizer/core.js` + `recognise.js`). **Settings → Try the double check** shows whether it reads your pet.
- **Stop after spending:** a spending cap for one run.
- **Pause from Discord:** with your own bot (**Discord** page), `/pause` pauses the running macro, and `/start` lets it go on or starts it when it is off (the app has to be open on your PC); `/status` says if it's running, with a picture of the game, the cheapest price seen for each pet and what was bought in the last 6 hours or this session. `/update` installs the newest version, and a macro that was running goes on by itself afterwards.
- **Stuck alarm (Windows):** if the game gives no answer for 10 minutes, or 7 booths in a row have no readable price, Roblox is closed and opened again. If that doesn't help, you get a ping.
- **Pings you when it needs you:** if Roblox crashes or disconnects and the macro isn't back within 5 minutes, or if it has to stop because something is wrong.
- **Cheapest price seen** next to every pet (or what you last paid, if you bought it), for the last 24 hours or this session (click the heading to choose). **Exclude purchased** shows the cheapest one it skipped.
- **Discord:** a channel webhook gets buys, finds, disconnects and stops; a role can be pinged. **Ping if found** (the switch in its row) pings a second role when that pet is listed, even above your max. **Ping if close** (in a pet's **Edit** window) pings that role only when it is listed at most 5, 10 or 15% over your max. With your own bot, that message has a green **Buy** button (for members with Manage Server): the macro searches the pet again, checks every booth that leads to, and buys the first one at that price or less. It gives up after 8 servers, when a server was full 12 times in a row, or when the pet hasn't been listed for 5 minutes.
- **Updates:** install updates automatically, or only when you press "check for updates".

New pets: the hover panel needs nothing. The recognizer needs the pet's icon: **Settings → Get new icons** downloads every new one
from the BIG Games API in a few seconds. If it is not there yet, use **Add icon**.

## Where your stuff is
Settings, logs and purchase screenshots: `%APPDATA%\PS99 Sniper` (paste that into the File Explorer address bar).
On a Mac: `~/Library/Application Support/PS99 Sniper` (Finder → Go → Go to Folder…).
Updates and uninstalling keep them.
- `logs/sniper.log`: every search and decision. `logs/purchases.csv`: every purchase.
- `logs/purchases/`: a screenshot of every purchase and dry-run "would buy".
- `logs/last_tooltip.png`: the last info panel it read.

## Something wrong?
Run a self-check: open Command Prompt and paste

    "%LOCALAPPDATA%\Programs\PS99 Sniper\PS99 Sniper.exe" --selftest

then send `%APPDATA%\PS99 Sniper\logs\selftest.txt` and `sniper.log` from the same folder.
On a Mac, paste this into Terminal, then send the same two files from `~/Library/Application Support/PS99 Sniper/logs`:

    "/Applications/PS99 Sniper.app/Contents/MacOS/PS99 Sniper" --selftest

| Problem | What to do |
|---|---|
| "not it (name …)" for the right pet | The name must match the hover panel exactly; compare with `logs/last_tooltip.png` |
| It says a pet isn't in your Favourites | Star it in the Trading Terminal (the order doesn't matter), then Start again |
| It doesn't switch to Roblox | Roblox must already be running; otherwise the log gives you 5 s to click into it |
| Mac: it moves nothing / sees nothing | Privacy & Security → Accessibility / Screen Recording: switch PS99 Sniper off and on, then reopen it |

## Building (developers)
Every push to `main` builds the apps on GitHub Actions (`.github/workflows/build-windows.yml`):
- Windows: input test, PyInstaller, self-test, Inno Setup installer, install + update tests.
- Mac, on an Apple Silicon and an Intel Mac: self-test + input test from source, PyInstaller engine, launcher
  (`build_mac/launcher.c`) + signing + disk image (`build_mac/assemble.sh`), self-test of the built app, disk image
  install test, window check and update test.
- Then one release with both.

The computer-specific code is in `winplat.py` (Windows: SendInput, DXGI capture, Tesseract) and `macplat.py`
(macOS: Quartz events and capture, Apple Vision text reading); everything else is shared.
