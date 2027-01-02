"""Reads noun phrases such as "other nonland permanents you control with mana value 3 or less".

Each becomes a Things: a kind of whiteboard fact, and tests on it written in CLIPS. A test names a slot as {slot}, so the
same tests can be written as a pattern to match, or as a query that counts.
"""
import re
from dataclasses import dataclass, field

from .words import CARD_TYPES, COLORS, COUNTERS, KEYWORDS, NUMBERS, SPELL_TYPES, SUBTYPES, SUPERTYPES

LISTS = {"types", "subtypes", "supertypes", "colors", "keywords", "counters", "target-objects"}  # slots that hold several values
NUMBER = "|".join(sorted(NUMBERS, key=len, reverse=True)) + r"|\d+"


class Unread(Exception):
    """This text doesn't fit the grammar. The argument is the text."""


def number(word):
    if word.isdigit():
        return int(word)
    if word.lower() in NUMBERS:
        return NUMBERS[word.lower()]
    raise Unread(word)


@dataclass
class Things:
    kind: str = "permanent"  # or zone-card, stack-item
    tests: list = field(default_factory=list)
    affects: dict | None = field(default_factory=dict)  # the same as an effect fact's description, if it can say it

    def pattern(self, var, extra=()):
        """Patterns that match one of these, with its ID as ?var. `extra` lists more slots to put in, as CLIPS text."""
        tests = " ".join(self.tests)
        slots = sorted(set(re.findall(r"\{([\w-]+)\}", tests)) - {"id"})
        bound = {slot: f"$?{var}-{slot}" if slot in LISTS else f"?{var}-{slot}" for slot in slots}
        text = f"({self.kind} (id ?{var})"
        text += "".join(f" ({slot} {name})" for slot, name in bound.items())
        text += "".join(f" {slot}" for slot in extra) + (" (left FALSE)" if self.kind == "permanent" else "") + ")"
        if not self.tests:
            return [text]
        names = {slot: name.replace("$", "") for slot, name in bound.items()}
        return [text, f"(test {_all(self.tests).format(id=f'?{var}', **names)})"]

    def query(self):
        """A CLIPS expression for the condition that a fact ?f is one of these."""
        tests = [*self.tests, *(["(eq {left} FALSE)"] if self.kind == "permanent" else [])]
        return re.sub(r"\{([\w-]+)\}", r"?f:\1", _all(tests))

    def count(self):
        return f"(length$ (find-all-facts ((?f {self.kind})) {self.query()}))"

    def add(self, test, **affects):
        """`affects` is the same test for an effect's description, or nothing if it has no way to say this."""
        self.tests.append(test)
        name, value = next(iter(affects.items()), (None, None))
        name = name and name.replace("_", "-")
        if self.affects is not None:
            self.affects = {**self.affects, name: value} if name and name not in self.affects else None


def _all(tests):
    return tests[0] if len(tests) == 1 else f"(and {' '.join(tests)})" if tests else "TRUE"


def _any(tests):
    return tests[0] if len(tests) == 1 else f"(or {' '.join(tests)})"


# --- What follows the noun ---

COMPARE = {"or less": "<=", "or fewer": "<=", "or greater": ">=", "or more": ">=", "": "="}
OWNERS = {"you control": ("(eq {controller} ?c)", "you"), "an opponent controls": ("(neq {controller} ?c)", "opponent"),
          "your opponents control": ("(neq {controller} ?c)", "opponent"),
          "you don't control": ("(neq {controller} ?c)", "opponent")}
KEYWORD = "|".join(k.replace("-", " ") for k in KEYWORDS)
COUNTER = "|".join(map(re.escape, COUNTERS))
GRAVEYARDS = {"your graveyard": "(eq {owner} ?c)", "a graveyard": None, "graveyards": None, "all graveyards": None,
              "an opponent's graveyard": "(neq {owner} ?c)"}
AFTER = []


def after(pattern):
    def keep(fn):
        AFTER.append((re.compile(rf"(.+) (?:{pattern})"), fn))
        return fn
    return keep


@after(rf"({'|'.join(OWNERS)})")
def _controller(things, match):
    test, who = OWNERS[match[2]]
    things.add(test, controller=who)


@after(r"enchanted player controls")
def _enchanted_controls(things, match):
    things.add("(eq {controller} ?attached-player)")


@after(r"attacking you")
def _attacking_you(things, match):
    things.add("(and (eq {attacking} ?c) (eq {attacked} nil))")


@after(r"(?:it's|~ is) blocking")
def _blocked_by_it(things, match):
    things.add("(member$ {id} (blocked-by ?self))")


@after(r"you own")
def _owned(things, match):
    things.add("(eq {owner} ?c)", owner="you")


@after(r"you control but don't own")
def _borrowed(things, match):
    things.add("(and (eq {controller} ?c) (neq {owner} ?c))")


@after(r"defending player controls")
def _defending_controls(things, match):
    things.add("(eq {controller} (defending-player ?self))")


@after(r"that attacked this turn")
def _has_attacked(things, match):
    things.add("(any-factp ((?n note)) (and (eq ?n:name attacked) (eq (nth$ 1 ?n:data) {id})))")


@after(r"on the battlefield")
def _on_battlefield(things, match):
    pass


@after(rf"(?:from|in) ({'|'.join(GRAVEYARDS)})")
def _graveyard(things, match):
    things.kind, things.affects = "zone-card", None
    things.tests.append("(eq {zone} graveyard)")
    if test := GRAVEYARDS[match[2]]:
        things.tests.append(test)


@after(rf"with ((?:{KEYWORD})(?:(?: or|,|, or) (?:{KEYWORD}))*)")
def _has_keyword(things, match):
    words = [w.replace(" ", "-") for w in re.split(r", or |, | or ", match[2])]
    things.add(_any([f"(member$ {w} {{keywords}})" for w in words]),
               **({"keywords": words[0]} if len(words) == 1 else {}))


@after(rf"without ({KEYWORD})")
def _lacks_keyword(things, match):
    word = match[2].replace(" ", "-")
    things.add(f"(not (member$ {word} {{keywords}}))", **{"not-keywords": word})


@after(r"with (power|toughness|mana value) (\d+)(?: (or less|or greater))?")
def _size(things, match):
    things.add(f"({COMPARE[match[4] or '']} {{{match[2].replace(' ', '-')}}} {match[3]})")


@after(r"with (lesser|greater) power(?: than ~)?")
def _weaker(things, match):
    things.add(f"({'<' if match[2].lower() == 'lesser' else '>'} {{power}} (power-of ?self))")


@after(r"with mana value (?:X or less|less than or equal to X)")
def _size_x(things, match):
    things.add("(<= {mana-value} ?x)")


@after(rf"with (?:an? |one or more )?({COUNTER}) counters? on (?:it|them)")
def _has_counter(things, match):
    things.add(f"(> (counter-count {match[2]} {{counters}}) 0)")


@after(r"with (?:a counter|counters|one or more counters) on (?:it|them)")
def _has_any_counter(things, match):
    things.add("(> (all-counters {counters}) 0)")


@after(rf"without a ({COUNTER}) counter on it")
def _lacks_counter(things, match):
    things.add(f"(= (counter-count {match[2]} {{counters}}) 0)")


@after(r"(?:that's|that is|that are) (\w+)(?: or (\w+))?")
def _described(things, match):
    tests = []
    for word in filter(None, match.groups()[1:]):
        if word.lower() not in ADJECTIVES:
            raise Unread(match[0])
        tests.append(ADJECTIVES[word.lower()][0])
    things.add(_any(tests))


@after(r"that targets? (~|you|an? .+)")
def _targeting(things, match):
    if match[2] == "you":
        raise Unread(match[0])
    if match[2] == "~":
        return things.add("(member$ ?self {target-objects})")
    aim = read_things(match[2].split(" ", 1)[1])
    if aim.kind != "permanent":
        raise Unread(match[0])
    things.add(f"(any-factp ((?q permanent)) (and (member$ ?q:id {{target-objects}}) {aim.query().replace('?f:', '?q:')}))")


@after(r"other than ~")
def _not_itself(things, match):
    things.add("(neq {id} ?self)", other="TRUE")


@after(r"with a single target")
def _one_target(things, match):
    things.tests.append("(eq {targets} 1)")


@after(r"that (?:aren't|isn't) of the chosen (type|color)")
def _not_chosen(things, match):
    things.add(f"(not (member$ ?chosen-{match[2]} {{{'subtypes' if match[2] == 'type' else 'colors'}}}))")


@after(r"of the chosen (type|color)")
def _chosen(things, match):
    things.add(f"(member$ ?chosen-{match[2]} {{{'subtypes' if match[2] == 'type' else 'colors'}}})")


@after(r"with(out)? mana value of the chosen quality")
def _chosen_parity(things, match):
    """Odd or even, and zero is even."""
    test = "(eq ?chosen-value (if (= (mod {mana-value} 2) 1) then odd else even))"
    things.add(f"(not {test})" if match[2] else test)


@after(r"with ((?:mana value|power|toughness)(?:(?:,|,? or) (?:mana value|power|toughness))*) equal to the chosen number")
def _chosen_number(things, match):
    sizes = [f"(eq {{{size.replace(' ', '-')}}} ?chosen-value)" for size in re.split(r", or |, | or ", match[2])]
    things.add(f"(or {' '.join(sizes)})" if len(sizes) > 1 else sizes[0])


@after(r"with \{X\} in its mana cost")
def _costs_x(things, match):
    things.add("(eq {costs-x} TRUE)")


# --- What comes before it ---

ADJECTIVES = {
    "tapped": ("(eq {tapped} TRUE)", None), "untapped": ("(eq {tapped} FALSE)", None),
    "attacking or blocking": ("(or (neq {attacking} nil) (neq {blocking} nil))", None),
    "attacking": ("(neq {attacking} nil)", None), "blocking": ("(neq {blocking} nil)", None),
    "nontoken": ("(eq {token} FALSE)", None), "token": ("(eq {token} TRUE)", None),
    "colorless": ("(= (length$ {colors}) 0)", None), "multicolored": ("(> (length$ {colors}) 1)", None),
    "nonlegendary": ("(not (member$ Legendary {supertypes}))", {"not-supertypes": "Legendary"}),
    "historic": ("(or (member$ Artifact {types}) (member$ Legendary {supertypes}) (member$ Saga {subtypes}))", None),
    "commander": ("(eq {commander} TRUE)", {"commander": "TRUE"}),
    "face-down": ("(eq {face-down} TRUE)", {"face-down": "TRUE"}), "face-up": ("(eq {face-down} FALSE)", {"face-down": "FALSE"}),
    "nonbasic": ("(not (member$ Basic {supertypes}))", {"not-supertypes": "Basic"}),
}
ADJECTIVES |= {word: (f"(member$ {name} {{supertypes}})", {"supertypes": name}) for word, name in SUPERTYPES.items()}
ADJECTIVES |= {word: (f"(member$ {letter} {{colors}})", {"colors": letter}) for word, letter in COLORS.items()}
ADJECTIVES |= {"non" + word: (f"(not (member$ {letter} {{colors}}))", {"not-colors": letter}) for word, letter in COLORS.items()}
ADJECTIVES |= {"non" + word: (f"(not (member$ {name} {{types}}))", {"not-types": name}) for word, name in CARD_TYPES.items()}


def _before(things, text):
    """Takes the adjectives off the front and returns what is left."""
    while True:
        if match := re.match(r"(?:other|another) ", text, re.I):
            things.add("(neq {id} ?self)", other="TRUE")
        elif (match := re.match(r"non-([A-Z][\w-]*),? ", text, re.I)) and match[1] in SUBTYPES:
            things.add(f"(not (member$ {SUBTYPES[match[1]]} {{subtypes}}))", **{"not-subtypes": SUBTYPES[match[1]]})
        elif match := re.match(rf"({'|'.join(COLORS)}) or ({'|'.join(COLORS)}) ", text, re.I):
            things.add(_any([f"(member$ {COLORS[c.lower()]} {{colors}})" for c in match.groups()]))
        elif match := re.match(rf"({'|'.join(sorted(ADJECTIVES, key=len, reverse=True))}),? ", text, re.I):
            test, affects = ADJECTIVES[match[1].lower()]
            things.add(test, **(affects or {}))
        else:
            return text
        text = text[match.end():]


# --- The noun ---

def _noun(things, text):
    """One or more types: "creature", "artifact creatures", "Elf or Goblin", "artifacts, creatures, and/or lands"."""
    before = list(things.tests)
    alternatives, extra = [], []
    for n, choice in enumerate(re.split(r", and/or |, or |, and | and/or | or | and |, ", text)):
        own = Things()
        choice = _before(own, choice) if n else choice  # those before the first belong to them all
        types, subtypes = [], []
        for word in choice.split():
            if word.lower() in CARD_TYPES:
                types.append(CARD_TYPES[word.lower()])
            elif word in SUBTYPES:
                subtypes.append(SUBTYPES[word])
            else:
                raise Unread(text)
        # "tapped creature or white land" doesn't say whether the land must be tapped. But "you control" is for both.
        if own.tests and any(test not in own.tests for test in before if test != "(neq {card} nil)" and "{controller}" not in test):
            raise Unread(text)
        alternatives.append((types, subtypes))
        extra.append([test for test in own.tests if test not in before])
    if any(extra):
        things.add(_any([_all([*(f"(member$ {t} {{types}})" for t in types), *(f"(member$ {s} {{subtypes}})" for s in subtypes), *own])
                         for (types, subtypes), own in zip(alternatives, extra)]))
    elif all(len(t) == 1 and not s for t, s in alternatives):
        _one_of(things, "types", [t[0] for t, _ in alternatives])
    elif all(len(s) == 1 and not t for t, s in alternatives):
        _one_of(things, "subtypes", [s[0] for _, s in alternatives])
    elif len(alternatives) == 1:
        types, subtypes = alternatives[0]
        for slot, names in (("types", types), ("subtypes", subtypes)):
            for name in names:
                things.add(f"(member$ {name} {{{slot}}})", **{slot: name})
    else:
        things.add(_any([_all([f"(member$ {t} {{types}})" for t in types] + [f"(member$ {s} {{subtypes}})" for s in subtypes])
                         for types, subtypes in alternatives]))
    return {t for types, _ in alternatives for t in types}


def _one_of(things, slot, names):
    if len(names) == 1:
        things.add(f"(member$ {names[0]} {{{slot}}})", **{slot: names[0]})
    else:
        things.add(f"(any-of (create$ {' '.join(names)}) {{{slot}}})")


def watchable(things):
    """Refuses a description that looks through other facts. CLIPS checks one as a permanent changes, and not as those do, so
    nothing that lasts may depend on it."""
    if any("any-factp" in test for test in things.tests):
        raise Unread("something that can't be watched")
    return things


def read_things(text):
    """The Things this phrase describes, or Unread."""
    whole, things = text, Things()
    while found := next(((match, fn) for pattern, fn in AFTER if (match := pattern.fullmatch(text))), None):
        found[1](things, found[0])
        text = found[0][1]
    text = _before(things, text)
    if match := re.fullmatch(r"(?:(.+) )?spells?", text, re.I):
        if things.kind != "permanent":
            raise Unread(whole)
        things.kind, things.affects = "stack-item", None
        things.tests.insert(0, "(neq {card} nil)")
        text = match[1]
    elif re.fullmatch(r"activated or triggered ability", text, re.I) and things.kind == "permanent":
        things.kind, things.affects, text = "stack-item", None, None
        things.tests.insert(0, "(eq {card} nil)")
    elif re.fullmatch(r"instant spell, sorcery spell, activated ability, or triggered ability", text, re.I) and things.kind == "permanent":
        things.kind, things.affects, text = "stack-item", None, None
        things.tests.insert(0, "(or (eq {card} nil) (any-of (create$ Instant Sorcery) {types}))")
    elif re.fullmatch(r"spells?, activated ability, or triggered ability", text, re.I) and things.kind == "permanent":
        things.kind, things.affects, text = "stack-item", None, None
    elif re.fullmatch(r"spells? or abilit(?:y|ies)", text, re.I) and things.kind == "permanent":
        things.kind, things.affects, text = "stack-item", None, None
    elif match := re.fullmatch(r"(?:(.+) )?cards?", text, re.I):
        if things.kind != "zone-card":
            raise Unread(whole)  # cards in hands and libraries can't be seen
        if match[1] == "permanent":
            things.tests.append("(not (any-of (create$ Instant Sorcery) {types}))")
        text = match[1] if match[1] != "permanent" else None
    elif things.kind == "zone-card":
        raise Unread(whole)
    elif match := re.fullmatch(r"(?:(.+) )?tokens?", text, re.I):
        things.add("(eq {token} TRUE)")
        text = match[1]
    elif re.fullmatch(r"permanents?", text, re.I):
        text = None
    elif re.fullmatch(r"commanders?", text, re.I):
        things.add("(eq {commander} TRUE)", commander="TRUE")
        text = None
    if text:
        types = _noun(things, text)
        if things.kind == "permanent" and types & SPELL_TYPES:
            raise Unread(whole)
    _check_slots(things, whole)
    return things


# What each kind of fact can be asked. Anything else would be a mistake in CLIPS.
_SLOTS = {"zone-card": {"id", "zone", "owner", "types", "subtypes", "supertypes", "mana-value", "counters"},
          "stack-item": {"id", "card", "controller", "types", "subtypes", "supertypes", "colors", "mana-value", "keywords",
                         "power", "toughness", "target-objects", "targets", "costs-x", "face-down"}}


def _check_slots(things, text):
    known = _SLOTS.get(things.kind)
    if known and set(re.findall(r"\{([\w-]+)\}", " ".join(things.tests))) - known:
        raise Unread(text)
