"""Combat: declaring attackers and blockers, and dealing damage (rules 506 to 511).

The engine lists every attack and block the basic rules allow, as `action` facts, and card rules cross off the ones a
keyword or effect forbids. state.attacks holds what was declared: attacker ID -> Attack.
Rules also post `obeys` facts, saying which options would meet a requirement such as goad, and `limit` facts, saying how
many creatures may block one attacker, or `group-limit` facts, saying how many may attack or block together. A player is then
offered only what can still end in a legal declaration.
"""
import itertools
from collections import Counter, defaultdict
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
            f"{game.name(a['attacked'])} #{a['attacked']}" if "attacked" in a else f"player {a['defender']}")))
    state.attacks = {a["object"]: Attack(a["defender"], a.get("attacked")) for a in declared}
    yield from game.carry_out([{"action": "tap", "object": a["object"]} for a in declared
                               if "vigilance" not in game.look(state.objects[a["object"]])["keywords"]], drawn=not declared)
    exerted = []  # an optional cost to attack (rule 508.1g)
    for a in declared:
        if a.get("may-exert") and (yield from game.ask(player, "exert", f"Exert {game.name(a['object'])}?", [
                ("Exert it", {"accept": True}), ("Don't", {"accept": False})]))["accept"]:
            exerted.append(a)
    yield from _pay(game, player, declared)
    for a in exerted:
        game.happened("exert", object=a["object"], card=a["card"], player=player)
    for a in declared:
        game.happened("attack", object=a["object"], card=a["card"], defender=a["defender"], by=player,
                      amount=len(declared), **({"attacked": a["attacked"]} if "attacked" in a
                                               else {"player": a["defender"]}))
    game._react()
    return bool(declared)


def _payments(game, player, declared):
    """The ways to pay for these attacks or blocks together. Attackers tap first, so most can't tap for mana (rules 508.1f to
    j). Blockers don't tap (rules 509.1d to f)."""
    tapped = {a["object"] for a in declared if a["action"] == "attack"
              and "vigilance" not in game.look(game.state.objects[a["object"]])["keywords"]}
    return announce.payments(game, {"action": "declare", "player": player, "object": None},
                             [symbol for a in declared for symbol in a.get("cost", [])], tapped=tapped)


def _pay(game, player, declared):
    if ways := any("cost" in a for a in declared) and _payments(game, player, declared):
        payment = ways[0]
        if len(ways) > 1:
            payment = yield from game.ask(player, "payment", "How will you pay?", [(announce._price(way), way) for way in ways])
        yield from game.pay(player, payment)


def join(game, obj, attack):
    """This creature enters attacking the same thing, though it never attacked (rule 508.4). It isn't blocked."""
    if "Creature" in obj.printed["types"] and not game.state.players[attack.defender].lost \
            and (attack.attacked is None or attack.attacked in game.state.objects):
        decided = game.state.step not in ("begin-combat", "declare-attackers")
        game.state.attacks[obj.id] = Attack(attack.defender, attack.attacked, False if decided else None)


def enter_attacking(game, obj):
    if attack := (yield from choose_attack(game, obj, obj.controller)):
        join(game, obj, attack)


def choose_attack(game, obj, player):
    """What this will attack as it enters, which this player chooses. Only the active player's creatures can, and only during
    combat (rule 508.4)."""
    state = game.state
    if player != state.active or state.step not in ("begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage",
                                                     "combat-damage", "end-combat"):
        return
    options = [(game.name(target["attacked"]) if "attacked" in target else f"Player {target['defender']}", target)
               for defender in state.turn_order()[1:] for target in _what_may_be_attacked(game, defender)]
    target = options[0][1] if len(options) == 1 else (yield from game.ask(player, "attack", f"What does {game.name(obj.id)} attack?", options))
    return Attack(target["defender"], target.get("attacked"))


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
    busy = set()  # who blocks already, for a limit on how many creatures can in the whole combat
    for player in state.turn_order()[1:]:
        attackers = [id for id, attack in state.attacks.items() if attack.defender == player and _attacking(game, id)]
        options = [{"action": "block", "player": player, "object": obj.id, "card": obj.key, "attacker": id}
                   for obj in state.permanents() if _can_fight(game, obj, player) for id in attackers]
        declared = yield from _declare(game, player, "block", options, lambda a: (
            f"{game.name(a['object'])} #{a['object']} blocks {game.name(a['attacker'])} #{a['attacker']}"),
            many={o["object"]: _how_many_it_blocks(game, o["object"]) for o in options}, used=len(busy))
        yield from _pay(game, player, declared)
        for a in declared:
            state.attacks[a["attacker"]].blocked = True
            state.attacks[a["attacker"]].blockers.append(a["object"])
            busy.add(a["object"])
            game.happened("block", object=a["object"], card=a["card"], attacker=a["attacker"], player=player)
    game._react()


def _how_many_it_blocks(game, id):
    """One attacker, and more for each effect that says so, which is given as a keyword such as blocks-more-1 (rule 509.1b)."""
    return 1 + sum(int(word.rpartition("-")[2]) for word in game.look(game.state.objects[id])["keywords"] if word.startswith("blocks-more-"))


def _can_fight(game, obj, player):
    seen = game.look(obj)
    return seen["controller"] == player and "Creature" in seen["types"] and not obj.tapped


def _declare(game, player, kind, options, label, many=None, used=0):
    """Asks for one creature at a time until they are done. A creature attacks or blocks only once, unless `many` says that it
    can block more. `used` creatures count toward the limits on a group already."""
    many = many or {}
    if not options:
        return []
    for n, option in enumerate(options):
        game.board.post("action", id=n, **option)
    game.nap()
    left = [dict(fact.fields) for fact in game.board.facts("action")]
    costs = defaultdict(list)
    for fact in game.board.facts("combat-cost"):
        costs[fact["option"]] += [str(symbol) for symbol in fact["cost"] if symbol != 0]
    may_exert = {fact["object"] for fact in game.board.facts("may-exert")}
    for option in left:
        option["may-exert"] = option["object"] in may_exert
        if many.get(option["object"], 1) > 1:
            option["blocks"] = many[option["object"]]
        if costs[option["id"]]:
            option["cost"] = costs[option["id"]]
    # Nobody has to pay to meet a requirement (rules 508.1d and 509.1c).
    obeys = [fact for fact in game.board.facts("obeys") if not costs[fact["option"]]]
    groups = [{"option": fact["option"], "group": fact["group"], "most": max(fact["most"] - used, 0)} for fact in game.board.facts("group-limit")]
    plan = Plan(left, obeys, game.board.facts("limit"), groups, many)
    for fact_kind in ("action", "obeys", "limit", "group-limit", "combat-cost", "may-exert"):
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
        return any(_payments(game, player, [*picks, *also.values(), *more]) for more in plan.completions(option, left))

    def shown(option):
        return label(option) + (f", paying {announce._cost_text(option['cost'])}" if "cost" in option else "")
    while left := [option for option in plan.allowed(left) if affordable(option)]:
        may_stop = [("Done", {"action": "done"})] if plan.may_stop() else []
        pick = yield from game.ask(player, kind, f"Declare {kind}ers.", [(shown(a), a) for a in left] + may_stop)
        if pick["action"] == "done":
            break
        plan.add(pick)
        declared.append(pick)
        left = plan.still(left, pick)
    return declared


class Plan:
    """Which attacks or blocks can still end in a legal declaration: one that breaks no limit, and meets as many
    requirements as any that breaks none (rules 508.1d and 509.1c).

    It searches every way the remaining creatures could be used. Creatures with equivalent choices are treated alike, and
    results are remembered, so a crowded board stays quick. What a creature can still do is how many more options it may take,
    the groups it is in already, and what each option would do.
    """

    def __init__(self, options, obeys, limits, groups=(), many=None):
        """`groups` are limits on how many creatures take one of several options, and `many` how many each creature may take."""
        many = many or {}
        self.limits = {}  # attacker, or name of a group -> the fewest and the most creatures that may block it, or be in it, if any do
        for limit in limits:
            least, most = self.limits.get(limit["attacker"], (1, float("inf")))
            self.limits[limit["attacker"]] = max(least, limit.get("least", 1)), min(most, limit.get("most", most))
        member = defaultdict(set)  # option ID -> the groups that it puts its creature in
        for group in groups:
            name = f"group {group['group']}"
            member[group["option"]].add(name)
            self.limits[name] = 1, min(group["most"], self.limits.get(name, (1, group["most"]))[1])
        met, able = defaultdict(set), defaultdict(set)
        creature_of = {o["id"]: o["object"] for o in options}
        for fact in obeys:
            if fact["option"] in creature_of:
                requirement = fact["requirement"], fact.get("object"), fact.get("source")
                met[fact["option"]].add(requirement)
                able[requirement].add(creature_of[fact["option"]])
        shared = [requirement for requirement, creatures in able.items() if len(creatures) > 1]
        own = defaultdict(list)  # creature -> the requirements that only it can meet
        for requirement, creatures in able.items():
            if len(creatures) == 1:
                own[next(iter(creatures))].append(requirement)
        for requirements in own.values():
            requirements.sort(key=str)
        # option ID -> the attacker, if it has a limit; which requirements of its creature's own and which shared ones it meets; its groups
        self.effects = {o["id"]: (
            o["attacker"] if o.get("attacker") in self.limits else 0,
            tuple(n for n, requirement in enumerate(own[o["object"]]) if requirement in met[o["id"]]),
            tuple(n for n, requirement in enumerate(shared) if requirement in met[o["id"]]),
            tuple(sorted(member[o["id"]]))) for o in options}
        self.wanted = {attacker for attacker, alone, together, _ in self.effects.values() if alone or together}
        self.many = many
        self.free = self._choices(options)  # creature -> what it can still do
        self.known = {}
        self.counts, self.done, self.score = (), frozenset(), 0
        self.met = defaultdict(set)  # creature -> which requirements of its own it has met
        self.simple = not self.limits and not able
        # A declaration that costs something may meet more requirements than nobody has to pay for.
        free = self._choices([o for o in options if "cost" not in o])
        self.goal = 0 if self.simple else self._best(tuple(sorted(free.values())), self.counts, self.done)

    def _choices(self, options):
        found = defaultdict(list)
        for o in options:
            found[o["object"]].append(self.effects[o["id"]])
        choices = {}
        for creature, effects in found.items():
            most = min(self.many.get(creature, 1), len(effects))
            choices[creature] = most, (), tuple(sorted(effects if most > 1 else set(effects)))
        return choices

    def still(self, options, pick):
        """The options that are left after this one."""
        return [o for o in options if o["object"] != pick["object"] or o["id"] != pick["id"] and pick["object"] in self.free]

    def allowed(self, options):
        if self.simple:
            return options
        results = {}
        for o in options:
            key = self.free[o["object"]], self._now(o)
            if key not in results:
                rest = [choices for creature, choices in self.free.items() if creature != o["object"]]
                results[key] = self._after(rest, self.counts, self.done, *key)
        return [o for o in options if self.score + results[self.free[o["object"]], self._now(o)] >= self.goal]

    def _now(self, option):
        """What this option would do, without the requirements that its creature has met already."""
        attacker, alone, together, names = self.effects[option["id"]]
        return attacker, tuple(n for n in alone if n not in self.met[option["object"]]), together, names

    def may_stop(self):
        return self.score >= self.goal and self._legal(self.counts)

    def completions(self, option, options):
        """The further options, if any, that would give every attacker blocked so far as many blockers as it needs, after this
        one. Each set of costs is given once."""
        counts = dict(self._count(self.counts, self.effects[option["id"]], self.free[option["object"]][1]) or ())
        short = [(attacker, self.limits[attacker][0] - n) for attacker, n in counts.items() if n < self.limits[attacker][0]]
        others = [o for o in options if o["id"] != option["id"]]
        groups, seen = [itertools.combinations([o for o in others if o.get("attacker") == attacker], n) for attacker, n in short], set()
        for picks in itertools.product(*groups):
            more = [o for group in picks for o in group]
            costs = tuple(sorted(tuple(o.get("cost", ())) for o in more))
            uses = Counter(o["object"] for o in [option, *more])
            if costs not in seen and len({o["id"] for o in more}) == len(more) and all(n <= self.free[creature][0] for creature, n in uses.items()):
                seen.add(costs)
                yield more

    def add(self, option):
        effect, choices = self._now(option), self.free.pop(option["object"])
        self.met[option["object"]] |= set(effect[1])
        self.score += len(effect[1]) + len(set(effect[2]) - self.done)
        self.counts, self.done = self._count(self.counts, effect, choices[1]), self.done | set(effect[2])
        self.free.update({option["object"]: rest for rest in self._rest(choices, effect)})

    @staticmethod
    def _rest(choices, effect, onward=False):
        """What a creature can still do after this, in a list that is empty if that is nothing. With `onward`, only what comes later
        in the order of its options, so that each set of them is tried once."""
        most, groups, effects = choices
        at = effects.index(effect)
        others = effects[at + 1:] if onward else effects[:at] + effects[at + 1:]
        if most == 1 or not others:
            return []
        # A requirement that it has met is not met again.
        others = tuple(sorted((attacker, tuple(n for n in alone if n not in effect[1]), together, names) for attacker, alone, together, names in others))
        return [(min(most - 1, len(others)), tuple(sorted({*groups, *effect[3]})), others)]

    def _legal(self, counts):
        return all(n >= self.limits[attacker][0] for attacker, n in counts)

    def _count(self, counts, effect, inside):
        """Adds a creature, or returns None if a limit doesn't allow another. Stops counting when it no longer matters. A creature
        that did something already is `inside` some groups, and isn't counted there again."""
        attacker, groups = effect[0], effect[3]
        if not attacker and not groups:
            return counts
        now = dict(counts)
        for name in (*([attacker] if attacker else []), *(name for name in groups if name not in inside)):
            least, most = self.limits[name]
            n = now.get(name, 0) + 1
            if n > most:
                return None
            now[name] = n if most < float("inf") else min(n, least)
        return tuple(sorted(now.items(), key=str))

    def _after(self, left, counts, done, choices, effect, onward=False):
        """The most requirements still to be met if a creature with these choices does this."""
        _, alone, together, _ = effect
        counts = self._count(counts, effect, choices[1])
        if counts is None:
            return float("-inf")
        rest, left = self._rest(choices, effect, onward), left if onward else sorted(left)
        return len(alone) + len(set(together) - done) + self._best((*rest, *left), counts, done | set(together))

    def _best(self, left, counts, done):
        """The most further requirements these creatures can meet, or minus infinity if a limit must be broken."""
        if not left:
            return 0 if self._legal(counts) else float("-inf")
        key = left, counts, done
        if key not in self.known:
            now, best, could = dict(counts), float("-inf"), self._at_most(left, counts, done)
            for effect in [*dict.fromkeys(left[0][2]), None]:
                if effect is None:
                    best = max(best, self._best(left[1:], counts, done))
                elif effect[1] or set(effect[2]) - done or self._helps(effect[0], now.get(effect[0], 0)):
                    best = max(best, self._after(left[1:], counts, done, left[0], effect, onward=True))
                if best == could:
                    break  # nothing can be better
            self.known[key] = best
        return self.known[key]

    def _at_most(self, left, counts, done):
        """How many further requirements could be met if only the limits on groups mattered, which is quick to work out."""
        now, together, alone = dict(counts), set(), defaultdict(list)  # alone: a group its creatures would have to join -> what each could meet
        for _, inside, effects in left:
            together.update(n for effect in effects for n in effect[2])
            must_join = set(effects[0][3]).intersection(*(effect[3] for effect in effects)) - set(inside)
            alone[min(must_join, default=None)].append(len({n for effect in effects for n in effect[1]}))
        return len(together - done) + sum(
            sum(sorted(each, reverse=True)[:self.limits[name][1] - now.get(name, 0)] if name else each) for name, each in alone.items())

    def _helps(self, attacker, now):
        """Whether one more blocker here, meeting no requirement itself, could make the others' blocks legal."""
        return bool(attacker) and now < self.limits[attacker][0] and (now > 0 or attacker in self.wanted)


# --- Who is still in combat ---

def _attacking(game, id):
    """A creature leaves combat if it leaves the battlefield, changes controller, stops being one or regenerates (rule 506.4)."""
    return _still_fighting(game, id, game.state.active)


def _still_fighting(game, id, player):
    obj = game.state.objects.get(id)
    if obj is None or obj.zone != "battlefield" or id in game.state.out_of_combat:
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
            seen = found.setdefault(blocker, {"blocking": 0, "blocks": []})
            if attacks:
                seen["blocking"] = seen["blocking"] or id
                seen["blocks"] = [*seen["blocks"], id]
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
    for blocker, seen in fighters(game).items():
        if seen.get("blocks") and blocker in striking and (power := game.look(state.objects[blocker])["power"]) > 0:
            shares = yield from _divide(game, blocker, seen["blocks"], power, dealt)  # rule 510.1d
            lines += [{"action": "damage", "source": blocker, "combat": True, **share} for share in shares if share["amount"]]
    yield from game.carry_out(lines)


def _keywords(game, id):
    return set(game.look(game.state.objects[id])["keywords"])


def _assign(game, id, attack, blockers, power, dealt):
    """How an attacker's damage is shared out. With trample, what is left after lethal damage hits what it attacks."""
    trample = "trample" in _keywords(game, id)
    defender = _what_is_hit(game, attack)
    if not blockers:
        return [{**d, "amount": power} for d in defender if trample or not attack.blocked]
    shares = yield from _divide(game, id, blockers, power, dealt, defender if trample else [])
    return [share for share in shares if share["amount"]]


def _divide(game, id, others, power, dealt, beyond=()):
    """A creature's controller divides its damage among those that block it or that it blocks. What is left after lethal damage
    to all of them may go `beyond`."""
    player, defender = game.look(game.state.objects[id])["controller"], list(beyond)
    left, all_lethal, shares = power, True, []
    for n, blocker in enumerate(others):
        lethal = _lethal(game, id, blocker, dealt.get(blocker, 0))
        last = n == len(others) - 1
        if not last:
            amounts = range(left + 1)
        elif all_lethal and defender and left >= lethal:
            amounts = range(lethal, left + 1)
        else:
            amounts = [left]
        amount = amounts[0]
        if len(amounts) > 1:
            name = f"{game.name(blocker)} #{blocker}"
            pick = yield from game.ask(player, "assign", f"Damage from {game.name(id)} ({left} left)",
                                       [(f"{a} to {name}", {"object": blocker, "amount": a, "lethal": a >= lethal})
                                        for a in amounts])
            amount = pick["amount"]
        all_lethal = all_lethal and amount >= lethal
        left -= amount
        dealt[blocker] = dealt.get(blocker, 0) + amount
        shares.append({"object": blocker, "amount": amount})
    return shares + [{**d, "amount": left} for d in defender]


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
