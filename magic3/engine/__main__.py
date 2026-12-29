"""Watch the engine play:  python3 -m magic3.engine decks/apology-tour-deck.json

Every seat plays the same deck: it makes a land drop, casts the most expensive thing it can, attacks the next player
with everything, blocks whenever it can, then passes.
A card whose text has no rules yet can't be played, so this says little about how good the deck is.
"""
import argparse
import json

from ..importer.deck import card_key
from .game import Game
from .rules import coverage


def choose(game, decision, values):
    """`values` gives the mana value of each card key. Other choices go to the first option, except as below."""
    def rank(option):
        data = option.data or {}
        action = data.get("action")
        if action:
            value = values[data["card"]] if action == "cast" else 0
            if "loyalty" in data:
                return 1.5, 0
            return {"play-land": 3, "cast": 2, "pass": 1}.get(action, 0), value
        return data.get("keep") or data.get("accept") or data.get("lethal") or data.get("x") or 0, 0
    options = decision.options
    if decision.kind == "priority" and game.state.zone("stack"):
        if game.state.objects[game.state.zone("stack")[-1]].controller == decision.player:
            options = [o for o in options if o.data["action"] == "pass"]  # don't respond to yourself
    if decision.kind == "target":  # aim at someone else if possible
        def mine(option):
            obj = game.state.objects.get(option.data.get("object"))
            return option.data.get("player") == decision.player or obj is not None and obj.controller == decision.player
        options = sorted(options, key=mine)
        return options[0].id
    return max(options, key=rank).id


def mana_values(deck):
    return {card_key(face["name"]): card["manaValue"] for card in deck["cards"].values() for face in card["faces"]}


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
    parser.add_argument("--coverage", action="store_true", help="only list which cards have rules")
    args = parser.parse_args()
    with open(args.deck) as file:
        deck = json.load(file)

    found = coverage(deck)
    if args.coverage:
        for state, cards in found.items():
            print(f"{state} ({len(cards)}): {', '.join(sorted(cards))}\n")
        return
    print(f"{len(found['covered'])} card faces have rules; {len(found['missing']) + len(found['outdated'])} don't.")

    game = Game([deck] * args.players, args.seed, unsupported="blank" if args.ignore_missing else "uncastable")
    if args.whiteboard:
        shown = {"todo", "action", "proposal", "trigger-pending", "effect", "resolving"}
        game.board.on_edit = lambda writer, verb, fact: \
            fact.kind in shown and print(f"      [{writer}] {verb} {fact}")
    game.start()
    values = mana_values(deck)
    printed, turn = 0, 0
    while game.decision and game.state.turn <= args.turns:
        game.answer(game.decision.id, choose(game, game.decision, values))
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
