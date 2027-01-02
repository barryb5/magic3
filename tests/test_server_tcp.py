"""The server over a real network connection, and the text client."""
import contextlib
import errno
import io
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from magic3 import client as text
from magic3.server import __main__ as command
from magic3.server.messages import (CLIENT, SERVER, DecisionReply, DecisionRequest, Events, GameOver, Join, Joined, Look, Rejected, Snapshot,
                                    Waiting, decode, encode)
from magic3.server.table import Table
from magic3.server.tcp import LONGEST, PORT, Server, listen
from magic3.server.web import WebServer
from tests.test_engine import deck
from tests.test_server import Policy


class Wire:
    """One connection, which reads and writes nothing but lines."""

    def __init__(self, port):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=60)
        self.lines = self.socket.makefile("rb")

    def say(self, message):
        self.raw(encode(message).encode() + b"\n")

    def raw(self, data):
        self.socket.sendall(data)

    def hear(self, *kinds):
        """The next message, or the next of these kinds. None once the server has closed the connection."""
        for line in self.lines:
            message = decode(line, SERVER)
            if not kinds or isinstance(message, kinds):
                return message

    def close(self):
        self.lines.close()
        self.socket.close()


class ServerCase(unittest.TestCase):
    def serve(self, table):
        self.table, self.server = table, Server(table, port=0)
        thread = threading.Thread(target=self.server.run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.server.close)
        return self.server.port

    def connect(self, port):
        wire = Wire(port)
        self.addCleanup(wire.close)
        return wire


class TcpTest(ServerCase):
    def test_four_connections_play_to_a_winner(self):
        port, results = self.serve(Table([deck(forest=60, bear=39)] * 4, seed=11)), {}

        def play(number):
            wire, policy = self.connect(port), Policy(number)
            wire.say(Join())
            seat = wire.hear(Joined).seat
            while not policy.over and (message := wire.hear()):
                if reply := policy.answer(message):
                    wire.say(reply)
            results[seat] = policy
        threads = [threading.Thread(target=play, args=(n,)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(100)
        self.assertEqual(set(results), {0, 1, 2, 3})
        self.assertIn(self.table.game.winner, range(4))
        for policy in results.values():
            self.assertEqual(policy.over.winner, self.table.game.winner)
            self.assertGreater(policy.actions["attack"], 0)

    def test_reconnecting_after_the_connection_drops(self):
        port = self.serve(Table([deck()] * 2, seed=3))
        first, second = self.connect(port), self.connect(port)
        first.say(Join(0))
        token = first.hear(Joined).token
        second.say(Join(1))
        self.assertEqual(len(first.hear(Snapshot).view["hand"]), 7)
        asked = first.hear(DecisionRequest, Waiting)
        first.close()
        thief = self.connect(port)
        thief.say(Join(0))
        self.assertIsInstance(thief.hear(), Rejected)
        back = self.connect(port)
        back.say(Join(token=token))
        self.assertEqual([type(back.hear()) for _ in range(2)], [Joined, Snapshot])
        self.assertEqual(back.hear(), asked)

    def test_bad_lines_do_not_stop_the_server(self):
        port = self.serve(Table([deck()] * 2, seed=3))
        for data in (b"GET / HTTP/1.1\r\n\r\n", b"\xff\xfe\n", b"\n", b"[" * 50_000 + b"\n", b"x" * (LONGEST + 10), b"unfinished"):
            wire = self.connect(port)
            wire.raw(data)
            if data == b"unfinished":
                wire.close()
                continue
            self.assertIsInstance(wire.hear(), Rejected, data[:20])
            self.assertIsNone(wire.hear(), data[:20])
        player = self.connect(port)
        player.say(Join())
        self.assertIsInstance(player.hear(), Joined)
        player.raw(b"nonsense\n")
        self.assertIsInstance(player.hear(), Rejected)
        player.say(Look())  # still connected
        self.assertIn("hasn't started", player.hear().reason)


class Screen(text.Client):
    """The text client with its output in a list, and what it sends in another."""

    def __init__(self, **options):
        self.printed, self.sent = [], []
        super().__init__(lambda line: self.sent.append(decode(line, CLIENT)), self.printed.append, **options)

    def hears(self, message):
        self.receive(encode(message))
        return "\n".join(self.printed)


class TextClientTest(unittest.TestCase):
    def setUp(self):
        self.screen = Screen()
        self.screen.hears(Joined(0, "tok", 2))

    def ask(self, kind="choose", options=("Yes", "No"), number=4, actions=()):
        shown = [{"id": n, "label": label} for n, label in enumerate(options)]
        for option, action in zip(shown, actions):
            option["action"] = action
        return DecisionRequest(number, kind, "Well?", shown)

    def test_it_knows_nothing_of_the_engine(self):
        code = "import sys, magic3.client; print([m for m in sys.modules if m.startswith(('magic3.engine', 'magic3.bot', 'magic3.parser'))])"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip(), "[]")

    def test_your_own_face_down_creature_is_named_beside_it(self):
        from magic3.client import _thing
        self.assertEqual(_thing({"name": "a face-down creature", "id": 7, "beneath": {"name": "Tester"}}), "a face-down creature #7 (Tester)")
        self.assertEqual(_thing({"name": "a face-down creature", "id": 7}), "a face-down creature #7")

    def test_it_shows_numbered_options_and_sends_the_one_typed(self):
        self.screen.drawn = self.screen.now  # so it doesn't look at the table first
        said = self.screen.hears(self.ask())
        self.assertRegex(said, r"Well\?\n +0  Yes\n +1  No")
        for typed in ("", "two", "2", "-1"):
            self.screen.typed(typed)
        self.assertEqual([m for m in self.screen.sent if isinstance(m, DecisionReply)], [])
        self.screen.typed("1")
        self.assertEqual(self.screen.sent[-1], DecisionReply(4, 1))
        self.screen.typed("1")  # answered already
        self.assertEqual(self.screen.sent.count(DecisionReply(4, 1)), 1)

    def test_it_shows_the_table_before_the_options_of_a_new_step(self):
        self.screen.hears(self.ask())
        self.assertEqual(self.screen.sent, [Look()])
        view = {"turn": 9, "cycle": 3, "turns": [3, 2], "step": "main-1", "active": 0, "players": [], "exile": [], "stack": [], "combat": [], "battlefield": [], "hand": []}
        self.assertRegex(self.screen.hears(Snapshot(1, view)), r"(?s)Turn cycle 3, your turn 3, main-1.*Well\?\n +0  Yes")

    def test_a_rejected_reply_can_be_given_again(self):
        self.screen.hears(self.ask())
        self.screen.typed("1")
        self.assertIn("No good.", self.screen.hears(Rejected("No good.", 4)))
        self.screen.typed("0")
        self.assertEqual(self.screen.sent[-1], DecisionReply(4, 0))

    def test_it_passes_by_itself_when_only_mana_could_be_made(self):
        self.screen.hears(self.ask("priority", ("Pass", "Tap Forest"), 5, ("pass", "mana")))
        self.assertEqual(self.screen.sent, [DecisionReply(5, 0)])
        self.screen.hears(self.ask("priority", ("Pass", "Cast Bear"), 6, ("pass", "cast")))
        self.assertNotIn(DecisionReply(6, 0), self.screen.sent)
        always = Screen(ask_always=True)
        always.hears(self.ask("priority", ("Pass", "Tap Forest"), 5, ("pass", "mana")))
        self.assertNotIn(DecisionReply(5, 0), always.sent)

    def test_passing_until_the_next_turn(self):
        def begin(turn):
            return Events(turn, [{"action": "begin-step", "turn": turn, "cycle": 2, "taken": 5, "step": "upkeep", "player": 1}])
        cast = ("Pass", "Cast Bear"), 6, ("pass", "cast")
        self.screen.hears(begin(3))
        self.screen.hears(self.ask("priority", *cast))
        self.screen.typed("p")
        self.assertEqual(self.screen.sent[-1], DecisionReply(6, 0))
        self.screen.hears(self.ask("priority", cast[0], 7, cast[2]))
        self.assertEqual(self.screen.sent[-1], DecisionReply(7, 0))
        self.screen.hears(self.ask(number=8))  # anything else still needs an answer
        self.assertNotIn(DecisionReply(8, 0), self.screen.sent)
        self.screen.hears(begin(4))
        self.screen.hears(self.ask("priority", cast[0], 9, cast[2]))
        self.assertNotIn(DecisionReply(9, 0), self.screen.sent)

    def test_a_token_enters_from_nowhere(self):
        event = {"action": "enter-battlefield", "turn": 1, "step": "main-1", "player": 1, "object": {"id": 9, "name": "Food"}}
        self.assertEqual(self.screen.sentence(event), "Food #9 enters under player 1's control.")

    def test_events_are_sentences(self):
        def said(**event):
            self.screen.printed.clear()
            return self.screen.hears(Events(1, [{"turn": 1, "step": "main-1", **event}]))
        bear, elf = {"id": 7, "name": "Bear"}, {"id": 8, "name": "Elf"}
        for event, sentence in (
                ({"action": "draw-card", "player": 0, "object": bear}, "You draw Bear."),
                ({"action": "draw-card", "player": 1, "object": {}}, "Player 1 draws a card."),
                ({"action": "cast", "player": 1, "object": bear}, "Player 1 casts Bear."),
                ({"action": "attack", "object": bear, "defender": 0}, "Bear #7 attacks you."),
                ({"action": "block", "player": 0, "object": elf, "attacker": bear}, "Elf #8 blocks Bear #7."),
                ({"action": "damage", "source": bear, "amount": 2, "combat": True, "player": 1}, "Bear #7 deals 2 damage to player 1."),
                ({"action": "move", "player": 1, "object": {}, "from": "library", "to": "hand"}, "A card goes from player 1's library to their hand."),
                ({"action": "lose-game", "player": 1, "reason": "0 life"}, "Player 1 loses the game (0 life)."),
                ({"action": "add-counters", "object": bear, "counters": {"+1/+1": 2}}, "Bear #7: +2 +1/+1 counters."),
                ({"action": "tap", "object": bear}, ""),
                ({"action": "move", "player": 1, "object": bear, "from": "hand", "to": "stack"}, ""),  # "casts" says it
                ({"action": "something-new", "object": bear}, "")):
            self.assertIn(sentence, said(**event), event)
            self.assertEqual(bool(self.screen.printed), bool(sentence), event)

    def test_the_board(self):
        from magic3.server.table import Local
        table = Table([deck()] * 2, seed=3)
        clients = [Local(table), Local(table)]
        for client in clients:
            client.say(Join())
        forest = next(o for o in table.game.state.objects.values() if o.card and o.card.key == "forest" and o.card.owner == 1)
        table.game.state.move(forest, "battlefield").tapped = True
        bears = [o for o in table.game.state.objects.values() if o.card and o.card.key == "bear" and o.card.owner == 1][:2]
        first, second = (table.game.state.move(bear, "battlefield") for bear in bears)
        first.counters["+1/+1"], second.host = 1, {"object": first.id}
        clients[0].say(Look())
        snapshot = [m for m in clients[0].hear() if isinstance(m, Snapshot)][-1]
        self.screen.typed("b")
        self.assertEqual(self.screen.sent[-1], Look())
        self.screen.printed.clear()
        board = self.screen.hears(snapshot)
        for words in ("You: 40 life, 7 in hand", "Player 1: 40 life", "Forest (tapped)", "Command zone: Boss", "Your hand:",
                      f"Bear #{first.id} 3/3 - just arrived, 1 +1/+1", f"Bear #{second.id} 2/2 - just arrived, on Bear #{first.id}"):
            self.assertIn(words, board)
        self.screen.typed("t boss")
        self.assertIn("Legendary Creature", "\n".join(self.screen.printed))

    def test_the_game_is_over(self):
        self.assertIn("You win!", self.screen.hears(GameOver(0, "Player 0 wins.")))
        self.assertTrue(self.screen.over)


class CommandTest(ServerCase):
    def test_the_client_command_plays_against_the_server(self):
        port = self.serve(Table([deck()] * 2, seed=3, bots=1))
        run = subprocess.Popen([sys.executable, "-m", "magic3.client", "--port", str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
        self.addCleanup(run.kill)
        said = ""
        while "Keep\n" not in said:
            said += (line := run.stdout.readline())
            self.assertTrue(line, said)
        out, err = run.communicate("1\nq\n", timeout=60)
        self.assertIn("You have seat 0", said)
        self.assertIn("--token", said)
        self.assertIn("Your hand:", said)
        self.assertEqual((err, run.returncode), ("", 0))

    def test_the_server_command_needs_the_right_number_of_decks(self):
        run = subprocess.run([sys.executable, "-m", "magic3.server", "a.json", "b.json", "--players", "4"], capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 2)
        self.assertIn("one deck for everyone, or one for each", run.stderr)


class PortTest(unittest.TestCase):
    """Every kind of server uses one port, and says so if it can't have it. None of these tests listens on 8080."""
    DECK = "decks/apology-tour-deck.json"
    MODES = {"a game": [DECK, "--bots", "3"], "watching": [DECK, "--watch", "--games", "1"], "watching saved games": ["--watch"],
             "a league": ["--league", "--players", "2", DECK, "decks/grix-dix.json"]}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.replays = ["--replays", folder.name]

    def refused(self, mode, problem, *options):
        """The port that a server was to listen on, and what the command says when it can't."""
        with mock.patch.object(command, "Server", side_effect=problem) as game, mock.patch.object(command, "WebServer", side_effect=problem) as web, \
                mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())), self.assertRaises(SystemExit) as stopped:
            command.main([*self.MODES[mode], *self.replays, *options])
        (call,) = game.call_args_list + web.call_args_list
        return call.args[2], stopped.exception.code

    def test_every_server_and_the_client_use_8080(self):
        self.assertEqual(PORT, 8080)
        for mode in self.MODES:
            for options, port in (((), 8080), (("--port", "0"), 0), (("--port", "81"), 81)):
                with self.subTest(mode, port=port):
                    self.assertEqual(self.refused(mode, OSError(errno.EADDRINUSE, "taken"), *options)[0], port)
        with mock.patch.object(sys, "argv", ["client"]), mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())), \
                mock.patch.object(text.socket, "create_connection", side_effect=OSError("nobody")) as connect, self.assertRaises(SystemExit):
            text.main()
        connect.assert_called_once_with(("127.0.0.1", 8080))

    def test_the_help_names_the_port(self):
        with contextlib.redirect_stdout(io.StringIO()) as said, self.assertRaises(SystemExit):
            command.main(["--help"])
        self.assertIn("default 8080", said.getvalue())

    def test_a_port_in_use_stops_the_command_with_a_short_message(self):
        with listen("127.0.0.1", 0) as holder:
            port = holder.getsockname()[1]
            for mode, options in self.MODES.items():
                with self.subTest(mode):
                    run = subprocess.run([sys.executable, "-m", "magic3.server", *options, *self.replays, "--port", str(port)],
                                         capture_output=True, text=True, timeout=120)
                    self.assertEqual((run.returncode, run.stderr), (1, f"Port {port} is in use. Stop what is using it, or pick another with --port.\n"))

    def test_other_problems_are_not_called_a_port_in_use(self):
        code = self.refused("watching saved games", PermissionError(errno.EACCES, "no access"))[1]  # Windows says this of some ports in use too
        self.assertEqual(code, "Port 8080 is in use, or this computer doesn't allow it (no access). Pick another with --port.")
        code = self.refused("watching saved games", OSError(errno.EADDRNOTAVAIL, "no such address"))[1]
        self.assertIn("no such address", code)
        self.assertNotIn("in use", code)

    def test_no_two_servers_share_a_port(self):
        kinds, hosts = (Server, WebServer), ("127.0.0.1", "0.0.0.0")
        for first, second, host, other in ((a, b, c, d) for a in kinds for b in kinds for c in hosts for d in hosts):
            with self.subTest(first=first.__name__, second=second.__name__, host=host, other=other):
                holder = first(None, host, 0)
                try:
                    with self.assertRaises(OSError) as refused:
                        second(None, other, holder.port).socket.close()
                finally:
                    holder.socket.close()
                self.assertIn(refused.exception.errno, (errno.EADDRINUSE, errno.EACCES))

    def test_it_listens_where_windows_option_is_unknown(self):
        with mock.patch.object(socket, "SO_EXCLUSIVEADDRUSE", create=True):
            del socket.SO_EXCLUSIVEADDRUSE
            with listen("127.0.0.1", 0) as listening, socket.create_connection(listening.getsockname()):
                listening.accept()[0].close()


if __name__ == "__main__":
    unittest.main()
