"""Rebound, triggers that work in the graveyard, villainous choices, several extra combats, and spells cast from other places."""
import unittest

from tests.test_engine import card, names, run
from tests.test_other_libraries import Case

BOLAS = card("Nicol", "Planeswalker", "{1}", "+1: Draw a card.", supertypes=["Legendary"], subtypes=["Bolas"])
BOLAS["faces"][0]["loyalty"] = {"raw": "4", "value": 4}


class ReboundTest(Case):
    def upkeep(self, *choices):
        """Goes to the next upkeep of player 0 and resolves what triggers."""
        self.game.happened("begin-step", step="upkeep", player=0)
        self.game._react()
        run(self.game.settle())
        return self.finish(*choices) if self.game.state.zone("stack") else None

    def test_702_88a_exiled_then_cast_again(self):
        self.begin("Draw a card.\nRebound", keywords=["Rebound"])
        self.library(*["forest"] * 5)
        self.cast("G")
        self.finish()
        self.assertEqual((names(self.game, "exile"), self.graveyard()), (["tester"], []))
        self.upkeep("Cast Tester")
        self.finish()
        self.assertEqual((names(self.game, "exile"), self.graveyard(), self.hand()), ([], ["tester"], 2))
        self.assertIsNone(self.upkeep())

    def test_702_88a_only_the_next_upkeep(self):
        self.begin("Draw a card.\nRebound", keywords=["Rebound"])
        self.library(*["forest"] * 5)
        self.cast("G")
        self.finish()
        self.game.happened("begin-step", step="upkeep", player=1)
        self.game._react()
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])
        self.upkeep("Don't")
        self.assertEqual(names(self.game, "exile"), ["tester"])
        self.assertIsNone(self.upkeep())

    def test_702_88a_not_if_it_was_cast_from_elsewhere_or_countered(self):
        self.begin("Draw a card.\nRebound", keywords=["Rebound"])
        self.library(*["forest"] * 5)
        self.on_stack()
        self.finish()
        self.assertEqual(self.graveyard(), ["tester"])
        self.cast("G")
        self.do({"action": "counter", "object": self.game.state.zone("stack")[0]})
        self.assertEqual(self.graveyard(), ["tester", "tester"])


class FromTheGraveyardTest(Case):
    TEXT = ("Draw a card.\nWhen you cast a Bolas planeswalker spell, exile this card from your graveyard. "
            "That planeswalker enters with an additional loyalty counter on it.")

    def play(self, where):
        self.begin(self.TEXT)
        self.cards["nicol"] = BOLAS
        self.new_game(nicol=BOLAS, tester=self.cards["tester"])
        self.put("tester", zone=where)
        self.put("nicol", zone="hand")
        self.pool("G")
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "nicol")))
        run(self.game.settle())
        while self.game.state.zone("stack"):
            self.finish()
        return next(o for o in self.game.state.permanents() if o.key == "nicol").counters["loyalty"]

    def test_113_6k_it_triggers_from_the_graveyard(self):
        self.assertEqual((self.play("graveyard"), names(self.game, "exile")), (5, ["tester"]))

    def test_113_6k_not_from_the_hand(self):
        self.assertEqual((self.play("hand"), names(self.game, "exile")), (4, []))

    def test_113_6k_a_permanent_card_in_the_graveyard(self):
        self.begin("At the beginning of your upkeep, return Tester from your graveyard to your hand.", "Creature")
        self.put("tester", zone="graveyard"), self.put("tester")
        self.game.happened("begin-step", step="upkeep", player=0)
        self.game._react()
        self.resolve()
        self.assertEqual((names(self.game, "hand", 0), self.field(), self.game.state.zone("stack")), (["tester"], ["tester"], []))


class ExileUntilTest(Case):
    def test_cast_any_number_of_those_cards(self):
        self.begin("Each opponent exiles cards from the top of their library until they exile a nonland card. "
                   "You may cast any number of spells from among those nonland cards without paying their mana costs.", players=3)
        self.library("small", "big", "forest", player=1), self.library("small", "wizard", player=2)
        self.on_stack()
        self.finish("Cast Big", "Cast Wiz")
        self.assertEqual([self.game.state.objects[id].key for id in self.game.state.zone("stack")][-2:], ["big", "wiz"])
        self.assertEqual([len(self.game.state.library(p)) for p in (1, 2)], [1, 1])


class CombatsTest(Case):
    def test_500_8_two_more_and_a_trigger_in_each(self):
        self.begin("After this main phase, there are two additional combat phases.\n"
                   "At the beginning of each combat this turn, untap all creatures that attacked this turn.")
        attacker, idle = self.put("big"), self.put("big")
        self.game.state.steps = ["begin-combat", "declare-attackers", "end-combat", "main-2"]
        self.on_stack()
        self.finish()
        self.assertEqual([str(s) for s in self.game.state.steps].count("begin-combat"), 3)
        attacker.tapped = idle.tapped = True
        self.game.happened("attack", object=attacker.id, player=0, defender=1, card="big")
        self.game._react()
        for _ in range(2):
            self.game.happened("begin-step", step="begin-combat", player=0)
            self.game._react()
            self.resolve()
            self.assertEqual((attacker.tapped, idle.tapped), (False, True))
            attacker.tapped = True


class ChoiceTest(Case):
    TEXT = ("Draw three cards. Then target opponent faces a villainous choice — They discard three cards, or you may cast a spell "
            "from your hand without paying its mana cost.")

    def play(self, *choices):
        self.begin(self.TEXT)
        self.library("one", "forest", "big")
        for _ in range(4):
            self.put("forest", 1, "hand")
        self.on_stack(1)
        return self.finish(*choices)

    def test_701_55_the_first(self):
        asked = self.play("discard three", "Forest", "Forest", "Forest")
        self.assertEqual((asked[0].player, self.hand(1), self.hand(0)), (1, 1, 3))

    def test_701_55_the_second(self):
        asked = self.play("cast a spell", "Cast Big")
        self.assertEqual((asked[0].player, asked[1].player, self.hand(1), self.hand(0)), (1, 0, 4, 2))


class ManaTest(Case):
    TEXT = "Counter target spell. If you control a Wizard, add an amount of {C} equal to the amount of mana spent to cast that spell at the beginning of your next main phase."

    def play(self, wizard, step="main-1"):
        self.begin(self.TEXT, "Instant")
        if wizard:
            self.put("wizard")
        big = self.put("big", 1, "stack")
        big.choices = {"spent": 5}
        self.on_stack(big)
        self.finish()
        self.assertEqual(self.graveyard(1), ["big"])
        self.assertEqual(self.game.state.players[0].pool, [])
        for player, step in ((1, "main-2"), (0, "upkeep"), (0, step)):
            self.game.happened("begin-step", step=step, player=player)
            self.game._react()
            run(self.game.settle())
        while self.game.state.zone("stack"):
            self.finish()
        return self.game.state.players[0].pool

    def test_603_7_mana_at_the_next_main_phase(self):
        self.assertEqual(self.play(True), ["C"] * 5)

    def test_a_second_main_phase_counts(self):
        self.assertEqual(self.play(True, "main-2"), ["C"] * 5)

    def test_without_a_wizard(self):
        self.assertEqual(self.play(False), [])


class RestOfGameTest(Case):
    def test_402_2_no_maximum_hand_size(self):
        self.begin("You have no maximum hand size for the rest of the game.")
        for player in (0, 1):
            for _ in range(9):
                self.put("forest", player, "hand")
        self.on_stack()
        self.finish()
        self.do({"action": "end-turn"})
        self.assertEqual(run(self.game._discard_to_hand_size())[0], [])
        self.game.state.active = 1
        self.assertEqual(len(run(self.game._discard_to_hand_size(), "Forest", "Forest")[0]), 2)


class TheirGraveyardTest(Case):
    TEXT = ("Target opponent mills two cards, then you may cast an instant or sorcery spell from that player's graveyard without paying "
            "its mana cost. If that spell would be put into a graveyard, exile it instead.")

    def test_cast_one_and_exile_it(self):
        self.begin(self.TEXT)
        self.library("forest", "one", "big", player=1), self.library("forest", "forest")
        self.put("sorc", 1, "graveyard"), self.put("two", zone="graveyard")
        self.on_stack(1)
        asked = self.finish("Cast One")
        self.assertEqual(sorted(o.label for o in asked[0].options)[:2], ["Cast One for free ", "Cast Sorc for free "])
        self.finish()
        self.assertEqual((names(self.game, "exile"), sorted(self.graveyard(1)), self.hand()), (["one"], ["big", "sorc"], 1))

    def test_from_your_own_without_exile(self):
        self.begin("You may cast an instant spell from your graveyard without paying its mana cost.")
        self.library("forest", "forest")
        self.put("one", zone="graveyard"), self.put("sorc", zone="graveyard"), self.put("one", 1, "graveyard")
        self.on_stack()
        self.assertEqual(len(self.finish("Cast One")[0].options), 2)
        self.finish()
        self.assertIn("one", self.graveyard())


class ExiledCopyTest(Case):
    TEXT = ("Exile target instant or sorcery card from your graveyard. Creatures you control get +X/+0 until end of turn, where X is that "
            "card's mana value. Whenever a creature you control deals combat damage to a player this turn, copy the exiled card. "
            "You may cast the copy without paying its mana cost.")

    def play(self):
        self.begin(self.TEXT)
        self.library(*["forest"] * 5)
        three = self.put("three", zone="graveyard")
        small, big = self.put("small"), self.put("big")
        self.on_stack(three)
        self.finish()
        return small, big

    def hit(self, creature, player=1):
        self.do({"action": "damage", "source": creature.id, "player": player, "amount": 1, "combat": True})
        run(self.game.settle())

    def test_707_12_a_copy_for_each_that_hits(self):
        small, big = self.play()
        self.assertEqual((self.size(small), names(self.game, "exile")), ((4, 1), ["three"]))
        self.hit(small), self.hit(big)
        self.assertEqual(len(self.game.state.zone("stack")), 2)
        self.finish("Cast Three")
        self.finish()
        run(self.game.settle())
        self.assertEqual((self.hand(), names(self.game, "exile"), self.graveyard()), (1, ["three"], ["tester"]))
        self.finish("Don't")
        run(self.game.settle())
        self.assertEqual((self.hand(), names(self.game, "exile")), (1, ["three"]))

    def test_603_7_it_ends_with_the_turn(self):
        small, _ = self.play()
        self.do({"action": "end-turn"})
        self.hit(small)
        self.assertEqual(self.game.state.zone("stack"), [])


if __name__ == "__main__":
    unittest.main()
