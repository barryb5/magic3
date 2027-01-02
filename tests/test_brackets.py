"""Brackets: which decks may meet, where a deck's file says so, and how an import learns it."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from magic3.brackets import BRACKETS, BracketError, bracket_of, check_brackets, check_one_bracket
from magic3.importer.__main__ import main as import_deck
from magic3.server import __main__ as server
from tests.test_engine import deck
from tests.test_importer import CARDS

DECKS = Path(__file__).parent.parent / "decks"
RATED = {"voja-jaws-of-the-conclave": 4, "valgavoth-harrower-of-souls": 4, "fatass-creatures": 4, "big-balls-casino": 4,
         "apology-tour-deck": 3, "grix-dix": 3, "shelob-fr": 3}


def rated(bracket, **more):
    return {**deck(), **({} if bracket is None else {"bracket": bracket}), **more}


class SavedDecksTest(unittest.TestCase):
    def test_every_deck_has_a_bracket(self):
        for path in DECKS.glob("*.json"):
            self.assertIn(bracket_of(json.loads(path.read_text(encoding="utf-8"))), BRACKETS, path.name)

    def test_they_have_the_brackets_they_were_given(self):
        for name, bracket in RATED.items():
            self.assertEqual(json.loads((DECKS / f"{name}.json").read_text(encoding="utf-8"))["bracket"], bracket, name)

    def test_big_balls_casino_is_the_etali_deck(self):
        casino = json.loads((DECKS / "big-balls-casino.json").read_text(encoding="utf-8"))
        names = [casino["cards"][key]["faces"][0]["name"] for key in casino["commanders"]]
        self.assertEqual((names, casino["bracket"]), (["Etali, Primal Conqueror"], 4))


class CheckTest(unittest.TestCase):
    def test_only_whole_numbers_from_1_to_5_are_brackets(self):
        self.assertEqual([bracket_of({"bracket": n}) for n in (1, 5)], [1, 5])
        for wrong in (0, 6, "4", 4.0, True, None, [4]):
            self.assertIsNone(bracket_of({"bracket": wrong}), repr(wrong))
        self.assertIsNone(bracket_of({}))

    def test_files_without_a_good_bracket_are_named(self):
        with self.assertRaises(BracketError) as caught:
            check_brackets([("good.json", rated(3)), ("none.json", rated(None)), ("nine.json", rated(9))])
        self.assertIn("none.json has none", str(caught.exception))
        self.assertIn("nine.json has 9", str(caught.exception))
        self.assertNotIn("good.json", str(caught.exception))

    def test_decks_of_two_brackets_are_named_with_them(self):
        with self.assertRaises(BracketError) as caught:
            check_one_bracket([("a.json", rated(3)), ("b.json", rated(4))])
        self.assertIn("a.json is bracket 3, b.json is bracket 4", str(caught.exception))

    def test_one_deck_against_itself_needs_no_bracket(self):
        check_one_bracket([("a.json", rated(None))] * 4)
        check_one_bracket([("a.json", rated(3)), ("b.json", rated(3, name="other"))])


class ServerCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def file(self, name, bracket):
        path = self.folder / f"{name}.json"
        path.write_text(json.dumps(rated(bracket, name=name)), encoding="utf-8")
        return str(path)

    def run_server(self, *args):
        """(whether it got as far as playing, what it printed)"""
        said = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        began = mock.Mock(side_effect=KeyboardInterrupt)
        with mock.patch.multiple(server, serve=began, watch=began, Server=began), \
                contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            try:
                server.main([*args, "--replays", str(self.folder / "replays")])
            except SystemExit as stop:
                self.assertEqual(stop.code, 2)
            except KeyboardInterrupt:
                pass
        said.seek(0)
        return began.called, " ".join(said.read().split())


class SeatedTest(ServerCase):
    def test_mixed_brackets_are_refused(self):
        paths = [self.file("a", 3), self.file("b", 4)]
        for more in (["--watch"], ["--bots", "1"]):
            began, said = self.run_server(*paths, *more)
            self.assertFalse(began)
            self.assertIn("a.json is bracket 3", said)
            self.assertIn("b.json is bracket 4", said)

    def test_a_missing_bracket_is_refused_if_decks_differ(self):
        began, said = self.run_server(self.file("a", 3), self.file("b", None), "--watch")
        self.assertFalse(began)
        self.assertIn("b.json has none", said)

    def test_decks_of_one_bracket_and_copies_of_one_deck_play(self):
        alone = self.file("a", None)
        for args in ([alone], [alone, alone, alone], [self.file("b", 3), self.file("c", 3)]):
            for more in (["--watch"], ["--bots", "1"]):
                self.assertTrue(self.run_server(*args, *more)[0], (args, more))


class LeagueCommandTest(ServerCase):
    def test_a_bracket_that_cant_fill_a_pod_sits_out(self):
        paths = [self.file(name, 4 if name in "abcd" else 3) for name in "abcdefg"]
        began, said = self.run_server("--league", *paths)
        self.assertTrue(began)
        self.assertIn("Bracket 3 sits out, as a pod needs 4 decks and it has 3: e, f, g", said)
        self.assertNotIn("Bracket 4 sits out", said)

    def test_it_stops_if_no_bracket_can_fill_a_pod(self):
        began, said = self.run_server("--league", *[self.file(name, 3 + (name in "abc")) for name in "abcdef"])
        self.assertFalse(began)
        self.assertIn("no bracket has the 4 decks a pod needs: bracket 3 has d, e, f; bracket 4 has a, b, c", said)
        self.assertFalse((self.folder / "replays").exists())

    def test_a_missing_bracket_stops_it(self):
        began, said = self.run_server("--league", *[self.file(name, 3) for name in "abcd"], self.file("e", None))
        self.assertFalse(began)
        self.assertIn("e.json has none", said)


class ImportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source, self.saved = Path(folder.name) / "list.txt", Path(folder.name) / "new" / "deck.json"
        self.source.write_text("1 Tarmogoyf\n", encoding="utf-8")

    def run_import(self, *more):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = import_deck([str(self.source), "-o", str(self.saved), *more],
                               lambda url, body: (200, {"data": [CARDS["Tarmogoyf"]], "not_found": []}), lambda seconds: None)
        return code, err.getvalue()

    def saved_bracket(self):
        return json.loads(self.saved.read_text(encoding="utf-8"))["bracket"]

    def test_it_is_saved_then_kept_unless_another_is_given(self):
        for more, bracket in ((["--bracket", "4"], 4), ([], 4), (["--playstyle", "aggro"], 4), (["--bracket", "2"], 2), ([], 2)):
            self.assertEqual(self.run_import(*more)[0], 0)
            self.assertEqual(self.saved_bracket(), bracket)

    def test_without_one_nothing_is_written(self):
        code, err = self.run_import()
        self.assertEqual(code, 1)
        self.assertIn("--bracket", err)
        self.assertFalse(self.saved.parent.exists())

    def test_a_file_without_a_good_one_is_left_as_it_was(self):
        self.saved.parent.mkdir()
        for before in ('{"name": "old"}', '{"bracket": 9}'):
            self.saved.write_text(before, encoding="utf-8")
            self.assertEqual(self.run_import()[0], 1)
            self.assertEqual(self.saved.read_text(encoding="utf-8"), before)

    def test_only_1_to_5_can_be_given(self):
        for wrong in ("0", "6", "high"):
            with self.assertRaises(SystemExit) as stop:
                self.run_import("--bracket", wrong)
            self.assertNotEqual(stop.exception.code, 0)
        self.assertFalse(self.saved.exists())


if __name__ == "__main__":
    unittest.main()
