"""Run a game that others join:  python -m magic3.server decks/apology-tour-deck.json --bots 3

Give one deck for every seat, or one for each. The game starts once every seat is taken, by clients (python -m magic3.client) or by
bots. The bots run in here with the engine's game in front of them, each with the playstyle its deck's file names.
"""
import argparse
import json
import sys

from ..engine.rules import describe_coverage
from .table import Table
from .tcp import PORT, Server


def main():
    parser = argparse.ArgumentParser(prog="magic3.server", description=__doc__.split("\n\n")[1])
    parser.add_argument("deck", nargs="+")
    parser.add_argument("--players", type=int, help="seats, if one deck is for all of them (default 4)")
    parser.add_argument("--bots", type=int, default=0, help="how many of the seats bots fill, from the last")
    parser.add_argument("--seed", type=int, help="play this game again. Whoever knows it and the decks could work out every library")
    parser.add_argument("--host", default="127.0.0.1", help="the address to listen on. The default is for this computer only")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--ignore-missing", action="store_true", help="play cards without rules as if they had no text")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    players = args.players or (len(args.deck) if len(args.deck) > 1 else 4)
    if len(args.deck) not in (1, players):
        parser.error("give one deck for everyone, or one for each")
    if players < 2 or not 0 <= args.bots <= players:
        parser.error("there must be two players or more, and no more bots than players")
    decks = []
    for path in args.deck:
        with open(path, encoding="utf-8") as file:
            decks.append(json.load(file))
        print(f"{path}:", *describe_coverage(decks[-1]), sep="\n")
    table = Table(decks if len(decks) > 1 else decks * players, args.seed, args.bots, "blank" if args.ignore_missing else "uncastable")
    server = Server(table, args.host, args.port)
    print(f"Waiting for {players - args.bots} of {players} players on {args.host}, port {server.port}.", flush=True)
    try:
        server.run()
    except KeyboardInterrupt:
        print("Stopped.")
        return
    if table.over:
        print(f"Turn {table.game.state.turn}: {table.over.reason}")


if __name__ == "__main__":
    main()
