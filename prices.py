"""The cheapest price seen for each pet: in the last 24 hours, and since the macro was started the last time.

logs/seen_prices.json keeps, for each pet, the lowest price of every 10 minutes that was NOT bought (so at most a day's
worth, it can't grow). What was bought comes from logs/purchases.csv."""
import csv
import json
import os
import threading
import time
from datetime import datetime

DAY, STEP = 86400, 600


def key(name, variant="normal", shiny=False) -> str:
    """One pet and variant. ("shiny" is a variant in the app and a switch in the macro)"""
    variant = str(variant or "normal").lower()
    if variant == "shiny":
        variant, shiny = "normal", True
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
            self.pets = {k: {"day": [list(x) for x in p.get("day", [])], "run": p.get("run")}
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
                if not self.pets[k]["day"] and not self.pets[k]["run"]:
                    del self.pets[k]
            p = self.pets.setdefault(pet_key, {"day": [], "run": None})
            step = int(now // STEP)
            if p["day"] and p["day"][-1][0] == step:
                if price <= p["day"][-1][1]:
                    p["day"][-1] = [step, price, now]
            else:
                p["day"].append([step, price, now])
            if not p["run"] or price <= p["run"][0]:
                p["run"] = [price, now]
            self._save()

    # ---- the window and the bot read ----
    def _purchases(self, since: float) -> dict:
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
        """span "day" or "session" -> {pet key: {"price", "time", "is_bought" (that very one), "bought", "spent"}}
        skipped: only what wasn't bought counts for the cheapest price."""
        since = time.time() - DAY if span == "day" else self.started or time.time()
        out, purchases = {}, self._purchases(since)
        for k, p in self.pets.items():
            seen = [(x[1], x[2]) for x in p["day"] if x[2] >= since] if span == "day" else [tuple(p["run"])] if p["run"] else []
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
            low = min(b[0] for b in buys)
            e = out.setdefault(k, {"price": low, "time": 0, "is_bought": True, "bought": 0, "spent": 0})
            if low <= e["price"]:
                e.update(price=low, time=max(t for a, t in buys if a == low), is_bought=True)
            e["bought"], e["spent"] = len(buys), sum(b[0] for b in buys)
        return out


def bought_total(prices: Prices, span: str) -> tuple:
    """-> (how many were bought, for how much)"""
    all_of_them = prices.summary(span).values()
    return sum(e["bought"] for e in all_of_them), sum(e["spent"] for e in all_of_them)


def when(t: float, bought=False) -> str:
    """"3:52 PM", "Yesterday 6:53 PM", "Bought 10:52 AM\""""
    d = datetime.fromtimestamp(t)
    clock = d.strftime("%I:%M %p").lstrip("0")
    if bought:
        return "Bought " + clock
    return clock if d.date() == datetime.now().date() else "Yesterday " + clock
