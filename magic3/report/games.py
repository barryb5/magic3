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
    """One game. Hands are the first label of each card, and lists by turn start with the deck's own first turn. They hold the
    turns it finished, and the missing ones too if `fill` has added them."""
    first_hand: list = field(default_factory=list)  # the first seven, before any mulligan
    kept_hand: list = field(default_factory=list)
    last_hand: list = field(default_factory=list)  # as the last turn ends, after discarding
    mulligans: int = 0
    lands_played: list = field(default_factory=list)  # in total so far, from hand only
    lands_in_play: list = field(default_factory=list)
    commander_turn: int | None = None
    out_on_turn: int | None = None  # the first turn that `fill` added, because it had won or lost by then
    ended: str | None = None  # won, lost or drawn, if that was before the end of the last turn asked for
    reason: str | None = None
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


def ending(game):
    """Whether the deck has won, lost or drawn, and why. If everyone left loses at once, that is a draw."""
    state = game.state
    said = {event["action"]: event["reason"] for event in game.log
            if event["action"] == "draw-game" or event["action"] == "lose-game" and event["player"] == 0}
    if game.winner == 0:
        return "won", "everyone else lost" if state.winner is None else "a card said so"
    if state.players[0].lost and state.turn_order():
        return "lost", said["lose-game"]
    if game.winner is not None:
        return "lost", "another player won the game"
    return "drawn", said.get("draw-game", "everyone left lost at once")


def run(deck, seed, turns=5, keep_lands=KEEP_LANDS, bots=False):
    """Plays until the end of the deck's turn number `turns`, or until it has won, lost or drawn. Returns the game and its Result."""
    labels, result = categories(deck), Result()
    game = Game([deck] * SEATS, seed)
    players = seats(game, labels, keep_lands, bots, deck)
    pilot = players[0]
    played, mine = 0, None  # mine: the number of the turn it is taking, among all players' turns

    def hand():
        return [labels[card.key][0] for card in pilot._hand()]

    def seen():
        return len(pilot._lands_in_play()), hand()

    def lost_on(turn):
        return any(e["action"] == "lose-game" and e["player"] == 0 and e["turn"] == turn for e in reversed(game.log))

    me = game.state.players[0]
    game.start()
    result.first_hand = hand()
    while True:
        state, decision = game.state, game.decision
        if state.turn and not result.kept_hand:
            result.kept_hand = hand()
        if mine is not None and state.turn != mine and not (me.lost and lost_on(mine)):  # its turn has just ended
            lands, held = last if me.lost else seen()  # if it has lost since then, its cards are gone
            result.lands_played.append(played)
            result.lands_in_play.append(lands)
            result.mana_spent.append(me.mana_spent - before[0])
            result.mana_unused.append(left + me.mana_lost - before[1])
            result.could_respond.append(respond)
            result.casts.append(casts)
            result.affordable.append(affordable)
            mine = None
            if len(result.lands_played) == turns:
                result.last_hand = held
                return game, result
        if not decision or me.lost:
            break
        if state.turn and state.active == 0 and mine is None:
            mine, before = state.turn, (me.mana_spent, me.mana_lost)
            casts, affordable, left, respond, last = [], set(), 0, False, seen()
        if mine is not None and decision.player == 0 and decision.kind == "priority" and not state.zone("stack"):
            last = seen()
            if state.step.startswith("main"):
                affordable |= pilot.affordable()
            elif state.step == "end":
                left, respond = pilot.unused_mana(), pilot.could_respond()
        picked = players[decision.player].choose(decision)
        data = decision.options[picked].data or {}
        if decision.player == 0:
            if decision.kind == "mulligan" and not data["keep"]:
                result.mulligans += 1
            if mine is not None and decision.kind == "discard" and state.step == "cleanup":  # it is offered its whole hand
                last = last[0], [labels[pilot._card(o.data["object"]).key][0] for o in decision.options if o.id != picked]
            played += data.get("action") == "play-land"
            if data.get("action") == "cast":
                casts.append(labels[pilot._card(data["object"]).key][0])
                if casts[-1] == "Commander" and result.commander_turn is None:
                    result.commander_turn = len(result.lands_played) + 1
        game.answer(decision.id, picked)
    result.ended, result.reason = ending(game)
    if bots and result.ended != "drawn":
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


def summarize(results, turns=None):
    """A figure for a turn is over the games that have that turn, and None if there are none. `turns` is how many were asked for.
    Without it, that is as many as the longest game has."""
    if turns is None:
        turns = max(len(r.lands_played) for r in results)
    having = [[r for r in results if len(r.lands_played) > t] for t in range(turns)]
    whole = having[-1]

    def mean(values):
        values = list(values)
        return sum(values) / len(values) if values else None

    def by_turn(count):
        return [mean(count(r, t) for r in games) for t, games in enumerate(having)]

    def spread(values):
        found = Counter(values)
        return {value: n / found.total() for value, n in sorted(found.items())}

    def average(name):
        return by_turn(lambda r, t: getattr(r, name)[t])

    def hand(name, games):
        hands = [Counter(getattr(r, name)) for r in games]
        return {label: (mean(h[label] for h in hands), mean(h[label] > 0 for h in hands))
                for label in sorted({label for h in hands for label in h})}

    def each_category(count):
        found = {label for r in results for turn in (*r.casts, *r.affordable) for label in turn}
        return {label: by_turn(lambda r, t: count(r, label, t)) for label in sorted(found)}

    spent, unused = average("mana_spent"), average("mana_unused")
    return {
        "games": len(results),
        "games_by_turn": [len(games) for games in having],
        "ended": dict(Counter((r.ended, r.reason) for r in results if r.ended).most_common()),
        "mana_spent": spent,
        "mana_unused": unused,
        "share_unused": [None if s is None else u / (s + u) if s + u else 0 for s, u in zip(spent, unused)],
        "could_respond": average("could_respond"),
        "cast": each_category(lambda r, label, t: r.casts[t].count(label)),
        "affordable_by": each_category(lambda r, label, t: any(label in turn for turn in r.affordable[:t + 1])),
        "lands_played": spread(r.lands_played[-1] for r in whole),
        "average_lands_played": average("lands_played"),
        "average_lands_in_play": average("lands_in_play"),
        "hit_every_drop": by_turn(lambda r, t: r.lands_played[t] >= t + 1),
        "first_hand_lands": spread(r.first_hand.count("Land") for r in results),
        "mulligans": spread(r.mulligans for r in results),
        "hands": {name: hand(f"{name}_hand", games) for name, games in (("first", results), ("kept", results), ("last", whole))},
        "last_hand_size": mean(len(r.last_hand) for r in whole),
        "still_in": by_turn(lambda r, t: r.out_on_turn is None or r.out_on_turn > t + 1 or r.ended == "won"),
        "commander_by": by_turn(lambda r, t: r.commander_turn is not None and r.commander_turn <= t + 1),
    }
