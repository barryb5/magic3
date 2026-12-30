"""The choices made as a spell is cast or an ability is put on the stack: modes, X, how to pay, and targets
(rules 601.2, 602.2 and 603.3).

Card files state how many targets and modes there are, with needs-target, modes and mode facts. Card rules decide
what is legal: the engine posts a `picking` fact, and rules answer with one `may-pick` fact for each legal choice.
"""
import itertools
from collections import defaultdict
from dataclasses import dataclass, field

from .mana import plan_payment
from .state import face_keywords

AURA_TARGET = {"slot": 1, "min": 1, "max": 1}
PICKING_FIELDS = ("ability", "card", "controller", "source", "about", "event", "x", "mode", "targeted")


# --- What may be picked ---

def candidates(game, requests):
    """For each request, the legal choices by slot: {1: [{"object": 7}, {"player": 0}]}."""
    board = game.board
    posted = []
    for n, request in enumerate(requests):
        source = game.state.objects.get(request.get("source"))
        colors = [] if source is None or not source.card else (
            game.look(source) if source.zone == "battlefield" else source.printed)["colors"]
        posted.append(board.post("picking", id=n, colors=list(colors),
                                 **{k: request[k] for k in PICKING_FIELDS if request.get(k) is not None}))
    game.nap()
    found = [defaultdict(list) for _ in requests]
    for pick in board.facts("may-pick"):
        choice = {k: pick[k] for k in ("object", "player") if k in pick}
        if choice != {"object": requests[pick["for"]].get("itself")}:  # a spell can't target itself (rule 115.5)
            found[pick["for"]][pick.get("slot", 1)].append(choice)
    for slots in found:
        for choices in slots.values():
            choices.sort(key=lambda c: (c.get("player", -1), c.get("object", -1)))
    board.clear("may-pick")
    for fact in posted:
        board.erase(fact)
    return found


def _slots(game, about, mode):
    """The groups of targets this needs. One stated "each opponent" becomes a group for each of them."""
    needs = game.rules.stated("needs-target", about.get("card"), about["ability"])
    if about["ability"] == "spell" and game.rules.stated("enchant", about.get("card")):
        needs = [*needs, AURA_TARGET]  # rule 303.4a
    for need in needs:
        if need.get("mode") == mode and ("without" not in need or need["without"] != about.get("paid")):
            if need.get("each-opponent"):
                for player in game.state.turn_order(about["controller"])[1:]:
                    yield {**need, "opponent": player}
            else:
                yield need


def _options(game, slot, found):
    return [c for c in found[slot["slot"]]
            if "opponent" not in slot or game.look(game.state.objects[c["object"]])["controller"] == slot["opponent"]]


def _number(value, x):
    return x if value == "X" else value


def _request(about, mode, x=0):
    return {**about, "mode": mode, "x": x, "targeted": True}


# --- What may be offered ---

def possible(game, actions):
    """Keeps the actions a player could finish: legal targets exist and the cost can be paid."""
    kept = []
    objects = _object_costs(game, actions)
    for action, plays, costs in zip(actions, _plays(game, actions, [_about(a) for a in actions]), objects):
        action["plays"] = [play for play in plays if ways_to_pay(game, action, play["cost"], costs)]
        if action["plays"]:
            kept.append(action)
    return kept


def _plays(game, actions, abouts):
    """For each action, the ways to choose its modes that have legal targets. An action without modes has one way."""
    requests, wanted = [], []
    for n, about in enumerate(abouts):
        limits = next(iter(game.rules.stated("modes", about.get("card"), about["ability"])), None)
        modes = {m["number"]: m for m in game.rules.stated("mode", about.get("card"), about["ability"])}
        wanted.append((limits, modes))
        for mode in modes or [None]:
            if any(_number(slot["min"], 0) for slot in _slots(game, about, mode)):
                requests.append((n, mode))
    found = dict(zip(requests, candidates(game, [_request(abouts[n], mode) for n, mode in requests]))) \
        if requests else {}
    for n, (action, about, (limits, modes)) in enumerate(zip(actions, abouts, wanted)):
        feasible = [mode for mode in modes or [None] if (n, mode) not in found or all(
            len(_options(game, slot, found[n, mode])) >= _number(slot["min"], 0) for slot in _slots(game, about, mode))]
        cost = action.get("cost", [])
        if limits:
            least, most = action.get("least", limits["min"]), action.get("most", limits["max"])
            picks = [c for size in range(least, most + 1) for c in itertools.combinations(feasible, size)]
            yield [{"modes": list(c), "cost": cost + limits.get("extra-cost", []) * (len(c) - 1)
                    + [s for m in c for s in modes[m].get("cost", [])],
                    "text": " + ".join(modes[m]["text"] for m in c)} for c in picks]
        else:
            yield [{"modes": [], "cost": cost}] if feasible else []


def _about(action):
    """How card rules know the spell or ability an action would put on the stack."""
    about = {"ability": action.get("ability", "spell"), "controller": action["player"], "source": action["object"],
             "paid": action.get("paid")}
    if action["action"] == "cast":
        about.update(card=action["card"], itself=action["object"])
    return about


def payments(game, action, cost, x=0, tapped=()):
    """The ways to pay: with mana, and with life for Phyrexian mana or a symbol such as life-2."""
    # A permanent that taps as part of the cost can't also tap to pay it.
    sources = {id: usable for id, abilities in game.sources.items()
               if id not in tapped and not (action.get("tap") and id == action["object"])
               and (usable := [a for a in abilities if _may_spend(game, a, action)])}
    for id, ability in _helpers(game, action):
        if id not in tapped:
            sources[id] = [*sources.get(id, []), ability]
    player = game.state.players[action["player"]]
    ways = []
    for choice in itertools.product(*[[(s[:-2], 0), (None, 2)] if s.endswith("/P") else [(None, int(s[5:]))] if s.startswith("life-")
                                      else [(str(x) if s == "X" else s, 0)]
                                      for s in cost]):
        life = sum(way[1] for way in choice)
        mana = [way[0] for way in choice if way[0]]
        if game.can_pay_life(player.id, life) and (plan := _plan(game, mana, player.pool, sources)) is not None:
            ways.append({**plan, "life": life, "mana": mana})
    return ways


def _may_spend(game, ability, action):
    """Mana may be only for some spells, such as (only any Elf Goblin) or (only all Creature Legendary), or in the same way for
    abilities of some permanents, as only-ability."""
    if "only" not in ability and "only-ability" not in ability:
        return True
    obj = _paid_for(game, action)
    if obj is None or obj.card is None or action["action"] not in ("cast", "activate"):
        return False
    how, *wanted = ability.get("only" if action["action"] == "cast" else "only-ability") or ["any"]
    face = obj.card.data["faces"][action["face"]] if action["action"] == "cast" else game.look(obj) if obj.zone == "battlefield" else obj.printed
    has = {*face["types"], *face["subtypes"], *face["supertypes"]}
    return bool(wanted) and (any if how == "any" else all)(kind in has for kind in wanted)


def _paid_for(game, action):
    """What this action's cost is for. A spell is already on the stack by the time it is paid for."""
    state, id = game.state, action.get("object")
    return state.objects.get(id) or state.objects.get(state.became.get(id))


def _helpers(game, action):
    """What can pay for part of a spell without making mana: creatures for convoke, artifacts for improvise, and cards in the
    graveyard for delve (rules 702.51, 702.126 and 702.66)."""
    obj = _paid_for(game, action)
    if action.get("waterbend"):
        for other in game.state.permanents():
            seen = game.look(other)
            if not other.tapped and seen["controller"] == action["player"] and {"Artifact", "Creature"} & set(seen["types"]) \
                    and not (action.get("tap") and other.id == action["object"]):
                yield other.id, {"action": "waterbend", "object": other.id, "adds": [["waterbend"]]}
    if action["action"] != "cast" or obj is None:
        return
    keywords = {k.lower() for k in face_keywords(obj.card.data, action["face"])}
    if keywords & {"convoke", "improvise"}:
        for other in game.state.permanents():
            seen = game.look(other)
            if other.tapped or seen["controller"] != action["player"]:
                continue
            colors = [[c] for c in seen["colors"]] if "convoke" in keywords and "Creature" in seen["types"] else []
            if "convoke" in keywords and "Creature" in seen["types"] or "improvise" in keywords and "Artifact" in seen["types"]:
                yield other.id, {"action": "waterbend", "object": other.id, "adds": [["waterbend"], *colors]}
    if "delve" in keywords:
        for id in game.state.zone("graveyard", action["player"]):
            if id != action["object"]:
                yield id, {"action": "delve", "object": id, "adds": [["waterbend"]]}


def _plan(game, mana, pool, sources):
    """Many cards in a hand cost the same, and what can be paid doesn't change while they are being offered."""
    key = tuple(mana), tuple(pool), tuple((id, *((len(a["adds"]), tuple(a.get("only") or ())) for a in abilities))
                                          for id, abilities in sources.items())
    if key not in game.plans:
        game.plans[key] = plan_payment(mana, pool, sources)
    return game.plans[key]


# --- Costs paid with objects ---

@dataclass
class ObjectCost:
    """Part of a cost such as "sacrifice a creature". An object-cost fact states it, and rules say what can pay it."""
    does: str  # sacrifice, discard, exile, tap, return, or blight-2 for two -1/-1 counters
    count: object  # a number or X
    options: list
    chosen: list = field(default_factory=list)
    total: int | None = None  # the total power these must have, instead of a count
    powers: dict = field(default_factory=dict)

    def missing(self, x):
        if self.total is not None:  # the fewest that could still do it, or more than there are
            left, needed = sorted((self.powers[id] for id in self.left()), reverse=True), self.total - sum(self.powers[id] for id in self.chosen)
            for n in range(len(left) + 1):
                if sum(left[:n]) >= needed:
                    return n
            return len(left) + 1
        return _number(self.count, x) - len(self.chosen)

    def left(self):
        return [id for id in self.options if id not in self.chosen]


def _object_costs(game, actions):
    """For each action, the objects it costs."""
    wanted = {}
    for action in actions:
        for name in action.get("pay-with", []):
            wanted[name, action["object"], action["player"]] = None
    if not wanted:
        return [[] for _ in actions]
    found = dict(zip(wanted, candidates(game, [
        {"ability": name, "source": source, "controller": player} for name, source, player in wanted])))
    return [[_object_cost(game, action, name, [c["object"] for c in found[name, action["object"], action["player"]][1]])
             for name in action.get("pay-with", [])] for action in actions]


def _object_cost(game, action, name, found):
    stated = next(iter(game.rules.stated("object-cost", None, name)), None)
    if not stated:
        raise ValueError(f"No object-cost fact says what {name} does.")
    if stated.get("from") == "hand":
        found = [id for id in game.state.zone("hand", action["player"])
                 if all(set(stated[kind]) & set(game.state.objects[id].printed[kind])
                        for kind in ("types", "subtypes", "colors") if kind in stated)]
    # What is being cast, or already pays for itself, can't pay this too.
    busy = action["action"] == "cast" or any(action.get(k) for k in ("tap", "sacrifice", "discard", "exile", "to-hand"))
    options = [id for id in found if not (busy and id == action["object"])]
    if "total" in stated:
        options = [id for id in options if id != action["object"]]
        return ObjectCost(stated["does"], None, options, total=stated["total"],
                          powers={id: max(game.look(game.state.objects[id])["power"], 0) for id in options})
    return ObjectCost(stated["does"], stated["count"], options)


def ways_to_pay(game, action, cost, objects, x=0):
    """The payments that leave enough objects for the rest of the cost."""
    if x and action.get("loyalty") == "-X" and x > game.state.objects[action["object"]].counters["loyalty"]:
        return []
    ways = payments(game, action, cost, x)
    if not objects or not ways:
        return ways
    # An object that is tapped for a cost can't tap for mana too. Neither can a Treasure sacrificed for one, though most
    # permanents could tap for mana first. So these costs change what can be paid, and each choice for them is tried.
    used_up = {id for id, abilities in game.sources.items() if any(a.get("sacrifice") for a in abilities)}
    tried = [c for c in objects if c.does == "tap" or used_up & set(c.options)]
    others = [c for c in objects if c not in tried]
    choices = [itertools.combinations(sorted(c.left(), key=lambda id: id in game.sources), max(c.missing(x), 0))
               for c in tried]
    feasible, seen = {}, set()
    for picks in itertools.product(*choices):
        tapped, gone = [], [id for c in others for id in c.chosen]
        for part, pick in zip(tried, picks):
            (tapped if part.does == "tap" else gone).extend([*part.chosen, *pick])
        if len(set(tapped)) < len(tapped) or len(set(gone)) < len(gone):
            continue
        busy = frozenset(set(tapped) & game.sources.keys() | set(gone) & used_up)
        if busy in seen or not _enough(others, x, set(gone)):
            continue
        seen.add(busy)
        for way in payments(game, action, cost, x, busy):
            feasible.setdefault(_price(way), way)
        if len(feasible) == len(ways):
            break
    return list(feasible.values())


def _enough(costs, x, gone):
    """Whether a different object, not already gone, can be found for each part of these costs."""
    needs = [set(c.options) - gone for c in costs for _ in range(c.missing(x))]
    used = {}  # object -> the need it meets

    def meet(need, tried):
        for id in needs[need] - tried:
            tried.add(id)
            if id not in used or meet(used[id], tried):
                used[id] = need
                return True
        return False
    return all(meet(need, set()) for need in range(len(needs)))


def _choose_objects(game, action, cost, objects, x, price):
    """Asks which objects pay, offering only those that leave a way to pay the rest. Returns the final payment."""
    def left():
        return next((way for way in ways_to_pay(game, action, cost, objects, x) if _price(way) == price), None)
    for part in objects:
        while part.missing(x) > 0:
            options = []
            for id in part.left():
                part.chosen.append(id)
                if left():
                    options.append((describe(game, {"object": id}), {"object": id}))
                part.chosen.pop()
            pick = yield from game.ask(action["player"], "cost", f"Choose what to {part.does.replace('-', ' ')}.", options)
            part.chosen.append(pick["object"])
    return left()


# --- Making the choices ---

def pay_for_mana(game, action):
    """The payment for a mana ability that a player chose to use, after asking which objects pay."""
    objects, = _object_costs(game, [action])
    payment = ways_to_pay(game, action, action.get("cost", []), objects)[0]
    if objects:
        payment = yield from _choose_objects(game, action, action.get("cost", []), objects, 0, _price(payment))
    return {**payment, "objects": _objects(objects)}


def _objects(costs):
    return [(cost.does, id) for cost in costs for id in cost.chosen]


def announce(game, action, obj):
    """Asks for everything chosen as `obj` goes on the stack, records it there, and returns the payment. Its `objects`
    are pairs such as ("sacrifice", 7)."""
    player = action["player"]
    about = {**_about(action), **({"itself": obj.id, "source": obj.id} if obj.card else {})}
    play = action["plays"][0]
    if play["modes"]:
        play = yield from game.ask(player, "modes", "Choose the modes.", [(p["text"], p) for p in action["plays"]])
    objects, = _object_costs(game, [action])
    x = 0
    if "X" in play["cost"] or action.get("loyalty") == "-X" or any(c.count == "X" for c in objects):
        x = yield from _ask_x(game, action, about, play, objects)
    ways = ways_to_pay(game, action, play["cost"], objects, x)
    payment = ways[0]
    if len(ways) > 1:
        payment = yield from game.ask(player, "payment", "How will you pay?", [(_price(way), way) for way in ways])
    about["x"] = x
    targets = yield from choose_targets(game, player, about, play["modes"], x)
    if targets is None:
        raise RuntimeError(f"{action} was offered without enough targets.")
    if objects:
        payment = yield from _choose_objects(game, action, play["cost"], objects, x, _price(payment))
    obj.choices = {"modes": play["modes"], "x": x, "paid": action.get("paid"), "targets": targets,
                   "paid-with": [id for cost in objects for id in cost.chosen]}
    return {**payment, "objects": _objects(objects)}


def announce_trigger(game, player, trigger):
    """The modes and targets of a triggered ability, or None if it can't go on the stack (rules 603.3c and d)."""
    plays = next(_plays(game, [{}], [{**trigger, "controller": player}]))
    if not plays:
        return None
    play = plays[0]
    if len(plays) > 1:
        play = yield from game.ask(player, "modes", f"Choose the modes of {trigger['ability']}.",
                                   [(p["text"], p) for p in plays])
    targets = yield from choose_targets(game, player, trigger, play["modes"])
    return None if targets is None else {"modes": play["modes"], "targets": targets}


def _price(way):
    mana = "".join(f"{{{s}}}" for s in way["mana"])
    return " and ".join(part for part in (mana, f"{way['life']} life" if way["life"] else "") if part)


def _ask_x(game, action, about, play, objects):
    most = 0
    while ways_to_pay(game, action, play["cost"], objects, most + 1):
        most += 1
    for mode in play["modes"] or [None]:
        for slot in _slots(game, about, mode):
            if slot["min"] == "X":
                found, = candidates(game, [_request(about, mode)])
                most = min(most, len(_options(game, slot, found)))
    chosen = yield from game.ask(action["player"], "x", "Choose X.", [(f"X = {n}", {"x": n}) for n in range(most + 1)])
    return chosen["x"]


def choose_targets(game, player, about, modes=(), x=0):
    """Returns the targets, or None if there aren't enough legal ones."""
    wanted = [(mode, slot) for mode in modes or [None] for slot in _slots(game, about, mode)]
    if not wanted:
        return []
    asked = list(dict.fromkeys(mode for mode, _ in wanted))
    found = dict(zip(asked, candidates(game, [_request(about, mode, x) for mode in asked])))
    if any(len(_options(game, slot, found[mode])) < _number(slot["min"], x) for mode, slot in wanted):
        return None
    targets = []
    for mode, slot in wanted:
        least, most = _number(slot["min"], x), _number(slot["max"], x)
        left, chosen = _options(game, slot, found[mode]), []
        while left and len(chosen) < most:
            options = [(describe(game, c), c) for c in left]
            if len(chosen) >= least:
                options.append(("No more" if chosen else "No target", {"done": True}))
            pick = yield from game.ask(player, "target", f"Target {len(chosen) + 1} for {_title(game, about)}", options)
            if pick.get("done"):
                break
            left.remove(pick)
            chosen.append({**pick, "slot": slot["slot"], "mode": mode})
        if "divide" in slot and chosen:
            shares = [s for s in itertools.product(range(1, slot["divide"] + 1), repeat=len(chosen))
                      if sum(s) == slot["divide"]]
            share = shares[0]
            if len(shares) > 1:
                share = (yield from game.ask(player, "divide", "Divide them how?", [
                    (" + ".join(map(str, s)), {"shares": list(s)}) for s in shares]))["shares"]
            for target, amount in zip(chosen, share):
                target["share"] = amount
        targets += chosen
    return targets


def legal_targets(game, obj):
    """The targets that are still legal as this resolves (rule 608.2b)."""
    found = _found_for(game, obj)
    return [t for t in obj.choices["targets"] if _choice(t) in found[t["mode"]][t["slot"]]]


def choose_new_targets(game, player, obj, must_change=False):
    """Each target may be kept or changed to another legal one (rule 115.7d). With must_change, each is changed if
    another is legal (rule 115.7a)."""
    found = _found_for(game, obj)
    targets = obj.choices["targets"]
    for i, target in enumerate(targets):
        taken = [_choice(t) for t in targets if (t["slot"], t["mode"]) == (target["slot"], target["mode"])]
        others = [c for c in found[target["mode"]][target["slot"]] if c not in taken]
        if others:
            options = [(describe(game, c), c) for c in others]
            if not must_change:
                options.append((f"Keep {describe(game, target)}", _choice(target)))
            pick = yield from game.ask(player, "target", f"New target for {describe(game, {'object': obj.id})}", options)
            targets[i] = {**{k: v for k, v in target.items() if k not in ("object", "player")}, **pick}


def _found_for(game, obj):
    modes = list(dict.fromkeys(t["mode"] for t in obj.choices["targets"]))
    about = {**about_stack_object(obj), "itself": obj.id}
    return dict(zip(modes, candidates(game, [_request(about, mode, obj.choices.get("x", 0)) for mode in modes])))


def _choice(target):
    return {k: target[k] for k in ("object", "player") if k in target}


def about_stack_object(obj):
    if obj.card:
        return {"ability": "spell", "source": obj.id, "card": obj.key, "controller": obj.controller}
    return {**obj.ability, "controller": obj.controller}


def _title(game, about):
    return game.name(about["itself"]) if about.get("itself") in game.state.objects else about["ability"]


def describe(game, choice):
    if "player" in choice:
        return f"Player {choice['player']}"
    obj = game.state.objects.get(choice["object"])
    name = "a target that has gone" if obj is None else obj.printed["name"] if obj.card else obj.ability["ability"]
    return f"{name} #{choice['object']}"
