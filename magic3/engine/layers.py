"""Works out what each permanent currently is, from its printed card and the active effects (rule 613).

An effect fact has: source, timestamp, duration ("source" or "turn"), affects, and operations by layer, e.g.
  affects={"types": "Creature", "controller": "you"}  operations={"7c": {"power": 1, "toughness": 1}}
  affects={"attached": "source"}  whatever the source is attached to
  (controller may be "you" or "opponent", seen from the source)
A permanent that is a copy (layer 1) already has the other card's data when this begins.
Not built yet: layer 3, and one effect depending on another (rule 613.8).
"""
from ..parser.words import CREATURE_TYPES

ALL_CREATURE_TYPES = sorted(CREATURE_TYPES)
KEYWORD_COUNTERS = set("indestructible flying deathtouch haste hexproof lifelink menace reach trample vigilance".split())
LAYERS = ["1a", "1b", "2", "3", "4", "5", "6", "7a", "7b", "7c", "7d"]


def characteristics(state, effects):
    """Permanent ID -> its current characteristics."""
    result = {obj.id: _printed(obj) for obj in state.permanents()}
    effects = sorted(effects, key=lambda e: e["timestamp"])
    affected = {}  # an effect keeps the objects it first applied to in later layers (rule 613.6)
    for layer in LAYERS:
        if layer == "6":  # keyword counters (rule 122.1b)
            for obj in state.permanents():
                if given := [name for name, many in obj.counters.items() if many and name in KEYWORD_COUNTERS]:
                    _apply(layer, {"add-keywords": given}, result[obj.id])
        for effect in effects:
            if layer in effect["operations"]:
                if effect.id not in affected:
                    affected[effect.id] = _affected(effect, result)
                for id in affected[effect.id]:
                    _apply(layer, effect["operations"][layer], result[id])
        if layer == "7c":
            for obj in state.permanents():
                change = obj.counters["+1/+1"] - obj.counters["-1/-1"]
                if change and "Creature" in result[obj.id]["types"]:
                    _apply(layer, {"power": change, "toughness": change}, result[obj.id])
    return result


def subtypes_of(face, keywords):
    """Changeling makes a card every creature type (rule 702.73a)."""
    return list(face["subtypes"]) + ([t for t in ALL_CREATURE_TYPES if t not in face["subtypes"]] if "changeling" in keywords else [])


def _printed(obj):
    face = obj.printed
    return {
        "id": obj.id, "card": obj.key, "name": face["name"], "controller": obj.controller,
        "owner": obj.card.owner, "timestamp": obj.timestamp, "tapped": obj.tapped,
        "supertypes": list(face["supertypes"]), "types": list(face["types"]), "subtypes": subtypes_of(face, obj.keywords),
        "colors": list(face["colors"]),
        "keywords": obj.keywords + obj.granted,
        "attached-to": (obj.host or {}).get("object"), "attached-player": (obj.host or {}).get("player"),
        "mana-value": obj.mana_value, "commander": obj.card.commander, "level": obj.level,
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
            if name == "other":
                ok = obj is not source
            elif name == "attached":
                ok = source is not None and obj["id"] == source["attached-to"]
            elif name == "controller" and value in ("you", "opponent"):
                ok = source is not None and (obj["controller"] == source["controller"]) == (value == "you")
            else:
                ok = value in obj[name] if isinstance(obj[name], list) else value == obj[name]
            if not ok:
                return False
        return True
    return [id for id, obj in objects.items() if fits(obj)]


def _apply(layer, operation, obj):
    if layer == "7d":
        obj["power"], obj["toughness"] = obj["toughness"], obj["power"]
        return
    for name, value in operation.items():
        verb, _, field = name.partition("-")
        if layer == "2" and name == "controller" or layer in ("7a", "7b") and name in ("power", "toughness"):
            obj[name] = value
        elif layer == "7a" and name in ("add-power", "add-toughness"):  # for "equal to the number of", one effect for each
            obj[field] += value
        elif layer == "7c" and name in ("power", "toughness"):
            obj[name] += value
        elif layer == "6" and name == "lose-all":
            obj["keywords"], obj["card"] = [], None  # without its key, its card rules no longer match
        elif layer in ("4", "5", "6") and verb == "set":
            obj[field] = list(value)
        elif layer in ("4", "5", "6") and verb == "add":
            obj[field] = obj[field] + [v for v in value if v not in obj[field]]
        elif layer in ("4", "5", "6") and verb == "remove":
            obj[field] = [v for v in obj[field] if v not in value]
        else:
            raise NotImplementedError(f"Layer {layer} can't do {name!r} yet.")
