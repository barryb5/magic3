"""Targets, modes, costs, countering and copying, using the real cards. Most tests name the rule they cover."""
import json
import unittest

from magic3.engine.announce import candidates
from magic3.engine.game import Game
from magic3.engine.rules import ClipsRules
from tests.test_card_rules import DECK, CardTest
from tests.test_engine import names, run


class SpellCase(CardTest):
    def hand(self, key, player=0):
        return self.put(key, player, "hand")

    def towers(self, count, player=0):
        return self.lands("command-tower", count, player)

    def play_out(self, *choices):
        """Runs one round of priority. Every choice after the ones given is Pass."""
        return run(self.game.priority(), *choices)[0]

    def castable(self, player=0):
        return {a["card"] for a in self.game.available_actions(player) if a["action"] == "cast"}

    def life(self, player):
        return self.game.state.players[player].life

    def on_stack(self, key, player=1, **choices):
        spell = self.put(key, player, "stack")
        spell.choices = choices
        return spell


class TargetTest(SpellCase):
    def test_swords_exiles_and_its_controller_gains_life(self):
        self.towers(1), self.hand("swords-to-plowshares")
        god = self.put("sab-sunen-luxa-embodied", 1)
        asked = self.play_out("Cast Swords", f"#{god.id}")
        self.assertIn("target", [d.kind for d in asked])
        self.assertEqual(names(self.game, "exile"), ["sab-sunen-luxa-embodied"])
        self.assertEqual((self.life(0), self.life(1)), (40, 46))

    def test_601_2c_a_spell_without_a_legal_target_cannot_be_cast(self):
        self.towers(1), self.hand("swords-to-plowshares")
        self.assertEqual(self.castable(), set())
        self.put("gyre-sage", 1)
        self.assertEqual(self.castable(), {"swords-to-plowshares"})

    def test_608_2b_a_spell_whose_only_target_has_gone_does_nothing(self):
        self.towers(1), self.towers(1, 1)
        self.hand("swords-to-plowshares"), self.hand("swords-to-plowshares", 1)
        sage = self.put("gyre-sage", 1)
        self.play_out("Cast Swords", f"#{sage.id}", "Pass", "Cast Swords", f"#{sage.id}")
        self.assertEqual(self.life(1), 41)
        self.assertIn("fizzle", [e["action"] for e in self.game.log])
        self.assertEqual(names(self.game, "graveyard", 0), ["swords-to-plowshares"])

    def test_608_2b_only_the_targets_still_legal_are_affected(self):
        self.towers(4), self.hand("heliods-intervention")
        first, second = self.put("sphere-grid", 1), self.put("sphere-grid", 1)
        cast = next(a for a in self.game.available_actions(0) if a["action"] == "cast")
        run(self.game._take_action(cast), "Destroy X", "X = 2", f"#{first.id}", f"#{second.id}")
        self.do({"action": "move", "object": first.id, "to": "hand"})
        run(self.game.resolve_top())
        self.assertEqual(names(self.game, "hand", 1), ["sphere-grid"])
        self.assertEqual(names(self.game, "graveyard", 1), ["sphere-grid"])

    def test_hexproof_stops_opponents_only(self):
        rules = """(defrule grid-hexproof (permanent (id ?p) (card gyre-sage) (timestamp ?t)) =>
            (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p)
                            (operations layer 6 add-keywords hexproof))))"""
        for owner, expected in ((0, {"swords-to-plowshares"}), (1, set())):
            self.game = Game([DECK] * 2, rules=ClipsRules([DECK], extra=rules))
            self.game.state.step = "main-1"
            self.towers(1), self.hand("swords-to-plowshares"), self.put("gyre-sage", owner)
            self.assertEqual(self.castable(), expected)

    def test_a_rule_that_answers_with_more_than_picks_changes_the_picture(self):
        """Asking for targets skips drawing the picture again, but not when a rule added an effect."""
        rules = """(defrule shy-sage (picking (targeted TRUE)) (permanent (id ?p) (card gyre-sage) (timestamp ?t)) =>
            (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p)
                            (operations layer 6 add-keywords shroud))))"""
        self.game = Game([DECK] * 2, rules=ClipsRules([DECK], extra=rules))
        self.game.state.step = "main-1"
        self.towers(1), self.hand("swords-to-plowshares"), self.put("gyre-sage", 1)
        self.assertEqual(self.castable(), set())

    def test_picks_outside_an_offer_see_what_has_just_changed(self):
        swords = self.hand("swords-to-plowshares")
        request = {"ability": "spell", "card": swords.key, "controller": 0, "source": swords.id, "targeted": True}
        self.assertEqual(candidates(self.game, [request]), [{}])
        sage = self.put("gyre-sage", 1)
        self.assertEqual(candidates(self.game, [request]), [{1: [{"object": sage.id}]}])
        self.game.state.move(sage, "exile")
        self.assertEqual(candidates(self.game, [request]), [{}])

    def test_sejiri_shelter_protects_from_the_chosen_colour(self):
        self.towers(2), self.towers(2, 1)
        sage = self.put("gyre-sage")
        self.hand("sejiri-shelter-sejiri-glacier"), self.hand("swords-to-plowshares", 1)
        self.play_out("Cast Sejiri Shelter", f"#{sage.id}", "Pass", "Pass", "White")
        self.assertIn("protection-from-W", self.seen(sage)["keywords"])
        self.assertEqual(self.castable(1), set())
        self.do({"action": "damage", "object": sage.id, "source": self.on_stack("thraben-charm").id, "amount": 9})
        self.assertEqual(sage.damage, 0)

    def test_graveyard_targets(self):
        self.towers(3), self.hand("bala-ged-recovery-bala-ged-sanctuary")
        self.put("gyre-sage", 1, "graveyard")
        self.assertEqual(self.castable(), set())
        mine = self.put("supreme-verdict", 0, "graveyard")
        self.play_out("Cast Bala Ged Recovery", f"#{mine.id}")
        self.assertEqual(names(self.game, "hand", 0), ["supreme-verdict"])

    def test_noxious_revival_can_cost_life_or_mana(self):
        self.put("gyre-sage", 1, "graveyard"), self.hand("noxious-revival")
        self.play_out("Cast Noxious", "Gyre Sage")
        self.assertEqual(self.life(0), 38)
        self.assertEqual(self.game.state.objects[self.game.state.library(1)[-1]].key, "gyre-sage")
        self.new_game()
        self.towers(1), self.put("gyre-sage", 1, "graveyard"), self.hand("noxious-revival")
        self.play_out("Cast Noxious", "{G}", "Gyre Sage")
        self.assertEqual(self.life(0), 40)

    def test_dismantling_wave_takes_one_target_from_each_opponent(self):
        self.new_game(3)
        self.towers(3), self.hand("dismantling-wave")
        grids = [self.put("sphere-grid", p) for p in (0, 1, 1, 2)]
        asked = self.play_out("Cast Dismantling Wave", f"#{grids[2].id}", f"#{grids[3].id}")
        self.assertEqual([len(d.options) for d in asked if d.kind == "target"], [3, 2])
        self.assertEqual([names(self.game, "battlefield").count("sphere-grid")], [2])

    def test_cycling_draws_and_triggers(self):
        self.towers(8), self.hand("dismantling-wave"), self.put("sphere-grid", 1)
        self.play_out("Activate Dismantling Wave")
        self.assertEqual(names(self.game, "graveyard", 0), ["dismantling-wave"])
        self.assertEqual(len(self.game.state.zone("hand", 0)), 1)
        self.assertEqual(names(self.game, "graveyard", 1), ["sphere-grid"])

    def test_storm_the_seedcore_divides_counters_as_it_is_cast(self):
        self.towers(4), self.hand("storm-the-seedcore")
        a, b = self.put("gyre-sage"), self.put("selfless-spirit")
        self.play_out("Cast Storm", f"#{a.id}", f"#{b.id}", "3 + 1")
        self.assertEqual((a.counters["+1/+1"], b.counters["+1/+1"]), (3, 1))
        self.assertIn("trample", self.seen(a)["keywords"])

    def test_orims_chant_stops_casting_for_the_turn(self):
        self.towers(2), self.hand("orims-chant")
        self.towers(1, 1), self.hand("swords-to-plowshares", 1), self.put("gyre-sage")
        self.assertEqual(self.castable(1), {"swords-to-plowshares"})
        self.play_out("Cast Orim's Chant (kicker)", "Player 1")
        self.assertEqual(self.castable(1), set())
        self.assertIn("cant-attack", [n["name"] for n in self.game.board.facts("note")])
        self.do({"action": "end-turn"})
        self.assertEqual(self.castable(1), {"swords-to-plowshares"})

    def test_together_forever(self):
        self.towers(3), self.hand("together-forever")
        a, b = self.put("gyre-sage"), self.put("selfless-spirit")
        self.play_out("Cast Together", "Pass", "Pass", f"#{a.id}", "No more", "Pass", "Pass",
                      "Activate Together", f"#{a.id}")
        self.assertEqual((a.counters["+1/+1"], b.counters["+1/+1"]), (1, 0))
        self.do({"action": "destroy", "object": a.id})
        self.play_out()
        self.assertEqual(names(self.game, "hand", 0), ["gyre-sage"])

    def test_evolution_witness_adapts_and_returns_a_permanent_card(self):
        self.towers(4), self.put("evolution-witness")
        self.put("supreme-verdict", 0, "graveyard"), self.put("gyre-sage", 0, "graveyard")
        self.play_out("Activate Evolution Witness", "Pass", "Pass", "Gyre Sage", "Pass", "Pass",
                      "Activate Evolution Witness")
        witness = next(o for o in self.game.state.permanents() if o.key == "evolution-witness")
        self.assertEqual(witness.counters["+1/+1"], 2)  # adapting again does nothing
        self.assertEqual(names(self.game, "hand", 0), ["gyre-sage"])

    def test_jadzia_makes_mana_and_works_from_the_hand(self):
        jadzia = self.put("jadzia-dax-living-legacy")
        jadzia.counters["+1/+1"] = 1
        self.game.happened("begin-step", step="main-1", player=0)
        self.game._react()
        run(self.game.settle()), run(self.game.resolve_top())
        self.assertEqual(self.game.state.players[0].pool, ["G", "G"])
        self.new_game()
        self.towers(3), self.hand("jadzia-dax-living-legacy")
        sage = self.put("gyre-sage")
        self.play_out("Activate Jadzia", f"#{sage.id}")
        self.assertEqual(sage.counters["+1/+1"], 2)
        self.assertEqual(names(self.game, "graveyard", 0), ["jadzia-dax-living-legacy"])


class CommanderCardTest(SpellCase):
    def test_ms_bumbleflower(self):
        self.new_game(3)
        flower = self.put("ms-bumbleflower")
        self.towers(2)
        for _ in range(2):
            self.hand("swords-to-plowshares")
        prey = [self.put("gyre-sage", 1), self.put("gyre-sage", 1)]
        self.play_out("Cast Swords", f"#{prey[0].id}", "Player 2", f"#{flower.id}", *["Pass"] * 6,
                      "Cast Swords", f"#{prey[1].id}", "Player 1", f"#{flower.id}")
        self.assertEqual(flower.counters["+1/+1"], 2)
        self.assertIn("flying", self.seen(flower)["keywords"])
        self.assertEqual([len(self.game.state.zone("hand", p)) for p in range(3)], [2, 1, 1])

    def spells_with_flower(self, count):
        """Player 0 with Ms. Bumbleflower and this many free-standing spells to cast at the opponent's creatures."""
        flower = self.put("ms-bumbleflower")
        self.towers(count)
        for _ in range(count):
            self.hand("swords-to-plowshares")
        return flower, [self.put("gyre-sage", 1) for _ in range(count)]

    def hands(self):
        return [len(self.game.state.zone("hand", p)) for p in range(2)]

    def test_ms_bumbleflower_does_not_see_herself_or_opponents_cast(self):
        self.towers(4), self.put("ms-bumbleflower", zone="command")
        self.play_out("Cast Ms. Bumbleflower")
        self.assertIn("ms-bumbleflower", names(self.game, "battlefield"))
        self.towers(1, 1), self.hand("swords-to-plowshares", 1)
        self.put("gyre-sage")
        self.play_out("Pass", "Cast Swords", "Gyre Sage")
        self.assertEqual([e for e in self.game.log if e["action"] == "trigger"], [])

    def test_ms_bumbleflower_draws_on_the_second_spell_only(self):
        flower, prey = self.spells_with_flower(3)
        for creature, hands in zip(prey, ([2, 1], [3, 2], [2, 3])):  # each spell leaves the hand; the second draws two
            self.play_out("Cast Swords", f"#{creature.id}", "Player 1", f"#{flower.id}")
            self.assertEqual(self.hands(), hands)
        self.assertEqual(flower.counters["+1/+1"], 3)

    def test_ms_bumbleflower_counts_afresh_each_turn(self):
        flower, prey = self.spells_with_flower(2)
        self.play_out("Cast Swords", f"#{prey[0].id}", "Player 1", f"#{flower.id}")
        self.game.state.resolved.clear()  # as _take_turn does
        self.play_out("Cast Swords", f"#{prey[1].id}", "Player 1", f"#{flower.id}")
        self.assertEqual(self.hands(), [0, 2])

    def test_ms_bumbleflower_does_the_rest_if_the_creature_has_gone(self):
        flower, prey = self.spells_with_flower(1)
        cast = next(a for a in self.game.available_actions(0) if a["action"] == "cast")
        run(self.game._take_action(cast), f"#{prey[0].id}")
        run(self.game._stack_triggers(), "Player 1", f"#{prey[0].id}")
        self.do({"action": "move", "object": prey[0].id, "to": "graveyard"})
        run(self.game.resolve_top())
        self.assertEqual(self.hands(), [0, 1])

    def test_603_3d_a_trigger_without_a_legal_target_leaves_the_stack(self):
        self.play("torrential-gearhulk")
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])


class ModeTest(SpellCase):
    def modes(self, name):
        steps = self.game.priority()
        cast = next(o for o in next(steps).options if f"Cast {name}" in o.label)
        decision = steps.send(cast.id)
        self.assertEqual(decision.kind, "modes")
        return decision.options

    def test_only_modes_with_targets_and_mana_are_offered(self):
        self.towers(2), self.hand("collective-resistance"), self.put("gyre-sage"), self.put("sphere-grid")
        self.assertEqual(len(self.modes("Collective")), 2)  # not both: escalate costs {G} more
        self.new_game()
        self.towers(3), self.hand("collective-resistance"), self.put("gyre-sage"), self.put("sphere-grid")
        self.assertEqual(len(self.modes("Collective")), 3)

    def test_austere_command_does_exactly_the_two_chosen(self):
        self.towers(6), self.hand("austere-command")
        for key in ("sphere-grid", "gyre-sage", "sab-sunen-luxa-embodied", "torrential-gearhulk"):
            self.put(key, 1)
        self.play_out("Cast Austere", "enchantments + Destroy all creatures with mana value 3 or less")
        self.assertEqual(sorted(names(self.game, "graveyard", 1)), ["gyre-sage", "sphere-grid"])

    def test_farewell_exiles_graveyards(self):
        self.towers(6), self.hand("farewell")
        self.put("gyre-sage", 1, "graveyard"), self.put("gyre-sage", 1)
        options = self.modes("Farewell")
        self.assertEqual(len(options), 15)
        self.new_game()
        self.towers(6), self.hand("farewell")
        self.put("gyre-sage", 1, "graveyard"), self.put("sphere-grid", 1)
        self.play_out("Cast Farewell", "Exile all enchantments + Exile all graveyards")
        self.assertEqual(sorted(names(self.game, "exile")), ["gyre-sage", "sphere-grid"])

    def test_akromas_will_allows_both_with_a_commander(self):
        self.towers(4), self.hand("akromas-will"), self.put("gyre-sage")
        self.assertEqual(len(self.modes("Akroma")), 2)
        self.new_game()
        self.towers(4), self.hand("akromas-will")
        sage = self.put("gyre-sage")
        sage.card.commander = True
        self.play_out("Cast Akroma", " + ")
        self.assertLessEqual({"flying", "lifelink", "protection-from-R"}, set(self.seen(sage)["keywords"]))

    def test_final_showdown_in_printed_order(self):
        self.towers(8), self.hand("final-showdown")
        sage, god = self.put("gyre-sage"), self.put("sab-sunen-luxa-embodied", 1)
        self.play_out("Cast Final Showdown", "lose all abilities until end of turn + Choose a creature you control. "
                      "It gains indestructible until end of turn + Destroy", "Pass", "Pass", f"#{sage.id}")
        self.assertIn(sage.id, self.game.state.objects)
        self.assertNotIn(god.id, self.game.state.objects)

    def test_losing_all_abilities_silences_a_cards_rules(self):
        self.towers(2), self.hand("final-showdown")
        sage = self.put("gyre-sage")
        sage.counters["+1/+1"] = 1
        self.assertIn("G", self.mana())
        before = len(self.mana())
        self.play_out("Cast Final Showdown", "lose all abilities")
        for land in self.game.state.permanents():
            land.tapped = False
        self.assertEqual(len(self.mana()), before - 1)

    def test_thraben_charm(self):
        self.towers(2), self.hand("thraben-charm")
        self.put("gyre-sage"), self.put("gyre-sage")
        god = self.put("sab-sunen-luxa-embodied", 1)
        self.play_out("Cast Thraben", "deals damage", f"#{god.id}")
        self.assertEqual(god.damage, 4)
        self.new_game(3)
        self.towers(2), self.hand("thraben-charm")
        for p in range(3):
            self.put("gyre-sage", p, "graveyard")
        self.play_out("Cast Thraben", "graveyards", "Player 1", "Player 2", "No more")
        self.assertEqual(names(self.game, "exile"), ["gyre-sage"] * 2)

    def test_heliods_intervention_x(self):
        self.towers(6), self.hand("heliods-intervention")
        asked = self.play_out("Cast Heliod", "gains twice", "X = 4", "Player 0")
        self.assertEqual(len(next(d for d in asked if d.kind == "x").options), 5)
        self.assertEqual(self.life(0), 48)


class CostTest(SpellCase):
    def test_cyclonic_rift_overload_hits_every_opponents_nonland_permanent(self):
        self.towers(7), self.hand("cyclonic-rift")
        mine, god = self.put("gyre-sage"), self.put("sab-sunen-luxa-embodied", 1)
        self.put("sphere-grid", 1), self.towers(1, 1)
        self.play_out("Cast Cyclonic Rift (overload)")
        self.assertEqual(sorted(names(self.game, "hand", 1)), ["sab-sunen-luxa-embodied", "sphere-grid"])
        self.assertIn(mine.id, self.game.state.objects)
        self.new_game()
        self.towers(2), self.hand("cyclonic-rift")
        self.put("gyre-sage"), self.towers(1, 1)
        self.assertEqual(self.castable(), set())

    def test_monk_class_discounts_only_the_second_spell(self):
        self.put("monk-class"), self.hand("wave-goodbye")
        self.towers(3)
        for spells, expected in ((0, False), (1, True), (2, False)):
            self.game.state.players[0].spells = spells
            self.assertEqual("wave-goodbye" in self.castable(), expected)

    def test_monk_class_levels(self):
        self.towers(5)
        monk, sage = self.put("monk-class"), self.put("gyre-sage", 1)
        self.play_out("Activate Monk Class", "Pass", "Pass", f"#{sage.id}", "Pass", "Pass", "Activate Monk Class")
        self.assertEqual(monk.level, 3)
        self.assertEqual(names(self.game, "hand", 1), ["gyre-sage"])
        self.game.state.library(0).append(self.put("swords-to-plowshares", 0, "exile").id)
        card = self.game.state.objects[self.game.state.library(0)[-1]]
        self.game.state.zone("exile").remove(card.id)
        card.zone = "library"
        self.game.state.step = "upkeep"
        self.game.happened("begin-step", step="upkeep", player=0)
        self.game._react()
        self.play_out()
        self.assertEqual(names(self.game, "exile"), ["swords-to-plowshares"])
        self.towers(1), self.put("gyre-sage")
        self.assertEqual(self.castable(), set())
        self.game.state.players[0].spells = 1
        self.assertEqual(self.castable(), {"swords-to-plowshares"})


class CounterTest(SpellCase):
    def test_swan_song_counters_and_gives_a_bird(self):
        self.towers(1), self.hand("swan-song")
        spell = self.on_stack("farewell")
        self.play_out("Cast Swan Song", f"#{spell.id}")
        self.assertEqual(names(self.game, "graveyard", 1), ["farewell"])
        bird = self.game.state.permanents()[-1]
        self.assertEqual((bird.controller, self.seen(bird)["power"], self.seen(bird)["keywords"]), (1, 2, ["flying"]))
        self.do({"action": "destroy", "object": bird.id})
        run(self.game.settle())
        self.assertEqual(names(self.game, "graveyard", 1), ["farewell"])  # 704.5d

    def test_supreme_verdict_can_be_targeted_but_not_countered(self):
        self.towers(1), self.hand("swan-song"), self.put("gyre-sage")
        spell = self.on_stack("supreme-verdict")
        self.play_out("Cast Swan Song", f"#{spell.id}")
        self.assertNotIn("gyre-sage", names(self.game, "battlefield"))
        self.assertIn("bird", [e.get("card") for e in self.game.log])

    def test_jwari_disruption_lets_the_caster_pay(self):
        for choice, left in (("Pay {1}", 0), ("Don't", 1)):
            self.new_game()
            self.towers(2), self.towers(1, 1), self.hand("jwari-disruption-jwari-ruins"), self.put("gyre-sage")
            spell = self.on_stack("wave-goodbye")
            self.play_out("Cast Jwari", f"#{spell.id}", "Pass", "Pass", choice)
            self.assertEqual(names(self.game, "battlefield").count("gyre-sage"), left)

    def test_cryptic_command(self):
        self.towers(4), self.hand("cryptic-command")
        spell, theirs = self.on_stack("wave-goodbye"), self.put("gyre-sage", 1)
        self.play_out("Cast Cryptic", "Counter target spell + Tap", f"#{spell.id}")
        self.assertTrue(theirs.tapped)
        self.assertEqual(names(self.game, "graveyard", 1), ["wave-goodbye"])

    def test_delay_suspends_the_spell(self):
        self.towers(2), self.hand("delay")
        spell = self.on_stack("gyre-sage")
        self.play_out("Cast Delay", f"#{spell.id}")
        self.assertEqual(names(self.game, "exile"), ["gyre-sage"])
        self.game.state.active, self.game.state.step = 1, "upkeep"
        for left in (2, 1, 0):
            self.game.happened("begin-step", step="upkeep", player=1)
            self.game._react()
            self.play_out(*["Pass"] * 4 * (left == 0), *["Cast Gyre Sage"] * (left == 0))
        self.assertIn("gyre-sage", names(self.game, "battlefield"))
        self.assertIn("haste", self.seen(self.game.state.permanents()[-1])["keywords"])

    def test_narsets_reversal_copies_with_new_targets_and_returns_the_original(self):
        self.towers(2), self.hand("narsets-reversal")
        mine, theirs = self.put("gyre-sage"), self.put("sab-sunen-luxa-embodied", 1)
        spell = self.on_stack("swords-to-plowshares", targets=[{"slot": 1, "mode": None, "object": mine.id}])
        self.play_out("Cast Narset", f"#{spell.id}", "Pass", "Pass", f"#{theirs.id}")
        self.assertEqual(names(self.game, "exile"), ["sab-sunen-luxa-embodied"])
        self.assertIn(mine.id, self.game.state.objects)
        self.assertEqual(names(self.game, "hand", 1), ["swords-to-plowshares"])
        self.assertEqual(names(self.game, "graveyard", 0), ["narsets-reversal"])  # 704.5e: the copy is gone

    def test_unagis_ward_is_paid_by_tapping_creatures(self):
        for helpers, exiled in ((4, True), (3, False)):
            self.new_game()
            fish = self.put("the-unagi-of-kyoshi-island", 1)
            self.towers(1), self.hand("swords-to-plowshares")
            for _ in range(helpers):
                self.put("gyre-sage").ready = False
            self.play_out("Cast Swords", f"#{fish.id}", *["Pass", "Pass", "Pay"] * exiled)
            self.assertEqual(fish.id not in self.game.state.objects, exiled)


class OtherZoneTest(SpellCase):
    def test_torrential_gearhulk_casts_from_the_graveyard_and_exiles(self):
        self.put("swords-to-plowshares", 0, "graveyard")
        sage = self.put("gyre-sage", 1)
        self.play("torrential-gearhulk")
        self.play_out("Swords", "Pass", "Pass", "Cast Swords", f"#{sage.id}")
        self.assertEqual(sorted(names(self.game, "exile")), ["gyre-sage", "swords-to-plowshares"])

    def test_mission_briefing(self):
        self.towers(3), self.hand("mission-briefing"), self.put("gyre-sage", 1)
        self.put("swords-to-plowshares", 0, "graveyard")
        self.play_out("Cast Mission", "Pass", "Pass", "Graveyard", "Keep", "Swords", "Cast Swords", "Gyre Sage")
        self.assertEqual(sorted(names(self.game, "exile")), ["gyre-sage", "swords-to-plowshares"])
        self.assertEqual(len(names(self.game, "graveyard", 0)), 2)

    def test_a_free_instant_or_sorcery_must_be_the_side_that_is_cast(self):
        deck = json.loads(json.dumps(DECK))
        faces = deck["cards"]["sejiri-shelter-sejiri-glacier"]["faces"]
        faces[1] = {**deck["cards"]["gyre-sage"]["faces"][0]}  # an instant with a creature on the back
        self.game = Game([deck] * 2)
        self.game.state.add_card(0, "x", deck["cards"]["sejiri-shelter-sejiri-glacier"], "hand")
        self.put("gyre-sage")
        asked, _ = self.do({"action": "cast", "player": 0, "types": ["Instant", "Sorcery"], "amount": 5},
                           choices=["Don't"])
        self.assertEqual([o.data.get("card") for o in asked[0].options], ["sejiri-shelter", None])

    def test_press_the_enemy_limits_the_free_spell_by_mana_value(self):
        self.towers(4), self.hand("press-the-enemy"), self.hand("swords-to-plowshares"), self.hand("farewell")
        sage, other = self.put("gyre-sage", 1), self.put("selfless-spirit", 1)
        asked = self.play_out("Cast Press", f"#{sage.id}", "Pass", "Pass", "Cast Swords", f"#{other.id}")
        self.assertEqual(len(next(d for d in asked if d.kind == "cast").options), 2)
        self.assertEqual(names(self.game, "exile"), ["selfless-spirit"])


if __name__ == "__main__":
    unittest.main()
