"""Tests for the parser that turns Oracle text into CLIPS rules. The cards here have no hand-written rules."""
import json
import unittest
from pathlib import Path

from magic3.engine.game import Game
from magic3.engine.rules import ClipsRules, card_file, coverage, describe_coverage
from magic3.importer.deck import card_key
from magic3.parser import parse_face
from magic3.parser.__main__ import readings, split_readings
from tests.test_engine import REAL_DECK, card, names, run

FIXTURE = Path(__file__).parent / "fixtures" / "parser_cards.json"
CARDS = {card_key(c["name"]): c for c in json.loads(FIXTURE.read_text(encoding="utf-8"))}
CARDS |= {"forest": card("Forest", "Land", supertypes=["Basic"], subtypes=["Forest"], text="({T}: Add {G}.)"),
          "bear": card("Bear", "Creature", "{1}{G}", pt=(2, 2), subtypes=["Bear"])}


def parse(text, types="Creature", name="Tester", **details):
    data = card(name, types, "{1}", text, **details)
    return parse_face(data, 0)


def deck(**extra):
    cards = {**CARDS, **extra}
    return {"name": "test", "commanders": ["bear"], "companions": [], "cards": cards,
            "main": [{"card": "forest", "count": 60}]}


class ParserGame(unittest.TestCase):
    def setUp(self):
        self.new_game()

    def new_game(self, players=2, **extra):
        self.cards = {**CARDS, **extra}
        self.game = Game([deck(**extra)] * players)
        self.game.state.step = "main-1"
        for p in self.game.state.players:
            p.identity = ["G", "W"]

    def custom(self, text, types="Sorcery", cost="{G}", **details):
        """Starts a new game that has a card with this text, called Tester."""
        self.new_game(tester=card("Tester", types, cost, text, **details))

    def put(self, key, player=0, zone="battlefield"):
        obj = self.game.state.add_card(player, key, self.cards[key], zone)
        obj.ready = True
        return obj

    def lands(self, count, player=0):
        for _ in range(count):
            self.put("forest", player)

    def pool(self, mana, player=0):
        self.game.state.players[player].pool = list(mana)

    def cast(self, key, mana, *choices, passes=2):
        self.put(key, zone="hand")
        self.pool(mana)
        run(self.game.priority(), f"Cast {self.cards[key]['name']}", *choices, *["Pass"] * passes)

    def enter(self, key, *choices, player=0):
        obj = self.put(key, player, "hand")
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
        run(self.game.settle(), *choices)
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())
        return self.game.state.objects[self.game.state.became[obj.id]]

    def do(self, *lines, choices=()):
        run(self.game.carry_out(list(lines)), *choices)

    def resolve(self, *choices):
        run(self.game.settle())
        run(self.game.resolve_top(), *choices)

    def life(self, player=0):
        return self.game.state.players[player].life

    def hand(self, player=0):
        return len(self.game.state.zone("hand", player))

    def seen(self, obj):
        self.game.nap()
        return self.game.look(obj)

    def size(self, obj):
        seen = self.seen(obj)
        return seen["power"], seen["toughness"]

    def tokens(self, player=0):
        return [o.card.key for o in self.game.state.permanents() if o.card.token and o.controller == player]


class SpellTest(ParserGame):
    def test_draw_and_lose_life(self):
        self.cast("nights-whisper", "BB")
        self.assertEqual((self.hand(), self.life()), (2, 38))

    def test_target_player_does_both_things(self):
        self.cast("sign-in-blood", "BB", "Player 1")
        self.assertEqual((self.hand(1), self.life(1), self.life()), (2, 38, 40))

    def test_counter_a_spell_of_the_right_kind(self):
        bear, bolt = self.put("bear", 1, "stack"), self.put("lightning-bolt", 1, "stack")
        self.put("negate", zone="hand")
        self.pool("UU")
        asked, _ = run(self.game.priority(), "Cast Negate", f"#{bolt.id}", "Pass", "Pass", "Pass", "Pass")
        targets = next(d for d in asked if d.kind == "target")
        self.assertEqual(len(targets.options), 1)
        self.assertEqual(names(self.game, "graveyard", 1), ["lightning-bolt"])

    def test_any_target_can_be_a_player_or_a_creature(self):
        self.cast("lightning-bolt", "R", "Player 1")
        self.assertEqual(self.life(1), 37)
        bear = self.put("bear", 1)
        self.cast("lightning-bolt", "R", f"#{bear.id}")
        self.assertNotIn(bear.id, self.game.state.objects)

    def test_its_controller_is_remembered_after_it_has_gone(self):
        bear = self.put("bear", 1)
        self.cast("beast-within", "GGG", f"#{bear.id}")
        self.assertEqual(self.tokens(1), ["beast"])
        self.assertEqual(self.tokens(0), [])

    def test_its_controller_may_search(self):
        bear = self.put("bear", 1)
        self.put("path-to-exile", zone="hand")
        self.pool("W")
        run(self.game.priority(), "Cast Path to Exile", f"#{bear.id}", "Pass", "Pass", "Yes", "Forest")
        land, = [o for o in self.game.state.permanents() if o.controller == 1]
        self.assertTrue(land.tapped)

    def test_mass_pump_counts_creatures_as_it_resolves(self):
        bear = self.put("bear")
        hoof = self.enter("craterhoof-behemoth")
        self.assertEqual(self.size(bear), (4, 4))
        self.assertIn("trample", self.seen(hoof)["keywords"])
        self.do({"action": "end-turn"})
        self.assertEqual(self.size(bear), (2, 2))

    def test_one_thing_for_each(self):
        self.put("bear"), self.put("bear"), self.put("craterhoof-behemoth"), self.put("bear", 1)
        self.cast("shamanic-revelation", "GGGGG")
        self.assertEqual((self.hand(), self.life()), (3, 44))

    def test_modes(self):
        self.cast("boros-charm", "RW", "4 damage", "Player 1")
        self.assertEqual(self.life(1), 36)

    def test_overload_changes_target_to_each(self):
        rings = [self.put("sol-ring", 1), self.put("sol-ring", 1), self.put("sol-ring")]
        self.put("vandalblast", zone="hand")
        self.pool("RRRRR")
        run(self.game.priority(), "(overload)", "Pass", "Pass")
        self.assertEqual([r.id in self.game.state.objects for r in rings], [False, False, True])

    def test_sacrifice_as_a_cost(self):
        self.put("village-rites", zone="hand")
        self.pool("B")
        self.assertNotIn("cast", [a["action"] for a in self.game.available_actions(0)])
        bear = self.put("bear")
        run(self.game.priority(), "Cast Village Rites", "Bear", "Pass", "Pass")
        self.assertNotIn(bear.id, self.game.state.objects)
        self.assertEqual(self.hand(), 2)

    def test_draw_then_discard_then_untap(self):
        self.lands(3)
        for land in self.game.state.permanents():
            land.tapped = True
        self.put("frantic-search", zone="hand")
        self.pool("UUU")
        run(self.game.priority(), "Cast Frantic Search", "Pass", "Pass", "Forest", "Forest", "No more")
        self.assertEqual(self.hand(), 0)
        self.assertEqual(sum(o.tapped for o in self.game.state.permanents()), 1)

    def test_search_by_land_type(self):
        self.put("forest", zone="library")
        self.put("farseek", zone="hand")
        self.pool("GG")
        asked, _ = run(self.game.priority(), "Cast Farseek", "Pass", "Pass", "Find nothing")
        self.assertEqual([len(d.options) for d in asked if d.kind == "search"], [1])  # it can't find a Forest

    def test_tutor_for_any_card_must_find_one(self):  # rule 701.23b: only a described card may be missed
        self.put("demonic-tutor", zone="hand")
        self.pool("BB")
        asked, _ = run(self.game.priority(), "Cast Demonic Tutor", "Pass", "Pass", "Forest")
        self.assertEqual([[o.label for o in d.options] for d in asked if d.kind == "search"], [["Forest"]])
        self.assertEqual(self.hand(), 1)

    def test_tutor_to_the_top_shuffles_first(self):
        bear = self.put("bear", zone="library")
        self.cast("vampiric-tutor", "B", "Pass", "Pass", "Bear", passes=0)
        top = self.game.state.objects[self.game.state.library(0)[-1]]
        self.assertEqual((top.key, self.life(), self.hand()), ("bear", 38, 0))
        events = [e["action"] for e in self.game.log if e["action"] in ("shuffle", "move") and e.get("card") != "vampiric-tutor"]
        self.assertEqual(events, ["shuffle", "move"])

    def test_life_for_the_mana_value_of_what_was_destroyed(self):
        self.put("fleshbag-marauder", 1)
        self.cast("feed-the-swarm", "1BB", "Fleshbag Marauder")
        self.assertEqual((names(self.game, "battlefield"), self.life()), ([], 37))

    def test_an_extra_land_this_turn_only(self):
        self.cast("explore", "GG")
        self.assertEqual(self.game._allowances(0).get("lands"), 1)
        self.assertEqual(self.game._allowances(1).get("lands"), None)
        self.game.expire("turn")
        self.assertEqual(self.game._allowances(0).get("lands"), None)

    def test_701_19c_no_shield_stops_this(self):
        self.do({"action": "regenerate", "object": self.put("bear").id})
        self.put("bear", 1)
        self.cast("damnation", "BBBB")
        self.assertEqual(names(self.game, "battlefield"), [])


class PermanentTest(ParserGame):
    def mana(self):
        return sorted("".join(m) for a in self.game.available_actions(0) if a["action"] == "mana" for m in a["adds"])

    def test_mana(self):
        for key, mana in (("sol-ring", ["CC"]), ("llanowar-elves", ["G"]), ("arcane-signet", ["G", "W"])):
            self.new_game()
            self.put(key)
            self.assertEqual(self.mana(), mana, key)

    def test_mana_for_each(self):
        self.put("elvish-archdruid"), self.put("llanowar-elves")
        self.assertEqual(self.mana(), ["G", "GG"])

    def test_mana_with_a_condition(self):
        self.put("temple-of-the-false-god"), self.lands(3)
        self.assertNotIn("CC", self.mana())
        self.lands(1)
        self.assertIn("CC", self.mana())

    def test_sacrifice_a_creature_for_mana(self):
        self.put("ashnods-altar"), self.put("bear")
        run(self.game.priority(), "Tap Ashnod's Altar", "Bear", "Pass", "Pass")
        self.assertEqual(names(self.game, "battlefield"), ["ashnods-altar"])

    def test_other_elves_get_bigger(self):
        druid, elf, theirs, bear = (self.put("elvish-archdruid"), self.put("llanowar-elves"),
                                    self.put("llanowar-elves", 1), self.put("bear"))
        self.assertEqual([self.size(o) for o in (druid, elf, theirs, bear)], [(2, 2), (2, 2), (1, 1), (2, 2)])

    def test_both_sides_of_a_continuous_effect(self):
        self.put("elesh-norn-grand-cenobite")
        mine, theirs = self.put("bear"), self.put("bear", 1)
        self.assertEqual((self.size(mine), self.size(theirs)), ((4, 4), (0, 0)))

    def test_as_long_as(self):
        ascension, bear = self.put("beastmaster-ascension"), self.put("bear")
        ascension.counters["quest"] = 6
        self.assertEqual(self.size(bear), (2, 2))
        ascension.counters["quest"] = 7
        self.assertEqual(self.size(bear), (7, 7))
        ascension.counters["quest"] = 6
        self.assertEqual(self.size(bear), (2, 2))

    def test_equipment(self):
        boots, bear = self.put("swiftfoot-boots"), self.put("bear")
        self.pool("G")
        run(self.game.priority(), "Activate Swiftfoot Boots", "Bear", "Pass", "Pass")
        self.assertEqual(boots.host, {"object": bear.id})
        self.assertLessEqual({"hexproof", "haste"}, set(self.seen(bear)["keywords"]))

    def test_equipped_creature_dies(self):
        clamp, bear = self.put("skullclamp"), self.put("bear")
        self.do({"action": "attach", "object": clamp.id, "host": bear.id})
        self.assertEqual(self.size(bear), (3, 1))
        self.do({"action": "destroy", "object": bear.id})
        self.resolve()
        self.assertEqual(self.hand(), 2)

    def test_may_and_targets_on_entering(self):
        ring = self.put("sol-ring", 1)
        for answer, left in (("Don't", True), ("Yes", False)):
            sage = self.put("reclamation-sage", zone="hand")
            self.do({"action": "move", "object": sage.id, "to": "battlefield"})
            run(self.game.settle(), f"#{ring.id}")
            run(self.game.resolve_top(), answer)
            self.assertEqual(ring.id in self.game.state.objects, left)

    def test_this_or_another_creature_dies(self):
        artist, bear, theirs = self.put("blood-artist"), self.put("bear"), self.put("bear", 1)
        self.do(*({"action": "destroy", "object": o.id} for o in (artist, bear, theirs)))
        self.assertEqual(len(self.game.state.pending), 3)
        self.new_game()
        self.put("zulaport-cutthroat")
        theirs = self.put("bear", 1)
        self.do({"action": "destroy", "object": theirs.id})
        self.assertEqual(self.game.state.pending, [])

    def test_unless_that_player_pays(self):
        self.put("rhystic-study")
        bolt = self.put("lightning-bolt", 1, "hand")
        self.pool("RR", 1)
        self.game.state.active = 1
        run(self.game.priority(), "Cast Lightning Bolt", "Player 0", "Pass", "Pass", "Pay {1}", "Pass", "Pass")
        self.assertEqual(self.hand(), 0)
        self.put("lightning-bolt", 1, "hand")
        self.pool("R", 1)
        run(self.game.priority(), "Cast Lightning Bolt", "Player 0", "Pass", "Pass", "Yes", "Pass", "Pass")
        self.assertEqual(self.hand(), 1)

    def test_that_player_may_pay(self):
        self.put("smothering-tithe")
        for answer, treasures in (("Pay {2}", 0), ("Don't", 1)):
            self.pool("GG", 1)
            self.do({"action": "draw", "player": 1, "count": 1})
            self.resolve(answer)
            self.assertEqual(len(self.tokens()), treasures)

    def test_a_land_that_hurts_for_two(self):
        self.put("ancient-tomb")
        run(self.game.priority(), "Tap Ancient Tomb", "Pass", "Pass")
        self.assertEqual((self.game.state.players[0].pool, self.life()), (["C", "C"], 38))

    def test_triggers_once_each_turn(self):
        self.put("welcoming-vampire")
        self.enter("bear"), self.enter("bear")
        self.assertEqual(self.hand(), 1)
        self.enter("craterhoof-behemoth")
        self.assertEqual(self.hand(), 1)

    def test_intervening_if(self):
        self.enter("garruks-uprising")
        self.assertEqual(self.hand(), 0)
        self.enter("craterhoof-behemoth", "garruks-uprising")
        self.assertEqual(self.hand(), 1)
        self.enter("garruks-uprising")
        self.assertEqual(self.hand(), 2)

    def test_life_gained_is_carried_into_the_effect(self):
        self.put("vito-thorn-of-the-dusk-rose")
        self.do({"action": "gain-life", "player": 0, "amount": 3})
        run(self.game.settle(), "Player 1")
        run(self.game.resolve_top())
        self.assertEqual(self.life(1), 37)

    def test_pay_to_draw(self):
        self.put("mentor-of-the-meek")
        self.pool("GG")
        card = self.put("bear", zone="hand")
        self.do({"action": "move", "object": card.id, "to": "battlefield"})
        self.resolve("Pay {1}")
        self.assertEqual((self.hand(), self.game.state.players[0].pool), (1, ["G"]))

    def test_each_player_sacrifices(self):
        self.put("bear", 1), self.put("bear", 1)
        marauder = self.put("fleshbag-marauder", zone="hand")
        self.do({"action": "move", "object": marauder.id, "to": "battlefield"})
        self.resolve("Fleshbag Marauder", "Bear")
        self.assertEqual(names(self.game, "battlefield"), ["bear"])

    def test_tokens_for_each_land_and_landfall(self):
        self.lands(2)
        self.enter("avenger-of-zendikar")
        self.assertEqual(self.tokens(), ["plant", "plant"])
        land = self.put("forest", zone="hand")
        self.do({"action": "move", "object": land.id, "to": "battlefield"})
        self.resolve("Yes")
        plants = [o for o in self.game.state.permanents() if o.card.token]
        self.assertEqual([self.size(p) for p in plants], [(1, 2)] * 2)

    def test_treasure_can_be_spent(self):
        self.put("pitiless-plunderer")
        bear = self.put("bear")
        self.do({"action": "destroy", "object": bear.id})
        self.resolve()
        self.assertEqual(self.tokens(), ["treasure"])
        self.put("lightning-bolt", zone="hand")
        run(self.game.priority(), "Cast Lightning Bolt", "Player 1", "Pass", "Pass")
        self.assertEqual((self.life(1), self.tokens()), (37, []))

    def test_cant_be_blocked_this_turn(self):
        bear, blocker = self.put("bear"), self.put("bear", 1)
        self.put("rogues-passage"), self.lands(4)
        run(self.game.priority(), "Activate Rogue's Passage", f"#{bear.id}", "Pass", "Pass")
        self.assertIn("cant-be-blocked", self.seen(bear)["keywords"])
        self.do({"action": "end-turn"})
        self.assertNotIn("cant-be-blocked", self.seen(bear)["keywords"])

    def test_dying_creatures_card_and_optional_search(self):
        solemn = self.put("solemn-simulacrum", zone="hand")
        self.do({"action": "move", "object": solemn.id, "to": "battlefield"})
        self.resolve("Yes", "Forest")
        self.assertEqual(names(self.game, "battlefield"), ["solemn-simulacrum", "forest"])
        self.do({"action": "destroy", "object": self.game.state.became[solemn.id]})
        self.resolve("Yes")
        self.assertEqual(self.hand(), 1)


class SharedRulesTest(ParserGame):
    """Keywords and tokens that many parsed cards rely on."""

    def restrict(self, obj, word):
        self.game.board.post("effect", timestamp=1, duration="turn", affects=[obj.id], operations={"6": {"add-keywords": [word]}})

    def actions(self, kind, player=0):
        return [a for a in self.game.available_actions(player) if a["action"] == kind]

    def test_clue_and_food(self):
        self.custom("Investigate. Create a Food token.")
        self.cast("tester", "G")
        self.assertEqual(self.tokens(), ["clue", "food"])
        self.pool("GGGG")
        run(self.game.priority(), "Activate Clue", "Activate Food", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.tokens(), self.hand(), self.life()), ([], 1, 43))

    def test_proliferate(self):
        self.custom("Proliferate.")
        bear, other = self.put("bear"), self.put("bear", 1)
        bear.counters["+1/+1"] = 2
        self.game.state.players[1].poison = 1
        self.cast("tester", "G", "Pass", "Pass", f"#{bear.id}", "Player 1", passes=0)
        self.assertEqual((bear.counters["+1/+1"], other.counters.get("+1/+1", 0), self.game.state.players[1].poison), (3, 0, 2))

    def test_adding_mana_for_each_of_nothing(self):
        self.custom("Add {G} for each creature you control.")
        self.cast("tester", "G")
        self.assertEqual(self.game.state.players[0].pool, [])

    def test_effects_on_opponents_permanents(self):
        self.new_game(players=3)
        self.put("elesh-norn-grand-cenobite")
        mine, theirs, others = (self.put("coat-of-arms", 0), self.put("solemn-simulacrum", 1), self.put("solemn-simulacrum", 2))
        self.assertEqual([self.seen(o)["power"] for o in (theirs, others)], [0, 0])


class StrictTest(unittest.TestCase):
    """A card parses completely or not at all, and the parser says which clause it couldn't read."""

    def problems(self, text, types="Creature", **details):
        result = parse(text, types, **details)
        self.assertEqual(result.clips is None, bool(result.problems))
        return result.problems

    def test_an_unknown_clause_stops_the_whole_card(self):
        self.assertEqual(self.problems("When this creature enters, draw a card. Frobnicate each opponent."),
                         ["Frobnicate each opponent"])

    def test_a_real_card_that_is_not_understood(self):
        self.assertTrue(parse_face(CARDS["coat-of-arms"], 0).problems)

    def test_keywords_the_engine_lacks(self):
        self.assertEqual(self.problems("Champion a creature", keywords=["Champion"]), ["Champion a creature"])

    def test_a_keyword_the_card_data_does_not_list(self):
        self.assertTrue(self.problems("Flying"))
        self.assertEqual(self.problems("Flying", keywords=["Flying"]), [])

    def test_words_that_are_not_creature_types(self):
        for text in ("Wibbles you control get +1/+1.", "Destroy target Wibble."):
            self.assertTrue(self.problems(text))

    def test_x_needs_a_value(self):
        self.assertTrue(self.problems("When this creature enters, draw X cards."))

    def test_an_ability_in_quotes(self):
        self.assertEqual(self.problems('Creatures you control have "{T}: Draw a card."'), [])
        self.assertTrue(self.problems('Creatures you control have "{T}: Draw a purple card."'))

    def test_a_pronoun_with_nothing_to_refer_to(self):
        self.assertTrue(self.problems("Destroy it.", "Sorcery"))

    def test_variable_size_without_the_rule_that_sets_it(self):
        data = card("Tester", "Creature", "{1}", "", pt=(1, 1))
        data["faces"][0]["power"] = {"raw": "*", "value": None}
        self.assertTrue(parse_face(data, 0).problems)

    def test_mana_with_strings_attached(self):
        self.assertTrue(self.problems("{T}: Add {G}. Spend this mana only on costs that contain {X}."))


class CoverageTest(unittest.TestCase):
    def test_hand_written_rules_come_before_the_parser(self):
        data = {**card("Inspiring Call", "Instant", "{2}{G}", "Draw a card.")}
        found = coverage({"cards": {"inspiring-call": data}})
        self.assertEqual(found["outdated"], ["Inspiring Call"])  # its rule file was written for other text

    def test_parsed_cards_are_covered(self):
        small = {"cards": {"sol-ring": CARDS["sol-ring"], "coat-of-arms": CARDS["coat-of-arms"]}}
        found = coverage(small)
        self.assertEqual((found["covered"], found["missing"]), (["Sol Ring"], ["Coat of Arms"]))
        rules = ClipsRules([small])
        self.assertTrue(rules.covers("sol-ring") and not rules.covers("coat-of-arms"))
        self.assertFalse(card_file("sol-ring").exists())


    def test_the_report_names_the_clauses_that_failed(self):
        small = {"cards": {"sol-ring": CARDS["sol-ring"], "coat-of-arms": CARDS["coat-of-arms"],
                           "inspiring-call": card("Inspiring Call", "Instant", "{2}{G}", "Draw a card.")}}
        text = "\n".join(describe_coverage(small))
        self.assertIn("Rules for 1 of 3 card faces: 0 written by hand, 1 read by the parser", text)
        self.assertIn("Coat of Arms: " + parse_face(CARDS["coat-of-arms"], 0).problems[0], text)
        self.assertIn("Inspiring Call: its hand-written rules are for older text", text)


class SnapshotTest(unittest.TestCase):
    """Every change in how a known card is read has to be looked at. After looking, save the new readings with:
    python3 -m magic3.parser decks/apology-tour-deck.json tests/fixtures/parser_cards.json -o tests/fixtures/parsed_cards.clp"""
    maxDiff = None

    def test_cards_are_read_as_they_were(self):
        cards = [*json.loads(REAL_DECK.read_text(encoding="utf-8"))["cards"].values(), *json.loads(FIXTURE.read_text(encoding="utf-8"))]
        saved = (Path(__file__).parent / "fixtures" / "parsed_cards.clp").read_text(encoding="utf-8")
        for name, text in split_readings(readings(cards)).items():
            with self.subTest(name):
                self.assertEqual(split_readings(saved).get(name), text, self.__doc__)
        self.assertEqual(split_readings(saved).keys(), split_readings(readings(cards)).keys())


if __name__ == "__main__":
    unittest.main()
