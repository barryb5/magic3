"""Play in a terminal:  python -m magic3.client

It knows only what the server sends it, and nothing in the engine. Type the number of an option to pick it, or:
  b         show the table
  t <name>  show the text of a card in sight
  p         pass whenever you may, until the next turn begins
  h         show this
  q         leave. The server keeps your seat, for whoever has the token
"""
import argparse
import socket
import sys
import threading

from .server.messages import (SERVER, DecisionReply, DecisionRequest, Events, GameOver, Join, Joined, Look, Rejected, Snapshot, Waiting,
                              decode, encode)
from .server.tcp import PORT

ZONES = {"battlefield": "play", "stack": "the stack", "exile": "exile", "command": "the command zone"}  # the others have owners
PLAIN = {  # what is said of an event: "{who}" is its player, and a verb after it agrees
    "extra-turn": "{who} will take an extra turn.", "become-day": "It becomes day.", "become-night": "It becomes night.",
    "draw-from-empty": "{who} can't draw: the library is empty.", "keep-hand": "{who} keep{s} the hand.", "mulligan": "{who} take{s} a mulligan.",
    "draw-card": "{who} draw{s} {card}.", "reveal": "{who} reveal{s} {card}.", "shuffle": "{who} shuffle{s} a library.",
    "dig": "{who} look{s} at {amount} cards from the top of a library.", "scry": "{who} scr{ies} {amount}.", "surveil": "{who} surveil{s} {amount}.",
    "cast": "{who} cast{s} {card}.", "activate": "{who} activate{s} {object}.", "trigger": "{object} triggers.", "copy": "{who} cop{ies} {object}.",
    "new-targets": "{object} may have new targets.", "counter": "{object} is countered.", "fizzle": "{object} has no legal target left.",
    "block": "{object} blocks {attacker}.", "exert": "{object} is exerted.",
    "gain-life": "{who} gain{s} {amount} life.", "lose-life": "{who} lose{s} {amount} life.", "add-poison": "{who} get{s} {amount} poison.",
    "add-experience": "{who} get{s} {amount} experience.", "add-rad": "{who} get{s} {amount} rad.", "gain-speed": "{who} gain{s} {amount} speed.",
    "chapter": "{object} reaches chapter {nth}.", "level-up": "{object} is now level {amount}.", "destroy": "{object} is destroyed.",
    "sacrifice": "{object} is sacrificed.", "regenerate": "{object} regenerates.", "attach": "{object} is attached to {target}.",
    "unattach": "{object} comes off {target}.", "transform": "{object} transforms.",
    "turn-face-up": "{who} turn{s} {object} face up.", "turn-face-down": "{object} is turned face down.", "manifest-dread": "{who} manifest{s} dread.", "become-copy": "{object} becomes a copy.",
    "change-text": "The text of {object} changes.",
    "phase-out": "{object} phases out.", "phase-in": "{object} phases in.", "prepare": "{object} is prepared.",
    "unprepare": "{object} is no longer prepared.", "rebound": "{object} will be cast again.", "lock": "A door of {object} is locked.",
    "unlock": "A door of {object} is unlocked.", "choose-protector": "{who} protect{s} {object}.", "enter-room": "{who} enter{s} room {nth} of {card}.",
    "complete-dungeon": "{who} complete{s} a dungeon.", "take-initiative": "{who} take{s} the initiative.",
    "become-monarch": "{who} become{s} the monarch.", "flip": "{who} {tag} the coin flip.", "explore": "{object} explores.",
    "lose-game": "{who} lose{s} the game ({reason}).", "win-game": "{who} win{s} the game.", "draw-game": "The game is a draw ({reason}).",
}


class Client:
    """Turns messages into text and typed lines into messages."""

    def __init__(self, send, show=print, ask_always=False):
        self.send_line, self.show, self.ask_always = send, show, ask_always
        self.me = self.open = self.view = self.over = None  # `open` is the DecisionRequest to answer
        self.answered = True  # or whether it has been
        self.now = 0, "setup"  # the turn and step
        self.drawn = None  # when the table was last shown
        self.passing = None  # the turn in which to pass without asking
        self.looking = False  # whether to show the next snapshot

    def send(self, message):
        self.send_line(encode(message))

    # --- From the server ---

    def receive(self, line):
        message = decode(line, SERVER)
        if isinstance(message, Joined):
            self.me = message.seat
            self.show(f"You have seat {message.seat} of {message.players}. To come back to it:  --token {message.token}")
        elif isinstance(message, Snapshot):
            self.now = message.view["turn"], message.view["step"]
            if self.looking or self.view is None:
                self.show_table(message.view)
            self.view, self.looking = message.view, False
        elif isinstance(message, Events):
            self.hear(message.events)
        elif isinstance(message, DecisionRequest):
            self.decide(message)
        elif isinstance(message, Waiting) and self.over is None:
            if self.ask_always:
                self.show(f"... waiting for player {message.player}")
        elif isinstance(message, Rejected):
            self.show(f"The server refused that: {message.reason}")
            if self.open and message.decision == self.open.decision:
                self.answered = False
        elif isinstance(message, GameOver):
            self.over = message
            self.show("You win!" if message.winner == self.me and self.me is not None else message.reason)

    def decide(self, request):
        self.open, self.answered = request, False
        actions = [option.get("action") for option in request.options]
        if request.kind == "priority" and actions[0] == "pass" and (
                self.passing == self.now[0] or not self.ask_always and set(actions) <= {"pass", "mana"}):
            return self.reply(request.options[0]["id"])
        if request.kind == "mulligan" or self.drawn != self.now:
            self.looking, self.drawn = True, self.now
            self.send(Look())  # its answer comes first, so that the options are the last thing shown
        else:
            self.show_options()

    def show_options(self):
        width = len(str(len(self.open.options)))
        self.show("\n".join([self.open.prompt, *(f" {option['id']:>{width}}  {option['label']}" for option in self.open.options)]))

    # --- From the keyboard ---

    def typed(self, line):
        """Acts on a line that the player typed. False if they want to leave."""
        word, _, rest = line.strip().partition(" ")
        if word == "q":
            return False
        if word == "b":
            self.looking = True
            self.send(Look())
        elif word == "t" and rest:
            self.show_text(rest)
        elif word == "p":
            self.passing = self.now[0]
            if self.open and not self.answered and self.open.kind == "priority":
                self.reply(self.open.options[0]["id"])
        elif word == "h":
            self.show(__doc__)
        elif self.open is None or self.answered:
            if word:
                self.show("There is nothing to decide now.")
        elif word.isdecimal() and int(word) in [option["id"] for option in self.open.options]:
            self.reply(int(word))
        else:
            self.show(f"Type a number from 0 to {len(self.open.options) - 1}, or h for help.")
        return True

    def reply(self, option):
        self.answered = True
        self.send(DecisionReply(self.open.decision, option))

    # --- Events in words ---

    def who(self, player):
        return "you" if player == self.me else f"player {player}"

    def hear(self, events):
        lines = []
        for event in events:
            if event["turn"] != self.now[0] and event["action"] == "begin-step":
                lines.append(f"\n--- Turn cycle {event['cycle']}: {_whose(self.who(event['player']))} turn {event['taken']} ---")
            self.now = event["turn"], event["step"]
            if sentence := self.sentence(event):
                lines.append("  " + sentence[0].upper() + sentence[1:])
        if lines:
            self.show("\n".join(lines))

    def sentence(self, event):
        """The event in words, or None for what isn't worth a line, such as tapping."""
        action, player = event["action"], event.get("player")
        mine = player == self.me and player is not None
        thing = _thing(event.get("object"))
        if action == "damage":
            return f"{_thing(event.get('source'))} deals {event['amount']} damage to {thing if 'object' in event else self.who(player)}."
        if action == "attack":
            return f"{thing} attacks {_thing(event['attacked']) if 'attacked' in event else self.who(event['defender'])}."
        if action == "add-counters":
            return f"{thing}: " + ", ".join(f"{many:+d} {name} counters" for name, many in event["counters"].items()) + "."
        if action == "move" and event["to"] == "stack":
            return None  # that it is cast follows
        if action == "enter-battlefield" or action == "move":
            where = [self._place(event[end], player, end == "to") for end in ("from", "to") if end in event]
            if action == "enter-battlefield":
                return f"{thing} enters under {_whose(self.who(player))} control" + (f", from {where[0]}" if len(where) == 2 else "") + "."
            return f"{_card(event['object'])} goes from {where[0]} to {where[1]}."
        if action in PLAIN:
            return PLAIN[action].format(
                who=self.who(player), s="" if mine else "s", ies="y" if mine else "ies", object=thing, card=_card(event.get("object")),
                attacker=_thing(event.get("attacker")), target=_thing(event["host"]) if "host" in event else self.who(player),
                amount=event.get("amount"), nth=event.get("nth"), reason=event.get("reason"))

    def _place(self, zone, player, again):
        if zone in ZONES:
            return ZONES[zone]
        return ("your" if player == self.me else "their" if again else _whose(self.who(player))) + f" {zone}"

    # --- The table ---

    def show_table(self, view):
        when = f"Turn cycle {view['cycle']}, {_whose(self.who(view['active']))} turn {view['turns'][view['active']]}, {view['step']}." \
            if view["turn"] else "The game hasn't begun."
        lines = ["", f"=== {when} ==="]
        for player in view["players"]:
            lines += self._player(view, player)
        if view["exile"]:
            lines.append("Exile: " + _names(view["exile"]))
        for item in reversed(view["stack"]):
            targets = ", ".join(self._target(target) for target in item["targets"])
            lines.append(f"On the stack: {_thing(item)} ({self.who(item['controller'])})" + f", targeting {targets}" * bool(targets))
        for fight in view["combat"]:
            blockers = ", ".join(map(_thing, fight["blockers"]))
            at = _thing(fight["attacked"]) if "attacked" in fight else self.who(fight["player"])
            lines.append(f"Attack: {_thing(fight['attacker'])} -> {at}" + f", blocked by {blockers}" * bool(blockers))
        lines.append("Your hand:")
        lines += [f"  {card['name']} {card['cost']}  {card['type']}{_size(card)}" for card in view["hand"]]
        self.show("\n".join(lines))
        if self.open and not self.answered:
            self.show_options()

    def _player(self, view, player):
        name = "You" if player["id"] == self.me else f"Player {player['id']}"
        if player["lost"]:
            return [f"{name}: out of the game"]
        more = [f"{player[what]} {what}" for what in ("poison", "experience", "rad", "speed") if player[what]]
        more += [f"{hurt['damage']} damage from {hurt['commander']}" for hurt in player["commander_damage"]]
        more += ["mana " + "".join(player["mana"])] * bool(player["mana"])
        lines = [f"{name}: " + ", ".join([f"{player['life']} life", f"{player['hand']} in hand", f"{player['library']} in library", *more])]
        mine = [thing for thing in view["battlefield"] if thing["controller"] == player["id"]]
        lands = {}
        for thing in mine:
            if "Land" in thing["type"] and "power" not in thing:
                shown = thing["name"] + " (tapped)" * thing["tapped"]
                lands[shown] = lands.get(shown, 0) + 1
            else:
                lines.append("  " + self._permanent(thing))
        if lands:
            lines.append("  Lands: " + ", ".join(name + f" x{many}" * (many > 1) for name, many in lands.items()))
        for zone, title in (("command", "Command zone"), ("graveyard", "Graveyard")):
            if player[zone]:
                lines.append(f"  {title}: " + _names(player[zone]))
        return lines

    def _permanent(self, thing):
        notes = ["tapped"] * thing["tapped"] + ["just arrived"] * thing["sick"] + thing["keywords"]
        notes += [f"{many} {name}" for name, many in thing["counters"].items()] + [f"{thing['damage']} damage"] * bool(thing["damage"])
        notes += [str(value) for value in thing.get("chosen", [])]
        if "level" in thing:
            notes.append(f"level {thing['level']}")
        if "attached_to" in thing:
            notes.append(f"on {self._target(thing['attached_to'])}")
        return f"{_thing(thing)}{_size(thing)}" + (" - " + ", ".join(notes) if notes else "")

    def _target(self, target):
        return self.who(target["player"]) if "player" in target else _thing(target)

    def show_text(self, name):
        view = self.view or {"players": []}
        cards = [*view.get("hand", []), *view.get("battlefield", []), *view.get("stack", []), *view.get("exile", []),
                 *(card for player in view["players"] for zone in ("command", "graveyard") for card in player[zone])]
        cards += [card[side] for card in cards for side in ("other_side", "beneath") if side in card]
        found = {card["name"]: card for card in cards if name.lower() in card.get("name", "").lower()}
        for card in found.values():
            self.show(f"{card['name']} {card.get('cost', '')}  {card.get('type', '')}{_size(card)}\n{card.get('text', '')}")
        if not found:
            self.show("There was no such card in sight when the table was last shown.")


def _whose(name):
    return "your" if name == "you" else f"{name}'s"


def _thing(thing):
    """An object with its number, which tells it from others of its name."""
    if not thing:
        return "something unseen"
    return thing.get("name", "a face-down card") + (f" #{thing['id']}" if "id" in thing else "") \
        + (f" ({thing['beneath']['name']})" if "beneath" in thing else "")


def _card(card):
    return (card or {}).get("name", "a card")


def _size(card):
    return f" {card['power']}/{card['toughness']}" if "power" in card and "toughness" in card else ""


def _names(cards):
    return ", ".join(card.get("name", "a face-down card") for card in cards)


def main():
    parser = argparse.ArgumentParser(prog="magic3.client", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--seat", type=int, help="the seat to take. Without it, any free one")
    parser.add_argument("--token", help="to come back to the seat that this was given for")
    parser.add_argument("--ask-always", action="store_true", help="ask even when all you could do is pass or make mana")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    try:
        connection = socket.create_connection((args.host, args.port))
    except OSError as problem:
        sys.exit(f"No server answers on {args.host}, port {args.port}: {problem}")
    client = Client(lambda line: connection.sendall(line.encode() + b"\n"), lambda text: print(text, flush=True), args.ask_always)
    client.send(Join(args.seat, args.token))
    threading.Thread(target=_read_keys, args=(client, connection), daemon=True).start()
    listening = threading.Thread(target=_listen, args=(client, connection), daemon=True)
    listening.start()
    try:
        while listening.is_alive():
            listening.join(0.5)  # Windows can't interrupt a wait without an end
    except KeyboardInterrupt:
        pass


def _listen(client, connection):
    try:
        for line in connection.makefile(encoding="utf-8"):
            client.receive(line)
            if client.over or client.me is None:
                return
    except OSError:
        pass
    print("The connection has closed.")


def _read_keys(client, connection):
    try:
        for line in sys.stdin:
            if not client.typed(line):
                break
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # the server has closed it


if __name__ == "__main__":
    main()
