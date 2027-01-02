"""Reads costs such as "{T}, Sacrifice another creature", for abilities, spells and offers."""
import re

from .ability import rule
from .things import COUNTER, NUMBER, Unread, number, read_things
from .words import CARD_TYPES

MANA = r"(?:\{[^}]+\})+"
STARTS = r"\{|(?:pay|sacrifice|discard|exile|return|remove|put|tap|waterbend|blight|get|collect|exert) "  # of each part of a cost


def symbols(text):
    found = re.findall(r"\{([^}]+)\}", text)
    if any(not re.fullmatch(r"\d+|[WUBRGCX]|[WUBRG2]/[WUBRGP]", s) for s in found):
        raise Unread(text)
    return " ".join(found)


def read_cost(writer, text):
    """The parts of a cost, as slots of an action fact. `writer` is what the rules for its objects are added to."""
    found = {}

    def put(slot, value):
        if slot in found and slot != "pay-with":
            raise Unread(text)
        found[slot] = f"{found[slot]} {value}" if slot in found else value
    for part in re.split(rf", (?:and )?(?={STARTS})| and (?=sacrifice|pay|discard)", text, flags=re.I):
        if re.fullmatch(r"\{T\}", part):
            put("tap", "TRUE")
        elif re.fullmatch(MANA, part) or re.fullmatch(rf"pay {MANA}", part, re.I):
            put("cost", symbols(part))
        elif match := re.fullmatch(r"pay (\d+|X) life", part, re.I):
            if match[1] == "X":
                raise Unread(text)
            put("life", match[1])
        elif re.fullmatch(r"sacrifice ~", part, re.I):
            put("sacrifice", "TRUE")
        elif re.fullmatch(r"discard ~", part, re.I):
            put("discard", "TRUE")
        elif re.fullmatch(r"exile ~ from your hand", part, re.I):
            put("exile-from-hand", "TRUE")
        elif re.fullmatch(r"exile ~(?: from your graveyard)?", part, re.I):
            put("exile", "TRUE")
        elif re.fullmatch(r"exert ~", part, re.I):
            put("exert", "TRUE")
        elif re.fullmatch(r"return ~ to its owner's hand", part, re.I):
            put("to-hand", "TRUE")
        elif match := re.fullmatch(rf"remove ({NUMBER}) ({COUNTER}) counters? from ~", part, re.I):
            put("counters", f"{match[2]} {number(match[1])}")
        elif match := re.fullmatch(rf"put ({NUMBER}) ({COUNTER}) counters? on ~", part, re.I):
            put("counters", f"{match[2]} -{number(match[1])}")
        elif match := re.fullmatch(rf"waterbend (\{{(?:\d+|X)\}})", part, re.I):
            put("cost", symbols(match[1]))
            put("waterbend", "TRUE")
        elif match := re.fullmatch(rf"get ({NUMBER}) poison counters?", part, re.I):
            put("poison", number(match[1]))
        elif match := re.fullmatch(r"collect evidence (\d+)", part, re.I):
            put("pay-with", object_cost(writer, "exile", "a", "card from your graveyard", f" (total {match[1]}) (of mana-value)"))
        elif match := re.fullmatch(r"blight (\d+)", part, re.I):
            put("pay-with", object_cost(writer, f"blight-{match[1]}", "a", "creature you control"))
        elif match := re.fullmatch(rf"(sacrifice|discard|tap|exile|return) (another|{NUMBER}(?: other)?|X) (.+)", part, re.I):
            many, _, other = match[2].partition(" ")
            if many.lower() == "another":
                many, other = "a", "other"
            put("pay-with", object_cost(writer, match[1].lower(), many, f"{other} {match[3]}".strip()))
        else:
            raise Unread(text)
    for kind in ("life", "poison"):  # these are symbols in a cost, as mana is
        if kind in found:
            found["cost"] = f"{found.get('cost', '')} {kind}-{found.pop(kind)}".strip()
    return found


def cost_slots(cost):
    return " ".join(f"({slot} {value})" for slot, value in cost.items())


def object_cost(writer, does, many, text, more=""):
    """The name of a new cost of objects. `more` is more of the fact that states it."""
    name = f"{writer.unique()}-cost"
    many = "X" if many.upper() == "X" else number(many)
    if does == "discard" or does == "exile" and text.endswith(("card from your hand", "cards from your hand")):
        match = re.fullmatch(r"(?:(.+?) )?cards?(?: from your hand)?( at random)?", text)
        if not match or match[1] in ("other", "another"):
            raise Unread(text)
        kinds = f" (types {' '.join(card_types(match[1]))})" if match[1] else ""
        writer.facts.append(f"(object-cost (ability {name}) (does {does}) (count {many}) (from hand){kinds}{' (random TRUE)' if match[2] else ''})")
        return name
    if does == "return":
        match = re.fullmatch(r"(.+) to (?:its|their) owner'?s'? hand", text)
        if not match:
            raise Unread(text)
        text = match[1]
    things = read_things(text)
    if does == "tap" and "(eq {tapped} FALSE)" not in things.tests:
        raise Unread(text)
    if (things.kind == "zone-card") != (does == "exile") or things.kind == "stack-item":
        raise Unread(text)
    if things.kind == "permanent" and "(eq {controller} ?c)" not in things.tests:
        if does != "sacrifice":
            raise Unread(text)
        things.add("(eq {controller} ?c)")
    writer.facts.append(f"(object-cost (ability {name}) (does {does}) (count {many}){more})")
    patterns = things.pattern("p")
    writer.out.append(rule(f"{name}-choices", [
        f"(picking (id ?id) (ability {name}) (controller ?c) (source ?self))", *patterns],
        ["(assert (may-pick (for ?id) (object ?p)))"]))
    return name


def card_types(text):
    """The types in "artifact" or "enchantment, instant, or sorcery"."""
    words = re.split(r", or |, | or ", text)
    if len(words) > 1 and all(word in CARD_TYPES for word in words):
        return [CARD_TYPES[word] for word in words]
    things = read_things(text)
    match = re.fullmatch(r"\((?:member\$ (\w+)|any-of \(create\$ ([\w ]+)\)) \{types\}\)", things.tests[0]) if len(things.tests) == 1 else None
    if not match:
        raise Unread(text)
    return (match[1] or match[2]).split()
