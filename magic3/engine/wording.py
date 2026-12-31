"""Changes to the words of a card (rule 612), which are layer 3 of rule 613.

`reworded` gives a face with one word replaced by another, wherever it is used as that kind of word: in its rules text and,
for a type, its type line. Never in a name. Its rules go by a key of their own, which Game.reword has them read for.
"""
import functools
import json
import re

from ..importer.deck import card_key
from ..parser.words import BASIC_LAND_TYPES, COLORS, CREATURE_TYPES, SUBTYPES

CHOICES = {"color": list(COLORS), "land": BASIC_LAND_TYPES, "creature": sorted(CREATURE_TYPES)}  # what one word may become
MANY = {word: form for form, word in SUBTYPES.items() if form != word}  # Elf -> Elves


def words_in(face, kind):
    """The words of this kind that the face has, which are the only ones worth replacing."""
    return [word for word in CHOICES[kind] if reworded(face, kind, word, None) is not face]


def reworded(face, kind, old, new):
    """The face with the word `new` for `old`. Without `new`, a face that differs if it has the word at all."""
    return _reworded(json.dumps(face, sort_keys=True), kind, old, new) or face


@functools.lru_cache(4096)
def _reworded(face, kind, old, new):
    face = json.loads(face)
    text = _replace(face["oracleText"], face["name"], kind, old, new or "~")
    subtypes = list(dict.fromkeys(new or "~" if name == old else name for name in face["subtypes"])) if kind != "color" else face["subtypes"]
    if text == face["oracleText"] and subtypes == face["subtypes"]:
        return None
    key = face.get("rules") or card_key(face["name"])
    return {**face, "oracleText": text, "subtypes": subtypes, "rules": f"{key}-as-{old}-{new}".lower()}


def _replace(text, name, kind, old, new):
    forms = {old: new} if kind == "color" else {MANY.get(old, old): MANY.get(new, new), old: new}
    pattern = "|".join(sorted(map(re.escape, forms), key=len, reverse=True))
    if kind == "land":
        pattern = rf"(?:{pattern})(?:walk)?"

    def swap(match):
        if match["name"]:
            return match[0]
        word = match["word"]
        walk = "walk" if word.lower().endswith("walk") else ""
        base = word[:-4] if walk else word
        changed = forms[next(form for form in forms if form.lower() == base.lower())]
        if old == MANY.get(old, old) and kind != "color" and not walk and not match["article"] and new in MANY \
                and re.search(r"\b(?:all|other|many|control|two|three|are) *$|^$", text[:match.start("word")].split("\n")[-1], re.I):
            changed = MANY[new]  # the old word is the same for one and for many
        changed = changed[0].upper() + changed[1:] if word[0].isupper() else changed.lower()
        article = match["article"] or ""
        if article:
            article = article[0] + ("n" if changed[0] in "AEIOaeio" else "")  + " "
        return article + (match["non"] or "") + changed + walk
    return re.sub(rf"(?P<name>{re.escape(name)})|\b(?P<article>[Aa]n? )?(?P<non>non-?)?(?P<word>{pattern})\b", swap, text, flags=re.I if kind != "creature" else 0)
