"""Bestow and reconfigure: creatures that can be attached to other creatures. Most tests name the rule they cover."""
import unittest

from tests.test_engine import card, names, run
from tests.test_parser import ParserGame


class BestowTest(ParserGame):
    """Rule 702.103. The Tester costs {G}, or {1}{G} to bestow."""
    TEXT = "Bestow {1}{G}\nFlying\nEnchanted creature gets +1/+2 and has flying."

    def setUp(self):
        self.start()

    def start(self, keywords=("Bestow", "Flying"), **extra):
        self.new_game(tester=card("Tester", "Enchantment Creature", "{G}", self.TEXT, pt=(3, 1), subtypes=["Spirit"],
                                  keywords=keywords), **extra)
        self.bear = self.put("bear")

    def cast_it(self, *choices, mana="GG"):
        self.cast("tester", mana, *choices)
        return self.game.state.permanents()[-1]

    def bestowed(self):
        """Casts it on the Bear."""
        self.put("tester", zone="hand")
        self.pool("GG")
        run(self.game.priority(), "(bestow)", f"#{self.bear.id}", "Pass", "Pass")
        return self.game.state.permanents()[-1]

    def ways(self):
        return {a.get("paid"): a["cost"] for a in self.game.available_actions(0) if a["card"] == "tester"}

    def types(self, obj):
        seen = self.seen(obj)
        return seen["types"], seen["subtypes"]

    def test_702_103b_it_is_an_aura_and_not_a_creature(self):
        aura = self.bestowed()
        self.assertEqual(aura.host, {"object": self.bear.id})
        self.assertEqual(self.types(aura), (["Enchantment"], ["Aura"]))
        self.assertEqual((self.size(self.bear), "flying" in self.seen(self.bear)["keywords"]), ((3, 4), True))

    def test_it_can_be_cast_as_a_creature(self):
        creature = self.cast_it("Pass", "Pass", mana="G")
        self.assertEqual((creature.host, self.types(creature)), (None, (["Enchantment", "Creature"], ["Spirit"])))
        self.assertEqual(self.size(self.bear), (2, 2))

    def test_303_4a_bestowing_needs_a_creature_to_enchant(self):
        self.put("tester", zone="hand")
        self.pool("GG")
        self.assertCountEqual(self.ways(), [None, "bestow"])
        self.game.state.move(self.bear, "exile")
        self.assertCountEqual(self.ways(), [None])

    def test_608_3b_without_its_target_it_resolves_as_a_creature(self):
        self.put("tester", zone="hand")
        self.put("lightning-bolt", 1, "hand")
        self.pool("GG"), self.pool("R", 1)
        run(self.game.priority(), "(bestow)", f"#{self.bear.id}", "Pass", "Cast Lightning Bolt", f"#{self.bear.id}")
        creature, = self.game.state.permanents()
        self.assertEqual((creature.key, creature.host, self.types(creature)[0]), ("tester", None, ["Enchantment", "Creature"]))

    def test_702_103f_it_stays_as_a_creature_when_the_creature_dies(self):
        aura = self.bestowed()
        self.do({"action": "destroy", "object": self.bear.id})
        run(self.game.settle())
        self.assertEqual(self.game.state.permanents(), [aura])
        self.assertEqual((aura.host, self.types(aura)[0], self.size(aura)), (None, ["Enchantment", "Creature"], (3, 1)))

    def test_702_103f_and_when_it_can_no_longer_enchant_it(self):
        aura = self.bestowed()
        self.do({"action": "attach", "object": aura.id, "host": self.bear.id})
        self.game.board.post("effect", source=None, timestamp=99, duration="always", affects=[self.bear.id],
                             operations={"4": {"set-types": ["Artifact"]}})
        run(self.game.settle())
        self.assertIn(aura, self.game.state.permanents())
        self.assertIn("Creature", self.types(aura)[0])

    def test_it_is_still_bestowed_when_moved_to_another_creature(self):
        aura, other = self.bestowed(), self.put("bear", 1)
        self.do({"action": "attach", "object": aura.id, "host": other.id})
        self.assertEqual((aura.host, self.types(aura)[0]), ({"object": other.id}, ["Enchantment"]))

    def test_a_bestowed_spell_is_not_a_creature_spell(self):
        """So what makes creature spells cheaper doesn't change what it costs to bestow."""
        self.start(scatter=card("Scatter", "Instant", "{U}", "Counter target creature spell."),
                   helper=card("Helper", "Enchantment", "{G}", "Creature spells you cast cost {1} less to cast."))
        self.put("helper")
        self.put("tester", zone="hand"), self.put("scatter", 1, "hand")
        self.pool("GG"), self.pool("U", 1)
        self.assertEqual(self.ways(), {None: ["G"], "bestow": ["1", "G"]})
        asked, _ = run(self.game.priority(), "(bestow)", f"#{self.bear.id}")
        self.assertFalse([o for d in asked if d.player == 1 for o in d.options if "Scatter" in o.label])

    def test_a_copy_of_the_permanent_is_a_creature(self):  # being bestowed can't be copied (rule 707.2)
        aura = self.bestowed()
        self.do({"action": "create-token", "player": 0, "copy": aura.id})
        run(self.game.settle())
        token = self.game.state.permanents()[-1]
        self.assertEqual((token.card.token, self.types(token)[0]), (True, ["Enchantment", "Creature"]))

    def test_a_copy_of_the_spell_is_bestowed_too(self):  # rule 707.10
        other = self.put("bear")
        self.put("tester", zone="hand")
        self.pool("GG")
        steps = self.game.priority()
        run_until(steps, "(bestow)", f"#{self.bear.id}")
        spell, = self.game.state.zone("stack")
        self.do({"action": "copy", "object": spell, "player": 0}, choices=[f"#{other.id}"])
        run(self.game.resolve_top())
        self.assertEqual(self.game.state.permanents()[-1].host, {"object": other.id})

    def test_nothing_that_sees_creatures_enter_sees_it(self):
        self.start(blind=card("Blind", "Enchantment", "{W}", "Creatures your opponents control enter tapped."))
        self.put("blind", 1)
        self.assertFalse(self.bestowed().tapped)
        self.assertTrue(self.cast_it("Pass", "Pass", mana="G").tapped)

    def test_it_leaves_as_an_ordinary_card(self):
        aura = self.bestowed()
        self.do({"action": "move", "object": aura.id, "to": "graveyard"})
        self.assertEqual(names(self.game, "graveyard", 0), ["tester"])
        self.do({"action": "move", "object": self.game.state.zone("graveyard", 0)[0], "to": "battlefield"})
        self.assertIn("Creature", self.types(self.game.state.permanents()[-1])[0])

    def test_a_trigger_for_it_or_the_enchanted_creature(self):
        self.TEXT = "Bestow {1}{G}\nWhenever this creature or enchanted creature deals combat damage to a player, draw a card."
        self.start(keywords=["Bestow"])
        aura = self.bestowed()
        for source, cards in ((self.bear, 1), (aura, 2)):
            self.do({"action": "damage", "source": source.id, "player": 1, "amount": 1, "combat": True})
            self.resolve()
            self.assertEqual(self.hand(), cards)


def run_until(steps, *choices):
    """Answers these decisions and leaves the engine waiting at the next."""
    decision = next(steps)
    for wanted in choices:
        decision = steps.send(next(o for o in decision.options if wanted in o.label).id)
    return decision


class ReconfigureTest(ParserGame):
    """Rule 702.151."""

    def setUp(self):
        self.new_game(tester=card("Tester", "Artifact Creature", "{G}", "Equipped creature gets +2/+0.\nReconfigure {1}", pt=(1, 1),
                                  subtypes=["Equipment", "Octopus"], keywords=["Reconfigure"]))
        self.tester, self.bear, self.theirs = self.put("tester"), self.put("bear"), self.put("bear", 1)

    def abilities(self):
        self.pool("G")
        return [a["ability"] for a in self.game.available_actions(0) if a["action"] == "activate"]

    def attach(self, host):
        self.pool("G")
        run(self.game.priority(), "Activate Tester {1}", f"#{host.id}", "Pass", "Pass")

    def kind(self):
        seen = self.seen(self.tester)
        return seen["types"], seen["subtypes"]

    def test_702_151b_it_attaches_and_stops_being_a_creature(self):
        self.attach(self.bear)
        self.assertEqual((self.tester.host, self.size(self.bear)), ({"object": self.bear.id}, (4, 2)))
        self.assertEqual(self.kind(), (["Artifact"], ["Equipment"]))  # nor an Octopus (rule 205.1a)

    def test_702_151a_only_to_another_creature_you_control(self):
        self.pool("G")
        decision = run_until(self.game.priority(), "Activate Tester")
        self.assertEqual([o.label for o in decision.options], [f"Bear #{self.bear.id}"])

    def test_it_can_be_unattached(self):
        self.assertEqual(self.abilities(), ["reconfigure"])
        self.attach(self.bear)
        other = self.put("bear")
        self.assertCountEqual(self.abilities(), ["reconfigure", "unattach"])
        run(self.game.priority(), "to unattach", "Pass", "Pass")
        self.assertEqual((self.tester.host, self.kind()), (None, (["Artifact", "Creature"], ["Equipment", "Octopus"])))
        self.assertEqual(self.size(self.bear), (2, 2))
        self.attach(other)
        self.assertEqual(self.tester.host, {"object": other.id})

    def test_it_can_move_to_another_creature(self):
        self.attach(self.bear)
        other = self.put("bear")
        self.attach(other)
        self.assertEqual((self.tester.host, self.size(self.bear)), ({"object": other.id}, (2, 2)))

    def test_it_stays_attached(self):
        self.attach(self.bear)
        run(self.game.settle())
        self.assertEqual(self.tester.host, {"object": self.bear.id})

    def test_it_is_a_creature_again_when_the_other_dies(self):
        self.attach(self.bear)
        self.do({"action": "destroy", "object": self.bear.id})
        run(self.game.settle())
        self.assertIn(self.tester, self.game.state.permanents())
        self.assertEqual((self.tester.host, self.kind()[0]), (None, ["Artifact", "Creature"]))

    def test_only_when_a_sorcery_could_be_cast(self):
        self.game.state.step = "upkeep"
        self.assertEqual(self.abilities(), [])

    def test_other_equipment_that_is_a_creature_cannot_be_attached(self):  # rule 301.5c
        self.new_game(tester=card("Tester", "Artifact Creature", "{G}", "Equip {1}", pt=(1, 1), subtypes=["Equipment"]))
        tester, bear = self.put("tester"), self.put("bear")
        self.do({"action": "attach", "object": tester.id, "host": bear.id})
        self.assertIsNone(tester.host)


if __name__ == "__main__":
    unittest.main()
