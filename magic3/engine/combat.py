"""Combat: declaring attackers and blockers, and dealing damage (rules 506 to 511).

The engine lists every attack and block the basic rules allow, as `action` facts, and card rules cross off the ones a
keyword or effect forbids. state.attacks holds what was declared: attacker ID -> Attack.
Rules also post `obeys` facts, saying which options would meet a requirement such as goad, and `limit` facts, saying how
many creatures may block one attacker. A player is then offered only what can still end in a legal declaration.
Not built yet: limits on a whole group of attackers, costs to block, and blocking several attackers at once.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from . import announce


@dataclass
class Attack:
    defender: int  # the player attacked, or who controls the planeswalker or protects the battle attacked
    attacked: int | None = None  # that planeswalker or battle
    blocked: bool | None = None  # None until blockers are declared. Stays true if every blocker leaves (rule 509.1h)
    blockers: list = field(default_factory=list)


def declare_attackers(game):
    state, player = game.state, game.state.active
    targets = [target for defender in state.turn_order()[1:] for target in _what_may_be_attacked(game, defender)]
    options = [{"action": "attack", "player": player, "object": obj.id, "card": obj.key, **target}
               for obj in state.permanents() if _can_fight(game, obj, player)
               and (obj.ready or "haste" in game.look(obj)["keywords"]) for target in targets]
    declared = yield from _declare(game, player, "attack", options, lambda a: (
        f"{game.name(a['object'])} #{a['object']} attacks " + (
            f"{game.name(a['attacked'])} #{a['attacked']}" if "attacked" in a else f"player {a['defender']}")
        + (", paying " + "".join(f"{{{s}}}" for s in a["cost"]) if "cost" in a else "")))
    state.attacks = {a["object"]: Attack(a["defender"], a.get("attacked")) for a in declared}
    yield from game.carry_out([{"action": "tap", "object": a["object"]} for a in declared
                               if "vigilance" not in game.look(state.objects[a["object"]])["keywords"]])
    if ways := any("cost" in a for a in declared) and _attack_payments(game, player, declared):
        payment = ways[0]
        if len(ways) > 1:
            payment = yield from game.ask(player, "payment", "How will you pay?", [(announce._price(way), way) for way in ways])
        yield from game.pay(player, payment)
    for a in declared:
        game.happened("attack", object=a["object"], card=a["card"], defender=a["defender"], by=player,
                      amount=len(declared), **({"attacked": a["attacked"]} if "attacked" in a
                                               else {"player": a["defender"]}))
    game._react()
    return bool(declared)


def _attack_payments(game, player, attacks):
    """The ways to pay for these attacks together. Attackers tap first, so most can't tap for mana (rules 508.1f to j)."""
    tapped = {a["object"] for a in attacks if "vigilance" not in game.look(game.state.objects[a["object"]])["keywords"]}
    return announce.payments(game, {"action": "attack", "player": player, "object": None},
                             [symbol for a in attacks for symbol in a.get("cost", [])], tapped=tapped)


def join(game, obj, attack):
    """This creature enters attacking the same thing, though it never attacked (rule 508.4). It isn't blocked."""
    if "Creature" in obj.printed["types"] and not game.state.players[attack.defender].lost \
            and (attack.attacked is None or attack.attacked in game.state.objects):
        decided = game.state.step not in ("begin-combat", "declare-attackers")
        game.state.attacks[obj.id] = Attack(attack.defender, attack.attacked, False if decided else None)


def enter_attacking(game, obj):
    """Its controller chooses what it attacks. Only the active player's creatures can, and only during combat (rule 508.4)."""
    state, player = game.state, obj.controller
    if player != state.active or state.step not in ("begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage",
                                                     "combat-damage", "end-combat"):
        return
    options = [(game.name(target["attacked"]) if "attacked" in target else f"Player {target['defender']}", target)
               for defender in state.turn_order()[1:] for target in _what_may_be_attacked(game, defender)]
    target = options[0][1] if len(options) == 1 else (yield from game.ask(player, "attack", f"What does {game.name(obj.id)} attack?", options))
    join(game, obj, Attack(target["defender"], target.get("attacked")))


def _what_may_be_attacked(game, defender):
    """A player, their planeswalkers, and the battles they protect (rule 508.1b)."""
    yield {"defender": defender}
    for obj in game.state.permanents():
        if _is_defended_by(game, obj, defender):
            yield {"defender": defender, "attacked": obj.id}


def _is_defended_by(game, obj, player):
    seen = game.look(obj)
    return ("Planeswalker" in seen["types"] and seen["controller"] == player
            or "Battle" in seen["types"] and obj.protector == player)


def declare_blockers(game):
    """Each player under attack declares in turn, and may block only what attacks them (rule 802.4)."""
    state = game.state
    for attack in state.attacks.values():
        attack.blocked = False
    for player in state.turn_order()[1:]:
        attackers = [id for id, attack in state.attacks.items() if attack.defender == player and _attacking(game, id)]
        options = [{"action": "block", "player": player, "object": obj.id, "card": obj.key, "attacker": id}
                   for obj in state.permanents() if _can_fight(game, obj, player) for id in attackers]
        declared = yield from _declare(game, player, "block", options, lambda a: (
            f"{game.name(a['object'])} #{a['object']} blocks {game.name(a['attacker'])} #{a['attacker']}"))
        for a in declared:
            state.attacks[a["attacker"]].blocked = True
            state.attacks[a["attacker"]].blockers.append(a["object"])
            game.happened("block", object=a["object"], card=a["card"], attacker=a["attacker"], player=player)
    game._react()


def _can_fight(game, obj, player):
    seen = game.look(obj)
    return seen["controller"] == player and "Creature" in seen["types"] and not obj.tapped


def _declare(game, player, kind, options, label):
    """Asks for one creature at a time until they are done. A creature attacks or blocks only once."""
    if not options:
        return []
    for n, option in enumerate(options):
        game.board.post("action", id=n, **option)
    game.nap()
    left = [dict(fact.fields) for fact in game.board.facts("action")]
    costs = defaultdict(list)
    for fact in game.board.facts("attack-cost"):
        costs[fact["option"]] += [str(symbol) for symbol in fact["cost"]]
    for option in left:
        if costs[option["id"]]:
            option["cost"] = costs[option["id"]]
    # Nobody has to pay to meet a requirement (rule 508.1d).
    obeys = [fact for fact in game.board.facts("obeys") if not costs[fact["option"]]]
    plan = Plan(left, obeys, game.board.facts("limit"))
    for fact_kind in ("action", "obeys", "limit", "attack-cost"):
        game.board.clear(fact_kind)
    if any(costs.values()):
        game.find_actions(player)  # which leaves in game.sources what can make mana
    must = [option for option in left if any(fact["option"] == option["id"] for fact in obeys)]
    declared = []

    def affordable(option):
        picks = [*declared, option]
        if not any("cost" in a for a in picks):
            return True
        also = {a["object"]: a for a in must if "cost" not in a and a["object"] not in {p["object"] for p in picks}}
        return bool(_attack_payments(game, player, [*picks, *also.values()]))
    while left := [option for option in plan.allowed(left) if affordable(option)]:
        may_stop = [("Done", {"action": "done"})] if plan.may_stop() else []
        pick = yield from game.ask(player, kind, f"Declare {kind}ers.", [(label(a), a) for a in left] + may_stop)
        if pick["action"] == "done":
            break
        plan.add(pick)
        declared.append(pick)
        left = [a for a in left if a["object"] != pick["object"]]
    return declared


class Plan:
    """Which attacks or blocks can still end in a legal declaration: one that breaks no limit, and meets as many
    requirements as any that breaks none (rules 508.1d and 509.1c).

    It searches every way the remaining creatures could be used. Creatures with equivalent choices are treated alike, and
    results are remembered, so a crowded board stays quick.
    """

    def __init__(self, options, obeys, limits):
        self.limits = {}  # attacker -> the fewest and the most creatures that may block it, if any do
        for limit in limits:
            least, most = self.limits.get(limit["attacker"], (1, float("inf")))
            self.limits[limit["attacker"]] = max(least, limit.get("least", 1)), min(most, limit.get("most", most))
        met, able = defaultdict(set), defaultdict(set)
        creature_of = {o["id"]: o["object"] for o in options}
        for fact in obeys:
            if fact["option"] in creature_of:
                requirement = fact["requirement"], fact.get("object"), fact.get("source")
                met[fact["option"]].add(requirement)
                able[requirement].add(creature_of[fact["option"]])
        shared = [requirement for requirement, creatures in able.items() if len(creatures) > 1]
        # option ID -> the attacker, if it has a limit; requirements only this creature can meet; and shared ones it meets
        self.effects = {o["id"]: (
            o["attacker"] if o.get("attacker") in self.limits else 0,
            sum(requirement not in shared for requirement in met[o["id"]]),
            tuple(n for n, requirement in enumerate(shared) if requirement in met[o["id"]])) for o in options}
        self.wanted = {attacker for attacker, alone, together in self.effects.values() if alone or together}
        self.choices = defaultdict(set)  # creature -> what its options would do
        for o in options:
            self.choices[o["object"]].add(self.effects[o["id"]])
        self.free = {creature: tuple(sorted(effects)) for creature, effects in self.choices.items()}
        self.known = {}
        self.counts, self.done, self.score = (), frozenset(), 0
        self.simple = not self.limits and not able
        self.goal = 0 if self.simple else self._best(self._left(), self.counts, self.done)

    def allowed(self, options):
        if self.simple:
            return options
        results = {}
        for o in options:
            key = self.free[o["object"]], self.effects[o["id"]]
            if key not in results:
                results[key] = self._after(self._left(without=o["object"]), self.counts, self.done, key[1])
        return [o for o in options if self.score + results[self.free[o["object"]], self.effects[o["id"]]] == self.goal]

    def may_stop(self):
        return self.score == self.goal and self._legal(self.counts)

    def add(self, option):
        attacker, alone, together = self.effects[option["id"]]
        self.score += alone + len(set(together) - self.done)
        self.counts, self.done = self._count(self.counts, attacker), self.done | set(together)
        del self.free[option["object"]]

    def _left(self, without=None):
        return tuple(sorted(effects for creature, effects in self.free.items() if creature != without))

    def _legal(self, counts):
        return all(n >= self.limits[attacker][0] for attacker, n in counts)

    def _count(self, counts, attacker):
        """Adds a blocker, or returns None if the attacker can't have another. Stops counting when it no longer matters."""
        if not attacker:
            return counts
        least, most = self.limits[attacker]
        now = dict(counts)
        n = now.get(attacker, 0) + 1
        if n > most:
            return None
        now[attacker] = n if most < float("inf") else min(n, least)
        return tuple(sorted(now.items()))

    def _after(self, left, counts, done, effect):
        """The most requirements still to be met if a creature does this."""
        attacker, alone, together = effect
        counts = self._count(counts, attacker)
        if counts is None:
            return float("-inf")
        return alone + len(set(together) - done) + self._best(left, counts, done | set(together))

    def _best(self, left, counts, done):
        """The most further requirements these creatures can meet, or minus infinity if a limit must be broken."""
        if not left:
            return 0 if self._legal(counts) else float("-inf")
        key = left, counts, done
        if key not in self.known:
            now = dict(counts)
            self.known[key] = max([self._best(left[1:], counts, done)] + [
                self._after(left[1:], counts, done, effect) for effect in left[0]
                if effect[1] or set(effect[2]) - done or self._helps(effect[0], now.get(effect[0], 0))])
        return self.known[key]

    def _helps(self, attacker, now):
        """Whether one more blocker here, meeting no requirement itself, could make the others' blocks legal."""
        return bool(attacker) and now < self.limits[attacker][0] and (now > 0 or attacker in self.wanted)


# --- Who is still in combat ---

def _attacking(game, id):
    """A creature leaves combat if it leaves the battlefield, changes controller or stops being one (rule 506.4)."""
    return _still_fighting(game, id, game.state.active)


def _still_fighting(game, id, player):
    obj = game.state.objects.get(id)
    if obj is None or obj.zone != "battlefield":
        return False
    seen = game.look(obj)
    return seen["controller"] == player and "Creature" in seen["types"]


def _blockers(game, attack):
    return [id for id in attack.blockers if _still_fighting(game, id, attack.defender)]


def fighters(game):
    """Every creature still in combat, as ID -> what card rules see: whom it attacks, or which attacker it blocks."""
    found = {}
    for id, attack in game.state.attacks.items():
        attacks = _attacking(game, id)
        if attacks:
            found[id] = {"attacking": attack.defender, "attacked": attack.attacked, "blocked": attack.blocked}
        for blocker in _blockers(game, attack):
            found[blocker] = {"blocking": id if attacks else 0}
    return found


# --- Damage ---

def any_strike_first(game):
    return any({"first-strike", "double-strike"} & _keywords(game, id) for id in fighters(game))


def deal_damage(game, first):
    """All damage in a step is chosen, then dealt at once (rule 510). `first` is the step for first strikers."""
    state = game.state
    fast = {id for id in fighters(game) if {"first-strike", "double-strike"} & _keywords(game, id)}
    if first:
        striking = state.struck_first = fast
    else:
        striking = {id for id in fighters(game)
                    if id not in state.struck_first or "double-strike" in _keywords(game, id)}
    lines, dealt = [], {}  # dealt: blocker ID -> damage already given to it by other attackers in this step
    for id, attack in state.attacks.items():
        if not _attacking(game, id):
            continue
        blockers = _blockers(game, attack)
        if id in striking and (power := game.look(state.objects[id])["power"]) > 0:
            shares = yield from _assign(game, id, attack, blockers, power, dealt)
            lines += [{"action": "damage", "source": id, "combat": True, **share} for share in shares]
        for blocker in blockers:
            if blocker in striking and (power := game.look(state.objects[blocker])["power"]) > 0:
                lines.append({"action": "damage", "source": blocker, "object": id, "amount": power, "combat": True})
    yield from game.carry_out(lines)


def _keywords(game, id):
    return set(game.look(game.state.objects[id])["keywords"])


def _assign(game, id, attack, blockers, power, dealt):
    """How an attacker's damage is shared out. With trample, what is left after lethal damage hits what it attacks."""
    trample = "trample" in _keywords(game, id)
    defender = _what_is_hit(game, attack)
    if not blockers:
        return [{**d, "amount": power} for d in defender if trample or not attack.blocked]
    left, all_lethal, shares = power, True, []
    for n, blocker in enumerate(blockers):
        lethal = _lethal(game, id, blocker, dealt.get(blocker, 0))
        last = n == len(blockers) - 1
        if not last:
            amounts = range(left + 1)
        elif trample and all_lethal and defender and left >= lethal:
            amounts = range(lethal, left + 1)
        else:
            amounts = [left]
        amount = amounts[0]
        if len(amounts) > 1:
            name = f"{game.name(blocker)} #{blocker}"
            pick = yield from game.ask(game.state.active, "assign", f"Damage from {game.name(id)} ({left} left)",
                                       [(f"{a} to {name}", {"object": blocker, "amount": a, "lethal": a >= lethal})
                                        for a in amounts])
            amount = pick["amount"]
        all_lethal = all_lethal and amount >= lethal
        left -= amount
        dealt[blocker] = dealt.get(blocker, 0) + amount
        shares.append({"object": blocker, "amount": amount})
    shares += [{**d, "amount": left} for d in defender]
    return [share for share in shares if share["amount"]]


def _what_is_hit(game, attack):
    """The player, planeswalker or battle under attack, or nothing if it has gone (rule 506.4c)."""
    if attack.attacked is None:
        return [] if game.state.players[attack.defender].lost else [{"player": attack.defender}]
    obj = game.state.objects.get(attack.attacked)
    return [{"object": obj.id}] if obj and _is_defended_by(game, obj, attack.defender) else []


def _lethal(game, attacker, blocker, already):
    """Counts damage already marked and damage others are dealing in this step (rule 702.19b)."""
    obj = game.state.objects[blocker]
    needed = max(game.look(obj)["toughness"] - obj.damage - already, 0)
    return min(needed, 1) if "deathtouch" in _keywords(game, attacker) else needed
