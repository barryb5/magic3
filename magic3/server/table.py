"""One game and the clients that play it. This holds the only full state, and clients know no more of it than views.py shows them.

A client here is anything with send(line) and close(). Local is one in the same process, and tcp.py has those on a network.
Bots that fill seats run inside the server and use the engine's game directly, as they do in magic3.engine. So unlike a client, a
bot could see everything.
"""
import secrets
import traceback
from collections import deque
from dataclasses import dataclass

from ..bot.styles import bot_for
from ..engine.game import Game
from . import messages
from .messages import Events, GameOver, Joined, Rejected, Snapshot, Waiting
from .views import WATCHER, Views


@dataclass
class Seat:
    token: str
    client: object = None  # None while nobody is connected
    taken: bool = False
    bot: object = None
    told: int = 0  # how many Events messages it has been sent
    asked: int = 0  # and how many decisions
    waiting: int | None = None  # the player it was last told the game waits for


class Table:
    report = staticmethod(traceback.print_exc)

    def __init__(self, decks, seed=None, bots=0, unsupported="uncastable"):
        """One deck for each player. Bots take the last seats. Without a seed the shuffles can't be guessed: with a known one, a
        client that has the decks could work out every library."""
        self.game = Game(decks, secrets.randbits(64) if seed is None else seed, unsupported=unsupported)
        self.views = Views(self.game)
        self.decks = decks
        self.seats = [Seat(secrets.token_urlsafe(16), taken=n >= len(decks) - bots) for n in range(len(decks))]
        self.bots = bots
        self.watcher, self.shown = None, 0  # who watches, if only bots play, and how many Events messages it has been sent
        self.sitting = {}  # client -> its seat's number
        self.open = None  # the DecisionRequest that a client must answer
        self.over = None  # the GameOver message, once it is
        self.started = False

    # --- What clients send ---

    def receive(self, client, line):
        """Acts on one line from a client. Nothing it says can raise an error here."""
        try:
            message = messages.decode(line, messages.CLIENT)
        except messages.BadMessage as problem:
            self._refuse(client, str(problem))
            if client not in self.sitting:
                client.close()  # it is probably not a client at all
            return
        if isinstance(message, messages.Join):
            self._join(client, message)
        elif client not in self.sitting:
            self._refuse(client, "Join first.")
        elif isinstance(message, messages.Look):
            self._show(client)
        else:
            self._reply(client, message)

    def leave(self, client):
        """The client has gone. Its seat waits for it."""
        if (number := self.sitting.pop(client, None)) is not None:
            self.seats[number].client = None

    def watch(self, client):
        """Sends this client all that happens, and what the table looks like after it. It sees every hand, so only bots may play."""
        if self.bots < len(self.seats) or self.started:
            raise ValueError("only a game between bots can be watched, from its start")
        self.watcher = client

    def _refuse(self, client, reason):
        player = self.sitting.get(client)
        mine = self.open and player is not None and self.game.decision.player == player
        client.send(messages.encode(Rejected(reason, self.open.decision if mine else None)))

    def _join(self, client, message):
        if client in self.sitting:
            return self._refuse(client, "You have a seat already.")
        if message.token is not None:
            found = [n for n, seat in enumerate(self.seats) if seat.taken and not self._is_bot(n)
                     and secrets.compare_digest(seat.token.encode(), message.token.encode("utf-8", "replace"))]
        else:
            found = [n for n, seat in enumerate(self.seats) if not seat.taken]
        found = [n for n in found if message.seat in (None, n)]
        if not found:
            return self._refuse(client, "That token is for no seat here." if message.token is not None else "There is no such free seat.")
        number, seat = found[0], self.seats[found[0]]
        if seat.client:
            old = seat.client
            self.leave(old)
            old.close()
        seat.client, seat.taken, self.sitting[client] = client, True, number
        self._tell(number, Joined(number, seat.token, len(self.seats)))
        if self.started:
            self._show(client)
            if self.over:
                self._tell(number, self.over)
            elif self.open and self.game.decision.player == number:
                self._tell(number, self.open)
            elif self.open:
                self._tell(number, Waiting(self.game.decision.player))
        elif all(seat.taken for seat in self.seats):
            self._start()

    def _is_bot(self, number):
        return number >= len(self.seats) - self.bots

    def _show(self, client):
        if not self.started:
            return self._refuse(client, "The game hasn't started.")
        number = self.sitting[client]
        self._tell(number, Snapshot(self.seats[number].told, self.views.snapshot(number)))

    def _reply(self, client, message):
        if self.over or not self.open:
            return self._refuse(client, "There is nothing to decide.")
        if self.sitting[client] != self.game.decision.player:
            return self._refuse(client, "It is not your decision.")
        if message.decision != self.open.decision:
            return self._refuse(client, "That decision is not open.")
        if message.option not in range(len(self.open.options)):
            return self._refuse(client, "That option was not offered.")
        self._answer(message.option)

    # --- The game ---

    def step(self):
        """Starts the game if nobody has to join, or lets a bot make one choice. False if the game waits for a client, or is over."""
        if not self.started and all(seat.taken for seat in self.seats):
            self._start()
            return True
        if self.over or not self.started or self.open:
            return False
        try:
            option = self.seats[self.game.decision.player].bot.choose(self.game.decision)
        except Exception:
            self._break_down()
            return True
        self._answer(option)
        return True

    def _start(self):
        self.started = True
        self._run(self.game.start)
        if self.over:
            return
        for number, seat in enumerate(self.seats):
            if self._is_bot(number):
                seat.bot = bot_for(self.decks[number], self.game, number)

    def _answer(self, option):
        decision, self.open = self.game.decision, None
        if decision.kind == "mulligan":
            self.views.add_mulligan(decision.player, decision.options[option].data["keep"])
        self._run(self.game.answer, decision.id, option)

    def _run(self, act, *args):
        """Lets the engine run to the next decision, then tells everyone what happened."""
        first = self.game.decision is None
        try:
            act(*args)
        except Exception:
            return self._break_down()
        happened = self.views.take()
        for number, seat in enumerate(self.seats):
            if first:
                self._tell(number, Snapshot(seat.told, self.views.snapshot(number)))
            if not self._is_bot(number) and (events := self.views.events(number, happened)):
                seat.told += 1
                self._tell(number, Events(seat.told, events))
        if self.watcher and (events := self.views.events(WATCHER, happened)):
            self.shown += 1
            self._tell_watcher(Events(self.shown, events))
            self._tell_watcher(Snapshot(self.shown, self.views.snapshot(WATCHER)))
        if self.game.decision is None:
            winner = self.game.winner
            self._finish(GameOver(winner, self._draw() if winner is None else f"Player {winner} wins."))
        elif not self._is_bot(player := self.game.decision.player):
            self._ask(player)

    def _draw(self):
        """Says why, unless it is only that everyone left lost at once."""
        why = next((event["reason"] for event in reversed(self.game.log) if event["action"] == "draw-game"), None)
        return f"The game is a draw ({why})." if why else "The game is a draw."

    def _ask(self, player):
        self.seats[player].asked += 1
        self.open = self.views.request(player, self.seats[player].asked, self.game.decision)
        for number, seat in enumerate(self.seats):
            if number == player:
                self._tell(number, self.open)
            elif seat.waiting != player:
                self._tell(number, Waiting(player))
            seat.waiting = player

    def _break_down(self):
        """The engine or a bot has failed. The game can't go on, but the server can."""
        self.report()
        self._finish(GameOver(None, "The server hit an error, so the game can't go on."))

    def _finish(self, message):
        self.open, self.over = None, message
        for number in range(len(self.seats)):
            self._tell(number, message)
        if self.watcher:
            self._tell_watcher(message)

    def _tell_watcher(self, message):
        """A watcher with a `take` gets the message itself, which it must not change or keep. Making JSON of every picture of the
        table and reading it back took longer than making the picture."""
        if take := getattr(self.watcher, "take", None):
            take(message)
        else:
            self.watcher.send(messages.encode(message))

    def _tell(self, number, message):
        if client := self.seats[number].client:
            client.send(messages.encode(message))


class Local:
    """A client in the same process. Its messages become JSON all the same, so that it can't be passed anything else."""

    def __init__(self, table):
        self.table = table
        self.lines = deque()
        self.closed = False

    def send(self, line):
        self.lines.append(line)

    def close(self):
        self.closed = True

    def say(self, message):
        self.table.receive(self, messages.encode(message))

    def hear(self):
        """Everything it has been sent since the last time."""
        heard = [messages.decode(line, messages.SERVER) for line in self.lines]
        self.lines.clear()
        return heard
