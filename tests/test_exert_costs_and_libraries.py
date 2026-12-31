"""Exerting as a cost, mana that helps what it is spent on, a choice of two costs, and swapping cards with a library."""
import unittest

from tests.test_engine import card, names, run
from tests.test_other_libraries import Case


class Mana(Case):
    def take(self, *ability_words):
        """The Tester's mana ability that has this as part of its label."""
        return next(a for a in self.game.available_actions(0) if a["action"] == "mana" and a["card"] == "tester" and all(w in a for w in ability_words))

    def cast_card(self, key, zone="hand", commander=False):
        if commander:
            obj = self.game.state.add_card(0, key, self.cards[key], zone, commander=True)
            self.game.state.players[0].commander_casts[obj.card.id] = commander - 1
        else:
            self.put(key, zone=zone)
        run(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == self.cards[key]["name"].lower())))
        run(self.game.resolve_top())
        return next(o for o in self.game.state.permanents() if o.key == self.cards[key]["name"].lower())


class ExertTest(Mana):
    TEXT = "{T}: Add {R}.\n{R}, {T}, Exert this land: Add {R}{R}. If any of that mana is spent on a creature spell, it gains haste until end of turn."

    def begin(self, **more):
        super().begin(self.TEXT, "Land", cost=None)
        land = self.put("tester")
        self.pool("R")
        run(self.game._take_action(self.take("exert")))
        return land

    def test_701_39_it_stays_tapped(self):
        land = self.begin()
        self.assertEqual((self.game.state.players[0].pool, land.tapped), (["R", "R"], True))
        self.game.state.step = "untap"
        self.do({"action": "untap", "object": land.id})
        self.assertTrue(land.tapped)
        for player in (0,):
            self.game.happened("begin-step", step="upkeep", player=player)
            self.game._react()
        self.do({"action": "untap", "object": land.id})
        self.assertFalse(land.tapped)

    def test_the_creature_has_haste_this_turn(self):
        self.begin()
        small = self.cast_card("wizard")
        self.assertIn("haste", self.seen(small)["keywords"])
        self.do({"action": "end-turn"})
        self.assertNotIn("haste", self.seen(small)["keywords"])

    def test_other_mana_gives_none(self):
        super().begin(self.TEXT, "Land", cost=None)
        self.put("tester")
        self.pool("RR")
        self.assertNotIn("haste", self.seen(self.cast_card("wizard"))["keywords"])

    def test_it_is_used_last_when_paying(self):
        super().begin(self.TEXT, "Land", cost=None)
        lands = [self.put("tester"), self.put("tester")]
        self.cast_card("wizard")
        self.assertFalse([e for e in self.game.log if e["action"] == "exert"])
        self.assertTrue(all(land.tapped for land in lands))


class CommanderManaTest(Mana):
    TEXT = ("{T}: Add {C}.\n{1}, {T}: Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, "
            "it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.")

    def make(self):
        self.begin(self.TEXT, "Land", cost=None)
        self.put("tester")
        self.pool("C")
        run(self.game._take_action(self.take("cost")), "G")
        self.assertEqual(self.game.state.players[0].pool, ["G"])

    def test_903_counters_for_each_time_it_was_cast(self):
        self.make()
        self.game.state.players[0].pool += ["C"] * 5
        self.assertEqual(self.cast_card("wizard", "command", commander=3).counters["+1/+1"], 3)

    def test_not_for_another_creature(self):
        self.make()
        self.game.state.players[0].pool += ["C"]
        self.assertEqual(self.cast_card("wizard").counters["+1/+1"], 0)

    def test_not_with_other_mana(self):
        self.begin(self.TEXT, "Land", cost=None)
        self.put("tester")
        self.pool("GG")
        self.assertEqual(self.cast_card("wizard", "command", commander=1).counters["+1/+1"], 0)


class TwoCostsTest(Case):
    def test_118_either_cost(self):
        self.begin("{3}, {T} or {U}, {T}: Return target creature to its owner's hand unless its controller pays {1}.", "Artifact", cost="{3}")
        tester = self.put("tester")
        self.put("small", 1)
        for mana, many in (("", 0), ("U", 1), ("CCC", 1), ("UCC", 2)):
            self.pool(mana)
            self.assertEqual(len([a for a in self.game.available_actions(0) if a["action"] == "activate"]), many, mana)
        self.pool("U")
        run(self.game._take_action(next(a for a in self.game.available_actions(0) if a["action"] == "activate")), "Small")
        self.finish()
        self.assertEqual((tester.tapped, names(self.game, "hand", 1)), (True, ["small"]))


    def test_118_12a_its_controller_is_that_of_the_target(self):
        for paid, after in (("Pay", []), ("Don't", ["small"])):
            self.begin("{1}, {T}: Return target creature to its owner's hand unless its controller pays {1}.", "Artifact", cost="{3}")
            self.put("tester"), self.put("small", 1), self.lands(1, 1)
            self.pool("C")
            run(self.game._take_action(next(a for a in self.game.available_actions(0) if a["action"] == "activate")), "Small")
            asked = self.finish(paid)
            self.assertEqual((asked[0].player, names(self.game, "hand", 1)), (1, after))


class SwapTest(Case):
    TEXT = ("{1}, {T}: Exile any number of cards from your hand face down. Put that many cards from the top of your library into your hand. "
            "Then look at the exiled cards and put them on top of your library in any order.")

    def play(self, *choices):
        self.begin(self.TEXT, "Artifact", cost="{2}")
        self.put("tester")
        self.library("forest", "one", "two", "three")
        for key in ("big", "small", "wizard"):
            self.put(key, zone="hand")
        self.pool("C")
        run(self.game._take_action(next(a for a in self.game.available_actions(0) if a["action"] == "activate")))
        asked = self.finish(*choices)
        return asked, sorted(names(self.game, "hand", 0)), [self.game.state.objects[id].key for id in self.game.state.library(0)]

    def test_406_3_swap_two(self):
        asked, hand, library = self.play("Big", "Small", "No more", "Small", "Big")
        self.assertEqual((hand, library), (["three", "two", "wizard"], ["forest", "one", "small", "big"]))
        self.assertFalse(any("bottom" in o.label for d in asked for o in d.options))
        self.assertEqual([e for e in self.game.log if e["action"] == "draw-card"], [])

    def test_none(self):
        asked, hand, library = self.play("No more")
        self.assertEqual((len(asked), hand, library), (1, ["big", "small", "wizard"], ["forest", "one", "two", "three"]))


class JaceTest(Case):
    def test_put_their_top_card_on_the_bottom(self):
        for choice, after in (("One", ["one", "big", "small"]), ("Take nothing", ["big", "small", "one"])):
            self.begin("Look at the top card of target player's library. You may put that card on the bottom of that player's library.")
            self.library("big", "small", "one", player=1)
            self.on_stack(1)
            asked = self.finish(choice)
            self.assertEqual((asked[0].player, [self.game.state.objects[id].key for id in self.game.state.library(1)]), (0, after))

    def test_exile_a_library_and_shuffle_the_hand_in(self):
        self.begin("Exile all cards from target player's library, then that player shuffles their hand into their library.")
        self.library("forest", "forest", "forest", player=1), self.library("forest")
        self.put("one", 1, "hand"), self.put("two", 1, "hand"), self.put("three", 0, "hand")
        self.on_stack(1)
        self.finish()
        self.assertEqual((names(self.game, "exile"), self.hand(1), self.hand()), (["forest"] * 3, 0, 1))
        self.assertEqual(sorted(self.game.state.objects[id].key for id in self.game.state.library(1)), ["one", "two"])
        self.assertEqual([e["player"] for e in self.game.log if e["action"] == "shuffle"], [1])


if __name__ == "__main__":
    unittest.main()
