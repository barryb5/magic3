"""Carries out to-do lines. This is the only code that changes the game once play has begun.

A handler makes its change, reports it with game.happened, and may return more lines to plan next.
One that needs a player's choice is a generator, like the engine itself.
"""
from copy import deepcopy

from . import announce, attachments


def move(game, line):
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return  # it has already left, so nothing can move it
    origin = obj.zone
    how_cast = obj.how_cast() if origin == "stack" else {}
    if origin == "battlefield":
        game.departed[obj.id] = game.state.last_known[obj.id] = {**game.picture_of(obj), "left": True}
    below = float("inf") if line.get("bottom") else line.get("position", 1) - 1
    new = game.state.move(obj, line["to"], line.get("controller"), line.get("face", 0), below)
    new.tapped = line.get("tapped", False)
    if line["to"] == "battlefield":
        new.cast, new.host, new.color = how_cast, attachments.host_in(line), line.get("color")
        for kind, name in (("Planeswalker", "loyalty"), ("Battle", "defense")):
            if kind in new.printed["types"]:
                new.counters[name] = (new.printed.get(name) or {}).get("value") or 0
    if line["to"] in ("battlefield", "exile"):
        new.counters.update(line.get("counters", {}))
    if line["to"] == "exile":
        new.suspended = line.get("suspend", False)
    game.happened("enter-battlefield" if line["to"] == "battlefield" else "move", object=new.id, was=obj.id,
                  card=new.key, player=obj.card.owner, **{"from": origin, "to": line["to"]})
    if new.host:
        attachments.report(game, "attach", new)


def attach(game, line):
    """Moves an Aura or Equipment onto `host` or `host-player`. If it can't go there, it stays put (rule 701.3)."""
    obj, host = game.state.objects.get(line["object"]), attachments.host_in(line)
    if obj is None or obj.zone != "battlefield" or obj.host == host or host not in attachments.possible_hosts(game, [obj])[0]:
        return
    unattach(game, line)
    obj.host, obj.timestamp = host, game.state.next_timestamp()  # rule 613.7e
    attachments.report(game, "attach", obj)


def unattach(game, line):
    obj = game.state.objects.get(line["object"])
    if obj and obj.host:
        attachments.report(game, "unattach", obj)
        obj.host = None


def destroy(game, line):
    if line["object"] in game.state.zone("battlefield"):
        game.happened("destroy", object=line["object"])
        return [{"action": "move", "object": line["object"], "to": "graveyard"}]


def sacrifice(game, line):
    if line["object"] in game.state.zone("battlefield"):
        game.happened("sacrifice", object=line["object"])
        return [{"action": "move", "object": line["object"], "to": "graveyard"}]


def draw(game, line):
    # Cards are drawn one at a time (rule 121.2), so each draw can be replaced or noticed on its own.
    for _ in range(line["count"]):
        yield from game.carry_out([{"action": "draw-card", "player": line["player"]}])


def draw_card(game, line):
    player = line["player"]
    library = game.state.library(player)
    if not library:
        game.state.players[player].drew_from_empty = True
        game.happened("draw-from-empty", player=player)
        return
    new = game.state.move(game.state.objects[library[-1]], "hand")
    game.state.players[player].draws += 1
    game.happened("draw-card", player=player, object=new.id, card=new.key, nth=game.state.players[player].draws)


def tap(game, line):
    _set_tapped(game, line, True)


def untap(game, line):
    _set_tapped(game, line, False)


def _set_tapped(game, line, tapped):
    obj = game.state.objects.get(line["object"])
    if obj and obj.tapped != tapped:
        obj.tapped = tapped
        game.happened(line["action"], object=obj.id, card=obj.key)


def add_mana(game, line):
    game.state.players[line["player"]].pool += line["mana"]
    game.happened("add-mana", player=line["player"], mana=line["mana"], source=line.get("source"))


def gain_life(game, line):
    game.state.players[line["player"]].life += line["amount"]
    game.happened("gain-life", player=line["player"], amount=line["amount"])


def lose_life(game, line):
    game.state.players[line["player"]].life -= line["amount"]
    game.happened("lose-life", player=line["player"], amount=line["amount"])


def damage(game, line):
    """Damage from `source` to a `player` or an `object`. Set `combat` for combat damage."""
    source = game.state.objects.get(line["source"])
    keywords = game.look(source)["keywords"] if source and source.zone == "battlefield" else []
    event = {name: line[name] for name in ("player", "object") if name in line}
    if "player" in line:
        if line.get("combat") and source and source.card.commander:
            game.state.players[line["player"]].commander_damage[source.card.id] += line["amount"]
        follow = [{"action": "lose-life", "player": line["player"], "amount": line["amount"]}]
    else:
        obj = game.state.objects.get(line["object"])
        if obj is None or obj.zone != "battlefield":
            return
        types, follow = game.look(obj)["types"], []
        if "Creature" in types:
            obj.damage += line["amount"]
            obj.deathtouched = obj.deathtouched or "deathtouch" in keywords
        for kind, name in (("Planeswalker", "loyalty"), ("Battle", "defense")):  # rules 120.3c and 120.3h
            if kind in types:
                follow.append({"action": "add-counters", "object": obj.id, "counters": {name: -line["amount"]}})
    if "lifelink" in keywords:
        follow.append({"action": "gain-life", "player": game.look(source)["controller"], "amount": line["amount"]})
    game.happened("damage", source=line["source"], amount=line["amount"], combat=line.get("combat", False), **event)
    return follow


def add_counters(game, line):
    """A negative number removes that many, or as many as there are."""
    obj = game.state.objects.get(line["object"])
    if obj:
        changes = {name: max(n, -obj.counters[name]) for name, n in line["counters"].items()}
        if any(changes.values()):
            obj.counters.update(changes)
            game.happened("add-counters", object=obj.id, counters=changes)


def choose_protector(game, line):
    """An opponent of its controller. If there is none, it goes to the graveyard (rule 704.5w)."""
    players = [p for p in game.state.turn_order(line["player"]) if p != line["player"]]
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return
    if not players:
        return [{"action": "move", "object": obj.id, "to": "graveyard"}]
    obj.protector = yield from game.ask_player(line["player"], "protector", f"Who protects {game.name(obj.id)}?", players)
    game.happened("choose-protector", object=obj.id, player=obj.protector)


def keep_one_legend(game, line):
    if game.state.players[line["player"]].lost:
        return  # they lost at the same moment, and took everything with them
    options = [(f"Keep {game.name(id)} #{id}", {"object": id}) for id in line["objects"]]
    kept = yield from game.ask(line["player"], "keep-legend", "Which one do you keep?", options)
    return [{"action": "move", "object": id, "to": "graveyard"} for id in line["objects"] if id != kept["object"]]


def offer_command_zone(game, line):
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return
    if (yield from game.ask_command_zone(obj)):
        return [{"action": "move", "object": obj.id, "to": "command"}]
    obj.command_zone_declined = True


def end_turn(game, line):
    """Damage wears off and "this turn" effects end, all at once (rule 514.2)."""
    for obj in [*game.state.permanents(), *(game.state.objects[id] for id in game.state.zone("phased-out"))]:
        obj.damage, obj.deathtouched = 0, False
    game.expire("turn")


def lose_game(game, line):
    state, loser = game.state, line["player"]
    state.players[loser].lost = True
    game.happened("lose-game", player=loser, reason=line["reason"])
    # Rule 800.4a: what they own leaves the game, their abilities vanish, and what else they control is exiled.
    controlled = [obj for obj in state.permanents() if game.look(obj)["controller"] == loser]
    controlled += [obj for id in state.zone("stack") if (obj := state.objects[id]).controller == loser]
    for obj in list(state.objects.values()):
        if (obj.card.owner if obj.card else obj.controller) == loser:
            state.remove(obj)
    state.pending = [t for t in state.pending if t["controller"] != loser]
    return [{"action": "move", "object": obj.id, "to": "exile"} for obj in controlled if obj.id in state.objects]


def win_game(game, line):
    """The game ends at once (rule 104.1)."""
    game.state.winner = line["player"]
    game.happened("win-game", player=line["player"])


def add_poison(game, line):
    game.state.players[line["player"]].poison += line["amount"]
    game.happened("add-poison", player=line["player"], amount=line["amount"])


# --- The stack ---

def counter(game, line):
    """Countered spells go to the graveyard, or to `to` if the line has one (rule 701.6)."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "stack":
        return
    game.happened("counter", object=obj.id, card=obj.card and obj.key)
    if obj.card is None:
        game.state.remove(obj)
        return
    extra = {k: line[k] for k in ("counters", "suspend") if k in line}
    return [{"action": "move", "object": obj.id, "to": line.get("to", "graveyard"), **extra}]


def copy(game, line):
    """Copies a spell or ability. The copy keeps the original's choices, but its controller may choose new targets
    (rule 707.10)."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "stack":
        return
    if obj.card:
        new = game.state.add_token(line["player"], obj.card.data, "stack", face=obj.face)
    else:
        new = game.state.add_ability(line["player"], dict(obj.ability))
    new.choices = {**deepcopy(obj.choices), "from": None}  # it wasn't cast
    game.happened("copy", object=new.id, was=obj.id, card=new.card and new.key, player=line["player"])
    if new.choices.get("targets"):
        yield from announce.choose_new_targets(game, line["player"], new)
        game.report_targets(new)


def new_targets(game, line):
    """The player may choose new targets for a spell or ability. With `least` 1 they must, if others are legal."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "stack" or not obj.choices.get("targets"):
        return
    before = [dict(target) for target in obj.choices["targets"]]
    yield from announce.choose_new_targets(game, line["player"], obj, must_change=bool(line.get("least")))
    game.happened("new-targets", object=obj.id, player=line["player"])
    game.report_targets(obj, [t for t in obj.choices["targets"] if t not in before])


def cast(game, line):
    """Lets a player cast a spell without paying its mana cost: `object`, or one of these `types` from their hand.
    With `face`, it is cast as that side. An object the same effect has just exiled may be named by its old ID."""
    state, player = game.state, line["player"]
    if state.players[player].lost:
        return
    cards = [state.became.get(line["object"], line["object"])] if "object" in line else state.zone("hand", player)
    actions = [a for a in game.find_actions(player, free=[state.objects[id] for id in cards if id in state.objects],
                                            face=line.get("face"))
               if _is_any(face := state.objects[a["object"]].card.data["faces"][a["face"]], line)
               and ("amount" not in line or face["manaCost"]["manaValue"] <= line["amount"])]
    if not actions:
        return
    options = [(game.label(a), a) for a in actions] + [("Don't cast", {"action": "decline"})]
    action = yield from game.ask(player, "cast", "Cast a spell without paying its mana cost?", options)
    if action["action"] == "cast":
        yield from game.cast({**action, "exile": line.get("exile", False),
                              "granted": ["haste"] if line.get("haste") else []})


def _is_any(face, line):
    """Whether this side of a card has one of the line's types, and one of its supertypes."""
    return all(set(line[field]) & set(face[field]) for field in ("types", "supertypes") if field in line)


# --- Choices made while something resolves. Each one ends by running the rules for a further step of the effect. ---

def then(game, line, **found):
    """The next step of what is resolving. Rules match it as `resolving` with this line's `ability`."""
    yield from game.follow_rules({**game.resolving, "ability": line["ability"], **found})


def choose(game, line):
    """Between `least` and `count` of these `objects`, or of whatever rules say may be picked for this line's `ability`.
    Not targets."""
    player = line["player"]
    if game.state.players[player].lost:
        return
    if "objects" in line:
        left = [{"object": id} for id in line["objects"] if id in game.state.objects]
    else:
        found, = announce.candidates(game, [{**game.resolving, "ability": line["ability"], "controller": player}])
        left = found[1]
    chosen = []
    while left and len(chosen) < line["count"]:
        options = [(announce.describe(game, c), c) for c in left]
        if len(chosen) >= line.get("least", 0):
            options.append(("No more", {"done": True}))
        pick = yield from game.ask(player, "choose", line.get("reason", "Choose one."), options)
        if pick.get("done"):
            break
        left.remove(pick)
        chosen.append(pick)
    yield from then(game, line, chosen=chosen)


def choose_color(game, line):
    yield from then(game, line, color=(yield from game.ask_color(line["player"])))


def offer(game, line):
    """ "You may", with or without a price. Runs `ability` if they accept and `otherwise` if they don't or can't."""
    player, accepted = line["player"], False
    if not game.state.players[player].lost:
        action = {"action": "offer", "player": player, "object": None}
        cost = line.get("cost", [])
        if cost:
            game.find_actions(player, free=[])
            if line.get("waterbend"):
                for obj in game.state.permanents():
                    seen = game.look(obj)
                    helps = {"Artifact", "Creature"} & set(seen["types"])
                    if helps and seen["controller"] == player and not obj.tapped:
                        game.sources.setdefault(obj.id, []).append(
                            {"action": "waterbend", "object": obj.id, "adds": [["waterbend"]]})
        ways = announce.payments(game, action, cost) if cost else [None]
        if ways:
            label = "Pay " + "".join(f"{{{s}}}" for s in cost) if cost else "Yes"
            answer = yield from game.ask(player, "offer", line.get("reason", "Do it?"), [
                (label, {"accept": True}), ("Don't", {"accept": False})])
            accepted = answer["accept"]
            if accepted and cost:
                yield from game.pay(player, ways[0])
    if step := line.get("ability") if accepted else line.get("otherwise"):
        yield from then(game, {"ability": step})


def offer_each(game, line):
    """Each opponent of `player` may do something. All of them answer before any of it happens (rule 608.2e). Then runs
    `ability` with those who accepted as what was chosen."""
    accepted = []
    for player in game.state.turn_order():
        if player != line["player"]:
            answer = yield from game.ask(player, "offer", line.get("reason", "Do it?"), [
                ("Yes", {"accept": True}), ("Don't", {"accept": False})])
            accepted += [{"player": player}] * answer["accept"]
    yield from then(game, line, chosen=accepted)


# --- Libraries ---

def shuffle(game, line):
    game.random.shuffle(game.state.library(line["player"]))
    game.happened("shuffle", player=line["player"])


def search(game, line):
    """For up to `count` cards with these `types` and `supertypes`, which go to `to`. Then shuffles, unless
    `shuffle` is false."""
    state, player, chosen = game.state, line["player"], []
    if state.players[player].lost:
        return
    while len(chosen) < line["count"]:
        names = {}
        for id in state.library(player):
            if id not in chosen and _is_any(state.objects[id].printed, line):
                names.setdefault(game.name(id), id)
        options = [(name, {"object": id}) for name, id in sorted(names.items())]
        pick = yield from game.ask(player, "search", "Search your library.", [*options, ("Find nothing", {})])
        if not pick:  # always allowed, because the cards are described (rule 701.23b)
            break
        chosen.append(pick["object"])
    yield from game.carry_out([{"action": "move", "object": id, "to": line["to"], "controller": player,
                                "tapped": line.get("tapped", False)} for id in chosen])
    if line.get("shuffle", True):
        return [{"action": "shuffle", "player": player}]


def dig(game, line):
    """Looks at the top `count` cards. The player may put one with these `types`, and a mana value of at most `amount`,
    into `to`. The rest go to `rest`: the graveyard, or the bottom of the library in a random order."""
    state, player = game.state, line["player"]
    if state.players[player].lost:
        return
    seen = state.library(player)[::-1][:line["count"]]
    fits = [id for id in seen if _is_any(state.objects[id].printed, line)
            and state.objects[id].mana_value <= line.get("amount", float("inf"))]
    game.happened("dig", player=player, amount=len(seen))
    if fits:
        shown = ", ".join(game.name(id) for id in seen)
        pick = yield from game.ask(player, "dig", f"You see {shown}. Take one?", [
            *((game.name(id), {"object": id}) for id in fits), ("Take nothing", {})])
        if pick:
            seen.remove(pick["object"])
            game.happened("reveal", player=player, object=pick["object"], card=state.objects[pick["object"]].key)
            yield from game.carry_out([{"action": "move", "object": pick["object"], "to": line["to"], "controller": player,
                                        "tapped": line.get("tapped", False)}])
    library = state.library(player)
    seen = [id for id in seen if id in library]
    if line["rest"] == "graveyard":
        return [{"action": "move", "object": id, "to": "graveyard"} for id in seen]
    game.random.shuffle(seen)
    library[:] = seen + [id for id in library if id not in seen]


def scry(game, line):
    yield from _look_at_top(game, line, "library", "Put it on the bottom")


def surveil(game, line):
    yield from _look_at_top(game, line, "graveyard", "Put it in your Graveyard")


def _look_at_top(game, line, away, label):
    state, player = game.state, line["player"]
    seen = state.library(player)[::-1][:line["count"]]
    kept, sent = [], []
    for id in seen:
        pick = yield from game.ask(player, line["action"], f"{line['action'].capitalize()}: {game.name(id)}", [
            ("Keep it on top", {"keep": True, "object": id}), (label, {"keep": False, "object": id})])
        (kept if pick["keep"] else sent).append(id)
    if len(kept) > 1:  # the first one picked ends up on top
        order = []
        while kept:
            pick = yield from game.ask(player, "order", "Which is next from the top?",
                                       [(game.name(id), {"object": id}) for id in kept])
            kept.remove(pick["object"])
            order.append(pick["object"])
        library = state.library(player)
        library[len(library) - len(seen):] = sent + order[::-1]
    if away == "library":
        library = state.library(player)
        for id in sent:
            library.remove(id)
            library.insert(0, id)
    else:
        yield from game.carry_out([{"action": "move", "object": id, "to": away} for id in sent])
    game.happened(line["action"], player=player, amount=len(seen))


def to_library(game, line):
    """Each owner puts their cards among `objects` on the top or bottom of their library, in the order they pick."""
    state, moves = game.state, []
    for player in state.turn_order():
        left = [id for id in line.get("objects") or [] if id in state.objects and state.objects[id].card.owner == player]
        while left:
            pick = yield from game.ask(player, "to-library", "Put these in your library, one at a time.", [
                (f"{announce.describe(game, {'object': id})} on {'the bottom' if bottom else 'top'}",
                 {"object": id, "bottom": bottom}) for id in left for bottom in (False, True)])
            left.remove(pick["object"])
            moves.append({"action": "move", "to": "library", **pick})
    return moves


def exile_top(game, line):
    """Exiles the top `count` cards, then runs `ability` with them as the cards chosen."""
    ids = game.state.library(line["player"])[::-1][:line["count"]]
    yield from game.carry_out([{"action": "move", "object": id, "to": "exile"} for id in ids])
    new = [game.state.became.get(id) for id in ids]
    yield from then(game, line, chosen=[{"object": id} for id in new if id in game.state.zone("exile")])


# --- Tokens and permanents ---

def create_token(game, line):
    """With `ability`, that step of the effect follows, with the tokens as what was chosen."""
    face = {"name": line["name"], "manaCost": None, "oracleText": "", "supertypes": [], "types": line["types"],
            "subtypes": line.get("subtypes", []), "colors": line.get("colors", []),
            "power": {"value": line["power"]}, "toughness": {"value": line["toughness"]}}
    data = {"name": line["name"], "layout": "token", "manaValue": 0, "keywords": line.get("keywords", []),
            "colorIdentity": [], "faces": [face]}
    tokens = [game.state.add_token(line["player"], data) for _ in range(line.get("count", 1))]
    for new in tokens:
        game.happened("enter-battlefield", object=new.id, card=new.key, player=line["player"], to="battlefield")
    if "ability" in line:
        yield from then(game, line, chosen=[{"object": new.id} for new in tokens])


def cease(game, line):
    obj = game.state.objects.get(line["object"])
    if obj:
        game.happened("cease", object=obj.id, card=obj.key)
        game.state.remove(obj)


def phase_out(game, line):
    """Whatever is attached to one of these `objects` goes with it, and comes back with it (rule 702.26g)."""
    state = game.state
    going = {id: {"by": game.look(state.objects[id])["controller"]} for id in line.get("objects") or []
             if id in state.zone("battlefield")}
    found = list(going)
    while found:
        found = [obj.id for obj in state.permanents() if obj.host and obj.host.get("object") in found]
        going.update({id: {"with": state.objects[id].host["object"]} for id in found})
    seen = {id: {**game.picture_of(state.objects[id]), "left": True} for id in going}
    for id, how in going.items():
        obj = state.objects[id]
        state.last_known[id], obj.phased = seen[id], how
        state.phase(obj, "phased-out")
        game.happened("phase-out", object=id, card=obj.key)


def phase_in(game, line):
    """Everything that phased out under this player's control, or that of a player who has since lost."""
    state = game.state
    away = [state.objects[id] for id in state.zone("phased-out")]
    back = [obj for obj in away if (by := obj.phased.get("by")) is not None and (by == line["player"] or state.players[by].lost)]
    for obj in back:  # this grows as it finds what is attached to them
        back += [other for other in away if other.phased.get("with") == obj.id]
    # What it left with may have gone from the game, along with its owner.
    back += [obj for obj in away if "with" in obj.phased and obj.phased["with"] not in state.objects]
    for obj in back:
        obj.phased = None
        state.phase(obj, "battlefield")
        game.happened("phase-in", object=obj.id, card=obj.key)
    if back:
        game._draw_picture()
        for obj in back:
            obj.ready = game.look(obj)["controller"] == state.active


def transform(game, line):
    """Turns a card over, if its other side is a permanent (rule 701.27)."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "battlefield" or obj.card.data["layout"] not in ("transform", "modal_dfc"):
        return
    if {"Instant", "Sorcery"} & set(obj.card.data["faces"][1 - obj.face]["types"]):
        return
    obj.face, obj.timestamp = 1 - obj.face, game.state.next_timestamp()  # rule 613.7g
    game.happened("transform", object=obj.id, card=obj.key)


def level_up(game, line):
    obj = game.state.objects.get(line["object"])
    if obj and obj.level < line["amount"]:
        obj.level = line["amount"]
        game.happened("level-up", object=obj.id, card=obj.key, amount=obj.level)


# --- Turns ---

def extra_turn(game, line):
    game.state.extra_turns.append(line["player"])
    game.happened("extra-turn", player=line["player"])


def skip(game, line):
    """The player skips their next `step`: "turn", "combat" for the whole phase, or one step such as "draw"."""
    game.state.skips[line["player"], line["step"]] += 1


def extra_phase(game, line):
    """An extra "combat" or "main-2" phase after this one (rule 500.8)."""
    from .game import PHASES  # game.py imports this file
    steps, now = game.state.steps, PHASES[game.state.step]
    at = next((i for i, step in enumerate(steps) if PHASES[step] != now or step == "begin-combat"), len(steps))
    steps[at:at] = [step for step, phase in PHASES.items() if phase == line["step"]]


def end_the_turn(game, line):
    """Exiles the stack, forgets waiting triggers, and goes straight to cleanup (rule 724.1)."""
    state = game.state
    state.pending, state.steps, state.ending = [], ["cleanup"], True
    lines = []
    for id in list(state.zone("stack")):
        if state.objects[id].card:
            lines.append({"action": "move", "object": id, "to": "exile"})
        else:
            state.remove(state.objects[id])
    return lines


HANDLERS = {fn.__name__.replace("_", "-"): fn for fn in (
    move, attach, unattach, destroy, sacrifice, draw, draw_card, tap, untap, add_mana, gain_life, lose_life, damage, add_counters,
    choose_protector, keep_one_legend, offer_command_zone, end_turn, lose_game, win_game, add_poison, counter, copy, new_targets, cast, then, choose, choose_color,
    offer, offer_each, shuffle, search, dig, scry, surveil, to_library, exile_top, create_token, cease, phase_out, phase_in, transform, level_up, extra_turn, skip, extra_phase,
    end_the_turn)}
