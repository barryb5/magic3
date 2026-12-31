"""The server's messages and table: whole games played by clients that know only what they are sent."""
import json
import random
import unittest
from collections import Counter

from magic3.server.messages import (CLIENT, BadMessage, DecisionReply, DecisionRequest, Events, GameOver, Join, Joined, Look, Rejected,
                                    Snapshot, Waiting, decode, encode)
from magic3.server.table import Local, Table
from tests.test_engine import deck

EVERY_KIND = [Join(), Join(2), Join(token="abc"), DecisionReply(3, 1), Look(), Joined(1, "abc", 4), Snapshot(5, {"turn": 1, "hand": []}),
              Events(6, [{"action": "draw-card", "player": 0, "object": {}}]),
              DecisionRequest(7, "priority", "Turn 1, upkeep.", [{"id": 0, "label": "Pass", "action": "pass"}]),
              Waiting(2), Rejected("No.", 7), GameOver(None, "The game is a draw."), GameOver(1, "Player 1 wins.")]


class Policy:
    """Plays from the messages alone: lands, then creatures, and it attacks with everything. It never looks at the engine."""

    def __init__(self, seed=0):
        self.random = random.Random(seed)
        self.actions, self.kinds, self.over, self.turn = Counter(), Counter(), None, 0

    def answer(self, message):
        """The reply to this message, or None if it needs none."""
        if isinstance(message, Events):
            self.actions.update(event["action"] for event in message.events)
            self.turn = max([self.turn, *(event["turn"] for event in message.events)])
        elif isinstance(message, GameOver):
            self.over = message
        elif isinstance(message, DecisionRequest):
            self.kinds[message.kind] += 1
            return DecisionReply(message.decision, self.pick(message))

    def pick(self, request):
        options = [option for option in request.options if option.get("action") != "mana"]
        if request.kind == "mulligan":
            return next(option["id"] for option in options if option["label"] == "Keep")
        if request.kind == "priority":
            for wanted in ("play-land", "cast"):
                if found := [option for option in options if option.get("action") == wanted]:
                    return self.random.choice(found)["id"]
            return self.random.choice(options)["id"] if self.random.random() < 0.2 else 0
        if request.kind == "attack":
            return options[0]["id"]
        return self.random.choice(options)["id"]


def play(table, clients, policies, turns=1000, most=200_000):
    """Passes messages back and forth until the game is over, or these turns are. Everything goes through JSON, as Local does that."""
    for _ in range(most):
        busy = table.step()
        for client, policy in zip(clients, policies):
            for message in client.hear():
                if reply := policy.answer(message):
                    client.say(reply)
                    busy = True
        if not busy or table.game.state.turn > turns:
            return
    raise AssertionError("The game went on for too long.")


def seated(table, count=4):
    clients = [Local(table) for _ in range(count)]
    for client in clients:
        client.say(Join())
    return clients


def newest(client, kind):
    return [message for message in client.hear() if isinstance(message, kind)][-1]


class MessageTest(unittest.TestCase):
    def test_every_message_survives_json(self):
        self.assertEqual({type(message) for message in EVERY_KIND},
                         {Join, DecisionReply, Look, Joined, Snapshot, Events, DecisionRequest, Waiting, Rejected, GameOver})
        for message in EVERY_KIND:
            line = encode(message)
            self.assertNotIn("\n", line)
            self.assertEqual(decode(line), message)

    def test_what_is_not_a_message_is_refused(self):
        for line in ("", "hello", "[]", "7", "null", "{}", '{"message": "Nonsense"}', '{"message": ["Join"]}', '{"message": "DecisionReply"}',
                     '{"message": "DecisionReply", "decision": "1", "option": 0}', '{"message": "DecisionReply", "decision": true, "option": 0}',
                     '{"message": "DecisionReply", "decision": 1, "option": 0, "more": 1}', '{"message": "Join", "seat": 1.5}',
                     "[" * 50_000, '{"message": "DecisionReply", "decision": %s, "option": 0}' % ("9" * 5000)):
            with self.assertRaises(BadMessage, msg=line[:80]):
                decode(line)

    def test_a_client_cannot_send_what_only_the_server_says(self):
        with self.assertRaises(BadMessage):
            decode(encode(GameOver(1, "I win.")), CLIENT)


class TableTest(unittest.TestCase):
    def setUp(self):
        self.table = Table([deck()] * 2, seed=3)
        self.clients = seated(self.table, 2)
        self.requests = {}
        self.listen()

    def listen(self):
        """Notes the newest open decision, and returns everything each client heard."""
        heard = [client.hear() for client in self.clients]
        for player, messages in enumerate(heard):
            for message in messages:
                if isinstance(message, DecisionRequest):
                    self.requests = {player: message}
        return heard

    def refused(self, client, message):
        client.say(message)
        said = client.hear()
        self.assertEqual([type(m) for m in said], [Rejected])
        return said[0]

    def test_joining_gives_a_seat_a_token_and_a_snapshot(self):
        table = Table([deck()] * 2, seed=3)
        first, second = Local(table), Local(table)
        first.say(Join())
        joined, = first.hear()  # the game waits for everyone
        self.assertEqual((joined.seat, joined.players), (0, 2))
        second.say(Join(1))
        self.assertEqual([type(m) for m in second.hear()][:2], [Joined, Snapshot])
        self.assertIn(Snapshot, [type(m) for m in first.hear()])
        third = Local(table)
        third.say(Join())
        self.assertIsInstance(third.hear()[0], Rejected)

    def test_only_the_player_who_decides_is_asked(self):
        (player, request), = self.requests.items()
        self.assertEqual(request.kind, "mulligan")
        self.clients[player].say(DecisionReply(request.decision, 1))
        heard = self.listen()
        other, = self.requests
        self.assertNotEqual(other, player)
        self.assertFalse([m for m in heard[player] if isinstance(m, DecisionRequest)])
        self.assertIn(Waiting(other), heard[player])

    def test_bad_replies_are_rejected_and_the_decision_stays_open(self):
        (player, request), = self.requests.items()
        decider, other = self.clients[player], self.clients[1 - player]
        before = list(self.table.game.choices)
        self.refused(other, DecisionReply(request.decision, 0))  # not theirs
        self.refused(Local(self.table), DecisionReply(request.decision, 0))  # not a player
        for reply in (DecisionReply(request.decision + 1, 0), DecisionReply(request.decision - 1, 0),
                      DecisionReply(request.decision, len(request.options)), DecisionReply(request.decision, -1)):
            self.assertEqual(self.refused(decider, reply).decision, request.decision)
        decider.table.receive(decider, "nonsense")
        self.assertIsInstance(decider.hear()[0], Rejected)
        self.assertEqual(self.table.game.choices, before)
        decider.say(DecisionReply(request.decision, 1))
        self.assertEqual(self.table.game.choices, [*before, 1])
        decider.hear()
        self.assertEqual(self.refused(decider, DecisionReply(request.decision, 1)).decision, None)  # answered already

    def test_decision_numbers_do_not_count_what_others_decide(self):
        table = Table([deck()] * 4, seed=1)
        clients, numbers = seated(table), [[] for _ in range(4)]
        policies = [Policy(n) for n in range(4)]
        for _ in range(60):
            for client, policy, mine in zip(clients, policies, numbers):
                for message in client.hear():
                    if isinstance(message, DecisionRequest):
                        mine.append(message.decision)
                    if reply := policy.answer(message):
                        client.say(reply)
        for mine in numbers:
            self.assertEqual(mine, list(range(1, len(mine) + 1)))

    def test_reconnecting_gives_a_snapshot_and_the_open_decision(self):
        table = Table([deck()] * 2, seed=3)
        clients = [Local(table), Local(table)]
        tokens = []
        for client in clients:
            client.say(Join())
            tokens.append(client.hear()[0].token)
        player = table.game.decision.player
        request = [m for m in clients[player].hear() if isinstance(m, DecisionRequest)]
        request = request or [DecisionRequest(1, "mulligan", "Mulligans taken: 0. Keep this hand?", [])]
        table.leave(clients[player])
        thief = Local(table)
        for attempt in (Join(), Join(player), Join(token=""), Join(token="guess"), Join(player, tokens[1 - player])):
            thief.say(attempt)
            self.assertEqual([type(m) for m in thief.hear()], [Rejected], attempt)
        back = Local(table)
        back.say(Join(token=tokens[player]))
        joined, snapshot, again = back.hear()
        self.assertEqual((joined.seat, joined.token), (player, tokens[player]))
        self.assertEqual(len(snapshot.view["hand"]), 7)
        self.assertEqual(again.decision, request[0].decision)
        back.say(DecisionReply(again.decision, 1))
        self.assertFalse([m for m in back.hear() if isinstance(m, Rejected)])

    def test_a_second_connection_with_the_token_replaces_the_first(self):
        table = Table([deck()] * 2, seed=3)
        first = Local(table)
        first.say(Join())
        second = Local(table)
        second.say(Join(token=first.hear()[0].token))
        self.assertTrue(first.closed)
        self.assertIsInstance(second.hear()[0], Joined)
        self.assertIsInstance(self.refused(first, Look()), Rejected)

    def test_looking_gives_a_fresh_snapshot(self):
        self.clients[0].say(Look())
        self.assertEqual([type(m) for m in self.clients[0].hear()], [Snapshot])

    def test_a_stranger_who_talks_nonsense_is_cut_off(self):
        stranger = Local(self.table)
        self.table.receive(stranger, "POST / HTTP/1.1")
        self.assertIsInstance(stranger.hear()[0], Rejected)
        self.assertTrue(stranger.closed)

    def test_an_engine_error_ends_the_game_and_not_the_server(self):
        (player, request), = self.requests.items()

        def broken(*_):
            raise KeyError("a bug")
        self.table.game.answer = broken
        self.table.report = lambda: None
        self.clients[player].say(DecisionReply(request.decision, 1))
        for heard in self.listen():
            self.assertIsNone(heard[-1].winner)
            self.assertIsInstance(heard[-1], GameOver)
        self.refused(self.clients[player], DecisionReply(request.decision, 1))


class WholeGameTest(unittest.TestCase):
    def test_four_clients_play_to_a_winner(self):
        table = Table([deck()] * 4, seed=5)
        clients, policies = seated(table), [Policy(n) for n in range(4)]
        play(table, clients, policies)
        winner = policies[0].over.winner
        self.assertIn(winner, range(4))
        self.assertEqual(winner, table.game.winner)
        for policy in policies:
            self.assertEqual(policy.over, policies[0].over)
            for action in ("attack", "block", "damage", "cast", "lose-game"):
                self.assertGreater(policy.actions[action], 0, action)
        late = Local(table)
        table.leave(clients[0])
        late.say(Join(token=table.seats[0].token))
        self.assertEqual([type(m) for m in late.hear()], [Joined, Snapshot, GameOver])

    def test_bots_fill_seats(self):
        table = Table([deck()] * 3, seed=2, bots=2)
        clients, policy = seated(table, 1), Policy()
        play(table, clients, [policy], turns=6)
        self.assertGreater(table.game.state.turn, 6)
        self.assertGreater(policy.actions["cast"], 0)
        self.assertEqual(len(table.sitting), 1)

    def test_bots_alone(self):
        table = Table([deck()] * 2, seed=2, bots=2)
        while table.game.state.turn < 6:
            self.assertTrue(table.step())

    def test_the_same_seed_and_choices_give_the_same_game(self):
        games = []
        for _ in range(2):
            table = Table([deck()] * 2, seed=8)
            play(table, seated(table, 2), [Policy(1), Policy(2)], turns=6)
            games.append(json.dumps(table.game.log))
        self.assertEqual(*games)


if __name__ == "__main__":
    unittest.main()
