"""What each player is shown, and above all what they are not."""
import json
import random
import re
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path

from magic3.importer.deck import card_key
from magic3.server.messages import Join, Look
from magic3.server.table import Local, Table
from magic3.server.views import WATCHER, Views
from tests.test_engine import card, new_game, run
from tests.test_server import Policy, seated

DECKS = Path(__file__).parent.parent / "decks"
OPEN = {"battlefield", "stack", "graveyard", "command", "phased-out"}


def carry_out(game, *lines):
    for _ in game.carry_out(list(lines)):
        raise AssertionError("The engine asked something.")


class ViewCase(unittest.TestCase):
    def setUp(self):
        self.game = new_game(players=3)
        self.views = Views(self.game)
        self.game.state.active, self.game.state.step, self.game.state.turn = 0, "main-1", 5

    def put(self, player, name, zone, types="Creature", text="", cost="{2}", pt=(2, 2), **more):
        obj = self.game.state.add_card(player, name.lower().replace(" ", "-"), card(name, types, cost, text, pt, **more), zone)
        obj.ready = True
        return obj

    def told(self, player):
        """The events this player is sent, leaving the others for them."""
        return self.views.events(player, self.views.waiting)

    def find(self, cards, name):
        return next(c for c in cards if c["name"] == name)


class SnapshotTest(ViewCase):
    def test_hands_and_libraries_are_counts_but_your_own_hand_has_its_text(self):
        self.put(0, "Mine", "hand", text="Flying")
        self.put(1, "Theirs", "hand")
        view = self.views.snapshot(0)
        self.assertEqual([(c["name"], c["text"], c["cost"], c["type"]) for c in view["hand"]], [("Mine", "Flying", "{2}", "Creature")])
        self.assertEqual([p["hand"] for p in view["players"]], [1, 1, 0])
        self.assertEqual({p["library"] for p in view["players"]}, {99})
        self.assertNotIn("Theirs", json.dumps(view))
        self.assertNotIn("Bear", json.dumps(view))  # what is in every library

    def test_a_permanent_is_shown_as_it_is_now(self):
        target = self.put(1, "Target", "battlefield")
        target.tapped, target.damage = True, 1
        target.counters["+1/+1"] = 2
        lord = self.put(1, "Lord", "battlefield")
        self.game.board.post("effect", source=lord.id, timestamp=99, duration="source", affects={"name": "Target"},
                             operations={"7c": {"power": 1, "toughness": 1}, "6": {"add-keywords": ["flying"]}})
        seen = self.find(self.views.snapshot(0)["battlefield"], "Target")
        self.assertEqual((seen["power"], seen["toughness"], seen["damage"], seen["tapped"]), (5, 5, 1, True))
        self.assertEqual((seen["counters"], seen["keywords"], seen["controller"]), ({"+1/+1": 2}, ["flying"], 1))

    def test_a_card_is_drawn_again_only_when_it_changes(self):
        """A snapshot uses cards of the one before, so whatever changes one in the same zone must show."""
        obj = self.put(0, "Front", "exile")
        obj.card.data["faces"].append(card("Back", "Creature", text="Protection from red")["faces"][0])
        shown = lambda: self.views.snapshot(0)["exile"][0]
        first = shown()
        self.assertEqual((first["name"], first["other_side"]["name"], "counters" in first), ("Front", "Back", False))
        self.assertIs(shown(), first)
        obj.counters["time"] = 2
        self.assertEqual(shown()["counters"], {"time": 2})
        obj.counters["time"] -= 1
        self.assertEqual(shown()["counters"], {"time": 1})
        obj.counters["age"] = 1
        self.assertEqual(list(shown()["counters"]), ["time", "age"])
        del obj.counters["time"]
        obj.counters["time"] = 1
        self.assertEqual(list(shown()["counters"]), ["age", "time"])
        obj.face = 1
        self.assertEqual((shown()["name"], shown()["other_side"]["name"]), ("Back", "Front"))
        obj.words.append({"kind": "color", "old": "red", "new": "blue", "duration": None})
        self.assertEqual(shown()["text"], "Protection from blue")
        obj.copies.append({"data": card("Double", "Creature"), "duration": None})
        self.assertEqual(shown()["name"], "Double")
        obj.copies.clear()
        obj.words.clear()
        self.assertEqual(shown()["name"], "Back")

    def test_a_card_drawn_for_one_player_stays_hidden_from_the_others(self):
        self.put(0, "Mine", "hand")
        secret = self.put(0, "Secret", "phased-out")
        secret.down = "morph"
        for player in (0, 1, WATCHER, 2, 0):
            view = self.views.snapshot(player)
            self.assertEqual("Secret" in json.dumps(view), player in (0, WATCHER))
            self.assertEqual("Mine" in json.dumps(view), player in (0, WATCHER))

    def test_only_cards_of_the_last_snapshot_are_kept(self):
        obj = self.put(0, "Mine", "graveyard")
        self.views.snapshot(0)
        self.assertIn(obj.id, self.views.drawn)
        moved = self.game.state.move(obj, "exile")
        self.views.snapshot(0)
        self.assertIn(moved.id, self.views.drawn)
        self.assertNotIn(obj.id, self.views.drawn)

    def test_a_permanent_is_drawn_again_only_when_it_changes(self):
        """Each change must show at once, and nothing else may be drawn again. What is drawn with nothing kept is always right."""
        obj, other = self.put(0, "Front", "battlefield", text="Destroy target red creature."), self.put(1, "Other", "battlefield")
        self.put(1, "Host", "battlefield")
        host = self.put(1, "Second host", "battlefield")
        lord = self.put(1, "Lord", "battlefield")
        obj.card.data["faces"].append(card("Back", "Enchantment", text="Flying")["faces"][0])

        def shown():
            view = self.views.snapshot(0)["battlefield"]
            kept, self.views.laid = self.views.laid, {}
            self.assertEqual(json.dumps(view), json.dumps(self.views.snapshot(0)["battlefield"]))  # as JSON, as the order of counters counts
            self.views.laid = kept
            return self.find(view, "Other"), next(c for c in view if c["id"] == obj.id)
        still, last = shown()
        self.assertIs(shown()[1], last)

        def changes(change, *args):
            nonlocal last
            change(*args)
            same, now = shown()
            self.assertIs(same, still)
            self.assertNotEqual(json.dumps(now), json.dumps(last), args)
            last = now
        for name, value in (("tapped", True), ("damage", 1), ("ready", False), ("ready", True), ("protector", 2), ("color", "red"), ("kind", "Elf"),
                            ("value", 3), ("sector", "alpha"), ("controller", 1), ("face", 1), ("face", 0), ("host", {"object": host.id}),
                            ("host", None), ("down", "morph"), ("down", None)):
            changes(setattr, obj, name, value)
        for name, many in (("time", 2), ("time", 1), ("+1/+1", 1)):
            changes(obj.counters.__setitem__, name, many)
        del obj.counters["time"]
        changes(obj.counters.__setitem__, "time", 1)  # the same ones in another order
        changes(obj.words.append, {"kind": "color", "old": "red", "new": "blue", "duration": None})
        changes(obj.copies.append, {"data": card("Double", "Creature"), "duration": None})
        changes(obj.copies.clear)
        changes(obj.words.clear)
        changes(lambda: self.game.board.post("effect", source=lord.id, timestamp=99, duration="source", affects={"name": "Front"},
                                             operations={"6": {"add-keywords": ["flying"]}}))
        changes(self.game.state.move, lord, "graveyard")

    def test_a_class_and_a_room_are_drawn_again_as_they_open(self):
        group = self.put(0, "Group", "battlefield", "Enchantment", subtypes=["Class"], pt=None)
        level = lambda: self.find(self.views.snapshot(0)["battlefield"], "Group")["level"]
        self.assertEqual(level(), 1)
        group.level = 2
        self.assertEqual(level(), 2)
        data = card("Hall", "Enchantment", text="Flying", subtypes=["Room"], layout="split")
        data["faces"].append(card("Cellar", "Enchantment", text="Trample", subtypes=["Room"])["faces"][0])
        room = self.game.state.add_card(0, "hall", data, "battlefield")
        for doors, name in (((), "a locked Room"), ((0,), "Hall"), ((1,), "Cellar"), ((0, 1), "Hall // Cellar")):
            room.doors = doors
            self.assertIn(name, [c["name"] for c in self.views.snapshot(0)["battlefield"]])

    def test_an_attachment_names_its_host_as_it_is_now(self):
        host, aura = self.put(0, "Front", "battlefield"), self.put(0, "Wings", "battlefield", "Enchantment", subtypes=["Aura"], pt=None)
        host.card.data["faces"].append(card("Back", "Creature")["faces"][0])
        aura.host = {"object": host.id}
        on = lambda: self.find(self.views.snapshot(0)["battlefield"], "Wings")["attached_to"]["name"]
        self.assertEqual(on(), "Front")
        host.face = 1
        self.assertEqual(on(), "Back")

    def test_where_haste_comes_from_follows_the_effects(self):
        obj, giver = self.put(0, "Runner", "battlefield"), self.put(1, "Giver", "battlefield")
        obj.ready = False
        source = lambda player=0: self.find(self.views.snapshot(player)["battlefield"], "Runner").get("haste_from")
        self.assertIsNone(source())
        effect = self.game.board.post("effect", source=giver.id, timestamp=99, duration="source", affects={"name": "Runner"},
                                      operations={"6": {"add-keywords": ["haste"]}})
        self.assertEqual(source(), ["Giver"])
        giver.down = "morph"
        self.assertEqual(source(1), ["a face-down creature"])
        giver.down = None
        self.assertEqual(source(), ["Giver"])
        obj.ready = True
        self.assertIsNone(source())
        obj.ready = False
        self.assertEqual(source(), ["Giver"])
        self.game.board.erase(effect)
        self.assertIsNone(source())

    def test_a_permanent_drawn_for_one_player_stays_hidden_from_the_others(self):
        secret = self.put(0, "Secret", "battlefield")
        self.views.snapshot(1)
        secret.down = "morph"
        for player in (0, 1, WATCHER, 2, 0):
            self.assertEqual("Secret" in json.dumps(self.views.snapshot(player)), player in (0, WATCHER))

    def test_only_permanents_of_the_last_snapshot_are_kept(self):
        obj = self.put(0, "Mine", "battlefield")
        self.views.snapshot(0)
        self.assertIn(obj.id, self.views.laid)
        self.game.state.move(obj, "graveyard")
        self.views.snapshot(0)
        self.assertNotIn(obj.id, self.views.laid)

    def test_attachments_the_stack_and_combat(self):
        host, blocker = self.put(0, "Host", "battlefield"), self.put(1, "Wall", "battlefield")
        aura = self.put(0, "Wings", "battlefield", "Enchantment", subtypes=["Aura"], pt=None)
        aura.host = {"object": host.id}
        spell = self.put(0, "Bolt", "stack", "Instant", pt=None)
        spell.choices = {"targets": [{"object": blocker.id, "mode": None, "slot": 1}, {"player": 2, "mode": None, "slot": 2}], "x": 3}
        self.game.state.add_ability(1, {"ability": "wall-1", "source": blocker.id, "event": 12})
        from magic3.engine.combat import Attack
        self.game.state.attacks = {host.id: Attack(1, None, True, [blocker.id])}
        view = self.views.snapshot(2)
        self.assertEqual(self.find(view["battlefield"], "Wings")["attached_to"], {"id": host.id, "name": "Host"})
        bolt, ability = view["stack"]
        self.assertEqual((bolt["name"], bolt["x"], bolt["targets"]), ("Bolt", 3, [{"id": blocker.id, "name": "Wall"}, {"player": 2}]))
        self.assertEqual((ability["name"], ability["controller"]), ("Wall's ability", 1))
        self.assertEqual(view["combat"], [{"attacker": {"id": host.id, "name": "Host"}, "player": 1, "blocked": True,
                                           "blockers": [{"id": blocker.id, "name": "Wall"}]}])

    def test_life_poison_mana_and_commander_damage(self):
        boss = self.game.state.objects[self.game.state.zone("command", 1)[0]]
        me = self.game.state.players[0]
        me.life, me.poison, me.pool = 31, 2, ["G", "G"]
        me.commander_damage[boss.card.id] = 6
        seen = self.views.snapshot(1)["players"][0]
        self.assertEqual((seen["life"], seen["poison"], seen["mana"]), (31, 2, ["G", "G"]))
        self.assertEqual(seen["commander_damage"], [{"commander": "Boss", "owner": 1, "damage": 6}])

    def test_a_face_down_exiled_card_is_seen_only_by_who_may_look(self):
        self.game.resolving = {"controller": 1}
        carry_out(self.game, {"action": "move", "object": self.put(0, "Secret", "hand").id, "to": "exile", "face-down": True})
        for player in (0, 2):
            self.assertEqual(self.views.snapshot(player)["exile"], [{"face_down": True, "owner": 0}])
        self.assertEqual(self.views.snapshot(1)["exile"][0]["name"], "Secret")
        self.assertNotIn("Secret", json.dumps(self.told(2)))

    def test_708_5_a_face_down_permanent_is_known_only_to_its_controller(self):
        carry_out(self.game, {"action": "move", "object": self.put(0, "Secret", "library").id, "to": "battlefield", "controller": 1, "face-down": "manifest"})
        for player in (0, 2):
            shown = self.views.snapshot(player)["battlefield"][0]
            self.assertEqual((shown["name"], shown["face_down"], shown["power"]), ("a face-down creature", True, 2))
            self.assertNotIn("Secret", json.dumps([shown, self.told(player)]))
        self.assertEqual(self.views.snapshot(1)["battlefield"][0]["beneath"]["name"], "Secret")

    def test_a_face_down_spell_is_known_only_to_its_controller(self):
        carry_out(self.game, {"action": "move", "object": self.put(0, "Secret", "hand").id, "to": "stack", "controller": 0, "face-down": "morph"})
        self.assertNotIn("Secret", json.dumps([self.views.snapshot(1), self.told(1)]))
        self.assertEqual(self.views.snapshot(0)["stack"][0]["beneath"]["name"], "Secret")

    def test_708_9_everyone_learns_what_it_was_as_it_leaves_or_turns_up(self):
        for line in ({"action": "move", "to": "hand"}, {"action": "turn-face-up"}):
            carry_out(self.game, {"action": "move", "object": (old := self.put(0, "Secret", "library")).id, "to": "battlefield", "face-down": "manifest"})
            self.views.waiting.clear()
            carry_out(self.game, {**line, "object": self.game.state.became[old.id]})
            self.assertIn("Secret", json.dumps(self.told(1)))

    def test_a_foretold_card_is_seen_only_by_its_owner(self):
        carry_out(self.game, {"action": "move", "object": (old := self.put(0, "Secret", "hand")).id, "to": "exile"})
        self.game.state.objects[self.game.state.became[old.id]].foretold = 5
        self.assertEqual(self.views.snapshot(1)["exile"], [{"face_down": True, "owner": 0}])
        self.assertEqual(self.views.snapshot(0)["exile"][0]["name"], "Secret")
        self.assertNotIn("Secret", json.dumps(self.told(1)))
        self.assertIn("Secret", json.dumps(self.told(0)))


class EventTest(ViewCase):
    def test_only_who_draws_sees_the_card(self):
        carry_out(self.game, {"action": "draw-card", "player": 0})
        mine, theirs = self.told(0)[0], self.told(1)[0]
        self.assertIn(mine["object"]["name"], ("Bear", "Forest"))
        self.assertEqual((theirs["player"], theirs["object"]), (0, {}))

    def test_an_unknown_event_or_field_is_not_sent(self):
        self.game.happened("new-thing", player=0, card="secret")
        self.game.happened("shuffle", player=0, card="secret")
        self.assertEqual(self.told(1), [{"action": "shuffle", "turn": 5, "cycle": 1, "taken": 0, "step": "main-1", "player": 0}])

    def test_everyone_hears_that_a_text_changed_and_can_read_it(self):
        obj = self.put(0, "Known", "battlefield", text="Protection from black")
        run(self.game.carry_out([{"action": "change-text", "object": obj.id, "player": 0, "either": ["color"]}]), "black", "red")
        self.assertEqual(self.told(1)[-1]["object"]["name"], "Known")
        self.assertEqual(self.views.snapshot(1)["battlefield"][0]["text"], "Protection from red")

    def test_a_card_that_goes_from_a_library_to_a_hand_is_hidden(self):
        card = self.put(0, "Secret", "library")
        carry_out(self.game, {"action": "move", "object": card.id, "to": "hand"})
        self.assertEqual(self.told(0)[0]["object"]["name"], "Secret")
        event, = self.told(1)
        self.assertEqual((event["object"], event["from"], event["to"]), ({}, "library", "hand"))
        self.assertNotIn("was", event)

    def test_a_card_that_its_searcher_had_to_reveal_is_named_but_has_no_id(self):
        for reveals, shown in ({"reveals": "taken"}, [{"name": "Secret"}] * 2), ({}, [{}]):
            self.views.waiting.clear()
            self.put(0, "Secret", "library")
            run(self.game.carry_out([{"action": "search", "player": 0, "count": 1, "name": "Secret", "to": "hand", **reveals}]), "Secret")
            self.assertEqual([event["object"] for event in self.told(1) if event["action"] in ("reveal", "move")], shown, reveals)

    def test_only_what_is_revealed_of_the_cards_looked_at_is_named(self):
        for reveals, shown in (("all", ["Secret", "Other", "Secret"]), ("taken", ["Secret", "Secret"]), (None, [None])):
            self.views.waiting.clear()
            self.put(0, "Other", "library"), self.put(0, "Secret", "library")
            run(self.game.carry_out([{"action": "dig", "player": 0, "count": 2, "to": "hand", "rest": "bottom", "reveals": reveals}]), "Secret")
            self.assertEqual([event["object"].get("name") for event in self.told(1) if event["action"] in ("reveal", "move")], shown, reveals)

    def test_a_revealed_card_that_stays_in_the_library_is_hidden_again(self):
        secret = self.put(0, "Secret", "library")
        self.game.resolving = {"source": None}
        self.game.happened("reveal", player=0, object=secret.id, card="secret")
        self.game.resolving = {}
        carry_out(self.game, {"action": "draw-card", "player": 0})
        self.assertEqual([event["object"] for event in self.told(1)], [{"name": "Secret"}, {}])

    def test_a_card_revealed_from_a_hand_is_named_but_has_no_id(self):
        self.game.happened("reveal", player=0, object=self.put(0, "Shown", "hand").id, card="shown")
        self.assertEqual(self.told(1)[0]["object"], {"name": "Shown"})

    def test_a_permanent_that_returns_to_a_hand_is_named_but_its_new_id_is_not_sent(self):
        obj = self.put(0, "Known", "battlefield")
        carry_out(self.game, {"action": "move", "object": obj.id, "to": "hand"})
        event, = self.told(1)
        self.assertEqual((event["object"], event["was"]), ({"name": "Known"}, obj.id))
        self.assertEqual(self.told(0)[0]["object"], {"id": self.game.state.became[obj.id], "name": "Known"})

    def test_the_order_in_which_cards_go_to_a_library_is_not_sent(self):
        cards = [self.put(0, name, "graveyard") for name in ("Zebra", "Ant", "Moose")]
        carry_out(self.game, *({"action": "move", "object": c.id, "to": "library", "bottom": True} for c in cards))
        self.assertEqual([event["object"]["name"] for event in self.told(1)], ["Ant", "Moose", "Zebra"])

    def test_a_played_and_a_discarded_card_are_seen_by_all(self):
        for to in ("battlefield", "graveyard"):
            self.views.waiting.clear()
            carry_out(self.game, {"action": "move", "object": self.put(0, "Seen", "hand").id, "to": to})
            event = self.told(1)[0]
            self.assertEqual(event["object"], {"id": self.game.state.zone(to, 0)[-1], "name": "Seen"})
            self.assertNotIn("was", event)


class DecisionViewTest(ViewCase):
    def request(self, player, prompt, *options):
        decision = next(self.game.ask(player, "choose", prompt, options))
        return self.views.request(player, 1, decision)

    def test_an_option_says_no_more_than_its_label_action_and_visible_object(self):
        obj = self.put(0, "Seen", "battlefield")
        request = self.request(0, "Which?", ("Seen", {"action": "attack", "object": obj.id, "card": "seen", "plays": [{"secret": 1}]}))
        self.assertEqual(request.options, [{"id": 0, "label": "Seen", "action": "attack", "object": obj.id}])

    def test_an_option_may_stand_for_nothing(self):
        self.assertEqual(self.request(0, "Which?", ("None", None)).options, [{"id": 0, "label": "None"}])

    def test_hidden_cards_have_no_id_in_an_option_or_its_label(self):
        theirs, top = self.put(1, "Theirs", "hand"), self.put(0, "Top", "library")
        request = self.request(0, f"Not Theirs #{theirs.id}?", (f"Theirs #{theirs.id}", {"object": theirs.id}), ("Top", {"object": top.id}))
        self.assertEqual(request.options, [{"id": 0, "label": "Theirs"}, {"id": 1, "label": "Top"}])
        self.assertEqual(request.prompt, "Not Theirs?")

    def test_a_face_down_card_is_not_named_to_someone_who_picks_it(self):
        secret = self.put(1, "Secret", "exile")
        secret.face_down = True
        request = self.request(0, "Which?", (f"Secret #{secret.id}", {"object": secret.id}))
        self.assertEqual(request.options, [{"id": 0, "label": "a face-down card"}])


class Snoop(Local):
    """A client whose messages are checked against the real game as they are sent."""

    def __init__(self, table, check):
        super().__init__(table)
        self.check = check

    def send(self, line):
        self.check(self, line)
        super().send(line)


class LeakTest(unittest.TestCase):
    """Random games in which every card has a name of its own, so that naming one gives it away."""
    TURNS = 9

    def test_no_message_names_or_numbers_a_hidden_card(self):
        names = ["apology-tour-deck", "fatass-creatures", "grix-dix", "shelob-fr"]
        decks = [json.loads((DECKS / f"{name}.json").read_text(encoding="utf-8")) for name in names]
        for seed in (1, 2):
            with self.subTest(seed=seed):
                self.play(decks, seed)

    def play(self, decks, seed):
        self.table = table = Table(decks, seed=seed)
        self.game, self.checked, self.log_from, self.revealed, self.ever = table.game, 0, {}, set(), {}
        self.told, self.game.happened = self.game.happened, self.happened
        for obj in self.game.state.objects.values():
            data = deepcopy(obj.card.data)
            for face in data["faces"]:
                key, face["name"] = card_key(face["name"]), face["name"] + mark(obj.card.id)
                self.assertEqual(card_key(face["name"]), key)
            obj.card.data = data
        dice = random.Random(seed)
        for player in range(4):  # a quick start, with the cards that search, look, reveal and exile face down
            cards = [self.game.state.objects[id] for id in self.game.state.library(player)]
            lands = [obj for obj in cards if "Land" in obj.card.data["faces"][0]["types"]]
            sly = [obj for obj in cards if obj not in lands
                   and re.search("library|face down|foretell", obj.card.data["faces"][0]["oracleText"].lower())]
            for obj in dice.sample(lands, 9):
                self.game.state.move(obj, "battlefield")
            for obj in dice.sample(sly, min(len(sly), 9)):
                self.game.state.move(obj, "hand")
            for obj, how in zip(dice.sample([obj for obj in cards if obj.id in self.game.state.objects], 4), ("cloak", "manifest", "manifest", "effect")):
                self.game.state.move(obj, "battlefield").down = how
        clients = [Snoop(table, self.check) for _ in decks]
        for client in clients:
            client.say(Join())
        policies = [Wild(seed * 10 + n) for n in range(4)]
        while not table.over and self.game.state.turn <= self.TURNS:
            for client, policy in zip(clients, policies):
                for message in client.hear():
                    if dice.random() < 0.05:
                        client.say(Look())
                    if reply := policy.answer(message):
                        client.say(reply)
        self.assertGreater(self.checked, 1000)
        done = Counter(event["action"] for event in self.game.log)
        self.assertGreater(done["cast"], 20)
        self.assertGreater(done["shuffle"], 0)

    def happened(self, action, **details):
        """Notes what the engine says was revealed."""
        if action == "reveal":
            self.revealed.add(self.game.state.objects[details["object"]].card.id)
        self.told(action, **details)

    def check(self, client, line):
        self.checked += 1
        player, state, message = self.table.sitting.get(client), self.game.state, json.loads(line)
        if player is None:
            return
        self.assertNotIn("seed", message)
        hidden = [obj for obj in state.objects.values() if obj.card and self.is_hidden(obj, player)]
        for option in message.get("options", ()):
            del option["id"]  # it only counts them
        ids = set(numbers(message))
        ever = self.ever.setdefault(player, set())
        ever |= {obj.id for obj in hidden if not obj.down}  # an ID is never used again, so these must never be sent
        self.assertFalse(ids & ever, line)
        self.assertFalse(ids & {obj.card.id for obj in state.objects.values() if obj.card}, line)
        text = json.dumps(message, ensure_ascii=False)
        if message["message"] == "DecisionRequest" and message["kind"] in (
                "search", "dig", "scry", "surveil", "order", "choose", "offer", "cast", "to-library", "copy", "as-enters", "enchant", "value", "attack"):
            return  # the effect shows its player a card, or it is about to enter
        shown = marked(text)
        allowed = {obj.card.id for obj in state.objects.values() if obj.card and not self.is_hidden(obj, player)}
        allowed |= {n for obj in [*state.permanents(), *map(state.objects.get, state.zone("stack"))] if obj.card
                    for n in marked(obj.printed["name"])}  # copies too
        for obj in map(state.objects.get, state.zone("stack")):  # a target or source may have gone, but everyone saw what it was
            about = [target.get("object") for target in obj.choices.get("targets") or []] + [(obj.ability or {}).get("source")]
            allowed |= {n for id in about if id in state.gone and state.gone[id].card for n in marked(state.gone[id].printed["name"])}
        if message["message"] == "Events":
            allowed |= self.just_seen(player) | self.revealed
        self.assertFalse(shown - allowed, line)

    def is_hidden(self, obj, player):
        if obj.zone == "hand":
            return obj.card.owner != player
        if obj.down:  # everyone knows that it is there, but not what it is
            return (self.game.look(obj)["controller"] if obj.zone == "battlefield" else obj.controller) != player
        return obj.zone == "library" or obj.zone == "exile" and (obj.face_down or obj.foretold is not None) and obj.card.owner != player

    def just_seen(self, player):
        """The cards that something in the open happened to since the last events, worked out from the engine's own log."""
        found = set()
        for event in self.game.log[self.log_from.get(player, 0):]:
            for id in (event.get("object"), event.get("source"), event.get("was"), event.get("host")):
                obj = self.game.state.objects.get(id) or self.game.state.gone.get(id) \
                    or self.game.state.objects.get(self.game.state.became.get(id))
                if obj and obj.card is None:  # an ability is known by its source, which may have gone to pay for it
                    obj = self.game.state.gone.get(obj.ability.get("source"))
                if obj is None or obj.card is None:
                    continue
                if obj.down and obj.id in self.game.state.objects and self.is_hidden(obj, player):
                    continue
                was_open = event.get("from") in OPEN or event.get("from") == "exile" and "was" in event and event["was"] not in self.ever[player]
                if was_open or obj.zone in OPEN or event["action"] == "reveal" or obj.card.owner == player:
                    found |= {obj.card.id, *marked(obj.printed["name"])}
        self.log_from[player] = len(self.game.log)
        return found


class Wild(Policy):
    """Does anything it is offered, but doesn't always do something."""

    def pick(self, request):
        options = [option for option in request.options if option.get("action") != "mana"]
        if request.kind == "mulligan":
            return self.random.choice([0] + [len(request.options) - 1] * 7)
        if request.kind == "priority":
            options = options[1:] if options[1:] and self.random.random() < 0.7 else options[:1]
        return self.random.choice(options)["id"]


def mark(number):
    """The number in characters that the engine drops when it looks for a card's rules by its name."""
    return "".join(chr(0xE000 + int(digit)) for digit in str(number)) + "\ue00a"


def marked(text):
    return {int("".join(str(ord(c) - 0xE000) for c in found)) for found in re.findall("([\ue000-\ue009]+)\ue00a", text)}


def numbers(value, key=None):
    """Every ID in a message: what is called one, and what follows a # in a label."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from numbers(inner, name)
    elif isinstance(value, list):
        for inner in value:
            yield from numbers(inner, key)
    elif isinstance(value, str):
        yield from (int(n) for n in re.findall(r"#(\d+)", value))
    elif key in ("id", "was", "object") and value > 3:  # players have numbers too
        yield value


if __name__ == "__main__":
    unittest.main()
