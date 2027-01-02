"""What Auras and Equipment are attached to (rules 301.5, 303.4 and 701.3).

GameObject.host holds it, as {"object": 7} or {"player": 0}. Card rules decide what each may be attached to: the engine
posts a `picking` fact for the ability "attach", as it does for targets.
"""
from operator import itemgetter

from . import announce

# What the rules that answer a picking fact for the ability "attach" read. tests/test_attachments.py checks that none reads more.
ATTACH_READS = itemgetter("id", "controller", "left", "types", "subtypes", "keywords")  # of a permanent fact. Of a player, only who it is
ATTACH_NOTES = {"player-protected", "necromancy"}  # the names of notes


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


def hosts_to_keep(game, attached):
    """possible_hosts, for the check of state-based actions. Players are often checked again with only the priority moved on.
    Then rules would answer as they did last time, so they aren't asked. Nor are they if nothing changed that they answer by."""
    if not attached:
        game.hosts_found = _all_seen(game, attached), []  # for nothing_new
        return []
    if game.hosts_found and game.hosts_found[0] == _all_seen(game, attached):
        game._draw_picture()  # in case something changed that the whiteboard doesn't show yet
        if game.hosts_found[0] == _all_seen(game, attached):
            return game.hosts_found[1]
    before, kept = _all_seen(game, attached), game.hosts_kept
    if kept and kept[0] == _read_to_attach(game, attached):
        game._draw_picture()
        drawn = _all_seen(game, attached)
        # Rules still have to see what is new, as asking them would do. If they make something of it, they are asked.
        if (not game.rules.run(game.board) or drawn == _all_seen(game, attached)) and kept[0] == _read_to_attach(game, attached):
            game.hosts_found = (before, kept[1]) if before == drawn else None  # as below
            return kept[1]
    basis, found = _read_to_attach(game, attached), possible_hosts(game, attached)
    # If asking changed something, what was asked may have been out of date, such as the colour of an Aura. So the next check asks again.
    game.hosts_found = (before, found) if before == _all_seen(game, attached) else None
    game.hosts_kept = (basis, found) if game.hosts_found else None
    return found


def _read_to_attach(game, attached):
    """All that possible_hosts and the rules it asks go by. Lists in the picture are replaced, never edited, so these can be kept."""
    board = game.board
    seen = [game.look(obj) for obj in attached]
    return ([(obj.id, obj.key, now["controller"], now["types"], now["colors"]) for obj, now in zip(attached, seen)],
            [ATTACH_READS(fact.fields) for fact in board.facts("permanent")], [fact["id"] for fact in board.facts("player")],
            [(fact["name"], fact.get("data")) for fact in board.facts("note") if fact["name"] in ATTACH_NOTES])


def nothing_new(game):
    """Whether rules see just what they did at the last check, and asking them about attachments changed nothing then."""
    return bool(game.hosts_found) and game.hosts_found[0][1:] == _all_seen(game, [])[1:]


def _all_seen(game, attached):
    """Everything that rules could go by. No rule reads who has priority."""
    board = game.board
    turn = [{k: v for k, v in fact.fields.items() if k != "priority"} for fact in board.facts("turn")]
    return [obj.id for obj in attached], turn, board.versions(but="turn")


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
