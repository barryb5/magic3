"""The order in which continuous effects apply (rule 613), and what happens to an effect whose source loses its abilities."""
from tests.test_engine import card
from tests.test_parser import parse
from tests.test_wordings import Wordings


class Layered(Wordings):
    MOON = card("Moon", "Enchantment", "{2}{R}", "Nonbasic lands are Mountains.")
    TOMB = card("Tomb", "Land", None, "Each land is a Swamp in addition to its other land types.", supertypes=["Legendary"])
    DUAL = card("Dual", "Land", None, "{T}: Add {W}.\n{1}, {T}: Draw a card.")
    HUMBLE = card("Humble", "Enchantment", "{2}{W}{W}", "All creatures lose all abilities and have base power and toughness 1/1.")
    OPAL = card("Opal", "Enchantment", "{2}{W}{W}", "Each other non-Aura enchantment is a creature in addition to its other types and has "
                "base power and base toughness each equal to its mana value.")
    BIRD = card("Bird", "Creature", "{U}", "Flying", pt=(3, 3), keywords=["Flying"])

    def enchant(self, key, host):
        self.put(key).host = {"object": host.id}
        self.game.nap()

    def board(self, *keys, **cards):
        """These permanents, in the order they entered."""
        self.new_game(moon=self.MOON, tomb=self.TOMB, dual=self.DUAL, humble=self.HUMBLE, opal=self.OPAL, bird=self.BIRD, **cards)
        found = [self.put(key) for key in keys]
        self.game.nap()
        return found

    def look(self, obj, *slots):
        seen = self.seen(obj)
        return tuple(seen[slot] for slot in slots)


class DependencyTest(Layered):
    def test_613_8_a_land_that_loses_its_ability_never_makes_swamps(self):
        for order in (("moon", "tomb"), ("tomb", "moon")):
            *both, forest = self.board(*order, "forest")
            tomb = both[order.index("tomb")]
            self.assertEqual(self.look(tomb, "subtypes"), (["Mountain"],), order)
            self.assertEqual(self.look(forest, "subtypes"), (["Forest"],), order)

    def test_613_8_without_the_other_each_land_is_a_swamp(self):
        tomb, forest = self.board("tomb", "forest")
        self.assertEqual((self.look(tomb, "subtypes"), self.look(forest, "subtypes")), ((["Swamp"],), (["Forest", "Swamp"],)))

    def test_613_8a_an_effect_waits_for_one_that_changes_what_it_applies_to(self):
        watchful = card("Watchful", "Enchantment", "{W}", "Creatures you control with flying have vigilance.")
        winged = card("Winged", "Enchantment", "{W}", "Creatures you control have flying.")
        for order in (("watchful", "winged"), ("winged", "watchful")):
            *_, bear = self.board(*order, "bear", watchful=watchful, winged=winged)
            self.assertEqual(sorted(self.look(bear, "keywords")[0]), ["flying", "vigilance"], order)

    def test_613_8b_effects_that_depend_on_each_other_go_by_timestamp(self):
        one = card("One", "Enchantment", "{W}", "Creatures you control with flying have vigilance.")
        two = card("Two", "Enchantment", "{W}", "Creatures you control with vigilance have flying.")
        watcher = card("Watcher", "Creature", "{W}", "Vigilance", pt=(1, 1), keywords=["Vigilance"])
        for order in (("one", "two"), ("two", "one")):
            *_, bird, watcher_, bear = self.board(*order, "bird", "watcher", "bear", one=one, two=two, watcher=watcher)
            self.assertEqual([sorted(self.look(o, "keywords")[0]) for o in (bird, watcher_)], [["flying", "vigilance"]] * 2)
            self.assertEqual(self.look(bear, "keywords"), ([],))

    def test_613_8c_a_chain_of_three(self):
        """The bird has flying already, so from the start each of these would change what the one before it applies to."""
        reachy = card("Reachy", "Enchantment", "{W}", "Creatures you control with vigilance have reach.")
        watchful = card("Watchful", "Enchantment", "{W}", "Creatures you control with flying have vigilance.")
        winged = card("Winged", "Enchantment", "{W}", "Creatures you control have flying.")
        *_, bear = self.board("reachy", "watchful", "winged", "bird", "bear", reachy=reachy, watchful=watchful, winged=winged)
        self.assertEqual(sorted(self.look(bear, "keywords")[0]), ["flying", "reach", "vigilance"])


class LosingAbilitiesTest(Layered):
    def test_613_6_an_effect_goes_on_after_its_source_loses_the_ability(self):
        for order, size in ((("humble", "opal"), (4, 4)), (("opal", "humble"), (1, 1))):
            *both, bird = self.board(*order, "bird")
            humble = both[order.index("humble")]
            self.assertEqual(self.look(bird, "power", "toughness", "keywords"), (1, 1, []), order)
            self.assertEqual(self.look(humble, "power", "toughness"), size, order)
            self.assertIn("Creature", self.look(humble, "types")[0])

    def test_an_effect_that_has_not_begun_ends_with_the_ability(self):
        lord = card("Lord", "Creature", "{W}", "Other creatures you control get +1/+1.", pt=(2, 2))
        _, bear = self.board("lord", "bear", lord=lord)
        self.assertEqual(self.size(bear), (3, 3))
        *_, bear = self.board("lord", "humble", "bear", lord=lord)
        self.assertEqual(self.size(bear), (1, 1))

    def test_613_7_an_ability_given_later_is_kept(self):
        winged = card("Winged", "Enchantment", "{W}", "Creatures you control have flying.")
        for order, has in ((("humble", "winged"), ["flying"]), (("winged", "humble"), [])):
            *_, bear = self.board(*order, "bear", winged=winged)
            self.assertEqual(self.look(bear, "keywords"), (has,), order)

    def test_305_7_a_land_set_to_a_basic_type_loses_its_text_and_taps_for_that_mana(self):
        dual = self.board("dual")[0]
        self.assertEqual(sum(a["object"] == dual.id for a in self.game.available_actions(0) if a["action"] == "mana"), 1)
        _, dual = self.board("moon", "dual")
        mana = [a for a in self.game.available_actions(0) if a["object"] == dual.id]
        self.assertEqual([(a["action"], a["adds"]) for a in mana], [("mana", [["R"]])])

    def test_305_7_basic_lands_are_left_alone(self):
        _, forest = self.board("moon", "forest")
        self.assertEqual(self.look(forest, "subtypes"), (["Forest"],))


class WordingTest(Layered):
    def test_enchanted_land_is_an_island(self):
        for text in ("Enchanted land is an Island.", "Enchanted land is a Mountain."):
            wet = card("Wet", "Enchantment", "{U}", f"Enchant land\n{text}", subtypes=["Aura"], keywords=["Enchant"])
            dual = self.board("dual", wet=wet)[0]
            self.enchant("wet", dual)
            self.assertEqual(self.look(dual, "subtypes"), ([text.split()[-1].strip(".")],))

    def test_enchanted_creature_loses_everything(self):
        stony = card("Stony", "Enchantment", "{U}", "Enchant creature\nEnchanted creature loses all abilities and has base power and toughness 0/2.",
                     subtypes=["Aura"], keywords=["Enchant"])
        bird = self.board("bird", stony=stony)[0]
        self.enchant("stony", bird)
        self.assertEqual(self.look(bird, "power", "toughness", "keywords"), (0, 2, []))

    def test_until_end_of_turn(self):
        self.board(tester=card("Tester", "Instant", "{U}", "Target creature loses all abilities and has base power and toughness 0/1 until end of turn."))
        bird = self.put("bird")
        self.cast("tester", "U", f"#{bird.id}")
        self.assertEqual(self.look(bird, "power", "toughness", "keywords"), (0, 1, []))

    def test_what_is_not_understood_is_refused(self):
        for text in ("Nonbasic lands are Mountains and Goblins.", "All creatures lose flying and have base power 1."):
            self.assertIsNone(parse(text, "Enchantment").clips, text)


class SomethingElseTest(Layered):
    """Losing all abilities and being something else, with some or all of its types replaced (rule 205.1a)."""

    def test_an_aura_makes_it_a_frog(self):
        self.new_game(frogify=card("Frogify", "Enchantment", "{U}", "Enchant creature\nEnchanted creature loses all abilities and is a blue Frog creature with "
                                   "base power and toughness 1/1. (It loses all other card types and creature types.)", subtypes=["Aura"], keywords=["Enchant"]),
                      golem=card("Golem", "Artifact Creature", "{4}", "Flying", pt=(5, 5), subtypes=["Golem", "Equipment"], keywords=["Flying"]))
        golem = self.put("golem")
        self.enchant("frogify", golem)
        seen = self.seen(golem)
        self.assertEqual((seen["types"], seen["subtypes"], seen["colors"], seen["keywords"], self.size(golem)), (["Creature"], ["Frog"], ["U"], [], (1, 1)))

    def test_a_spell_changes_only_its_creature_types(self):
        for text in ("Until end of turn, target creature loses all abilities and becomes a blue Frog with base power and toughness 1/1.",
                     "Target creature loses all abilities and becomes a blue Frog with base power and toughness 1/1 until end of turn."):
            self.new_game(tester=card("Tester", "Instant", "{G}", text),
                          golem=card("Golem", "Artifact Creature", "{4}", "Flying", pt=(5, 5), subtypes=["Golem", "Equipment"], keywords=["Flying"]))
            golem = self.put("golem", 1)
            self.cast("tester", "G", f"#{golem.id}")
            seen = self.seen(golem)
            self.assertEqual((seen["types"], seen["subtypes"], seen["colors"], self.size(golem)), (["Artifact", "Creature"], ["Equipment", "Frog"], ["U"], (1, 1)))
            self.game.expire("turn")
            self.assertEqual((self.seen(golem)["keywords"], self.size(golem)), (["flying"], (5, 5)))
