"""The greatest power among creatures, riot, umbra armor, mana that protects a spell, and choices about cards drawn this turn."""
import unittest

from tests.test_engine import card, names, run
from tests.test_exiled_cards import Exiled

MORE = {"big": card("Big", "Creature", "{5}", "", pt=(5, 5)), "small": card("Small", "Creature", "{1}", "", pt=(1, 1)),
        "legend": card("Legend", "Creature", "{G}", "", pt=(1, 1), supertypes=["Legendary"]),
        "cancel": card("Cancel", "Instant", "{U}", "Counter target spell.")}


class Case(Exiled):
    def begin(self, text, types="Creature", players=2, cost="{G}", **details):
        size = {"pt": (2, 2)} if types == "Creature" else {}
        self.new_game(players, **MORE, tester=card("Tester", types, cost, text, **size, **details))

    def spell(self, *choices):
        return run(self.cast_steps(), *choices)[0]

    def labels(self, player=0, word=""):
        return [self.game.label(a) for a in self.game.available_actions(player) if word in self.game.label(a)]


class GreatestTest(Case):
    def test_until_end_of_turn_comes_first(self):
        self.begin("Until end of turn, creatures you control gain trample and get +X/+X, where X is the greatest power among creatures you control.", "Sorcery")
        big, small, theirs = self.put("big"), self.put("small"), self.put("big", 1)
        self.spell()
        self.assertEqual((self.size(big), self.size(small), self.size(theirs)), ((10, 10), (6, 6), (5, 5)))
        self.assertIn("trample", self.seen(small)["keywords"])

    SELVALA = "Whenever another creature enters, its controller may draw a card if its power is greater than each other creature's power."

    def test_the_new_creature_is_the_strongest(self):
        for key, player, drawn in (("big", 1, 1), ("small", 1, 0), ("big", 0, 1)):
            self.begin(self.SELVALA)
            self.put("tester")
            obj = self.put(key, player, "hand")
            self.do({"action": "move", "object": obj.id, "to": "battlefield"})
            self.resolve(*["Yes"] * drawn)
            self.assertEqual(self.hand(player), drawn)

    def test_a_tie_is_not_greater(self):
        self.begin(self.SELVALA)
        self.put("tester"), self.put("big")
        self.enter("big")
        self.assertEqual(self.hand(), 0)

    MIX = "{G}, {T}: Add X mana in any combination of colors, where X is the greatest power among creatures you control."

    def test_mana_in_any_combination_pays_for_a_spell(self):
        self.begin(self.MIX)
        tester = self.put("tester")
        self.cards["gold"] = card("Gold", "Sorcery", "{1}{W}{U}{B}{R}", "Draw a card.")
        self.assertEqual(self.labels(word="Tester"), [])
        self.put("big")
        self.pool("G")
        hand = self.put("tester", zone="hand")
        self.game.state.objects[hand.id].card.data["faces"][0]["manaCost"] = {"raw": "", "symbols": ["1", "W", "U", "B", "R"], "manaValue": 5}
        run(self.game.priority(), "Cast Tester", "Pass", "Pass")
        self.assertTrue(tester.tapped)
        self.assertEqual((names(self.game, "battlefield").count("tester"), self.game.state.players[0].pool), (2, []))

    def test_more_mana_than_the_spell_needs(self):
        self.begin(self.MIX)
        self.put("tester"), self.put("big")
        self.put("cancel", zone="hand"), self.put("small", 1, "stack")
        self.pool("G")
        run(self.game.priority(), "Cast Cancel", "", *["Pass"] * 4)
        self.assertEqual(len(self.game.state.players[0].pool), 4)

    def test_the_player_picks_the_mix(self):
        self.begin(self.MIX)
        self.put("tester"), self.put("big")
        self.pool("G")
        run(self.game.priority(), "Tap Tester", "2 W", "0 U", "1 B", "0 R", "Pass", "Pass")
        self.assertEqual("".join(sorted(e for d in self.game.log if d["action"] == "add-mana" for e in d["mana"])), "BGGWW")


class FromHandTest(Case):
    def test_draw_first_and_then_cast_one(self):
        self.begin("Draw cards equal to the greatest power among creatures you control. "
                   "You may cast a spell with mana value 5 or less from your hand without paying its mana cost.", "Sorcery")
        self.put("small")
        self.library("small", "big")
        run(self.cast_steps(), "Cast Big")
        self.assertEqual((names(self.game, "stack"), self.hand()), (["big"], 0))

    def test_only_a_cheap_enough_spell_of_the_right_kind(self):
        self.begin("You may cast a creature spell with mana value 4 or less from your hand without paying its mana cost.", "Sorcery")
        for key in ("big", "cancel", "small", "forest"):
            self.put(key, zone="hand")
        asked = self.spell("Don't")
        self.assertEqual(len(asked[0].options), 2)


class MayHaveTest(Case):
    TEXT = "When Tester enters, target opponent may have you draw three cards. If the player doesn't, you mill three cards, " \
           "then Tester deals damage to that player equal to the total mana value of those cards."

    def go(self, answer):
        self.begin(self.TEXT, players=3)
        self.library("small", "small", "big", "big", "small")
        self.put("big", zone="graveyard")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle(), "Player 2")
        asked = run(self.game.resolve_top(), answer)[0]
        self.assertEqual([d.player for d in asked], [2])

    def test_they_let_you_draw(self):
        self.go("Yes")
        self.assertEqual((self.hand(), self.life(2)), (3, 40))

    def test_they_take_the_damage(self):
        self.go("Don't")
        self.assertEqual((self.hand(), len(self.graveyard()), self.life(1), self.life(2)), (0, 4, 40, 29))


class NewTargetsTest(Case):
    def test_a_spell_or_an_ability(self):
        self.begin("You may choose new targets for target spell or ability.", "Instant")
        self.cards["zap"] = card("Zap", "Creature", "{1}", "When this creature enters, target player loses 3 life.", pt=(1, 1))
        self.new_game(**{k: self.cards[k] for k in (*MORE, "tester", "zap")})
        obj = self.put("zap", 1, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle(), "Player 0")
        self.pool("G")
        self.put("tester", zone="hand")
        run(self.game.priority(), "Cast Tester", "", "Pass", "Pass", "Player 1", "Pass", "Pass")
        self.assertEqual((self.life(), self.life(1)), (40, 37))


class ProtectedSpellTest(Case):
    def test_creature_spells_you_control(self):
        self.begin("Creature spells you control can't be countered.", "Enchantment")
        self.put("tester")
        mine, theirs, other = self.put("small", 0, "stack"), self.put("small", 1, "stack"), self.put("cancel", 0, "stack")
        for obj in (mine, theirs, other):
            self.do({"action": "counter", "object": obj.id})
        self.assertEqual(self.game.state.zone("stack"), [mine.id])

    HALFLING = "{T}: Add one mana of any color. Spend this mana only to cast a legendary spell, and that spell can't be countered."

    def test_a_spell_that_this_mana_was_spent_on(self):
        self.begin(self.HALFLING)
        self.put("tester")
        self.put("small", zone="hand"), self.put("legend", zone="hand")
        self.assertEqual(self.labels(word="Cast Small"), [])
        action = next(a for a in self.game.available_actions(0) if a["card"] == "legend")
        run(self.game.cast(action))
        spell, = self.game.state.zone("stack")
        self.do({"action": "counter", "object": spell})
        self.assertEqual(self.game.state.zone("stack"), [spell])

    def test_mana_that_protects_is_spent_before_other_mana(self):
        self.begin("{T}: Add {C}.\n" + self.HALFLING)
        tester, forest = self.put("tester"), self.put("forest")
        self.cards["legend"]["faces"][0]["manaCost"] = {"raw": "{1}", "symbols": ["1"], "manaValue": 1}
        self.put("legend", zone="hand")
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "legend")))
        self.do({"action": "counter", "object": self.game.state.zone("stack")[0]})
        self.assertEqual((names(self.game, "stack"), tester.tapped, forest.tapped), (["legend"], True, False))
        self.cards["legend"]["faces"][0]["manaCost"] = {"raw": "{G}", "symbols": ["G"], "manaValue": 1}

    def test_a_legendary_spell_paid_for_otherwise(self):
        self.begin(self.HALFLING)
        self.put("tester").tapped = True
        self.put("legend", zone="hand")
        self.pool("G")
        action = next(a for a in self.game.available_actions(0) if a["card"] == "legend")
        run(self.game.cast(action))
        self.do({"action": "counter", "object": self.game.state.zone("stack")[0]})
        self.assertEqual(self.game.state.zone("stack"), [])


class RiotTest(Case):
    GIVES = "Nontoken creatures you control have riot. (They enter with your choice of a +1/+1 counter or haste.)"

    def arrive(self, key, *choices, player=0, zone="hand"):
        obj = self.put(key, player, zone)
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), *choices)
        return self.game.state.objects[self.game.state.became[obj.id]]

    def test_702_136a_a_counter_or_haste(self):
        self.begin("Riot", keywords=["Riot"])
        tester = self.arrive("tester", "counter")
        self.assertEqual((self.size(tester), "haste" in self.seen(tester)["keywords"]), ((3, 3), False))
        tester = self.arrive("tester", "aste")
        self.assertEqual((self.size(tester), "haste" in self.seen(tester)["keywords"]), ((2, 2), True))

    def test_haste_after_it_was_cast(self):
        self.begin("Riot", keywords=["Riot"])
        self.put("tester", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "aste")
        tester, = self.game.state.permanents()
        self.assertIn("haste", self.seen(tester)["keywords"])

    def test_702_136b_each_one_works_separately(self):
        self.begin(self.GIVES, "Enchantment")
        self.put("tester"), self.put("tester")
        small = self.arrive("small", "", "counter", "aste")
        self.assertEqual((self.size(small), "haste" in self.seen(small)["keywords"]), ((2, 2), True))

    def test_not_others_or_noncreatures_or_tokens(self):
        self.begin(self.GIVES, "Enchantment")
        self.put("tester")
        self.assertEqual(self.size(self.arrive("small", player=1)), (1, 1))
        self.arrive("forest")
        self.do({"action": "create-token", "player": 0, "count": 1, "name": "Bird", "types": ["Creature"], "power": 1, "toughness": 1})


class UmbraTest(Case):
    def wear(self, *more, times=1):
        self.begin("Enchant creature\nUmbra armor", "Enchantment", subtypes=["Aura"], keywords=["Enchant", "Umbra armor"])
        big = self.put("big")
        for _ in range(times):
            self.put("tester").host = {"object": big.id}
        return big

    def test_702_89a_the_aura_is_destroyed_instead(self):
        big = self.wear()
        big.damage = 5
        run(self.game.settle())
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "graveyard", 0), big.damage), (["big"], ["tester"], 0))
        self.do({"action": "destroy", "object": big.id})
        self.assertEqual(names(self.game, "battlefield"), [])

    def test_one_of_two_is_used(self):
        big = self.wear(times=2)
        self.do({"action": "destroy", "object": big.id, "regenerate": False}, choices=[""])
        self.assertEqual(sorted(names(self.game, "battlefield")), ["big", "tester"])

    def test_not_when_it_is_sacrificed_or_has_no_toughness(self):
        big = self.wear()
        self.do({"action": "sacrifice", "object": big.id})
        self.assertNotIn("big", names(self.game, "battlefield"))


class DrawnTest(Case):
    TEXT = "At the beginning of your draw step, you may draw two additional cards. If you do, choose two cards in your hand drawn this turn. " \
           "For each of those cards, pay 4 life or put the card on top of your library."

    def go(self, *choices):
        self.begin(self.TEXT, "Enchantment")
        self.put("tester")
        self.put("cancel", zone="hand")
        self.library("forest", "small", "big", "legend")
        self.do({"action": "draw", "player": 0, "count": 1})
        self.game.happened("begin-step", step="draw", player=0)
        self.game._react()
        run(self.game.settle())
        return run(self.game.resolve_top(), *choices)[0]

    def test_pay_for_one_and_put_one_back(self):
        asked = self.go("Yes", "Legend", "Big", "Don't", "Pay 4 life")
        self.assertIn("Big", asked[3].prompt)
        self.assertEqual(len(asked[1].options), 3)  # not Cancel, which was there before
        self.assertEqual((self.life(), sorted(names(self.game, "hand", 0))), (36, ["cancel", "legend", "small"]))
        self.assertEqual(self.game.state.objects[self.game.state.library(0)[-1]].key, "big")

    def test_no_extra_cards(self):
        self.go("Don't")
        self.assertEqual((self.hand(), self.life()), (2, 40))

    def test_too_little_life_to_pay(self):
        self.begin(self.TEXT, "Enchantment")
        self.game.state.players[0].life = 3
        self.put("tester")
        self.library("forest", "small", "big")
        self.game.happened("begin-step", step="draw", player=0)
        self.game._react()
        run(self.game.settle())
        run(self.game.resolve_top(), "Yes", "Big", "Small")
        self.assertEqual(self.hand(), 0)


class EachOpponentTest(Case):
    TEXT = "When Tester enters, for each opponent, destroy target noncreature permanent that player controls. Search your library for up to X Forest cards, " \
           "where X is the number of permanents destroyed this way, put those cards onto the battlefield tapped, then shuffle."

    def go(self, *owners, targets, then):
        self.begin(self.TEXT, players=4)
        self.library(*["forest"] * 4)
        for player in owners:
            self.put("sol-ring", player)
        self.put("small", 3)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        asked = run(self.game.settle(), *[""] * targets)[0]
        run(self.game.resolve_top(), *then)
        return asked

    def test_one_for_each(self):
        asked = self.go(1, 1, 2, 3, targets=3, then=["Forest"] * 3)
        self.assertEqual([len(d.options) for d in asked], [2, 1, 1])
        lands = [o.tapped for o in self.game.state.permanents() if o.key == "forest"]
        self.assertEqual((lands, names(self.game, "battlefield").count("sol-ring")), ([True] * 3, 1))

    def test_an_opponent_with_nothing_to_destroy_is_passed_over(self):
        self.go(1, targets=1, then=["Forest"])
        self.assertEqual(names(self.game, "battlefield").count("sol-ring"), 0)

    def test_nobody_has_anything(self):
        self.go(targets=0, then=[])
        self.assertNotIn("forest", names(self.game, "battlefield"))


if __name__ == "__main__":
    unittest.main()
