"""Carries out to-do lines. This is the only code that changes the game once play has begun.

A handler makes its change, reports it with game.happened, and may return more lines to plan next.
One that needs a player's choice is a generator, like the engine itself.
"""
import itertools
from collections import Counter
from copy import deepcopy

from ..importer.deck import card_key
from . import announce, attachments, combat
from .checks import can_protect, day_and_night, dungeon_of, ways_on
from .state import face_key, is_room, prepare_spell
from .wording import CHOICES, words_in

TWO_FACED = {"transform", "modal_dfc", "meld", "double_faced_token"}
KINDS = ("types", "subtypes", "supertypes", "colors")


def move(game, line):
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return  # it has already left, so nothing can move it
    if line["to"] == "battlefield" and line.get("face", 0) >= len(obj.card.data["faces"]):
        return  # it has no other side to enter with (rule 712.14a)
    origin = obj.zone
    if obj.card and obj.card.token and origin not in ("battlefield", "stack") and line["to"] != "stack":
        return  # a token that has left can't go anywhere else (rule 111.8)
    how_cast = obj.how_cast() if origin == "stack" else {}
    copied = game.arriving(obj, line) if line["to"] == "battlefield" and line.get("copy") in game.state.objects else None
    if origin == "battlefield":
        game.departed[obj.id] = game.state.last_known[obj.id] = {**game.picture_of(obj), "left": True}
    below = float("inf") if line.get("bottom") else line.get("position", 1) - 1
    new = game.state.move(obj, line["to"], line.get("controller"), game.side(obj, line), below)
    new.tapped = line.get("tapped", False)
    if line["to"] in ("battlefield", "stack") and line.get("face-down"):
        new.down = line["face-down"] if isinstance(line["face-down"], str) else "effect"
    if line["to"] == "battlefield":
        new.entered = game.state.turn
        new.cast, new.host, new.color, new.kind = how_cast, attachments.host_in(line), line.get("color"), line.get("chosen-type")
        new.value = line.get("chosen-value")
        new.granted = [*new.granted, *(["haste"] if line.get("haste") else [])]
        new.copies, new.bestowed = [{"data": copied, "duration": game.copies_for(obj, line), "player": new.controller}] if copied else [], obj.bestowed
        if origin == "stack":  # what changed the spell still changes the permanent it becomes (rule 400.7a)
            new.words = obj.words
            game.learn_words(new)
        if attack := obj.choices.get("attacks"):
            new.tapped = True
            combat.join(game, new, attack)
        if is_room(new.data) and obj.choices.get("from"):  # the half that was cast is unlocked (rule 709.5d)
            new.doors = (obj.face,)
        _enter_prepared(game, new)
        for kind, name in (("Planeswalker", "loyalty"), ("Battle", "defense")):
            if kind in new.printed["types"]:
                new.counters[name] = (new.printed.get(name) or {}).get("value") or 0
    if line["to"] in ("battlefield", "exile"):
        new.counters.update(line.get("counters", {}))
    if line["to"] == "exile":
        new.face_down = line.get("face-down", False)
        new.suspended = line.get("suspend", False)
    if line["to"] == "graveyard" and origin == "hand":
        new.discarded = game.state.turn
    game.happened("enter-battlefield" if line["to"] == "battlefield" else "move", object=new.id, was=obj.id,
                  card=new.key, player=obj.card.owner, **{"from": origin, "to": line["to"]},
                  **({"types": obj.printed["types"]} if origin in ("graveyard", "library", "hand") or line["to"] == "graveyard" else {}))
    if line["to"] == "battlefield" and line.get("counters"):
        game.happened("add-counters", object=new.id, counters=dict(line["counters"]), by=line.get("controller", obj.card.owner))  # rule 122.6
        _reach_chapters(game, new, 0)
    if new.doors:
        _report_unlocked(game, new, new.doors, new.controller)
    if new.host:
        attachments.report(game, "attach", new)


def unlock(game, line):
    """Unlocks a door of a Room: the one numbered `face`, or one that the player chooses (rule 709.5f)."""
    yield from _use_door(game, line, locked=True)


def lock_or_unlock(game, line):
    """The player picks a door of a Room, which is locked if it was unlocked, and unlocked if it was locked."""
    yield from _use_door(game, line)


def _use_door(game, line, locked=False):
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "battlefield" or not is_room(obj.data):
        return
    doors = [n for n in (0, 1) if n == line.get("face", n) and not (locked and n in obj.doors)]
    if not doors:
        return
    number = doors[0]
    if len(doors) > 1:
        options = [(("Lock " if n in obj.doors else "Unlock ") + obj.data["faces"][n]["name"], {"face": n}) for n in doors]
        number = (yield from game.ask(line["player"], "door", "Which door?", options))["face"]
    if number in obj.doors:
        obj.doors = tuple(n for n in obj.doors if n != number)
        game.happened("lock", object=obj.id, player=line["player"])
    else:
        obj.doors = tuple(sorted((*obj.doors, number)))
        _report_unlocked(game, obj, [number], line["player"])


def _report_unlocked(game, obj, doors, player):
    for number in doors:
        game.happened("unlock", object=obj.id, card=card_key(obj.data["faces"][number]["name"]), player=player)
    if len(obj.doors) == 2:  # it has just got the last one (rule 709.5i)
        game.happened("fully-unlock", object=obj.id, player=player)


def _enter_prepared(game, obj):
    if game.rules.stated("enters-prepared", obj.key):
        prepare(game, {"object": obj.id})


def prepare(game, line):
    """Puts a copy of this permanent's spell in exile, for its controller to cast. Nothing happens if it has no such spell or
    is already prepared (rule 723.3)."""
    obj = game.state.objects.get(line["object"])
    if obj and obj.zone == "battlefield" and obj.prepared is None and (data := prepare_spell(obj.data)):
        obj.prepared = game.state.add_token(obj.controller, data, "exile", face=1).id
        game.happened("prepare", object=obj.id)


def unprepare(game, line):
    obj = game.state.objects.get(line["object"])
    if obj and obj.prepared is not None:
        obj.prepared = None
        game.happened("unprepare", object=obj.id)


def attach(game, line):
    """Moves an Aura or Equipment onto `host` or `host-player`. If it can't go there, it stays put (rule 701.3)."""
    obj, host = game.state.objects.get(line["object"]), attachments.host_in(line)
    if obj is None or obj.zone != "battlefield" or obj.host == host or host not in attachments.possible_hosts(game, [obj])[0]:
        return
    _come_off(game, obj)
    obj.host, obj.timestamp = host, game.state.next_timestamp()  # rule 613.7e
    attachments.report(game, "attach", obj)


def unattach(game, line):
    """Nothing is bestowed once it has come off (rule 702.103f)."""
    obj = game.state.objects.get(line["object"])
    if obj:
        _come_off(game, obj)
        obj.bestowed = False


def _come_off(game, obj):
    if obj.host:
        attachments.report(game, "unattach", obj)
        obj.host = None


def regenerate(game, line):
    """The next time this permanent would be destroyed this turn, it regenerates instead (rule 701.19a)."""
    if line["object"] in game.state.zone("battlefield"):
        game.state.objects[line["object"]].shields += 1


def destroy(game, line):
    """With `regenerate` false, it can't be regenerated (rule 701.19c)."""
    if line["object"] in game.state.zone("battlefield"):
        obj = game.state.objects[line["object"]]
        if obj.shields and line.get("regenerate", True):
            obj.shields, obj.damage, obj.deathtouched = obj.shields - 1, 0, False
            if obj.id in game.fighters:
                game.state.out_of_combat.add(obj.id)
            game.happened("regenerate", object=obj.id)
            return [{"action": "tap", "object": obj.id}]
        if umbras := [aura for aura in game.state.permanents() if aura.host == {"object": obj.id} and "umbra-armor" in game.look(aura)["keywords"]]:
            aura = umbras[0]  # rule 702.89a
            if len(umbras) > 1:
                pick = yield from game.ask(game.look(obj)["controller"], "umbra", "Destroy which Aura instead?",
                                           [(f"{game.name(a.id)} #{a.id}", {"object": a.id}) for a in umbras])
                aura = game.state.objects[pick["object"]]
            obj.damage, obj.deathtouched = 0, False
            return [{"action": "destroy", "object": aura.id}]
        game.happened("destroy", object=line["object"])
        return [{"action": "move", "object": line["object"], "to": "graveyard"}]


def sacrifice(game, line):
    if line["object"] in game.state.zone("battlefield"):
        game.happened("sacrifice", object=line["object"])
        return [{"action": "move", "object": line["object"], "to": "graveyard"}]


def exploit(game, line):
    """Says that this has exploited a creature, which is sacrificed by a line of its own (rule 702.110b)."""
    game.happened("exploit", object=line["object"])


def become(game, line):
    """Says that this is now `tag`: monstrous or renowned. Rules keep a note of it."""
    game.happened("become", object=line["object"], tag=line["tag"])


def proliferated(game, line):
    game.happened("proliferate", player=line["player"])


def draw(game, line, drawn=False):
    # Cards are drawn one at a time (rule 121.2), so each draw can be replaced or noticed on its own.
    for n in range(line["count"]):
        yield from game.carry_out([{"action": "draw-card", "player": line["player"]}], drawn=drawn or n > 0)


def draw_card(game, line):
    player = line["player"]
    library = game.state.library(player)
    if not library:
        game.state.players[player].drew_from_empty = True
        game.happened("draw-from-empty", player=player)
        return
    new = game.state.move(game.state.objects[library[-1]], "hand")
    new.drawn = game.state.turn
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
    if not line.get("mana"):
        return  # for each of nothing
    player = game.state.players[line["player"]]
    player.pool += line["mana"]
    if line.get("duration") == "combat":
        player.kept.update(line["mana"])
    elif line.get("duration") == "turn":
        player.kept_all_turn.update(line["mana"])
    if "rider" in line:
        player.riders += [(mana, line["rider"], line["source"]) for mana in line["mana"]]
    game.happened("add-mana", player=line["player"], mana=line["mana"], source=line.get("source"), ability=line.get("ability"))


def add_mana_of(game, line):
    """This `count` of mana, each of which is one of `mana` that the player picks."""
    if line["count"] < 1:
        return
    mixes = list(itertools.combinations_with_replacement(line["mana"], line["count"]))
    picked = yield from game.ask(line["player"], "mana", "Which mana?", [
        ("Add " + "".join(mix), {"mana": list(mix)}) for mix in mixes])
    return [{"action": "add-mana", "player": line["player"], "mana": picked["mana"], "duration": line.get("duration"), **{k: line[k] for k in ("source", "ability") if k in line}}]


def gain_life(game, line):
    if line["amount"] == 0:
        return  # nothing happens (rule 119.9)
    game.state.players[line["player"]].life += line["amount"]
    game.happened("gain-life", player=line["player"], amount=line["amount"])


def lose_life(game, line):
    if line["amount"] == 0:
        return
    game.state.players[line["player"]].life -= line["amount"]
    game.happened("lose-life", player=line["player"], amount=line["amount"])


def damage(game, line):
    """Damage from `source` to a `player` or an `object`. Set `combat` for combat damage."""
    source = game.state.objects.get(line.get("source"))
    seen = game.look(source) if source and source.zone == "battlefield" else game.state.last_known.get(line.get("source")) or {"keywords": []}
    keywords = seen["keywords"]
    event = {name: line[name] for name in ("player", "object") if name in line}
    if "player" in line:
        if line.get("combat") and source and source.card.commander:
            game.state.players[line["player"]].commander_damage[source.card.id] += line["amount"]
        poison = line["amount"] * ("infect" in keywords)  # rule 120.3b
        follow = [] if poison else [{"action": "lose-life", "player": line["player"], "amount": line["amount"]}]
        if line.get("combat"):
            poison += sum(int(word[6:]) for word in keywords if word.startswith("toxic-"))  # rule 120.3g
        if poison:
            follow.append({"action": "add-poison", "player": line["player"], "amount": poison})
    else:
        obj = game.state.objects.get(line["object"])
        if obj is None or obj.zone != "battlefield":
            return
        types, follow = game.look(obj)["types"], []
        event["excess"] = _excess(game, obj, line["amount"], "deathtouch" in keywords)
        if "Creature" in types:
            if {"infect", "wither"} & set(keywords):  # rule 120.3d
                follow.append({"action": "add-counters", "object": obj.id, "counters": {"-1/-1": line["amount"]}})
            else:
                obj.damage += line["amount"]
            obj.deathtouched = obj.deathtouched or "deathtouch" in keywords
        for kind, name in (("Planeswalker", "loyalty"), ("Battle", "defense")):  # rules 120.3c and 120.3h
            if kind in types:
                follow.append({"action": "add-counters", "object": obj.id, "counters": {name: -line["amount"]}})
    if "lifelink" in keywords:
        follow.append({"action": "gain-life", "player": seen["controller"], "amount": line["amount"]})
    game.happened("damage", source=line.get("source"), amount=line["amount"], combat=line.get("combat", False), by=seen.get("controller"), **event)
    return follow


def _excess(game, obj, amount, deadly):
    """How much of this damage is more than lethal (rule 120.10). All but 1 is if the source has deathtouch (rule 702.2c)."""
    seen, enough = game.look(obj), []
    if "Creature" in seen["types"]:
        left = max(seen["toughness"] - obj.damage, 0)
        enough.append(min(left, 1) if deadly else left)
    enough += [obj.counters[name] for kind, name in (("Planeswalker", "loyalty"), ("Battle", "defense")) if kind in seen["types"]]
    return max([amount - n for n in enough] + [0])


def add_counters(game, line):
    """A negative number removes that many, or as many as there are."""
    obj = game.state.objects.get(line["object"])
    if obj:
        changes = {name: max(n, -obj.counters[name]) for name, n in line["counters"].items()}
        if any(changes.values()):
            before = obj.counters["lore"]
            obj.counters.update(changes)
            game.happened("add-counters", object=obj.id, counters=changes, by=game.resolving.get("controller", obj.controller))
            _reach_chapters(game, obj, before)


def remove_counters(game, line):
    """The player removes up to `count` counters of any kinds from this, one at a time."""
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return
    left, taken = Counter({name: n for name, n in obj.counters.items() if n > 0}), Counter()
    while left.total() and taken.total() < line["count"]:
        pick = yield from game.ask(line["player"], "counter", f"Remove which counter from {game.name(obj.id)}?", [
            *((name, {"counter": name}) for name in sorted(left) if left[name]), ("No more", {"counter": None})])
        if pick["counter"] is None:
            break
        left[pick["counter"]] -= 1
        taken[pick["counter"]] += 1
    if taken:
        return [{"action": "add-counters", "object": obj.id, "counters": {name: -n for name, n in taken.items()}}]


def _reach_chapters(game, obj, before):
    """Says which chapters of a Saga the counters just put on it have reached (rule 715.2b)."""
    after = obj.counters["lore"]
    first = before + 1
    if obj.entered == game.state.turn and game.rules.stated("read-ahead", obj.key):
        first = max(first, after)  # chapters skipped on the turn it enters don't happen (rule 702.155a)
    if game.rules.stated("chapter", obj.key):
        for number in range(first, after + 1):
            game.happened("chapter", object=obj.id, nth=number)


def choose_protector(game, line):
    """A player who may be, as its controller picks. If there is none, it goes to the graveyard (rules 704.5x and y)."""
    obj = game.state.objects.get(line["object"])
    if obj is None:
        return
    players = [p for p in game.state.turn_order(line["player"]) if can_protect(game.look(obj), p)]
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
        obj.damage, obj.deathtouched, obj.shields = 0, False, 0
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
            if obj.down:  # everyone sees what it was (rule 708.9)
                obj.down = None
                game.happened("reveal", player=loser, object=obj.id, card=obj.key)
            state.remove(obj)
    state.pending = [t for t in state.pending if t["controller"] != loser]
    lines = [{"action": "move", "object": obj.id, "to": "exile"} for obj in controlled if obj.id in state.objects]
    if state.initiative == loser and (left := state.turn_order()):  # rule 727.4
        lines.append({"action": "take-initiative", "player": left[0]})
    if state.monarch == loser and (left := state.turn_order()):  # rule 724.4
        lines.append({"action": "become-monarch", "player": left[0]})
    return lines


def win_game(game, line):
    """The game ends at once (rule 104.1)."""
    game.state.winner = line["player"]
    game.happened("win-game", player=line["player"])


def draw_game(game, line):
    game.state.drawn = True
    game.happened("draw-game", reason=line.get("reason"))


def add_poison(game, line):
    game.state.players[line["player"]].poison += line["amount"]
    game.happened("add-poison", player=line["player"], amount=line["amount"])


def add_experience(game, line):
    game.state.players[line["player"]].experience += line["amount"]
    game.happened("add-experience", player=line["player"], amount=line["amount"])


def add_rad(game, line):
    """A negative number removes that many, or as many as there are."""
    player = game.state.players[line["player"]]
    player.rad = max(player.rad + line["amount"], 0)
    game.happened("add-rad", player=line["player"], amount=line["amount"])


# --- The stack ---

# --- Speed, dungeons, the initiative and sectors ---

def gain_speed(game, line):
    game.state.players[line["player"]].speed += line["amount"]
    game.happened("gain-speed", player=line["player"], amount=line["amount"])


def venture(game, line):
    """Moves the player's venture marker to the next room, or into a new dungeon if they are in none, or in the last room of
    one (rules 701.49a to d). With `to` undercity, a new dungeon is that one, and otherwise it can't be."""
    player = line["player"]
    if game.state.players[player].lost:
        return
    dungeon = dungeon_of(game, player)
    if dungeon and not ways_on(game, dungeon):
        complete_dungeon(game, line)
        dungeon = None
    if dungeon:
        rooms = {room["number"]: room["name"] for room in game.rules.stated("room", dungeon.key)}
        ways = [(rooms[n], {"room": n}) for n in ways_on(game, dungeon)]
        to = ways[0][1] if len(ways) == 1 else (yield from game.ask(player, "venture", "Which room do you go to?", ways))
        dungeon.room = to["room"]
    else:
        found = sorted((d["name"], {"key": d["key"]}) for d in game.rules.stated("dungeon") if (
            d["key"] == line["to"] if "to" in line else not d.get("quality")))
        to = found[0][1] if len(found) == 1 else (yield from game.ask(player, "venture", "Which dungeon do you enter?", found))
        name = next(name for name, choice in found if choice == to)
        face = {"name": name, "manaCost": None, "oracleText": "", "supertypes": [], "types": ["Dungeon"], "subtypes": [], "colors": []}
        dungeon = game.state.add_card(player, to["key"], {
            "name": name, "layout": "dungeon", "manaValue": 0, "keywords": [], "colorIdentity": [], "faces": [face]}, "command")
        dungeon.room = 1
    game.happened("enter-room", object=dungeon.id, card=dungeon.key, player=player, nth=dungeon.room)


def complete_dungeon(game, line):
    """Removes the player's dungeon from the game, which completes it (rule 309.7)."""
    if dungeon := dungeon_of(game, line["player"]):
        game.state.remove(dungeon)
        completed = game.state.players[line["player"]].completed
        completed += [dungeon.key] * (dungeon.key not in completed)
        game.happened("complete-dungeon", player=line["player"], card=dungeon.key)


def become_monarch(game, line):
    if not game.state.players[line["player"]].lost:
        game.state.monarch = line["player"]
        game.happened("become-monarch", player=line["player"])


def take_initiative(game, line):
    """A player who already has it takes it again (rule 727.5)."""
    if not game.state.players[line["player"]].lost:
        game.state.initiative = line["player"]
        game.happened("take-initiative", player=line["player"])


def assign_sectors(game, line):
    """The controller of each of these creatures picks a sector for it."""
    for id in line["objects"]:
        obj = game.state.objects.get(id)
        if obj and obj.zone == "battlefield":
            obj.sector = yield from _ask_sector(game, game.look(obj)["controller"], f"Which sector is {game.name(id)} #{id} in?")
            game.happened("assign-sector", object=id)


def choose_sector(game, line):
    yield from then(game, line, sector=(yield from _ask_sector(game, line["player"], "Choose a sector.")))


def _ask_sector(game, player, prompt):
    return (yield from game.ask(player, "sector", prompt, [(name, {"sector": name}) for name in ("alpha", "beta", "gamma")]))["sector"]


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
    obj = game.state.objects.get(line["object"]) or game.state.gone.get(line["object"])  # as it last was (rule 608.2h)
    if obj is None or obj.zone != "stack":
        return
    if obj.card:
        new = game.state.add_token(line["player"], obj.data if obj.down else obj.card.data, "stack", face=obj.face)
    else:
        new = game.state.add_ability(line["player"], dict(obj.ability))
    new.choices, new.bestowed = {**deepcopy(obj.choices), "from": None, "spent": 0}, obj.bestowed  # it wasn't cast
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
    With `face`, it is cast as that side. An object the same effect has just exiled may be named by its old ID.
    With `count`, up to that many of them are cast, one after another. With `play`, a land may be played instead. With `pays`, its
    costs are paid. `otherwise` is the step that follows if nothing was cast."""
    for n in range(line.get("count", 1)):
        if not (yield from _cast_one(game, line)):
            if n == 0 and "otherwise" in line:
                yield from then(game, {"ability": line["otherwise"]})
            return


def _cast_one(game, line):
    state, player = game.state, line["player"]
    if state.players[player].lost:
        return
    cards = [state.became.get(line["object"], line["object"])] if "object" in line else line.get("objects") or state.zone("hand", player)
    actions = [a for a in game.find_actions(player, free=[state.objects[id] for id in cards if id in state.objects],
                                            face=line.get("face"), land=line.get("play", False), paying=line.get("pays", False))
               if _is_any(game, obj := state.objects[a["object"]], face := obj.card.data["faces"][a["face"]], line)
               and ("amount" not in line or face["manaCost"]["manaValue"] <= line["amount"])]
    if not actions:
        return
    verb = "play" if line.get("play") else "cast"
    options = [(game.label(a), a) for a in actions] + [(f"Don't {verb}", {"action": "decline"})]
    action = yield from game.ask(player, "cast", f"{verb.capitalize()} {'it' if line.get('play') else 'a spell'}{'' if line.get('pays') else ' without paying its mana cost'}?", options)
    if action["action"] == "play-land":
        yield from game.play_land(action)
    elif action["action"] == "cast":
        yield from game.cast({**action, "exile": line.get("exile", False),
                              "granted": ["haste"] if line.get("haste") else []})
    return action["action"] != "decline"


def cast_copy(game, line):
    """Copies a card where it is, and lets a player cast the copy without paying its mana cost (rule 707.12)."""
    obj = game.state.objects.get(line["object"])
    if obj and obj.card:
        copy = game.state.add_token(line["player"], obj.card.data, obj.zone)
        yield from _cast_one(game, {"player": line["player"], "object": copy.id})
        if copy.id in game.state.objects:
            game.state.remove(copy)


def _is_any(game, obj, face, line):
    """Whether this side of a card has one of the line's types, one of its subtypes, and so on, and no type in `without`."""
    face = {**face, "subtypes": game.kinds_of(obj, face)}
    if "either" in line:
        has = {kind for field in KINDS for kind in face[field]}
        if not any(set(words.split()) <= has for words in " ".join(line["either"]).split(" or ")):
            return False
    return all(set(line[field]) & set(face[field]) for field in KINDS if field in line) \
        and not set(line.get("without") or []) & set(face["types"]) \
        and all(face.get(size) and (face[size]["value"] or 0) <= line[size] for size in ("power", "toughness") if size in line)


def _fits(game, id, line):
    """The same for a card, which must also have a mana value of at most the line's `amount`."""
    obj = game.state.objects[id]
    return _is_any(game, obj, obj.printed, line) and line.get("name") in (None, *obj.printed["name"].split(" // ")) and obj.mana_value <= line.get("amount", float("inf")) \
        and line.get("exact") in (None, obj.mana_value)


# --- Choices made while something resolves. Each one ends by running the rules for a further step of the effect. ---

def then(game, line, **found):
    """The next step of what is resolving. Rules match it as `resolving` with this line's `ability`."""
    yield from game.follow_rules({**game.resolving, "ability": line["ability"], **found})


def choose_together(game, lines):
    """Each of these players chooses, and then the next step runs once with everything chosen."""
    chosen = []
    for line in lines:
        chosen += yield from choose(game, line)
    yield from then(game, lines[0], chosen=chosen)


def choose(game, line):
    """Between `least` and `count` of these `objects`, or of whatever rules say may be picked for this line's `ability`.
    With `from` hand, they are the cards there of the line's types, and with command, the player's commanders there. Not targets."""
    player = line["player"]
    if game.state.players[player].lost:
        return []
    if "objects" in line:
        left = [{"object": id} for id in line["objects"] if id in game.state.objects]
    elif line.get("from") == "hand":
        left = [{"object": id} for id in game.state.zone("hand", player) if _fits(game, id, line)
                and (not line.get("drawn") or game.state.objects[id].drawn == game.state.turn)]
    elif line.get("from") == "command":
        left = [{"object": id} for id in game.state.zone("command", player) if game.state.objects[id].card.commander]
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
    return chosen


def choose_color(game, line):
    yield from then(game, line, color=(yield from game.ask_color(line["player"])))


def choose_type(game, line):
    yield from then(game, line, **{"chosen-type": (yield from game.ask_creature_type(line["player"]))})


def offer(game, line):
    """ "You may", with or without a price: mana, or objects as in `pay-with`. Runs `ability` if they accept and `otherwise`
    if they don't or can't, with these `objects`, if any, as what was chosen."""
    player, accepted, found = line["player"], False, {}
    reason = line.get("reason", "Do it?")
    if "objects" in line:
        found["chosen"] = [{"object": id} for id in line["objects"]]
        reason += f" ({', '.join(game.name(id) for id in line['objects'] if id in game.state.objects)})"
    if not game.state.players[player].lost:
        action = {"action": "offer", "player": player, "object": None}
        cost, objects = line.get("cost", []), []
        if "pay-with" in line:
            action.update({"object": game.resolving.get("source"), "pay-with": line["pay-with"]})
            objects, = announce._object_costs(game, [action])
        if cost or objects:
            game.find_actions(player, free=[])
            if line.get("waterbend"):
                for obj in game.state.permanents():
                    seen = game.look(obj)
                    helps = {"Artifact", "Creature"} & set(seen["types"])
                    if helps and seen["controller"] == player and not obj.tapped:
                        game.sources.setdefault(obj.id, []).append(
                            {"action": "waterbend", "object": obj.id, "adds": [["waterbend"]]})
        ways = announce.ways_to_pay(game, action, cost, objects) if cost or objects else [None]
        if ways and all(len(part.options) >= part.missing(0) for part in objects):
            label = f"Pay {announce._cost_text(cost)}" if cost else line.get("yes", "Yes")
            answer = yield from game.ask(player, "offer", reason, [
                (label, {"accept": True}), (line.get("no", "Don't"), {"accept": False})])
            accepted = answer["accept"]
            if accepted and (cost or objects):
                payment = ways[0]
                if objects:
                    payment = yield from announce._choose_objects(game, action, cost, objects, 0, announce._price(payment))
                    found["paid-with"] = [id for part in objects for id in part.chosen]
                yield from game.pay(player, {**payment, "objects": announce._objects(objects)})
    if step := line.get("ability") if accepted else line.get("otherwise"):
        yield from then(game, {"ability": step}, asked=player, **found)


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

def take_top(game, line):
    """Puts the top `count` cards into the player's hand. That isn't drawing them."""
    return [{"action": "move", "object": id, "to": "hand"} for id in game.state.library(line["player"])[::-1][:line["count"]]]


def shuffle(game, line):
    """With `from` hand or graveyard, that goes into the library first."""
    if "from" in line:
        yield from game.carry_out([{"action": "move", "object": id, "to": "library"} for id in game.state.zone(line["from"], line["player"])])
    game.random.shuffle(game.state.library(line["player"]))
    game.happened("shuffle", player=line["player"])


def _reveal(game, player, ids):
    for id in ids:
        game.happened("reveal", player=player, object=id, card=game.state.objects[id].key)


def search(game, line):
    """For up to `count` cards with this `name` and these `types`, `subtypes` and `supertypes`, which go to `to`. Then shuffles, unless
    `shuffle` is false. Cards that go to the library go on top of it once it is shuffled. With `rest`, only the first card
    goes to `to`, and the others go there. With `only` as well, those of this type go to `to` and the others there.
    With `from` either, it is of the graveyard and, if the player likes, the library, which is shuffled only then.
    With `whose`, it is that player's library. With `reveals` they are shown to everyone. With `unalike`, one of that many cards with
    different names goes to `to`, at random, and the rest stay."""
    state, player, chosen = game.state, line["player"], []
    owner = line.get("whose", player)
    if state.players[player].lost:
        return
    game.happened("search", player=player)
    buried, library = [], True
    if line.get("from") == "either" and (buried := [id for id in state.zone("graveyard", player) if _fits(game, id, line)]):
        library = (yield from game.ask(player, "search", "Search where?", [
            ("Search your library too", {"library": True}), ("Search only your graveyard", {"library": False})]))["library"]
    while len(chosen) < line["count"]:
        names = {}
        for id in [*buried, *(state.library(owner) if library else [])]:
            if id not in chosen and _fits(game, id, line):
                names.setdefault(game.name(id) + " (graveyard)" * (id in buried), id)
        options = [(name, {"object": id}) for name, id in sorted(names.items())]
        if not options or any(kind in line for kind in (*KINDS, "name", "without", "amount", "exact", "power", "either")) or line["count"] > 1:
            options.append(("Find nothing", {}))  # allowed when the cards are described (rule 701.23b)
        pick = yield from game.ask(player, "search", "Search your library." if owner == player else f"Search player {owner}'s library.", options)
        if not pick:
            break
        chosen.append(pick["object"])
    if line.get("reveals"):
        _reveal(game, player, chosen)
    if "unalike" in line:
        unalike = len({state.objects[id].printed["name"] for id in chosen}) == len(chosen) == line["unalike"]
        chosen = [game.random.choice(chosen)] if unalike else []
    moves = [{"action": "move", "object": id, "to": line["to"], "controller": player,
              "tapped": line.get("tapped", False)} for id in chosen]
    if "only" in line:
        for move in moves:
            if line["only"] not in state.objects[move["object"]].printed["types"]:
                move.update({"to": line["rest"], "tapped": False})
    elif "rest" in line:
        moves[1:] = [{"action": "move", "object": id, "to": line["rest"]} for id in chosen[1:]]
    if line["to"] == "library":
        yield from game.carry_out([{"action": "shuffle", "player": owner}])
        return moves
    yield from game.carry_out(moves)
    if library and line.get("shuffle", True):
        return [{"action": "shuffle", "player": owner}]


def dig(game, line):
    """Looks at the top `count` cards. The player may put up to `most` of them (one, if not given) with these `types`, and a
    mana value of at most `amount`, into `to`, and must take `least`. The rest go to `rest`: the graveyard, the hand, the bottom of the
    library in a random order, or the top or bottom in the order the player picks, as "top" or "bottom-ordered". With
    `counters`, those taken enter with them. With `one-each`, no more than one is taken for each of the types. With `ability`,
    they are exiled face down, which only this player sees, and that step follows with them as the cards chosen.
    With `whose`, it is that player's library, and those that go back to it go on top. `reveals` is all if everyone sees every
    card, and taken if they see those that the player takes."""
    state, player, taken = game.state, line["player"], []
    owner = line.get("whose", player)
    if state.players[player].lost:
        return
    seen = state.library(owner)[::-1][:line["count"]]
    shown = ", ".join(game.name(id) for id in seen)
    game.happened("dig", player=player, amount=len(seen))
    if line.get("reveals") == "all":
        _reveal(game, player, seen)
    while len(taken) < line.get("most", 1):
        fits = [id for id in seen if id not in taken and _fits(game, id, line)
                and (not line.get("one-each") or _one_for_each(game, [*taken, id], line["types"]))]
        if not fits:
            break
        options = [(game.name(id), {"object": id}) for id in fits]
        if len(taken) >= line.get("least", 0):
            options.append(("Take nothing" if not taken else "No more", {}))
        prompt = "Put it on the bottom?" if line.get("bottom") else "Take one?"
        pick = yield from game.ask(player, "dig", f"You see {shown}. {prompt}", options)
        if not pick:
            break
        taken.append(pick["object"])
        if line.get("reveals") == "taken":
            _reveal(game, player, [pick["object"]])
    if taken:
        yield from game.carry_out([{"action": "move", "object": id, "to": line["to"], "controller": player, **({"face-down": line["face-down"]} if "face-down" in line else {}),
                                    "tapped": line.get("tapped", False), "counters": line.get("counters", {}), "bottom": line.get("bottom", False)} for id in taken])
    if "ability" in line:
        hidden = [new for id in taken if (new := state.became.get(id)) in state.zone("exile")]
        for id in hidden:
            state.objects[id].face_down = True
        yield from then(game, line, chosen=[{"object": id} for id in hidden])
    library = state.library(owner)
    seen = [id for id in seen if id in library and id not in taken]
    if line["rest"] in ("graveyard", "hand"):
        return [{"action": "move", "object": id, "to": line["rest"]} for id in seen]
    if line["rest"] == "bottom":
        game.random.shuffle(seen)
    elif len(seen) > 1:
        seen = (yield from _in_order(game, player, seen))
    left = [id for id in library if id not in seen]
    library[:] = left + seen[::-1] if line["rest"] == "top" else seen[::-1] + left


def _one_for_each(game, cards, types):
    """Whether these cards can each stand for a different one of these types."""
    kinds = [game.state.objects[id].printed["types"] for id in cards]
    return any(all(type in has for type, has in zip(order, kinds)) for order in itertools.permutations(types, len(cards)))


def _in_order(game, player, ids):
    """The player puts these in order, the uppermost first."""
    left, order = list(ids), []
    while left:
        pick = yield from game.ask(player, "order", "Which is next from the top?", [(game.name(id), {"object": id}) for id in left])
        left.remove(pick["object"])
        order.append(pick["object"])
    return order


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
        order = yield from _in_order(game, player, kept)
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
    """Each owner puts their cards among `objects` on the top or bottom of their library, in the order they pick. With `bottom`
    as FALSE, they all go on top."""
    state, moves = game.state, []
    for player in state.turn_order():
        left = [id for id in line.get("objects") or [] if id in state.objects and state.objects[id].card.owner == player]
        while left:
            pick = yield from game.ask(player, "to-library", "Put these in your library, one at a time.", [
                (f"{announce.describe(game, {'object': id})} on {'the bottom' if bottom else 'top'}",
                 {"object": id, "bottom": bottom}) for id in left for bottom in ((False,) if line.get("bottom") is False else (False, True))])
            left.remove(pick["object"])
            moves.append({"action": "move", "to": "library", **pick})
    return moves


def mill(game, line):
    """Puts the top `count` cards into the graveyard."""
    if line["count"] > 0 and game.state.library(line["player"]):
        game.happened("mill", player=line["player"])
    return [{"action": "move", "object": id, "to": "graveyard"} for id in game.state.library(line["player"])[::-1][:line["count"]]]


def discard(game, line):
    """The player picks `count` cards from their hand, or all of them if they have no more than that."""
    player = line["player"]
    left, chosen = list(game.state.zone("hand", player)), []
    if len(left) <= line["count"]:
        left, chosen = [], left
    while left and len(chosen) < line["count"]:
        pick = yield from game.ask(player, "discard", "Discard a card.", [(game.name(id), {"object": id}) for id in left])
        left.remove(pick["object"])
        chosen.append(pick["object"])
    return [{"action": "move", "object": id, "to": "graveyard"} for id in chosen]


def explore(game, line):
    """Reveals the top card of the library of whoever controls this, or last did. A land goes to their hand. Otherwise this gets a
    +1/+1 counter, and the card may go to the graveyard (rule 701.44a)."""
    state, obj = game.state, game.state.objects.get(line["object"])
    here = obj is not None and obj.zone == "battlefield"
    player = (game.look(obj) if here else state.last_known[line["object"]])["controller"]
    found = state.library(player)[-1:]
    _reveal(game, player, found)
    if found and "Land" in state.objects[found[0]].printed["types"]:
        yield from game.carry_out([{"action": "move", "object": found[0], "to": "hand"}])
    else:
        if here:
            yield from game.carry_out([{"action": "add-counters", "object": obj.id, "counters": {"+1/+1": 1}}])
        if found and (yield from game.ask(player, "explore", f"Explore: {game.name(found[0])}", [
                ("Leave it on top", {}), ("Put it into your Graveyard", {"object": found[0]})])):
            yield from game.carry_out([{"action": "move", "object": found[0], "to": "graveyard"}])
    game.happened("explore", object=line["object"], player=player)


def flip(game, line):
    """A coin. Runs `ability` if the player wins the flip and `otherwise` if they lose it (rule 705.2)."""
    won = game.random.random() < 0.5
    game.happened("flip", player=line["player"], tag="wins" if won else "loses")
    if next_step := line.get("ability" if won else "otherwise"):
        yield from then(game, {"ability": next_step})


def take_from_hand(game, line):
    """The hand of the player `whose` is revealed, and `player` picks a card in it with these `types` and so on, which goes to `to`.
    They needn't if `least` is 0."""
    hand = game.state.zone("hand", line["whose"])
    _reveal(game, line["whose"], hand)
    options = [(game.name(id), {"object": id}) for id in hand if _fits(game, id, line)]
    if options:
        if not line.get("least", 1):
            options.append(("None of them", {}))
        pick = yield from game.ask(line["player"], "take-from-hand", "Choose a card.", options)
        if pick:
            return [{"action": "move", "object": pick["object"], "to": line["to"]}]


def exile_top(game, line):
    """Exiles the top `count` cards, then runs `ability` with them as the cards chosen."""
    ids = game.state.library(line["player"])[::-1][:line["count"]]
    yield from game.carry_out([{"action": "move", "object": id, "to": "exile"} for id in ids])
    new = [game.state.became.get(id) for id in ids]
    yield from then(game, line, chosen=[{"object": id} for id in new if id in game.state.zone("exile")])


# --- Tokens and permanents ---

def create_token(game, line):
    """With `ability`, that step of the effect follows, with the tokens as what was chosen. With `copy`, they are copies of
    that permanent or card, except for the types, colors, keywords, power and toughness given, and any supertype in `without`.
    With `host`, they are Auras attached to it, and aren't created if they can't be (rule 303.4)."""
    from .game import token_data  # game.py imports this file
    up = 0
    if "copy" in line:
        id = line["copy"]
        obj = game.state.objects.get(id) or game.state.gone.get(id)  # as it last was (rule 608.2h)
        obj = obj or game.state.objects.get(game.state.became.get(id))  # a card exiled from a graveyard to pay for this
        if obj is None:
            return
        data, up = token_data(obj, line)
        if line.get("halved"):
            seen = game.look(obj) if obj.id in game.state.objects and obj.zone == "battlefield" else game.state.last_known[obj.id]
            for size in ("power", "toughness"):
                data["faces"][up][size] = {"value": (seen[size] + (line["halved"] == "up")) // 2}
    else:
        face = {"name": line["name"], "manaCost": None, "oracleText": "", "supertypes": line.get("supertypes", []), "types": line["types"],
                "subtypes": line.get("subtypes", []), "colors": line.get("colors", []),
                **{size: {"value": line[size]} for size in ("power", "toughness") if size in line}}
        data = {"name": line["name"], "layout": "token", "manaValue": 0, "keywords": line.get("keywords", []),
                "colorIdentity": [], "faces": [face]}
    host = attachments.host_in(line)
    if host and host not in attachments.hosts_of_new(game, card_key(data["name"]), line["player"]):
        return
    tokens = [game.state.add_token(line["player"], data, face=up, tapped=line.get("tapped", False), host=host and dict(host),
                                   entered=game.state.turn)
              for _ in range(line.get("count", 1))]
    for new in tokens:
        new.counters.update(line.get("counters") or {})
        new.granted = [*new.granted, *(["haste"] if line.get("haste") else [])]
        if line.get("attacking"):
            yield from combat.enter_attacking(game, new)
        _enter_prepared(game, new)
        if "Planeswalker" in new.printed["types"] and "copy" in line:
            new.counters["loyalty"] = (new.printed.get("loyalty") or {}).get("value") or 0
        game.happened("enter-battlefield", object=new.id, card=new.key, player=line["player"], to="battlefield")
        if line.get("counters"):
            game.happened("add-counters", object=new.id, counters=dict(line["counters"]))
            _reach_chapters(game, new, 0)
        if host:
            attachments.report(game, "attach", new)
    if "ability" in line:
        yield from then(game, line, chosen=[{"object": new.id} for new in tokens])
    more = []
    for new in tokens:
        if game.rules.stated("read-ahead", new.key):
            more.append({"action": "add-counters", "object": new.id, "counters": {"lore": (yield from game.ask_chapter(line["player"], new.key))}})
    return more


def reveal_until(game, line):
    """Reveals cards from the top until one has these `types` and so on, puts it into the zone `to` and the rest on the bottom
    in a random order. With `attacking`, it enters attacking whatever the player picks. With `count`, it goes no further than that,
    and with `rest` as top, the others stay where they are."""
    seen, found = [], []
    for id in game.state.library(line["player"])[::-1][:line.get("count")]:
        if _fits(game, id, line):
            obj = game.state.objects[id]
            if line.get("attacking") and (attack := (yield from combat.choose_attack(game, obj, line["player"]))):
                obj.choices["attacks"] = attack
            found = [{"action": "move", "object": id, "to": line["to"], **({"tapped": True} if line.get("tapped") else {})}]
            break
        seen.append(id)
    _reveal(game, line["player"], [*seen, *(move["object"] for move in found)])
    if line.get("rest") == "top":
        return found
    game.random.shuffle(seen)
    return [*found, *({"action": "move", "object": id, "to": "library", "bottom": True} for id in seen)]


def random_number(game, line):
    """A number from 1 to `count`. What follows finds it as what was done."""
    game.happened("random-number", player=game.resolving.get("controller"), amount=game.random.randint(1, line["count"]))


def dig_until(game, line):
    """Exiles cards from the top until one has these `types` and so on, runs `ability` with it as what was chosen and the most
    that its mana value may be as X, then puts the rest, and that card if it is still exiled, on the bottom in a random order.
    With `rest` as exile, they all stay there. With `unlike`, the card can't share a name with that spell or card."""
    state, player, seen, found = game.state, line["player"], [], None
    other = state.objects.get(line.get("unlike")) or state.gone.get(line.get("unlike"))
    while found is None and state.library(player):
        top = state.library(player)[-1]
        fits = _fits(game, top, line) and not (other and other.printed["name"] == state.objects[top].printed["name"])
        yield from game.carry_out([{"action": "move", "object": top, "to": "exile"}])
        seen.append(new := state.became.get(top))
        found = new if fits else None
    if line.get("rest") == "exile":
        return
    if found in state.objects:
        yield from then(game, line, chosen=[{"object": found}], x=line.get("amount"), asked=player)
    left = [id for id in seen if id in state.zone("exile")]
    game.random.shuffle(left)
    return [{"action": "move", "object": id, "to": "library", "bottom": True} for id in left]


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


def become_day(game, line):
    return _become(game, "day")


def become_night(game, line):
    return _become(game, "night")


def _become(game, time):
    before = game.state.time
    if before != time:
        game.state.time = time
        game.happened(f"become-{time}", **({"from": before} if before else {}))
        return list(day_and_night(game))


def become_copy(game, line):
    """Turns a permanent into a copy of `copy`, with changes as for create-token, for good or for a `duration` (rule 707.4).
    It doesn't enter again, and keeps its counters and whatever is attached to it."""
    from .game import copy_data
    obj = game.state.objects.get(line["object"])
    original = game.state.objects.get(line["copy"]) or game.state.gone.get(line["copy"])
    if obj is None or obj.zone != "battlefield" or original is None or original.card is None:
        return
    obj.copies.append({"data": copy_data(original, line, own=obj.copiable), "duration": line.get("duration"), "player": line.get("player")})
    game.learn_words(obj)
    game.happened("become-copy", object=obj.id, card=obj.key)


def change_text(game, line):
    """A player replaces one word with another of its kind, wherever something has it (rule 612). `either` is the kinds: color,
    land or creature. `chosen-type` is the new word if that isn't a choice, and `without` is what it can't be."""
    obj, player = game.state.objects.get(line["object"]), line["player"]
    if obj is None or obj.card is None:
        return
    found = [(word, {"kind": kind, "old": word}) for kind in line["either"] for word in words_in(obj.printed, kind)]
    if not found:
        return  # any other word could be named, and nothing would change
    change = found[0][1] if len(found) == 1 and line.get("chosen-type") else (
        yield from game.ask(player, "change-text", f"Which word of {game.name(obj.id)} changes?", found))
    new = line.get("chosen-type")
    if not new and change["kind"] == "creature":
        new = yield from game.ask_creature_type(player, without=[change["old"], *line.get("without", [])])
    elif not new:
        new = (yield from game.ask(player, "change-text", f"What does {change['old']} become?", [
            (word, {**change, "new": word}) for word in CHOICES[change["kind"]] if word != change["old"]]))["new"]
    obj.words = [*obj.words, {**change, "new": new, "duration": line.get("duration"), "player": player}]
    game.learn_words(obj)
    game.happened("change-text", object=obj.id, card=obj.key)


def turn_face_up(game, line):
    """It has what it had face down, and doesn't enter (rule 708.8). `counters` are put on it as it turns."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "battlefield" or not obj.down:
        return
    player = game.look(obj)["controller"]
    if {"Instant", "Sorcery"} & set(obj.beneath["types"]):  # it is shown, and stays face down (rule 701.40g)
        game.happened("reveal", player=player, object=obj.id, card=face_key(obj.beneath))
        return
    obj.down, obj.timestamp = None, game.state.next_timestamp()  # rule 613.7f
    game.learn_words(obj)
    counters = Counter(line.get("counters") or {})
    for stated in game.rules.stated("turns-up-with", obj.key):
        counters.update(stated["counters"])
    if counters:  # before anything triggers (rule 708.11)
        yield from game.carry_out([{"action": "add-counters", "object": obj.id, "counters": dict(counters)}])
    game.happened("turn-face-up", object=obj.id, card=obj.key, player=player)


def turn_face_down(game, line):
    """Nothing happens to one that is face down already or has two faces (rules 708.2b and 712.13)."""
    obj = game.state.objects.get(line["object"])
    if obj and obj.zone == "battlefield" and not obj.down and obj.card.data["layout"] not in TWO_FACED:
        obj.down, obj.bestowed, obj.timestamp = "effect", False, game.state.next_timestamp()
        game.happened("turn-face-down", object=obj.id, player=game.look(obj)["controller"])


def manifest(game, line):
    """Puts the top `count` cards of a library onto the battlefield face down, one at a time (rule 701.40e). `face-down` is
    manifest, or cloak for ward {2}, or effect for one that can't be turned up for its mana cost."""
    for _ in range(line.get("count", 1)):
        if library := game.state.library(line["player"]):
            yield from game.carry_out([{"action": "move", "object": library[-1], "to": "battlefield", "controller": line["player"],
                                        "face-down": line["face-down"]}])


def manifest_dread(game, line):
    """One of the top two cards, and the other goes to the graveyard (rule 701.62)."""
    rest = yield from dig(game, {"player": line["player"], "count": 2, "least": 1, "to": "battlefield", "face-down": "manifest", "rest": "graveyard"})
    yield from game.carry_out(rest or [])
    game.happened("manifest-dread", player=line["player"])


def transform(game, line):
    """Turns a card over, if its other side is a permanent (rule 701.27). One with daybound or nightbound turns over only for
    that reason (rules 702.145b and e)."""
    obj = game.state.objects.get(line["object"])
    if obj is None or obj.zone != "battlefield" or obj.down or obj.card.data["layout"] not in ("transform", "modal_dfc"):
        return
    if {"Instant", "Sorcery"} & set(obj.card.data["faces"][1 - obj.face]["types"]):
        return
    if {"daybound", "nightbound"} & set(game.look(obj)["keywords"]) and line.get("reason") not in ("daybound", "nightbound"):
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
    for _ in range(line.get("count", 1)):
        game.state.extra_turns.append(line["player"])
        game.happened("extra-turn", player=line["player"])


def skip(game, line):
    """The player skips their next `step`: "turn", "combat" for the whole phase, or one step such as "draw"."""
    game.state.skips[line["player"], line["step"]] += 1


def extra_phase(game, line):
    """An extra "beginning", "combat" or "main-2" phase after this one (rule 500.8). If it says that a player gets it, they
    don't in another player's turn (rule 500.10a)."""
    from .game import PHASES  # game.py imports this file
    if line.get("player", game.state.active) == game.state.active:
        first, *rest = [step for step, phase in PHASES.items() if phase == line["step"]] * line.get("count", 1)
        _after_this_phase(game, [Added(first, line["tag"]) if "tag" in line else first, *rest])


def extra_step(game, line):
    """`count` extra steps after this one (rule 500.9), or with `after` phase, after this phase. The phase each of those is in
    has no other steps (rule 500.10)."""
    if line.get("player", game.state.active) == game.state.active:
        more = [line["step"]] * line.get("count", 1)
        if line.get("after") == "phase":
            _after_this_phase(game, more)
        else:
            game.state.steps[:0] = more


class Added(str):
    """The first step of a phase that an effect added, with the name the effect gave it."""
    def __new__(cls, step, tag):
        self = super().__new__(cls, step)
        self.tag = tag
        return self

    def __reduce__(self):
        return Added, (str(self), self.tag)


def _after_this_phase(game, more):
    from .game import FIRST_STEPS, PHASES
    steps, now = game.state.steps, PHASES[game.state.step]
    at = next((i for i, step in enumerate(steps) if PHASES[step] != now or step in FIRST_STEPS), len(steps))
    steps[at:at] = more


def end_the_turn(game, line):
    """Exiles the stack, forgets waiting triggers, and goes straight to cleanup (rule 725.1)."""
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
    move, unlock, lock_or_unlock, attach, unattach, prepare, unprepare, destroy, sacrifice, exploit, become, proliferated, draw, draw_card, tap, untap, add_mana, add_mana_of, gain_life, lose_life, damage, add_counters,
    choose_protector, keep_one_legend, offer_command_zone, end_turn, lose_game, win_game, draw_game, add_poison, add_experience, add_rad, remove_counters, choose_type, reveal_until, gain_speed, venture, complete_dungeon, take_initiative, become_monarch, assign_sectors, regenerate, counter, copy, new_targets, cast, cast_copy, then, choose, choose_color, choose_sector,
    offer, offer_each, take_top, shuffle, search, dig, scry, surveil, to_library, mill, discard, explore, flip, take_from_hand, exile_top, create_token, cease, phase_out, phase_in, random_number, dig_until, become_day, become_night, become_copy, change_text, transform, turn_face_up, turn_face_down, manifest, manifest_dread, level_up, extra_turn, skip, extra_phase, extra_step,
    end_the_turn)}
