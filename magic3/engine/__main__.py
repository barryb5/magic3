"""Watch the engine play:  python3 -m magic3.engine decks/apology-tour-deck.json

Every seat plays the same deck, with a bot for the playstyle its file names: aggro, control, value, big-spells, tribal, punisher or copy-commander.
A card whose text has no rules yet can't be played, so this says little about how good the deck is.
"""
import argparse
import json

from ..bot.styles import bot_for
from .game import Game
from .rules import describe_coverage


def describe(event):
    details = " ".join(f"{k}={v}" for k, v in event.items() if k not in ("action", "turn", "step") and v is not None)
    return f"  {event['step']:<17} {event['action']:<18} {details}"


def main():
    parser = argparse.ArgumentParser(prog="magic3.engine", description=__doc__.split("\n\n")[1])
    parser.add_argument("deck")
    parser.add_argument("--turns", type=int, default=8, help="turns to play, counting every player's")
    parser.add_argument("--players", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--whiteboard", action="store_true", help="also show every edit to the plans and actions")
    parser.add_argument("--ignore-missing", action="store_true", help="play cards without rules as if they had no text")
    parser.add_argument("--coverage", action="store_true", help="only say which cards have no rules, and why")
    args = parser.parse_args()
    with open(args.deck, encoding="utf-8") as file:
        deck = json.load(file)

    print(*describe_coverage(deck), sep="\n")
    if args.coverage:
        return

    game = Game([deck] * args.players, args.seed, unsupported="blank" if args.ignore_missing else "uncastable")
    if args.whiteboard:
        shown = {"todo", "action", "proposal", "trigger-pending", "effect", "resolving"}
        game.board.on_edit = lambda writer, verb, fact: \
            fact.kind in shown and print(f"      [{writer}] {verb} {fact}")
    game.start()
    bots = [bot_for(deck, game, player) for player in range(args.players)]
    printed, turn = 0, 0
    while game.decision and game.state.turn <= args.turns:
        game.answer(game.decision.id, bots[game.decision.player].choose(game.decision))
        for event in game.log[printed:]:
            if event["turn"] > args.turns:
                break
            if event["turn"] != turn:
                turn = event["turn"]
                print(f"\nTurn {turn}")
            if event["action"] != "begin-step":
                print(describe(event))
        printed = len(game.log)


if __name__ == "__main__":
    main()
