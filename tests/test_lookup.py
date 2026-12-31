import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from magic3.lookup import RULES_TEXT, main

CODE = '''"""Moves things about."""
LIMITS = {"hand": 7,
          "land": 1}


@effect(r"shuffle (.+)")
def _shuffle(game, match):
    """Mixes up a library (rule 701.24a)."""
    return game.shuffle(match[1])


class Library:
    """A pile of cards."""
    TOP = 0

    def draw(self):
        """Takes the top card."""
        def inner():
            return 1
        return inner()

    def __len__(self):
        return 0
'''
CLIPS = '''; Things (rule 701.24a).

(deftemplate pile (slot size))   ; how many

; Shuffles; "twice" (rule 701.24).
(defrule shuffle-twice
   (pile (size ?n))   ; not a close: )
   =>
   (assert (note (name "a ) and a ; in text"))))

(defrule after (pile) => )
'''
RULES = """Contents

7. Additional Rules
701. Keyword Actions

701.24. Shuffle
701.24a To shuffle is to mix up a pile.
Example: Someone mixes up a pile.

701.24b A second made-up rule about piles.

701.240. Unrelated
"""


class LookupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("magic3/library.py", CODE)
        self.write("magic3/rules/1-pile.clp", CLIPS)

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def look(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(list(args), self.root), code)
        return out.getvalue()

    def test_a_function_is_printed_whole_with_what_decorates_it(self):
        self.assertEqual(self.look("_shuffle"), "== magic3/library.py:6 _shuffle\n" + "\n".join(CODE.splitlines()[5:9]) + "\n")

    def test_a_method_by_either_name(self):
        shown = self.look("Library.draw")
        self.assertEqual(shown, self.look("draw"))
        self.assertTrue(shown.startswith("== magic3/library.py:16 Library.draw\n    def draw(self):"))
        self.assertIn("return inner()", shown)
        self.assertNotIn("__len__", shown)

    def test_a_class_lists_its_methods_without_their_code(self):
        shown = self.look("Library")
        self.assertIn('"""A pile of cards."""', shown)
        self.assertIn("magic3/library.py:16 Library.draw", shown)
        self.assertNotIn("return", shown)

    def test_a_constant(self):
        self.assertEqual(self.look("LIMITS"), '== magic3/library.py:2 LIMITS\nLIMITS = {"hand": 7,\n          "land": 1}\n')
        self.assertIn("TOP = 0", self.look("Library.TOP"))

    def test_a_clips_rule_with_the_comment_above_it(self):
        self.assertEqual(self.look("shuffle-twice"), "== magic3/rules/1-pile.clp:5 shuffle-twice\n" + "\n".join(CLIPS.splitlines()[4:9]) + "\n")

    def test_a_template_with_the_comment_beside_it(self):
        self.assertIn("(deftemplate pile (slot size))   ; how many\n", self.look("pile"))

    def test_several_names_at_once(self):
        shown = self.look("LIMITS", "after")
        self.assertIn("LIMITS =", shown)
        self.assertIn("(defrule after", shown)

    def test_a_name_used_many_times_is_only_listed(self):
        for n in range(5):
            self.write(f"magic3/m{n}.py", "def move():\n    return 'moved'\n")
        shown = self.look("move")
        self.assertEqual(len(shown.splitlines()), 6)
        self.assertIn("magic3/m3.py:1 move", shown)
        self.assertNotIn("moved", shown)
        self.assertIn("moved", self.look("magic3/m3.py:move"))

    def test_a_file_shows_its_outline(self):
        shown = self.look("magic3/library.py")
        self.assertIn("magic3/library.py: Moves things about.", shown)
        self.assertIn("6 _shuffle: Mixes up a library (rule 701.24a).", shown)
        self.assertIn("16 Library.draw: Takes the top card.", shown)
        self.assertNotIn("inner", shown)
        self.assertEqual(shown, self.look("library.py"))
        self.assertIn("5 shuffle-twice: Shuffles", self.look("1-pile.clp"))

    def test_words_find_the_best_places_first(self):
        shown = self.look("top card").splitlines()
        self.assertIn("magic3/library.py:16 Library.draw: Takes the top card.", shown[0])

    def test_words_can_find_a_file_as_a_whole(self):
        self.assertEqual(self.look("moves things about").splitlines()[0], "magic3/library.py: Moves things about.")

    def test_words_match_other_forms_of_them(self):
        self.assertIn("_shuffle", self.look("shuffling a library"))

    def test_words_with_punctuation_are_not_search_syntax(self):
        self.assertIn("_shuffle", self.look('"shuffle" AND (library* -'))

    def test_nothing_found(self):
        self.assertIn("Nothing found for 'zebra'", self.look("zebra", code=1))
        self.assertIn("Nothing found for '...'", self.look("...", code=1))

    def test_a_magic_rule_with_its_parts_and_where_it_is_used(self):
        self.write(RULES_TEXT, RULES)
        shown = self.look("701.24")
        self.assertIn("701.24. Shuffle\n701.24a To shuffle is to mix up a pile.\nExample: Someone mixes up a pile.\n701.24b", shown)
        self.assertNotIn("Unrelated", shown)
        self.assertIn("magic3/library.py:6 _shuffle", shown)
        self.assertIn("magic3/rules/1-pile.clp:5 shuffle-twice", shown)

    def test_one_part_of_a_magic_rule(self):
        self.write(RULES_TEXT, RULES)
        shown = self.look("701.24a")
        self.assertIn("mix up a pile", shown)
        self.assertNotIn("second", shown)
        self.assertNotIn("shuffle-twice", shown)

    def test_without_the_rules_text_it_says_so_and_shows_where_it_is_used(self):
        shown = self.look("701.24a")
        self.assertIn(f"No rules text. Save it as {RULES_TEXT}", shown)
        self.assertIn("_shuffle", shown)

    def test_words_find_magic_rules_too(self):
        self.write(RULES_TEXT, RULES)
        self.assertIn("rule 701.24a: To shuffle is to mix up a pile.", self.look("mix pile"))

    def test_the_real_project(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["older_roles", "sorcerer-role-trigger", "704.5z"]), 0)
        for text in ("def older_roles(game):", "(defrule sorcerer-role-trigger", "tests/test_roles.py"):
            self.assertIn(text, out.getvalue())


if __name__ == "__main__":
    unittest.main()
