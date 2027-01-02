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
from .whiteboard import ENGINE, READ_ONLY, Offer

RULES = Path(__file__).parent.parent / "rules"
FIRING_LIMIT = 10_000
OPEN = ["todo", "action", "proposal", "trigger-pending", "effect", "note", "may-pick", "permit", "allowance",
        "cost-change", "prevention", "obeys", "limit", "group-limit", "combat-cost", "may-exert", "mana-bonus"]  # the kinds card rules may edit
SENT = READ_ONLY | {"todo", "action"}  # the kinds the engine writes and rules need to see
STATED = ["needs-target", "modes", "mode", "cast-option", "hand-ability", "hand-mana", "loyalty-ability",
          "foretell", "cast-cost", "object-cost", "enchant", "enters-choosing", "enters-as-copy",
          "graveyard-cast", "enters-prepared", "reconfigure", "chapter", "read-ahead", "counter-limit", "dungeon", "room", "strive", "turn-up", "turns-up-with"]  # fixed facts the engine reads
# What sets rules going. These are sent last, so that a rule that counts something sees the whole picture.
PROMPTS = {"choosing", "entering", "burying", "happened", "picking", "resolving"}
TEXT_SLOTS = {"name", "reason", "text"}
SYMBOL = clips.Symbol
NIL = SYMBOL("nil")
# What clipspy itself reads facts with.
FFI, LIB = clips.facts.ffi, clips.facts.lib
READ_SLOT, SLOT_READ = LIB.GetFactSlot, LIB.GSE_NO_ERROR
EXISTS, NEXT_FACT, NEXT_ACTIVATION, NULL = LIB.FactExistp, LIB.GetNextFactInTemplate, LIB.GetNextActivation, FFI.NULL
NEXT_OF_ANY_KIND, KIND_OF = LIB.GetNextFact, LIB.FactDeftemplate
INTEGER, MULTIFIELD = int(clips.common.CLIPSType.INTEGER), int(clips.common.CLIPSType.MULTIFIELD)
WORDS = {int(clips.common.CLIPSType[name]) for name in ("SYMBOL", "STRING", "INSTANCE_NAME")}
BOOLS = {"TRUE": True, "FALSE": False}
PLAIN = {str, SYMBOL, int, float, bool}  # types that come back from CLIPS as they went
FIXED = PLAIN | {type(None)}  # a value of these types can't be edited in place, so the same object is still the same value
# The kinds of which the same facts are sent again and again. Not for a kind with an ID of its own for each fact, or with a line slot,
# because what a line reads back as depends on _line_ids.
REPEATED = {"action", "choosing", "picking"}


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


@functools.lru_cache(10_000)  # several times the rules of any league; those made during games would otherwise pile up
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


@functools.lru_cache(10_000)
def _steps_named(construct):
    """What a rule that could fire while a player is offered actions asks about the step: sets of steps, each with whether it
    asks only in that player's own turn. None if it reads the turn in a way this doesn't follow, such as counting steps."""
    if construct.startswith("(deftemplate") or not re.search(r"\bturn\b", construct):
        return frozenset()
    needs = _split(construct[1:-1].split("=>")[0]) if construct.startswith("(defrule") else []
    if any(re.match(r"\((happened|todo|resolving)\b", need) for need in needs):
        return frozenset()  # nothing is happening, planned or resolving while actions are offered
    if re.search(r"\?[\w-]+\s+turn\s*\)|<-\s*\(\s*turn\b", construct):  # a query, or a fact that is held on to
        return None
    # Every choosing and action fact is about the player who is offered actions.
    choosers = [match[1] for need in needs if (match := re.match(r"\((?:choosing|action)\s.*\(player (\?[\w-]+)\)", need, re.S))]
    asked = set()
    for match in re.finditer(r"\(\s*turn\b((?:[^()]|\([^()]*\))*)", construct):
        slots = {slot: value.strip() for slot, value in re.findall(r"\(\s*([\w-]+)([^()]*)\)", match[1])}
        if slots.keys() - {"step", "active", "time", "number"} or not re.fullmatch(r"[a-z][\w-]*(\|[a-z][\w-]*)*", slots.get("step", "any")):
            return None
        if "step" in slots:
            asked.add((frozenset(slots["step"].split("|")), slots.get("active") in choosers))
    return frozenset(asked)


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


@functools.lru_cache(10_000)
def _reading(construct):
    """What a construct goes by: the kinds of fact it names, every word in it, which may be functions that read more, and the
    (abilities, cards) of the choices it is about, each None if it doesn't say. A pattern for a slot, such as (player ?p), isn't a kind."""
    kinds = set(re.findall(r"\(\s*([\w-]+)\s*[()]", construct))
    for names in re.findall(r"\(\s*\?[\w-]+((?:\s+[\w-]+)+)\s*\)", construct):  # as in (any-factp ((?f permanent stack-item)) ...)
        kinds.update(names.split())
    # Most notes are about something else, so the names of those it wants are kept too, unless it might want any.
    notes = re.findall(r"\(\s*note\s+\(name ([\w-]+)\)", construct)
    if len(notes) == len(re.findall(r"[\s(]note(?=[\s()])", construct)):
        kinds = kinds - {"note"} | {("note", name) for name in notes}
    about, patterns = {}, re.findall(r"\(\s*picking\b((?:\s*\([^()]*\))*\s*\))?", construct)
    if len(patterns) == 1:
        about = {slot: set(words.split("|")) for slot, words in re.findall(r"\((ability|card) ([\w|-]+)\)", patterns[0])}
    return kinds, set(re.findall(r"[\w$-]+", construct)), (about.get("ability"), about.get("card"))


# --- The bridge ---

# clipspy 1.0.6 never frees a fact: it calls ReleaseFact with one argument too many and hides the error.
# CLIPS then rescans every fact ever removed on each run, so games get slower and slower. This is the correct call.
clips.facts.Fact.__del__ = lambda fact, release=clips.facts.lib.ReleaseFact: release(fact._fact)

# CLIPS environments whose game is over, by the rules loaded in them. Reusing one saves loading the rules again.
# They are never destroyed, because releasing a fact after its environment is gone would crash. That includes when
# the program exits: the operating system reclaims the memory.
_idle = {}
atexit.register(setattr, clips.Environment, "__del__", lambda env: None)


class _Writer:
    """Adds and changes facts of one kind in CLIPS, as clipspy's assert_fact and modify_slots do but without looking up the
    kind, its slots and its words again each time. clipspy also uses one modifier for every kind of fact, but CLIPS corrupts
    its memory when a modifier moves between kinds with different numbers of slots. So each kind gets its own here.

    What was worked out for a fact of a REPEATED kind is kept, to add the same fact again cheaply. CLIPS frees a value that nothing in
    it uses, so `_keeper`, a list that is never finished, uses every value in `_ready`."""
    LIMIT = 500  # facts kept, after which it starts afresh, because an environment is used for many games

    def __init__(self, env, kind, values):
        self.env, self.kind, self.values = env, kind, values
        self.builder = LIB.CreateFactBuilder(env, kind.encode())
        self.modifier = LIB.CreateFactModifier(env, FFI.NULL)
        self.names = {slot.name: FFI.new("char[]", slot.name.encode()) for slot in clips.facts.Template(env, kind).slots}
        self._ready = {}  # the repr of the fields -> (each slot and its value, as CLIPS wants them; what the fact reads back as; memory in use)
        self._keeper = LIB.CreateMultifieldBuilder(env, 0)

    def add_again(self, key):
        """The new fact and what it reads back as, if one with these fields was kept. Otherwise None. The key is the repr of the
        fields, because 1, 1.0 and True are equal, and lists can be edited."""
        if (ready := self._ready.get(key)) is None:
            return None
        builder, put = self.builder, LIB.FBPutSlot
        pairs, read, _ = ready
        for name, cell in pairs:
            put(builder, name, cell)  # CLIPS took the same values before
        if (fact := LIB.FBAssert(builder)) == FFI.NULL:
            error = clips.common.CLIPSError(self.env, code=LIB.FBError(self.env))
            LIB.FBAbort(builder)
            raise error
        return clips.facts.TemplateFact(self.env, fact), read

    def keep(self, key, slots, read):
        """Keeps a fact that was just added with these slots, unless it could hold a value that the key doesn't tell from another.
        A symbol and a string look the same, and only text slots are sent differently for them."""
        if not TEXT_SLOTS.isdisjoint(self.names):
            return
        if not all(type(v) in PLAIN or type(v) is list and PLAIN.issuperset(map(type, v)) for v in slots.values()):
            return
        if len(self._ready) >= self.LIMIT:
            self._ready.clear()
            LIB.MBReset(self._keeper)
        pairs, memories = [], []
        for name, value in slots.items():
            cell, memory = self.values.lasting_cell(value)
            LIB.MBAppend(self._keeper, cell)  # for a list, this uses each value in it
            pairs.append((self.names[name], cell))
            memories.append(memory)
        self._ready[key] = pairs, read, memories

    def add(self, slots):
        builder, names, cell, put = self.builder, self.names, self.values.cell, LIB.FBPutSlot
        try:
            for name, value in slots.items():
                if (error := put(builder, names[name], cell(value))) != LIB.PSE_NO_ERROR:
                    raise clips.common.PUT_SLOT_ERROR[error](name)
            if (fact := LIB.FBAssert(builder)) == FFI.NULL:
                raise clips.common.CLIPSError(self.env, code=LIB.FBError(self.env))
        except BaseException:
            LIB.FBAbort(builder)  # or the next fact would get these values
            raise
        return clips.facts.TemplateFact(self.env, fact)

    def change(self, copy, slots):
        modifier, names, cell, put = self.modifier, self.names, self.values.cell, LIB.FMPutSlot
        if LIB.FMSetFact(modifier, copy._fact) != LIB.FME_NO_ERROR:
            raise RuntimeError(f"CLIPS could not change a {self.kind} fact.")
        for name, value in slots.items():
            if put(modifier, names[name], cell(value)) != LIB.PSE_NO_ERROR:
                raise ValueError(f"CLIPS refused {value!r} for {self.kind} {name}.")
        if LIB.FMModify(modifier) == FFI.NULL:
            raise RuntimeError(f"CLIPS could not change a {self.kind} fact.")


class _Values:
    """Makes CLIPS values for one environment, and remembers the words. CLIPS frees a word that nothing in it uses, and
    may then put another in its place. `_keeper`, a list that is never finished, uses every word remembered here."""
    LIMIT = 5_000  # words, after which it starts afresh, because an environment is used for many games

    def __init__(self, env):
        self._env = env
        self._symbols, self._texts = {}, {}  # apart, because CLIPS tells flying from "flying" and Python doesn't
        self._keeper, self._list = LIB.CreateMultifieldBuilder(env, 0), LIB.CreateMultifieldBuilder(env, 0)
        self._room = FFI.new("CLIPSValue *")  # for everything else, used again for each value

    def cell(self, value):
        """A pointer to the CLIPSValue for this. What it points to may change at the next call."""
        sort = type(value)
        if sort is SYMBOL:
            return self._symbols.get(value) or self._remember(self._symbols, LIB.CreateSymbol, value)
        if sort is str:
            return self._texts.get(value) or self._remember(self._texts, LIB.CreateString, value)
        room = self._room
        if sort is int:
            room.value = LIB.CreateInteger(self._env, value)
        elif sort is bool:
            room.value = LIB.CreateBoolean(self._env, value)
        elif sort is list and not value:
            room.value = LIB.EmptyMultifield(self._env)
        elif sort is list and PLAIN.issuperset(map(type, value)):
            parts, append, symbols = self._list, LIB.MBAppend, self._symbols
            LIB.MBReset(parts)
            for part in value:
                append(parts, type(part) is SYMBOL and symbols.get(part) or self.cell(part))
            room.value = LIB.MBCreate(parts)
        else:
            return clips.values.clips_value(self._env, value)
        return room

    def lasting_cell(self, value):
        """A CLIPSValue of its own for this, and the memory that has to be kept with it, if any. It is right for as long as something in
        CLIPS uses the value, or each value in a list. CLIPS would free its own list, so this copies that to memory of ours.
        CLIPS copies a list again when it is put in a slot."""
        room, cell, memory = self.cell(value), FFI.new("CLIPSValue *"), None
        cell.value = room.value
        if type(value) is list:  # an empty one too
            found = room.multifieldValue
            start = FFI.cast("char *", found)
            size = int(FFI.cast("char *", found.contents + len(value)) - start)
            memory = FFI.new("uintptr_t[]", (size + 7) // 8)
            FFI.memmove(memory, start, size)
            cell.value = memory
        return cell, memory

    def _remember(self, words, create, word):
        if len(self._symbols) + len(self._texts) >= self.LIMIT:
            self._symbols.clear()
            self._texts.clear()
            LIB.MBReset(self._keeper)
        cell = FFI.new("CLIPSValue *")
        cell.value = create(self._env, word.encode())
        LIB.MBAppend(self._keeper, cell)
        words[word] = cell
        return cell


TIME_TAG_PLACE = 4  # in a fact in memory, counted in steps of 8 bytes


def _time_tag(fact):
    """A number that CLIPS makes new each time a rule or the engine really changes this fact, though its index stays the same.
    clipspy doesn't offer it, so this reads it from where CLIPS keeps it in memory. None if it isn't there."""
    return clips.facts.ffi.cast("unsigned long long *", fact)[TIME_TAG_PLACE] if _time_tags_found() else None


@functools.lru_cache(None)
def _time_tags_found():
    """Whether this version of CLIPS keeps time tags where _time_tag looks, tried on a fact that is added and then changed."""
    env = clips.Environment()
    env.build("(deftemplate tried (slot value))")
    env.assert_string("(tried (value 0))")
    fact = env.assert_string("(tried (value 1))")
    words = clips.facts.ffi.cast("unsigned long long *", fact._fact)
    found = []
    for value in (2, 3):
        fact.modify_slots(value=value)
        found.append(words[TIME_TAG_PLACE] == env.eval(f"(timetag {fact.index})") != fact.index)
    del fact  # before its environment goes
    return all(found)


@functools.lru_cache(None)
def _slots_place():
    """Where in a fact in memory CLIPS keeps the values of its slots, one after the other, in steps of 8 bytes. Found by trying
    it on a fact. Reading them there is much cheaper than asking for each by name. None if this version of CLIPS doesn't."""
    env = clips.Environment()
    env.build(f"(deftemplate tried {' '.join(f'(slot s{n}) (multislot m{n})' for n in range(10))})")
    fact = env.assert_string(f"(tried {' '.join(f'(s{n} {n}) (m{n} a {n})' for n in range(10))})")
    words, value = FFI.cast("uintptr_t *", fact._fact), FFI.new("CLIPSValue *")
    wanted = []
    for name in [f"{sort}{n}" for n in range(10) for sort in "sm"]:
        READ_SLOT(fact._fact, name.encode(), value)
        wanted.append(FFI.cast("uintptr_t *", value)[0])
    place = next((n for n in range(TIME_TAG_PLACE + 1, 20) if FFI.unpack(words + n, len(wanted)) == wanted), None)
    del fact  # before its environment goes
    return place


def _facts_of(kind):
    """The facts of a kind in the order CLIPS has them, as bare pointers, which are much cheaper than clipspy's facts.
    The kind is a pointer too."""
    found, after = [], NULL
    while (after := NEXT_FACT(kind, after)) != NULL:
        found.append(after)
    return found


def _rule_name(activation):
    return FFI.string(LIB.ActivationRuleName(activation)).decode()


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
    # For every character it reads, CLIPS asks each router, starting with the one clipspy collects errors with, whether the text is its.
    # That took most of the time of building, so that router is off until something fails, and then CLIPS is asked again for the error.
    collector = next(iter(env.routers()))
    collector.deactivate()
    for construct in constructs:
        _refuse_picture_edits(construct)
        if LIB.Build(env._env, construct.encode()) != LIB.BE_NO_ERROR:
            collector.activate()
            env.build(construct)
            collector.deactivate()
    collector.activate()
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
        self._env, self._writers, self._errors, self._learned = loaded
        self._errors.found.clear()
        named = [_steps_named(construct) for construct in constructs]
        self._steps = None if None in named else frozenset().union(*named)
        self._env.reset()
        self._templates = {kind: self._env.find_template(kind) for kind in [*OPEN, *READ_ONLY]}
        self._open_kinds = [(kind, self._templates[kind]._ptr()) for kind in OPEN]  # they stay where they are
        self._kind_at = {pointer: kind for kind, pointer in self._open_kinds}
        self._slots = {kind: {slot.name: slot.multifield for slot in t.slots} for kind, t in self._templates.items()}
        self._readers = {}  # kind of fact -> what _decode needs to read one
        # kind -> the slots that don't start as nil or () when nothing is given for them
        self._defaults = {kind: [slot.name for slot in t.slots if slot.default_value not in ("nil", ())]
                          for kind, t in self._templates.items() if kind in SENT}
        # whiteboard fact ID -> [fact, its CLIPS copy, version sent, and if rules may edit it, its time tag and fields when last read]
        self._copies = {}
        # The facts rules may edit, in the same order as in _copies: whiteboard fact ID -> (pointer to its CLIPS copy, the same as
        # numbers, its time tag when last read, or None to read it again every time). Only good while _copies has the copy.
        self._open = {}
        # whiteboard fact ID -> the fields last sent when it was changed, for kinds rules can't edit, so that CLIPS still has those
        self._sent = {}
        self._known = None  # what the fact about to be tracked reads back as, if that was kept from the last one like it
        # The last fact in CLIPS, of any kind, when it was last written or read. None if that isn't known.
        self._end = None
        self._unsure = set(OPEN)  # kinds of which CLIPS may have a fact up to that one that isn't in _copies
        self._line_ids = {}  # the ID CLIPS gave a line a rule added -> its whiteboard ID
        self._stated = {}  # (kind, card, ability) -> the facts that match
        self._constructs, self._pickers, self._answered_by = constructs, None, {}  # for answered_by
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
            self._unsure.update(OPEN)
            if construct.startswith("(deffacts"):  # CLIPS would only add these the next time it is reset
                for stated in _split(construct[1:-1]):
                    fact = self._env.assert_string(stated)
                    if (kind := fact.template.name) in STATED:
                        fields = self._decode(kind, fact)
                        self._stated.setdefault((kind, fields.get("card"), fields.get("ability")), []).append(fields)

    def steps_named(self):
        """The sets of steps that rules tell from other steps while actions are offered, each with whether only the active player's
        actions depend on it. None if rules may go by more than that."""
        # Words changed during a game are rare, and their rules stay loaded for later games, so those aren't looked at.
        return None if self._learned else self._steps

    def covers(self, card_key):
        return card_key in self._covered

    def stated(self, kind, card=None, ability=None):
        return self._stated.get((kind, card, ability), [])

    def answered_by(self, ability, card):
        """What on the whiteboard decides what may be picked for this ability or spell, besides the picking fact itself: all that is
        read by the rules that could answer, or take an answer away. None if that isn't known. Otherwise the kinds of fact, the
        names of notes, and the fields of players, whose life often changes when nobody asks about it."""
        if self._learned:  # rules loaded during a game, perhaps an earlier one, aren't in _constructs
            return None
        if (ability, card) not in self._answered_by:
            if self._pickers is None:
                self._pickers = [_reading(c) for c in self._constructs if c.startswith("(defrule") and ("(picking" in c or "(may-pick" in c)]
                self._functions = {c.split()[1]: _reading(c) for c in self._constructs if c.startswith("(deffunction")}
            kinds, named, waiting = set(), set(), []  # a rule can only read a field that it, or a function it calls, names
            for read, words, (abilities, cards) in self._pickers:
                if (abilities is None or ability in abilities) and (cards is None or (card or "nil") in cards):
                    kinds |= read
                    waiting += words
            while waiting:
                if (word := waiting.pop()) not in named:
                    named.add(word)
                    if word in self._functions:
                        kinds |= self._functions[word][0]
                        waiting += self._functions[word][1]
            self._answered_by[ability, card] = (
                tuple(sorted(kinds & self._templates.keys() - {"picking", "may-pick", "player"})),
                frozenset() if "note" in kinds else frozenset(kind[1] for kind in kinds if type(kind) is tuple),
                tuple(sorted(named & self._slots["player"].keys())) if "player" in kinds else ())
        return self._answered_by[ability, card]

    def run(self, board):
        """Fires card rules until none are left. True if they changed anything."""
        self._send(board)
        self._check()
        # While tracing, fire one rule at a time so each edit can be credited to its rule.
        step = 1 if board.on_edit else FIRING_LIMIT
        fired, name = 0, "card rules"
        try:
            env = self._env._env
            while (activation := NEXT_ACTIVATION(env, NULL)) != NULL:
                if fired >= FIRING_LIMIT:
                    raise RuntimeError(f"Card rules never settled; the next to fire was {_rule_name(activation)}.")
                name = _rule_name(activation) if board.on_edit else name
                fired += self._env.run(step)
                self._check()
                board.writer = name
                self._receive(board)
            # Sending can also make CLIPS withdraw facts whose "logical" conditions ended, without any rule firing.
            withdrawn = not fired and not all([EXISTS(pointer) for pointer, _, _ in self._open.values()])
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
        # The order decides which rule fires first: old facts in the order CLIPS got them, then new ones by kind and age.
        touched, copies = board.touched, self._copies
        old = touched.keys() & copies.keys()
        for id in [id for id in copies if id in old] if len(old) > 1 else old:
            fact, copy, version, _ = copies[id]
            if not board.has(fact):
                copy.retract()
                del copies[id]
                self._open.pop(id, None)
                self._sent.pop(id, None)
            elif fact.version != version:
                self._writer(fact.kind).change(copy, self._encode(fact, before=self._sent.get(id)))
                if fact.kind in READ_ONLY:
                    self._sent[id] = dict(fact.fields)
                self._track(fact, copy, sent=True)
        new = [fact for id, fact in touched.items() if fact.kind in SENT and id not in copies and board.has(fact)]
        if len(new) > 1:
            new.sort(key=lambda fact: (fact.kind in PROMPTS, fact.kind, fact.id))
        for fact in new:
            writer, slots = self._writer(fact.kind), None
            if fact.kind not in REPEATED:
                self._end = writer.add(self._encode(fact, new=True))
            elif again := writer.add_again(key := fact.fields.key if type(fact.fields) is Offer else repr(fact.fields)):
                self._end, self._known = again
            else:
                slots = self._encode(fact, new=True)
                self._end = writer.add(slots)
            self._track(fact, self._end, sent=True)
            if slots is not None:
                writer.keep(key, slots, (copies[fact.id][3] or (None, None))[1])
        touched.clear()  # only now, so that nothing is forgotten if CLIPS refuses a fact

    def _writer(self, kind):
        """What sends facts of this kind. It stays with the environment, for the next game."""
        if kind not in self._writers:
            values = next((writer.values for writer in self._writers.values()), None) or _Values(self._env._env)
            self._writers[kind] = _Writer(self._env._env, kind, values)
        return self._writers[kind]

    def _receive(self, board):
        # Most facts are as they were, so this first picks out the others, as cheaply as it can.
        for id in [id for id, (pointer, numbers, tag) in self._open.items()
                   if numbers[TIME_TAG_PLACE] != tag or not EXISTS(pointer)]:
            fact, copy, _, (_, before) = self._copies[id]
            if not copy.exists:
                board.erase(fact)
                del self._copies[id], self._open[id]
                continue
            after = self._decode(fact.kind, copy)
            if after != before:
                board.change(fact, **{k: after.get(k) for k in before | after if before.get(k) != after.get(k)})
                self._copies[id][2] = fact.version
            self._copies[id][3] = seen = _time_tag(copy._fact), after
            self._watch(id, copy, seen)
        for kind, added in self._added():
            twins = False
            for pointer in added:
                copy = clips.facts.TemplateFact(self._env._env, pointer)
                fact = board.post(kind, **self._decode(kind, copy))
                if kind == "todo":
                    self._line_ids[str(copy["id"])] = fact.id
                twins = twins or fact.id in self._copies
                self._track(fact, copy)
            # Two facts that differ in CLIPS can be one on the whiteboard. The one not in _copies has to be found again each time.
            if twins:
                self._unsure.add(kind)

    def _added(self):
        """The facts that _copies doesn't have yet, of the kinds rules may edit: each kind that has any, and pointers to them."""
        found = {}
        # CLIPS puts new facts last, and a changed one stays in its place. So what is new comes after the last one known.
        if self._end is not None and EXISTS(self._end._fact):
            after = last = self._end._fact
            while (after := NEXT_OF_ANY_KIND(self._env._env, after)) != NULL:
                last = after
                if (kind := self._kind_at.get(KIND_OF(after))) and kind not in self._unsure:
                    found.setdefault(kind, []).append(after)
        else:
            last = None
            self._unsure.update(OPEN)
        if self._unsure:
            known = {pointer for pointer, _, _ in self._open.values()}
            for kind, pointer_to_kind in self._open_kinds:
                if kind in self._unsure and (new := [pointer for pointer in _facts_of(pointer_to_kind) if pointer not in known]):
                    found[kind] = new
            self._unsure.clear()
        if last is not None and last != self._end._fact:
            self._end = clips.facts.TemplateFact(self._env._env, last)  # which keeps CLIPS from freeing it
        return [(kind, found[kind]) for kind in OPEN if kind in found]

    def _watch(self, id, copy, seen):
        """Notes how to see cheaply whether rules changed or removed a fact that _copies now has."""
        tag, fields = seen
        # The line may be one a rule added, which gets its whiteboard ID only after this was read.
        self._open[id] = (copy._fact, FFI.cast("unsigned long long *", copy._fact),
                          None if isinstance(fields.get("line"), str) else tag)

    def _track(self, fact, copy, sent=False):
        """Remembers what CLIPS has for a fact rules may edit, which is what _decode would give. Asking CLIPS is slow, so
        this works it out from the fact, which was either just sent whole or just posted from what _decode gave."""
        seen = None
        if fact.kind in OPEN:
            if not sent:
                fields = _deep_copy(fact.fields)  # its own, so that it stays the same whatever the engine does to the fact
            elif (fields := self._known) is not None:
                self._known = None
            elif (fields := self._as_read_back(fact)) is None:
                fields = self._decode(fact.kind, copy)
            seen = _time_tag(copy._fact), fields
            self._watch(fact.id, copy, seen)
        self._copies[fact.id] = [fact, copy, fact.version, seen]

    def _as_read_back(self, fact):
        """What _decode would give for a fact that was just sent, or None if it holds a value too unusual to be sure of.
        This has to agree with _encode and _decode."""
        given, fields = fact.fields, {}
        slots = self._slots[fact.kind]
        for name in filter(given.__contains__, slots):  # in this order, as _decode does
            value, is_list = given[name], slots[name]
            if value is None or name == "id" and fact.kind == "todo":
                continue
            if not is_list:
                if type(value) not in PLAIN:
                    return None
                if isinstance(value, str):
                    value = str(value) if name in TEXT_SLOTS else _symbol(value)
                    if value == "nil":
                        continue
                    value = BOOLS.get(value, str(value))
                if name == "line":
                    value = self._line_ids.get(value, value)
            elif not value:
                continue
            else:
                if isinstance(value, dict):
                    value = [part for pair in value.items() for part in pair]
                elif name == "adds":
                    value = ["".join(mana) for mana in value]
                if not PLAIN.issuperset(map(type, value)):
                    return None
                value = [BOOLS.get(word := str(_symbol(v)), word) if isinstance(v, str) else v for v in value]
                if name in ("cost", "mana", "extra-cost"):
                    value = [str(v) for v in value]
                elif name == "adds":
                    value = [list(mana) for mana in value]
                elif name in ("counters", "changes") or name == "affects" and isinstance(value[0], str):
                    value = dict(zip(value[::2], value[1::2]))
                elif name == "operations":
                    value = _layers(value)
            fields[name] = value
        return fields

    # --- Translating values. In CLIPS a list is flat, so a nested value is written out in order. ---

    def _encode(self, fact, new=False, before=None):
        """The slots to send for a fact. For a new one, those left out start as nil or (), which is what they would be sent as.
        For one changed since these fields were sent (`before`), slots that are surely the same are left out."""
        known, defaults, given = self._slots[fact.kind], self._defaults[fact.kind] if new else (), fact.fields
        if unknown := given.keys() - known.keys():
            raise ValueError(f"The {fact.kind} template has no slot for {', '.join(sorted(unknown))}.")
        slots = {}
        for name in [*given, *defaults] if new else known:
            value = given.get(name)
            if before is not None and value is before.get(name) and type(value) in FIXED:
                continue
            if value is None:
                if not new or name in defaults:
                    slots[name] = [] if known[name] else NIL
            elif known[name]:
                if isinstance(value, dict):
                    value = [part for pair in value.items() for part in pair]
                elif name == "adds":
                    value = ["".join(mana) for mana in value or []]
                slots[name] = [_to_clips(v) for v in value or []]
            else:
                slots[name] = _symbol(value) if isinstance(value, str) and name not in TEXT_SLOTS else value
        if fact.kind in ("todo", "happened"):
            if fact.id in self._copies:
                slots.pop("id", None)  # never changes, and a line a rule added has its own
            else:
                slots["id"] = fact.id
        return slots

    def _reader(self, kind):
        """What reads a fact of this kind: its slots, room for their values, the same room as plain addresses,
        and the address of nil. CLIPS has one nil, which stays where it is because the templates use it."""
        names = [(slot.name, slot.multifield) for slot in self._env.find_template(kind).slots]
        values = FFI.new("CLIPSValue[]", len(names))
        slots = [(FFI.new("char[]", name.encode()), values + n) for n, (name, _) in enumerate(names)]
        nil = LIB.CreateSymbol(self._env._env, b"nil")
        return names, slots, values, FFI.cast("uintptr_t *", values), int(FFI.cast("uintptr_t", nil))

    def _decode(self, kind, copy):
        # This runs for every fact rules may edit after each run, so it asks CLIPS directly: dict(copy) is many times slower.
        if kind not in self._readers:
            self._readers[kind] = self._reader(kind)
        names, slots, values, addresses, nil = self._readers[kind]
        fact, place = copy._fact, _slots_place()
        if place is not None:
            addresses = FFI.cast("uintptr_t *", fact) + place
            values = FFI.cast("CLIPSValue *", addresses)
        else:
            for slot, room in slots:
                if READ_SLOT(fact, slot, room) != SLOT_READ:
                    raise RuntimeError(f"CLIPS could not read a {kind} fact.")
        fields = {}
        for n, address in enumerate(FFI.unpack(addresses, len(names))):
            if address == nil:
                continue
            (name, multislot), value = names[n], values[n]
            if name == "id" and kind == "todo":
                continue
            if multislot and not value.multifieldValue.length:
                continue
            value = _from_clips(copy._env, value)
            if value == "nil":  # in quotation marks
                continue
            if multislot:
                if name in ("cost", "mana", "extra-cost"):
                    value = [str(v) for v in value]
                elif name == "adds":
                    value = [list(mana) for mana in value]
                elif name in ("counters", "changes") or name == "affects" and isinstance(value[0], str):
                    value = dict(zip(value[::2], value[1::2]))
                elif name == "operations":
                    value = _layers(value)
            elif name == "line":
                value = self._line_ids.get(value, value)
            fields[name] = value
        return fields


@functools.lru_cache(5_000)
def _symbol(word):
    return SYMBOL(word.replace(" ", "-"))


def _to_clips(value):
    if value is None:
        return NIL
    return _symbol(value) if isinstance(value, str) else value  # CLIPS makes bools TRUE and FALSE


def _from_clips(env, value):
    """The Python value of a CLIPSValue, which is a list for a multislot."""
    sort = value.header.type
    if sort in WORDS:
        word = FFI.string(value.lexemeValue.contents).decode()
        return word if word not in BOOLS else BOOLS[word]
    if sort == INTEGER:
        return value.integerValue.contents
    if sort == MULTIFIELD:
        found = value.multifieldValue
        first = found.contents + 0  # a pointer, because cffi takes the array to hold one value
        return [_from_clips(env, first[n]) for n in range(found.length)]
    return clips.values.python_value(env, value)


def _deep_copy(value):
    if isinstance(value, dict):
        return {k: v if type(v) in PLAIN else _deep_copy(v) for k, v in value.items()}
    return [v if type(v) in PLAIN else _deep_copy(v) for v in value] if isinstance(value, list) else value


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
