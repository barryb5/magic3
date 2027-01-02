"""Works out what each permanent currently is, from its printed card and the active effects (rule 613).

An effect fact has: source, timestamp, duration ("source" or "turn"), affects, and operations by layer, e.g.
  affects={"types": "Creature", "controller": "you"}  operations={"7c": {"power": 1, "toughness": 1}}
  affects={"attached": "source"}  whatever the source is attached to
  affects={"types": "Land", "not-supertypes": "Basic"}  every land that isn't basic
  (controller may be "you" or "opponent", seen from the source)
One that is `printed` comes from an ability of its source, so it ends if the source loses its abilities before it has begun.
A permanent that is a copy (layer 1), or whose text was changed (layer 3), already has that card data when this begins.
Layer 1b, what a face-down permanent is, is GameObject.copy_of.
"""
from operator import attrgetter

from ..parser.words import CREATURE_TYPES, SUBTYPES_OF

ALL_CREATURE_TYPES = sorted(CREATURE_TYPES)
EVERY = "every-creature-type"  # what a rule writes to add all of them
KEYWORD_COUNTERS = set("indestructible flying deathtouch haste hexproof lifelink menace reach trample vigilance".split())
LAYERS = ["1a", "1b", "2", "3", "4", "5", "6", "7a", "7b", "7c", "7d"]
LAND_TYPES = SUBTYPES_OF["Land"]
ENDS_ABILITIES = {"lose-all", "set-land-types"}
SHOWN = attrgetter("id", "controller", "timestamp", "tapped", "face", "down", "bestowed", "doors", "level", "card.data", "card.owner", "card.commander")
TAPPED = 3  # its place in those


def characteristics(state, effects, givers=None):
    """Permanent ID -> its current characteristics. `givers` is filled with (permanent ID, keyword) -> the sources that give it that, or None for a spell.
    Nearly every time nothing has changed since the last time, which then gets the same answer again. So never change what this returns."""
    if givers is not None:  # only worked out to show somebody the table
        return _work_out(state, effects, givers)
    basis = [_shown(obj) for obj in state.permanents()], [(effect, effect.version) for effect in effects]
    if state.characteristics is None or state.characteristics[0] != basis:
        state.characteristics = basis, _work_out(state, effects, last=state.characteristics, basis=basis)
    return state.characteristics[1]


def _only_tapped(before, known, basis):
    """The last characteristics brought up to date, if all that changed is what is tapped, as for nearly half of all changes.
    Otherwise None. Nothing else comes from that unless an effect chooses what it affects by it."""
    if before[1] != basis[1] or len(before[0]) != len(basis[0]):
        return None
    changed = {}
    for was, now in zip(before[0], basis[0]):
        if was != now:
            if was[:TAPPED] != now[:TAPPED] or was[TAPPED + 1:] != now[TAPPED + 1:]:
                return None
            changed[now[0]] = {**known[now[0]], "tapped": now[TAPPED]}
    if any(isinstance(wanted := effect["affects"], dict) and ("tapped" in wanted or "not-tapped" in wanted) for effect, _ in basis[1]):
        return None
    return {**known, **changed}


def _shown(obj):
    """Everything about a permanent that its characteristics, or those of others, come from. Whatever _printed, _from_card or
    _work_out reads has to be here. What can be changed in place is copied, and counters are in order, as keywords come in that order."""
    shown = SHOWN(obj)
    if obj.counters or obj.host or obj.granted or obj.copies or obj.words or obj.choices:
        host = obj.host or {}
        return (*shown, tuple(obj.counters.items()), host.get("object"), host.get("player"), tuple(obj.granted),
                obj.copies[-1]["data"] if obj.copies else None, tuple(obj.words), obj.choices.get("x", 0))
    return shown


def _work_out(state, effects, givers=None, last=None, basis=None):
    """`last` is what characteristics kept, if anything, and `basis` what the new ones come from."""
    if last and (found := _only_tapped(*last, basis)) is not None:
        return found
    permanents = state.permanents()
    result = {obj.id: _printed(obj) for obj in permanents}
    countered = [obj for obj in permanents if obj.counters]
    effects = sorted(effects, key=lambda e: e["timestamp"])
    used = {layer for effect in effects for layer in effect["operations"]}
    if countered:
        used |= {"6", "7c"}
    affected = {}  # an effect keeps the objects it first applied to in later layers (rule 613.6)
    for layer in LAYERS:
        if layer not in used:
            continue
        if layer == "6":  # keyword counters (rule 122.1b)
            for obj in countered:
                if given := [name for name, many in obj.counters.items() if many and name in KEYWORD_COUNTERS]:
                    _apply(layer, {"add-keywords": given}, result[obj.id])
        for effect in _in_order([e for e in effects if layer in e["operations"]], layer, result, affected):
            for id in affected[effect.id]:
                _apply(layer, effect["operations"][layer], result[id])
                if givers is not None and layer == "6":
                    for keyword in effect["operations"][layer].get("add-keywords", ()):
                        givers.setdefault((id, keyword), []).append(effect.get("source"))
        if layer == "7c":
            for obj in countered:
                change = obj.counters["+1/+1"] - obj.counters["-1/-1"]
                if change and "Creature" in result[obj.id]["types"]:
                    _apply(layer, {"power": change, "toughness": change}, result[obj.id])
    return result


def _in_order(waiting, layer, objects, affected):
    """The effects that apply in this layer, each once those it depends on have applied (rule 613.8). Otherwise the oldest goes
    first, and so it does among effects that depend on each other."""
    near = {}
    if len(waiting) > 1:
        changes = {effect.id: _changes(effect["operations"][layer]) for effect in waiting}
        everything = set().union(*changes.values())
        near = {effect.id: [other for other in waiting if other is not effect and _may_matter(effect, changes[other.id])]
                for effect in waiting if _may_matter(effect, everything)}  # few, and a turn can have hundreds of effects
    while waiting:
        left = {effect.id for effect in waiting}
        needs = {effect.id: {other.id for other in near.get(effect.id, ()) if other.id in left and _depends(effect, other, layer, objects, affected)}
                 for effect in waiting} if any(near.values()) else {}
        if any(needs.values()):
            for _ in waiting:  # what an effect depends on may depend on more
                needs = {id: found.union(*(needs[other] for other in found)) for id, found in needs.items()}
            effect = next(e for e in waiting if all(e.id in needs[other] for other in needs[e.id]))
        else:
            effect = waiting[0]
        waiting = [other for other in waiting if other is not effect]
        if effect.id not in affected and _exists(effect, objects):
            affected[effect.id] = _affected(effect, objects)
        if effect.id in affected:
            yield effect


def _exists(effect, objects):
    """An effect from an ability ends with it. Losing its abilities takes away the key of a card."""
    source = objects.get(effect["source"]) if effect.get("printed") else None
    return source is None or source["card"] is not None


def _changes(operation):
    """The fields that effects choose objects by, and that this may change."""
    changes = {{"attached": "controller"}.get(field, field) for name in operation for field in (name, name.partition("-")[2])}
    if changes & {"set-land-types", "set-types", "remove-types"}:
        changes.add("subtypes")
    if "lose-all" in changes:
        changes.add("keywords")
    return changes


def _may_matter(effect, changes):
    """False if changes to these fields can't matter to this effect, as for nearly every pair."""
    wanted = effect["affects"] if isinstance(effect["affects"], dict) else {}
    return bool(effect.get("printed") and ENDS_ABILITIES & changes or changes & {name.removeprefix("not-") for name in wanted})


def _depends(effect, other, layer, objects, affected):
    """Whether applying the other first would change if this effect exists or what it applies to (rule 613.8a)."""
    if effect.id in affected:  # it has begun, so that is settled (rule 613.6)
        return False
    if other.id not in affected and not _exists(other, objects):
        return False
    after = dict(objects)
    for id in affected.get(other.id) or _affected(other, objects):
        after[id] = dict(objects[id])
        _apply(layer, other["operations"][layer], after[id])
    before = _exists(effect, objects) and _affected(effect, objects)
    return before != (_exists(effect, after) and _affected(effect, after))


def subtypes_of(face, keywords):
    """Changeling makes a card every creature type (rule 702.73a)."""
    return list(face["subtypes"]) + ([t for t in ALL_CREATURE_TYPES if t not in face["subtypes"]] if "changeling" in keywords else [])


def _from_card(obj):
    """What a permanent has from its card data: its face, the subtypes that changeling adds, its keywords, the keys of its rules and its
    mana value. They are kept on the object until something they come from changes, as working them out at every step took a seventh of
    the time. Copy the lists before giving them to anybody."""
    copied = obj.copy_of
    basis = (copied or obj.card.data, copied is None, obj.face, obj.doors, obj.bestowed, tuple(obj.words), obj.choices.get("x", 0))
    if obj.from_card is None or obj.from_card[0] != basis:
        face, keywords = obj.printed, obj.keywords
        more = subtypes_of(face, keywords)[len(face["subtypes"]):]
        obj.from_card = basis, (face, more, keywords, obj.key, obj.door_keys, obj.mana_value)
    return obj.from_card[1]


def _printed(obj):
    face, more_subtypes, keywords, key, doors, mana_value = _from_card(obj)
    card, host = obj.card, obj.host or {}
    return {
        "id": obj.id, "card": key, "doors": [*doors], "name": face["name"], "controller": obj.controller,
        "owner": card.owner, "timestamp": obj.timestamp, "tapped": obj.tapped,
        "supertypes": [*face["supertypes"]], "types": [*face["types"]], "subtypes": [*face["subtypes"], *more_subtypes],
        "colors": [*face["colors"]],
        "keywords": keywords + obj.granted,
        "face-down": obj.down is not None,
        "attached-to": host.get("object"), "attached-player": host.get("player"),
        "mana-value": mana_value, "commander": card.commander, "level": obj.level,
        # A power such as * counts as 0 until the card's rules supply it in layer 7a.
        "power": (face.get("power") or {}).get("value") or 0,
        "toughness": (face.get("toughness") or {}).get("value") or 0,
    }


def _affected(effect, objects):
    wanted = effect["affects"]
    if not isinstance(wanted, dict):
        return [id for id in wanted if id in objects]
    source = objects.get(effect["source"])

    def fits(obj):
        for name, value in wanted.items():
            slot = name.removeprefix("not-")
            if name == "other":
                ok = obj is not source
            elif name == "attached":
                ok = source is not None and obj["id"] == source["attached-to"]
            elif name in ("controller", "owner") and value in ("you", "opponent"):
                ok = source is not None and (obj[name] == source["controller"]) == (value == "you")
            else:
                ok = (value in obj[slot] if isinstance(obj[slot], list) else value == obj[slot]) == (slot == name)
            if not ok:
                return False
        return True
    return [id for id, obj in objects.items() if fits(obj)]


def _lose_abilities(obj):
    obj["keywords"], obj["card"], obj["doors"] = [], None, []  # without its key, its card rules no longer match


def _apply(layer, operation, obj):
    if layer == "7d":
        obj["power"], obj["toughness"] = obj["toughness"], obj["power"]
        return
    for name, value in operation.items():
        verb, _, field = name.partition("-")
        if layer == "2" and name == "controller" or layer in ("7a", "7b") and name in ("power", "toughness"):
            obj[name] = obj["mana-value"] if value == "mana-value" else value
        elif layer == "7a" and name in ("add-power", "add-toughness"):  # for "equal to the number of", one effect for each
            obj[field] += value
        elif layer == "7c" and name in ("power", "toughness"):
            obj[name] += value
        elif layer == "6" and name == "lose-all":
            _lose_abilities(obj)
        elif layer == "4" and name == "set-land-types":  # its rules text goes too (rule 305.7)
            obj["subtypes"] = [t for t in obj["subtypes"] if t not in LAND_TYPES] + list(value)
            _lose_abilities(obj)
        elif layer == "4" and name == "set-creature-types":  # but not those of its other card types (rule 205.1a)
            obj["subtypes"] = [t for t in obj["subtypes"] if t not in CREATURE_TYPES] + list(value)
        elif layer in ("4", "5", "6") and verb == "set":
            obj[field] = list(value)
        elif layer in ("4", "5", "6") and verb == "add":
            # Each firebending triggers on its own, so a second one with the same number counts too. So does each ability in quotation marks.
            if value == [EVERY]:
                had = set(obj[field])  # there are hundreds
                obj[field] = obj[field] + [t for t in ALL_CREATURE_TYPES if t not in had]
                continue
            obj[field] = obj[field] + [v for v in value if v not in obj[field] or str(v).startswith(("firebending-", "has-", "blocks-more-"))]
        elif layer in ("4", "5", "6") and verb == "remove":
            obj[field] = [v for v in obj[field] if v not in value]
        else:
            raise NotImplementedError(f"Layer {layer} can't do {name!r} yet.")
        if name in ("set-types", "remove-types") and "Creature" not in obj["types"]:  # creature types go too (rule 205.1a)
            obj["subtypes"] = [t for t in obj["subtypes"] if t not in CREATURE_TYPES or "Kindred" in obj["types"]]
