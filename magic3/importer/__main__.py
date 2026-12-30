"""Import a deck: python -m magic3.importer <Archidekt link or text file> [-o deck.json]"""
import argparse
import json
import sys
import time
from pathlib import Path

from ..engine.rules import describe_coverage
from .deck import CardsNotFound, build_deck, card_key, check_deck
from .scryfall import ApiError, Scryfall, http_json
from .sources import DecklistError, archidekt_deck_id, parse_archidekt, parse_text


def load_decklist(source, transport):
    deck_id = archidekt_deck_id(source)
    if deck_id is not None:
        status, reply = transport(f"https://archidekt.com/api/decks/{deck_id}/", None)
        if status != 200:
            raise ApiError(f"Archidekt returned {status}: {reply.get('error', 'no details')}")
        return parse_archidekt(reply)
    if "://" in source:
        raise DecklistError("Only Archidekt deck links are supported. For other sites, export the deck as text.")
    path = Path(source)
    return parse_text(path.read_text(encoding="utf-8-sig"), path.stem, path.name)


def main(argv=None, transport=http_json, sleep=time.sleep):
    parser = argparse.ArgumentParser(prog="python -m magic3.importer", description="Import a Commander deck.")
    parser.add_argument("source", help="Archidekt deck link, or a text file with one card per line")
    parser.add_argument("-o", "--output", type=Path, help="file to write (default: decks/<deck name>.json)")
    args = parser.parse_args(argv)
    try:
        decklist = load_decklist(args.source, transport)
        scryfall = Scryfall(transport, sleep)
        raw_cards = scryfall.fetch(
            [{"id": e.scryfall_id} if e.scryfall_id else {"name": e.name} for e in decklist.entries])
        deck = build_deck(decklist, raw_cards, scryfall.suggest)
        path = args.output or Path("decks") / f"{card_key(deck['name']) or 'deck'}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(deck, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (ApiError, CardsNotFound, DecklistError, OSError, UnicodeDecodeError) as error:
        print(f"Import failed. {error}", file=sys.stderr)
        return 1

    total = sum(e.count for e in decklist.entries)
    print(f"{deck['name']}: {total} cards, {len(deck['cards'])} different")
    print("Commander:", ", ".join(deck["cards"][key]["name"] for key in deck["commanders"]) or "none")
    if decklist.skipped:
        print(f"Skipped {decklist.skipped} cards listed outside the deck, such as a maybeboard.")
    for warning in decklist.warnings + check_deck(deck):
        print("Warning:", warning)
    print(*describe_coverage(deck), sep="\n")
    print("Saved to", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
