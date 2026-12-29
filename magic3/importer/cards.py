"""Converts Scryfall card objects to our own card format."""
import re

SUPERTYPES = {"Basic", "Legendary", "Ongoing", "Snow", "World"}
STATS = ("power", "toughness", "loyalty", "defense")

# Fields we convert, then fields about printing, prices and links that have no effect on play.
# Anything else is kept under "extra".
CONVERTED = {
    "card_faces", "cmc", "color_identity", "color_indicator", "colors", "id", "keywords", "layout",
    "legalities", "mana_cost", "name", "oracle_id", "oracle_text", "produced_mana", "type_line", *STATS}
IGNORED = set("""
    all_parts arena_id artist artist_id artist_ids booster border_color card_back_id
    cardmarket_id collector_number content_warning digital edhrec_rank finishes flavor_name flavor_text foil
    frame frame_effects full_art game_changer game_changer_category games highres_image illustration_id image_status image_updated_at
    image_uris lang mtgo_foil_id mtgo_id multiverse_ids nonfoil object oversized penny_rank preview prices
    printed_name printed_text printed_type_line prints_search_uri promo promo_types purchase_uris rarity
    related_uris released_at reprint reserved resource_id rulings_uri scryfall_set_uri scryfall_uri
    security_stamp set set_id set_name set_search_uri set_type set_uri story_spotlight tcgplayer_etched_id
    tcgplayer_id textless uri variation variation_of watermark""".split())


def convert_card(raw):
    if raw["layout"] == "reversible_card":
        # One card printed on both sides, with its rules only on the faces.
        raw = {"layout": "normal", **{k: v for k, v in raw.items() if k not in ("card_faces", "layout")},
               **raw["card_faces"][0]}
    return {
        "oracleId": raw["oracle_id"],
        "scryfallId": raw["id"],
        "name": raw["name"],
        "layout": raw["layout"],
        "manaValue": _number(raw["cmc"]),
        "colorIdentity": raw["color_identity"],
        "keywords": raw["keywords"],
        "producedMana": raw.get("produced_mana", []),
        "commanderLegality": raw["legalities"]["commander"],
        "faces": [_face(face) for face in raw.get("card_faces", [raw])],
        "extra": {k: v for k, v in raw.items() if k not in CONVERTED | IGNORED},
    }


def _face(raw):
    supertypes, types, subtypes = _split_types(raw["type_line"])
    cost = _mana_cost(raw.get("mana_cost"))
    face = {
        "name": raw["name"],
        "manaCost": cost,
        # Split and Adventure faces carry no colors of their own.
        "colors": raw["colors"] if "colors" in raw else _colors(cost),
        "supertypes": supertypes,
        "types": types,
        "subtypes": subtypes,
        "oracleText": raw.get("oracle_text", ""),
    }
    if "color_indicator" in raw:
        face["colorIndicator"] = raw["color_indicator"]
    for stat in STATS:
        if stat in raw:
            text = raw[stat]
            face[stat] = {"raw": text, "value": int(text) if re.fullmatch(r"[+-]?\d+", text) else None}
    return face


def _split_types(type_line):
    left, _, right = type_line.partition(" — ")
    words = left.split()
    subtypes = [s.replace("_", " ") for s in right.replace("Time Lord", "Time_Lord").split()]
    return [w for w in words if w in SUPERTYPES], [w for w in words if w not in SUPERTYPES], subtypes


def _mana_cost(raw):
    if not raw:
        return None  # no mana cost, which is not the same as {0}
    symbols = re.findall(r"\{([^}]+)\}", raw)
    return {"raw": raw, "symbols": symbols, "manaValue": sum(map(_symbol_value, symbols))}


def _symbol_value(symbol):
    if symbol in ("X", "Y", "Z"):
        return 0
    return max(int(part) if part.isdigit() else 1 for part in symbol.split("/"))


def _colors(cost):
    symbols = "".join(cost["symbols"]) if cost else ""
    return [c for c in "WUBRG" if c in symbols]


def _number(value):
    return int(value) if value == int(value) else value
