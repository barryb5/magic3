"""Partner and its variants (rule 702.124): pairs of commanders, and what the abilities do in a game."""
import unittest

from magic3.importer.deck import check_deck
from tests.test_engine import card, names, run
from tests.test_parser import parse
from tests.test_wordings import Wordings


def leader(name, text, types="Creature", subtypes=(), supertypes=("Legendary",)):
    return {**card(name, types, "{G}", text, pt=(2, 2), supertypes=supertypes, subtypes=subtypes), "commanderLegality": "legal"}


class PairTest(unittest.TestCase):
    def pairs(self, *commanders):
        """Whether these two may be commanders together."""
        cards = {str(n): one for n, one in enumerate(commanders)}
        cards["rats"] = {**card("Rats", "Creature", text="A deck can have any number of cards named Rats."), "commanderLegality": "legal"}
        return check_deck({"cards": cards, "commanders": ["0", "1"], "main": [{"card": "rats", "count": 98}]}) == []

    def test_702_124h_both_have_partner(self):
        self.assertTrue(self.pairs(leader("A", "Partner (Both.)"), leader("B", "Flying\nPartner")))
        self.assertFalse(self.pairs(leader("A", "Partner (Both.)"), leader("B", "")))
        self.assertFalse(self.pairs(leader("A", "Partner"), leader("B", "Partner", supertypes=())))

    def test_702_124i_the_same_words_after_the_dash(self):
        self.assertTrue(self.pairs(leader("A", "Partner—Survivors (Both.)"), leader("B", "Partner—Survivors")))
        self.assertFalse(self.pairs(leader("A", "Partner—Survivors"), leader("B", "Partner—Friends forever")))
        self.assertFalse(self.pairs(leader("A", "Partner—Survivors"), leader("B", "Partner")))

    def test_702_124j_each_names_the_other(self):
        self.assertTrue(self.pairs(leader("A", "Partner with B, the Bold (When.)"), leader("B, the Bold", "Partner with A")))
        self.assertFalse(self.pairs(leader("A", "Partner with B"), leader("B", "")))
        self.assertFalse(self.pairs(leader("A", "Partner with B"), leader("B", "Partner")))
        self.assertFalse(self.pairs(leader("A", "Partner with B"), leader("B", "Partner with C")))

    def test_702_124k_a_legendary_background_enchantment(self):
        one = leader("A", "Choose a Background")
        self.assertTrue(self.pairs(one, leader("B", "", "Enchantment", ["Background"])))
        self.assertFalse(self.pairs(one, leader("B", "", "Enchantment", ["Background"], supertypes=())))
        self.assertFalse(self.pairs(leader("A", "Partner"), leader("B", "", "Enchantment", ["Background"])))

    def test_702_124m_a_time_lord_doctor_and_nothing_else(self):
        one = leader("A", "Doctor's companion")
        self.assertTrue(self.pairs(one, leader("B", "", subtypes=["Time Lord", "Doctor"])))
        self.assertFalse(self.pairs(one, leader("B", "", subtypes=["Time Lord", "Doctor", "Human"])))
        self.assertFalse(self.pairs(one, leader("B", "", subtypes=["Time Lord", "Doctor"], supertypes=())))
        self.assertFalse(self.pairs(one, leader("B", "", "Enchantment", subtypes=["Time Lord", "Doctor"])))

    def test_702_124g_any_one_of_several_abilities(self):
        both = leader("A", "Partner with C\nChoose a Background\nDoctor's companion")
        self.assertTrue(self.pairs(both, leader("B", "", "Enchantment", ["Background"])))
        self.assertTrue(self.pairs(leader("B", "", subtypes=["Time Lord", "Doctor"]), both))
        self.assertTrue(self.pairs(both, leader("C", "Partner with A")))


class PartnerTest(Wordings):
    def test_702_124a_most_partner_abilities_do_nothing_in_a_game(self):
        for text in ("Partner", "Partner—Friends forever", "Partner—Father & son", "Choose a Background", "Doctor's companion"):
            self.assertEqual(parse(f"{text} (You can have two commanders.)").problems, [], text)

    def partners(self, name="Tester Other"):
        self.new_game(tester=card("Tester Friend", "Creature", "{G}", f"Partner with {name} (When this creature enters, target player may.)",
                                  pt=(1, 1), supertypes=["Legendary"]),
                      other=card(name, "Creature", "{G}", pt=(1, 1), supertypes=["Legendary"]))

    def arrive(self, *choices):
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle(), *choices[:1])
        return run(self.game.resolve_top(), *choices[1:])

    def test_702_124j_a_player_may_find_the_named_card(self):
        for name in ("Tester Other", "Friend, the Other"):  # which share a word with its own name
            self.partners(name)
            self.put("other", zone="library")
            self.arrive("Player 0", "Yes", name)
            self.assertEqual(names(self.game, "hand", 0), ["other"])

    def test_702_124j_another_player_may_too(self):
        self.partners()
        self.put("other", 1, "library")
        self.arrive("Player 1", "Yes", "Tester Other")
        self.assertEqual((names(self.game, "hand", 0), names(self.game, "hand", 1)), ([], ["other"]))

    def test_702_124j_they_may_decline_or_find_nothing(self):
        for choices in (("Don't",), ("Yes", "Find nothing")):
            self.partners()
            self.put("other", zone="library")
            self.arrive("Player 0", *choices)
            self.assertEqual(self.hand(), 0)

    def test_searching_for_a_card_by_name(self):
        text = "Search your library for a card named Bear, the Great, reveal it, put it into your hand, then shuffle."
        self.new_game(tester=card("Tester", "Sorcery", "{G}", text), great=card("Bear, the Great", "Creature", "{G}", pt=(1, 1)))
        self.put("great", zone="library")
        self.put("bear", zone="library")
        self.cast("tester", "G", "Pass", "Pass", "Bear, the Great", passes=0)
        self.assertEqual(names(self.game, "hand", 0), ["great"])

    def test_a_background_changes_its_owners_commanders(self):
        self.new_game(tester=card("Tester", "Enchantment", "{G}", supertypes=["Legendary"], subtypes=["Background"],
                                  text='Commander creatures you own have "Whenever this creature attacks, you gain 2 life."'))
        self.put("tester")
        bear, boss = self.put("bear"), self.game.state.add_card(0, "bear", self.cards["bear"], "battlefield", commander=True)
        for obj in (bear, boss):
            self.game.nap()
            self.game.happened("attack", object=obj.id, card="bear", by=0)
            self.game._react()
        run(self.game.settle())
        run(self.game.resolve_top())
        self.assertEqual((self.life(), self.game.state.zone("stack")), (42, []))

    def test_a_background_that_makes_them_bigger(self):
        self.new_game(tester=card("Tester", "Enchantment", "{G}", subtypes=["Background"],
                                  text="Commander creatures you own get +3/+3 and have flying."))
        self.put("tester")
        mine, theirs = [self.game.state.add_card(p, "bear", self.cards["bear"], "battlefield", commander=True) for p in (0, 1)]
        self.assertEqual((self.size(mine), self.size(theirs)), ((5, 5), (2, 2)))
        mine.controller = 1
        self.assertEqual(self.size(mine), (5, 5))

    def test_702_124e_either_commander_is_your_commander(self):
        self.new_game(tester=card("Tester", "Instant", "{G}", "If you control your commander, you gain 3 life."))
        self.game.state.add_card(0, "bear", self.cards["bear"], "command", commander=True)
        self.game.state.add_card(0, "llanowar-elves", self.cards["llanowar-elves"], "battlefield", commander=True)
        self.cast("tester", "G")
        self.assertEqual(self.life(), 43)
