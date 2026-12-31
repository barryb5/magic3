"""Plays the deck's first turns many times and adds up what happened."""
import functools
import math
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

from ..engine.game import Game
from ..bot.styles import bot_for
from .pilot import KEEP_LANDS, Bystander, Pilot, is_land

SEATS = 4


@dataclass
class Result:
    """One game. Hands are the first label of each card, and lists by turn start with the deck's own first turn."""
    first_hand: list = field(default_factory=list)  # the first seven, before any mulligan
    kept_hand: list = field(default_factory=list)
    last_hand: list = field(default_factory=list)  # as the last turn ends, after discarding
    mulligans: int = 0
    lands_played: list = field(default_factory=list)  # in total so far, from hand only
    lands_in_play: list = field(default_factory=list)
    commander_turn: int | None = None
    out_on_turn: int | None = None  # the turn it didn't get to, because it had lost or the game was over
    won: bool = False
    # On each of its turns:
    mana_spent: list = field(default_factory=list)
    mana_unused: list = field(default_factory=list)  # what untapped permanents could still make in the end step, and any lost
    could_respond: list = field(default_factory=list)  # whether that could have paid for an instant it was holding
    casts: list = field(default_factory=list)  # the category of each card cast
    affordable: list = field(default_factory=list)  # the categories it had both a card and the mana for


def categories(deck):
    """Card key -> its labels. A card without any goes by its type, or as a land if either side is one."""
    labels = {key: ["Commander"] for key in deck["commanders"]}
    for item in deck["main"]:
        card = deck["cards"][item["card"]]
        kind = "Land" if is_land(card) else "Creature" if "Creature" in card["faces"][0]["types"] else card["faces"][0]["types"][-1]
        labels[item["card"]] = item.get("categories") or [kind]
    return labels


def play(deck, seed, turns=5, keep_lands=KEEP_LANDS, bots=False):
    return run(deck, seed, turns, keep_lands, bots)[1]


def seats(game, labels, keep_lands=KEEP_LANDS, bots=False, deck=None):
    """Who makes each player's choices. The deck being measured has the first seat."""
    if bots:
        return [bot_for(deck or {}, game, player, labels, keep_lands=keep_lands) for player in range(SEATS)]
    return [Pilot(game, labels, keep_lands=keep_lands), *[Bystander()] * (SEATS - 1)]


def fill(result, turns):
    """Completes the lists of a game that ended early. Totals stay as they were, and nothing happens on the missing turns."""
    result.out_on_turn = len(result.lands_played) + 1
    for _ in range(turns - len(result.lands_played)):
        for total in (result.lands_played, result.lands_in_play):
            total.append(total[-1] if total else 0)
        for each, nothing in ((result.mana_spent, 0), (result.mana_unused, 0), (result.could_respond, False),
                              (result.casts, []), (result.affordable, set())):
            each.append(nothing)


def run(deck, seed, turns=5, keep_lands=KEEP_LANDS, bots=False):
    """Plays until the end of the deck's turn number `turns`. Returns the game and its Result."""
    labels, result = categories(deck), Result()
    game = Game([deck] * SEATS, seed)
    players = seats(game, labels, keep_lands, bots, deck)
    pilot = players[0]
    played, mine = 0, None  # mine: the number of the turn it is taking, among all players' turns

    def hand():
        return [labels[card.key][0] for card in pilot._hand()]

    me = game.state.players[0]
    game.start()
    result.first_hand = hand()
    while game.decision:
        state, decision = game.state, game.decision
        if state.turn and not result.kept_hand:
            result.kept_hand = hand()
        if mine is not None and state.turn != mine:  # its turn has just ended
            result.lands_played.append(played)
            result.lands_in_play.append(len(pilot._lands_in_play()))
            result.mana_spent.append(me.mana_spent - before[0])
            result.mana_unused.append(left + me.mana_lost - before[1])
            result.could_respond.append(respond)
            result.casts.append(casts)
            result.affordable.append(affordable)
            mine = None
            if len(result.lands_played) == turns:
                result.last_hand = hand()
                return game, result
        if state.turn and state.active == 0 and mine is None:
            mine, before = state.turn, (me.mana_spent, me.mana_lost)
            casts, affordable, left, respond = [], set(), 0, False
        if mine is not None and decision.player == 0 and decision.kind == "priority" and not state.zone("stack"):
            if state.step.startswith("main"):
                affordable |= pilot.affordable()
            elif state.step == "end":
                left, respond = pilot.unused_mana(), pilot.could_respond()
        if me.lost:
            break
        picked = players[decision.player].choose(decision)
        data = decision.options[picked].data or {}
        if decision.player == 0:
            if decision.kind == "mulligan" and not data["keep"]:
                result.mulligans += 1
            played += data.get("action") == "play-land"
            if data.get("action") == "cast":
                casts.append(labels[pilot._card(data["object"]).key][0])
                if casts[-1] == "Commander" and result.commander_turn is None:
                    result.commander_turn = len(result.lands_played) + 1
        game.answer(decision.id, picked)
    if not bots:
        raise RuntimeError(f"The game with seed {seed} ended before turn {turns}.")
    result.won = not me.lost
    fill(result, turns)
    return game, result


def play_many(deck, seeds, turns=5, workers=1, keep_lands=KEEP_LANDS, bots=False):
    job = functools.partial(play, deck, turns=turns, keep_lands=keep_lands, bots=bots)
    if workers == 1:
        return [job(seed) for seed in seeds]
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(job, seeds, chunksize=1 if bots else 10))


def exact_share(wanted, cards, drawn, n):
    """The chance of exactly n of the `wanted` cards among `drawn` cards from a deck of this many."""
    return math.comb(wanted, n) * math.comb(cards - wanted, drawn - n) / math.comb(cards, drawn)


def summarize(results):
    games = len(results)
    turns = range(len(results[0].lands_played))

    def share(test):
        return sum(map(test, results)) / games

    def spread(values):
        return {value: n / games for value, n in sorted(Counter(values).items())}

    def average(name):
        return [sum(getattr(r, name)[t] for r in results) / games for t in turns]

    def hand(name):
        hands = [Counter(getattr(r, name)) for r in results]
        return {label: (sum(h[label] for h in hands) / games, sum(h[label] > 0 for h in hands) / games)
                for label in sorted({label for h in hands for label in h})}

    def each_category(count):
        found = {label for r in results for turn in (*r.casts, *r.affordable) for label in turn}
        return {label: [sum(count(r, label, t) for r in results) / games for t in turns] for label in sorted(found)}

    spent, unused = average("mana_spent"), average("mana_unused")
    return {
        "games": games,
        "mana_spent": spent,
        "mana_unused": unused,
        "share_unused": [u / (s + u) if s + u else 0 for s, u in zip(spent, unused)],
        "could_respond": average("could_respond"),
        "cast": each_category(lambda r, label, t: r.casts[t].count(label)),
        "affordable_by": each_category(lambda r, label, t: any(label in turn for turn in r.affordable[:t + 1])),
        "lands_played": spread(r.lands_played[-1] for r in results),
        "average_lands_played": average("lands_played"),
        "average_lands_in_play": average("lands_in_play"),
        "hit_every_drop": [share(lambda r: r.lands_played[t] >= t + 1) for t in turns],
        "first_hand_lands": spread(r.first_hand.count("Land") for r in results),
        "mulligans": spread(r.mulligans for r in results),
        "hands": {name: hand(f"{name}_hand") for name in ("first", "kept", "last")},
        "last_hand_size": sum(len(r.last_hand) for r in results) / games,
        "still_in": [share(lambda r: r.out_on_turn is None or r.out_on_turn > t + 1 or r.won) for t in turns],
        "commander_by": [share(lambda r: r.commander_turn is not None and r.commander_turn <= t + 1) for t in turns],
    }
