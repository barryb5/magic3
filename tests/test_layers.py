"""The order in which continuous effects apply (rule 613), and what happens to an effect whose source loses its abilities."""
import unittest
from unittest import mock

from magic3.engine import layers
from magic3.engine.game import copy_data
from magic3.engine.state import State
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


class ManyEffectsTest(Layered):
    def test_effects_that_cant_matter_to_each_other_arent_compared(self):
        """Massacre Girl can leave hundreds of -1/-1 effects in a turn, and comparing every pair made each step take seconds."""
        *_, bear = self.board("bear")
        for _ in range(30):
            self.game.board.post("effect", source=bear.id, timestamp=self.game.state.next_timestamp(), duration="turn",
                                 affects={"types": "Creature"}, operations={"7c": {"power": 1, "toughness": 1}})
        with mock.patch.object(layers, "_depends", wraps=layers._depends) as compared:
            self.game.nap()
        self.assertEqual((self.look(bear, "power"), compared.call_count), ((32,), 0))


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


class PrintedTest(unittest.TestCase):
    """What an object is before any effect, each time read before and after something changes that. An ordinary card takes a shortcut."""
    WADER = card("Wader", "Enchantment Creature", "{U}", "First strike, islandwalk", pt=(1, 1), subtypes=["Spirit"], keywords=["First strike", "Islandwalk"])
    BIRD = card("Bird", "Creature", "{1}{U}", "Flying", pt=(3, 3), keywords=["Flying"])

    def setUp(self):
        self.state = State(2)
        self.wader = self.state.add_card(0, "wader", self.WADER, "battlefield")
        self.assertIs(self.wader.printed, self.WADER["faces"][0])
        self.assertEqual(self.seen(self.wader), ("wader", 1, ["first-strike", "islandwalk"]))

    def seen(self, obj):
        return obj.key, obj.mana_value, obj.keywords

    def test_707_2_a_copy_until_it_ends(self):
        self.wader.copies.append({"data": self.BIRD})
        self.assertEqual((self.wader.printed["name"], self.seen(self.wader)), ("Bird", ("bird", 2, ["flying"])))
        self.wader.copies = []
        self.assertEqual((self.wader.printed["name"], self.seen(self.wader)), ("Wader", ("wader", 1, ["first-strike", "islandwalk"])))

    def test_708_2a_face_down_and_up_again(self):
        for down, keywords in (("morph", []), ("cloak", ["ward-2"])):
            self.wader.down = down
            self.assertEqual((self.wader.printed["name"], self.seen(self.wader)), ("", ("face-down", 0, keywords)))
        self.wader.down = None
        self.assertEqual((self.wader.printed["name"], self.seen(self.wader)), ("Wader", ("wader", 1, ["first-strike", "islandwalk"])))

    def test_612_1_a_change_to_its_text(self):
        self.wader.words = [{"kind": "land", "old": "Island", "new": "Swamp"}]
        self.assertEqual(self.wader.printed["oracleText"], "First strike, swampwalk")
        self.assertEqual(self.seen(self.wader), ("wader-as-island-swamp", 1, ["first-strike", "swampwalk"]))
        self.wader.words = []
        self.assertEqual(self.seen(self.wader), ("wader", 1, ["first-strike", "islandwalk"]))

    def test_702_103b_bestowed_and_not(self):
        self.wader.bestowed = True
        self.assertEqual((self.wader.printed["types"], self.wader.printed["subtypes"]), (["Enchantment"], ["Aura"]))
        self.wader.bestowed = False
        self.assertEqual((self.wader.printed["types"], self.wader.printed["subtypes"]), (["Enchantment", "Creature"], ["Spirit"]))

    def test_each_side_has_its_own_keywords(self):
        both = {**self.WADER, "layout": "modal_dfc", "keywords": ["Islandwalk", "Flying"], "faces": [self.WADER["faces"][0], self.BIRD["faces"][0]]}
        obj = self.state.add_card(0, "both", both, "battlefield")
        self.assertEqual(self.seen(obj), ("wader", 1, ["islandwalk"]))
        obj.face = 1
        self.assertEqual(self.seen(obj), ("bird", 2, ["flying"]))

    def test_709_4_both_halves_count_except_on_the_stack(self):
        split = {**self.WADER, "layout": "split", "keywords": ["Islandwalk", "Flying"], "faces": [self.WADER["faces"][0], self.BIRD["faces"][0]]}
        obj = self.state.add_card(0, "split", split, "hand")
        self.assertEqual((obj.printed["name"], obj.mana_value, obj.keywords), ("Wader // Bird", 3, ["islandwalk", "flying"]))
        obj = self.state.move(obj, "stack", face=1)
        self.assertEqual((obj.printed["name"], obj.mana_value, obj.keywords), ("Bird", 2, ["flying"]))

    def test_other_card_data_for_the_same_card(self):
        self.wader.card.data = self.BIRD
        self.assertEqual(self.seen(self.wader), ("bird", 2, ["flying"]))

    def test_changing_the_list_of_keywords_changes_nothing_else(self):
        self.wader.keywords.append("haste")
        copy_data(self.wader, {"keywords": ["haste"]})
        self.assertEqual(self.wader.keywords, ["first-strike", "islandwalk"])
        self.assertEqual(self.WADER["keywords"], ["First strike", "Islandwalk"])

    def test_113_2c_an_ability_in_quotation_marks_counts_each_time(self):
        data = {**self.BIRD, "keywords": ["Flying", "has-x"], "given": ["Flying", "has-x"]}
        self.assertEqual(self.state.add_card(0, "bird", data, "battlefield").keywords, ["flying", "has-x", "has-x"])


class KeptCardDataTest(Layered):
    """What comes from a permanent's card data is kept on it, until something that it depends on changes."""

    def changes(self, obj, **wanted):
        """How it looks now, which must be what it would be with nothing kept."""
        seen = layers._printed(obj)
        self.assertEqual({slot: seen[slot] for slot in wanted}, wanted)
        obj.from_card = None
        self.assertEqual(layers._printed(obj), seen)

    def test_a_face_down_permanent_and_back(self):
        bird, = self.board("bird")
        self.changes(bird, name="Bird", power=3, keywords=["flying"])
        bird.down = "disguise"
        self.changes(bird, name="", card="face-down", power=2, keywords=["ward-2"])
        bird.down = "morph"
        self.changes(bird, keywords=[])
        bird.down = None
        self.changes(bird, name="Bird", power=3, keywords=["flying"])

    def test_707_2_a_copy_until_it_ends(self):
        bird, moon = self.board("bird", "moon")
        bird.copies.append({"data": moon.card.data})
        self.changes(bird, name="Moon", card="moon", types=["Enchantment"], keywords=[], power=0, **{"mana-value": 3})
        bird.copies.pop()
        self.changes(bird, name="Bird", card="bird", types=["Creature"], keywords=["flying"], power=3, **{"mana-value": 1})

    def test_612_changed_words_until_they_end(self):
        forest, = self.board("forest")
        self.changes(forest, subtypes=["Forest"])
        forest.words.append({"kind": "land", "old": "Forest", "new": "Island"})  # into the same list
        self.changes(forest, subtypes=["Island"], card="forest-as-forest-island")
        forest.words.clear()
        self.changes(forest, subtypes=["Forest"], card="forest")

    def test_702_103b_bestowed_until_it_comes_off(self):
        bird, = self.board("bird")
        bird.bestowed = True
        self.changes(bird, types=[], subtypes=["Aura"])
        bird.bestowed = False
        self.changes(bird, types=["Creature"], subtypes=[])

    def test_the_other_face(self):
        bird, = self.board("bird")
        other = self.MOON["faces"][0]
        bird.card.data = {**bird.card.data, "layout": "transform", "faces": [*bird.card.data["faces"], other]}
        self.changes(bird, name="Bird")
        bird.face = 1
        self.changes(bird, name="Moon", card="moon", **{"mana-value": 1})  # that of its front (rule 202.3b)

    def test_a_back_face_that_becomes_a_copy_of_its_own_card(self):
        """The card data is equal, but what is a copy is given the first face."""
        bird, = self.board("bird")
        bird.card.data = {**bird.card.data, "layout": "transform", "faces": [*bird.card.data["faces"], self.MOON["faces"][0]]}
        bird.face = 1
        self.changes(bird, name="Moon")
        bird.copies.append({"data": dict(bird.card.data)})
        self.changes(bird, name="Bird")

    def test_709_5_doors(self):
        left, right = (card(name, "Enchantment", cost, "", subtypes=["Room"])["faces"][0] for name, cost in (("Hall", "{G}"), ("Cellar", "{1}{G}")))
        bird, = self.board("bird")
        bird.card.data = {**bird.card.data, "name": "Hall // Cellar", "layout": "split", "keywords": [], "faces": [left, right]}
        for doors, name, keys, value in (((), "", [], 0), ((1,), "Cellar", ["cellar"], 2), ((0, 1), "Hall // Cellar", ["hall", "cellar"], 3), ((0,), "Hall", ["hall"], 1)):
            bird.doors = doors
            self.changes(bird, name=name, doors=keys, **{"mana-value": value})

    def test_x_in_its_mana_value(self):
        bird, = self.board("bird")
        cost = {"raw": "{X}{U}", "symbols": ["X", "U"], "manaValue": 1}
        bird.card.data = {**bird.card.data, "faces": [{**bird.card.data["faces"][0], "manaCost": cost}]}
        for x in (0, 4, 2):
            bird.choices["x"] = x
            self.changes(bird, **{"mana-value": 1 + x})

    def test_what_is_not_from_the_card_is_never_kept(self):
        bird, bear = self.board("bird", "bear")
        bird.tapped, bird.controller, bird.level, bird.host, bird.granted = True, 1, 2, {"object": bear.id}, ["haste"]
        self.changes(bird, tapped=True, controller=1, level=2, keywords=["flying", "haste"], **{"attached-to": bear.id})
        bird.granted.append("reach")
        bird.host = {"player": 1}
        self.changes(bird, keywords=["flying", "haste", "reach"], **{"attached-to": None, "attached-player": 1})

    def test_no_list_is_in_two_results(self):
        changeling = card("Changeling", "Creature", "{U}", "Changeling", pt=(1, 1), keywords=["Changeling"])
        for obj in self.board("bird", "moon", "changeling", changeling=changeling):
            first = layers._printed(obj)
            before = {slot: list(value) for slot, value in first.items() if isinstance(value, list)}
            for slot in before:
                first[slot].append("changed")
            again = layers._printed(obj)
            self.assertEqual({slot: again[slot] for slot in before}, before)


class CountersTest(Layered):
    def test_122_1_counters_work_without_any_effect(self):
        bear, other = self.board("bear", "bear")
        self.assertEqual(self.game.board.facts("effect"), [])
        bear.counters.update({"+1/+1": 3, "-1/-1": 1, "flying": 1, "charge": 1})
        self.game.nap()
        self.assertEqual([self.look(o, "power", "toughness", "keywords") for o in (bear, other)], [(4, 4, ["flying"]), (2, 2, [])])
        bear.counters.clear()
        self.game.nap()
        self.assertEqual(self.look(bear, "power", "toughness", "keywords"), (2, 2, []))

    def test_613_4c_counters_wait_for_an_effect_that_sets_the_size(self):
        bear, _ = self.board("bear", "humble")
        bear.counters.update({"+1/+1": 2, "flying": 1})
        self.game.nap()
        self.assertEqual(self.look(bear, "power", "toughness", "keywords"), (3, 3, []))

    def test_every_creature_type_once(self):
        bear, = self.board("bear")
        seen = {**layers._printed(bear), "subtypes": ["Equipment", "Bear"]}
        for _ in range(2):
            layers._apply("4", {"add-subtypes": [layers.EVERY]}, seen)
            self.assertEqual(seen["subtypes"], ["Equipment", "Bear", *(t for t in layers.ALL_CREATURE_TYPES if t != "Bear")])


class KeptCharacteristicsTest(Layered):
    """The last characteristics are given again until something that they come from changes."""

    def setUp(self):
        self.bird, self.bear, self.moon = self.board("bird", "bear", "moon")
        self.now()

    def now(self):
        """The characteristics, which must be what they would be with nothing kept."""
        state, effects = self.game.state, self.game.board.facts("effect")
        seen = layers.characteristics(state, effects)
        self.assertEqual(repr(seen), repr(layers._work_out(state, effects)))
        return seen

    def check(self, obj, **wanted):
        seen = self.now()[obj.id]
        self.assertEqual({slot: seen[slot.replace("_", "-")] for slot in wanted}, wanted)

    def post(self, affects, operations, **fields):
        return self.game.board.post("effect", **{"source": None, "timestamp": self.game.state.next_timestamp(), "duration": "turn",
                                                 "affects": affects, "operations": operations, **fields})

    def test_they_are_worked_out_once_while_nothing_changes(self):
        with mock.patch.object(layers, "_work_out", wraps=layers._work_out) as worked_out:
            for _ in range(3):
                self.game.nap()
            self.assertEqual(worked_out.call_count, 0)
            self.bird.tapped = True
            for _ in range(3):
                self.game.nap()
            self.assertEqual(worked_out.call_count, 1)

    def test_each_thing_about_a_permanent(self):
        for name, value in (("controller", 1), ("timestamp", 999), ("tapped", True), ("level", 2), ("doors", (0,))):
            setattr(self.bird, name, value)
            if name != "doors":  # only a Room's are shown
                self.check(self.bird, **{name: value})
            self.now()
        self.bird.card.owner, self.bird.card.commander = 1, True
        self.check(self.bird, owner=1, commander=True)
        self.bird.card.owner = 0
        self.check(self.bird, owner=0)
        self.bird.card.commander = False
        self.check(self.bird, commander=False)

    def test_the_rooms_doors(self):
        half = card("Hall", "Enchantment", "{1}", "Flying", subtypes=["Room"])["faces"][0]
        self.bird.card.data = {**self.MOON, "layout": "split", "faces": [half, {**half, "name": "Attic"}]}
        self.check(self.bird, name="", doors=[])
        self.bird.doors = (1,)
        self.check(self.bird, name="Attic", doors=["attic"])

    def test_other_card_data_and_the_other_face(self):
        self.bird.card.data = {**self.BIRD, "layout": "transform", "faces": [*self.BIRD["faces"], *self.MOON["faces"]]}
        self.check(self.bird, name="Bird")
        self.bird.face = 1
        self.check(self.bird, name="Moon", types=["Enchantment"])

    def test_what_is_changed_in_place(self):
        self.bird.granted.append("haste")
        self.check(self.bird, keywords=["flying", "haste"])
        self.bird.granted[0] = "reach"
        self.check(self.bird, keywords=["flying", "reach"])
        self.bird.granted.clear()
        self.check(self.bird, keywords=["flying"])
        self.bird.host = {"object": self.bear.id}
        self.check(self.bird, attached_to=self.bear.id, attached_player=None)
        self.bird.host["object"] = self.moon.id
        self.check(self.bird, attached_to=self.moon.id)
        self.bird.host = {"player": 1}
        self.check(self.bird, attached_to=None, attached_player=1)
        self.bird.host["player"] = 2
        self.check(self.bird, attached_player=2)
        self.bird.copies.append({"data": self.MOON})
        self.check(self.bird, name="Moon")
        self.bird.copies.append({"data": self.TOMB})
        self.check(self.bird, name="Tomb")
        self.bird.copies.clear()
        self.check(self.bird, name="Bird")
        self.bird.down = "disguise"
        self.check(self.bird, name="", keywords=["ward-2"], face_down=True)
        self.bird.down = None
        self.check(self.bird, types=["Creature"])
        self.bird.bestowed = True
        self.check(self.bird, types=[], subtypes=["Aura"])

    def test_612_changed_words(self):
        forest = self.put("forest")
        self.check(forest, subtypes=["Forest"])
        forest.words.append({"kind": "land", "old": "Forest", "new": "Island"})
        self.check(forest, subtypes=["Island"])
        forest.words.append({"kind": "land", "old": "Island", "new": "Swamp"})
        self.check(forest, subtypes=["Swamp"])

    def test_202_3e_the_x_in_a_mana_value(self):
        self.bird.card.data = card("Hydra", "Creature", "{X}{G}", "", pt=(1, 1))
        self.check(self.bird, mana_value=1)
        self.bird.choices["x"] = 4
        self.check(self.bird, mana_value=5)
        self.bird.choices["x"] = 2
        self.check(self.bird, mana_value=3)

    def test_122_1_counters(self):
        self.bird.counters["+1/+1"] += 1
        self.check(self.bird, power=4)
        self.bird.counters["+1/+1"] += 1
        self.check(self.bird, power=5)
        self.bird.counters["reach"] = self.bird.counters["menace"] = 1
        self.check(self.bird, keywords=["flying", "reach", "menace"])
        del self.bird.counters["reach"]
        self.bird.counters["reach"] = 1  # equal to before, though in another order
        self.check(self.bird, keywords=["flying", "menace", "reach"])

    def test_who_is_on_the_battlefield(self):
        again = self.game.state.move(self.game.state.move(self.moon, "exile"), "battlefield")
        again.timestamp = self.moon.timestamp  # so that only its ID is new
        self.assertEqual(list(self.now()), [self.bird.id, self.bear.id, again.id])
        self.game.state.move(again, "graveyard")
        self.assertEqual(list(self.now()), [self.bird.id, self.bear.id])
        other = self.put("bear")
        self.assertIn(other.id, self.now())
        self.game.state.phase(other, "phased-out")
        self.assertNotIn(other.id, self.now())
        self.game.state.phase(other, "battlefield")
        self.assertIn(other.id, self.now())

    def test_effects_that_come_change_and_go(self):
        effect = self.post([self.bird.id], {"7c": {"power": 1}})
        self.check(self.bird, power=4)
        self.game.board.change(effect, operations={"7c": {"power": 2}})
        self.check(self.bird, power=5)
        self.game.board.change(effect, affects=[self.bear.id])
        self.check(self.bird, power=3)
        self.check(self.bear, power=4)
        self.game.board.erase(effect)
        self.check(self.bear, power=2)
        self.post([self.bear.id], {"7c": {"power": 1}})  # just as it was, but for its ID and timestamp
        self.check(self.bear, power=3)

    def test_613_8_a_change_to_one_permanent_changes_others(self):
        self.post({"controller": "you"}, {"7c": {"power": 1}}, source=self.moon.id)
        self.check(self.bird, power=4)
        self.moon.controller = 1
        self.check(self.bird, power=3)
        self.post({"attached": "source"}, {"6": {"add-keywords": ["reach"]}}, source=self.moon.id)
        self.check(self.bird, keywords=["flying"])
        self.moon.host = {"object": self.bird.id}
        self.check(self.bird, keywords=["flying", "reach"])

    def test_only_what_was_tapped_is_brought_up_to_date(self):
        self.post([self.bird.id], {"7c": {"power": 1}})
        before = self.now()
        with mock.patch.object(layers, "_printed") as worked_out:
            self.bird.tapped = self.bear.tapped = True
            seen = layers.characteristics(self.game.state, self.game.board.facts("effect"))
            self.bear.tapped = False
            layers.characteristics(self.game.state, self.game.board.facts("effect"))
        worked_out.assert_not_called()
        self.assertEqual([seen[id]["tapped"] for id in before], [True, True, False])
        self.assertEqual([was["tapped"] for was in before.values()], [False] * 3)
        self.check(self.bird, tapped=True, power=4)

    def test_what_changes_as_something_is_tapped_counts_too(self):
        self.bird.tapped, self.bird.counters["+1/+1"] = True, 1
        self.check(self.bird, tapped=True, power=4)
        self.bird.tapped, self.bear.controller = False, 1
        self.check(self.bear, controller=1)
        self.bird.tapped = True
        self.post([self.bear.id], {"7c": {"power": 1}})
        self.check(self.bear, power=3)
        self.bird.tapped = False
        gone = self.game.state.move(self.moon, "graveyard")
        self.assertNotIn(gone.id, self.now())
        self.assertNotIn(self.moon.id, self.now())

    def test_an_effect_on_what_is_tapped_or_is_not(self):
        for slot, sizes in (("tapped", (4, 3)), ("not-tapped", (3, 4))):
            effect = self.post({slot: True}, {"7c": {"power": 1}})
            for tapped, power in zip((True, False), sizes):
                self.bird.tapped = tapped
                self.check(self.bird, power=power)
            self.game.board.erase(effect)

    def test_the_sources_of_a_keyword_are_found_though_nothing_changed(self):
        self.post([self.bear.id], {"6": {"add-keywords": ["haste"]}}, source=self.moon.id)
        state, effects = self.game.state, self.game.board.facts("effect")
        for _ in range(2):
            layers.characteristics(state, effects)
            layers.characteristics(state, effects, givers := {})
            self.assertEqual(givers, {(self.bear.id, "haste"): [self.moon.id]})

    def test_what_was_seen_before_stays_as_it_was(self):
        before = self.now()
        self.bird.counters["+1/+1"] += 1
        self.post([self.bird.id], {"6": {"lose-all": True}})
        self.check(self.bird, power=4, keywords=[])
        self.assertEqual((before[self.bird.id]["power"], before[self.bird.id]["keywords"]), (3, ["flying"]))


class TappedPictureTest(Layered):
    """Tapping permanents changes only that, so their characteristics are not all worked out again. They must be what that gives."""

    def setUp(self):
        self.bird, self.bear, self.dual = self.board("bird", "bear", "dual")

    def tap(self, *objects, action="tap"):
        """Does it, and checks that there is nothing left to draw."""
        self.do(*({"action": action, "object": obj.id} for obj in objects))
        board, state = self.game.board, self.game.state
        before = [(fact.kind, fact.id, fact.version, dict(fact.fields)) for kind in ("permanent", "player", "turn") for fact in board.facts(kind)]
        kept, state.characteristics = state.characteristics, None
        self.game._draw_picture()
        self.assertEqual([(fact.kind, fact.id, fact.version, dict(fact.fields)) for kind in ("permanent", "player", "turn") for fact in board.facts(kind)], before)
        self.assertEqual(repr(kept), repr(state.characteristics))
        return [f["id"] for f in board.facts("permanent") if f["tapped"]]

    def test_tapping_and_untapping(self):
        self.assertEqual(self.tap(self.dual), [self.dual.id])
        self.assertEqual(self.tap(self.dual), [self.dual.id])
        self.assertEqual(self.tap(self.bird, self.bear), [self.bird.id, self.bear.id, self.dual.id])
        self.assertEqual(self.tap(self.bear, action="untap"), [self.bird.id, self.dual.id])
        self.assertEqual(self.tap(self.bear), [self.bird.id, self.bear.id, self.dual.id])

    def test_with_counters_effects_and_something_else_that_is_new(self):
        self.bird.counters.update({"+1/+1": 1, "charge": 2})
        self.put("moon")
        new = self.put("dual")
        self.assertEqual(self.tap(new), [new.id])
        self.assertEqual(self.look(new, "subtypes", "card", "tapped"), (["Mountain"], None, True))
        self.assertEqual(self.tap(self.bird), [self.bird.id, new.id])

    def test_an_effect_on_what_is_tapped_or_not(self):
        for affects, sizes in (({"tapped": True, "types": "Creature"}, [3, 4]), ({"not-tapped": True, "types": "Creature"}, [4, 3])):
            self.bear.tapped = self.bird.tapped = False
            effect = self.game.board.post("effect", source=None, timestamp=1, duration="turn", affects=affects, operations={"7c": {"power": 1}})
            self.game.nap()
            powers = [self.game.look(self.bird)["power"]]
            self.tap(self.bird)
            self.assertEqual([*powers, self.game.look(self.bird)["power"]], sizes)
            self.game.board.erase(effect)

    def test_what_was_seen_before_stays_as_it_was(self):
        before = self.game._characteristics
        self.tap(self.bird)
        self.assertFalse(before[self.bird.id]["tapped"])
