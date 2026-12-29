"""The last eleven card faces, and what they needed: phasing, turning a card over, digging through a library, offers to
every opponent, and winning outright. Most tests name the rule they cover."""
import unittest

from tests.test_attachments import AttachCase
from tests.test_combat import attack, fight
from tests.test_engine import card, names, run

BLINK = """
(deffacts more (needs-target (card vanish)))
(defrule vanish-targets (picking (id ?id) (ability spell) (card vanish)) (permanent (id ?p)) =>
   (assert (may-pick (for ?id) (object ?p))))
(defrule vanish (resolving (ability spell) (card vanish)) (target (object ?p)) =>
   (assert (todo (action phase-out) (objects ?p))))
"""


class LastCase(AttachCase):
    def new_game(self, players=2, extra=""):
        super().new_game(players, BLINK + extra)
        self.cards["vanish"] = card("Vanish", "Instant", "{U}")

    def clear_library(self, player, *keys):
        """Leaves only these cards, the first on top."""
        for id in list(self.game.state.library(player)):
            self.game.state.remove(self.game.state.objects[id])
        return [self.put(key, player, "library") for key in reversed(keys)][::-1]

    def phase_out(self, *objects):
        self.do({"action": "phase-out", "objects": [obj.id for obj in objects]})

    def untap_step(self, player):
        self.game.state.active, self.game.state.steps = player, ["untap"]
        run(self.game._play_steps())

    def count(self, key, zone="battlefield", player=None):
        return names(self.game, zone, player).count(key)

    def controlled(self, key, player):
        return sum(o.key == key and self.seen(o)["controller"] == player for o in self.game.state.permanents())

    def hand_size(self, player):
        return len(self.game.state.zone("hand", player))


class PhasingTest(LastCase):
    def test_702_26_out_until_its_controllers_untap_step(self):
        bear = self.put("bear")
        bear.tapped, bear.damage = True, 1
        bear.counters["+1/+1"] = 2
        self.phase_out(bear)
        self.assertEqual(names(self.game, "battlefield"), [])
        self.untap_step(1)
        self.assertEqual(names(self.game, "battlefield"), [])
        self.untap_step(0)
        self.assertEqual(self.game.state.permanents(), [bear])  # the same object, not a new one
        self.assertEqual((bear.tapped, bear.counters["+1/+1"], bear.ready), (False, 2, True))
        self.assertEqual([e["action"] for e in self.game.log if e["action"] in ("phase-in", "phase-out", "enter-battlefield")],
                         ["phase-out", "phase-in"])

    def test_702_26d_nothing_can_touch_it(self):
        bear = self.put("bear")
        self.phase_out(bear)
        for line in ({"action": "destroy"}, {"action": "sacrifice"}, {"action": "tap"}, {"action": "move", "to": "exile"},
                     {"action": "add-counters", "counters": {"+1/+1": 1}}, {"action": "damage", "source": bear.id, "amount": 5}):
            self.do({**line, "object": bear.id})
        self.untap_step(0)
        self.assertEqual((self.game.state.permanents(), bear.damage, sum(bear.counters.values())), ([bear], 0, 0))

    def test_a_commander_that_phased_out_is_not_offered_the_command_zone(self):
        bear = self.put("bear")
        bear.card.commander = True
        self.phase_out(bear)
        self.assertEqual(self.do({"action": "move", "object": bear.id, "to": "hand"})[0], [])

    def test_702_26g_attachments_go_and_return_with_it(self):
        bear = self.put("bear")
        aura, sword = self.put("strength", 1, on=bear), self.put("sword", on=bear)
        self.phase_out(bear, sword)
        self.assertEqual(names(self.game, "battlefield"), [])
        self.untap_step(1)  # the Aura's controller, but it left with the Bear
        self.assertEqual(names(self.game, "battlefield"), [])
        self.untap_step(0)
        run(self.game.settle())
        self.assertCountEqual(self.game.state.permanents(), [bear, aura, sword])
        self.assertEqual(self.seen(bear)["power"], 7)

    def test_an_aura_that_left_alone_returns_to_its_creature(self):
        bear = self.put("bear", 1)
        aura = self.put("strength", on=bear)
        self.phase_out(aura)
        self.assertEqual(self.seen(bear)["power"], 2)
        self.untap_step(0)
        run(self.game.settle())
        self.assertEqual(self.seen(bear)["power"], 4)

    def test_an_aura_whose_creature_died_meanwhile_is_lost(self):
        bear = self.put("bear", 1)
        self.phase_out(self.put("strength", on=bear))
        self.do({"action": "destroy", "object": bear.id})
        self.untap_step(0)
        run(self.game.settle())
        self.assertEqual(names(self.game, "graveyard", 0), ["strength"])

    def test_702_26_a_target_that_phased_out_is_illegal(self):
        self.towers(1), self.towers(1, 1), self.hand("bolt"), self.hand("vanish", 1)
        bear = self.put("bear", 1)
        self.cards["vanish"]["faces"][0]["manaCost"]["symbols"] = ["U"]
        self.play_out("Cast Bolt", f"#{bear.id}", "Pass", "Cast Vanish", f"#{bear.id}")
        self.assertIn("fizzle", [e["action"] for e in self.game.log])

    def test_what_it_exiled_stays_exiled(self):
        self.put("bear"), self.put("elf", 1), self.towers(2), self.hand("sheltered-by-ghosts")
        self.play_out("Cast Sheltered", "Bear", *["Pass"] * 2, "Elf")
        ghosts = self.game.state.permanents()[-1]
        self.phase_out(ghosts)
        self.assertEqual(names(self.game, "exile"), ["elf"])
        self.untap_step(0)
        self.assertEqual(names(self.game, "exile"), ["elf"])
        self.do({"action": "destroy", "object": ghosts.id})
        self.assertEqual(names(self.game, "exile"), [])

    def test_tokens_survive_phasing(self):
        self.do({"action": "create-token", "player": 0, "name": "Bird", "types": ["Creature"], "power": 2, "toughness": 2})
        self.phase_out(self.game.state.permanents()[0])
        run(self.game.settle())
        self.untap_step(0)
        self.assertEqual(names(self.game, "battlefield"), ["bird"])

    def test_506_4_it_leaves_combat(self):
        bear = self.put("bear")
        self.towers(1, 1), self.hand("vanish", 1)
        fight(self.game, attack(bear), "Cast Vanish", f"#{bear.id}")
        self.assertEqual(self.life(1), 40)

    def test_514_2_damage_wears_off_while_it_is_away(self):
        bear = self.put("bear")
        bear.damage = 1
        self.phase_out(bear)
        self.do({"action": "end-turn"})
        self.assertEqual(bear.damage, 0)

    def test_when_its_owner_loses_it_goes_too(self):
        self.new_game(3)
        self.phase_out(self.put("bear", 1))
        self.do({"action": "lose-game", "player": 1, "reason": "test"})
        self.untap_step(1)
        self.assertEqual(names(self.game, "battlefield"), [])


class CountingCardTest(LastCase):
    def test_cut_a_deal(self):
        self.new_game(4)
        self.towers(3), self.hand("cut-a-deal")
        self.play_out("Cast Cut a Deal")
        self.assertEqual([self.hand_size(p) for p in range(4)], [3, 1, 1, 1])

    def test_cut_a_deal_counts_only_opponents_who_drew(self):
        self.new_game(3)
        self.clear_library(1)
        self.towers(3), self.hand("cut-a-deal")
        self.play_out("Cast Cut a Deal")
        self.assertEqual([self.hand_size(p) for p in range(3)], [1, 0, 1])

    def test_tempt_with_bunnies(self):
        self.new_game(4)
        self.towers(3), self.hand("tempt-with-bunnies")
        asked = self.play_out("Cast Tempt with Bunnies", *["Pass"] * 4, "Yes", "Don't", "Yes")
        self.assertEqual([d.player for d in asked if d.kind == "offer"], [1, 2, 3])
        self.assertEqual([self.hand_size(p) for p in range(4)], [3, 1, 0, 1])
        self.assertEqual([self.controlled("rabbit", p) for p in range(4)], [3, 1, 0, 1])

    def test_608_2e_everyone_answers_before_anyone_acts(self):
        self.new_game(3)
        self.towers(3), self.hand("tempt-with-bunnies")
        steps, seen = self.game.priority(), []
        decision = next(steps)
        try:
            while True:
                wanted = {"priority": "Cast" if not seen and self.count("tempt-with-bunnies", "hand", 0) else "Pass", "offer": "Yes"}
                if decision.kind == "offer":
                    seen.append(self.hand_size(1))
                decision = steps.send(next(o.id for o in decision.options if wanted[decision.kind] in o.label))
        except StopIteration:
            self.assertEqual(seen, [0, 0])

    def test_tempt_with_bunnies_refused_by_all(self):
        self.towers(3), self.hand("tempt-with-bunnies")
        self.play_out("Cast Tempt with Bunnies", "Pass", "Pass", "Don't")
        self.assertEqual([self.hand_size(p) for p in range(2)], [1, 0])
        self.assertEqual(self.count("rabbit"), 1)

    def test_tempt_with_discovery(self):
        self.new_game(3)
        self.towers(4), self.hand("tempt-with-discovery")
        self.play_out("Cast Tempt with Discovery", *["Pass"] * 3, "Reliquary Tower", "Yes", "Don't",
                      "Witch's Clinic", "Command Tower")
        self.assertEqual([self.controlled(k, p) for k, p in (("reliquary-tower", 0), ("witchs-clinic", 1), ("command-tower", 0))],
                         [1, 1, 5])
        self.assertEqual([e["player"] for e in self.game.log if e["action"] == "shuffle"], [0, 1])  # once each, at the end

    def test_tempt_with_discovery_searches_only_for_lands(self):
        self.towers(4), self.hand("tempt-with-discovery")
        self.clear_library(0, "island", "bear"), self.clear_library(1, "prairie-stream")
        asked = self.play_out("Cast Tempt with Discovery", "Pass", "Pass", "Island", "Don't")
        self.assertEqual([o.label for o in next(d for d in asked if d.kind == "search").options], ["Island", "Find nothing"])


class PrismaticUndercurrentsTest(LastCase):
    def test_finds_a_basic_for_each_colour(self):
        self.towers(4), self.hand("prismatic-undercurrents"), self.put("faerie-mastermind")  # green and blue
        self.put("selfless-spirit", 1)  # an opponent's white doesn't count
        self.play_out("Cast Prismatic", "Pass", "Pass", "Pass", "Pass", "Island", "Plains")
        self.assertCountEqual(names(self.game, "hand", 0), ["island", "plains"])

    def test_gives_another_land_drop(self):
        self.put("prismatic-undercurrents"), self.hand("island"), self.hand("prairie-stream")
        self.play_out("Play Island", "Play Prairie Stream")
        self.assertEqual(self.hand_size(0), 0)


class DiggingTest(LastCase):
    def loot(self, lands, *top):
        self.put("loot-exuberant-explorer"), self.towers(lands)
        return self.clear_library(0, *top)

    def test_loot_offers_creatures_no_dearer_than_its_lands(self):
        self.loot(6, "stormtide-leviathan", "island", "faerie-mastermind", "farewell", "gyre-sage", "port-town", "body-of-knowledge")
        asked = self.play_out("Activate Loot", "Pass", "Pass", "Gyre Sage")
        self.assertEqual([o.label for o in next(d for d in asked if d.kind == "dig").options],
                         ["Faerie Mastermind", "Gyre Sage", "Take nothing"])
        library = [self.game.name(id) for id in self.game.state.library(0)]
        self.assertEqual(self.count("gyre-sage"), 1)
        self.assertEqual(library[-1], "Body of Knowledge")  # the seventh card is now on top
        self.assertCountEqual(library[:-1], ["Stormtide Leviathan", "Island", "Faerie Mastermind", "Farewell", "Port Town"])

    def test_loot_may_take_nothing(self):
        self.loot(6, "gyre-sage", "island")
        self.play_out("Activate Loot", "Pass", "Pass", "Take nothing")
        self.assertEqual((self.count("gyre-sage"), len(self.game.state.library(0))), (0, 2))

    def test_loot_gives_another_land_drop(self):
        self.put("loot-exuberant-explorer"), self.hand("island"), self.hand("prairie-stream")
        self.play_out("Play Island", "Play Prairie Stream")

    def test_shigeki_returns_to_hand_and_digs(self):
        self.put("shigeki-jukai-visionary"), self.towers(2)
        self.clear_library(0, "gyre-sage", "island", "farewell", "port-town", "bear")
        self.play_out("Activate Shigeki", "Pass", "Pass", "Island")
        self.assertEqual(names(self.game, "hand", 0), ["shigeki-jukai-visionary"])
        island = next(o for o in self.game.state.permanents() if o.key == "island")
        self.assertTrue(island.tapped)
        self.assertCountEqual(names(self.game, "graveyard", 0), ["gyre-sage", "farewell", "port-town"])
        self.assertEqual(names(self.game, "library", 0), ["bear"])

    def test_shigeki_channel(self):
        self.towers(6), self.hand("shigeki-jukai-visionary")
        ids = [self.put(key, zone="graveyard").id for key in ("gyre-sage", "farewell", "ms-bumbleflower")]
        asked = self.play_out("Activate Shigeki", "X = 2", f"#{ids[0]}", f"#{ids[1]}")
        self.assertEqual([o.label for o in next(d for d in asked if d.kind == "x").options], ["X = 0", "X = 1", "X = 2"])
        targets = next(d for d in asked if d.kind == "target")
        self.assertEqual({o.data["object"] for o in targets.options}, set(ids[:2]))  # Ms. Bumbleflower is legendary
        self.assertCountEqual(names(self.game, "hand", 0), ["gyre-sage", "farewell"])
        self.assertCountEqual(names(self.game, "graveyard", 0), ["ms-bumbleflower", "shigeki-jukai-visionary"])


class ApproachTest(LastCase):
    def test_first_time_it_goes_seventh_from_the_top(self):
        self.towers(7), self.hand("approach-of-the-second-sun")
        self.play_out("Cast Approach")
        self.assertEqual(self.life(0), 47)
        self.assertEqual(self.game.state.objects[self.game.state.library(0)[-7]].key, "approach-of-the-second-sun")

    def test_a_small_library_puts_it_on_the_bottom(self):
        self.towers(7), self.hand("approach-of-the-second-sun"), self.clear_library(0, "bear", "elf")
        self.play_out("Cast Approach")
        self.assertEqual(names(self.game, "library", 0), ["approach-of-the-second-sun", "elf", "bear"])

    def test_second_time_wins_against_everyone(self):
        self.new_game(4)
        self.towers(14), self.hand("approach-of-the-second-sun"), self.hand("approach-of-the-second-sun")
        self.play_out("Cast Approach", *["Pass"] * 4, "Cast Approach")
        self.assertEqual((self.game.over, self.game.winner), (True, 0))

    def test_a_goldfish_game_can_be_won(self):
        self.new_game(1)
        self.towers(14), self.hand("approach-of-the-second-sun"), self.hand("approach-of-the-second-sun")
        self.play_out("Cast Approach", "Pass", "Cast Approach")
        self.assertEqual((self.game.over, self.game.winner), (True, 0))

    def test_an_opponents_does_not_count(self):
        self.towers(7), self.towers(7, 1)
        self.hand("approach-of-the-second-sun"), self.hand("approach-of-the-second-sun", 1)
        self.play_out("Cast Approach")
        self.game.state.active = 1
        self.play_out("Cast Approach")
        self.assertEqual((self.game.over, self.life(1)), (False, 47))

    def test_a_countered_one_counts_but_a_copy_does_not(self):
        self.towers(14), self.hand("approach-of-the-second-sun"), self.hand("approach-of-the-second-sun")
        self.towers(1, 1), self.hand("swan-song", 1)
        self.cards["swan-song"]["faces"][0]["manaCost"]["symbols"] = ["U"]
        # Swan Song can't target a sorcery's copy or anything else here, so it takes the first Approach.
        self.play_out("Cast Approach", "Pass", "Cast Swan Song", "Approach", "Pass", "Pass", "Cast Approach")
        self.assertEqual(self.game.winner, 0)
        self.new_game()
        spell = self.on_stack("approach-of-the-second-sun", 0, **{"from": "hand"})
        self.do({"action": "copy", "object": spell.id, "player": 0})
        self.play_out()
        self.assertEqual((self.game.over, self.life(0)), (False, 54))

    def test_the_second_must_be_cast_from_hand(self):
        self.towers(7), self.hand("approach-of-the-second-sun")
        self.play_out("Cast Approach")
        self.on_stack("approach-of-the-second-sun", 0, **{"from": "exile"})
        self.play_out()
        self.assertFalse(self.game.over)


class PerchProtectionTest(LastCase):
    def test_without_the_gift_only_birds(self):
        self.towers(6), self.hand("perch-protection")
        self.play_out("Cast Perch Protection {4}")
        self.assertEqual((self.count("bird"), self.count("command-tower")), (4, 6))
        self.assertEqual(self.seen(self.game.state.permanents()[-1])["keywords"], ["flying"])
        self.assertEqual((names(self.game, "exile"), self.game.state.extra_turns), (["perch-protection"], []))

    def promised(self, players=2):
        self.new_game(players)
        self.towers(6), self.hand("perch-protection"), self.put("bear", 1)
        self.play_out("Cast Perch Protection (gift)", *["Player 1"] * (players > 2))

    def test_the_gift_hides_everything_and_gives_a_turn(self):
        self.promised(3)
        self.assertEqual(names(self.game, "battlefield"), ["bear"])
        self.assertEqual((names(self.game, "exile"), self.game.state.extra_turns), (["perch-protection"], [1]))
        self.untap_step(0)
        self.assertEqual((self.count("bird"), self.count("command-tower")), (4, 6))

    def test_life_total_and_protection_from_everything(self):
        self.promised()
        self.do({"action": "gain-life", "player": 0, "amount": 5}, {"action": "lose-life", "player": 0, "amount": 5},
                {"action": "damage", "player": 0, "source": self.game.state.permanents()[0].id, "amount": 5, "combat": True})
        self.assertEqual(self.life(0), 40)
        self.assertNotIn("damage", [e["action"] for e in self.game.log])
        self.game.expire("next-turn", 1)
        self.do({"action": "lose-life", "player": 0, "amount": 5})
        self.assertEqual(self.life(0), 40)
        self.game.expire("next-turn", 0)
        self.do({"action": "lose-life", "player": 0, "amount": 5})
        self.assertEqual(self.life(0), 35)

    def test_702_16_a_player_with_protection_from_everything_cannot_be_targeted_or_enchanted(self):
        curse = self.new_game() or self.put("curse", 1, on=0)
        self.towers(6), self.hand("perch-protection"), self.towers(1, 1), self.hand("curse", 1)
        self.play_out("Cast Perch Protection (gift)")
        self.assertNotIn(curse.id, self.game.state.objects)
        self.game.state.active = 1
        asked = self.play_out("Cast Curse", "Player 1")
        self.assertEqual([o.label for o in next(d for d in asked if d.kind == "target").options], ["Player 1"])


class RipplesTest(LastCase):
    def test_proliferates_then_phases_out_those_you_choose(self):
        self.towers(2), self.hand("ripples-of-potential")
        bear, elf, theirs, plain = self.put("bear"), self.put("elf"), self.put("bear", 1), self.put("golem")
        bear.counters.update({"+1/+1": 2, "time": 1})
        elf.counters["+1/+1"] = theirs.counters["-1/-1"] = 1
        asked = self.play_out("Cast Ripples", "Pass", "Pass", f"#{bear.id}", f"#{elf.id}", f"#{theirs.id}", f"#{bear.id}", "No more")
        first, *_, last = [d for d in asked if d.kind == "choose"]
        self.assertEqual({o.data.get("object") for o in first.options}, {bear.id, elf.id, theirs.id, None})
        self.assertEqual({o.data.get("object") for o in last.options}, {elf.id, None})
        self.assertEqual((bear.counters["+1/+1"], bear.counters["time"], elf.counters["+1/+1"]), (3, 2, 2))
        self.assertEqual((names(self.game, "battlefield").count("bear"), self.count("elf"), self.count("golem")), (0, 1, 1))
        self.assertNotIn(theirs.id, self.game.state.objects)  # it died of its -1/-1 counters

    def test_poison_can_be_proliferated(self):
        self.towers(2), self.hand("ripples-of-potential")
        self.game.state.players[1].poison = 3
        self.play_out("Cast Ripples", "Pass", "Pass", "Player 1")
        self.assertEqual(self.game.state.players[1].poison, 4)

    def test_nothing_to_choose(self):
        self.towers(2), self.hand("ripples-of-potential"), self.put("bear")
        self.play_out("Cast Ripples")
        self.assertEqual(self.count("bear"), 1)


class KingTChallaTest(LastCase):
    KEY = "king-tchalla-black-panther-hope-enduring"

    def test_each_side_has_its_own_keywords(self):
        self.assertNotIn("double-strike", self.seen(self.put(self.KEY))["keywords"])
        self.new_game()
        self.assertIn("double-strike", self.seen(self.put(self.KEY, face=1))["keywords"])

    def test_either_side_can_be_cast_at_instant_speed(self):
        self.towers(6), self.hand(self.KEY)
        self.game.state.active = 1
        self.assertEqual(self.castable(), {"king-tchalla", "black-panther-hope-enduring"})
        self.play_out("Pass", "Cast Black Panther")
        self.assertEqual(self.count("black-panther-hope-enduring"), 0)  # names() gives the card's own key
        panther = self.game.state.permanents()[-1]
        self.assertEqual((panther.key, self.seen(panther)["mana-value"]), ("black-panther-hope-enduring", 6))

    def test_draws_when_anyone_draws_their_second_card(self):
        self.put(self.KEY)
        self.do({"action": "draw", "player": 1, "count": 3})
        self.play_out()
        self.assertEqual(self.hand_size(0), 1)
        self.do({"action": "draw", "player": 0, "count": 1})
        self.play_out()
        self.assertEqual(self.hand_size(0), 3)

    def test_701_27_transforming_keeps_the_same_object(self):
        king = self.put(self.KEY)
        king.counters["+1/+1"] = 1
        self.towers(6)
        self.play_out("Activate King T'Challa")
        seen = self.seen(king)
        self.assertEqual((king.key, seen["power"], seen["toughness"], seen["mana-value"]), ("black-panther-hope-enduring", 4, 4, 6))
        self.assertNotIn("Activate", " ".join(self.game.label(a) for a in self.game.available_actions(0)))
        self.do({"action": "move", "object": king.id, "to": "hand"})
        self.assertEqual(self.game.state.objects[self.game.state.became[king.id]].face, 0)

    def test_only_when_a_sorcery_could_be_cast(self):
        self.put(self.KEY), self.towers(6)
        self.game.state.step = "upkeep"
        self.assertNotIn("activate", [a["action"] for a in self.game.available_actions(0)])

    def test_a_card_with_one_side_does_not_transform(self):
        bear = self.put("bear")
        self.do({"action": "transform", "object": bear.id})
        self.assertEqual(bear.face, 0)

    def test_black_panther_takes_no_damage_and_draws_for_each_hit(self):
        panther = self.put(self.KEY, face=1)
        self.do({"action": "damage", "object": panther.id, "source": panther.id, "amount": 9})
        self.assertEqual(panther.damage, 0)
        fight(self.game, attack(panther))
        self.assertEqual((self.life(1), self.hand_size(0)), (34, 2))


if __name__ == "__main__":
    unittest.main()
