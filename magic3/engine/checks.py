"""State-based actions (rules 704.5 and 704.6). Each check reads the game and returns lines for the to-do list.

All of those in a game of Commander are here. The others in rule 704.6 are for Two-Headed Giant, Archenemy and Planechase.
"""
from collections import defaultdict

from . import attachments


def words_in_play(game):
    """Every type, subtype, supertype and keyword that a permanent has. Most checks are only about those with one of them, and
    nearly always nothing has it. It is kept for as long as the characteristics are the same ones, as those are never changed."""
    known = game._characteristics
    if game.words_seen[0] is not known or known.keys() != set(game.state.zone("battlefield")):
        words = set()
        for seen in map(game.look, game.state.permanents()):
            words.update(seen["types"], seen["subtypes"], seen["supertypes"], seen["keywords"])
        # Without the picture of a permanent, what it is may change though these characteristics stay.
        game.words_seen = known if known.keys() == set(game.state.zone("battlefield")) else None, words
    return game.words_seen[1]


def players_who_lose(game):
    for p in game.state.players:
        reason = ("0 life" if p.life <= 0 else "drew from an empty library" if p.drew_from_empty
                  else "10 poison counters" if p.poison >= 10
                  else "21 damage from a commander" if max(p.commander_damage.values(), default=0) >= 21 else None)
        if reason and not p.lost:
            yield {"action": "lose-game", "player": p.id, "reason": reason}


def dying_creatures(game):
    for obj in game.state.permanents():
        seen = game.look(obj)
        if "Creature" not in seen["types"]:
            continue
        if seen["toughness"] <= 0:
            yield {"action": "move", "object": obj.id, "to": "graveyard"}
        elif obj.damage >= seen["toughness"] or obj.deathtouched:
            yield {"action": "destroy", "object": obj.id}


def planeswalkers_without_loyalty(game):
    if "Planeswalker" not in words_in_play(game):
        return
    for obj in game.state.permanents():
        if "Planeswalker" in game.look(obj)["types"] and obj.counters["loyalty"] <= 0:
            yield {"action": "move", "object": obj.id, "to": "graveyard"}


def waiting_abilities(game):
    """Abilities on the stack or about to go there. One that comes from a rule, as speed's does, has no source."""
    state = game.state
    return [*state.pending, *(state.objects[id].ability for id in state.zone("stack") if state.objects[id].ability)]


def can_protect(seen, player):
    """Whether this player may protect a battle: an opponent of a Siege's controller, or only the controller of a battle with
    no type (rules 310.9a and 310.12a)."""
    return (player != seen["controller"]) == ("Siege" in seen["subtypes"])


def battles(game):
    """Without defense they are gone, though a Siege waits until any ability this triggered has left the stack. Otherwise
    each needs a protector (rules 704.5v to y)."""
    if "Battle" not in words_in_play(game):
        return
    state = game.state
    busy = {t.get("source") for t in waiting_abilities(game)}
    attacked = {attack.attacked for attack in state.attacks.values()}
    for obj in state.permanents():
        seen = game.look(obj)
        if "Battle" not in seen["types"]:
            continue
        if obj.counters["defense"] <= 0:
            if obj.id not in busy or "Siege" not in seen["subtypes"]:
                yield {"action": "move", "object": obj.id, "to": "graveyard"}
        elif obj.id not in attacked if obj.protector is None or state.players[obj.protector].lost else not can_protect(seen, obj.protector):
            yield {"action": "choose-protector", "object": obj.id, "player": seen["controller"]}


def chapters(game, obj):
    """The chapters a permanent has, unless something has taken its abilities away."""
    return game.rules.stated("chapter", game.look(obj)["card"]) if "Saga" in game.look(obj)["subtypes"] else []


def finished_sagas(game):
    """One that has reached its last chapter is sacrificed once its chapters have left the stack (rule 704.5s)."""
    if "Saga" not in words_in_play(game):
        return
    waiting = waiting_abilities(game)
    for obj in game.state.permanents():
        if (has := chapters(game, obj)) and obj.counters["lore"] >= max(chapter["number"] for chapter in has):
            if not any(t.get("source") == obj.id and t["ability"] in [chapter["does"] for chapter in has] for t in waiting):
                yield {"action": "sacrifice", "object": obj.id}


def legend_rule(game):
    groups = defaultdict(list)
    for obj in game.state.permanents():
        seen = game.look(obj)
        if "Legendary" in seen["supertypes"] and "no-legend-rule" not in seen["keywords"]:
            groups[seen["controller"], seen["name"]].append(obj.id)
    for (player, _), ids in groups.items():
        if len(ids) > 1:
            yield {"action": "keep-one-legend", "player": player, "objects": ids}


def world_rule(game):
    """Only the permanent that has been a world permanent for the shortest time stays, whoever controls it. If several became
    one together, they all go (rule 704.5k)."""
    worlds = {id: since for id, since in game.state.worlds.items() if id in game.state.zone("battlefield")}
    if len(worlds) > 1:
        newest = [id for id, since in worlds.items() if since == max(worlds.values())]
        yield from ({"action": "move", "object": id, "to": "graveyard"} for id in worlds if newest != [id])


def extra_counters(game):
    """"This can't have more than seven dream counters on it" (rule 704.5r)."""
    for obj in game.state.permanents():
        for limit in game.rules.stated("counter-limit", game.look(obj)["card"]) if obj.counters else ():
            if (extra := obj.counters[limit["kind"]] - limit["most"]) > 0:
                yield {"action": "add-counters", "object": obj.id, "counters": {limit["kind"]: -extra}}


def finished_dungeons(game):
    """One whose owner is in its last room is completed once that room's ability has left the stack (rule 704.5t)."""
    busy = {t.get("source") for t in waiting_abilities(game)}
    for p in game.state.players:
        dungeon = dungeon_of(game, p.id)
        if dungeon and dungeon.id not in busy and not ways_on(game, dungeon):
            yield {"action": "complete-dungeon", "player": p.id}


def dungeon_of(game, player):
    """The dungeon card this player has in the command zone, or None. They can have only one (rule 309.3)."""
    return next((obj for id in game.state.zone("command", player) if (obj := game.state.objects[id]).room), None)


def ways_on(game, dungeon):
    """The numbers of the rooms that the arrows from this dungeon's current room point to."""
    room = next(room for room in game.rules.stated("room", dungeon.key) if room["number"] == dungeon.room)
    return room.get("leads", [])


def sectors(game):
    """While something has space sculptor, every creature is in a sector (rule 704.5u)."""
    if "space-sculptor" not in words_in_play(game):
        return
    permanents = game.state.permanents()
    sculptors = {game.look(obj)["controller"] for obj in permanents if "space-sculptor" in game.look(obj)["keywords"]}
    if sculptors:
        homeless = [obj for obj in permanents if obj.sector is None and "Creature" in game.look(obj)["types"]]
        order = game.state.turn_order()
        homeless.sort(key=lambda obj: ((who := game.look(obj)["controller"]) in sculptors, order.index(who)))
        if homeless:
            yield {"action": "assign-sectors", "objects": [obj.id for obj in homeless]}


def engines_starting(game):
    """A player with no speed who controls something with start your engines! has speed 1 (rule 704.5aa)."""
    if "start-your-engines!" not in words_in_play(game):
        return
    starting = {game.look(obj)["controller"] for obj in game.state.permanents() if "start-your-engines!" in game.look(obj)["keywords"]}
    yield from ({"action": "gain-speed", "player": p, "amount": 1} for p in sorted(starting) if not game.state.players[p].speed)


def forget(game):
    """What only counted until this check: damage from deathtouch, and drawing from an empty library (rules 704.5b and h).
    Sectors go once neither a permanent nor the source of an ability on the stack has space sculptor (rule 702.158b)."""
    for p in game.state.players:
        p.drew_from_empty = False
    permanents = game.state.permanents()
    for obj in permanents:
        obj.deathtouched = False
    if any([obj.sector for obj in permanents]):
        sources = [game.state.last_known.get(t.get("source")) for t in waiting_abilities(game)]
        if not any("space-sculptor" in seen["keywords"] for seen in [*map(game.look, game.state.permanents()), *filter(None, sources)]):
            for obj in game.state.permanents():
                obj.sector = None


def opposite_counters(game):
    for obj in game.state.permanents():
        pairs = min(obj.counters["+1/+1"], obj.counters["-1/-1"]) if obj.counters else 0
        if pairs > 0:
            yield {"action": "add-counters", "object": obj.id, "counters": {"+1/+1": -pairs, "-1/-1": -pairs}}


def loose_attachments(game):
    """An Aura on nothing it can enchant goes to the graveyard. Equipment just comes off (rules 704.5m, n and p), and so does
    a bestowed Aura, which is then a creature (rule 702.103f)."""
    auras = "Aura" in words_in_play(game)
    worn = [obj for obj in game.state.permanents() if obj.host or auras and "Aura" in game.look(obj)["subtypes"]]
    for obj, hosts in zip(worn, attachments.hosts_to_keep(game, worn)):
        if obj.host not in hosts:
            if "Aura" in game.look(obj)["subtypes"] and not obj.bestowed:
                yield {"action": "move", "object": obj.id, "to": "graveyard"}
            else:
                yield {"action": "unattach", "object": obj.id}


def older_roles(game):
    """Each player keeps only their newest Role on each permanent (rule 704.5z)."""
    if "Role" not in words_in_play(game):
        return
    groups = defaultdict(list)
    for obj in game.state.permanents():
        seen = game.look(obj)
        if obj.host and "Role" in seen["subtypes"]:
            groups[seen["controller"], *obj.host.items()].append(obj)
    for roles in groups.values():
        newest = max(roles, key=lambda obj: obj.timestamp)
        yield from ({"action": "move", "object": obj.id, "to": "graveyard"} for obj in roles if obj is not newest)


def commanders_to_return(game):
    state = game.state
    for id in sorted([*state.zone("exile"), *(id for p in state.players for id in state.zone("graveyard", p.id))]):  # oldest first
        obj = state.objects[id]
        if obj.card.commander and not obj.command_zone_declined:
            yield {"action": "offer-command-zone", "player": obj.card.owner, "object": obj.id}


def tokens_out_of_play(game):
    """Tokens anywhere but the battlefield, and copies of spells anywhere but the stack (rules 704.5d and e). The copy that a
    prepared permanent made stays in exile while it is prepared."""
    away = [obj for obj in game.state.tokens.values() if obj.zone not in ("battlefield", "stack", "phased-out")]
    if away:
        waiting = {obj.prepared for obj in game.state.objects.values()}
        yield from ({"action": "cease", "object": obj.id} for obj in away if obj.id not in waiting)


def day_and_night(game):
    """What daybound and nightbound do as soon as they can. This isn't a state-based action, and comes before them
    (rules 702.145c to g)."""
    if words_in_play(game).isdisjoint(("daybound", "nightbound")):
        return
    found = [(obj, bound) for obj in game.state.permanents() for bound in ("daybound", "nightbound")
             if bound in game.look(obj)["keywords"]]
    if game.state.time is None:
        if found:
            yield {"action": "become-day" if any(bound == "daybound" for _, bound in found) else "become-night"}
        return
    wrong = ("daybound", 0) if game.state.time == "night" else ("nightbound", 1)
    for obj, bound in found:
        if (bound, obj.face) == wrong and not obj.copy_of:
            yield {"action": "transform", "object": obj.id, "reason": bound}


CHECKS = [players_who_lose, dying_creatures, planeswalkers_without_loyalty, battles, finished_sagas, legend_rule, world_rule, loose_attachments,
          older_roles, opposite_counters, extra_counters, finished_dungeons, sectors, engines_starting, commanders_to_return, tokens_out_of_play]
