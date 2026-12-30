"""State-based actions (rules 704.5 and 704.6). Each check reads the game and returns lines for the to-do list.

Not built yet: Sagas and the rarer checks.
"""
from collections import defaultdict

from . import attachments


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
    for obj in game.state.permanents():
        if "Planeswalker" in game.look(obj)["types"] and obj.counters["loyalty"] <= 0:
            yield {"action": "move", "object": obj.id, "to": "graveyard"}


def battles(game):
    """Without defense they are gone, once any ability this triggered has left the stack. Otherwise each needs a
    protector (rules 704.5v to x)."""
    state = game.state
    busy = {t["source"] for t in state.pending} | {
        state.objects[id].ability["source"] for id in state.zone("stack") if state.objects[id].ability}
    attacked = {attack.attacked for attack in state.attacks.values()}
    for obj in state.permanents():
        seen = game.look(obj)
        if "Battle" not in seen["types"]:
            continue
        if obj.counters["defense"] <= 0:
            if obj.id not in busy:
                yield {"action": "move", "object": obj.id, "to": "graveyard"}
        elif obj.protector == seen["controller"] or obj.id not in attacked and (
                obj.protector is None or state.players[obj.protector].lost):
            yield {"action": "choose-protector", "object": obj.id, "player": seen["controller"]}


def legend_rule(game):
    groups = defaultdict(list)
    for obj in game.state.permanents():
        seen = game.look(obj)
        if "Legendary" in seen["supertypes"]:
            groups[seen["controller"], seen["name"]].append(obj.id)
    for (player, _), ids in groups.items():
        if len(ids) > 1:
            yield {"action": "keep-one-legend", "player": player, "objects": ids}


def opposite_counters(game):
    for obj in game.state.permanents():
        pairs = min(obj.counters["+1/+1"], obj.counters["-1/-1"])
        if pairs > 0:
            yield {"action": "add-counters", "object": obj.id, "counters": {"+1/+1": -pairs, "-1/-1": -pairs}}


def loose_attachments(game):
    """An Aura on nothing it can enchant goes to the graveyard. Equipment just comes off (rules 704.5m, n and p)."""
    worn = [obj for obj in game.state.permanents() if obj.host or "Aura" in game.look(obj)["subtypes"]]
    for obj, hosts in zip(worn, attachments.possible_hosts(game, worn)):
        if obj.host not in hosts:
            if "Aura" in game.look(obj)["subtypes"]:
                yield {"action": "move", "object": obj.id, "to": "graveyard"}
            else:
                yield {"action": "unattach", "object": obj.id}


def commanders_to_return(game):
    for obj in game.state.objects.values():
        if obj.card and obj.card.commander and obj.zone in ("graveyard", "exile") and not obj.command_zone_declined:
            yield {"action": "offer-command-zone", "player": obj.card.owner, "object": obj.id}


def tokens_out_of_play(game):
    """Tokens anywhere but the battlefield, and copies of spells anywhere but the stack (rules 704.5d and e). The copy that a
    prepared permanent made stays in exile while it is prepared."""
    waiting = {obj.prepared for obj in game.state.objects.values()}
    for obj in game.state.objects.values():
        if obj.card and obj.card.token and obj.zone not in ("battlefield", "stack", "phased-out") and obj.id not in waiting:
            yield {"action": "cease", "object": obj.id}


CHECKS = [players_who_lose, dying_creatures, planeswalkers_without_loyalty, battles, legend_rule, loose_attachments,
          opposite_counters, commanders_to_return, tokens_out_of_play]
