import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from magic3.importer.__main__ import main
from tests.test_importer import ARCHIDEKT, CARDS

BY_ID = {c["id"]: c for c in CARDS.values()}


def web(url, body):
    """Stands in for both sites, answering with saved real replies."""
    if url == "https://archidekt.com/api/decks/28976564/":
        return 200, ARCHIDEKT
    if url.startswith("https://archidekt.com/"):
        return 404, {"error": "Deck not found."}
    if url.endswith("/cards/collection"):
        data, missing = [], []
        for i in body["identifiers"]:
            # Cards without a saved reply are answered with Aetherspouts.
            card = BY_ID.get(i["id"], CARDS["Aetherspouts"]) if "id" in i else CARDS.get(i["name"])
            data.append(card) if card else missing.append(i)
        return 200, {"data": data, "not_found": missing}
    return 200, CARDS["Tarmogoyf"]


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def run_command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(a) for a in args], transport=web, sleep=lambda s: None)
        return code, out.getvalue(), err.getvalue()

    def test_archidekt_link(self):
        path = self.folder / "new" / "deck.json"
        code, out, _ = self.run_command("https://archidekt.com/decks/28976564/apology_tour_deck", "--bracket", 3, "-o", path)
        self.assertEqual(code, 0)
        deck = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(deck["name"], "apology tour deck")
        self.assertEqual(deck["source"], "https://archidekt.com/decks/28976564")
        self.assertIn("Skipped 2", out)
        self.assertIn("not 100", out)

    def test_text_file_is_named_after_the_file(self):
        source, path = self.folder / "goyf.txt", self.folder / "out.json"
        source.write_text("1 Tarmogoyf\n", encoding="utf-8")
        self.assertEqual(self.run_command(source, "--bracket", 3, "-o", path)[0], 0)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["name"], "goyf")

    def test_problems_are_reported_without_writing_a_file(self):
        typo = self.folder / "typo.txt"
        typo.write_text("1 Tarmogoyff\n", encoding="utf-8")
        path = self.folder / "out.json"
        for source, message in ((typo, "did you mean Tarmogoyf?"),
                                ("https://archidekt.com/decks/1", "Deck not found"),
                                (self.folder / "absent.txt", "absent.txt"),
                                ("https://moxfield.com/decks/abc", "Copy for Moxfield"), ("https://example.com/decks/abc", "Archidekt")):
            code, _, err = self.run_command(source, "--bracket", 3, "-o", path)
            self.assertEqual(code, 1, source)
            self.assertIn(message, err)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
