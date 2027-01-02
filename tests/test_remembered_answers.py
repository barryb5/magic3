"""What rules said may be picked is remembered while nothing they go by changes. Each of these would be wrong if that went on too long."""
import unittest

from magic3.engine.announce import candidates
from magic3.engine.rules import _reading
from tests.test_attachments import AttachCase

ASKED = """
(defrule tester-players (picking (id ?id) (ability tester-players)) (player (id ?p)) => (assert (may-pick (for ?id) (player ?p))))
(defrule tester-poor (picking (id ?id) (ability tester-poor)) (player (id ?p) (life ?n&:(< ?n 10))) => (assert (may-pick (for ?id) (player ?p))))
(defrule tester-graves (picking (id ?id) (ability tester-graves)) (zone-card (id ?p) (zone graveyard)) => (assert (may-pick (for ?id) (object ?p))))
(defrule tester-spells (picking (id ?id) (ability tester-spells)) (stack-item (id ?p)) => (assert (may-pick (for ?id) (object ?p))))
(deffunction marked (?p) (any-factp ((?n note)) (and (eq ?n:name mark) (eq (nth$ 1 ?n:data) ?p))))
(deffunction singled-out (?p) (marked ?p))
(defrule mark (logical (turn (step upkeep)) (permanent (id ?p) (card bear))) => (assert (note (name mark) (data ?p))))
(defrule haven (logical (turn (step draw))) => (assert (note (name player-protected) (data 1))))
(defrule tester-marked (picking (id ?id) (ability tester-marked)) (permanent (id ?p)) (test (singled-out ?p)) => (assert (may-pick (for ?id) (object ?p))))
"""


class RememberedTest(AttachCase):
    def new_game(self, players=2, extra=""):
        super().new_game(players, ASKED + extra)

    def asks(self, *requests):
        """The answers, as IDs, and how many of these the rules were asked about."""
        board, count = self.game.board, 0

        def watch(writer, verb, fact):
            nonlocal count
            count += verb == "add" and fact.kind == "picking"
        board.on_edit = watch
        found = candidates(self.game, [{"controller": 0, **r} for r in requests])
        board.on_edit = None
        return [[c.get("object", c.get("player")) for c in slots[1]] for slots in found], count

    def ask(self, ability, **more):
        (found,), _ = self.asks({"ability": ability, **more})
        return found

    def enter(self, step):
        """The rules see the new step, and have finished with it, before anything is asked."""
        self.game.state.step = step
        self.game.nap()

    def bolt(self, **more):
        return self.ask("spell", card="bolt", targeted=True, **more)

    def test_rules_are_not_asked_again_while_nothing_changed(self):
        bear = self.put("bear")
        bolt, magnet = ({"ability": "spell", "card": card, "targeted": True} for card in ("bolt", "magnet"))
        self.assertEqual(self.asks(bolt), ([[bear.id]], 1))
        self.assertEqual(self.asks(bolt), ([[bear.id]], 0))
        self.game.state.players[1].life = 7
        self.enter("upkeep")  # no rule that answers reads the step, this life or the note that now appears
        self.assertTrue(self.game.board.facts("note"))
        self.assertEqual(self.asks(magnet, bolt), ([[bear.id], [bear.id]], 1))

    def test_permanents_that_change(self):
        bear, golem = self.put("bear"), self.put("golem", 1)
        self.assertEqual(self.bolt(), [bear.id, golem.id])
        golem.granted = ["hexproof"]
        self.assertEqual(self.bolt(), [bear.id])
        golem.granted = []
        self.assertEqual(self.bolt(), [bear.id, golem.id])
        self.game.state.move(bear, "graveyard")
        self.assertEqual(self.bolt(), [golem.id])

    def test_who_asks_and_with_what_counts(self):
        bear, slippery = self.put("bear"), self.put("slippery", 1)
        self.assertEqual(self.bolt(), [bear.id])
        self.assertEqual(self.bolt(controller=1), [bear.id, slippery.id])
        self.assertEqual(self.bolt(), [bear.id])
        bear.granted = ["protection-from-W"]
        white, blue = self.put("strength", zone="hand"), self.put("theft", zone="hand")
        self.assertEqual(self.bolt(source=blue.id), [bear.id])
        self.assertEqual(self.bolt(source=white.id), [])
        self.assertEqual(self.bolt(itself=bear.id), [])  # rule 115.5
        self.assertEqual(self.bolt(), [bear.id])

    def test_a_source_whose_colour_changes(self):
        bear, sword = self.put("bear"), self.put("sword")
        bear.granted = ["protection-from-U"]
        self.game.nap()
        self.assertEqual(self.bolt(source=sword.id), [bear.id])
        self.game.board.post("effect", source=sword.id, timestamp=1, duration="turn", affects=[sword.id], operations={"5": {"set-colors": ["U"]}})
        self.game.nap()
        self.assertEqual(self.bolt(source=sword.id), [])

    def test_players(self):
        self.new_game(3)
        self.assertEqual(self.ask("tester-players"), [0, 1, 2])
        self.assertEqual(self.ask("tester-players", targeted=True), [0, 1, 2])
        self.enter("draw")
        self.assertEqual(self.ask("tester-players", targeted=True), [0, 2])
        self.enter("end")
        self.assertEqual(self.ask("tester-players", targeted=True), [0, 1, 2])
        self.assertEqual(self.ask("tester-poor"), [])
        self.game.state.players[2].life = 5
        self.assertEqual(self.ask("tester-poor"), [2])
        self.game.state.players[2].lost = True
        self.assertEqual((self.ask("tester-players", targeted=True), self.ask("tester-poor")), ([0, 1], []))

    def test_cards_elsewhere(self):
        self.assertEqual((self.ask("tester-graves"), self.ask("tester-spells")), ([], []))
        dead, spell = self.put("bear", zone="graveyard"), self.put("bolt", zone="stack")
        self.assertEqual((self.ask("tester-graves"), self.ask("tester-spells")), ([dead.id], [spell.id]))
        self.game.state.move(dead, "exile")
        self.assertEqual(self.ask("tester-graves"), [])

    def test_what_functions_read_counts(self):
        bear = self.put("bear")
        self.assertEqual(self.ask("tester-marked"), [])
        self.enter("upkeep")
        self.assertEqual(self.ask("tester-marked"), [bear.id])

    def test_a_rule_that_only_now_gets_to_fire(self):
        """No permanent has changed when this is asked again. Only running the rules gives the golem hexproof."""
        self.new_game(extra="""
            (defrule late-veil (logical (turn (step main-2)) (permanent (id ?p) (card golem) (timestamp ?t))) =>
               (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p) (operations layer 6 add-keywords hexproof))))""")
        golem = self.put("golem", 1)
        self.assertEqual(self.bolt(), [golem.id])
        self.game.state.step = "main-2"
        self.assertEqual(self.bolt(), [])
        self.assertEqual(self.bolt(), [])
        self.assertFalse(self.game.board.facts("picking") or self.game.board.facts("may-pick"))

    def test_changing_an_answer_does_not_change_the_next(self):
        bear = self.put("bear")
        request = {"ability": "spell", "card": "bolt", "controller": 0}
        for _ in range(2):
            found, = candidates(self.game, [request])
            self.assertEqual(found, {1: [{"object": bear.id}]})
            found[1][0]["slot"] = 1
            found[1].append("more")
            found[2].append("more")

    def test_nothing_is_remembered_once_rules_were_loaded_during_a_game(self):
        bear = self.put("bear")
        self.bolt()
        self.game.rules._learned.add("tester")
        self.addCleanup(self.game.rules._learned.discard, "tester")
        self.assertEqual(self.asks({"ability": "spell", "card": "bolt"}), ([[bear.id]], 1))
        self.assertEqual(self.asks({"ability": "spell", "card": "bolt"}), ([[bear.id]], 1))

    def test_what_a_rule_goes_by(self):
        kinds, _, about = _reading("(defrule a (picking (id ?id) (ability b|c) (card d)) (note (name e) (data ?p)) (player (id ?p)) => (assert (may-pick (for ?id) (player ?p))))")
        self.assertEqual((kinds - {"picking", "may-pick", "assert"}, about), ({("note", "e"), "player"}, ({"b", "c"}, {"d"})))
        for loose in ("(note (data ?p))", "(note (name ?any))", "(note (name e|f))", "(note (name e)) (test (any-factp ((?n zone-card note)) TRUE))"):
            self.assertIn("note", _reading(f"(defrule a (picking (ability ?b)) {loose} => (assert (may-pick)))")[0], loose)
        for loose in ("(picking (ability ~b))", "(picking (ability ?b&:(neq ?b c)))", "(picking)", "(picking (ability b)) (not (picking (ability c)))"):
            self.assertIsNone(_reading(f"(defrule a {loose} => (assert (may-pick)))")[2][0], loose)


if __name__ == "__main__":
    unittest.main()
