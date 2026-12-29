"""Where decklists come from: an Archidekt deck or a plain text list."""
import re
from dataclasses import dataclass, field


class DecklistError(Exception):
    pass


@dataclass
class Entry:
    name: str
    count: int
    role: str = "main"  # "commander", "companion" or "main"
    scryfall_id: str | None = None
    categories: list[str] = field(default_factory=list)  # the owner's own labels, most important first


@dataclass
class Decklist:
    name: str
    entries: list[Entry]
    source: str
    skipped: int = 0  # cards listed but not in the deck, such as a maybeboard
    warnings: list[str] = field(default_factory=list)


def archidekt_deck_id(url):
    match = re.match(r"(?:https?://)?(?:www\.)?archidekt\.com/decks/(\d+)", url, re.IGNORECASE)
    return int(match[1]) if match else None


def parse_archidekt(data):
    categories = {c["name"]: c for c in data["categories"]}
    entries, skipped = [], 0
    for item in data["cards"]:
        # Archidekt goes by the first category; the rest are only labels.
        category = categories.get(item["categories"][0], {}) if item["categories"] else {}
        if not category.get("includedInDeck", True):
            skipped += item["quantity"]
            continue
        role = "companion" if item["companion"] else "commander" if category.get("isPremier") else "main"
        card = item["card"]
        entries.append(Entry(card["oracleCard"]["name"], item["quantity"], role, card["uid"], item["categories"]))
    if not entries:
        raise DecklistError("The Archidekt deck has no cards in it.")
    warnings = []
    if data.get("customCards"):
        warnings.append(f"{len(data['customCards'])} custom card(s) were left out; Scryfall has no data for them.")
    return Decklist(data["name"], entries, f"https://archidekt.com/decks/{data['id']}", skipped, warnings)


SECTIONS = {"commander": "commander", "commanders": "commander", "companion": "companion",
            "deck": "main", "main": "main", "mainboard": "main",
            "sideboard": None, "maybeboard": None, "considering": None}

LINE = re.compile(r"""
    (?:(?P<count>\d+)x?\s+)?
    (?P<name>.+?)
    (?:\s+\((?P<set>\w{2,6})\)(?:\s+[\w★†-]+)?)?   # printing: (C21) 263
    (?P<tags>(?:\s+(?:\*\w+\*|\[[^\]]*\]|\^[^^]*\^))*)  # *CMDR*, *F*, [Category], ^label^
    \s*$""", re.VERBOSE)


def parse_text(text, name, source="text"):
    entries, skipped, section = [], 0, "main"
    for line in map(str.strip, text.splitlines()):
        if not line or line.startswith(("#", "//")):
            continue
        header = line.rstrip(":").lower()
        if header in SECTIONS:
            section = SECTIONS[header]
            continue
        match = LINE.match(line)
        count, tags = int(match["count"] or 1), match["tags"].lower()
        role = section
        if "{nodeck}" in tags:
            role = None
        elif "*cmdr*" in tags or "[commander" in tags:
            role = "commander"
        if role is None:
            skipped += count
        else:
            entries.append(Entry(match["name"], count, role))
    if not entries:
        raise DecklistError("The decklist has no cards in it.")
    return Decklist(name, entries, source, skipped)
