"""Runs the card rules, which are written in CLIPS (see magic3/rules), over the whiteboard.

CLIPS keeps its own copy of the whiteboard. Each run sends it what the engine changed, lets the rules fire,
and copies their edits back. The engine uses only three methods:
  run(board)                    fire rules until none match, and return how many fired
  covers(card_key)              whether this card's text has rules
  stated(kind, card, ability)   what card files state about a spell or ability, such as the targets it needs
"""
import atexit
import functools
import hashlib
import os
import re
import weakref
from pathlib import Path

import clips

from ..importer.deck import card_key
from ..parser import parse_face
from .whiteboard import ENGINE, READ_ONLY

RULES = Path(__file__).parent.parent / "rules"
FIRING_LIMIT = 10_000
OPEN = ["todo", "action", "proposal", "trigger-pending", "effect", "note", "may-pick", "permit", "allowance",
        "cost-change", "prevention", "obeys", "limit", "group-limit", "combat-cost", "may-exert", "mana-bonus"]  # the kinds card rules may edit
SENT = READ_ONLY | {"todo", "action"}  # the kinds the engine writes and rules need to see
STATED = ["needs-target", "modes", "mode", "cast-option", "hand-ability", "loyalty-ability",
          "foretell", "cast-cost", "object-cost", "enchant", "enters-choosing", "enters-as-copy",
          "graveyard-cast", "enters-prepared", "reconfigure", "chapter", "read-ahead", "counter-limit", "dungeon", "room", "strive", "turn-up", "turns-up-with"]  # fixed facts the engine reads
# What sets rules going. These are sent last, so that a rule that counts something sees the whole picture.
PROMPTS = {"choosing", "entering", "burying", "happened", "picking", "resolving"}
TEXT_SLOTS = {"name", "reason", "text"}
SYMBOL = clips.Symbol


# --- Finding a deck's rules ---

def card_file(face_key):
    return RULES / "cards" / f"{face_key}.clp"


def text_hash(oracle_text):
    return hashlib.sha256(oracle_text.encode()).hexdigest()[:12]


def find_rules(card, number):
    """Where the rules for one side of a card come from, and what they are: ("written", CLIPS text), ("parsed", CLIPS text),
    ("plain", ""), ("outdated", "") or ("missing", the clauses the parser couldn't read).

    Rules written by hand come first. To compare the two, MAGIC3_PREFER=parser puts the parser first."""
    face = card["faces"][number]
    path = card_file(card_key(face["name"]))
    if not path.exists() or os.environ.get("MAGIC3_PREFER") == "parser":
        parsed = parse_face(card, number)
        if parsed.clips is not None:
            return ("parsed", parsed.clips) if parsed.clips.strip() else ("plain", "")
        if not path.exists():
            return "missing", parsed.problems
    text = path.read_text(encoding="utf-8")
    if text.split("\n", 1)[0] != f"; oracle {text_hash(face['oracleText'])}":
        return "outdated", ""
    return "written", text


def coverage(deck):
    """Which card faces have rules, have none, or have rules written for an older version of their text."""
    result = {"covered": [], "missing": [], "outdated": []}
    for card in deck["cards"].values():
        for number, face in enumerate(card["faces"]):
            source, _ = find_rules(card, number)
            result[source if source in result else "covered"].append(face["name"])
    return result


def describe_coverage(deck):
    """Lines that say how many cards have rules, and for each card without them, the clauses the parser couldn't read."""
    count, lacking = {}, []
    for card in deck["cards"].values():
        for number, face in enumerate(card["faces"]):
            source, found = find_rules(card, number)
            count[source] = count.get(source, 0) + 1
            if source == "missing":
                lacking += [f"  {face['name']}: {clause}" for clause in found]
            elif source == "outdated":
                lacking.append(f"  {face['name']}: its hand-written rules are for older text")
    parsed = count.get("parsed", 0) + count.get("plain", 0)
    yield (f"Rules for {count.get('written', 0) + parsed} of {sum(count.values())} card faces: "
           f"{count.get('written', 0)} written by hand, {parsed} read by the parser.")
    if lacking:
        yield "No rules yet, because of this text:"
        yield from lacking


@functools.lru_cache(None)
def _constructs(text):
    return tuple(_split(text))


def _split(text):
    """Splits CLIPS text into its top-level (def...) constructs, without comments."""
    constructs, depth, start = [], 0, 0
    text = re.sub(r'("(?:\\.|[^"\\])*")|;[^\n]*', lambda m: m[1] or "", text)
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|[()]', text):
        if match[0] == "(":
            start = match.start() if depth == 0 else start
            depth += 1
        elif match[0] == ")":
            depth -= 1
            if depth == 0:
                constructs.append(text[start:match.end()])
    if depth:
        raise ValueError(f"Unbalanced brackets in CLIPS text near {text[start:start + 60]!r}")
    return constructs


def _refuse_picture_edits(construct):
    """Card rules may read the game picture but never hold on to it or add to it, so they can't edit it."""
    if not construct.startswith("(defrule"):
        return
    name = construct.split()[1]
    held = set(re.findall(r"\?[\w-]+\s*<-\s*\(\s*([\w-]+)", construct))
    added = {head for part in construct.split("(assert")[1:] for head in _heads(part)}
    if wrong := (held | added) & READ_ONLY:
        raise PermissionError(f"Rule {name} tries to edit {', '.join(sorted(wrong))} facts, "
                              "which only the engine may do.")


def _heads(text):
    """The first word of each bracket directly inside an (assert ...), given the text after "(assert"."""
    depth, heads = 0, []
    for match in re.finditer(r"\(\s*([\w-]*)|\)", text):
        if match[0] == ")":
            depth -= 1
            if depth < 0:
                break
        else:
            if depth == 0:
                heads.append(match[1])
            depth += 1
    return heads


# --- The bridge ---

# clipspy 1.0.6 never frees a fact: it calls ReleaseFact with one argument too many and hides the error.
# CLIPS then rescans every fact ever removed on each run, so games get slower and slower. This is the correct call.
clips.facts.Fact.__del__ = lambda fact, release=clips.facts.lib.ReleaseFact: release(fact._fact)

# CLIPS environments whose game is over, by the rules loaded in them. Reusing one saves loading the rules again.
# They are never destroyed, because releasing a fact after its environment is gone would crash. That includes when
# the program exits: the operating system reclaims the memory.
_idle = {}
atexit.register(setattr, clips.Environment, "__del__", lambda env: None)


def _modify(copy, slots, modifiers):
    """Changes a fact in CLIPS. clipspy uses one modifier for every kind of fact, but CLIPS corrupts its memory when
    a modifier moves between kinds with different numbers of slots. So each kind gets its own here."""
    lib, env = clips.facts.lib, copy._env
    kind = copy.template.name
    if kind not in modifiers:
        modifiers[kind] = lib.CreateFactModifier(env, clips.facts.ffi.NULL)
    modifier = modifiers[kind]
    if lib.FMSetFact(modifier, copy._fact) != lib.FME_NO_ERROR:
        raise RuntimeError(f"CLIPS could not change a {kind} fact.")
    for name, value in slots.items():
        if lib.FMPutSlot(modifier, name.encode(), clips.values.clips_value(env, value=value)) != lib.PSE_NO_ERROR:
            raise ValueError(f"CLIPS refused {value!r} for {kind} {name}.")
    if lib.FMModify(modifier) == clips.facts.ffi.NULL:
        raise RuntimeError(f"CLIPS could not change a {kind} fact.")


def _retire(loaded, idle, copies):
    copies.clear()
    idle.append(loaded)


class _Errors(clips.Router):
    """Collects what CLIPS would only print, such as arithmetic on a word, so that it can't pass unnoticed."""
    __slots__ = ("found",)

    def __init__(self):
        super().__init__("card-rule-errors", 50)  # ahead of clipspy's own, which only looks at them while building
        self.found = []

    def query(self, name):
        return name in ("stderr", "stdwrn")

    def write(self, name, message):
        self.found.append(message)


def _new_environment(constructs):
    env = clips.Environment()
    for construct in constructs:
        _refuse_picture_edits(construct)
        env.build(construct)
    if unknown := [t.name for t in env.templates() if t.implied]:
        raise ValueError(f"No such kind of fact: {', '.join(unknown)}")
    env.add_router(errors := _Errors())
    return env, {}, errors, set()


def _reworded_rules(card, number, face):
    """Rules for a side of a card whose text an effect has changed. If the parser can't read that, those for its own text."""
    parsed = parse_face({**card, "faces": [face if n == number else side for n, side in enumerate(card["faces"])]}, number)
    if parsed.clips is not None:
        return parsed.clips
    source, text = find_rules(card, number)
    old = card_key(card["faces"][number]["name"])
    return re.sub(rf"(?<=[\s(]){re.escape(old)}(?=[\s)-])", face["rules"], text) if source in ("written", "parsed") else ""


class ClipsRules:
    def __init__(self, decks=(), extra=""):
        """Loads the shared rules and those for cards in these decks. `extra` is more CLIPS text, for tests."""
        found = {card_key(face["name"]): find_rules(card, number) for deck in decks for card in deck["cards"].values()
                 for number, face in enumerate(card["faces"])}
        texts = {key: text for key, (source, text) in found.items() if source not in ("missing", "outdated")}
        self._covered = texts.keys()
        shared = [path.read_text(encoding="utf-8") for path in sorted(RULES.glob("*.clp"))]
        if any(re.search(r"\(action (venture|take-initiative)\)", text) for text in [*texts.values(), extra]):
            shared += [path.read_text(encoding="utf-8") for path in sorted((RULES / "dungeons").glob("*.clp"))]
        constructs = tuple(c for text in [*shared, *(texts[key] for key in sorted(texts)), extra] for c in _constructs(text))
        idle = _idle.setdefault(constructs, [])
        loaded = idle.pop() if idle else _new_environment(constructs)
        self._env, self._modifiers, self._errors, self._learned = loaded
        self._errors.found.clear()
        self._env.reset()
        self._templates = {kind: self._env.find_template(kind) for kind in [*OPEN, *READ_ONLY]}
        self._slots = {kind: {slot.name: slot.multifield for slot in t.slots} for kind, t in self._templates.items()}
        # whiteboard fact ID -> [fact, its CLIPS copy, version sent, and the fields CLIPS last had if rules may edit it]
        self._copies = {}
        self._line_ids = {}  # the ID CLIPS gave a line a rule added -> its whiteboard ID
        self._stated = {}  # (kind, card, ability) -> the facts that match
        for kind in STATED:
            for copy in self._env.find_template(kind).facts():
                fields = self._decode(kind, copy)
                self._stated.setdefault((kind, fields.get("card"), fields.get("ability")), []).append(fields)
        weakref.finalize(self, _retire, loaded, idle, self._copies)

    def learn(self, card, number, face):
        """Loads rules, during a game, for a side of a card whose text has changed. They stay loaded for later games."""
        if face["rules"] in self._learned:
            return
        self._learned.add(face["rules"])
        for construct in _split(_reworded_rules(card, number, face)):
            _refuse_picture_edits(construct)
            self._env.build(construct)
            if construct.startswith("(deffacts"):  # CLIPS would only add these the next time it is reset
                for stated in _split(construct[1:-1]):
                    fact = self._env.assert_string(stated)
                    if (kind := fact.template.name) in STATED:
                        fields = self._decode(kind, fact)
                        self._stated.setdefault((kind, fields.get("card"), fields.get("ability")), []).append(fields)

    def covers(self, card_key):
        return card_key in self._covered

    def stated(self, kind, card=None, ability=None):
        return self._stated.get((kind, card, ability), [])

    def run(self, board):
        """Fires card rules until none are left. True if they changed anything."""
        self._send(board)
        self._check()
        # While tracing, fire one rule at a time so each edit can be credited to its rule.
        step = 1 if board.on_edit else FIRING_LIMIT
        fired, name = 0, "card rules"
        try:
            while activation := next(self._env.activations(), None):
                if fired >= FIRING_LIMIT:
                    raise RuntimeError(f"Card rules never settled; the next to fire was {activation.name}.")
                name = activation.name if board.on_edit else name
                fired += self._env.run(step)
                self._check()
                board.writer = name
                self._receive(board)
            # Sending can also make CLIPS withdraw facts whose "logical" conditions ended, without any rule firing.
            withdrawn = not fired and any(fact.kind in OPEN and not copy.exists
                                          for fact, copy, _, _ in self._copies.values())
            if withdrawn:
                board.writer = name
                self._receive(board)
        finally:
            board.writer = ENGINE
        return bool(fired or withdrawn)

    def _check(self):
        if self._errors.found:
            message, self._errors.found = "".join(self._errors.found).strip(), []
            raise RuntimeError(f"A card rule failed: {message[:500]}")

    def _send(self, board):
        for id, (fact, copy, version, _) in list(self._copies.items()):
            if not board.has(fact):
                copy.retract()
                del self._copies[id]
            elif fact.version != version:
                _modify(copy, self._encode(fact), self._modifiers)
                self._track(fact, copy)
        for kind in sorted(SENT, key=lambda kind: (kind in PROMPTS, kind)):
            for fact in board.facts(kind):
                if fact.id not in self._copies:
                    self._track(fact, self._templates[kind].assert_fact(**self._encode(fact)))

    def _receive(self, board):
        for id, (fact, copy, _, before) in list(self._copies.items()):
            if fact.kind not in OPEN:
                continue
            if not copy.exists:
                board.erase(fact)
                del self._copies[id]
            elif (after := self._decode(fact.kind, copy)) != before:
                board.change(fact, **{k: after.get(k) for k in before | after if before.get(k) != after.get(k)})
                self._copies[id][2:] = fact.version, after
        known = {copy.index for _, copy, _, _ in self._copies.values()}
        for kind in OPEN:
            for copy in list(self._templates[kind].facts()):
                if copy.index not in known:
                    fact = board.post(kind, **self._decode(kind, copy))
                    if kind == "todo":
                        self._line_ids[str(copy["id"])] = fact.id
                    self._track(fact, copy)

    def _track(self, fact, copy):
        self._copies[fact.id] = [fact, copy, fact.version,
                                 self._decode(fact.kind, copy) if fact.kind in OPEN else None]

    # --- Translating values. In CLIPS a list is flat, so a nested value is written out in order. ---

    def _encode(self, fact):
        known = self._slots[fact.kind]
        slots = {}
        for name in known:
            value = fact.get(name)
            if known[name]:
                if isinstance(value, dict):
                    value = [part for pair in value.items() for part in pair]
                elif name == "adds":
                    value = ["".join(mana) for mana in value or []]
                slots[name] = [_to_clips(v) for v in value or []]
            else:
                slots[name] = value if name in TEXT_SLOTS and value is not None else _to_clips(value)
        if fact.kind in ("todo", "happened"):
            if fact.id in self._copies:
                del slots["id"]  # never changes, and a line a rule added has its own
            else:
                slots["id"] = fact.id
        if unknown := fact.fields.keys() - known.keys():
            raise ValueError(f"The {fact.kind} template has no slot for {', '.join(sorted(unknown))}.")
        return slots

    def _decode(self, kind, copy):
        fields = {}
        for name, value in dict(copy).items():
            if value == "nil" or value == () or (name == "id" and kind == "todo"):
                continue
            if isinstance(value, tuple):
                value = [_from_clips(v) for v in value]
                if name in ("cost", "mana", "extra-cost"):
                    value = [str(v) for v in value]
                elif name == "adds":
                    value = [list(mana) for mana in value]
                elif name in ("counters", "changes") or name == "affects" and isinstance(value[0], str):
                    value = dict(zip(value[::2], value[1::2]))
                elif name == "operations":
                    value = _layers(value)
            else:
                value = _from_clips(value)
                if name == "line":
                    value = self._line_ids.get(value, value)
            fields[name] = value
        return fields


def _to_clips(value):
    if value is None:
        return SYMBOL("nil")
    return SYMBOL(value.replace(" ", "-")) if isinstance(value, str) else value  # CLIPS makes bools TRUE and FALSE


def _from_clips(value):
    return {"TRUE": True, "FALSE": False}.get(value, str(value)) if isinstance(value, str) else value


LIST_CHANGE = r"(add|set|remove)-(?!power|toughness)"  # these are followed by any number of words, not one value


def _layers(words):
    """layer 6 add-keywords flying layer 7c power 1  ->  {"6": {"add-keywords": ["flying"]}, "7c": {"power": 1}}"""
    result, i = {}, 0
    while i < len(words):
        if words[i] == "layer":
            operations = result.setdefault(str(words[i + 1]), {})
            i += 2
        elif isinstance(words[i], str) and re.match(LIST_CHANGE, words[i]):
            values = operations[words[i]] = []
            i += 1
            while i < len(words) and words[i] != "layer" and not re.match(LIST_CHANGE, str(words[i])):
                values.append(words[i])
                i += 1
        else:
            operations[words[i]] = words[i + 1]
            i += 2
    return result
