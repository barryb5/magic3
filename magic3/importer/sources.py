"""Where decklists come from: an Archidekt deck, or a list as text, such as one that Moxfield copies."""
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
    skipped: int = 0  # cards listed but not in the deck, such as a maybeboard or sideboard
    warnings: list[str] = field(default_factory=list)


def archidekt_deck_id(url):
    match = re.match(r"(?:https?://)?(?:www\.)?archidekt\.com/decks/(\d+)", url, re.IGNORECASE)
    return int(match[1]) if match else None


def moxfield_link(url):
    """The plain address of a Moxfield deck, or None. Moxfield refuses programs, so its decks come as copied text."""
    match = re.match(r"(?:https?://)?(?:www\.)?moxfield\.com/decks/([\w-]+)", url, re.IGNORECASE)
    return f"https://moxfield.com/decks/{match[1]}" if match else None


def parse_archidekt(data):
    categories = {c["name"]: c for c in data["categories"]}
    entries, skipped = [], 0
    for item in data["cards"]:
        # Archidekt goes by the first category; the rest are only labels. It may count a sideboard as part of the deck.
        first = item["categories"][0] if item["categories"] else ""
        category = categories.get(first, {})
        if first.lower() == "sideboard" or not category.get("includedInDeck", True):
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
            "about": None, "sideboard": None, "maybeboard": None, "considering": None}

LINE = re.compile(r"""
    (?:(?P<count>\d+)x?\s+)?
    (?P<name>.+?)
    (?:\s+\((?P<set>\w{2,6})\)(?:\s+[\w★†-]+)?)?   # printing: (C21) 263
    (?P<tags>(?:\s+(?:\*\w+\*|\[[^\]]*\]|\^[^^]*\^))*)  # *CMDR*, *F*, [Category], ^label^
    \s*$""", re.VERBOSE)


def parse_text(text, name, source="text", moxfield=False):
    """With `moxfield`, the list is known to be from there, so the first card is the commander if nothing else says which is."""
    entries, skipped, section, warnings = [], 0, "main", []
    printed = True  # whether every card says which printing it is
    last = []  # the cards since the last empty line or header, each with whether it was skipped
    header = None
    for line in map(str.strip, text.splitlines()):
        if not line:
            last = []
        if not line or line.startswith(("#", "//")):
            continue
        if header == "about":
            if line.lower().startswith("name "):
                name = name or line[5:]
                continue
        if line.rstrip(":").lower() in SECTIONS:
            header, last = line.rstrip(":").lower(), None
            section = SECTIONS[header]
            if header == "about":
                warnings.append("This list is for Arena, so cards that Arena doesn't have may be missing from it.")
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
        entry = Entry(match["name"].replace(" // ", " / ").replace(" / ", " // "), count, role or "main")
        if role is not None:
            entries.append(entry)
            printed = printed and bool(match["set"])
        if last is not None:  # those right below a header are in its section
            last.append((entry, role is None))
    if not any(entry.role == "commander" for entry in entries):
        skipped -= _mark_commanders(entries, last or [], printed, moxfield)
    if not entries:
        raise DecklistError("The decklist has no cards in it.")
    return Decklist(name, entries, source, skipped, warnings)


def _mark_commanders(entries, last, printed, moxfield):
    """Finds the commanders of a list that doesn't say, as Moxfield copies it: last, after an empty line, or first, before the rest
    in order. Returns how many of them had been skipped as part of the sideboard."""
    apart = [entry for entry, _ in last]
    if 1 <= len(apart) <= 2 and all(entry.count == 1 for entry in apart) and len(entries) > len(apart):
        if all(skipped for _, skipped in last):
            entries += apart
        elif sum(entry.count for entry in entries) != 100:  # the last cards of any list may have a gap before them
            apart = []
        for entry in apart:
            entry.role = "commander"
        if apart:
            return sum(skipped for _, skipped in last)
    names = [entry.name.casefold() for entry in entries]
    for many in (1, 2):
        rest = names[many:]
        if printed and len(rest) >= 10 and rest == sorted(rest) and names[many - 1] > rest[0]:
            for entry in entries[:many]:
                entry.role = "commander"
            return 0
    if moxfield and entries:
        entries[0].role = "commander"
    return 0
