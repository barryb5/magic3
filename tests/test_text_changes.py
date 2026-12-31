"""Changing the words of a spell or permanent (rule 612), which happens in layer 3."""
import json

from tests.test_engine import REAL_DECK, card, run
from tests.test_parser import parse
from tests.test_wordings import Wordings


class Changed(Wordings):
    HACK = "Change the text of target spell or permanent by replacing all instances of one basic land type with another. (This effect lasts indefinitely.)"
    SLEIGHT = "Change the text of target spell or permanent by replacing all instances of one color word with another. (This effect lasts indefinitely.)"
    BEND = "Change the text of target permanent by replacing all instances of one color word with another or one basic land type with another."
    EVOLVE = ("Change the text of target spell or permanent by replacing all instances of one creature type with another. "
              "The new creature type can't be Wall. (This effect lasts indefinitely.)")

    def board(self, tester, **cards):
        self.new_game(tester=card("Tester", "Instant", "{U}", tester), **cards)

    def change(self, obj, *words):
        self.put("tester", zone="hand")
        self.pool("U")
        run(self.game.priority(), "Cast Tester", f"#{obj.id}", "Pass", "Pass", *words)
        self.game.nap()


class LandTypeTest(Changed):
    def test_612_1_the_type_line_changes_and_so_does_its_mana(self):
        self.board(self.HACK)
        forest = self.put("forest")
        self.change(forest, "Forest", "Island")
        self.assertEqual(self.seen(forest)["subtypes"], ["Island"])
        self.assertEqual([a["adds"] for a in self.game.available_actions(0) if a["action"] == "mana"], [[["U"]]])

    def test_landwalk_changes_with_its_land_type(self):
        self.board(self.HACK, wader=card("Wader", "Creature", "{U}", "Islandwalk", pt=(1, 1), keywords=["Islandwalk", "Landwalk"]))
        wader = self.put("wader")
        self.change(wader, "Island", "Swamp")
        self.assertIn("swampwalk", self.seen(wader)["keywords"])
        self.assertNotIn("islandwalk", self.seen(wader)["keywords"])

    def test_613_1c_an_effect_of_layer_4_follows_the_changed_text(self):
        self.board(self.HACK, moon=card("Moon", "Enchantment", "{R}", "Nonbasic lands are Mountains."), tower=card("Tower", "Land", None, "{T}: Add {C}."))
        moon, tower = self.put("moon"), self.put("tower")
        self.change(moon, "Mountain", "Island")
        self.assertEqual(self.seen(tower)["subtypes"], ["Island"])

    def test_an_activated_ability_asks_for_the_new_land(self):
        self.board(self.HACK, digger=card("Digger", "Creature", "{G}", "Sacrifice a Forest: Draw a card.", pt=(1, 1)))
        digger = self.put("digger")
        self.put("forest")
        self.assertEqual(sum(a["action"] == "activate" for a in self.game.available_actions(0)), 1)
        self.change(digger, "Forest", "Plains")
        self.assertEqual(sum(a["action"] == "activate" for a in self.game.available_actions(0)), 0)


class ColorTest(Changed):
    PALADIN = card("Paladin", "Creature", "{W}", "Protection from black\nWhenever Paladin attacks, destroy target black creature.", pt=(2, 2), keywords=["Protection"])
    KNIGHT = card("Black Knight", "Creature", "{B}", "When Black Knight enters, destroy target nonblack creature.", pt=(2, 2))

    def test_protection_from_another_color(self):
        self.board(self.SLEIGHT, paladin=self.PALADIN)
        paladin = self.put("paladin")
        self.change(paladin, "black", "red")
        self.assertEqual(self.seen(paladin)["keywords"], ["protection", "protection-from-R"])

    def test_612_2_a_name_does_not_change(self):
        self.board(self.SLEIGHT, knight=self.KNIGHT)
        knight = self.put("knight")
        self.change(knight, "black", "green")
        self.assertEqual(knight.printed["name"], "Black Knight")
        self.assertEqual(knight.printed["oracleText"], "When Black Knight enters, destroy target nongreen creature.")

    def test_only_words_that_it_has_are_offered(self):
        self.board(self.SLEIGHT, paladin=self.PALADIN)
        paladin = self.put("paladin")
        self.put("tester", zone="hand")
        self.pool("U")
        asked, _ = run(self.game.priority(), "Cast Tester", f"#{paladin.id}", "Pass", "Pass", "black", "white")
        options = [[o.label for o in d.options] for d in asked if d.kind == "change-text"]
        self.assertEqual(options, [["black"], ["white", "blue", "red", "green"]])

    def test_400_7a_a_changed_spell_becomes_a_changed_permanent(self):
        self.board(self.SLEIGHT, paladin=self.PALADIN)
        spell = self.put("paladin", zone="stack")
        self.change(spell, "black", "blue")
        if spell.id in self.game.state.objects:
            run(self.game.resolve_top())
        paladin = self.game.state.permanents()[-1]
        self.assertIn("protection-from-U", self.seen(paladin)["keywords"])

    def test_707_2_a_copy_has_the_original_words(self):
        self.board(self.SLEIGHT, paladin=self.PALADIN)
        paladin = self.put("paladin")
        self.change(paladin, "black", "red")
        self.do({"action": "create-token", "player": 0, "copy": paladin.id})
        token = next(o for o in self.game.state.permanents() if o.card.token)
        self.assertIn("protection-from-B", self.seen(token)["keywords"])

    def test_a_card_outside_play_is_itself_again(self):
        self.board(self.SLEIGHT, paladin=self.PALADIN)
        paladin = self.put("paladin")
        self.change(paladin, "black", "red")
        self.do({"action": "move", "object": paladin.id, "to": "hand"})
        back = self.game.state.objects[self.game.state.became[paladin.id]]
        self.assertIn("black", back.printed["oracleText"])

    def test_a_card_with_hand_written_rules_keeps_them(self):
        """Its words change, but its rules can't be rewritten during a game."""
        whale = json.loads(REAL_DECK.read_text(encoding="utf-8"))["cards"]["stormtide-leviathan"]
        self.board(self.HACK, whale=whale)
        whale, forest = self.put("whale"), self.put("forest")
        self.change(whale, "Island", "Swamp")
        self.assertIn("All lands are Swamps", whale.printed["oracleText"])
        self.assertIn("swampwalk", self.seen(whale)["keywords"])
        self.assertEqual(self.seen(forest)["subtypes"], ["Forest", "Island"])


class SeveralTest(Changed):
    def test_either_kind_of_word(self):
        self.board(self.BEND, paladin=ColorTest.PALADIN)
        forest = self.put("forest")
        self.change(forest, "Forest", "Swamp")
        self.assertEqual(self.seen(forest)["subtypes"], ["Swamp"])
        paladin = self.put("paladin")
        self.change(paladin, "black", "white")
        self.assertIn("protection-from-W", self.seen(paladin)["keywords"])

    def test_one_word_of_either_kind(self):
        text = "Change the text of target spell or permanent by replacing all instances of one color word or basic land type with another until end of turn.\nDraw a card."
        self.assertEqual(parse(text, "Instant").problems, [])

    def test_two_changes_in_order(self):
        self.board(self.HACK)
        forest = self.put("forest")
        self.change(forest, "Forest", "Island")
        self.change(forest, "Island", "Swamp")
        self.assertEqual(self.seen(forest)["subtypes"], ["Swamp"])

    def test_until_end_of_turn(self):
        self.board(self.BEND.rstrip(".") + " until end of turn.")
        forest = self.put("forest")
        self.change(forest, "Forest", "Island")
        self.assertEqual(self.seen(forest)["subtypes"], ["Island"])
        self.game.expire("turn")
        self.game.nap()
        self.assertEqual(self.seen(forest)["subtypes"], ["Forest"])

    def test_creature_types_singular_and_plural(self):
        lord = card("Lord", "Creature", "{G}", "Other Elves you control get +1/+1.\nWhenever an Elf enters, draw a card.", pt=(2, 2), subtypes=["Elf", "Warrior"])
        self.board(self.EVOLVE, lord=lord)
        lord, bear = self.put("lord"), self.put("bear")
        self.assertEqual(self.size(bear), (2, 2))
        self.change(lord, "Elf", "Bear")
        self.assertEqual(self.seen(lord)["subtypes"], ["Bear", "Warrior"])
        self.assertEqual(lord.printed["oracleText"], "Other Bears you control get +1/+1.\nWhenever a Bear enters, draw a card.")
        self.assertEqual(self.size(bear), (3, 3))

    def test_nothing_to_replace(self):
        self.board(self.SLEIGHT)
        bear = self.put("bear")
        self.change(bear)
        self.assertEqual(self.size(bear), (2, 2))

    def test_what_is_not_understood_is_refused(self):
        for text in ("Change the text of target permanent by replacing all instances of one number with another.",
                     "Exchange the text boxes of two target creatures."):
            self.assertIsNone(parse(text, "Instant").clips, text)
