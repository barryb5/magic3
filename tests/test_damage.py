"""Damage prevention, planeswalkers and battles, and the deck's cards that use them."""
import unittest

from tests.test_card_rules import CardTest
from tests.test_combat import CombatCase, attack, block, fight
from tests.test_engine import card, names, new_game, run

WALKER_RULES = """
(deffacts test-walker
   (loyalty-ability (card test-walker) (does test-plus) (loyalty 1))
   (loyalty-ability (card test-walker) (does test-minus) (loyalty -3)))
(defrule test-plus (resolving (ability test-plus) (controller ?c)) => (assert (todo (action draw) (player ?c) (count 1))))
(defrule test-minus (resolving (ability test-minus) (controller ?c)) => (assert (todo (action gain-life) (player ?c) (amount 5))))
(defrule test-shield
   (resolving (ability test-shield) (controller ?c) (nth ?n))
   =>
   (assert (prevention (to-player ?c) (amount ?n) (duration turn))))
(defrule test-goad (resolving (ability test-goad) (controller ?c) (about ?p)) => (goad ?p ?c))"""


def walker(loyalty=4):
    data = card("Test Walker", "Planeswalker", "{1}", supertypes=["Legendary"], subtypes=["Test"])
    data["faces"][0]["loyalty"] = {"raw": str(loyalty), "value": loyalty}
    return data


def siege(defense=3):
    data = card("Test Siege", "Battle", "{2}", subtypes=["Siege"], layout="transform")
    data["faces"][0]["manaCost"]["manaValue"] = 2
    data["faces"][0]["defense"] = {"raw": str(defense), "value": defense}
    data["faces"] += card("Test Victor", "Creature", pt=(4, 4))["faces"]
    return data


class PermanentCase(CombatCase):
    def new_game(self, players=2):
        self.game = new_game(rules=WALKER_RULES, players=players)
        self.game.state.step = "main-1"

    def setUp(self):
        self.new_game()

    def enter(self, player, data, *choices):
        """Moves it onto the battlefield, then does state-based actions."""
        obj = self.game.state.add_card(player, "x", data, "hand")
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
        new = self.game.state.objects[self.game.state.became[obj.id]]
        run(self.game.settle(), *choices)
        return new

    def do(self, *lines):
        run(self.game.carry_out(list(lines)))
        run(self.game.settle())

    def activations(self):
        return [a["ability"] for a in self.game.available_actions(0) if a["action"] == "activate"]


class PlaneswalkerTest(PermanentCase):
    def test_306_5b_enters_with_loyalty_and_606_3_one_ability_a_turn(self):
        jace = self.enter(0, walker())
        self.assertEqual(jace.counters["loyalty"], 4)
        self.assertEqual(self.activations(), ["test-plus", "test-minus"])
        run(self.game.priority(), "[+1]")
        self.assertEqual((jace.counters["loyalty"], len(self.game.state.zone("hand", 0))), (5, 1))
        self.assertEqual(self.activations(), [])
        self.game.state.turn += 1
        self.assertEqual(self.activations(), ["test-plus", "test-minus"])

    def test_606_a_loyalty_ability_is_a_sorcery_and_needs_enough_loyalty(self):
        self.enter(0, walker(2))
        self.assertEqual(self.activations(), ["test-plus"])
        self.game.state.step = "upkeep"
        self.assertEqual(self.activations(), [])

    def test_704_5i_no_loyalty_means_the_graveyard_but_the_ability_still_resolves(self):
        jace = self.enter(0, walker(3))
        run(self.game.priority(), "[-3]")
        self.assertEqual((self.alive(jace), self.life()[0]), ([False], 45))

    def test_704_5i_a_planeswalker_is_noticed_as_soon_as_there_is_one(self):
        """What is in play is kept between checks. Nothing naps in between, which would hide a stale answer."""
        self.game.nap()
        run(self.game.settle())
        jace = self.game.state.add_card(0, "walker", walker(), "battlefield")
        run(self.game.settle())
        self.assertEqual(self.alive(jace), [False])
        bear = self.creature(0, 2, 2)
        self.game.nap()
        run(self.game.settle())
        self.game.board.post("effect", source=None, timestamp=self.game.state.next_timestamp(), duration="turn", affects=[bear.id],
                             operations={"4": {"add-types": ["Planeswalker"]}})
        self.game.nap()
        run(self.game.settle())
        self.assertEqual(self.alive(bear), [False])

    def test_120_3c_damage_removes_loyalty(self):
        jace = self.enter(0, walker())
        self.do({"action": "damage", "source": jace.id, "object": jace.id, "amount": 3})
        self.assertEqual(jace.counters["loyalty"], 1)
        self.do({"action": "damage", "source": jace.id, "object": jace.id, "amount": 3})
        self.assertEqual(self.alive(jace), [False])

    def test_508_1b_a_planeswalker_can_be_attacked_and_its_controller_blocks(self):
        jace, bear, bird = self.enter(1, walker()), self.creature(0, 2, 2), self.creature(0, 1, 1)
        guard = self.creature(1, 0, 3)
        asked = fight(self.game, f"#{bear.id} attacks Test Walker", f"#{bird.id} attacks Test Walker", block(guard, bird))
        self.assertEqual((jace.counters["loyalty"], self.life()), (2, [40, 40]))
        self.assertEqual(len(next(d for d in asked if d.kind == "attack").options), 5)

    def test_506_4c_an_attacker_whose_planeswalker_has_gone_deals_no_damage(self):
        jace, bear = self.enter(1, walker()), self.creature(0, 2, 2)
        self.game.state.steps = ["declare-attackers", "declare-blockers", "combat-damage"]
        steps = self.game._play_steps()
        decision = next(steps)
        decision = steps.send(next(o.id for o in decision.options if "Test Walker" in o.label))
        run(self.game.carry_out([{"action": "destroy", "object": jace.id}]))
        self.assertEqual(self.game.picture_of(bear)["attacking"], 1)
        with self.assertRaises(StopIteration):
            while True:
                decision = steps.send(0)
        self.assertEqual(self.life(), [40, 40])

    def test_trample_over_a_blocker_hits_the_planeswalker(self):
        jace, rhino = self.enter(1, walker(9)), self.creature(0, 5, 5, "Trample")
        fight(self.game, f"#{rhino.id} attacks Test Walker", block(self.creature(1, 0, 3), rhino), "3 to")
        self.assertEqual((jace.counters["loyalty"], self.life()), (7, [40, 40]))

    def test_goaded_creatures_attack_a_player_not_a_planeswalker(self):
        self.new_game(players=3)
        self.enter(2, walker())
        bear = self.creature(0, 2, 2)
        run(self.game.follow_rules({"ability": "test-goad", "controller": 1, "about": bear.id}))
        asked = fight(self.game, attack(bear, 2))
        self.assertEqual(len(next(d for d in asked if d.kind == "attack").options), 1)


class BattleTest(PermanentCase):
    def test_310_enters_with_defense_and_an_opponent_as_protector(self):
        self.new_game(players=3)
        battle = self.enter(0, siege(), "Player 2")
        self.assertEqual((battle.counters["defense"], battle.protector), (3, 2))

    def test_310_8_its_controller_can_attack_it_and_the_protector_blocks(self):
        battle = self.enter(0, siege(5))
        bear, bird, guard = self.creature(0, 2, 2), self.creature(0, 1, 1), self.creature(1, 0, 3)
        fight(self.game, f"#{bear.id} attacks Test Siege", f"#{bird.id} attacks Test Siege", block(guard, bird))
        self.assertEqual((battle.counters["defense"], self.life()), (3, [40, 40]))

    def test_its_protector_cannot_attack_it(self):
        self.enter(0, siege())
        self.creature(1, 2, 2)
        self.game.state.active = 1
        asked = fight(self.game)
        self.assertEqual(len(next(d for d in asked if d.kind == "attack").options), 2)

    def test_310_11b_a_defeated_siege_is_exiled_and_cast_transformed_for_free(self):
        battle = self.enter(0, siege())
        run(self.game.carry_out([{"action": "damage", "source": battle.id, "object": battle.id, "amount": 5}]))
        run(self.game.priority(), "Pass", "Pass", "Cast Test Victor")
        victor = self.game.state.permanents()[-1]
        self.assertEqual((victor.printed["name"], victor.mana_value), ("Test Victor", 2))

    def test_a_defeated_siege_may_be_left_in_exile(self):
        battle = self.enter(0, siege())
        run(self.game.carry_out([{"action": "damage", "source": battle.id, "object": battle.id, "amount": 3}]))
        run(self.game.priority(), "Pass", "Pass", "Don't cast")
        self.assertEqual(len(self.game.state.zone("exile")), 1)

    def test_704_5w_a_new_protector_is_chosen_when_the_old_one_loses(self):
        self.new_game(players=3)
        battle = self.enter(0, siege(), "Player 2")
        run(self.game.carry_out([{"action": "lose-game", "player": 2, "reason": "test"}]))
        run(self.game.settle())
        self.assertEqual(battle.protector, 1)


class PreventionTest(PermanentCase):
    def test_615_7_prevent_the_next_three_damage(self):
        bear = self.creature(1, 2, 2)
        run(self.game.follow_rules({"ability": "test-shield", "controller": 0, "nth": 3}))
        hit = {"action": "damage", "source": bear.id, "player": 0, "amount": 2}
        self.do(hit)
        self.assertEqual(self.life()[0], 40)
        self.do(hit)
        self.assertEqual(self.life()[0], 39)
        self.do(hit)
        self.assertEqual(self.life()[0], 37)

    def test_prevented_combat_damage_does_nothing_else(self):
        boss = self.creature(0, 5, 5, "Lifelink", commander=True)
        run(self.game.follow_rules({"ability": "test-shield", "controller": 1, "nth": 9}))
        fight(self.game, attack(boss))
        self.assertEqual((self.life(), sum(self.game.state.players[1].commander_damage.values())), ([40, 40], 0))


class PreventionCardTest(CardTest):
    def towers(self, count, player=0):
        return self.lands("command-tower", count, player)

    def play_out(self, *choices):
        return run(self.game.priority(), *choices)[0]

    def life(self):
        return [p.life for p in self.game.state.players]

    def hit(self, source, amount, **target):
        self.do({"action": "damage", "source": source.id, "amount": amount, **target})

    def casts(self, player=0):
        return [a.get("paid") for a in self.game.available_actions(player) if a["action"] == "cast"
                and a["card"] != "ms-bumbleflower"]

    def test_riot_control(self):
        self.towers(3), self.put("riot-control", 0, "hand"), self.put("gyre-sage")
        theirs = [self.put("gyre-sage", 1), self.put("noble-hierarch", 1)]
        self.play_out("Cast Riot Control")
        self.hit(theirs[0], 3, player=0), self.hit(theirs[0], 3, player=1)
        self.assertEqual(self.life(), [42, 37])
        self.do({"action": "end-turn"})
        self.hit(theirs[0], 3, player=0)
        self.assertEqual(self.life(), [39, 37])

    def test_constant_mists_stops_combat_damage_only_and_can_be_bought_back(self):
        lands = self.towers(3)
        self.put("constant-mists", 0, "hand")
        self.assertEqual(self.casts(), [None, "buyback"])
        self.play_out("(buyback)", f"#{lands[0].id}")
        self.assertEqual(names(self.game, "hand", 0), ["constant-mists"])
        self.assertEqual(names(self.game, "battlefield").count("command-tower"), 2)
        sage = self.put("gyre-sage")
        self.hit(sage, 3, player=1, combat=True), self.hit(sage, 1, player=1)
        self.assertEqual(self.life(), [40, 39])

    def test_obscuring_haze_is_free_with_a_commander_and_stops_opposing_creatures(self):
        self.put("obscuring-haze", 0, "hand")
        self.assertEqual(self.casts(), [])
        self.put("gyre-sage").card.commander = True
        self.assertEqual(self.casts(), ["free"])
        self.play_out("Cast Obscuring Haze")
        mine, theirs, idol = self.put("gyre-sage"), self.put("gyre-sage", 1), self.put("sphere-grid", 1)
        self.hit(mine, 1, player=1), self.hit(theirs, 1, player=0), self.hit(idol, 1, player=0)
        self.assertEqual(self.life(), [39, 39])

    def test_gossamer_chains_targets_only_an_unblocked_creature(self):
        chains = self.put("gossamer-chains", 1)
        a, b = self.put("sab-sunen-luxa-embodied"), self.put("gyre-sage")
        guard = self.put("evolution-witness", 1)
        asked = fight(self.game, attack(a), attack(b), block(guard, b), "Activate Gossamer Chains", f"#{a.id}")
        self.assertEqual(len(next(d for d in asked if d.kind == "target").options), 1)
        self.assertEqual((self.life(), names(self.game, "hand", 1)), ([40, 40], ["gossamer-chains"]))
        self.assertNotIn(chains.id, self.game.state.objects)

    def test_comeuppance(self):
        self.towers(4), self.put("comeuppance", 0, "hand")
        jace = self.put("tamiyo-field-researcher")
        jace.counters["loyalty"] = 4
        god, grid, mine = self.put("sab-sunen-luxa-embodied", 1), self.put("sphere-grid", 1), self.put("gyre-sage")
        self.play_out("Cast Comeuppance")
        self.hit(god, 5, player=0), self.hit(grid, 3, object=jace.id), self.hit(mine, 1, player=0)
        self.assertEqual((self.life(), god.damage, jace.counters["loyalty"]), ([39, 37], 5, 4))

    def test_two_comeuppances_do_not_go_on_forever(self):
        for player in (0, 1):
            self.towers(4, player), self.put("comeuppance", player, "hand")
        self.play_out("Cast Comeuppance", "Pass", "Pass", "Pass", "Cast Comeuppance")
        self.hit(self.put("sphere-grid", 1), 3, player=0)
        self.assertEqual(self.life(), [40, 40])

    def test_flare_of_fortitude(self):
        self.put("flare-of-fortitude", 0, "hand")
        self.assertEqual(self.casts(), [])
        self.put("gyre-sage")
        self.assertEqual(self.casts(), [])  # it is green
        spirit = self.put("selfless-spirit")
        self.assertEqual(self.casts(), ["sacrifice"])
        sage = self.put("noble-hierarch")
        self.play_out("Cast Flare", f"#{spirit.id}")
        self.assertEqual(names(self.game, "graveyard", 0), ["selfless-spirit", "flare-of-fortitude"])
        self.hit(sage, 3, player=0)
        self.do({"action": "gain-life", "player": 0, "amount": 5})
        self.assertEqual(self.life(), [40, 40])
        self.assertLessEqual({"hexproof", "indestructible"}, set(self.seen(sage)["keywords"]))

    def test_119_8_life_that_cannot_change_cannot_be_paid(self):
        self.towers(4), self.put("flare-of-fortitude", 0, "hand")
        self.play_out("Cast Flare")
        self.assertFalse(self.game.can_pay_life(0, 2))
        self.assertTrue(self.game.can_pay_life(1, 2))
        fountain = self.put("hallowed-fountain", 0, "hand")
        self.do({"action": "move", "object": fountain.id, "to": "battlefield"})
        self.assertTrue(self.game.state.permanents()[-1].tapped)

    def test_dawns_truce(self):
        for gift in (False, True):
            self.new_game()
            self.towers(2), self.put("dawns-truce", 0, "hand")
            self.towers(3, 1), self.put("heliods-intervention", 1, "hand")
            sage = self.put("gyre-sage")
            self.play_out(*(["(gift)"] if gift else ["Cast Dawn's Truce"]))
            self.assertEqual("indestructible" in self.seen(sage)["keywords"], gift)
            self.assertIn("hexproof", self.seen(sage)["keywords"])
            self.assertEqual(len(self.game.state.zone("hand", 1)), 1 + gift)
            hits = run(self.game.cast(next(a for a in self.game.available_actions(1) if a["card"] == "heliods-intervention")),
                       "twice X", "X = 0", "Player 1")[0]
            self.assertNotIn("Player 0", [o.label for d in hits for o in d.options])

    def test_ultimate_magic_holy_foretold(self):
        self.towers(5), self.put("ultimate-magic-holy", 0, "hand")
        sage, theirs = self.put("gyre-sage"), self.put("gyre-sage", 1)
        self.play_out("Foretell Ultimate Magic")
        self.assertEqual((names(self.game, "exile"), self.game.state.zone("stack")), (["ultimate-magic-holy"], []))
        self.assertEqual(self.casts(), [])  # not on the turn it was foretold
        self.game.state.turn += 1
        self.assertEqual(self.casts(), ["foretold"])
        self.play_out("Cast Ultimate Magic")
        self.hit(theirs, 3, player=0)
        self.assertEqual((self.life(), "indestructible" in self.seen(sage)["keywords"]), ([40, 40], True))

    def test_ultimate_magic_holy_from_hand_prevents_nothing(self):
        self.towers(3), self.put("ultimate-magic-holy", 0, "hand")
        self.play_out("Cast Ultimate Magic")
        self.hit(self.put("gyre-sage", 1), 3, player=0)
        self.assertEqual(self.life(), [37, 40])

    def test_foretelling_is_only_for_your_own_turn(self):
        self.towers(2), self.put("ultimate-magic-holy", 0, "hand")
        self.game.state.active = 1
        self.assertNotIn("foretell", [a["action"] for a in self.game.available_actions(0)])


class TamiyoTest(CardTest):
    def setUp(self):
        super().setUp()
        self.tamiyo = self.play("tamiyo-field-researcher")

    def test_plus_one_draws_for_combat_damage_until_your_next_turn(self):
        a, b = self.put("evolution-witness"), self.put("selfless-spirit")
        run(self.game.priority(), "[+1]", f"#{a.id}", f"#{b.id}")
        self.assertEqual(self.tamiyo.counters["loyalty"], 5)
        fight(self.game, attack(a), attack(b), "tamiyo-draw")
        self.assertEqual(len(self.game.state.zone("hand", 0)), 2)
        self.game.expire("next-turn", 0)
        a.tapped = False
        fight(self.game, attack(a))
        self.assertEqual(len(self.game.state.zone("hand", 0)), 2)

    def test_a_creature_that_damages_two_blockers_at_once_draws_one_card(self):
        god = self.put("sab-sunen-luxa-embodied")
        one, two = self.put("evolution-witness", 1), self.put("evolution-witness", 1)
        run(self.game.priority(), "[+1]", f"#{god.id}", "No more")
        fight(self.game, attack(god), block(one, god), block(two, god), "3 to", "3 to")
        self.assertEqual(len(self.game.state.zone("hand", 0)), 1)

    def test_minus_two_keeps_permanents_tapped_through_one_untap_step(self):
        sage = self.put("gyre-sage", 1)
        run(self.game.priority(), "[-2]", f"#{sage.id}", "No more")
        self.assertTrue(sage.tapped)
        for still_tapped in (True, False):
            self.game.state.active, self.game.state.steps = 1, ["untap", "upkeep"]
            run(self.game._play_steps())
            self.assertEqual(sage.tapped, still_tapped)

    def test_minus_seven_gives_free_spells_from_hand(self):
        self.tamiyo.counters["loyalty"] = 7
        run(self.game.priority(), "[-7]")
        self.assertEqual(len(self.game.state.zone("hand", 0)), 3)
        self.put("supreme-verdict", 0, "hand")
        found = [a for a in self.game.available_actions(0) if a["action"] == "cast" and a["card"] == "supreme-verdict"]
        self.assertEqual([a.get("free") for a in found], [True])
        self.assertNotIn("supreme-verdict", [a["card"] for a in self.game.available_actions(1)])


if __name__ == "__main__":
    unittest.main()
