"""See how cards are read:  python3 -m magic3.parser decks/apology-tour-deck.json --card "Path to Exile"

Files are decks from the importer, or lists of cards in the same format. Without --card or -o it lists the cards the
parser can't read, with the clauses that stopped it, whether or not they have hand-written rules.
"""
import argparse
import json
import re
import sys
from pathlib import Path

from . import parse_face

TITLE = re.compile(r"^; === (.+) ===\n", re.M)


def readings(cards):
    """Every card face the parser can read, with its text and its rules, in order of name."""
    found = {}
    for card in cards:
        for number, face in enumerate(card["faces"]):
            parsed = parse_face(card, number)
            if parsed.clips is not None:
                text = "".join(f"; {line}\n" for line in face["oracleText"].split("\n") if line)
                found[face["name"]] = f"; === {face['name']} ===\n{text}\n{parsed.clips.strip()}".strip() + "\n"
    return "\n".join(found[name] for name in sorted(found))


def split_readings(text):
    """The other way round: name -> its part of the text."""
    parts = TITLE.split(text)[1:]
    return {name: body.strip() for name, body in zip(parts[::2], parts[1::2])}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m magic3.parser", description=__doc__.split("\n\n")[1])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--card", help="show the rules for this card")
    parser.add_argument("-o", "--output", type=Path, help="save the rules of every card that can be read")
    args = parser.parse_args(argv)
    cards = []
    for path in args.files:
        data = json.loads(path.read_text(encoding="utf-8"))
        cards += data["cards"].values() if isinstance(data, dict) else data
    if args.card:
        cards = [c for c in cards if args.card.lower() in (c["name"].lower(), *(f["name"].lower() for f in c["faces"]))]
        if not cards:
            print(f"No card is called {args.card}.", file=sys.stderr)
            return 1
        print(readings(cards))
    if args.output:
        args.output.write_text(readings(cards), encoding="utf-8")
        print("Saved to", args.output)
        return 0
    faces = [(face["name"], parse_face(card, number)) for card in cards for number, face in enumerate(card["faces"])]
    if not args.card:
        print(f"The parser reads {sum(p.clips is not None for _, p in faces)} of {len(faces)} card faces.")
    for name, parsed in faces:
        for clause in parsed.problems:
            print(f"  {name}: {clause}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
