"""Abilities that trigger when a permanent is tapped for mana. Those that add mana are mana abilities themselves (rule 605.1b)."""
from tests.test_costs_and_mana import CostCase
from tests.test_engine import card, run
from tests.test_parser import parse

GROWTH = "Enchant land\nWhenever enchanted land is tapped for mana, its controller adds an additional {G}."
SPRAWL = ("Enchant Forest\nAs this Aura enters, choose a color.\nWhenever enchanted Forest is tapped for mana, its controller adds an additional "
          "one mana of the chosen color.")
VOICE = "Whenever you tap a land for mana, add one mana of any type that land produced."
HUNGER = "Whenever an opponent taps a land for mana, that land doesn't untap during its controller's next untap step."


class TappedCase(CostCase):
    def on(self, text, host="forest", owner=0, player=0, **cards):
        """An Aura with this text, and the land it is on."""
        self.new(text, "Enchantment", keywords=["Enchant"], subtypes=["Aura"])
        self.new_game(**{**self.cards, "dual": card("Dual", "Land", None, "{T}: Add {W} or {U}."), "elf": card("Elf", "Creature", "{G}", "{T}: Add {G}.", pt=(1, 1)),
                         "filter": card("Filter", "Land", None, "{1}, {T}: Add {W}{U}."), **cards})
        land, aura = self.put(host, owner), self.put("tester", player)
        self.do({"action": "attach", "object": aura.id, "host": land.id})
        return land, aura

    def tap(self, *choices, player=0):
        """What the first mana ability offered makes."""
        self.game.state.active = player
        self.game.state.players[player].pool.clear()
        steps = self.game.priority()
        decision = next(steps)
        for word in choices:
            decision = steps.send(next(o.id for o in decision.options if word in o.label))
        return "".join(self.game.state.players[player].pool)


class AddsMoreTest(TappedCase):
    def test_605_4a_the_extra_mana_comes_at_once(self):
        land, _ = self.on(GROWTH)
        self.assertEqual((self.tap("Tap Forest for {G}{G}"), land.tapped, self.game.state.zone("stack")), ("GG", True, []))

    def test_only_that_land(self):
        self.on(GROWTH)
        self.put("forest")
        self.assertEqual([o.label for o in next(self.game.priority()).options if "Tap" in o.label], ["Tap Forest for {G}{G}", "Tap Forest for {G}"])

    def test_it_counts_towards_a_cost(self):
        land, _ = self.on(GROWTH, two=card("Two", "Creature", "{1}{G}", pt=(2, 2)))
        self.put("two", zone="hand")
        run(self.game.priority(), "Cast Two", "Pass", "Pass")
        self.assertEqual((len(self.game.state.zone("stack")), land.tapped, self.game.state.players[0].pool), (0, True, []))
        self.assertIn("two", [o.key for o in self.game.state.permanents()])

    def test_106_4_what_is_not_spent_stays_in_the_pool(self):
        self.on(GROWTH, one=card("One", "Instant", "{G}", "You gain 1 life."), after=card("After", "Instant", "{G}", "You gain 5 life."))
        self.put("one", zone="hand"), self.put("after", zone="hand")
        run(self.game.priority(), "Cast One", "Cast After", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(), 46)

    def test_an_ordinary_land_is_tapped_first(self):
        land, _ = self.on(GROWTH, one=card("One", "Instant", "{G}", "You gain 1 life."))
        plain = self.put("forest")
        self.put("one", zone="hand")
        run(self.game.priority(), "Cast One", "Pass", "Pass")
        self.assertEqual((land.tapped, plain.tapped), (False, True))

    def test_the_controller_of_the_land_gets_it(self):
        self.on(GROWTH, owner=1)
        self.assertEqual(self.tap("Tap Forest", player=1), "GG")
        self.assertEqual(self.game.state.players[0].pool, [])

    def test_two_of_them(self):
        land, _ = self.on(GROWTH)
        other = self.put("tester")
        self.do({"action": "attach", "object": other.id, "host": land.id})
        self.assertEqual(self.tap("Tap Forest"), "GGG")

    def test_with_a_choice_of_colours(self):
        self.on(GROWTH, "dual")
        self.assertEqual(self.tap("Tap Dual", "Add UG"), "UG")

    def test_a_mana_ability_that_costs_mana(self):
        self.on(GROWTH, "filter", spell=card("Spell", "Creature", "{W}{U}{G}", pt=(1, 1)))
        self.put("forest")
        self.put("spell", zone="hand")
        run(self.game.priority(), "Cast Spell", "Pass", "Pass")
        self.assertIn("spell", [o.key for o in self.game.state.permanents()])

    def test_the_chosen_colour(self):
        land, aura = self.on(SPRAWL)
        aura.color = "R"
        self.assertEqual(self.tap("Tap Forest"), "GR")

    def test_other_amounts(self):
        self.on("Enchant land\nWhenever enchanted land is tapped for mana, its controller adds an additional {G}{G}.")
        self.assertEqual(self.tap("Tap Forest"), "GGG")
        self.on("Enchant land\nWhenever enchanted land is tapped for mana, its controller adds an additional one mana of any color.")
        self.assertEqual(self.tap("Tap Forest", "Add GB"), "GB")

    def test_303_4a_enchant_forest(self):
        self.on(SPRAWL)
        self.put("dual")
        self.put("tester", zone="hand")
        self.pool("G")
        spell = [o for o in self.game.state.objects.values() if o.key == "tester" and o.zone == "hand"]
        steps = self.game.priority()
        decision = next(steps)
        decision = steps.send(next(o.id for o in decision.options if "Cast Tester" in o.label))
        labels = [o.label for o in decision.options] if decision.kind == "target" else []
        self.assertFalse([one for one in labels if "Dual" in one])
        self.assertTrue(spell)
        aura = self.put("tester")
        dual = next(o for o in self.game.state.permanents() if o.key == "dual")
        self.do({"action": "attach", "object": aura.id, "host": dual.id})
        run(self.game.settle())
        self.assertNotIn(aura.id, [o.id for o in self.game.state.permanents()])


class AnyLandTest(TappedCase):
    def start(self, text, **cards):
        self.new(text, "Creature", pt=(7, 6))
        self.new_game(**{**self.cards, "dual": card("Dual", "Land", None, "{T}: Add {W} or {U}."), "elf": card("Elf", "Creature", "{G}", "{T}: Add {G}.", pt=(1, 1)),
                         "bounce": card("Bounce", "Land", None, "{T}: Add {W}{U}."), "wastes": card("Wastes", "Land", None, "{T}: Add {C}."), **cards})
        return self.put("tester")

    def test_one_of_a_type_that_it_made(self):
        for land, choices, made in (("forest", (), "GG"), ("wastes", (), "CC"), ("dual", ("Add UU",), "UU"), ("bounce", ("Add WUW",), "WUW")):
            self.start(VOICE)
            self.put(land)
            self.assertEqual(self.tap("Tap", *choices), made)

    def test_not_for_a_creature_or_for_an_opponent(self):
        self.start(VOICE)
        self.put("elf"), self.put("forest", 1)
        self.assertEqual(self.tap("Tap Elf"), "G")
        self.assertEqual(self.tap("Tap Forest", player=1), "G")

    def test_a_named_kind_of_land_or_a_creature(self):
        self.start("Whenever you tap a Forest for mana, add an additional {R}.\nWhenever you tap a creature for mana, add an additional {G}.")
        self.put("forest"), self.put("dual"), self.put("elf")
        self.assertEqual([self.tap("Tap Forest"), self.tap("Tap Dual", "Add W"), self.tap("Tap Elf")], ["GR", "W", "GG"])

    def test_for_each_player(self):
        self.start("Whenever a player taps a land for mana, that player adds one mana of any type that land produced.")
        self.put("forest"), self.put("forest", 1)
        self.assertEqual((self.tap("Tap Forest"), self.tap("Tap Forest", player=1)), ("GG", "GG"))

    def test_an_opponents_land_stays_tapped(self):
        self.start(HUNGER)
        theirs, spare, mine = self.put("forest", 1), self.put("dual", 1), self.put("forest")
        self.tap("Tap Forest", player=1)
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)  # it adds no mana, so it uses the stack
        run(self.game.resolve_top())
        self.tap("Tap Forest")
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 0)
        for stays in (True, False):
            theirs.tapped = spare.tapped = True
            self.game.state.active, self.game.state.steps = 1, ["untap", "upkeep"]
            run(self.game._play_steps())
            self.assertEqual((theirs.tapped, spare.tapped), (stays, False))
        self.assertTrue(mine.tapped)

    def test_tapping_for_something_else_does_not_count(self):
        self.start(HUNGER, mill=card("Mill", "Land", None, "{T}: You gain 1 life."))
        self.put("mill", 1)
        self.game.state.active = 1
        run(self.game.priority(), "Activate Mill", "Pass", "Pass")
        self.assertEqual([e for e in self.game.log if e["action"] == "trigger"], [])

    def test_unknown_ways_to_add_mana_are_refused(self):
        for text in ("Whenever an opponent taps a land for mana, add {G}.", "Whenever you tap a land for mana, add {G} for each creature you control."):
            self.assertIsNone(parse(text, "Creature").clips, text)
