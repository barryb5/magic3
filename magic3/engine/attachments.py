"""What Auras and Equipment are attached to (rules 301.5, 303.4 and 701.3).

GameObject.host holds it, as {"object": 7} or {"player": 0}. Card rules decide what each may be attached to: the engine
posts a `picking` fact for the ability "attach", as it does for targets.
"""
from . import announce


def host_in(line):
    """The host a to-do line names, if any."""
    if line.get("host") is not None:
        return {"object": line["host"]}
    return {"player": line["host-player"]} if line.get("host-player") is not None else None


def as_line(host):
    return {"host": host["object"]} if "object" in host else {"host-player": host["player"]}


def possible_hosts(game, attached):
    """For each of these permanents, everything it could be attached to now. A battle can't be, nor can a creature unless it has
    reconfigure (rules 301.5c, 303.4d and 310.10)."""
    if not attached:
        return []
    found = announce.candidates(game, [_request(obj, obj.key, game.look(obj)["controller"]) for obj in attached])
    return [[] if "Battle" in (types := game.look(obj)["types"]) or "Creature" in types and not game.rules.stated("reconfigure", obj.key)
            else slots[1] for obj, slots in zip(attached, found)]


def hosts_as_enters(game, obj, card, controller):
    """What an Aura that wasn't cast may enter attached to."""
    return announce.candidates(game, [_request(obj, card, controller)])[0][1]


def hosts_of_new(game, card, controller):
    """What an Aura token that is about to be created may be attached to."""
    return announce.candidates(game, [{"ability": "attach", "card": card, "controller": controller}])[0][1]


def _request(obj, card, controller):
    return {"ability": "attach", "source": obj.id, "card": card, "controller": controller}


def report(game, action, obj):
    named = {"host": obj.host["object"]} if "object" in obj.host else obj.host
    game.happened(action, object=obj.id, card=obj.key, **named)
