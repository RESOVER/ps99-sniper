"""This version's number, and what changed in each version (the app's Changelog page).

Every release needs a new VERSION here; the build stops at once if that one is already out.
    2.0.1   something is fixed or adjusted
    2.1.0   a new feature (the last number starts at 0 again)
    3.0.0   a big overhaul
Leave versions out of the list where nothing changes for the user."""
VERSION = "2.5.1"

SHOWN = 30                       # the page never grows past this

VERSIONS = [
    ("2.5.1", "Dec 31", [("Changed", "Settings are in groups: Buying, While it runs, Roblox, Pets and App."),
                         ("Fixed", "Titanic Valentine's Cat, Valentine's Axolotl, Pink Balloon Cat and Piñata Cat have their exact name from "
                                   "the game, so the macro can buy them.")]),
    ("2.5.0", "Dec 31", [("New", "Settings → Get new icons: downloads every new Titanic and Gargantuan from BIG Games in a few seconds, without "
                                 "an update.")]),
    ("2.4.2", "Dec 31", [("Fixed", "Sync with Favourites could miss some Titanics (3 of 7 found), and the macro could skip them for one search "
                                   "after an update."),
                         ("Fixed", "A Rainbow Shiny on a mostly black pet (Spookmas Cat) was read as Shiny in Favourites.")]),
    ("2.4.1", "Dec 31", [("New", "The icon of the Gargantuan Party Crown Goat (normal and golden).")]),
    ("2.4.0", "Dec 30", [("New", "Shiny goes together with every variant. Press Edit on a pet: choose Normal, Golden or Rainbow, and switch "
                                 "Shiny on next to it."),
                         ("New", "Shiny pets have a silver frame and a sparkle on their icon."),
                         ("New", "Run minimized is one click: it opens the game, starts the macro and minimizes itself. The first time on a "
                                 "Roblox login, you press Start yourself."),
                         ("New", "The apps that start with Windows are closed in the hidden desktop. They stay open on your normal one."),
                         ("Changed", "The Discord page hides the setup steps once something is set up."),
                         ("Fixed", "Golden Shiny tiles in Favourites could be read as Normal.")]),
    ("2.3.6", "Dec 30", [("Fixed", "If a seller changes the price while the macro is buying, it reads the booth again and buys at the new "
                                   "price if that fits your max. Before, it skipped that pet."),
                         ("Fixed", "After a purchase, it looks for more of that pet in the booth even if a player's label hides the E prompt.")]),
    ("2.3.5", "Dec 30", [("Changed", "/status in Discord shows the prices of the last 6 hours instead of 24.")]),
    ("2.3.4", "Dec 30", [("Changed", "Roblox is restarted as soon as it uses 10 GB of memory, not only after 6 hours. It could reach more "
                                     "than 15 GB before.")]),
    ("2.3.3", "Dec 30", [("Changed", "After you press Buy, the same pet at the same price can ping you again as soon as that try is over, "
                                     "whether it worked or not.")]),
    ("2.3.2", "Dec 30", [("Changed", "/start in Discord also starts the macro when it's off, not only when it's paused. The app has to be "
                                     "open on your PC.")]),
    ("2.3.1", "Dec 30", [("Fixed", "Favourites tiles in one row could get mixed-up numbers when it had Titanics and Gargantuans side by side.")]),
    ("2.3.0", "Dec 30", [("New", "Buy button under \"Pet close to your price\" in Discord. The macro goes back and buys that pet at that "
                                 "price or less. It tries up to 8 servers, and a full one 12 times, then says if it failed."),
                         ("Changed", "For the Buy button, your bot needs permission to write in your channel. Open Discord in this app's left menu and press "
                                     "Invite bot, if it is shown there.")]),
    ("2.2.0", "Dec 29", [("New", "/update in Discord installs the newest version. If the macro was running, it goes on by itself."),
                         ("New", "Stuck alarm: if the game gives no answer for 10 minutes, Roblox is closed and opened again. If that "
                                 "doesn't help, you get a ping."),
                         ("New", "Where the time goes: hours, purchases and time per buy for every pet. At the bottom of Settings.")]),
    ("2.1.0", "Dec 29", [("New", "Separate Roblox account: Roblox in the hidden desktop can keep its own login, so playing on your "
                                 "PC never changes it. Set it up in Settings.")]),
    ("2.0.3", "Dec 29", [("Fixed", "Cheapest and Ping if close could ignore a price for the whole session after misreading that pet "
                                   "once. It is checked again now.")]),
    ("2.0.2", "Dec 29", [("Changed", "If you joined with the same account on another device, the macro clicks Reconnect and goes on "
                                     "instead of stopping. Pause it first if you want to keep playing there.")]),
    ("2.0.1", "Dec 29", [("Changed", "Full servers: three tries on the first visit, then the next pet. They no longer use up the "
                                     "second visit.")]),
    ("2.0.0", "Dec 29", [("New", "Ping if close: a Discord ping when a pet is listed at most 5, 10 or 15% over your max. Switch it on "
                            "for each pet under Edit."),
                    ("Changed", "A full server counts as a try now: never more than two tries in a row for the same pet."),
                    ("Fixed", "No \"found\" ping on top of the \"bought\" ping for the same listing."),
                    ("Fixed", "Cheapest missed a pet that was over your max when a cheaper variant was in the same booth.")]),
    ("1.0.99", "Dec 29", [("New", "Restarts Roblox after 6 hours, between two searches, so its memory doesn't fill up and crash it. "
                            "Switch it off in Settings.")]),
    ("1.0.98", "Dec 29", [("New", "Overlay in the game's top-right corner: what the macro is doing and the cheapest price seen of every "
                            "pet. Choose the time or switch it off in Settings.")]),
    ("1.0.94", "Dec 29", [("New", "This changelog. A dot appears next to it after an update."),
                    ("Fixed", "If a seller leaves just as the macro opens their booth, it answers No to \"restore your "
                              "booth listings\" and goes back to the terminal.")]),
    ("1.0.93", "Dec 29", [("Removed", "Own login for the macro (added in v1.0.92).")]),
    ("1.0.90", "Dec 28", [("Changed", "Pets you bought show the last price you paid. The rest show the cheapest price seen.")]),
    ("1.0.88", "Dec 28", [("New", "Discord ping if Roblox closes and the macro can't get back in within 5 minutes."),
                          ("New", "Exclude purchased: see the cheapest prices it skipped."),
                          ("Changed", "/stats is now part of /status.")]),
    ("1.0.87", "Dec 28", [("New", "Cheapest price seen next to every pet, for the last 24 hours or this session.")]),
    ("1.0.86", "Dec 28", [("Fixed", "The Trading Terminal button wasn't found in the Supercomputer menu.")]),
    ("1.0.85", "Dec 28", [("New", "Asks before starting on a different Roblox account.")]),
    ("1.0.83", "Dec 28", [("New", "Reopens Roblox and carries on if it closes or crashes."),
                          ("Fixed", "Prices in trillions, like 1t, are read.")]),
    ("1.0.81", "Dec 27", [("New", "5 pet name suggestions that forgive typos."),
                          ("Fixed", "Black boxes while resizing the window.")]),
    ("1.0.68", "Dec 27", [("New", "New window with a sidebar. Everything saves by itself.")]),
]


def number(version: str) -> tuple:
    return tuple(int(x) for x in version.split("."))


def entries(installed: str) -> list:
    """[(version, day, [(kind, text)], is it the installed one?)], newest first."""
    out = VERSIONS[:SHOWN]
    mine = next((v for v, _d, _i in out if number(v) <= number(installed)), "")
    return [(*e, e[0] == mine) for e in out]
