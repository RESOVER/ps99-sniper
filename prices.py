"""The cheapest price seen for each pet: in the last 24 hours, and since the macro was started the last time.

logs/seen_prices.json keeps, for each pet, the lowest price of every 10 minutes that was NOT bought (so at most a day's
worth, it can't grow), and of every minute of the last hour (for the overlay). What was bought comes from logs/purchases.csv."""
import csv
import json
import os
import threading
import time
from datetime import datetime

DAY, STEP, HOUR = 86400, 600, 3600
LAST = {"day": DAY, "6h": 6 * HOUR}


def split(variant, shiny=False) -> tuple:
    """Shiny goes together with every variant: "Rainbow shiny" -> ("rainbow", True), "shiny" -> ("normal", True)"""
    parts = str(variant or "normal").lower().replace(",", " ").split()
    base = " ".join(w for w in parts if w != "shiny")
    return base or "normal", shiny is True or "shiny" in parts


def words(variant, shiny=False) -> str:
    """The other way round: "normal", "golden", "shiny", "golden shiny" ..."""
    variant, shiny = split(variant, shiny)
    return variant if not shiny else "shiny" if variant == "normal" else f"{variant} shiny"


def key(name, variant="normal", shiny=False) -> str:
    """One pet and variant."""
    variant, shiny = split(variant, shiny)
    return f"{' '.join(str(name).lower().split())}|{variant}|{'shiny' if shiny is True else ''}"


class Prices:
    def __init__(self, folder):
        self.path, self.bought_path = os.path.join(folder, "seen_prices.json"), os.path.join(folder, "purchases.csv")
        self._lock, self._stamp = threading.Lock(), None
        self.started, self.pets = 0.0, {}
        self.load()

    # ---- the file ----
    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.started = float(data.get("started") or 0)
            self.pets = {k: {"day": [list(x) for x in p.get("day", [])], "run": p.get("run"),
                             "hour": [list(x) for x in p.get("hour", [])]}
                         for k, p in (data.get("pets") or {}).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self) -> None:
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"started": self.started, "pets": self.pets}, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:                                      # (the other window is reading it: next time)
            pass

    def changed(self) -> bool:
        """Is there something new in the files since the last time this was asked? (Then it is loaded.)"""
        stamp = []
        for p in (self.path, self.bought_path):
            try:
                stamp.append(os.stat(p).st_mtime_ns)
            except OSError:
                stamp.append(0)
        if stamp == self._stamp:
            return False
        self._stamp = stamp
        self.load()
        return True

    # ---- the macro writes ----
    def new_run(self) -> None:
        with self._lock:
            self.started = time.time()
            for p in self.pets.values():
                p["run"] = None
            self._save()

    def seen(self, pet_key: str, price: int) -> None:
        now = time.time()
        with self._lock:
            for k in list(self.pets):                        # (older than a day: gone)
                self.pets[k]["day"] = [x for x in self.pets[k]["day"] if x[2] > now - DAY]
                self.pets[k]["hour"] = [x for x in self.pets[k].get("hour", []) if x[2] > now - HOUR]
                if not self.pets[k]["day"] and not self.pets[k]["run"]:
                    del self.pets[k]
            p = self.pets.setdefault(pet_key, {"day": [], "run": None, "hour": []})
            for name, length in (("day", STEP), ("hour", 60)):
                kept, step = p[name], int(now // length)
                if kept and kept[-1][0] == step:
                    if price <= kept[-1][1]:
                        kept[-1] = [step, price, now]
                else:
                    kept.append([step, price, now])
            if not p["run"] or price <= p["run"][0]:
                p["run"] = [price, now]
            self._save()

    def lowest(self, pet_key: str, span: str):
        """For the overlay: the cheapest price seen (and not bought) in the last "15" / "30" / "60" minutes or this
        "session" -> (price, when it was seen the last time), or None."""
        with self._lock:
            p = self.pets.get(pet_key)
            if not p:
                return None
            if span == "session":
                return tuple(p["run"]) if p["run"] else None
            since = time.time() - 60 * int(span)
            seen = [(x[1], -x[2]) for x in p.get("hour", ()) if x[2] >= since]
        return (min(seen)[0], -min(seen)[1]) if seen else None

    # ---- the window and the bot read ----
    def bought_since(self, since: float) -> dict:
        out = {}
        try:
            with open(self.bought_path, encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))[-500:]
        except OSError:
            return out
        for r in rows:
            try:
                t, price = datetime.fromisoformat(r[0]).timestamp(), int(r[4])
                k = key(r[1], r[2], r[3] == "True")
            except (ValueError, IndexError):
                continue
            if t >= since:
                out.setdefault(k, []).append((price, t))
        return out

    def summary(self, span: str, skipped: bool = False) -> dict:
        """span "day", "6h" or "session" -> {pet key: {"price", "time", "is_bought", "bought" (how many), "spent"}}
        The price: what was paid the last time, or if none was bought the cheapest one seen.
        skipped: always the cheapest one that wasn't bought."""
        since = time.time() - LAST[span] if span in LAST else self.started or time.time()
        out, purchases = {}, self.bought_since(since)
        for k, p in self.pets.items():
            seen = [(x[1], x[2]) for x in p["day"] if x[2] >= since] if span in LAST else [tuple(p["run"])] if p["run"] else []
            if skipped:                                      # (v1.0.87 also wrote down what it was about to buy)
                seen = [s for s in seen if not any(s[0] == b[0] and abs(s[1] - b[1]) < 120 for b in purchases.get(k, ()))]
            if seen:
                low = min(s[0] for s in seen)
                out[k] = {"price": low, "time": max(t for a, t in seen if a == low), "is_bought": False, "bought": 0, "spent": 0}
        for k, buys in purchases.items():
            if skipped:
                if k in out:
                    out[k]["bought"], out[k]["spent"] = len(buys), sum(b[0] for b in buys)
                continue
            price, t = max(buys, key=lambda b: b[1])         # bought: the last price paid, whatever was listed besides
            e = out[k] = {"price": price, "time": t, "is_bought": True}
            e["bought"], e["spent"] = len(buys), sum(b[0] for b in buys)
        return out


def bought_total(prices: Prices, span: str) -> tuple:
    """-> (how many were bought, for how much)"""
    all_of_them = prices.summary(span).values()
    return sum(e["bought"] for e in all_of_them), sum(e["spent"] for e in all_of_them)


def clock(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%I:%M %p").lstrip("0")


def when(t: float, bought=False) -> str:
    """"3:52 PM", "Yesterday 6:53 PM", "Bought 10:52 AM\""""
    d = datetime.fromtimestamp(t)
    if bought:
        return "Bought " + clock(t)
    return clock(t) if d.date() == datetime.now().date() else "Yesterday " + clock(t)
