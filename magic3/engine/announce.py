"""The choices made as a spell is cast or an ability is put on the stack: modes, X, how to pay, and targets
(rules 601.2, 602.2 and 603.3).

Card files state how many targets and modes there are, with needs-target, modes and mode facts. Card rules decide
what is legal: the engine posts a `picking` fact, and rules answer with one `may-pick` fact for each legal choice.
"""
import functools
import itertools
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .mana import plan_payment, too_little
from .rules import OPEN
from .state import BLANK, face_keywords

AURA_TARGET = {"slot": 1, "min": 1, "max": 1}
PICKING_FIELDS = ("ability", "card", "controller", "source", "about", "event", "x", "mode", "targeted")


# --- What may be picked ---

def candidates(game, requests, drawn=False):
    """For each request, the legal choices by slot: {1: [{"object": 7}, {"player": 0}]}. `drawn` says that the game hasn't
    changed since its picture was last drawn."""
    board = game.board
    asked = []
    for request in requests:
        source = game.state.objects.get(request.get("source"))
        colors = [] if source is None or not source.card else (
            game.look(source) if source.zone == "battlefield" else source.printed)["colors"]
        asked.append({"colors": list(colors), **{k: request[k] for k in PICKING_FIELDS if request.get(k) is not None}})
    if not drawn:
        game._draw_picture()
    remembered = _remembered(game, asked)
    names = [(*map(fields.get, PICKING_FIELDS), *fields["colors"]) for fields in asked]
    found = [answers.get(name) for answers, name in zip(remembered, names)]
    posted = [board.post("picking", id=n, **fields) for n, fields in enumerate(asked) if found[n] is None]
    # Rules run even if nothing is asked, because they may have more to do. They nearly always answer with may-picks alone.
    # Those aren't in the picture, so there is no need to draw it again.
    before = _editable(board)
    unsettled = game.rules.run(board) and _editable(board) != before
    if unsettled:
        game.nap()
        now = _remembered(game, asked)
        if any(known is not None and answers is not then for known, then, answers in zip(found, remembered, now)):
            for fact in posted:
                board.erase(fact)
            board.clear("may-pick")
            game.answers = {}
            return candidates(game, requests, drawn=True)
    new = {fact["id"]: defaultdict(list) for fact in posted}
    for pick in board.facts("may-pick"):
        new[pick["for"]][pick.get("slot", 1)].append({k: pick[k] for k in ("object", "player") if k in pick})
    for n, slots in new.items():
        for choices in slots.values():
            choices.sort(key=lambda c: (c.get("player", -1), c.get("object", -1)))
        found[n] = slots
        if not unsettled:
            remembered[n][names[n]] = slots
    board.clear("may-pick")
    for fact in posted:
        board.erase(fact)
    # Whoever asked gets their own copy. A spell can't target itself (rule 115.5).
    return [defaultdict(list, {slot: left for slot, choices in slots.items()
                               if (left := [dict(c) for c in choices if c != {"object": request.get("itself")}])})
            for request, slots in zip(requests, found)]


def _remembered(game, asked):
    """For each of these picking facts, the answers that still hold to others like it. Rules that answer read only a few kinds
    of fact, so while those stay as they are, so does the answer. Only what was asked since those last changed is kept."""
    fresh, found = {}, []
    for fields in asked:
        reads = game.rules.answered_by(fields["ability"], fields.get("card"))
        if reads is None:
            found.append({})
            continue
        if reads not in fresh:
            kinds, notes, slots = reads
            state = [(fact.id, fact.version) for kind in kinds for fact in game.board.facts(kind)]
            if notes:
                state += [(fact.id, fact.version) for fact in game.board.facts("note") if fact.get("name") in notes]
            if slots:
                state += [[fact.get(slot) for slot in slots] for fact in game.board.facts("player")]
            if reads not in game.answers or game.answers[reads][0] != state:
                game.answers[reads] = state, {}
            fresh[reads] = game.answers[reads][1]
        found.append(fresh[reads])
    return found


def _editable(board):
    """What rules could have changed, apart from answers to picking facts."""
    return [(fact.id, fact.version) for kind in OPEN if kind != "may-pick" for fact in board.facts(kind)]


def _slots(game, about, mode):
    """The groups of targets this needs. One stated "each opponent" becomes a group for each of them."""
    needs = game.rules.stated("needs-target", about.get("card"), about["ability"])
    if about["ability"] == "spell" and game.rules.stated("enchant", about.get("card")) and (about.get("paid") == "bestow" or not any(
            option["name"] == "bestow" for option in game.rules.stated("cast-option", about["card"]))):
        needs = [*needs, AURA_TARGET]  # rule 303.4a. A card with bestow is an Aura only if it is cast that way
    for need in needs:
        if need.get("mode") == mode and ("without" not in need or need["without"] != about.get("paid")) and need.get("with") in (None, about.get("paid")):
            if need.get("each-opponent"):
                for player in game.state.turn_order(about["controller"])[1:]:
                    yield {**need, "opponent": player}
            else:
                yield need


def _options(game, slot, found):
    return [c for c in found[slot["slot"]]
            if "opponent" not in slot or game.look(game.state.objects[c["object"]])["controller"] == slot["opponent"]]


def _least(game, slot, found, x):
    """How many targets this group must have. An opponent who has none is passed over."""
    least = _number(slot["min"], x)
    return min(least, len(_options(game, slot, found))) if "opponent" in slot else least


def _apart(slots, options, x, chosen=()):
    """Whether these groups of targets can still be filled, though some must differ from the targets of others, as "another
    target" must. `options` gives what each group can have. `chosen` are targets already picked."""
    for slot in slots:
        together = [other for other in slots if other is slot or other["slot"] in slot.get("other-than", [])]
        if len(together) == 1:
            continue
        seats = [other["slot"] for other in together for _ in range(_number(other["min"], x) - sum(t["slot"] == other["slot"] for t in chosen))]
        taken = [_choice(t) for t in chosen if any(t["slot"] == other["slot"] for other in together)]
        if not _seated(seats, {other["slot"]: [c for c in options[other["slot"]] if c not in taken] for other in together}):
            return False
    return True


def _seated(seats, options):
    """Whether each seat can have a different one of its options."""
    return not seats or any(_seated(seats[1:], {slot: [c for c in found if c != one] for slot, found in options.items()})
                            for one in options[seats[0]][:len(seats)])


def _number(value, x):
    return x if value == "X" else value


def _request(about, mode, x=0):
    return {**about, "mode": mode, "x": x, "targeted": True}


# --- What may be offered ---

def possible(game, actions):
    """Keeps the actions a player could finish: legal targets exist and the cost can be paid. Called right after a nap."""
    kept, left = [], []
    for action in actions:
        about = _about(action)
        modal = bool(game.rules.stated("modes", about.get("card"), about["ability"]))
        # Asking for targets is slow, so what can't be paid for goes first. Modes may add to a cost, so those wait for theirs.
        if modal or payments(game, action, action.get("cost", [])):
            left.append((action, about, modal))
    actions, abouts = [action for action, _, _ in left], [about for _, about, _ in left]
    found = _ask(game, {**_cost_requests(actions), **_play_requests(game, abouts)}, drawn=True)
    for (action, _, modal), plays, costs in zip(left, _plays(game, actions, abouts, found), _object_costs(game, actions, found)):
        action["plays"] = [play for play in plays if not (modal or costs) or ways_to_pay(game, action, play["cost"], costs)]
        if action["plays"]:
            kept.append(action)
    return kept


def _ask(game, requests, drawn=False):
    """The candidates for each of these named requests, all asked for at once."""
    return dict(zip(requests, candidates(game, list(requests.values()), drawn))) if requests else {}


def _play_requests(game, abouts):
    """What to ask before _plays, by (place in the list, mode)."""
    return {(n, mode): _request(about, mode) for n, about in enumerate(abouts)
            for mode in [m["number"] for m in game.rules.stated("mode", about.get("card"), about["ability"])] or [None]
            if any(_number(slot["min"], 0) for slot in _slots(game, about, mode))}


def _plays(game, actions, abouts, found=None):
    """For each action, the ways to choose its modes that have legal targets. An action without modes has one way.
    `found` has the answers to _play_requests, if they were asked for already."""
    found = _ask(game, _play_requests(game, abouts)) if found is None else found
    for n, (action, about) in enumerate(zip(actions, abouts)):
        limits = next(iter(game.rules.stated("modes", about.get("card"), about["ability"])), None)
        modes = {m["number"]: m for m in game.rules.stated("mode", about.get("card"), about["ability"])}
        feasible = [mode for mode in modes or [None] if (n, mode) not in found or all(
            len(_options(game, slot, found[n, mode])) >= _least(game, slot, found[n, mode], 0) for slot in _slots(game, about, mode))
            and _apart(list(_slots(game, about, mode)), found[n, mode], 0)]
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
    """The ways to pay: with mana, and with life for Phyrexian mana or a symbol such as life-2. For poison-5, the player gets
    that many poison counters."""
    if not cost:
        return [{"steps": [], "spend": [], "life": 0, "poison": 0, "mana": []}]
    poison, readings = _readings(tuple(cost), x)
    player, kept, helpers = game.state.players[action["player"]], _kept_plans(game, action["player"]), list(_helpers(game, action))
    if kept is not None and not helpers:  # then only what is tapped already decides which sources there are
        pool, ways = tuple(player.pool), []
        gone = frozenset([id for id in (*tapped, action["object"] if _is_busy(game, action) else None) if id in game.sources])
        for mana, life in readings:
            if game.can_pay_life(player.id, life):
                if (key := (mana, pool, gone)) not in kept:
                    kept[key] = _plan(game, mana, player.pool, {id: abilities for id, abilities in game.sources.items() if id not in gone})
                if (plan := kept[key]) is not None:
                    ways.append({**plan, "life": life, "poison": poison, "mana": [*mana]})
        return ways
    # A permanent that taps as part of the cost can't also tap to pay it.
    sources = {id: usable for id, abilities in game.sources.items()
               if id not in tapped and not (id == action["object"] and _is_busy(game, action))
               and (usable := [a for a in abilities if _may_spend(game, a, action)])}
    for id, ability in helpers:
        if id not in tapped:
            sources[id] = [*sources.get(id, []), ability]
    ways = []
    for mana, life in readings:
        if game.can_pay_life(player.id, life) and (plan := _plan(game, mana, player.pool, sources)) is not None:
            ways.append({**plan, "life": life, "poison": poison, "mana": [*mana]})
    return ways


def _is_busy(game, action):
    """Whether what this is about can't make mana for it: it taps as part of the cost, or is the card in hand that is being used."""
    return action.get("tap") or any(ability.get("exile") for ability in game.sources.get(action["object"], ()))


@functools.lru_cache(1_000)
def _readings(cost, x):
    """The poison counters this cost gives, and each (mana, life) that pays the rest of it."""
    return _poison(cost), [(tuple(way[0] for way in choice if way[0]), sum(way[1] for way in choice)) for choice in itertools.product(*[
        [(s[:-2], 0), (None, 2)] if s.endswith("/P") else [(None, x if s == "life-X" else int(s[5:]))] if s.startswith("life-")
        else [(str(x) if s == "X" else s, 0)]
        for s in cost if not s.startswith("poison-")])]


def _kept_plans(game, player):
    """Plans by (mana, pool, sources that are tapped already), or None if some mana is only for some things. They come from nothing
    else but game.sources. So they are kept, with those, until this player has other sources, which often takes several turns."""
    if "now" not in game.plans:  # find_actions has just found the sources
        # A list, as their order matters, and of copies, as `possible` adds to the originals.
        sources = [(id, *map(dict, abilities)) for id, abilities in game.sources.items()]
        before = game.plans.setdefault("kept", {}).get(player)
        if before is None or before[0] != sources or len(before[1]) > 1_000:
            before = game.plans["kept"][player] = sources, {}
        game.plans["now"] = None if any("only" in a or "only-ability" in a for _, *abilities in sources for a in abilities) else before[1]
    return game.plans["now"]


def _poison(cost):
    return sum(int(s[7:]) for s in cost if s.startswith("poison-"))


def _may_spend(game, ability, action):
    """Mana may be only for some spells, such as (only any Elf Goblin) or (only all Creature Legendary), or in the same way for
    abilities of some permanents, as only-ability."""
    if "only" not in ability and "only-ability" not in ability:
        return True
    obj = _paid_for(game, action)
    if obj is None or obj.card is None or action["action"] not in ("cast", "activate"):
        return False
    how, *wanted = ability.get("only" if action["action"] == "cast" else "only-ability") or ["any"]
    face = BLANK["faces"][0] if action.get("face-down") else obj.card.data["faces"][action["face"]] if action["action"] == "cast" else game.look(obj) if obj.zone == "battlefield" else obj.printed
    has = {*face["types"], *(face["subtypes"] if obj.zone == "battlefield" else game.kinds_of(obj, face, action["player"])), *face["supertypes"]}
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
    if action["action"] != "cast" or obj is None or action.get("face-down"):
        return
    keywords = {k.lower() for k in [*face_keywords(obj.card.data, action["face"]), *action.get("gains", [])]}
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


def _mixed(ability, cost):
    """An ability that adds this much mana in any combination, with the mixes that could matter for this cost: some of the
    colours in it, and any one colour for the rest."""
    wanted = Counter(color for symbol in cost for color in symbol.split("/") if [color] in ability["adds"])
    spare = next(iter(wanted), ability["adds"][0][0])
    picks = itertools.product(*[range(min(n, ability["mix"]) + 1) for n in wanted.values()])
    mixes = {tuple(sorted([*(c for c, n in zip(wanted, pick) for _ in range(n)), *[spare] * (ability["mix"] - sum(pick))]))
             for pick in picks if sum(pick) <= ability["mix"]}
    return {**ability, "adds": [list(mix) for mix in sorted(mixes)]}


def _plan(game, mana, pool, sources):
    """Many cards in a hand cost the same, and what can be paid doesn't change while they are being offered."""
    sources = {id: [_mixed(a, mana) if "mix" in a else a for a in abilities] for id, abilities in sources.items()}
    if too_little(mana, pool, sources):  # quicker than looking it up
        return None
    key = tuple(mana), tuple(pool), tuple((id, *((len(a["adds"]), len(a["adds"][0]), tuple(a.get("only") or ()), tuple(a.get("only-ability") or ()))
                                                 for a in abilities)) for id, abilities in sources.items())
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
    total: int | None = None  # the total power or mana value these must have, instead of a count
    worth: dict = field(default_factory=dict)  # how much of that each has
    random: bool = False

    def missing(self, x):
        if self.total is not None:  # the fewest that could still do it, or more than there are
            left, needed = sorted((self.worth[id] for id in self.left()), reverse=True), self.total - sum(self.worth[id] for id in self.chosen)
            for n in range(len(left) + 1):
                if sum(left[:n]) >= needed:
                    return n
            return len(left) + 1
        return _number(self.count, x) - len(self.chosen)

    def left(self):
        return [id for id in self.options if id not in self.chosen]


def _cost_requests(actions):
    """What to ask before _object_costs, by (ability, source, player)."""
    return {(name, a["object"], a["player"]): {"ability": name, "source": a["object"], "controller": a["player"]}
            for a in actions for name in a.get("pay-with", [])}


def _object_costs(game, actions, found=None):
    """For each action, the objects it costs. `found` has the answers to _cost_requests, if they were asked for already."""
    found = _ask(game, _cost_requests(actions)) if found is None else found
    return [[_object_cost(game, action, name, [c["object"] for c in found[name, action["object"], action["player"]][1]])
             for name in action.get("pay-with", [])] for action in actions]


def _object_cost(game, action, name, found):
    stated = next(iter(game.rules.stated("object-cost", None, name)), None)
    if not stated:
        raise ValueError(f"No object-cost fact says what {name} does.")
    if stated.get("from") == "hand":
        found = [id for id in game.state.zone("hand", action["player"]) if (obj := game.state.objects[id]) and all(set(stated[kind]) & set(game.kinds_of(obj, obj.printed) if kind == "subtypes" else obj.printed[kind])
                        for kind in ("types", "subtypes", "colors") if kind in stated)]
    # What is being cast, or already pays for itself, can't pay this too.
    busy = action["action"] == "cast" or any(action.get(k) for k in ("tap", "sacrifice", "discard", "exile", "to-hand"))
    options = [id for id in found if not (busy and id == action["object"])]
    if "total" in stated:
        options = [id for id in options if id != action["object"]]
        worth = {id: game.state.objects[id].mana_value if stated.get("of") == "mana-value"
                 else max(game.look(game.state.objects[id])["power"], 0) for id in options}
        return ObjectCost(stated["does"], None, options, total=stated["total"], worth=worth)
    return ObjectCost(stated["does"], stated["count"], options, random=stated.get("random", False))


def ways_to_pay(game, action, cost, objects, x=0):
    """The payments that leave enough objects for the rest of the cost."""
    if x and action.get("loyalty") == "-X" and x > game.state.objects[action["object"]].counters["loyalty"]:
        return []
    ways = payments(game, action, cost, x)
    if not objects or not ways:
        return ways
    # An object that is tapped for a cost can't tap for mana too. Neither can a Treasure sacrificed for one, or a card that is exiled for its mana, though most
    # permanents could tap for mana first. So these costs change what can be paid, and each choice for them is tried.
    used_up = {id for id, abilities in game.sources.items() if any(a.get("sacrifice") or a.get("exile") for a in abilities)}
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
            if part.random:  # no one chooses (rule 701.9b)
                part.chosen.append(game.random.choice(options)[1]["object"])
                continue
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
    if any(p["modes"] for p in action["plays"]):
        play = yield from game.ask(player, "modes", "Choose the modes.", [(p["text"] or "None", p) for p in action["plays"]])
    objects, = _object_costs(game, [action])
    x = 0
    if {"X", "life-X"} & set(play["cost"]) or action.get("loyalty") == "-X" or any(c.count == "X" for c in objects):
        x = yield from _ask_x(game, action, about, play, objects)
    about["x"], targets = x, None
    if strive := [s for fact in game.rules.stated("strive", about.get("card")) for s in fact["cost"]]:
        most = 1  # its targets, chosen first as they decide the cost, and no more than can be paid for
        while ways_to_pay(game, action, play["cost"] + strive * most, objects, x):
            most += 1
        targets = yield from choose_targets(game, player, about, play["modes"], x, most)
        play = {**play, "cost": play["cost"] + strive * (len(targets) - 1)}
    ways = ways_to_pay(game, action, play["cost"], objects, x)
    payment = ways[0]
    if len(ways) > 1:
        payment = yield from game.ask(player, "payment", "How will you pay?", [(_price(way), way) for way in ways])
    if not strive:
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
    poison = f"{way['poison']} poison counter{'s' if way['poison'] > 1 else ''}" if way["poison"] else ""
    return " and ".join(part for part in (mana, f"{way['life']} life" if way["life"] else "", poison) if part)


def _cost_text(cost):
    """A cost as written, before anything is decided about how to pay it."""
    life = "X" if "life-X" in cost else sum(int(s[5:]) for s in cost if s.startswith("life-"))
    return _price({"mana": [s for s in cost if not s.startswith(("life-", "poison-"))], "life": life, "poison": _poison(cost)})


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


def choose_targets(game, player, about, modes=(), x=0, limit=float("inf")):
    """Returns the targets, at most `limit` in each group, or None if there aren't enough legal ones."""
    wanted = [(mode, slot) for mode in modes or [None] for slot in _slots(game, about, mode)]
    if not wanted:
        return []
    asked = list(dict.fromkeys(mode for mode, _ in wanted))
    found = dict(zip(asked, candidates(game, [_request(about, mode, x) for mode in asked])))
    if any(len(_options(game, slot, found[mode])) < _least(game, slot, found[mode], x) for mode, slot in wanted):
        return None
    targets = []
    for mode, slot in wanted:
        least, most = _least(game, slot, found[mode], x), _number(slot["max"], x)
        linked = [other for one, other in wanted if one == mode]
        apart = any("other-than" in other for other in linked)
        earlier = [_choice(t) for t in targets if t["mode"] == mode and t["slot"] in slot.get("other-than", [])]
        left, chosen = [c for c in _options(game, slot, found[mode]) if c not in earlier], []
        while left and len(chosen) < min(most, limit):
            options = [(describe(game, c), c) for c in left if not apart or _apart(linked, found[mode], x, [
                *(t for t in targets if t["mode"] == mode), *chosen, {**c, "slot": slot["slot"]}])]
            if len(chosen) >= least:
                options.append(("No more" if chosen else "No target", {"done": True}))
            pick = yield from game.ask(player, "target", f"Target {len(chosen) + 1} for {_title(game, about)}", options)
            if pick.get("done"):
                break
            left.remove(pick)
            chosen.append({**pick, "slot": slot["slot"], "mode": mode})
        if "divide" in slot and chosen:
            share = yield from _divide(game, player, _number(slot["divide"], x), chosen)
            for target, amount in zip(chosen, share):
                target["share"] = amount
        targets += chosen
    return targets


def _divide(game, player, total, chosen):
    """How much each of these gets, at least 1 (rule 601.2d). Asked for one at a time if there are many ways."""
    if math.comb(total - 1, len(chosen) - 1) > 30:
        share = []
        for n, choice in enumerate(chosen[1:], 1):  # one for each that is still to come
            most = total - sum(share) - (len(chosen) - n)
            share.append((yield from game.ask(player, "divide", f"How much for {describe(game, chosen[n - 1])}?", [
                (str(k), {"count": k}) for k in range(1, most + 1)]))["count"])
        return [*share, total - sum(share)]
    cuts = itertools.combinations(range(1, total), len(chosen) - 1)  # where a row of `total` is cut into parts
    shares = [tuple(b - a for a, b in itertools.pairwise((0, *cut, total))) for cut in cuts]
    if len(shares) == 1:
        return shares[0]
    return (yield from game.ask(player, "divide", "Divide them how?", [
        (" + ".join(map(str, s)), {"shares": list(s)}) for s in shares]))["shares"]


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
        apart = {slot["slot"]: slot.get("other-than", []) for slot in _slots(game, about_stack_object(obj), target["mode"])}
        taken = [_choice(t) for t in targets if t["mode"] == target["mode"] and (
            t["slot"] == target["slot"] or t["slot"] in apart.get(target["slot"], []) or target["slot"] in apart.get(t["slot"], []))]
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
    name = "a target that has gone" if obj is None else obj.title if obj.card else obj.ability["ability"]
    return f"{name} #{choice['object']}"
