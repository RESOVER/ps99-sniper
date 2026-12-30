"""How long the macro worked on each pet, for the page "Where the time goes".

logs/time_spent.json has, for each of the last 30 days, the seconds and the booth visits of every pet, so it can't grow.
What was bought comes from logs/purchases.csv (prices.py), counted from the moment the counting began."""
import json
import os
import time
from datetime import date, datetime, timedelta

KEEP = 30                                    # days
SPANS = {"Today": 1, "Last 7 days": 7, "Last 30 days": 30}


class TimeSpent:
    def __init__(self, folder):
        self.path = os.path.join(folder, "time_spent.json")
        self.since, self.days, self._saved = time.time(), {}, 0.0
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            days = {str(date.fromisoformat(d)): {str(k): [float(v[0]), int(v[1])] for k, v in pets.items()}
                    for d, pets in data["days"].items()}
            self.since, self.days = float(data["since"]), days
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass

    def add(self, pet_key: str, seconds: float, visits: int = 0) -> None:
        pets = self.days.setdefault(str(date.today()), {})
        t = pets.setdefault(pet_key, [0.0, 0])
        t[0], t[1] = t[0] + seconds, t[1] + visits
        if time.time() - self._saved > 20:
            self.save()

    def save(self) -> None:
        self._saved = time.time()
        first = str(date.today() - timedelta(days=KEEP - 1))
        self.days = {d: p for d, p in self.days.items() if d >= first}
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"since": self.since, "days": {d: {k: [round(v[0], 1), v[1]] for k, v in p.items()}
                                                         for d, p in self.days.items()}}, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:                                      # (the window is reading it: next time)
            pass

    def rows(self, prices, days: int) -> list:
        """[{"key", "seconds", "visits", "bought"}] of the last so many days, the most time first."""
        first = date.today() - timedelta(days=days - 1)
        out = {}
        for d, pets in self.days.items():
            if d >= str(first):
                for k, (seconds, visits) in pets.items():
                    r = out.setdefault(k, {"key": k, "seconds": 0.0, "visits": 0, "bought": 0})
                    r["seconds"] += seconds
                    r["visits"] += visits
        start = max(self.since, datetime.combine(first, datetime.min.time()).timestamp())
        for k, buys in prices.bought_since(start).items():
            if k in out:
                out[k]["bought"] = len(buys)
        return sorted((r for r in out.values() if r["seconds"] >= 1), key=lambda r: -r["seconds"])


def words(seconds: float) -> str:
    """"40 min", "17.2 h\""""
    return f"{max(1, round(seconds / 60))} min" if seconds < 3570 else f"{seconds / 3600:.1f} h"
