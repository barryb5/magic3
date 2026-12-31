"""Who can, can't and must attack or block. Test names give the rule they cover."""
import itertools
import random
import time
import unittest

from magic3.engine.combat import Plan
from magic3.engine.game import Game
from magic3.engine.rules import ClipsRules
from tests.test_combat import CombatCase, attack, block, fight
from tests.test_engine import card, new_game, run
from tests.test_parser import deck, parse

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

    def legal(self, options, obeys, limits, groups=(), many=None):
        """Every declaration that breaks no limit and meets the most requirements, worked out the long way."""
        by_creature = {}
        for o in options:
            by_creature.setdefault(o["object"], []).append(o["id"])
        attacker = {o["id"]: o["attacker"] for o in options}
        ways = [[pick for n in range((many or {}).get(creature, 1) + 1) for pick in itertools.combinations(ids, n)] for creature, ids in by_creature.items()]
        found = []
        for choice in itertools.product(*ways):
            used = {id for pick in choice for id in pick}
            if any(len({options[g["option"]]["object"] for g in groups if g["group"] == group["group"] and g["option"] in used}) > group["most"]
                   for group in groups):
                continue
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
        self.compare(random.Random(1), 400)

    def test_with_limits_on_a_group_and_creatures_that_block_several(self):
        self.compare(random.Random(2), 400, more=True)

    def test_a_crowd_that_can_block_any_number_is_planned_quickly(self):
        options = [{"id": 10 * b + a, "object": 100 + b, "attacker": a + 1} for b in range(12) for a in range(10)]
        obeys = [{"option": o["id"], "requirement": "blocks", "object": o["object"]} for o in options]
        groups = [{"option": o["id"], "group": "all", "most": 8} for o in options]
        for menace in (3, 9):
            start = time.perf_counter()
            Plan(options, obeys, [{"attacker": a + 1, "least": 2} for a in range(menace)], groups, {100 + b: 99 for b in range(12)}).allowed(options)
            self.assertLess(time.perf_counter() - start, 5)

    def compare(self, r, games, more=False):
        for _ in range(games):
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
            groups, many = [], {}
            if more:
                for name in "ab"[:r.randint(0, 2)]:
                    most = r.randint(0, 2)
                    groups += [{"option": o["id"], "group": name, "most": most} for o in options if name == "a" or o["attacker"] == 1]
                many = {b: r.choice([1, 2, 99]) for b in blockers}
            legal = self.legal(options, obeys, limits, groups, many)
            reached = set()

            def explore(picked):
                plan = Plan(options, obeys, limits, groups, many)
                left = list(options)
                for id in picked:
                    plan.add(options[id])
                    left = plan.still(left, options[id])
                if plan.may_stop():
                    reached.add(frozenset(picked))
                offered = plan.allowed(left)
                self.assertTrue(offered or plan.may_stop(), "a player was left with nothing legal")
                for o in offered:
                    if o["id"] > max(picked, default=-1):  # each set once
                        explore([*picked, o["id"]])
            explore([])
            self.assertEqual(reached, legal)


class GroupLimitTest(LimitCase):
    """Limits on how many creatures attack or block together."""

    def rule(self, text, player=1, players=2):
        """A game in which this player has an enchantment that says this."""
        data = card("Tester", "Enchantment", "{W}", text)
        self.assertEqual(parse(text, "Enchantment").problems, [])
        decks = [deck(tester=data)] * players
        self.game = Game(decks, rules=ClipsRules(decks, extra=GOAD))
        return self.game.state.add_card(player, "tester", data, "battlefield")

    def test_508_1c_no_more_than_two_can_attack_you(self):
        self.rule("No more than two creatures can attack you each combat.")
        bears = [self.creature(0, 2, 2) for _ in range(3)]
        asked = fight(self.game, attack(bears[0]), attack(bears[2]))
        self.assertEqual([len(self.options(asked, "attack", n)) for n in range(2)], [4, 3])
        self.assertEqual((sum(d.kind == "attack" for d in asked), self.life()), (2, [40, 36]))

    def test_others_may_still_be_attacked(self):
        self.rule("No more than one creature can attack you each combat.", players=3)
        bears = [self.creature(0, 2, 2) for _ in range(3)]
        fight(self.game, attack(bears[0], 1), attack(bears[1], 2), attack(bears[2], 2))
        self.assertEqual(self.life(), [40, 38, 36])

    def test_no_more_than_one_can_attack_or_block_at_all(self):
        self.rule("No more than one creature can attack each combat.\nNo more than one creature can block each combat.", player=0, players=3)
        bears, walls = [self.creature(0, 5, 5) for _ in range(2)], [self.creature(1, 0, 4) for _ in range(2)]
        asked = fight(self.game, attack(bears[1], 1), block(walls[0], bears[1]))
        self.assertEqual([sum(d.kind == kind for d in asked) for kind in ("attack", "block")], [1, 1])

    def test_the_blocks_of_every_player_count_together(self):
        self.rule("No more than one creature can block each combat.", players=3)
        bears, walls = [self.creature(0, 2, 2) for _ in range(2)], [self.creature(p, 0, 4) for p in (1, 2)]
        fight(self.game, attack(bears[0], 1), attack(bears[1], 2), block(walls[0], bears[0]))
        self.assertEqual(self.life(), [40, 40, 38])

    def test_508_1d_goaded_creatures_fill_the_places(self):
        self.rule("No more than one creature can attack each combat.")
        free, goaded = self.creature(0, 2, 2), self.creature(0, 3, 3)
        self.goad(goaded, by=1)
        asked = fight(self.game, attack(goaded))
        self.assertEqual(self.options(asked, "attack"), [f"plain 3/3 {attack(goaded)}"])

    def test_wordings(self):
        for text in ("No more than two creatures can attack you or planeswalkers you control each combat.", "No more than one creature can attack each combat.",
                     "~ can block an additional creature each combat.", "Each creature you control can block an additional creature each combat.",
                     "Creatures you control can block any number of creatures.", "~ can block any number of creatures each combat.",
                     "~ can block an additional two creatures each combat."):
            self.assertEqual(parse(text.replace("~", "Tester")).problems, [], text)
        for text in ("Target creature can block an additional creature this turn.", "Creatures you control can block any number of creatures this turn."):
            self.assertEqual(parse(text, "Instant").problems, [], text)
        self.assertNotEqual(parse("No more than two creatures can dance each combat.").problems, [])


class BlockSeveralTest(LimitCase):
    def test_509_1b_one_additional_creature(self):
        bears, wall = [self.creature(0, 2, 2) for _ in range(3)], self.creature(1, 0, 9, "Blocks more 1")
        asked = fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[2]))
        self.assertEqual([len(self.options(asked, "block", n)) for n in range(2)], [4, 3])
        self.assertEqual((sum(d.kind == "block" for d in asked), self.life()[1], wall.damage), (2, 38, 4))

    def test_two_such_effects_add_up(self):
        bears, wall = [self.creature(0, 2, 2) for _ in range(3)], self.creature(1, 0, 9, "Blocks more 1")
        self.game.board.post("effect", affects=[wall.id], operations={"6": {"add-keywords": ["blocks-more-1"]}}, timestamp=9, duration="always")
        fight(self.game, *map(attack, bears), *(block(wall, b) for b in bears))
        self.assertEqual(self.life()[1], 40)

    def test_any_number(self):
        bears, wall = [self.creature(0, 1, 1) for _ in range(5)], self.creature(1, 0, 9, "Blocks more 99")
        fight(self.game, *map(attack, bears), *(block(wall, b) for b in bears))
        self.assertEqual((self.life()[1], wall.damage), (40, 5))

    def test_510_1d_it_divides_its_damage(self):
        bears, wall = [self.creature(0, 1, 3) for _ in range(2)], self.creature(1, 5, 9, "Blocks more 1")
        asked = fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[1]), "3 to")
        self.assertEqual([d.player for d in asked if d.kind == "assign"], [1])
        self.assertEqual((self.alive(*bears), bears[1].damage), ([False, True], 2))

    def test_all_of_it_goes_to_the_one_that_is_left(self):
        bears, wall = [self.creature(0, 1, 5) for _ in range(2)], self.creature(1, 4, 9, "Blocks more 1")
        self.creature(0, 1, 1, "First strike")
        asked = fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[1]), "0 to")
        self.assertEqual([b.damage for b in bears], [0, 4])

    def test_it_deals_damage_once_with_first_strike(self):
        bears, wall = [self.creature(0, 1, 5) for _ in range(2)], self.creature(1, 4, 9, "First strike", "Blocks more 1")
        fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[1]), "2 to")
        self.assertEqual([b.damage for b in bears], [2, 2])

    def test_menace_still_needs_two_creatures(self):
        thug, bear, wall = self.creature(0, 2, 2, "Menace"), self.creature(0, 2, 2), self.creature(1, 0, 9, "Blocks more 1")
        asked = fight(self.game, attack(thug), attack(bear), block(wall, bear))
        self.assertEqual(self.options(asked, "block"), [f"blocks-more-1 0/9 {block(wall, bear)}".replace("blocks-more-1", "Blocks more 1"), "Done"])

    def test_the_number_of_creatures_it_blocks(self):
        data = card("Tester", "Creature", "{W}", "Tester can block any number of creatures.\n"
                    "Whenever Tester blocks, it gets +1/+1 until end of turn for each creature it's blocking.", pt=(3, 3))
        self.game = Game([deck(tester=data)] * 2)
        wall = self.game.state.add_card(1, "tester", data, "battlefield")
        bears = [self.creature(0, 1, 9) for _ in range(2)]
        fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[1]), "0 to")
        self.assertEqual((self.game.look(wall)["power"], bears[1].damage), (5, 5))

    def test_509_3a_blocking_two_triggers_once(self):
        data = card("Tester", "Creature", "{W}", "Tester can block an additional creature each combat.\nWhenever Tester blocks, you gain 1 life.", pt=(0, 9))
        self.game = Game([deck(tester=data)] * 2)
        wall = self.game.state.add_card(1, "tester", data, "battlefield")
        bears = [self.creature(0, 2, 2) for _ in range(2)]
        fight(self.game, *map(attack, bears), block(wall, bears[0]), block(wall, bears[1]))
        self.assertEqual(self.life()[1], 41)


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
