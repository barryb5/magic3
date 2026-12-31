"""Excess damage (rule 120.10) and discover (rule 701.57)."""
from tests.test_engine import card, names
from tests.test_shared_wordings import SharedCase


class ExcessDamageTest(SharedCase):
    HIT = ("Target creature you control deals damage equal to its power to another target creature. "
           "If excess damage was dealt this way, you gain X life, where X is that excess damage.")

    def hit(self, victim, player=1, **with_):
        big = self.put("big")
        self.cast("tester", "G", f"#{big.id}", f"#{victim.id}")
        return self.game.state.players[0].life - 40

    def test_120_10_what_is_more_than_lethal(self):
        self.new(self.HIT)
        self.assertEqual(self.hit(self.put("small", 1)), 3)

    def test_120_4a_damage_already_marked_counts(self):
        self.new(self.HIT)
        victim = self.put("big", 1)
        victim.damage = 1
        self.assertEqual(self.hit(victim), 1)

    def test_none_if_it_is_just_lethal(self):
        self.new(self.HIT)
        self.assertEqual(self.hit(self.put("big", 1)), 0)

    def test_702_2c_with_deathtouch_all_but_one_is_excess(self):
        self.new(self.HIT)
        victim = self.put("big", 1)
        big = self.put("big")
        self.game.board.post("effect", timestamp=1, duration="always", affects=[big.id], operations={"6": {"add-keywords": ["deathtouch"]}})
        self.cast("tester", "G", f"#{big.id}", f"#{victim.id}")
        self.assertEqual(self.game.state.players[0].life, 43)

    def test_120_10_more_than_a_planeswalkers_loyalty(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", self.HIT.replace("target creature. If", "target planeswalker. If")),
                      big=card("Big", "Creature", "{G}", pt=(4, 4)), walker=card("Walker", "Planeswalker", "{G}"))
        walker = self.put("walker", 1)
        walker.counters["loyalty"] = 1
        self.assertEqual(self.hit(walker), 3)


class DiscoverTest(SharedCase):
    def library(self, *keys):
        """These cards on top of the library, the first on top."""
        self.game.state.library(0).clear()
        for key in reversed(keys):
            self.put(key, zone="library")

    def hand(self):
        return names(self.game, "hand", 0)

    def test_701_57a_casts_the_first_cheap_enough_nonland_card(self):
        self.new("Discover 2.", cost="{G}")
        self.library("forest", "idol", "bear", "small")
        self.play(then=["Cast Bear", "Pass", "Pass"])
        self.assertIn("bear", names(self.game, "battlefield"))
        self.assertEqual(sorted(names(self.game, "library", 0)), ["forest", "idol", "small"])
        self.assertEqual(names(self.game, "library", 0)[-1], "small")
        self.assertEqual(names(self.game, "exile"), [])

    def test_701_57a_or_puts_it_into_hand(self):
        self.new("Discover 2.")
        self.library("forest", "bear", "small")
        self.play(then=["Don't cast"])
        self.assertEqual((self.hand(), sorted(names(self.game, "library", 0))), (["bear"], ["forest", "small"]))

    def test_701_57a_not_a_side_that_costs_more(self):
        self.new("Discover 2.")
        both = card("Low", "Creature", "{G}", pt=(1, 1), layout="modal_dfc")
        both["faces"] += card("High", "Creature", "{6}", pt=(6, 6))["faces"]
        self.new_game(tester=self.cards["tester"], low=both)
        self.library("low")
        asked = [d for d in self.play(then=["Don't cast"]) if d.kind == "cast"]
        self.assertEqual([o.label for o in asked[0].options], ["Cast Low for free ", "Don't cast"])

    def test_with_excess_damage(self):
        self.new("Target creature you control deals damage equal to its power to another target creature. "
                 "If excess damage was dealt this way, discover X, where X is that excess damage.")
        big, small = self.put("big"), self.put("small", 1)
        self.library("bear")
        self.play(f"#{big.id}", f"#{small.id}", then=["Don't cast"])
        self.assertEqual(self.hand(), ["bear"])
