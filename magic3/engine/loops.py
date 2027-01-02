"""Notices a loop of mandatory actions, which makes the game a draw (rules 104.4b and 733.4).

Once many things in a row have resolved and nobody has done anything they could have left undone, each position is compared
with those before it. If one comes up for the third time, nobody can stop the loop or wants to.

A loop in which something keeps growing, such as a creature or the number of tokens, isn't noticed, except for life and
damage. Nor is one within a single effect, or of state-based actions alone.

One that goes on through combat after combat is stopped by a limit on the combats in a turn, which the turn itself checks.
"""
from dataclasses import fields

MOST_COMBATS = 10  # in one turn. The game is a draw if another would begin. This is a house rule, and not a rule of Magic
PATIENCE = 30  # how many things resolve before positions are compared, as that takes time
TIMES = 3  # how often a position comes up before the game is a draw
PLENTY = 200  # more life or damage than this makes no difference to any card
SEVERAL = 10  # nor does something that has happened more times than this in one turn
IDS = {"object", "source", "about", "by", "with", "host", "prepared", "paid-with", "objects", "affects", "attached-to", "attacked", "card",
       "data", "each"}  # fields that hold object IDs
NOT_COMPARED = {"id", "timestamp", "event", "since"}  # these are new each time round


class LoopWatch:
    def __init__(self):
        self.acted()

    def acted(self):
        """Someone did something optional, so what follows may be different."""
        self.resolved, self.seen = 0, {}

    def is_draw(self, game):
        """Called whenever something is about to resolve."""
        self.resolved += 1
        if self.resolved <= PATIENCE:
            return False
        now, life = hash(position(game)), [p.life for p in game.state.players]
        times, before = self.seen.get(now, (0, life))
        if any(a < b for a, b in zip(life, before)):
            times = 0  # someone with a lot of life is losing it
        self.seen[now] = times + 1, life
        return times + 1 >= TIMES


def optional(kind, options, picked):
    """Whether this answer was something that a player could have left undone, or done differently."""
    if len(options) == 1 or kind == "order-triggers" or picked is None:
        return False
    return not (picked.get("action") == "pass" or picked.get("done") or picked.get("accept") is False or picked.get("move") is False)


def position(game):
    """Everything that decides what happens next, with objects known by their place and not by their ID."""
    state = game.state
    zones = sorted((key, ids) for key, ids in ((repr(key), ids) for key, ids in state.zones.items()) if ids)
    place = {id: ("object", n) for n, id in enumerate(id for _, ids in zones for id in ids)}

    def known(id):
        if id in place:
            return place[id]
        return ("gone", state.gone[id].key if state.gone[id].card else None) if id in state.gone else id

    def plain(value, ids=False):
        if isinstance(value, dict):
            return tuple(sorted(((str(k), plain(v, k in IDS)) for k, v in value.items() if k not in NOT_COMPARED and v), key=repr))
        if isinstance(value, (list, tuple, set)):
            return tuple(plain(v, ids) for v in value)
        return known(value) if ids and type(value) is int and value >= len(state.players) else value

    def describe(obj):
        details = {f.name: getattr(obj, f.name) for f in fields(obj)}
        card = details.pop("card")
        details["damage"] = min(obj.damage, PLENTY)
        return (card and (obj.key, card.owner, card.token, card.commander)), plain(details)

    def facts(kind):
        """Those about something that has gone don't matter any more."""
        found = [fact.fields for fact in game.board.facts(kind)]
        return sorted((plain(f) for f in found if not any(id in state.gone for id in _about(f, len(state.players)))), key=repr)

    players = [{**vars(p), "life": min(p.life, PLENTY), "draws": min(p.draws, SEVERAL), "mana_spent": 0, "mana_lost": 0} for p in state.players]
    resolved = [((known(source), ability), min(many, SEVERAL)) for (source, ability), many in state.resolved.items() if source not in state.gone]
    return repr((state.turn, state.active, state.step, state.steps, state.time, state.extra_turns, plain(state.skips), game.random.getstate(),
                 [(key, [describe(state.objects[id]) for id in ids]) for key, ids in zones], [plain(p) for p in players],
                 sorted(resolved, key=repr), plain(state.pending), [(known(id), repr(attack)) for id, attack in state.attacks.items()],
                 [facts(kind) for kind in ("effect", "note", "permit", "prevention")]))


def _about(fact, players):
    values = [fact.get("source"), *(fact.get("affects") or []), *(fact.get("data") or [])]
    return [v for v in values if type(v) is int and v >= players]
