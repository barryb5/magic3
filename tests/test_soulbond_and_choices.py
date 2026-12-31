"""Soulbond, and permanents that have odd or even, or a number, chosen as they enter. Tokens entering tapped or with counters."""
import unittest

from tests.test_engine import card, names, run
from tests.test_other_libraries import Case

BOTH = "Soulbond\nAs long as Tester is paired with another creature, both creatures have haste."


class SoulbondTest(Case):
    def begin(self, text=BOTH, **details):
        super().begin(text, "Creature", keywords=["Soulbond"], **details)

    def haste(self):
        self.game.nap()
        return sorted(o.key for o in self.game.state.permanents() if "haste" in self.game.look(o)["keywords"])

    def test_702_95a_it_enters_with_another_there(self):
        self.begin()
        self.put("small"), self.put("big"), self.put("wizard", 1)
        asked = self.pairs("tester", "Small")
        self.assertEqual([len(d.options) for d in asked], [3])  # two creatures, or none
        self.assertEqual(self.haste(), ["small", "tester"])

    def pairs(self, key, *choices, player=0, order=()):
        """Has this enter, and resolves what triggers."""
        obj = self.put(key, player, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle(), *order)
        asked = []
        while self.game.state.zone("stack"):
            asked += self.finish(*choices)
            choices = ()
        return asked

    def test_702_95a_another_enters(self):
        self.begin()
        self.put("tester")
        self.assertEqual(self.pairs("walker") + self.pairs("small", player=1), [])
        self.assertEqual(len(self.pairs("small", "Small")), 1)
        self.assertEqual(self.haste(), ["small", "tester"])
        self.assertEqual(self.pairs("big"), [])  # it is paired already

    def test_702_95a_they_may_refuse(self):
        self.begin()
        self.put("tester")
        self.pairs("small", "No more")
        self.assertEqual(self.haste(), [])
        self.pairs("big", "Big")
        self.assertEqual(self.haste(), ["big", "tester"])

    def test_702_95e_until_one_leaves(self):
        self.begin()
        self.put("tester")
        self.pairs("small", "Small")
        self.do({"action": "destroy", "object": next(o.id for o in self.game.state.permanents() if o.key == "small")})
        self.assertEqual(self.haste(), [])
        self.pairs("big", "Big")
        self.assertEqual(self.haste(), ["big", "tester"])

    def test_702_95e_until_another_player_controls_one(self):
        self.begin()
        self.put("tester")
        self.pairs("small", "Small")
        small = next(o for o in self.game.state.permanents() if o.key == "small")
        small.controller = 1
        self.assertEqual(self.haste(), [])
        small.controller = 0
        self.assertEqual(self.haste(), [])

    def test_702_95e_until_one_is_no_longer_a_creature(self):
        self.begin()
        self.put("tester")
        self.pairs("small", "Small")
        small = next(o for o in self.game.state.permanents() if o.key == "small")
        self.game.board.post("effect", timestamp=999, duration="turn", affects=[small.id], operations={"4": {"set-types": ["Artifact"]}})
        self.assertEqual(self.haste(), [])

    def test_two_with_soulbond_pair_once(self):
        self.begin()
        self.put("tester")
        self.assertEqual(len(self.pairs("tester", "Tester", order=["soulbond"])), 1)
        self.assertEqual(self.haste(), ["tester", "tester"])

    def test_it_gives_other_things(self):
        self.begin("Soulbond\nAs long as Tester is paired with another creature, each of those creatures gets +2/+2.")
        self.put("tester")
        self.pairs("small", "Small")
        self.assertEqual({self.size(o) for o in self.game.state.permanents()}, {(4, 4), (3, 3)})


class ParityTest(Case):
    TEXT = ("As this enchantment enters, choose odd or even. (Zero is even.)\nEach creature with mana value of the chosen quality has haste.\n"
            "Each creature without mana value of the chosen quality enters tapped.")

    def begin(self, quality):
        super().begin(self.TEXT, "Enchantment")
        self.do({"action": "move", "object": self.put("tester", zone="hand").id, "to": "battlefield"}, choices=(quality,))

    def arrive(self, key, player=0):
        obj = self.put(key, player, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        new = self.game.state.objects[self.game.state.became[obj.id]]
        return "haste" in self.seen(new)["keywords"], new.tapped

    def test_odd(self):
        self.begin("odd")
        self.assertEqual([self.arrive("small"), self.arrive("wizard", 1), self.arrive("big", 1), self.arrive("walker")],
                         [(True, False), (False, True), (True, False), (False, False)])

    def test_even(self):
        self.begin("even")
        self.assertEqual([self.arrive("small"), self.arrive("wizard", 1)], [(False, True), (True, False)])

    def test_a_token_has_mana_value_zero(self):
        for quality, after in (("odd", (False, True)), ("even", (True, False))):
            self.begin(quality)
            self.do({"action": "create-token", "player": 0, "count": 1, "name": "Zombie", "types": ["Creature"], "subtypes": ["Zombie"], "power": 2, "toughness": 2})
            token = next(o for o in self.game.state.permanents() if o.card.token)
            self.assertEqual(("haste" in self.seen(token)["keywords"], token.tapped), after)

    def test_110_5b_tokens_of_opponents_enter_tapped(self):
        Case.begin(self, "Creatures your opponents control enter tapped.", "Enchantment")
        self.put("tester")
        for player in (0, 1):
            self.do({"action": "create-token", "player": player, "count": 2, "name": "Zombie", "types": ["Creature"], "subtypes": ["Zombie"], "power": 2, "toughness": 2})
        self.assertEqual([(o.controller, o.tapped) for o in self.game.state.permanents() if o.card.token], [(0, False)] * 2 + [(1, True)] * 2)

    def test_111_10_a_token_copy_enters_with_its_counters(self):
        Case.begin(self, "Tester enters tapped.\nTester enters with two +1/+1 counters on it.", "Creature")
        tester = self.put("tester")
        self.do({"action": "create-token", "player": 0, "count": 1, "copy": tester.id}, choices=("enters-tapped",))
        token = next(o for o in self.game.state.permanents() if o.card.token)
        self.assertEqual((token.tapped, token.counters["+1/+1"]), (True, 2))


class NumberTest(Case):
    TEXT = ("As Tester enters, choose a number between 1 and 10.\nWhenever an opponent casts a spell with mana value, power, or toughness equal "
            "to the chosen number, that player loses 2 life and you draw a card.")

    def begin(self, number):
        self.new_game(tester=card("Tester", "Creature", "{4}", self.TEXT, pt=(3, 4)), odd=card("Odd", "Creature", "{1}", "", pt=(2, 3)),
                      three=card("Three", "Instant", "{3}", "Draw a card."))
        self.library(*["forest"] * 5)
        self.do({"action": "move", "object": self.put("tester", zone="hand").id, "to": "battlefield"}, choices=(number,))

    def cast_one(self, key, player=1):
        self.put(key, player, "hand")
        self.pool("CCC", player)
        self.game.state.active = player
        run(self.game.cast(next(a for a in self.game.available_actions(player) if a["card"] == key)))
        before = self.life(1), self.hand()
        if len(self.game.state.zone("stack")) == 2 or (run(self.game.settle()), len(self.game.state.zone("stack")) == 2)[1]:
            self.finish()
        return before[0] - self.life(1), self.hand() - before[1]

    def test_the_numbers_offered(self):
        self.new_game(tester=card("Tester", "Creature", "{4}", self.TEXT, pt=(3, 4)))
        obj = self.put("tester", zone="hand")
        asked = run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), "10")[0]
        self.assertEqual([o.label for o in asked[0].options], [str(n) for n in range(1, 11)])

    def test_mana_value_power_or_toughness(self):
        for number, key, player, hit in (("1", "odd", 1, True), ("2", "odd", 1, True), ("3", "odd", 1, True), ("4", "odd", 1, False), ("3", "three", 1, True),
                                         ("2", "three", 1, False), ("1", "odd", 0, False)):
            self.begin(number)
            self.assertEqual(self.cast_one(key, player), (2, 1) if hit else (0, 0), (number, key, player))


if __name__ == "__main__":
    unittest.main()
