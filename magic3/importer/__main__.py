"""Import a deck:  python -m magic3.importer <Archidekt link or text file> --bracket 3 [-o deck.json]

A deck's bracket is needed the first time, and kept when it is imported again.

Moxfield refuses programs, so copy the list on the deck's page (More, Download / Export, Copy for Moxfield), then:
python -m magic3.importer <Moxfield link> --paste --bracket 3
"""
import argparse
import json
import sys
import time
from pathlib import Path

from ..bot.styles import STYLES
from ..brackets import BRACKETS, bracket_of
from ..engine.rules import describe_coverage
from .deck import CardsNotFound, build_deck, card_key, check_deck, find_tokens
from .scryfall import ApiError, Scryfall, http_json
from .sources import DecklistError, archidekt_deck_id, moxfield_link, parse_archidekt, parse_text


def clipboard():
    import tkinter  # only needed here, and not every Python has it
    window = tkinter.Tk()
    window.withdraw()
    try:
        return window.clipboard_get()
    except tkinter.TclError:
        raise DecklistError("There is no text on the clipboard.") from None
    finally:
        window.destroy()


def load_decklist(source, transport, paste=None):
    link = moxfield_link(source)
    if paste:
        return parse_text(paste(), "", link or source, moxfield=bool(link))
    if link:
        raise DecklistError("Moxfield doesn't let programs read its decks. On the deck's page, choose More, Download / Export, then "
                            "Copy for Moxfield, and run this again with --paste at the end.")
    deck_id = archidekt_deck_id(source)
    if deck_id is not None:
        status, reply = transport(f"https://archidekt.com/api/decks/{deck_id}/", None)
        if status != 200:
            raise ApiError(f"Archidekt returned {status}: {reply.get('error', 'no details')}")
        return parse_archidekt(reply)
    if "://" in source:
        raise DecklistError("Only Archidekt and Moxfield deck links are supported. For other sites, export the deck as text.")
    path = Path(source)
    return parse_text(path.read_text(encoding="utf-8-sig"), path.stem, path.name)


def with_playstyle(deck, style, before):
    """The deck with the playstyle asked for, or the one its file had before."""
    style = style or (before or {}).get("playstyle")
    return _with(deck, "playstyle", style) if style else deck


def with_bracket(deck, bracket, before):
    """The deck with the bracket asked for, or the one its file had before. Nothing else says what it is, so there must be one."""
    bracket = bracket or bracket_of(before or {})
    if not bracket:
        raise DecklistError(f"The deck needs a bracket. Run this again with --bracket and a number from {BRACKETS[0]} to {BRACKETS[-1]}.")
    return _with(deck, "bracket", bracket)


def _with(deck, key, value):  # the cards are long, so they stay last
    cards = {"cards": deck["cards"]} if "cards" in deck else {}
    return {**{k: v for k, v in deck.items() if k != "cards"}, key: value, **cards}


def main(argv=None, transport=http_json, sleep=time.sleep, paste=clipboard):
    parser = argparse.ArgumentParser(prog="python -m magic3.importer", description="Import a Commander deck.")
    parser.add_argument("source", help="Archidekt or Moxfield deck link, or a text file with one card per line")
    parser.add_argument("--paste", action="store_true", help="take the list from the clipboard, as for Moxfield decks")
    parser.add_argument("--name", help="what to call the deck (default: its name there, or its commander's)")
    parser.add_argument("-o", "--output", type=Path, help="file to write (default: decks/<deck name>.json)")
    parser.add_argument("--playstyle", choices=sorted(STYLES), help="how bots should play it (default: as before, or for value)")
    parser.add_argument("--bracket", type=int, choices=BRACKETS,
                        help="its Commander bracket. Decks only meet others of the same one (default: as before; a new deck needs it)")
    args = parser.parse_args(argv)
    try:
        decklist = load_decklist(args.source, transport, paste if args.paste else None)
        decklist.name = args.name or decklist.name or next((e.name for e in decklist.entries if e.role == "commander"), "deck")
        scryfall = Scryfall(transport, sleep)
        raw_cards = scryfall.fetch(
            [{"id": e.scryfall_id} if e.scryfall_id else {"name": e.name} for e in decklist.entries])
        deck = build_deck(decklist, raw_cards, scryfall.suggest)
        if tokens := find_tokens(raw_cards, scryfall.fetch):
            deck["tokens"] = tokens
        path = args.output or Path("decks") / f"{card_key(deck['name']) or 'deck'}.json"
        before = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        deck = with_bracket(with_playstyle(deck, args.playstyle, before), args.bracket, before)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(deck, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (ApiError, CardsNotFound, DecklistError, OSError, UnicodeDecodeError) as error:
        print(f"Import failed. {error}", file=sys.stderr)
        return 1

    total = sum(e.count for e in decklist.entries)
    print(f"{deck['name']}: {total} cards, {len(deck['cards'])} different")
    print("Commander:", ", ".join(deck["cards"][key]["name"] for key in deck["commanders"]) or "none")
    if decklist.skipped:
        print(f"Skipped {decklist.skipped} card{'s' * (decklist.skipped != 1)} listed outside the deck, such as a maybeboard.")
    for warning in decklist.warnings + check_deck(deck):
        print("Warning:", warning)
    print(*describe_coverage(deck), sep="\n")
    print("Saved to", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
