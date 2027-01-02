"""How consistent a deck is:  python3 -m magic3.report decks/apology-tour-deck.json

Plays the deck's first turns many times. Three opponents only play lands, so this measures the deck by itself.
With --bots, four copies of the deck fight each other instead.
"""
import argparse
import json
from collections import Counter

from .games import categories, exact_share, play_many, summarize
from .pilot import HELD, KEEP_LANDS


def percent(share):
    return f"{share:.1%}".rjust(6)


def cell(value, form):
    """A dash if there is no figure, as no game got that far."""
    return "-".rjust(len(form.format(0))) if value is None else form.format(value)


def row(title, values, form):
    return f"{title:<24}" + "".join(cell(value, form) for value in values)


def typical_turn(cast):
    """The median turn, given how many were cast on each, or None if there were hardly any."""
    cast = [number or 0 for number in cast]  # None is a turn that no game finished
    if sum(cast) < 0.01:
        return None
    seen = 0
    for turn, number in enumerate(cast, 1):
        seen += number
        if number and seen >= sum(cast) / 2:
            return turn


def early_ends(s, turns, bots):
    """What there is to say about games that ended before the end of the last turn."""
    ended = Counter()
    for (how, _), number in s["ended"].items():
        ended[how] += number
    yield f"\nEnded before the end of turn {turns}: {ended.total():,} of {s['games']:,} games"
    yield from (f"  {number:>5,}  {how}: {reason}" for (how, reason), number in s["ended"].items())
    if bots:
        counts = ", ".join(f"{ended[how]:,} {how}" for how in ("won", "lost", "drawn"))
        yield f"By the end of turn {turns}: {counts} and {s['games'] - ended.total():,} still going."
        yield f"Win rate: {ended['won'] / s['games']:.1%} of all games played, with drawn games and those still going included."
        yield "A draw is neither a win nor a loss."
        yield "Figures for a turn leave out a drawn game that ended before or during that turn."
        yield "They keep a game that was won or lost, and nothing more happens in it."
    else:
        yield "Figures for a turn leave out every game that ended before or during that turn."
    yield "Opening hands and mulligans are from all games."


def show(deck, s, turns, keep_lands, bots=False):
    counts = Counter()
    labels = categories(deck)
    for item in deck["main"]:
        counts[labels[item["card"]][0]] += item["count"]
    size = sum(counts.values())
    yield f"{deck['name']}: {s['games']:,} games, first {turns} turns"
    yield f"Percentages of games are within about {98 / s['games'] ** 0.5:.1f} points."  # 95% of the time

    yield f"All four seats are played by {deck.get('playstyle', 'value')} bots, with this deck." if bots else "The other three seats only play lands."
    own = " A playstyle may be choosier." if bots else ""
    yield f"Hands kept: {keep_lands[0]} to {keep_lands[1]} lands, with something else that costs 3 or less in their colors.{own}"
    if s["ended"]:
        yield from early_ends(s, turns, bots)
    yield f"\nLands played by the end of turn {turns} (from hand)"
    if not s["lands_played"]:
        yield "   -"
    yield from (f"  {n:>2}  {percent(share)}  {'#' * round(share * 50)}" for n, share in s["lands_played"].items())

    yield "\n" + "By the end of turn".ljust(24) + "".join(f"{t:>8}" for t in range(1, turns + 1))
    fewer = min(s["games_by_turn"]) < s["games"]
    for title, values, form in [*[("Games counted", s["games_by_turn"], "{:8,}")] * fewer,
                                ("Lands played", s["average_lands_played"], "{:8.2f}"),
                                ("Lands in play", s["average_lands_in_play"], "{:8.2f}"),
                                ("At least a land a turn", s["hit_every_drop"], "{:8.1%}"),
                                ("Commander cast", s["commander_by"], "{:8.1%}"),
                                *[("Still in the game", s["still_in"], "{:8.1%}")] * bots]:
        yield row(title, values, form)
    yield f"The commander is {' and '.join(deck['cards'][key]['name'] for key in deck['commanders'])}."

    yield "\n" + row("On turn", range(1, turns + 1), "{:8}")
    yield row("Mana spent", s["mana_spent"], "{:8.2f}")
    yield row("Mana unused", s["mana_unused"], "{:8.2f}")
    yield row("Share unused", s["share_unused"], "{:8.1%}")
    yield row("Enough for an instant", s["could_respond"], "{:8.1%}")
    yield "The last line is games where the unused mana could pay for an instant or flash card held in hand."

    order = [label for label in ["Commander", *(label for label, _ in counts.most_common())] if label != "Land"]
    nothing = [0 if number else None for number in s["games_by_turn"]]
    yield "\n" + row("Cards cast on each turn", range(1, turns + 1), "{:8}") + "   Typical turn"
    for label in order:
        cast = s["cast"].get(label, nothing)
        yield row(label, cast, "{:8.2f}") + f"{typical_turn(cast) or ('held' if label in HELD and not bots else '-'):>15}"
    yield "The typical turn is the middle one of all those casts." + (
        "" if bots else " Held cards are never cast, as nothing threatens this deck.")

    yield "\n" + row("Had one and the mana by", range(1, turns + 1), "{:8}")
    yield from (row(label, s["affordable_by"].get(label, nothing), "{:8.1%}") for label in order)

    yield "\nFirst seven cards, before any mulligan"
    yield "  Lands   Games   Exact odds"
    for n in range(8):
        yield f"  {n:>5}  {percent(s['first_hand_lands'].get(n, 0))}  {percent(exact_share(counts['Land'], size, 7, n))}"
    yield "Mulligans: " + ", ".join(f"{n}: {share:.1%}" for n, share in s["mulligans"].items())

    yield "\nCategories in hand (average cards, and share of games with at least one)"
    yield f"{'':<14}{'In deck':>8}{'Opening hand kept':>21}{f'End of turn {turns}':>21}"
    for label, count in counts.most_common():
        cells = [s["hands"]["kept"].get(label, (0, 0)), s["hands"]["last"].get(label, nothing[-1:] * 2)]
        yield f"{label:<14}{count:>8}" + "".join(cell(average, "{:12.2f}") + cell(share, "{:9.1%}") for average, share in cells)
    yield f"Average cards in hand at the end of turn {turns}: " + cell(s["last_hand_size"], "{:.2f}").strip()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="magic3.report", description=__doc__.split("\n\n")[1])
    parser.add_argument("deck")
    parser.add_argument("--games", type=int, default=1000)
    parser.add_argument("--turns", type=int, default=5, help="the deck's own turns to play")
    parser.add_argument("--seed", type=int, default=1, help="the first game's seed; the rest follow it")
    parser.add_argument("--workers", type=int, default=4, help="games to play at the same time")
    parser.add_argument("--keep", type=int, nargs=2, default=KEEP_LANDS, metavar=("LEAST", "MOST"),
                        help="how many lands a hand must have to be kept")
    parser.add_argument("--bots", action="store_true", help="have bots attack and react in every seat, which takes longer")
    args = parser.parse_args(argv)
    with open(args.deck, encoding="utf-8") as file:
        deck = json.load(file)
    results = play_many(deck, range(args.seed, args.seed + args.games), args.turns, args.workers, args.keep, args.bots)
    print("\n".join(show(deck, summarize(results, args.turns), args.turns, args.keep, args.bots)))


if __name__ == "__main__":
    main()
