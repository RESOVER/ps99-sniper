"""This version's number, and what changed in each version (the app's Changelog page).

Every release needs a new VERSION here; the build stops at once if that one is already out.
    2.0.1   something is fixed or adjusted
    2.1.0   a new feature (the last number starts at 0 again)
    3.0.0   a big overhaul
Leave versions out of the list where nothing changes for the user."""
VERSION = "2.0.1"

SHOWN = 30                       # the page never grows past this

HEADINGS = {"1.0.68": "Version 2"}      # {the version it began with: heading} (v2 began with the new window)

VERSIONS = [                     # newest first
    ("2.0.1", "Dec 29", [("Changed", "Version numbers start with 2 now. Version 2 began with the new window in v1.0.68.")]),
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
    """[(version, day, [(kind, text)], is it the installed one?, heading above it or "")], newest first."""
    shown = VERSIONS[:SHOWN]
    mine = next((v for v, _d, _i in shown if number(v) <= number(installed)), "")
    out, last = [], ""
    for v, day, items in shown:
        era = next((h for start, h in sorted(HEADINGS.items(), key=lambda e: number(e[0]), reverse=True)
                    if number(v) >= number(start)), "")
        out.append((v, day, items, v == mine, era if era != last else ""))
        last = era
    return out
