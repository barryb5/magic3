"""Run a game that others join:  python -m magic3.server decks/apology-tour-deck.json --bots 3

Give one deck for every seat, or one for each. Different decks only meet if their files give the same bracket. The game starts once every
seat is taken, by clients (python -m magic3.client) or by bots. With --watch, bots take every seat and web pages show several
games, the most unusual first. With --league, every set of four decks of the same bracket plays in turn, without end, and the pages also
show a leaderboard, which is saved as leaderboard.md with the replays. The bots run with the engine's game in front of
them, each with the playstyle its deck's file names.
"""
import argparse
import errno
import json
import os
import random
import sys
import threading
import time
from pathlib import Path

from ..brackets import BracketError, check_brackets, check_one_bracket
from ..engine.rules import describe_coverage
from .games import LIMIT, Games, Recording, play_all
from .league import League
from .table import Table
from .tcp import PORT, Server
from .web import WebServer, pictures, seat_names, token_pictures

MOST = 40  # replays of a league to keep


def main(argv=None):
    parser = argparse.ArgumentParser(prog="magic3.server", description=__doc__.split("\n\n")[1])
    parser.add_argument("deck", nargs="*", help="with --watch and no deck, only saved games are shown")
    parser.add_argument("--players", type=int, help="seats, if one deck is for all of them (default 4)")
    parser.add_argument("--bots", type=int, default=0, help="how many of the seats bots fill, from the last")
    parser.add_argument("--seed", type=int, help="play this game again. Whoever knows it and the decks could work out every library")
    parser.add_argument("--host", default="127.0.0.1", help="the address to listen on. The default is for this computer only")
    parser.add_argument("--port", type=int, default=PORT, help=f"default {PORT}")
    parser.add_argument("--watch", action="store_true", help="bots play every seat, and you watch in a browser")
    parser.add_argument("--games", type=int, default=8, help="how many games to watch (default 8). The seed goes up by 1 for each")
    parser.add_argument("--league", action="store_true",
                        help="the decks play each other in every pod of their bracket, until you stop it. With no deck, all in the folder decks")
    parser.add_argument("--workers", type=int, help="how many games to play at once (default half of the processors)")
    parser.add_argument("--replays", default="replays", metavar="FOLDER",
                        help="where games in which something odd happened are saved, and a league's results and leaderboard")
    parser.add_argument("--ignore-missing", action="store_true", help="play cards without rules as if they had no text")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    args.workers = args.workers or max(1, (os.cpu_count() or 2) // 2)
    if args.league:
        return league(parser, args)
    players = args.players or (len(args.deck) if len(args.deck) > 1 else 4)
    if args.watch and not args.deck:
        return watch(Games([], args.replays), [], args.host, args.port, None)
    if len(args.deck) not in (1, players):
        parser.error("give one deck for everyone, or one for each")
    if players < 2 or not 0 <= args.bots <= players:
        parser.error("there must be two players or more, and no more bots than players")
    if args.games < 1:
        parser.error("there must be a game to watch")
    decks = []
    for path in args.deck:
        with open(path, encoding="utf-8") as file:
            decks.append(json.load(file))
    try:
        check_one_bracket(list(zip(args.deck, decks)))
    except BracketError as problem:
        parser.error(str(problem))
    for path, deck in zip(args.deck, decks):
        print(f"{path}:", *describe_coverage(deck), sep="\n")
    decks = decks if len(decks) > 1 else decks * players
    missing = "blank" if args.ignore_missing else "uncastable"
    if args.watch:
        seed = random.randrange(1_000_000) if args.seed is None else args.seed
        shown = {"cards": pictures(decks), "tokens": token_pictures(decks)}
        games = Games([Recording(seat_names(decks), seed + n, shown) for n in range(args.games)], args.replays)
        return watch(games, decks, args.host, args.port, missing, args.workers)
    table = Table(decks, args.seed, args.bots, missing)
    server = start(Server, table, args.host, args.port)
    print(f"Waiting for {players - args.bots} of {players} players on {args.host}, port {server.port}.", flush=True)
    try:
        server.run()
    except KeyboardInterrupt:
        print("Stopped.")
        return
    if table.over:
        print(f"Turn cycle {table.game.state.cycle}: {table.over.reason}")


def start(kind, shown, host, port):
    """A server of this kind. If it can't listen there, the command ends and says why."""
    try:
        return kind(shown, host, port)
    except OSError as problem:
        if problem.errno == errno.EADDRINUSE:
            sys.exit(f"Port {port} is in use. Stop what is using it, or pick another with --port.")
        if problem.errno == errno.EACCES:  # Windows says this of some ports in use, and of those it keeps for itself
            sys.exit(f"Port {port} is in use, or this computer doesn't allow it ({problem.strerror}). Pick another with --port.")
        sys.exit(f"Can't listen on {host}, port {port}: {problem.strerror or problem}")


def serve(games, host, port):
    server = start(WebServer, games, host, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Watch at http://{host}:{server.port}  (Ctrl+C stops it)", flush=True)


def league(parser, args):
    """Plays pod after pod of each bracket and serves the leaderboard, until this is stopped. Results are added to those of earlier runs."""
    paths, size = [Path(path) for path in args.deck] or sorted(Path("decks").glob("*.json")), args.players or 4
    if size < 2:
        parser.error("there must be two players or more")
    decks = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in paths}
    missing = "blank" if args.ignore_missing else "uncastable"
    try:
        check_brackets([(path, decks[path.stem]) for path in paths])
        table = League(decks, Path(args.replays) / "results.jsonl", size)
    except BracketError as problem:
        parser.error(str(problem))
    shown = {key: {"cards": pictures([deck]), "tokens": token_pictures([deck])} for key, deck in decks.items()}
    games = Games([], args.replays, MOST, table)
    serve(games, args.host, args.port)
    playing = []
    try:
        with play_all(games, [], missing, args.workers) as play:
            while True:
                while len(playing) < args.workers + 2:  # some wait, so that no process does
                    seed, seats = table.next()
                    seen = {"cards": {name: at for key in seats for name, at in shown[key]["cards"].items()},
                            "tokens": [token for key in seats for token in shown[key]["tokens"]]}
                    playing.append(games.add(Recording([table.names[key] for key in seats], seed, seen, seats=seats, spare=True)))
                    play.start(playing[-1], [decks[key] for key in seats], LIMIT)
                play.until(lambda: any(game.over for game in playing))
                for game in [game for game in playing if game.over]:
                    playing.remove(game)
                    print(f"Game {game.seed}, turn cycle {game.last['cycle']}: {game.over}", flush=True)
    except KeyboardInterrupt:
        print("Stopped.")


def watch(games, decks, host, port, missing, workers=1):
    """Plays the games and serves them from another thread. The replays can be watched until this is stopped."""
    serve(games, host, port)
    playing = [game for game in games.all.values() if not game.path]
    try:
        if playing:
            with play_all(games, decks, missing, min(len(playing), workers)) as play:
                for game in playing:
                    play.until(lambda: game.over)
                    print(f"Game {game.seed}, turn cycle {game.last['cycle']}: {game.over}" + f" Saved as {game.path}." * bool(game.path), flush=True)
        while True:
            games.settle()
            time.sleep(1)  # Windows can't interrupt a wait without an end
    except KeyboardInterrupt:
        games.stop()
        print("Stopped.")


if __name__ == "__main__":
    main()
