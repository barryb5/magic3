"""Decks that play each other in every pod, over and over, and the leaderboard that comes of it.

Decks share a table only with others of their bracket. Every set of them that can plays once before any plays again, each time with the
seats moved on by one and, once every deck has had every seat, in another order of play. Each result is a line of JSON in a file, so
the next run goes on from there. Beside it, leaderboard.md has the standings for people to read. It is only ever made from the results.
"""
import datetime
import json
import math
import os
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations, count, permutations

from ..brackets import BracketError
from .web import seat_names

SURE = 1.96  # standard deviations to either side that hold 95% of chances


class League:
    def __init__(self, decks, path, size=4):
        """`decks` is each deck by a short name that stays the same from run to run. Each has a bracket."""
        self.decks, self.path, self.size = decks, path, size
        self.names = dict(zip(decks, seat_names(list(decks.values()))))
        brackets = {bracket: sorted(key for key in decks if decks[key]["bracket"] == bracket)
                    for bracket in sorted({deck["bracket"] for deck in decks.values()})}
        self.short = [bracket for bracket, keys in brackets.items() if len(keys) < size]  # these sit out
        self.pods = [pod for keys in brackets.values() for pod in combinations(keys, size)]
        if not self.pods:
            found = "; ".join(f"bracket {bracket} has {', '.join(keys)}" for bracket, keys in brackets.items())
            raise BracketError(f"no bracket has the {size} decks a pod needs: {found or 'there are no decks'}")
        for bracket in self.short:
            keys = brackets[bracket]
            print(f"Bracket {bracket} sits out, as a pod needs {size} decks and it has {len(keys)}: {', '.join(keys)}", flush=True)
        self.board = path.with_name("leaderboard.md")
        self.orders = list(permutations(range(1, size)))
        self.results, self.broken = [], False  # whether the file's last line was cut short
        self.seeds = set()  # all that the file has, even of results that don't count
        self._read()
        self._save_board()
        self.turns = self._schedule()

    def _read(self):
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        self.broken = bool(text) and not text.endswith("\n")
        pods, others = set(self.pods), 0
        for line in text.splitlines():
            try:
                result = json.loads(line)
                self.seeds.add(result["seed"])
                if tuple(sorted(result["decks"])) in pods:
                    self.results.append({key: result[key] for key in ("seed", "decks", "winner", "cycle", "unfinished", "day")})
                else:
                    others += 1
            except (ValueError, KeyError, TypeError):
                print(f"A line of {self.path} can't be read: {line[:60]}")
        if others:
            print(f"{others} {'result' if others == 1 else 'results'} in {self.path} {'is' if others == 1 else 'are'}n't between {self.size} decks "
                  "of one bracket in this league. They stay in the file, but don't count.", flush=True)

    # --- Whose turn it is ---

    def _schedule(self):
        """(seed, the decks in their seats) for every game that hasn't been played, without end. Each has a seed that no result has,
        so a pod's turn doesn't depend on seeds, which also went to results that no longer count."""
        played = Counter(tuple(result["decks"]) for result in self.results)
        seeds = (seed for seed in count(1) if seed not in self.seeds)
        for n in count():
            lap, pod = divmod(n, len(self.pods))
            order = self.orders[lap // self.size % len(self.orders)]
            seats = [self.pods[pod][seat] for seat in (0, *order)]
            first = lap % self.size
            seats = seats[first:] + seats[:first]
            if played[tuple(seats)]:
                played[tuple(seats)] -= 1
            else:
                yield next(seeds), seats

    def next(self):
        return next(self.turns)

    # --- What came of it ---

    def note(self, seed, seats, winner, cycle, unfinished=False):
        """`winner` is a seat's number, or None. An unfinished game, or one that an error stopped, counts for nobody."""
        result = {"seed": seed, "decks": seats, "winner": None if winner is None else seats[winner], "cycle": cycle, "unfinished": unfinished,
                  "day": datetime.date.today().isoformat()}
        self.results.append(result)
        self.seeds.add(seed)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as file:
                file.write("\n" * self.broken + json.dumps(result) + "\n")
            self.broken = False
        except OSError as problem:
            print(f"A result can't be saved: {problem}", flush=True)
        self._save_board()

    def _save_board(self):
        """Replaces the file in one step, so that it is never half-written."""
        new = self.board.with_name(self.board.name + ".tmp")
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            new.write_text(_page(self.about(), self.size), encoding="utf-8")
            os.replace(new, self.board)
        except OSError as problem:
            print(f"The leaderboard can't be saved: {problem}", flush=True)
            try:
                new.unlink(missing_ok=True)
            except OSError:
                pass  # the next one is written over it

    def about(self):
        """The leaderboard, as the first page and the file show it. Decks are ranked among those of their bracket that have played."""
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
            rows.append({"deck": key, "name": name, "bracket": self.decks[key]["bracket"],
                         "style": self.decks[key].get("playstyle"), "games": games[key], "wins": wins[key],
                         "rate": wins[key] / games[key] if games[key] else None, "low": low, "high": high,
                         "cycle": cycles[key] / wins[key] if wins[key] else None})
        rows.sort(key=lambda row: (-1 if row["rate"] is None else row["rate"], row["games"]), reverse=True)
        rows.sort(key=lambda row: row["bracket"])
        ranked = Counter()
        for row in rows:
            ranked[row["bracket"]] += 1
            row["rank"] = ranked[row["bracket"]] if row["games"] else None
        return {"games": len(whole), "draws": sum(result["winner"] is None for result in whole), "unfinished": len(results) - len(whole),
                "since": results[0]["day"] if results else None, "even": 1 / self.size, "standings": rows,
                "short": self.short, "pods": list(pods.values())}


def _page(about, size):
    """The leaderboard in Markdown. It rounds halves up, as the page's JavaScript does, so that both show the same."""
    def percent(share):
        return "–" if share is None else f"{math.floor(100 * share + .5)}%"

    games = f"{about['games']} {'game' if about['games'] == 1 else 'games'}" + (f" since {about['since']}" if about["since"] else "")
    games += f", {about['draws']} drawn" if about["draws"] else ""
    games += f". {about['unfinished']} more never finished and don't count" if about["unfinished"] else ""
    lines = ["# Leaderboard", "", f"Updated {datetime.datetime.now():%Y-%m-%d %H:%M:%S}. {games}.", "",
             "Decks only meet others of their bracket, so they are ranked within it. The likely range is where a deck's true win rate "
             f"probably is. An even share is {percent(about['even'])}."]
    for bracket in dict.fromkeys(row["bracket"] for row in about["standings"]):
        rows = [row for row in about["standings"] if row["bracket"] == bracket]
        lines += ["", f"## Bracket {bracket}", ""]
        if bracket in about["short"]:
            lines += [f"Sits out: a pod needs {size} decks.", ""]
        cells = [["Rank", "Deck", "Style", "Games", "Wins", "Win rate", "Likely range", "Usual win"]]
        for row in rows:
            cycle = "–" if row["cycle"] is None else f"Cycle {Decimal(row['cycle']).quantize(Decimal('0.1'), ROUND_HALF_UP)}"
            cells.append([str(row["rank"] or "–"), row["name"].replace("|", "\\|"), row["style"] or "–", str(row["games"]), str(row["wins"]),
                          percent(row["rate"]), "–" if row["rate"] is None else f"{percent(row['low'])} to {percent(row['high'])}", cycle])
        wide = [max(map(len, column)) for column in zip(*cells)]
        cells.insert(1, ["-" * width for width in wide])
        lines += ["| " + " | ".join(cell.ljust(width) for cell, width in zip(row, wide)) + " |" for row in cells]
    return "\n".join(lines) + "\n"


def _range(wins, games):
    """Where the true share of wins probably is: Wilson's interval, which also holds for few games."""
    if not games:
        return None, None
    rate, spread = wins / games, SURE ** 2 / games
    middle, side = rate + spread / 2, SURE * math.sqrt(rate * (1 - rate) / games + spread / games / 4)
    return max((middle - side) / (1 + spread), 0), min((middle + side) / (1 + spread), 1)
