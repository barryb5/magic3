"""Who can, can't and must attack or block. Test names give the rule they cover."""
import itertools
import random
import time
import unittest

from magic3.engine.combat import Plan
from tests.test_combat import CombatCase, attack, block, fight
from tests.test_engine import card, new_game, run

GOAD = """
(defrule test-goad
   (resolving (ability test-goad) (controller ?c) (about ?p))
   =>
   (goad ?p ?c))
(defrule test-attack-player-one
   (action (action attack) (id ?option) (object ?p) (defender 1))
   (permanent (id ?p) (keywords $? hates-player-one $?))
   =>
   (assert (obeys (option ?option) (object ?p) (requirement hates-player-one))))
(defrule test-lonely
   (action (action block) (attacker ?p))
   (permanent (id ?p) (keywords $? lonely $?))
   =>
   (assert (limit (attacker ?p) (most 1))))"""


class LimitCase(CombatCase):
    def new_game(self, players=2):
        self.game = new_game(rules=GOAD, players=players)

    def setUp(self):
        self.new_game()

    def goad(self, creature, by):
        run(self.game.follow_rules({"ability": "test-goad", "controller": by, "about": creature.id}))

    def options(self, asked, kind, nth=0):
        """The labels offered by the nth decision of this kind."""
        return [o.label for o in [d for d in asked if d.kind == kind][nth].options]

    def land(self, player, name, *subtypes, basic=True):
        data = card(name, "Land", supertypes=["Basic"] if basic else [], subtypes=subtypes)
        return self.game.state.add_card(player, "land", data, "battlefield")

    def can_block(self, *choices):
        return "block" in [d.kind for d in fight(self.game, *choices)]


class LandwalkTest(LimitCase):
    WALKS = {"Plainswalk": "Plains", "Islandwalk": "Island", "Swampwalk": "Swamp", "Mountainwalk": "Mountain",
             "Forestwalk": "Forest"}

    def test_702_14_each_walk_needs_its_own_land_type(self):
        for walk, wanted in self.WALKS.items():
            for land in self.WALKS.values():
                with self.subTest(walk=walk, land=land):
                    self.new_game()
                    self.creature(1, 1, 1), self.land(1, land, land)
                    self.assertEqual(self.can_block(attack(self.creature(0, 2, 2, walk))), land != wanted)

    def test_a_nonbasic_land_with_the_type_counts(self):
        self.creature(1, 1, 1), self.land(1, "Dual", "Forest", "Island", basic=False)
        self.assertFalse(self.can_block(attack(self.creature(0, 2, 2, "Forestwalk"))))

    def test_nonbasic_landwalk(self):
        for basic in (True, False):
            self.new_game()
            self.creature(1, 1, 1), self.land(1, "Somewhere", "Forest", basic=basic)
            self.assertEqual(self.can_block(attack(self.creature(0, 2, 2, "Nonbasic landwalk"))), basic)

    def test_only_the_defending_players_lands_count(self):
        self.creature(1, 1, 1), self.land(0, "Swamp", "Swamp")
        self.assertTrue(self.can_block(attack(self.creature(0, 2, 2, "Swampwalk"))))


class MenaceTest(LimitCase):
    def test_702_111_one_creature_cannot_block_it(self):
        thug = self.creature(0, 2, 2, "Menace")
        self.creature(1, 1, 1)
        self.assertFalse(self.can_block(attack(thug)))
        self.assertEqual(self.life(), [40, 38])

    def test_a_second_blocker_must_follow_the_first(self):
        thug, bear = self.creature(0, 2, 2, "Menace"), self.creature(0, 2, 2)
        a, b, c = (self.creature(1, 1, 1) for _ in range(3))
        asked = fight(self.game, attack(thug), attack(bear), block(a, thug), block(c, bear), block(b, thug), "2 to")
        self.assertIn("Done", self.options(asked, "block", 0))
        self.assertNotIn("Done", self.options(asked, "block", 1))
        self.assertEqual(self.options(asked, "block", 2), [f"plain 1/1 {block(b, thug)}"])
        self.assertEqual(self.life(), [40, 40])

    def test_blockers_are_not_offered_to_a_menace_attacker_they_could_not_finish_blocking(self):
        one, two = self.creature(0, 2, 2, "Menace"), self.creature(0, 2, 2, "Menace")
        a, b = self.creature(1, 1, 1), self.creature(1, 1, 1)
        asked = fight(self.game, attack(one), attack(two), block(a, one), block(b, one), "2 to")
        self.assertEqual(len(self.options(asked, "block", 1)), 1)

    def test_most_one_blocker(self):
        shy = self.creature(0, 2, 2, "Lonely")
        a = self.creature(1, 1, 1)
        self.creature(1, 1, 1)
        asked = fight(self.game, attack(shy), block(a, shy))
        self.assertEqual(len([d for d in asked if d.kind == "block"]), 1)


class ForcedTest(LimitCase):
    def test_508_1d_attacks_each_combat_if_able(self):
        berserker = self.creature(0, 2, 2, "Attacks if able")
        other = self.creature(0, 2, 2)
        asked = fight(self.game, attack(berserker))
        self.assertEqual(self.options(asked, "attack", 0), [f"Attacks if able 2/2 {attack(berserker)}", f"plain 2/2 {attack(other)}"])
        self.assertIn("Done", self.options(asked, "attack", 1))

    def test_a_forced_attacker_that_cannot_attack_stays_home(self):
        self.creature(0, 2, 2, "Attacks if able").tapped = True
        self.creature(0, 2, 2, "Attacks if able", "Defender")
        self.assertNotIn("attack", [d.kind for d in fight(self.game)])

    def test_a_creature_forced_to_attack_one_player(self):
        self.new_game(players=3)
        hater = self.creature(0, 2, 2, "Hates player one")
        asked = fight(self.game, attack(hater, 1))
        self.assertEqual(len(self.options(asked, "attack")), 1)

    def test_509_1c_blocks_if_able(self):
        bear, guard = self.creature(0, 2, 2), self.creature(1, 1, 1, "Blocks if able")
        asked = fight(self.game, attack(bear), block(guard, bear))
        self.assertNotIn("Done", self.options(asked, "block"))

    def test_lure_makes_every_able_creature_block_it(self):
        lure, bear = self.creature(0, 2, 2, "Lure"), self.creature(0, 2, 2)
        a, b = self.creature(1, 1, 1), self.creature(1, 1, 1)
        self.creature(1, 1, 1).tapped = True
        asked = fight(self.game, attack(lure), attack(bear), block(a, lure), block(b, lure), "2 to")
        self.assertEqual([len(self.options(asked, "block", n)) for n in (0, 1)], [2, 1])

    def test_must_be_blocked_needs_only_one_blocker(self):
        bait, bear = self.creature(0, 2, 2, "Must be blocked"), self.creature(0, 2, 2)
        a, b = self.creature(1, 1, 1), self.creature(1, 1, 1)
        asked = fight(self.game, attack(bait), attack(bear), block(a, bait))
        self.assertNotIn("Done", self.options(asked, "block", 0))
        self.assertIn("Done", self.options(asked, "block", 1))

    def test_509_1c_the_most_requirements_are_met_without_breaking_a_restriction(self):
        """A lone creature can't be made to block a menace creature, but two can."""
        for blockers in (1, 2):
            self.new_game()
            thug = self.creature(0, 2, 2, "Menace", "Lure")
            guards = [self.creature(1, 1, 1) for _ in range(blockers)]
            choices = [block(g, thug) for g in guards] + ["2 to"] if blockers == 2 else []
            asked = fight(self.game, attack(thug), *choices)
            self.assertEqual("block" in [d.kind for d in asked], blockers == 2)
            if blockers == 2:
                self.assertNotIn("Done", self.options(asked, "block", 0))

    def test_a_crowded_forced_combat_is_quick(self):
        thugs = [self.creature(0, 1, 1, "Menace", "Lure") for _ in range(6)]
        for _ in range(12):
            self.creature(1, 1, 1)
        start = time.time()
        steps, self.game.state.steps = self.game._play_steps(), ["declare-attackers", "declare-blockers"]
        decision = next(steps)
        with self.assertRaises(StopIteration):
            while True:
                decision = steps.send(0)
        self.assertEqual(sum(len(a.blockers) for a in self.game.state.attacks.values()), 12)
        self.assertNotIn(1, [len(a.blockers) for a in self.game.state.attacks.values()])
        self.assertLess(time.time() - start, 5)


class PlanTest(unittest.TestCase):
    """Compares what a player is offered with a list of every legal declaration, on random small boards."""

    def legal(self, options, obeys, limits):
        """Every declaration that breaks no limit and meets the most requirements, worked out the long way."""
        by_creature = {}
        for o in options:
            by_creature.setdefault(o["object"], [None]).append(o["id"])
        attacker = {o["id"]: o["attacker"] for o in options}
        found = []
        for choice in itertools.product(*by_creature.values()):
            used = {id for id in choice if id is not None}
            counts = {}
            for id in used:
                counts[attacker[id]] = counts.get(attacker[id], 0) + 1
            if all(limit["least"] <= counts[limit["attacker"]] <= limit.get("most", 99)
                   for limit in limits if limit["attacker"] in counts):
                met = {(f["requirement"], f["object"], f.get("source")) for f in obeys if f["option"] in used}
                found.append((len(met), frozenset(used)))
        most = max(n for n, _ in found)
        return {used for n, used in found if n == most}

    def test_offers_exactly_the_legal_declarations(self):
        r = random.Random(1)
        for _ in range(400):
            attackers, blockers = range(1, r.randint(2, 4)), range(11, 11 + r.randint(1, 4))
            pairs = [(b, a) for b in blockers for a in attackers if r.random() < .8]
            options = [{"id": n, "object": b, "attacker": a} for n, (b, a) in enumerate(pairs)]
            limits = [{"attacker": a, "least": 2} if r.random() < .7 else {"attacker": a, "least": 1, "most": 1}
                      for a in attackers if r.random() < .6]
            obeys = []
            for o in options:
                if o["object"] % 3 == 0:
                    obeys.append({"option": o["id"], "requirement": "blocks", "object": o["object"]})
                if o["attacker"] == 1 and r.random() < .9:
                    obeys.append({"option": o["id"], "requirement": "must-be-blocked", "object": 1})
                if o["attacker"] == 2:
                    obeys.append({"option": o["id"], "requirement": "lure", "object": o["object"], "source": 2})
            legal = self.legal(options, obeys, limits)
            reached = set()

            def explore(picked):
                plan = Plan(options, obeys, limits)
                left = list(options)
                for id in picked:
                    plan.add(options[id])
                    left = [o for o in left if o["object"] != options[id]["object"]]
                if plan.may_stop():
                    reached.add(frozenset(picked))
                offered = plan.allowed(left)
                self.assertTrue(offered or plan.may_stop(), "a player was left with nothing legal")
                for o in offered:
                    if o["object"] > max([options[id]["object"] for id in picked], default=0):  # each set once
                        explore([*picked, o["id"]])
            explore([])
            self.assertEqual(reached, legal)


class GoadTest(LimitCase):
    def test_701_15_attacks_someone_other_than_the_goader(self):
        self.new_game(players=4)
        bear = self.creature(0, 2, 2)
        self.goad(bear, by=1)
        asked = fight(self.game, attack(bear, 3))
        self.assertEqual(self.options(asked, "attack"), [f"plain 2/2 {attack(bear, n)}" for n in (2, 3)])

    def test_attacks_the_goader_if_there_is_nobody_else(self):
        bear = self.creature(0, 2, 2)
        self.goad(bear, by=1)
        self.assertEqual(len(self.options(fight(self.game, attack(bear)), "attack")), 1)

    def test_goaded_by_every_opponent_it_may_attack_any_of_them(self):
        self.new_game(players=3)
        bear = self.creature(0, 2, 2)
        self.goad(bear, by=1), self.goad(bear, by=2)
        self.assertEqual(len(self.options(fight(self.game, attack(bear, 1)), "attack")), 2)

    def test_goad_lasts_until_the_goaders_next_turn(self):
        self.new_game(players=3)
        bear = self.creature(0, 2, 2)
        self.goad(bear, by=1)
        self.game.expire("turn")
        self.game.expire("next-turn", 2)
        self.assertTrue(self.game.board.facts("note"))
        self.game.expire("next-turn", 1)
        self.assertFalse(self.game.board.facts("note"))


if __name__ == "__main__":
    unittest.main()
