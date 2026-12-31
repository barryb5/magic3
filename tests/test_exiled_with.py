"""The mana spent on a permanent, and the cards that it exiled (rule 607.2a)."""
import unittest

from tests.test_engine import card, names, run
from tests.test_exiled_cards import Exiled

EXILE = "When Tester enters, each player exiles the top X cards of their library, where X is the amount of mana spent to cast Tester."
CAST = "Whenever Tester attacks, you may cast an instant or sorcery spell from among cards exiled with Tester without paying its mana cost."


class Case(Exiled):
    def begin(self, text=f"{EXILE}\n{CAST}", players=2, cost="{G}", **extra):
        self.new_game(players, tester=card("Tester", "Creature", cost, text, pt=(2, 2)), big=card("Big", "Creature", "{5}", "", pt=(5, 5)), **extra)

    def cast_tester(self, mana, leaves=False, zone="hand"):
        if zone == "hand":
            self.put("tester", zone="hand")
        self.pool(mana)
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "tester")))
        run(self.game.resolve_top())
        run(self.game.settle())
        tester = next(o for o in self.game.state.permanents() if o.key == "tester")
        if leaves:
            self.do({"action": "destroy", "object": tester.id})
        run(self.game.resolve_top())
        return tester

    def attack(self, tester, *choices):
        self.game.happened("attack", object=tester.id, player=0, card="tester")
        self.game._react()
        run(self.game.settle())
        return run(self.game.resolve_top(), *choices)[0]


class ManaSpentTest(Case):
    def test_each_player_exiles_that_many(self):
        self.begin(cost="{1}{G}", players=3)
        for player in range(3):
            self.library(*["forest"] * 5, player=player)
        self.cast_tester("GG")
        self.assertEqual([len(self.game.state.library(p)) for p in range(3)], [3, 3, 3])

    def test_a_library_with_fewer_cards(self):
        self.begin(cost="{1}{G}")
        self.library("forest"), self.library("forest", "forest", "forest", player=1)
        self.cast_tester("GG")
        self.assertEqual([len(self.game.state.library(p)) for p in range(2)], [0, 1])
        self.assertFalse(self.game.state.players[0].lost)

    def test_903_8_commander_tax_counts(self):
        self.begin(cost="{1}{G}")
        self.library(*["forest"] * 5)
        tester = self.game.state.add_card(0, "tester", self.cards["tester"], "command", commander=True)
        self.game.state.players[0].commander_casts[tester.card.id] = 1
        self.cast_tester("GGGG", zone="command")
        self.assertEqual(len(self.game.state.library(0)), 1)

    def test_nothing_was_spent_if_it_was_not_cast(self):
        self.begin()
        self.library(*["forest"] * 5)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        self.resolve()
        self.assertEqual(len(self.game.state.library(0)), 5)

    def test_400_7d_it_has_left_before_the_ability_resolves(self):
        self.begin(cost="{1}{G}")
        self.library(*["forest"] * 5)
        self.cast_tester("GG", leaves=True)
        self.assertEqual(len(self.game.state.library(0)), 3)

    def test_707_10_no_mana_was_spent_on_a_copy(self):
        self.begin(cost="{1}{G}")
        self.library(*["forest"] * 5)
        self.put("tester", zone="hand")
        self.pool("GG")
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == "tester")))
        self.do({"action": "copy", "object": self.game.state.zone("stack")[0], "player": 0})
        run(self.game.resolve_top())
        run(self.game.settle())
        self.resolve()
        self.assertEqual((names(self.game, "battlefield"), len(self.game.state.library(0))), (["tester"], 5))

    def test_a_set_number_and_one_player(self):
        self.begin("When Tester enters, exile the top two cards of your library.")
        self.library(*["forest"] * 5), self.library(*["forest"] * 5, player=1)
        self.cast_tester("G")
        self.assertEqual([len(self.game.state.library(p)) for p in range(2)], [3, 5])


class ExiledWithTest(Case):
    def ready(self, *mine, theirs=()):
        self.begin(cost="{1}{G}")
        self.library("forest", *mine), self.library("forest", *theirs, player=1)
        return self.cast_tester("GG")

    def test_anyones_instant_or_sorcery_for_free(self):
        tester = self.ready("big", "forest", theirs=["big", "lightning-bolt"])
        asked = self.attack(tester, "Cast Lightning Bolt", "Player 1")
        self.assertEqual([o.label.strip() for o in asked[0].options], ["Cast Lightning Bolt for free", "Don't cast"])
        run(self.game.resolve_top())
        self.assertEqual((self.life(1), names(self.game, "graveyard", 1)), (37, ["lightning-bolt"]))

    def test_one_each_time_and_the_rest_stay(self):
        tester = self.ready("lightning-bolt", "lightning-bolt", theirs=["big", "big"])
        self.assertEqual(len(self.attack(tester, "Cast Lightning Bolt", "Player 1")), 2)
        run(self.game.resolve_top())
        self.assertEqual(len(self.attack(tester, "Cast Lightning Bolt", "Player 1")[0].options), 2)
        run(self.game.resolve_top())
        self.assertEqual(self.attack(tester), [])

    def test_it_may_be_left_there(self):
        tester = self.ready("big", "lightning-bolt", theirs=["big", "big"])
        self.attack(tester, "Don't")
        self.assertEqual(names(self.game, "exile").count("lightning-bolt"), 1)

    def test_not_from_hand_when_it_exiled_nothing_to_cast(self):
        tester = self.ready("big", "big", theirs=["big", "big"])
        self.put("lightning-bolt", zone="hand")
        self.assertEqual(self.attack(tester), [])

    def test_not_what_something_else_exiled(self):
        tester = self.ready("big", "big", theirs=["big", "big"])
        self.put("lightning-bolt", zone="exile")
        self.assertEqual(self.attack(tester), [])

    def test_400_7_a_new_object_did_not_exile_them(self):
        tester = self.ready("big", "lightning-bolt", theirs=["big", "big"])
        self.do({"action": "move", "object": tester.id, "to": "exile"})
        again = self.put("tester")
        self.assertEqual(self.attack(again), [])

    def test_607_2a_refused_if_another_ability_exiles(self):
        self.refuses(f"When Tester enters, exile target creature.\n{CAST}")
        self.refuses(f"{EXILE}\nWhen Tester dies, exile target creature.\n{CAST}")
        self.refuses(CAST)


if __name__ == "__main__":
    unittest.main()
