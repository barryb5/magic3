import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from magic3.importer.__main__ import main, with_playstyle
from magic3.importer.cards import convert_card
from magic3.importer.deck import CardsNotFound, build_deck, check_deck, find_tokens
from magic3.importer.scryfall import Scryfall
from magic3.importer.sources import (
    Decklist, DecklistError, Entry, archidekt_deck_id, moxfield_link, parse_archidekt, parse_text)

FIXTURES = Path(__file__).parent / "fixtures"
CARDS = json.loads((FIXTURES / "scryfall_cards.json").read_text(encoding="utf-8"))
ARCHIDEKT = json.loads((FIXTURES / "archidekt_deck.json").read_text(encoding="utf-8"))


def summary(decklist):
    return sorted((e.role, e.count, e.name) for e in decklist.entries)


class ArchidektTest(unittest.TestCase):
    def test_deck_id_from_link(self):
        for url in ("https://archidekt.com/decks/28976564/apology_tour_deck",
                    "https://www.archidekt.com/decks/28976564",
                    "archidekt.com/decks/28976564/x?view=table#main"):
            self.assertEqual(archidekt_deck_id(url), 28976564, url)

    def test_other_links_are_not_archidekt(self):
        for url in ("https://moxfield.com/decks/123", "deck.txt",
                    "https://example.com/?u=archidekt.com/decks/123"):
            self.assertIsNone(archidekt_deck_id(url), url)

    def test_first_category_decides_whether_a_card_is_in_the_deck(self):
        # Giant Killer is ["Maybeboard", "Removal"]: the second category must not count.
        deck = parse_archidekt(ARCHIDEKT)
        self.assertEqual(deck.name, "apology tour deck")
        self.assertEqual(summary(deck), [
            ("commander", 1, "Ms. Bumbleflower"), ("main", 1, "Aetherspouts"), ("main", 2, "Island")])
        self.assertEqual(deck.skipped, 2)

    def test_archidekt_sideboard_is_left_out_even_if_it_counts_as_part_of_the_deck(self):
        def item(name, *categories):
            return {"quantity": 2, "categories": list(categories), "companion": False, "card": {"uid": name, "oracleCard": {"name": name}}}
        data = {"id": 1, "name": "d", "categories": [{"name": name, "includedInDeck": True} for name in ("Sideboard", "SIDEBOARD", "Ramp")],
                "cards": [item("Opt", "Sideboard", "Ramp"), item("Ponder", "SIDEBOARD"), item("Sol Ring", "Ramp", "Sideboard"), item("Forest")]}
        deck = parse_archidekt(data)
        self.assertEqual(([entry.name for entry in deck.entries], deck.skipped), (["Sol Ring", "Forest"], 4))

    def test_entries_carry_the_scryfall_id(self):
        ids = {e.name: e.scryfall_id for e in parse_archidekt(ARCHIDEKT).entries}
        self.assertEqual(ids["Aetherspouts"], "b5cb6da6-d43b-4ad1-bb77-9eeb6d15240c")

    def test_entries_keep_their_categories(self):
        entries = {e.name: e.categories for e in parse_archidekt(ARCHIDEKT).entries}
        self.assertEqual(entries["Aetherspouts"], ["Protection", "Boardwipes"])

    def test_custom_cards_are_reported(self):
        data = {**ARCHIDEKT, "customCards": [{"name": "Homebrew"}]}
        self.assertEqual(len(parse_archidekt(data).warnings), 1)


class TextTest(unittest.TestCase):
    def test_counts_printings_and_comments(self):
        deck = parse_text("# mine\n1 Sol Ring (C21) 263\n5x Plains\n\nErase (Not the Urza's Legacy One)\n2 Forest *F*", "d")
        self.assertEqual(summary(deck), [
            ("main", 1, "Erase (Not the Urza's Legacy One)"), ("main", 1, "Sol Ring"),
            ("main", 2, "Forest"), ("main", 5, "Plains")])

    def test_section_headers(self):
        deck = parse_text("Commander\n1 Ms. Bumbleflower\n\nDeck\n1 Island\n\nSideboard:\n1 Opt", "d")
        self.assertEqual(summary(deck), [("commander", 1, "Ms. Bumbleflower"), ("main", 1, "Island")])
        self.assertEqual(deck.skipped, 1)

    def test_inline_markers(self):
        deck = parse_text("1 Ms. Bumbleflower *CMDR*\n1x Krenko, Mob Boss (ddt) 52 [Commander{top}]\n"
                          "1x Opt (dom) 60 [Maybeboard{noDeck}{noPrice},Draw]\n1x Ponder (lrw) 79 [Draw] ^Have,#37d67a^", "d")
        self.assertEqual(summary(deck), [
            ("commander", 1, "Krenko, Mob Boss"), ("commander", 1, "Ms. Bumbleflower"), ("main", 1, "Ponder")])

    def test_empty_list_is_an_error(self):
        with self.assertRaises(DecklistError):
            parse_text("\n# nothing\n", "d")


class MoxfieldTest(unittest.TestCase):
    """The lists that its deck page copies. None of them says which card is the commander."""
    REST = [f"{letter}-card" for letter in "ABCDEFGHIJKL"]

    def copied(self, *first, rest=REST, after=""):
        return "\n".join(f"1 {name} (PLST) CN2-{n}" for n, name in enumerate([*first, *rest])) + after

    def commanders(self, text, **how):
        return [e.name for e in parse_text(text, "d", **how).entries if e.role == "commander"]

    def test_link(self):
        for url in ("https://moxfield.com/decks/hC4s-vT_1", "www.moxfield.com/decks/hC4s-vT_1/primer", "https://moxfield.com/decks/hC4s-vT_1?x=1"):
            self.assertEqual(moxfield_link(url), "https://moxfield.com/decks/hC4s-vT_1")
        for url in ("https://archidekt.com/decks/123", "deck.txt", "https://example.com/?u=moxfield.com/decks/1"):
            self.assertIsNone(moxfield_link(url))

    def test_copy_for_moxfield_has_the_commander_before_the_sorted_rest(self):
        self.assertEqual(self.commanders(self.copied("Voja") + "\n\nSIDEBOARD:\n1 Forest (BLB) 279"), ["Voja"])
        self.assertEqual(self.commanders(self.copied("Tymna", "Thrasios")), ["Tymna", "Thrasios"])

    def test_a_list_in_any_order_has_no_commander_by_guess(self):
        self.assertEqual(self.commanders(self.copied("Voja", rest=self.REST[::-1])), [])
        self.assertEqual(self.commanders("1 Voja\n" + "\n".join(f"1 {name}" for name in self.REST)), [])

    def test_when_known_to_be_from_moxfield_the_first_is_the_commander(self):
        self.assertEqual(self.commanders(self.copied("Aardvark"), moxfield=True), ["Aardvark"])

    def test_plain_text_and_mtgo_have_it_last(self):
        cards = "\n".join(f"1 {name}" for name in self.REST)
        deck = parse_text(cards + "\n\nSIDEBOARD:\n1 Forest\n1 Swamp\n\n1 Voja", "d")
        self.assertEqual(([e.name for e in deck.entries if e.role == "commander"], deck.skipped), (["Voja"], 2))
        self.assertEqual(self.commanders("87 Forest\n" + cards + "\n\n1 Voja"), ["Voja"])
        self.assertEqual(self.commanders(cards + "\n\n1 Voja"), [])  # not a whole deck, so it may just be a gap

    def test_arena_names_the_deck_and_leaves_cards_out(self):
        deck = parse_text("About\nName My deck\n\nCommander\n1 Voja\n\nDeck\n1 Forest\n\nSideboard\n1 Opt", "")
        self.assertEqual((deck.name, summary(deck), deck.skipped), ("My deck", [("commander", 1, "Voja"), ("main", 1, "Forest")], 1))
        self.assertIn("Arena", deck.warnings[0])

    def test_two_sided_cards_have_one_slash(self):
        deck = parse_text("1 Fell the Profane / Fell Mire (MH3) 244\n1 Fire // Ice", "d")
        self.assertEqual([e.name for e in deck.entries], ["Fell the Profane // Fell Mire", "Fire // Ice"])


class ScryfallTest(unittest.TestCase):
    def client(self, *responses):
        self.sent, self.slept = [], []
        queue = list(responses)

        def transport(url, body):
            self.sent.append((url, body))
            return queue.pop(0)
        return Scryfall(transport, sleep=self.slept.append)

    def test_missing_cards_do_not_shift_the_others(self):
        client = self.client((200, {"data": [CARDS["Tarmogoyf"], CARDS["Delver of Secrets"]],
                                    "not_found": [{"name": "Nope"}]}))
        got = client.fetch([{"name": "Tarmogoyf"}, {"name": "Nope"}, {"name": "Insectile Aberration"}])
        self.assertEqual([c and c["name"] for c in got],
                         ["Tarmogoyf", None, "Delver of Secrets // Insectile Aberration"])

    def test_batches_of_75_with_a_pause_between(self):
        goyf = CARDS["Tarmogoyf"]
        client = self.client((200, {"data": [goyf] * 75, "not_found": []}), (200, {"data": [goyf], "not_found": []}))
        self.assertEqual(len(client.fetch([{"name": str(i)} for i in range(76)])), 76)
        self.assertEqual([len(body["identifiers"]) for _, body in self.sent], [75, 1])
        self.assertGreaterEqual(sum(self.slept), 0.5)

    def test_rate_limit_is_waited_out(self):
        client = self.client((429, {}), (200, {"data": [CARDS["Tarmogoyf"]], "not_found": []}))
        self.assertEqual(client.fetch([{"name": "Tarmogoyf"}])[0]["name"], "Tarmogoyf")
        self.assertGreater(sum(self.slept), 0)

    def test_split_card_is_requested_by_its_front_name(self):
        # Scryfall reports "Fire // Ice" as not found but accepts "Fire".
        client = self.client((200, {"data": [CARDS["Fire"]], "not_found": []}))
        client.fetch([{"name": "Fire // Ice"}])
        self.assertEqual(self.sent[0][1], {"identifiers": [{"name": "Fire"}]})


class ConvertTest(unittest.TestCase):
    def test_ordinary_card(self):
        card = convert_card(CARDS["Nazgûl"])
        face, = card["faces"]
        self.assertEqual(card["colorIdentity"], ["B"])
        self.assertEqual(face["manaCost"], {"raw": "{2}{B}", "symbols": ["2", "B"], "manaValue": 3})
        self.assertEqual((face["supertypes"], face["types"], face["subtypes"]),
                         ([], ["Creature"], ["Wraith", "Knight"]))
        self.assertEqual(face["power"], {"raw": "1", "value": 1})
        self.assertIn("the Ring tempts you", face["oracleText"])
        self.assertNotIn("loyalty", face)

    def test_variable_power_keeps_its_text(self):
        face, = convert_card(CARDS["Tarmogoyf"])["faces"]
        self.assertEqual(face["power"], {"raw": "*", "value": None})
        self.assertEqual(face["toughness"], {"raw": "1+*", "value": None})

    def test_several_types_and_no_mana_cost(self):
        face, = convert_card(CARDS["Dryad Arbor"])["faces"]
        self.assertEqual(face["types"], ["Land", "Creature"])
        self.assertIsNone(face["manaCost"])
        self.assertEqual(face["colors"], ["G"])

    def test_two_word_subtype(self):
        face, = convert_card(CARDS["The Tenth Doctor"])["faces"]
        self.assertEqual(face["supertypes"], ["Legendary"])
        self.assertEqual(face["subtypes"], ["Time Lord", "Doctor"])

    def test_loyalty(self):
        face, = convert_card(CARDS["Jace, the Mind Sculptor"])["faces"]
        self.assertEqual(face["loyalty"], {"raw": "3", "value": 3})

    def test_transform_faces(self):
        card = convert_card(CARDS["Delver of Secrets"])
        self.assertEqual(card["layout"], "transform")
        self.assertEqual([f["name"] for f in card["faces"]], ["Delver of Secrets", "Insectile Aberration"])
        self.assertIsNone(card["faces"][1]["manaCost"])
        self.assertEqual(card["faces"][1]["power"]["value"], 3)

    def test_split_faces_get_their_own_colors(self):
        card = convert_card(CARDS["Fire"])
        self.assertEqual([f["colors"] for f in card["faces"]], [["R"], ["U"]])
        self.assertEqual(card["manaValue"], 4)

    def test_reversible_card_becomes_one_ordinary_card(self):
        card = convert_card(CARDS["Adrix and Nev, Twincasters"])
        self.assertEqual((card["name"], card["layout"], len(card["faces"])), ("Adrix and Nev, Twincasters", "normal", 1))
        self.assertEqual(card["oracleId"], "12a6cad9-eb42-43bd-9e68-aaf862cd83db")
        self.assertEqual(card["manaValue"], 4)

    def test_hybrid_phyrexian_and_x_mana_value(self):
        raw = {**CARDS["Tarmogoyf"], "mana_cost": "{X}{2/W}{G/U}{B/P}{10}"}
        face, = convert_card(raw)["faces"]
        self.assertEqual(face["manaCost"]["symbols"], ["X", "2/W", "G/U", "B/P", "10"])
        self.assertEqual(face["manaCost"]["manaValue"], 14)

    def test_unknown_fields_are_kept(self):
        self.assertEqual(convert_card({**CARDS["Tarmogoyf"], "intellect": "7"})["extra"], {"intellect": "7"})
        self.assertEqual(convert_card(CARDS["Tarmogoyf"])["extra"], {})


def deck_of(text, cards=CARDS):
    """Build a deck from the fixture cards, looked up by front face name."""
    decklist = parse_text(text, "Test deck")
    raw = [cards.get(e.name) for e in decklist.entries]
    return build_deck(decklist, raw, suggest=lambda name: "Tarmogoyf")


class BuildTest(unittest.TestCase):
    def test_deck_shape(self):
        deck = deck_of("Commander\n1 Tymna the Weaver\nDeck\n1 Tarmogoyf\n1 Nazgûl")
        self.assertEqual(deck["name"], "Test deck")
        self.assertEqual(deck["commanders"], ["tymna-the-weaver"])
        self.assertEqual(deck["main"], [{"count": 1, "card": "nazgul"}, {"count": 1, "card": "tarmogoyf"}])
        self.assertEqual(set(deck["cards"]), {"tymna-the-weaver", "tarmogoyf", "nazgul"})
        json.dumps(deck)

    def test_a_playstyle_is_saved_and_kept_when_the_deck_is_imported_again(self):
        self.assertEqual(with_playstyle({"name": "x", "cards": {}}, "aggro", None), {"name": "x", "playstyle": "aggro", "cards": {}})
        self.assertEqual(with_playstyle({"name": "x"}, None, {"playstyle": "control"})["playstyle"], "control")
        self.assertEqual(with_playstyle({"name": "x"}, "value", {"playstyle": "control"})["playstyle"], "value")
        self.assertNotIn("playstyle", with_playstyle({"name": "x"}, None, None))

    def test_categories_are_saved_when_there_are_any(self):
        aetherspouts, tarmogoyf = CARDS["Aetherspouts"], CARDS["Tarmogoyf"]
        entries = [Entry("Aetherspouts", 1, categories=["Protection", "Boardwipes"]), Entry("Tarmogoyf", 1)]
        deck = build_deck(Decklist("d", entries, "text"), [aetherspouts, tarmogoyf], None)
        self.assertEqual(deck["main"], [{"count": 1, "card": "aetherspouts", "categories": ["Protection", "Boardwipes"]},
                                        {"count": 1, "card": "tarmogoyf"}])

    def test_same_card_listed_twice_is_merged(self):
        self.assertEqual(deck_of("2 Relentless Rats\n3 Relentless Rats")["main"],
                         [{"count": 5, "card": "relentless-rats"}])

    def test_all_unknown_names_are_listed_with_suggestions(self):
        with self.assertRaises(CardsNotFound) as caught:
            deck_of("1 Tarmogoyff\n1 Tarmogoyf\n1 Zzz")
        self.assertEqual(caught.exception.missing, {"Tarmogoyff": "Tarmogoyf", "Zzz": "Tarmogoyf"})


class TokensTest(unittest.TestCase):
    BIRD = {"id": "b1", "name": "Bird", "layout": "token", "colors": ["U"], "power": "1", "toughness": "1", "type_line": "Token Creature — Bird"}
    FOOD = {"id": "f1", "name": "Food", "layout": "token", "colors": [], "type_line": "Token Artifact — Food"}

    def found(self, raw, reply):
        self.asked = []
        def fetch(identifiers):
            self.asked += [i["id"] for i in identifiers]
            return reply
        return find_tokens(raw, fetch)

    def test_the_tokens_that_cards_make_are_found_once(self):
        parts = [{"component": "token", "id": "b1"}, {"component": "combo_piece", "id": "x"}, {"component": "token", "id": "f1"}]
        found = self.found([{"all_parts": parts}, {"all_parts": parts[:1]}, {}, None], [self.BIRD, self.FOOD])
        self.assertEqual(self.asked, ["b1", "f1"])
        self.assertEqual(found, [{"name": "Bird", "scryfallId": "b1", "side": "front", "colors": ["U"], "power": "1", "toughness": "1"},
                                 {"name": "Food", "scryfallId": "f1", "side": "front", "colors": []}])

    def test_the_same_token_from_two_sets_is_kept_once(self):
        parts = [{"component": "token", "id": "b1"}, {"component": "token", "id": "b2"}]
        self.assertEqual(len(self.found([{"all_parts": parts}], [self.BIRD, {**self.BIRD, "id": "b2"}])), 1)

    def test_a_token_with_two_sides_is_two(self):
        both = {"id": "d1", "name": "Bird // Food", "layout": "double_faced_token", "card_faces": [self.BIRD, self.FOOD]}
        found = self.found([{"all_parts": [{"component": "token", "id": "d1"}]}], [both])
        self.assertEqual([(t["name"], t["side"], t["scryfallId"]) for t in found], [("Bird", "front", "d1"), ("Food", "back", "d1")])

    def test_nothing_is_asked_when_no_card_makes_any(self):
        self.assertEqual((self.found([{}], []), self.asked), ([], []))


class CheckTest(unittest.TestCase):
    """Each deck breaks exactly the rule named, so exactly one warning is expected."""

    def check(self, text, cards=CARDS):
        return check_deck(deck_of(text, cards))

    def test_legal_deck_has_no_warnings(self):
        self.assertEqual(self.check("1 Tymna the Weaver *CMDR*\n99 Relentless Rats"), [])

    def test_size(self):
        warning, = self.check("1 Tymna the Weaver *CMDR*\n98 Relentless Rats")
        self.assertIn("99", warning)

    def test_singleton(self):
        warning, = self.check("1 Tymna the Weaver *CMDR*\n2 Nazgûl\n1 Aetherspouts\n96 Relentless Rats",
                              {**CARDS, "Nazgûl": {**CARDS["Nazgûl"], "oracle_text": ""},
                               "Aetherspouts": {**CARDS["Aetherspouts"], "color_identity": []}})
        self.assertIn("Nazgûl", warning)

    def test_limited_copies(self):
        self.assertEqual(self.check("1 Tymna the Weaver *CMDR*\n9 Nazgûl\n90 Relentless Rats"), [])
        warning, = self.check("1 Tymna the Weaver *CMDR*\n10 Nazgûl\n89 Relentless Rats")
        self.assertIn("Nazgûl", warning)

    def test_color_identity(self):
        warning, = self.check("1 Tymna the Weaver *CMDR*\n1 Tarmogoyf\n98 Relentless Rats")
        self.assertIn("Tarmogoyf", warning)

    def test_no_commander(self):
        warning, = self.check("100 Relentless Rats")
        self.assertIn("commander", warning.lower())

    def test_ineligible_commander(self):
        warning, = self.check("1 Nazgûl *CMDR*\n99 Relentless Rats")
        self.assertIn("Nazgûl", warning)

    def test_banned_card(self):
        banned = copy.deepcopy(CARDS)
        banned["Relentless Rats"]["legalities"]["commander"] = "banned"
        warning, = self.check("1 Tymna the Weaver *CMDR*\n99 Relentless Rats", banned)
        self.assertIn("banned", warning)

    def test_pairs_that_work(self):
        black = {**CARDS, "Relentless Rats": {**CARDS["Relentless Rats"], "color_identity": []}}
        for pair in (("The Tenth Doctor", "Rose Tyler"), ("Wilson, Refined Grizzly", "Raised by Giants")):
            text = "".join(f"1 {name} *CMDR*\n" for name in pair) + "98 Relentless Rats"
            self.assertEqual(self.check(text, black), [], pair)

    def test_pairs_that_do_not_work(self):
        # Plain partner, "partner with" and "friends forever" do not mix.
        black = {**CARDS, "Relentless Rats": {**CARDS["Relentless Rats"], "color_identity": []}}
        for pair in (("Tymna the Weaver", "Pir, Imaginative Rascal"), ("Tymna the Weaver", "Wernog, Rider's Chaplain"),
                     ("Tymna the Weaver", "Rose Tyler")):
            text = "".join(f"1 {name} *CMDR*\n" for name in pair) + "98 Relentless Rats"
            self.assertEqual(len(self.check(text, black)), 1, pair)


class CommandLineTest(unittest.TestCase):
    def test_import_prints_what_the_rules_cover(self):
        def transport(url, body):
            return 200, {"data": [CARDS["Tarmogoyf"]], "not_found": []}
        with tempfile.TemporaryDirectory() as folder:
            source, saved = Path(folder) / "list.txt", Path(folder) / "deck.json"
            source.write_text("1 Tarmogoyf\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(main([str(source), "-o", str(saved), "--bracket", "3"], transport, lambda seconds: None), 0)
        self.assertRegex(printed.getvalue(), r"Rules for \d of \d card faces")

    def test_a_list_copied_from_moxfield_is_pasted(self):
        def transport(url, body):
            self.assertNotIn("moxfield", url)
            return 200, {"data": [CARDS["Tarmogoyf"]], "not_found": []}
        with tempfile.TemporaryDirectory() as folder:
            for more, name in (([], "Tarmogoyf"), (["--name", "Goyf deck"], "Goyf deck")):
                saved = Path(folder) / "deck.json"
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(["https://moxfield.com/decks/abc", "--paste", "--bracket", "3", "-o", str(saved), *more], transport,
                                          lambda seconds: None, paste=lambda: "1 Tarmogoyf (MM3) 1"), 0)
                deck = json.loads(saved.read_text(encoding="utf-8"))
                self.assertEqual((deck["name"], deck["source"], deck["commanders"]), (name, "https://moxfield.com/decks/abc", ["tarmogoyf"]))


if __name__ == "__main__":
    unittest.main()
