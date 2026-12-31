"""Tests for the CLIPS rules in magic3/rules, using the real cards."""
import json
import unittest

from magic3.engine.game import Game
from magic3.engine.rules import ClipsRules, card_file, coverage
from magic3.importer.deck import card_key
from tests.test_engine import REAL_DECK, names, run

DECK = json.loads(REAL_DECK.read_text(encoding="utf-8"))


class CardTest(unittest.TestCase):
    def setUp(self):
        self.new_game()

    def new_game(self, players=2):
        self.game = Game([DECK] * players)
        self.game.state.step = "main-1"

    def put(self, key, player=0, zone="battlefield", face=0):
        obj = self.game.state.add_card(player, key, DECK["cards"][key], zone)
        obj.face, obj.ready = face, True
        return obj

    def do(self, *lines, choices=()):
        return run(self.game.carry_out(list(lines)), *choices)

    def lands(self, key, count, player=0):
        return [self.put(key, player) for _ in range(count)]

    def play(self, key, face=0, *choices):
        """Puts a card onto the battlefield from the hand and returns it."""
        card = self.put(key, zone="hand")
        self.do({"action": "move", "object": card.id, "to": "battlefield", "face": face},
                choices=choices)
        return self.game.state.objects[self.game.state.became[card.id]]

    def cast(self, name, passes=4):
        run(self.game.priority(), f"Cast {name}", *["Pass"] * passes)

    def mana(self, player=0):
        return sorted("".join(m) for a in self.game.available_actions(player) if a["action"] == "mana"
                      for m in a["adds"])

    def seen(self, obj):
        self.game.nap()
        return self.game.look(obj)


class LandTest(CardTest):
    def test_colours_each_land_makes(self):
        for key, face, colours in (
                ("seaside-citadel", 0, "GUW"), ("command-tower", 0, "GUW"), ("adarkar-wastes", 0, "CUW"),
                ("sunpetal-grove", 0, "GW"), ("jwari-disruption-jwari-ruins", 1, "U"), ("prairie-stream", 0, "UW")):
            self.new_game()
            self.put(key, face=face)
            self.assertEqual(self.mana(), list(colours), key)

    def test_command_tower_uses_its_controllers_own_commander(self):
        self.game.state.players[1].identity = []
        self.put("command-tower", 1)
        self.assertEqual(self.mana(1), [])

    def test_pain_land_hurts_only_for_coloured_mana(self):
        self.put("adarkar-wastes")
        life = self.game.state.players[0]
        run(self.game.priority(), "{C}")
        self.assertEqual((life.life, life.pool), (40, ["C"]))
        self.new_game()
        self.put("adarkar-wastes")
        run(self.game.priority(), "{W}", "Add W")
        self.assertEqual(self.game.state.players[0].life, 39)

    def test_generic_costs_are_paid_without_pain(self):
        for key in ("adarkar-wastes", "island", "island"):
            self.put(key)
        self.put("faerie-mastermind", zone="hand")
        self.cast("Faerie Mastermind")
        self.assertEqual(self.game.state.players[0].life, 40)

    def test_always_enters_tapped(self):
        self.assertTrue(self.play("seaside-citadel").tapped)
        self.assertTrue(self.play("jwari-disruption-jwari-ruins", face=1).tapped)
        self.assertFalse(self.play("command-tower").tapped)

    def test_tapped_unless_you_control_a_land_type(self):
        self.lands("plains", 1, player=1)  # an opponent's doesn't count
        self.assertTrue(self.play("glacial-fortress").tapped)
        self.lands("island", 1)
        self.assertFalse(self.play("glacial-fortress").tapped)
        self.new_game()
        self.assertTrue(self.play("sunpetal-grove").tapped)

    def test_tapped_unless_two_other_lands(self):
        self.lands("command-tower", 1)
        self.assertTrue(self.play("dreamroot-cascade").tapped)
        self.assertFalse(self.play("dreamroot-cascade").tapped)

    def test_tapped_unless_two_basic_lands(self):
        self.lands("command-tower", 3)
        self.assertTrue(self.play("prairie-stream").tapped)
        self.lands("island", 2)
        self.assertFalse(self.play("prairie-stream").tapped)

    def test_tapped_unless_two_opponents(self):
        for players, tapped in ((2, True), (3, False)):
            self.new_game(players)
            self.assertEqual(self.play("bountiful-promenade").tapped, tapped)
            self.assertEqual(self.play("rejuvenating-springs").tapped, tapped)


    def test_a_land_may_enter_untapped_for_life(self):
        for key, face, cost in (("hallowed-fountain", 0, 2), ("razorgrass-ambush-razorgrass-field", 1, 3)):
            for choice, life, tapped in (("Pay", 40 - cost, False), ("Enter tapped", 40, True)):
                self.new_game()
                land = self.play(key, face, choice)
                self.assertEqual((self.game.state.players[0].life, land.tapped), (life, tapped))
        self.game.state.players[0].life = 2
        self.assertTrue(self.play("razorgrass-ambush-razorgrass-field", 1).tapped)  # 3 life can't be paid

    def test_a_land_may_enter_untapped_by_revealing_a_card(self):
        self.assertTrue(self.play("port-town").tapped)
        self.put("hallowed-fountain", zone="hand")  # a Plains Island
        self.assertFalse(self.play("port-town", 0, "Reveal Hallowed Fountain").tapped)
        self.assertTrue(self.play("fortified-village", 0, "Enter tapped").tapped)

    def test_filter_lands(self):
        self.lands("skycloud-expanse", 1), self.lands("overflowing-basin", 1)
        self.assertEqual(self.mana(), [])
        self.lands("plains", 1)
        run(self.game.priority(), "Tap Skycloud")
        self.assertEqual(self.game.state.players[0].pool, ["W", "U"])
        self.new_game()
        self.lands("flooded-grove", 1), self.lands("island", 1)
        run(self.game.priority(), "Tap Flooded Grove for {G}{G}", "Add GU")
        self.assertEqual(self.game.state.players[0].pool, ["G", "U"])

    def test_exotic_orchard_copies_opponents_colours_only(self):
        self.lands("exotic-orchard", 1), self.lands("reliquary-tower", 1, player=1)
        self.assertEqual(self.mana(), [])
        self.lands("plains", 1, player=1), self.lands("temple-of-mystery", 1, player=1)
        self.assertEqual(self.mana(), ["G", "U", "W"])

    def test_exotic_orchard_sees_through_an_opponents_orchard(self):
        self.lands("exotic-orchard", 1), self.lands("exotic-orchard", 1, player=1), self.lands("island", 1)
        self.assertEqual(self.mana(), ["U", "U"])

    def test_orchards_that_see_each_other_stop_offering_once_the_choice_is_over(self):
        self.lands("exotic-orchard", 1), self.lands("exotic-orchard", 1, player=1)
        self.mana()
        self.lands("plains", 1, player=1)
        self.assertEqual({a["player"] for a in self.game.available_actions(1)}, {1})

    def test_incubation_druid_makes_three_with_a_counter(self):
        druid = self.put("incubation-druid")
        self.lands("reliquary-tower", 1), self.lands("plains", 1, player=1)
        self.assertEqual(self.mana(), ["C", "C"])
        druid.counters["+1/+1"] = 1
        self.assertEqual(self.mana(), ["C", "CCC"])

    def test_evolving_wilds_finds_a_basic_land_tapped(self):
        self.put("evolving-wilds")
        library = len(self.game.state.library(0))
        asked, _ = run(self.game.priority(), "Activate Evolving Wilds", "Pass", "Pass", "Island")
        search = next(d for d in asked if d.kind == "search")
        self.assertEqual(sorted(o.label for o in search.options), ["Find nothing", "Island", "Plains"])
        land, = self.game.state.permanents()
        self.assertEqual((land.key, land.tapped, len(self.game.state.library(0))), ("island", True, library - 1))
        self.assertEqual(names(self.game, "graveyard", 0), ["evolving-wilds"])

    def test_simic_growth_chamber_returns_a_land(self):
        self.lands("island", 1)
        self.assertTrue(self.play("simic-growth-chamber").tapped)
        run(self.game.priority(), "Pass", "Pass", "Island")
        self.assertEqual(names(self.game, "hand", 0), ["island"])

    def test_temple_of_mystery_scries(self):
        for choice, position in (("bottom", 0), ("top", -1)):
            self.new_game()
            top = self.game.state.library(0)[-1]
            self.assertTrue(self.play("temple-of-mystery").tapped)
            run(self.game.priority(), "Pass", "Pass", choice)
            library = self.game.state.library(0)
            self.assertEqual(self.game.state.became.get(top, top), library[position])

    def test_mystic_sanctuary_triggers_only_when_untapped(self):
        self.put("supreme-verdict", zone="graveyard")
        self.assertTrue(self.play("mystic-sanctuary").tapped)
        self.assertEqual(self.game.state.pending, [])
        self.lands("island", 2)
        self.assertFalse(self.play("mystic-sanctuary").tapped)
        run(self.game.priority(), "Supreme Verdict", "Pass", "Pass", "Yes")
        self.assertEqual(self.game.state.objects[self.game.state.library(0)[-1]].key, "supreme-verdict")

    def test_reliquary_tower_removes_the_hand_limit(self):
        for _ in range(9):
            self.put("island", zone="hand")
        self.put("reliquary-tower")
        self.assertEqual(run(self.game._clean_up())[0], [])
        self.assertEqual(self.mana(), ["C"])

    def test_witchs_clinic_targets_only_commanders(self):
        self.lands("witchs-clinic", 1), self.lands("island", 2)
        sage = self.put("gyre-sage")
        self.assertNotIn("activate", [a["action"] for a in self.game.available_actions(0)])
        sage.card.commander = True
        run(self.game.priority(), "Activate Witch's Clinic", f"#{sage.id}")
        self.assertIn("lifelink", self.seen(sage)["keywords"])

    def test_every_land_in_the_deck_has_rules(self):
        waiting = set(coverage(DECK)["missing"])
        self.assertEqual([f["name"] for c in DECK["cards"].values() for f in c["faces"]
                          if "Land" in f["types"] and f["name"] in waiting], [])


class SpellTest(CardTest):
    def test_body_of_knowledge_grows_with_the_hand_and_draws_when_hurt(self):
        body = self.put("body-of-knowledge")
        for _ in range(3):
            self.put("island", zone="hand")
        self.assertEqual(self.seen(body)["power"], 3)
        self.do({"action": "damage", "object": body.id, "source": None, "amount": 2})
        run(self.game.priority())
        self.assertEqual((self.seen(body)["toughness"], len(self.game.board.facts("effect"))), (5, 1))

    def test_indestructible(self):
        god = self.put("sab-sunen-luxa-embodied")
        self.do({"action": "destroy", "object": god.id})
        self.assertIn(god.id, self.game.state.objects)

    def test_supreme_verdict_destroys_creatures_only_and_cannot_be_countered(self):
        self.lands("command-tower", 4)
        self.put("gyre-sage"), self.put("gyre-sage", 1), self.put("sab-sunen-luxa-embodied", 1)
        self.put("supreme-verdict", zone="hand")
        run(self.game._take_action(next(a for a in self.game.available_actions(0) if a["action"] == "cast")))
        spell = self.game.state.zone("stack")[0]
        self.do({"action": "counter", "object": spell})  # erased, or the engine would reject the line
        run(self.game.resolve_top())
        self.assertEqual(names(self.game, "battlefield"), ["command-tower"] * 4 + ["sab-sunen-luxa-embodied"])

    def test_wave_goodbye_spares_creatures_with_a_counter(self):
        self.put("gyre-sage").counters["+1/+1"] = 1
        self.put("gyre-sage", 1)
        self.lands("island", 4)
        self.put("wave-goodbye", zone="hand")
        self.cast("Wave Goodbye")
        self.assertEqual(names(self.game, "hand", 1), ["gyre-sage"])
        self.assertIn("gyre-sage", names(self.game, "battlefield"))

    def test_inspiring_call_draws_and_protects_until_end_of_turn(self):
        grown = [self.put("gyre-sage"), self.put("gyre-sage")]
        for sage in grown:
            sage.counters["+1/+1"] = 1
        plain = self.put("gyre-sage")
        self.lands("command-tower", 3)
        self.put("inspiring-call", zone="hand")
        self.cast("Inspiring Call")
        self.assertEqual(len(self.game.state.zone("hand", 0)), 2)
        self.do(*({"action": "destroy", "object": o.id} for o in (*grown, plain)))
        self.assertEqual(names(self.game, "battlefield").count("gyre-sage"), 2)
        self.do({"action": "end-turn"})
        self.assertNotIn("indestructible", self.seen(grown[0])["keywords"])

    def test_selfless_spirit_protects_only_creatures_there_when_it_resolves(self):
        self.put("selfless-spirit")
        sage, theirs = self.put("gyre-sage"), self.put("gyre-sage", 1)
        run(self.game.priority(), "Activate Selfless Spirit", *["Pass"] * 4)
        self.assertEqual(names(self.game, "graveyard", 0), ["selfless-spirit"])
        late = self.put("gyre-sage")
        self.assertEqual(["indestructible" in self.seen(o)["keywords"] for o in (sage, theirs, late)],
                         [True, False, False])


class TriggerTest(CardTest):
    def test_evolve_compares_on_entering_and_taps_for_each_counter(self):
        sage = self.put("gyre-sage")  # 1/2
        self.assertEqual(self.mana(), [])
        self.play("selfless-spirit")  # 2/1
        run(self.game.priority(), *["Pass"] * 4)
        self.assertEqual(sage.counters["+1/+1"], 1)
        self.assertEqual(self.mana(), ["G"])
        self.play("selfless-spirit")  # 2/1 is no bigger than 2/3
        run(self.game.priority(), "Pass", "Pass")
        self.assertEqual(sage.counters["+1/+1"], 1)

    def test_evolve_checks_again_as_it_resolves(self):
        sage = self.put("gyre-sage")
        self.play("selfless-spirit"), self.play("selfless-spirit")
        run(self.game.settle(), "evolve")
        run(self.game.resolve_top()), run(self.game.resolve_top())
        self.assertEqual(sage.counters["+1/+1"], 1)

    def test_evolve_ignores_opponents_creatures(self):
        sage = self.put("gyre-sage")
        card = self.put("selfless-spirit", 1, "hand")
        self.do({"action": "move", "object": card.id, "to": "battlefield"})
        self.assertEqual(self.game.state.pending, [])
        self.assertEqual(sage.counters["+1/+1"], 0)

    def test_faerie_mastermind_sees_an_opponents_second_draw_each_turn(self):
        self.put("faerie-mastermind")
        draw = {"action": "draw", "player": 1, "count": 1}
        self.do(draw)
        self.assertEqual(len(self.game.state.pending), 0)
        self.do(draw)
        self.assertEqual(len(self.game.state.pending), 1)
        self.do(draw, {"action": "draw", "player": 0, "count": 2})  # a third, and its controller's own second
        self.assertEqual(len(self.game.state.pending), 1)
        run(self.game.settle())
        run(self.game.resolve_top())
        self.assertEqual(len(self.game.state.zone("hand", 0)), 3)

    def test_faerie_masterminds_ability_draws_one_card_each(self):
        self.new_game(4)
        self.put("faerie-mastermind")
        self.lands("island", 4)
        run(self.game.priority(), "Activate Faerie Mastermind", *["Pass"] * 8)
        self.assertEqual([len(self.game.state.zone("hand", p)) for p in range(4)], [1, 1, 1, 1])


class CoverageTest(unittest.TestCase):
    def test_every_rule_file_matches_the_current_text_of_its_card(self):
        self.assertEqual(coverage(DECK)["outdated"], [])

    def test_rules_written_for_old_text_are_not_used(self):
        changed = json.loads(json.dumps(DECK))
        changed["cards"]["inspiring-call"]["faces"][0]["oracleText"] += " New words."
        self.assertEqual(coverage(changed)["outdated"], ["Inspiring Call"])
        self.assertFalse(ClipsRules([changed]).covers("inspiring-call"))
        self.assertTrue(ClipsRules([DECK]).covers("inspiring-call"))

    def test_only_rules_for_cards_in_the_decks_are_loaded(self):
        small = {**DECK, "cards": {"gyre-sage": DECK["cards"]["gyre-sage"]}}
        self.assertFalse(ClipsRules([small]).covers("wave-goodbye"))

    def test_every_rule_file_belongs_to_a_card_in_the_deck(self):
        faces = {card_key(f["name"]) for c in DECK["cards"].values() for f in c["faces"]}
        others = {"space-beleren", "necromancy"}  # the only card with space sculptor (rule 704.5u), and one in another deck
        self.assertLessEqual({p.stem for p in card_file("x").parent.glob("*.clp")}, faces | others)


if __name__ == "__main__":
    unittest.main()
