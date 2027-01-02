"""Other players' libraries and graveyards, half a library, whole hands, X damage divided, and other spells for all players."""
import unittest

from magic3.engine import announce
from tests.test_engine import card, names, run
from tests.test_exiled_cards import Exiled

MORE = {"big": card("Big", "Creature", "{5}", "", pt=(5, 5)), "small": card("Small", "Creature", "{1}", "", pt=(1, 1)),
        "wizard": card("Wiz", "Creature", "{2}", "", pt=(1, 1), subtypes=["Wizard"]),
        "walker": card("Walker", "Artifact", "{4}", ""),
        "one": card("One", "Instant", "{1}", "Draw a card."), "two": card("Two", "Instant", "{2}", "Draw a card."),
        "three": card("Three", "Instant", "{3}", "Draw a card."), "sorc": card("Sorc", "Sorcery", "{3}", "Draw a card.")}


class Case(Exiled):
    def begin(self, text, types="Sorcery", players=2, cost="{G}", **details):
        size = {"pt": (2, 2)} if types == "Creature" else {}
        self.new_game(players, **MORE, tester=card("Tester", types, cost, text, **size, **details))

    def on_stack(self, *targets, x=0):
        """The Tester as a spell with these targets, which are players or objects."""
        obj = self.put("tester", zone="stack")
        slot = next((fact["slot"] for fact in self.game.rules.stated("needs-target", "tester", "spell")), None)
        obj.choices = {"targets": [{**({"player": t} if isinstance(t, int) else {"object": t.id}), "slot": slot, "mode": None} for t in targets], "x": x}

    def cast(self, mana, *choices):
        """Casts it from hand and leaves it on the stack. Returns what was asked."""
        self.put("tester", zone="hand")
        self.pool(mana)
        return run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "tester")), *choices)[0]

    def finish(self, *choices):
        return run(self.game.resolve_top(), *choices)[0]

    def field(self, player=0):
        return sorted(o.key for o in self.game.state.permanents() if self.game.look(o)["controller"] == player)


class WholeHandTest(Case):
    def test_each_player_makes_as_many_as_they_discarded(self):
        self.begin("Each player discards all the cards in their hand, then creates that many 2/2 black Zombie creature tokens.", players=3)
        for player, many in ((0, 1), (1, 3)):
            for _ in range(many):
                self.put("small", player, "hand")
        self.on_stack()
        self.finish()
        self.assertEqual([len(self.field(p)) for p in range(3)], [1, 3, 0])
        self.assertEqual([self.hand(p) for p in range(3)], [0, 0, 0])

    def test_draw_that_many(self):
        self.begin("Discard your hand, then draw that many cards.")
        self.put("small", zone="hand"), self.put("big", zone="hand")
        self.library(*["forest"] * 5)
        self.on_stack()
        self.finish()
        self.assertEqual(names(self.game, "hand", 0), ["forest", "forest"])


class TheirLibraryTest(Case):
    BRIBE = "Search target opponent's library for a creature card and put that card onto the battlefield under your control. Then that player shuffles."

    def test_take_a_creature_from_it(self):
        self.begin(self.BRIBE)
        self.library("small", player=0), self.library("forest", "big", player=1)
        self.on_stack(1)
        asked = self.finish("Big")
        self.assertEqual((asked[0].player, len(asked[0].options)), (0, 2))
        self.assertEqual((self.field(0), len(self.game.state.library(0)), len(self.game.state.library(1))), (["big"], 1, 1))
        self.assertEqual([e["player"] for e in self.game.log if e["action"] == "shuffle"], [1])

    def test_put_one_back_and_the_rest_into_the_graveyard(self):
        self.begin("Look at the top three cards of target player's library. Put one back and the rest into that player's graveyard.")
        self.library("forest", "small", "big", "one", player=1)
        self.on_stack(1)
        self.finish("Big")
        self.assertEqual(sorted(names(self.game, "graveyard", 1)), ["one", "small"])
        self.assertEqual([self.game.state.objects[id].key for id in self.game.state.library(1)], ["forest", "big"])

    def test_the_only_card_stays(self):
        self.begin("Look at the top three cards of target player's library. Put one back and the rest into that player's graveyard.")
        self.library("big", player=1)
        self.on_stack(1)
        self.finish("Big")
        self.assertEqual((names(self.game, "graveyard", 1), len(self.game.state.library(1))), ([], 1))

    def test_half_rounded_down_for_any_number_of_players(self):
        self.begin("Destroy all creatures, then any number of target players each mill half their library, rounded down.", players=3)
        self.put("small", 1)
        self.library(*["forest"] * 5, player=1), self.library(*["forest"] * 4, player=2), self.library(*["forest"] * 6)
        self.cast("G", "Player 1", "Player 2", "No more")
        self.finish()
        self.assertEqual([len(self.game.state.library(p)) for p in range(3)], [6, 3, 2])
        self.assertEqual(self.field(1), [])

    def test_half_rounded_up_and_no_targets(self):
        self.begin("Any number of target players each mill half their library, rounded up.")
        self.library(*["forest"] * 5)
        self.cast("G", "Player 0", "No more")
        self.finish()
        self.assertEqual(len(self.game.state.library(0)), 2)
        self.cast("G", "No target")
        self.finish()
        self.assertEqual(len(self.game.state.library(0)), 2)


class GraveyardsTest(Case):
    def test_one_from_each_graveyard(self):
        self.begin("Each player mills two cards. For each player, choose a creature or artifact card in that player's graveyard. "
                   "Put those cards onto the battlefield under your control. "
                   "Then each creature you control becomes a Phyrexian in addition to its other types.", players=3)
        mine = self.put("wizard")
        theirs = self.put("wizard", 1)
        self.library("small", "forest"), self.library("big", "walker", player=1), self.library("forest", "forest", player=2)
        self.on_stack()
        asked = self.finish("Big", "Small")
        self.assertEqual([len(d.options) for d in asked], [2, 1])
        self.assertEqual((self.field(0), self.field(1)), (["big", "small", "wiz"], ["wiz"]))
        self.assertEqual([sorted(self.seen(o)["subtypes"]) for o in self.game.state.permanents() if o.id != theirs.id and o.key != "wiz"],
                         [["Phyrexian"]] * 2)
        self.assertEqual((sorted(self.seen(mine)["subtypes"]), self.seen(theirs)["subtypes"]), (["Phyrexian", "Wizard"], ["Wizard"]))
        self.do({"action": "end-turn"})
        self.assertIn("Phyrexian", self.seen(mine)["subtypes"])

    def test_you_put_one_from_any_graveyard(self):
        self.begin("Each player mills two cards. Then you put a creature card from a graveyard onto the battlefield under your control.")
        self.library("small", "forest"), self.library("big", "forest", player=1)
        self.on_stack()
        self.assertEqual(len(self.finish("Big")[0].options), 2)
        self.assertEqual((self.field(0), self.field(1)), (["big"], []))

    def test_there_is_none(self):
        self.begin("Put a creature card from a graveyard onto the battlefield under your control.")
        self.on_stack()
        self.assertEqual(self.finish(), [])

    def test_it_is_not_this_permanent(self):
        self.refuses("When Tester enters, put a creature card from a graveyard onto the battlefield under your control. Return it to its owner's hand.")

    def test_you_return_draw_and_gain(self):
        self.begin("Target opponent sacrifices a creature of their choice, discards three cards, then loses 5 life. "
                   "You return a creature card from your graveyard to your hand, draw three cards, then gain 5 life.")
        self.put("big", 1), self.put("small", zone="graveyard")
        self.library(*["forest"] * 5)
        self.on_stack(1)
        self.finish("Big", "Small")
        self.assertEqual((self.hand(), self.life(), self.life(1), self.field(1)), (4, 45, 35, []))


class OtherSpellsTest(Case):
    TEXT = "Tester deals damage to each creature your opponents control equal to the total mana value of other spells you've cast this turn."

    def test_not_itself_or_what_others_cast(self):
        self.begin(self.TEXT)
        big, mine = self.put("big", 1), self.put("big")
        for key, player in (("one", 0), ("two", 0), ("one", 1)):
            spell = self.put(key, player, "hand")
            self.game.state.players[player].pool = ["C"] * 3
            self.library(*["forest"] * 3, player=player)
            run(self.game.cast(next(a for a in self.game.find_actions(player, free=[spell]) if a["object"] == spell.id)))
            self.finish()
        self.cast("G")
        self.finish()
        self.assertEqual((big.damage, mine.damage), (3, 0))

    def test_no_other_spells(self):
        self.begin(self.TEXT)
        big = self.put("big", 1)
        self.cast("G")
        self.finish()
        self.assertEqual(big.damage, 0)


class CostsTest(Case):
    def test_flashback_with_life(self):
        self.begin("Target player draws two cards.\nFlashback—{G}, Pay 3 life.", keywords=["Flashback"])
        self.library(*["forest"] * 4)
        self.put("tester", zone="graveyard")
        self.assertEqual(self.offers(), [])
        self.pool("G")
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "tester")), "Player 0")
        self.finish()
        self.assertEqual((self.life(), self.hand(), names(self.game, "exile")), (37, 2, ["tester"]))

    def test_flashback_with_a_sacrifice(self):
        self.begin("You gain 2 life.\nFlashback—Sacrifice a creature.", keywords=["Flashback"])
        self.put("tester", zone="graveyard")
        self.assertEqual(self.offers(), [])
        self.put("small")
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "tester")), "")
        self.finish()
        self.assertEqual((self.life(), self.field(), names(self.game, "exile")), (42, [], ["tester"]))

    def test_an_instant_with_an_ability_in_hand(self):
        self.begin("Draw two cards.\n{G/R}, Discard Tester: Create a Treasure token.", "Instant", cost="{6}")
        self.put("tester", zone="hand")
        self.assertEqual(self.offers(action="activate"), [])
        self.pool("R")
        self.assertEqual(self.offers(action="activate"), ["tester"])
        run(self.game.priority(), "Tester", "Pass", "Pass")
        self.assertEqual((self.tokens(), self.graveyard()), (["treasure"], ["tester"]))

    def test_an_instants_other_abilities_are_refused(self):
        self.refuses("Draw a card.\n{G}: Draw a card.", "Instant")

    def test_spells_of_two_colors_cost_less(self):
        self.begin("Blue spells and red spells you cast cost {1} less to cast.", "Creature")
        self.put("tester")
        for key, cost, colors in (("u", "{1}{U}", ["U"]), ("r", "{1}{R}", ["R"]), ("ur", "{2}{U}{R}", ["U", "R"]), ("g", "{1}{G}", ["G"])):
            self.cards[key] = card(key.upper() * 3, "Sorcery", cost, "Draw a card.")
            self.cards[key]["faces"][0]["colors"] = colors
        self.new_game(**{k: self.cards[k] for k in (*MORE, "tester", "u", "r", "ur", "g")})
        self.put("tester")
        for key in ("u", "r", "ur", "g"):
            self.put(key, zone="hand")
        self.pool("UR")
        self.assertEqual(sorted(self.offers()), ["rrr", "uuu"])
        self.pool("URG")
        self.assertIn("ururur", self.offers())

    def test_equip_only_some_creatures(self):
        self.begin("Equipped creature gets +1/+1.\nEquip Wizard {G}\nEquip {3}", "Artifact", subtypes=["Equipment"], keywords=["Equip"])
        tester, wizard, _ = self.put("tester"), self.put("wizard"), self.put("small")
        self.put("wizard", 1)
        self.pool("G")
        run(self.game.priority(), "Tester", "Wiz", "Pass", "Pass")
        self.assertEqual(tester.host, {"object": wizard.id})
        self.game.state.step = "upkeep"
        self.pool("G")
        self.assertEqual(self.offers(action="activate"), [])


class DividedTest(Case):
    COVENANT = "As an additional cost to cast this spell, pay X life.\nTester deals X damage divided as you choose among any number of target creatures."

    def test_x_damage_divided(self):
        self.begin(self.COVENANT, "Instant")
        big, small = self.put("big", 1), self.put("small", 1)
        self.cast("G", "X = 4", "Big", "Small", "3 + 1")
        self.finish()
        self.assertEqual((big.damage, small.damage, self.life()), (3, 1, 36))

    def test_601_2d_each_target_gets_at_least_one(self):
        self.begin(self.COVENANT, "Instant")
        for _ in range(3):
            self.put("big", 1)
        asked = self.cast("G", "X = 2", "", "")
        self.assertEqual(sum(d.kind == "target" for d in asked), 2)

    def test_x_is_0(self):
        self.begin(self.COVENANT, "Instant")
        big = self.put("big", 1)
        self.assertFalse(any(d.kind == "target" for d in self.cast("G", "X = 0")))
        self.finish()
        self.assertEqual((big.damage, self.life()), (0, 40))

    def test_too_many_ways_are_asked_one_target_at_a_time(self):
        self.begin(self.COVENANT, "Instant")
        found = [self.put("big", 1) for _ in range(5)]
        asked = self.cast("G", "X = 30", *["Big"] * 5, "10", "5", "5", "5")
        self.assertLess(max(len(d.options) for d in asked), 50)
        self.finish()
        self.assertEqual(sorted(o.damage for o in found), [5, 5, 5, 5, 10])

    def test_601_2d_few_ways_among_many_targets_are_found_at_once(self):
        """Nearly one damage for each: 14 ways for 14 targets, out of 15 to the 14th combinations. This once froze a game."""
        self.begin(self.COVENANT, "Instant")
        asked = next(announce._divide(self.game, 0, 15, [{"object": 1}] * 14))
        self.assertEqual(len(asked.options), 14)
        self.assertTrue(all(sum(o.data["shares"]) == 15 and min(o.data["shares"]) == 1 for o in asked.options))
        self.assertEqual(asked.options[0].data["shares"], [1] * 13 + [2])


class ForesightTest(Case):
    def test_one_of_each_mana_value(self):
        self.begin("Search your library for an instant card with mana value 3, reveal it, and put it into your hand. "
                   "Then repeat this process for instant cards with mana values 2 and 1. Then shuffle.", "Instant")
        self.library("one", "two", "three", "sorc", "big")
        self.on_stack()
        asked = self.finish("Three", "Two", "One")
        self.assertEqual([len(d.options) for d in asked], [2, 2, 2])
        self.assertEqual((sorted(names(self.game, "hand", 0)), len(self.game.state.library(0))), (["one", "three", "two"], 2))
        self.assertEqual(sum(e["action"] == "shuffle" for e in self.game.log), 1)

    def test_an_exact_mana_value(self):
        self.begin("Search your library for a card with mana value 2, put it into your hand, then shuffle.")
        self.library("one", "two", "three")
        self.on_stack()
        self.assertEqual(len(self.finish("Two")[0].options), 2)


class ModesTest(Case):
    TEXT = ("Choose one. If you control a Wizard as you cast this spell, you may choose two instead.\n• You gain 1 life.\n"
            "• You gain 2 life.\n• You gain 4 life.")

    def test_two_of_three_with_a_wizard(self):
        self.begin(self.TEXT, "Instant")
        self.assertEqual(len(self.cast("G", "")[0].options), 3)
        self.put("wizard")
        self.assertEqual(len(self.cast("G", "")[0].options), 6)

    def test_both_means_all_of_two(self):
        self.refuses(self.TEXT.replace("choose two", "choose both"), "Instant")


class OthersTest(Case):
    def test_two_kinds_that_you_do_not_control(self):
        self.begin("Destroy all creatures you don't control and all artifacts you don't control.")
        for player in (0, 1):
            self.put("big", player), self.put("walker", player), self.put("forest", player)
        self.on_stack()
        self.finish()
        self.assertEqual((self.field(0), self.field(1)), (["big", "forest", "walker"], ["forest"]))

    def test_the_greatest_mana_value_they_control(self):
        self.begin("Each opponent sacrifices a creature or artifact with the greatest mana value among creatures and artifacts they control.",
                   "Instant", players=3)
        self.put("big"), self.put("small", 1), self.put("walker", 1), self.put("walker", 1), self.put("small", 2)
        self.on_stack()
        asked = self.finish("Walker", "Small")
        self.assertEqual([len(d.options) for d in asked], [2, 1])
        self.assertEqual([self.field(p) for p in range(3)], [["big"], ["small", "walker"], []])

    def test_two_extra_turns(self):
        self.begin("Target player takes two extra turns after this one.")
        self.on_stack(1)
        self.finish()
        self.assertEqual(self.game.state.extra_turns, [1, 1])


if __name__ == "__main__":
    unittest.main()
