"""Role tokens: Auras that an effect creates already attached to a creature. Most tests name the rule they cover."""
import unittest

from magic3.engine import combat
from tests.test_engine import card, run
from tests.test_parser import ParserGame, parse


class RoleTest(ParserGame):
    def setUp(self):
        self.start()

    def start(self, role="Monster", text="Create a {} Role token attached to target creature.", **extra):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", text.format(role)), **extra)
        self.bear = self.put("bear")

    def give(self, role, host=None, player=0):
        """A Role made by this player's spell."""
        host = host or self.bear
        self.do({"action": "create-token", "player": player, "name": role, "types": ["Enchantment"], "subtypes": ["Aura", "Role"],
                 "host": host.id})
        run(self.game.settle())

    def roles(self, host=None):
        host = host or self.bear
        return [(o.key, o.controller) for o in self.game.state.permanents() if o.host == {"object": host.id}]

    def attack(self):
        self.game.state.step = "declare-attackers"
        run(combat.declare_attackers(self.game), "Bear")

    def test_a_spell_creates_one_attached_to_its_target(self):
        self.cast("tester", "G", f"#{self.bear.id}")
        self.assertEqual(self.roles(), [("monster", 0)])
        role = self.game.state.permanents()[-1]
        seen = self.seen(role)
        self.assertEqual((seen["types"], seen["subtypes"], role.card.token), (["Enchantment"], ["Aura", "Role"], True))

    def test_every_role_can_be_read(self):
        for role in ("Cursed", "Monster", "Royal", "Sorcerer", "Virtuous", "Wicked", "Young Hero"):
            self.start(role)
            self.cast("tester", "G", f"#{self.bear.id}")
            self.assertEqual(self.roles(), [(role.lower().replace(" ", "-"), 0)])
        self.assertIsNone(parse("Create a Silly Role token attached to target creature.", "Sorcery").clips)

    def test_704_5z_a_newer_role_replaces_an_older_one(self):
        self.give("Monster"), self.give("Royal")
        self.assertEqual(self.roles(), [("royal", 0)])

    def test_704_5z_but_not_one_that_another_player_controls(self):
        self.give("Monster"), self.give("Royal", player=1)
        self.assertEqual(self.roles(), [("monster", 0), ("royal", 1)])
        self.give("Cursed", player=1)
        self.assertEqual(self.roles(), [("monster", 0), ("cursed", 1)])

    def test_704_5z_nor_one_on_another_creature(self):
        other = self.put("bear")
        self.give("Monster"), self.give("Royal", other)
        self.assertEqual((self.roles(), self.roles(other)), ([("monster", 0)], [("royal", 0)]))

    def test_it_is_not_created_where_it_cannot_go(self):
        self.give("Monster", self.put("forest"))
        self.do({"action": "destroy", "object": self.bear.id})
        self.give("Monster", self.bear)
        self.assertEqual(self.tokens(), [])
        self.assertFalse([e for e in self.game.log if e["action"] == "attach"])

    def test_it_goes_when_the_creature_does(self):
        self.give("Monster")
        self.do({"action": "destroy", "object": self.bear.id})
        run(self.game.settle())
        self.assertEqual(self.tokens(), [])

    def test_monster(self):
        self.give("Monster")
        self.assertEqual((self.size(self.bear), "trample" in self.seen(self.bear)["keywords"]), ((3, 3), True))

    def test_cursed(self):
        self.bear.counters["+1/+1"] = 1
        self.give("Cursed")
        self.assertEqual(self.size(self.bear), (2, 2))

    def test_royal(self):
        self.give("Royal")
        self.assertEqual((self.size(self.bear), "ward-1" in self.seen(self.bear)["keywords"]), ((3, 3), True))

    def test_virtuous_counts_its_controllers_enchantments(self):
        self.give("Virtuous")
        self.assertEqual(self.size(self.bear), (3, 3))  # itself
        self.start(other=card("Other", "Enchantment", "{G}"))
        self.put("other"), self.put("other", 1), self.put("other", 1)
        self.give("Virtuous")
        self.assertEqual(self.size(self.bear), (4, 4))
        self.give("Virtuous", player=1)  # which counts three
        self.assertEqual(self.size(self.bear), (7, 7))

    def test_wicked(self):
        self.new_game(3)
        self.bear = self.put("bear")
        self.give("Wicked", player=1)
        self.assertEqual(self.size(self.bear), (3, 3))
        self.do({"action": "destroy", "object": self.bear.id})
        self.resolve()
        self.assertEqual([self.life(p) for p in range(3)], [39, 40, 39])

    def test_sorcerer(self):
        self.give("Sorcerer", player=1)
        self.assertEqual(self.size(self.bear), (3, 3))
        self.attack()
        run(self.game.settle())
        asked, _ = run(self.game.resolve_top(), "Keep")
        self.assertEqual((asked[0].kind, asked[0].player), ("scry", 0))  # the creature has the ability, so its controller scries

    def test_two_sorcerers(self):
        self.give("Sorcerer"), self.give("Sorcerer", player=1)
        self.attack()
        run(self.game.settle(), "sorcerer")
        self.assertEqual(len(self.game.state.zone("stack")), 2)

    def test_young_hero(self):
        self.give("Young Hero")
        self.attack()
        self.resolve()
        self.assertEqual(self.size(self.bear), (3, 3))

    def test_young_hero_with_too_much_toughness(self):
        self.give("Young Hero")
        self.bear.counters["+1/+1"] = 2
        self.attack()
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_young_hero_is_checked_again(self):  # rule 603.4
        self.give("Young Hero")
        self.attack()
        run(self.game.settle())
        self.bear.counters["+1/+1"] = 2
        run(self.game.resolve_top())
        self.assertEqual(self.size(self.bear), (4, 4))


class RoleWordingTest(ParserGame):
    """What cards say about where a Role goes."""

    def attached(self):
        return {o.key: o.host["object"] for o in self.game.state.permanents() if o.host}

    def test_to_itself(self):
        self.custom("When this creature enters, create a Cursed Role token attached to it.", "Creature", pt=(3, 3))
        tester = self.enter("tester")
        self.assertEqual((self.attached(), self.size(tester)), ({"cursed": tester.id}, (1, 1)))

    def test_to_the_creature_just_mentioned(self):
        for it in ("it", "that creature"):
            self.custom(f"Target creature gets +2/+0 until end of turn. Create a Monster Role token attached to {it}.")
            bear = self.put("bear")
            self.cast("tester", "G", f"#{bear.id}")
            self.assertEqual((self.attached(), self.size(bear)), ({"monster": bear.id}, (5, 3)))

    def test_to_up_to_one_target(self):
        self.custom("Draw a card. Create a Wicked Role token attached to up to one target creature you control.")
        self.put("bear")
        self.cast("tester", "G", "No target")
        self.assertEqual((self.attached(), self.hand()), ({}, 1))

    def test_to_what_a_spell_returns(self):
        self.custom("Return target creature card with mana value 3 or less from your graveyard to the battlefield. "
                    "Create a Young Hero Role token attached to it.")
        self.put("bear", zone="graveyard")
        self.cast("tester", "G", "Bear")
        bear = next(o for o in self.game.state.permanents() if o.key == "bear")
        self.assertEqual(self.attached(), {"young-hero": bear.id})

    def test_to_each_of_several(self):
        self.custom("For each creature your opponents control, create a Cursed Role token attached to that creature.")
        self.put("bear"), self.put("bear", 1), self.put("bear", 1)
        self.cast("tester", "G")
        run(self.game.settle())
        self.assertEqual(self.tokens(), ["cursed", "cursed"])
        self.assertEqual([self.size(o) for o in self.game.state.permanents() if o.key == "bear"], [(2, 2), (1, 1), (1, 1)])

    def test_as_one_of_several_modes(self):
        self.custom("When this creature enters, choose one \u2014\n\u2022 Create a Treasure token.\n"
                    "\u2022 Create a Wicked Role token attached to target creature you control.", "Creature", pt=(1, 1))
        tester = self.enter("tester", "Wicked", "Tester")
        self.assertEqual(self.attached(), {"wicked": tester.id})


if __name__ == "__main__":
    unittest.main()
