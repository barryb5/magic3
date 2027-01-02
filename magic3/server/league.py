"""Decks that play each other in every pod, over and over, and the leaderboard that comes of it.

Every set of decks that can share a table plays once before any plays again, each time with the seats moved on by one and, once every
deck has had every seat, in another order of play. Each result is a line of JSON in a file, so the next run goes on from there.
"""
import datetime
import json
import math
from collections import Counter
from itertools import combinations, count, permutations

from .web import seat_names

SURE = 1.96  # standard deviations to either side that hold 95% of chances


class League:
    def __init__(self, decks, path, size=4):
        """`decks` is each deck by a short name that stays the same from run to run."""
        self.decks, self.path, self.size = decks, path, size
        self.names = dict(zip(decks, seat_names(list(decks.values()))))
        self.pods = list(combinations(sorted(decks), size))
        self.orders = list(permutations(range(1, size)))
        self.results, self.broken = [], False  # whether the file's last line was cut short
        self._read()
        self.turns = self._schedule()

    def _read(self):
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        self.broken = bool(text) and not text.endswith("\n")
        for line in text.splitlines():
            try:
                result = json.loads(line)
                if len(result["decks"]) == self.size and set(result["decks"]) <= set(self.decks):
                    self.results.append({key: result[key] for key in ("seed", "decks", "winner", "cycle", "unfinished", "day")})
            except (ValueError, KeyError, TypeError):
                print(f"A line of {self.path} can't be read: {line[:60]}")

    # --- Whose turn it is ---

    def _schedule(self):
        """(seed, the decks in their seats) for every game that hasn't been played, without end."""
        played = {(result["seed"], *result["decks"]) for result in self.results}
        for n in count():
            lap, pod = divmod(n, len(self.pods))
            order = self.orders[lap // self.size % len(self.orders)]
            seats = [self.pods[pod][seat] for seat in (0, *order)]
            first = lap % self.size
            seats = seats[first:] + seats[:first]
            if (n + 1, *seats) not in played:
                yield n + 1, seats

    def next(self):
        return next(self.turns)

    # --- What came of it ---

    def note(self, seed, seats, winner, cycle, unfinished=False):
        """`winner` is a seat's number, or None. An unfinished game, or one that an error stopped, counts for nobody."""
        result = {"seed": seed, "decks": seats, "winner": None if winner is None else seats[winner], "cycle": cycle, "unfinished": unfinished,
                  "day": datetime.date.today().isoformat()}
        self.results.append(result)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as file:
                file.write("\n" * self.broken + json.dumps(result) + "\n")
            self.broken = False
        except OSError as problem:
            print(f"A result can't be saved: {problem}", flush=True)

    def about(self):
        """The leaderboard, as the first page shows it."""
        results = list(self.results)  # another thread adds to them
        whole = [result for result in results if not result["unfinished"]]
        games, wins, cycles = Counter(), Counter(), Counter()
        pods = {pod: {"games": 0, "wins": dict.fromkeys(pod, 0)} for pod in self.pods}
        for result in whole:
            pod = pods[tuple(sorted(result["decks"]))]
            games.update(result["decks"])
            pod["games"] += 1
            if winner := result["winner"]:
                wins[winner] += 1
                cycles[winner] += result["cycle"]
                pod["wins"][winner] += 1
        rows = []
        for key, name in self.names.items():
            low, high = _range(wins[key], games[key])
            rows.append({"deck": key, "name": name, "style": self.decks[key].get("playstyle"), "games": games[key], "wins": wins[key],
                         "rate": wins[key] / games[key] if games[key] else None, "low": low, "high": high,
                         "cycle": cycles[key] / wins[key] if wins[key] else None})
        rows.sort(key=lambda row: (-1 if row["rate"] is None else row["rate"], row["games"]), reverse=True)
        return {"games": len(whole), "draws": sum(result["winner"] is None for result in whole), "unfinished": len(results) - len(whole),
                "since": results[0]["day"] if results else None, "even": 1 / self.size, "standings": rows, "pods": list(pods.values())}


def _range(wins, games):
    """Where the true share of wins probably is: Wilson's interval, which also holds for few games."""
    if not games:
        return None, None
    rate, spread = wins / games, SURE ** 2 / games
    middle, side = rate + spread / 2, SURE * math.sqrt(rate * (1 - rate) / games + spread / games / 4)
    return max((middle - side) / (1 + spread), 0), min((middle + side) / (1 + spread), 1)
