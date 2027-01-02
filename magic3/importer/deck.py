"""Builds the deck file from a decklist and card data, and checks it against the Commander rules."""
import functools
import re
import unicodedata

from .cards import convert_card

NUMBER_WORDS = "zero one two three four five six seven eight nine ten".split()


class CardsNotFound(Exception):
    def __init__(self, missing):
        self.missing = missing  # name -> closest real name, or None
        lines = [name + (f" (did you mean {close}?)" if close else "") for name, close in missing.items()]
        super().__init__("Cards not found:\n  " + "\n  ".join(lines))


def build_deck(decklist, raw_cards, suggest):
    """raw_cards lines up with decklist.entries; suggest(name) gives a close name for a missing card."""
    missing = [e.name for e, raw in zip(decklist.entries, raw_cards) if raw is None]
    if missing:
        raise CardsNotFound({name: suggest(name) for name in missing})
    cards, labels, counts = {}, {}, {"commander": {}, "companion": {}, "main": {}}
    for entry, raw in zip(decklist.entries, raw_cards):
        card = convert_card(raw)
        key = card_key(card["name"])
        if cards.setdefault(key, card)["oracleId"] != card["oracleId"]:
            key += "-" + card["oracleId"][:8]
            cards[key] = card
        labels.setdefault(key, entry.categories)
        counts[entry.role][key] = counts[entry.role].get(key, 0) + entry.count
    return {
        "schemaVersion": 1,
        "name": decklist.name,
        "format": "commander",
        "source": decklist.source,
        "commanders": sorted(counts["commander"]),
        "companions": sorted(counts["companion"]),
        "main": [{"count": n, "card": key, **({"categories": labels[key]} if labels[key] else {})}
                 for key, n in sorted(counts["main"].items())],
        "cards": dict(sorted(cards.items())),
    }


def find_tokens(raw_cards, fetch):
    """The tokens that these cards make, for their pictures. The rules don't need them. fetch(identifiers) gets cards from Scryfall."""
    ids = dict.fromkeys(part["id"] for raw in raw_cards if raw for part in raw.get("all_parts", []) if part["component"] == "token")
    found = {}
    for raw in fetch([{"id": id} for id in ids]) if ids else []:
        for side, face in zip(("front", "back"), raw.get("card_faces", [raw]) if raw else []):
            token = {"name": face["name"], "scryfallId": raw["id"], "side": side, "colors": face.get("colors", raw.get("colors", [])),
                     **{size: face[size] for size in ("power", "toughness") if size in face}}
            found.setdefault((token["name"], *token["colors"], token.get("power"), token.get("toughness")), token)
    return list(found.values())


@functools.lru_cache(None)
def card_key(name):
    ascii_name = unicodedata.normalize("NFKD", name.replace("'", "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def check_deck(deck):
    """Commander deck construction problems, as readable warnings."""
    cards, warnings = deck["cards"], []
    commanders = [cards[key] for key in deck["commanders"]]
    size = len(commanders) + sum(item["count"] for item in deck["main"])
    if size != 100:
        warnings.append(f"The deck has {size} cards, not 100.")

    if not commanders:
        warnings.append("No commander is marked.")
    elif len(commanders) > 2 or (len(commanders) == 2 and not _can_pair(*commanders)):
        warnings.append(f"These can't be commanders together: {', '.join(c['name'] for c in commanders)}.")
    elif len(commanders) == 1 or not any(_is_background(c) for c in commanders):
        warnings += [f"{c['name']} can't be a commander." for c in commanders if not _can_lead(c)]

    for item in deck["main"]:
        card = cards[item["card"]]
        limit = _copy_limit(card)
        in_deck = item["count"] + deck["commanders"].count(item["card"])
        if limit is not None and in_deck > limit:
            warnings.append(f"{in_deck} copies of {card['name']}; the limit is {limit}.")

    identity = {color for c in commanders for color in c["colorIdentity"]}
    for card in cards.values():
        if commanders and not identity.issuperset(card["colorIdentity"]):
            warnings.append(f"{card['name']} is outside the commander's color identity.")
        if card["commanderLegality"] != "legal":
            warnings.append(f"{card['name']} is {card['commanderLegality'].replace('_', ' ')} in Commander.")
    return warnings


def _copy_limit(card):
    face = card["faces"][0]
    if "Basic" in face["supertypes"] or "A deck can have any number of cards named" in face["oracleText"]:
        return None
    match = re.search(r"A deck can have up to (\w+) cards named", face["oracleText"])
    return NUMBER_WORDS.index(match[1]) if match else 1


def _can_lead(card):
    face = card["faces"][0]
    if "can be your commander" in face["oracleText"]:
        return True
    return "Legendary" in face["supertypes"] and (
        "Creature" in face["types"] or "Vehicle" in face["subtypes"]
        or ("Spacecraft" in face["subtypes"] and "power" in face))


def _is_background(card):
    return "Background" in card["faces"][0]["subtypes"]


def _can_pair(a, b):
    """Whether two cards can be commanders together, by any one partner ability (rules 702.124f to 702.124m)."""
    front, other = a["faces"][0], b["faces"][0]
    if not all("Legendary" in face["supertypes"] for face in (front, other)):
        return False
    if _partner_words(front) & _partner_words(other):  # partner, or the same words after a dash
        return True
    if _partner_with(front, other) and _partner_with(other, front):
        return True
    return _pairs_with(front, other) or _pairs_with(other, front)


def _partner_words(face):
    return set(re.findall(r"^Partner(?:—[^(\n]*[^(\s])?(?= *(?:\(|$))", face["oracleText"], re.MULTILINE))


def _partner_with(face, other):
    return bool(re.search(rf"^Partner with {re.escape(other['name'])} *(?:\(|$)", face["oracleText"], re.MULTILINE))


def _pairs_with(face, other):
    """The abilities that only one of the two has."""
    if "Choose a Background" in face["oracleText"] and {"Background"} <= set(other["subtypes"]) and "Enchantment" in other["types"]:
        return True
    return "Doctor's companion" in face["oracleText"] and "Creature" in other["types"] and set(other["subtypes"]) == {"Time Lord", "Doctor"}
