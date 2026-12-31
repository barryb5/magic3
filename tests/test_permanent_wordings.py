"""What permanents do that several cards share, and Necromancy, whose rules are written by hand."""
from tests.test_combat import attack, fight
from tests.test_costs_and_mana import CostCase
from tests.test_engine import card, names, run

NECROMANCY = """You may cast this spell as though it had flash. If you cast it any time a sorcery couldn't have been cast, the controller of the permanent it becomes sacrifices it at the beginning of the next cleanup step.
When this enchantment enters, if it's on the battlefield, it becomes an Aura with "enchant creature put onto the battlefield with Necromancy." Put target creature card from a graveyard onto the battlefield under your control and attach this enchantment to it. When this enchantment leaves the battlefield, that creature's controller sacrifices it."""


class DyingTest(CostCase):
    def die(self, *objects, then=()):
        self.do(*({"action": "destroy", "object": o.id} for o in objects))
        run(self.game.settle())
        while self.game.state.zone("stack"):
            run(self.game.resolve_top(), *then)

    def test_603_2c_one_or_more_at_once_trigger_once(self):
        self.new("Whenever one or more other creatures die, you gain 1 life.", "Creature", pt=(1, 3))
        tester, bears = self.put("tester"), [self.put("bear") for _ in range(2)] + [self.put("bear", 1)]
        self.die(*bears[:2])
        self.assertEqual(self.life(), 41)
        self.die(bears[2], tester)
        self.assertEqual(self.life(), 42)

    def test_not_itself_or_anything_else(self):
        self.new("Whenever one or more other creatures die, you gain 1 life.", "Creature", pt=(1, 3))
        self.die(self.put("idol"), self.put("tester"))
        self.assertEqual(self.life(), 40)

    def test_only_once_each_turn(self):
        self.new("Whenever one or more other creatures die, you gain 1 life. This ability triggers only once each turn.", "Creature", pt=(1, 3))
        self.put("tester")
        self.die(self.put("bear"))
        self.die(self.put("bear"))
        self.assertEqual(self.life(), 41)

    def test_702_5_a_creature_that_the_enchanted_player_controls(self):
        self.new("Enchant player\nWhenever a nontoken creature enchanted player controls dies, exile it and you create a 1/2 green Spider "
                 "creature token with reach.", "Enchantment", subtypes=["Aura", "Curse"], keywords=["Enchant"])
        self.put("tester").host = {"player": 1}
        self.game.nap()
        self.die(self.put("bear"))
        self.assertEqual(names(self.game, "battlefield"), ["tester"])
        self.die(self.put("bear", 1))
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "exile")), (["tester", "spider"], ["bear"]))

    def test_gain_life_and_then_exile_it_from_the_graveyard(self):
        self.new("When this creature dies, you may gain 1 life for each creature card in your graveyard. If you do, exile this card from your "
                 "graveyard.", "Creature", pt=(3, 3))
        self.put("bear", zone="graveyard")
        self.die(self.put("tester"), then=["Yes"])
        self.assertEqual((self.life(), names(self.game, "exile")), (42, ["tester"]))
        self.die(self.put("tester"), then=["Don't"])
        self.assertEqual((self.life(), names(self.game, "exile")), (42, ["tester"]))

    def test_701_20_reveal_until_a_creature_card(self):
        self.new("When this creature dies, you may reveal cards from the top of your library until you reveal a creature card. Put that card into "
                 "your hand and the rest on the bottom of your library in a random order.", "Creature", pt=(4, 3))
        self.game.state.library(0).clear()
        for key in ("small", "bear", "forest", "idol"):
            self.put(key, zone="library")
        self.die(self.put("tester"), then=["Yes"])
        library = names(self.game, "library", 0)
        self.assertEqual((self.hand(), sorted(library), library[-1]), (["bear"], ["forest", "idol", "small"], "small"))
        self.assertFalse([e for e in self.game.log if e.get("to") == "exile"])


class CountersTest(CostCase):
    TEXT = "{T}: Remove up to three counters from target permanent."

    def test_122_1_any_kinds_up_to_three(self):
        self.new(self.TEXT, "Creature", pt=(1, 1))
        self.put("tester")
        idol = self.put("idol")
        idol.counters.update({"charge": 3, "time": 1})
        self.activate(f"#{idol.id}", then=["charge", "time", "charge"])
        self.assertEqual((idol.counters["charge"], idol.counters["time"]), (1, 0))

    def test_fewer(self):
        self.new(self.TEXT, "Creature", pt=(1, 1))
        self.put("tester")
        idol = self.put("idol")
        idol.counters["charge"] = 3
        self.activate(f"#{idol.id}", then=["charge", "No more"])
        self.assertEqual(idol.counters["charge"], 2)


class SacrificedThisTurnTest(CostCase):
    TEXT = ("Whenever you attack, put X +1/+1 counters on target attacking creature, where X is the number of permanents you've sacrificed this "
            "turn. If X is three or more, that creature gains lifelink until end of turn.")

    def swing(self, mine, theirs=0):
        self.new(self.TEXT, "Enchantment")
        self.put("tester")
        for player, many in ((0, mine), (1, theirs)):
            self.do(*({"action": "sacrifice", "object": self.put("bear", player).id} for _ in range(many)))
        self.bear = self.put("bear")
        fight(self.game, attack(self.bear), f"Bear #{self.bear.id}")
        return self.bear.counters["+1/+1"], self.life()

    def test_how_many_you_have_sacrificed(self):
        self.assertEqual(self.swing(2, 3), (2, 40))

    def test_three_or_more_give_lifelink(self):
        self.assertEqual(self.swing(3), (3, 45))


class EquipmentTest(CostCase):
    STAFF = ('Equipped creature has "{2}, {T}: This creature deals 1 damage to any target" and "Whenever a creature dies, untap this creature."\n'
             "Whenever a Rat creature enters, you may attach this Equipment to it.\nEquip {4}")

    def start(self):
        self.new(self.STAFF, "Artifact", subtypes=["Equipment"], keywords=["Equip"])
        return self.put("tester")

    def test_701_3a_attaching_itself_to_what_entered(self):
        staff = self.start()
        rat = self.enter_and("rat", "Yes")
        self.assertEqual(staff.host, {"object": rat.id})

    def test_or_not(self):
        staff = self.start()
        self.enter_and("rat", "Don't")
        self.enter("bear")
        self.assertEqual(staff.host, None)

    def enter_and(self, key, answer):
        obj = self.put(key, zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        self.resolve(answer)
        return self.game.state.objects[self.game.state.became[obj.id]]


class ReturnedTest(CostCase):
    TEXT = ("{T}: Return target creature card from your graveyard to the battlefield. It gains haste. Exile it at the beginning of the next end "
            "step. If it would leave the battlefield, exile it instead of putting it anywhere else.")

    def start(self):
        self.new(self.TEXT, "Artifact")
        self.put("tester")
        bear = self.put("bear", zone="graveyard")
        self.activate(f"#{bear.id}")
        return self.game.state.permanents()[-1]

    def test_it_gains_haste_and_goes_at_the_end_step(self):
        bear = self.start()
        self.assertIn("haste", self.game.look(bear)["keywords"])
        self.game.state.steps = ["end"]
        run(self.game._play_steps())
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "exile")), (["tester"], ["bear"]))

    def test_614_1a_it_is_exiled_wherever_it_was_going(self):
        for line in ({"action": "destroy"}, {"action": "move", "to": "hand"}, {"action": "move", "to": "library"}):
            bear = self.start()
            self.do({**line, "object": bear.id})
            self.assertEqual(names(self.game, "exile"), ["bear"], line)


class NecromancyTest(CostCase):
    def start(self):
        self.new_game(necromancy=card("Necromancy", "Enchantment", "{G}", NECROMANCY))
        self.corpse = self.put("bear", 1, "graveyard")

    def cast_it(self, *more):
        self.put("necromancy", zone="hand")
        self.pool("G")
        return run(self.game.priority(), *more, "Cast Necromancy", "Pass", "Pass", f"#{self.corpse.id}", "Pass", "Pass")[0]

    def there(self):
        return {o.key: o for o in self.game.state.permanents()}

    def test_it_takes_a_creature_from_any_graveyard_and_enchants_it(self):
        self.start()
        self.cast_it()
        found = self.there()
        self.assertEqual(found["necromancy"].host, {"object": found["bear"].id})
        self.assertIn("Aura", self.game.look(found["necromancy"])["subtypes"])
        self.assertEqual(self.game.look(found["bear"])["controller"], 0)

    def test_the_creature_is_sacrificed_as_it_leaves(self):
        self.start()
        self.cast_it()
        self.do({"action": "destroy", "object": self.there()["necromancy"].id})
        run(self.game.priority())
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "graveyard", 1)), ([], ["bear"]))

    def test_704_5m_it_goes_when_the_creature_does(self):
        self.start()
        self.cast_it()
        self.do({"action": "destroy", "object": self.there()["bear"].id})
        run(self.game.priority())
        self.assertEqual(names(self.game, "battlefield"), [])

    def test_no_creature_card_leaves_it_a_plain_enchantment(self):
        self.start()
        self.game.state.move(self.corpse, "exile")
        self.put("necromancy", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Cast Necromancy", "Pass", "Pass")
        self.assertEqual(self.game.look(self.there()["necromancy"])["subtypes"], [])

    def test_514_3_cast_as_an_instant_it_is_sacrificed_in_cleanup(self):
        self.start()
        self.game.state.step = "end"
        self.cast_it()
        self.assertEqual(sorted(self.there()), ["bear", "necromancy"])
        self.game.state.steps = ["cleanup"]
        run(self.game._play_steps())
        self.assertEqual(names(self.game, "battlefield"), [])

    def test_cast_as_a_sorcery_it_stays(self):
        self.start()
        self.cast_it()
        self.game.state.steps = ["cleanup"]
        run(self.game._play_steps())
        self.assertEqual(sorted(self.there()), ["bear", "necromancy"])

    def test_cast_while_something_resolves_is_not_as_a_sorcery(self):
        self.new_game(necromancy=card("Necromancy", "Enchantment", "{G}", NECROMANCY), tester=card("Tester", "Sorcery", "{G}", "Discover 3."))
        self.game.state.library(0).clear()
        self.put("necromancy", zone="library")
        asked = [d for d in self.play(then=["Cast Necromancy"]) if d.kind == "cast"]
        self.assertEqual([o.label for o in asked[0].options], ["Cast Necromancy for free (flash) ", "Don't cast"])

    def test_the_offer_says_how_it_is_cast(self):
        self.start()
        self.put("necromancy", zone="hand")
        self.assertEqual(self.options("G", "Necromancy"), ["Cast Necromancy {G}"])
        self.game.state.step = "end"
        self.assertEqual(self.options("G", "Necromancy"), ["Cast Necromancy (flash) {G}"])
