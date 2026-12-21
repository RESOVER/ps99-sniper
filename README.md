# PS99 Gargantuan Sniper (macOS)

The macro keeps checking the Trading Terminal for the Gargantuans you list. When one is listed, it teleports to the booth and buys it, but only if it's exactly the right pet and variant at or below your price.

## What it does, in a loop

1. **Terminal:** it clicks your pet in **⭐ Favourites**.
   - If the terminal says "Unable to locate item!", it clicks **Ok!** and moves on to the next pet.
   - If it says "Searching is complete! Teleport to server?", it clicks **Yes!**. After the black loading screen, if it sees "Teleport Failed – Server is full", it clicks **Ok** and clicks the pet again.
2. **At the booth:** it waits for the **E** prompt and presses E. Then it types the pet's name into the booth's search bar.
3. **Checking each tile:** it reads every asking price. Starting with the cheapest at or below your max, it **hovers** the tile and reads the info panel. The **exact name** and **variant** (Rainbow / Golden / Shiny) must match what you set.
4. **Buying:** it clicks the tile, then the green price button. On **"Purchase this item for 24,000,000 diamonds?"** it reads that exact number. It clicks **Yes!** only if the number is ≤ your max and matches the tile.
   - In dry run, it clicks **No** instead.
   - After buying, it clicks **Ok!** on "Purchase successful!".
5. **Back to the terminal:** it closes the booth, then goes ✕ → **Supercomputer** → scroll → **Trading Terminal** → **⭐ Favourites**, and starts again.

## One-time setup

1. Install Homebrew if you don't have it: https://brew.sh
2. Run `bash ~/Downloads/ps99-sniper/setup.command` in Terminal. It installs Python 3.12, Tesseract, Node and uv, plus everything the macro needs (the macro's Python lives in `~/.ps99-sniper-venv`).
   If macOS blocks it, right-click it and choose Open, or run `bash setup.command` in Terminal.
3. Open System Settings → Privacy & Security. Give **Terminal** access to **Accessibility**, **Screen Recording** and **Input Monitoring**. Then quit and reopen Terminal.
4. Open the menu: `bash ~/Downloads/ps99-sniper/start.command`. **No calibration is needed** — the macro finds your
   Favourites tiles on screen by their crown badges every time. Press **Check Favourites** once to see how it numbers them.

Everything else the macro needs to see (dialogs, buttons, the booth, the Supercomputer) is already included, cut from your screenshots.

## Before each session: your Favourites tab

- **Favourite only the Gargantuans you're sniping.** The macro clicks pets by their **position** in Favourites (`Fav #` in the menu: 1 = top-left, then left to right).
- The tiles are found fresh on every search, so adding or removing favourites is fine — just keep each pet's `Fav #` right.
  **Check Favourites** (menu) captures your screen and shows the numbers it sees.
- (The recognizer can't pick pets out on the terminal screen, so positions are how pets are chosen.)

## The menu

Two tabs:
- **Sniper** — your pets, the safety switches, the icon library, Start/Stop and the log.
- **Test Recognizer** — pick a pet, then either look at your screen (open the booth, mouse away from the tiles; it captures after 3 s) or load a screenshot. It answers **Works!** when the recognizer confidently finds that pet (so the second check would let it through) or **Failed!** with what it saw instead, plus the asking price under the pet and a marked-up preview.


| Field | Meaning |
|---|---|
| Fav # | The pet's position in your Favourites tab |
| Pet name | The exact name from the booth's hover panel, e.g. `Gargantuan Glass Squid`. Pick from the list or type a new one |
| Variant | Normal, Golden, Rainbow or Shiny |
| Max price | Buys only at or below this. Write it as `25m`, `1.5b`, `750k`… |
| Dry run | Goes all the way to the purchase question, reads the price, then clicks **No** |
| Recognizer second check | The pet's picture must also match, using your Trade Calculator engine (see below) |
| Stop after spending | A spending cap for one run |

Start always reminds you about Favourites. If dry run is off, it asks you to confirm real purchases.

To **stop**: click **Stop**, press **F8**, or move the mouse into the **top-left corner** of the screen.

## The recognizer (optional second check)

Your PS99 Trade Calculator engine (`recognizer/core.js` and `recognise.js`, unmodified) runs in Node. It reads every Gargantuan in the open booth. When it's switched on:

- **Before buying:** it must confidently name the **same pet** as the hover panel. If it's unsure, or names a different pet, the macro doesn't buy.
- **Fewer hovers:** tiles it is sure are other pets, or Titanics/Huges, are skipped without hovering.
- **Missing icons:** the macro won't start if a pet you listed isn't in its icon library. An unknown pet gets matched to a look-alike; in testing, Dumpling Dragon came back as "Exquisite Parrot".
- **Variants:** it checks the name only by default. In testing it read a Cardboard Astra as golden, so the hover panel decides the variant. `recognizer_checks_variant: true` in `config.yaml` lets it veto on variant too.

### New Gargantuans

The hover panel needs no icon, so a new pet works as soon as you type its name and favourite it.
The recognizer needs the new pet's icon:

- **Fetch missing icons (BIG Games API)** downloads the icon by name. That works once the API has it.
- **Add icon from file…** uses an icon you have. It must be the plain square art: no crown, no frame, no "?????".
- Or drop `Gargantuan Name.png` (and optionally `Gargantuan Name golden.png`) into `recognizer/new_icons/`. It's added the next time you start.

Added pets are saved in `recognizer/library.json`. `base-library.json` keeps the original 88 untouched.

## Logs

- `logs/sniper.log` has every search and decision.
- `logs/purchases.csv` lists each purchase: time, pet, variant, exact price.
- `logs/purchases/` has a screenshot of every purchase, and of every dry-run "would buy".
- `logs/last_tooltip.png` shows the last info panel it read.

## If something goes wrong

| Problem | What to do |
|---|---|
| Clicks do nothing | Check Accessibility for Terminal. Click into Roblox once before starting |
| "not it (name …)" for the right pet | The name must match the hover panel exactly; compare with `logs/last_tooltip.png` |
| It clicks the wrong favourite | Menu → **Check Favourites** and compare the numbers with each pet's Fav # |
| It doesn't switch to Roblox | Roblox must already be running; if macOS won't bring it forward, the log says so and gives you 5 s to click into it |
