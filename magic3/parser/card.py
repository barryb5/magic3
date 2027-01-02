"""Reads all of a card's text and writes its rules, or says which clauses it couldn't read."""
import functools
import itertools
import re
from dataclasses import dataclass, field

from ..importer.deck import card_key
from .ability import SELF, Ability, Amount, Ref, head, rule
from .costs import MANA, cost_slots, object_cost, read_cost, symbols
from .effects import (BASE_SIZE, CANT, COMBAT, EXILE_TOP, FROM, KEYWORDS_LIST, MAX_SPEED, MORE_BLOCKS, SIZE, blocks_more, condition, exceptions, how_many, keyword_words, quantity, something_else, read_effects, SAME_NAME, mana_not_added, emblem,
                      read_kinds, read_sentence)
from .meanings import PLAIN, meaning
from .things import COUNTER, NUMBER, Unread, number, read_things, watchable
from .words import (ABILITY_WORDS, BASIC_LAND_TYPES, CARD_TYPES, COLORS, DASH_KEYWORDS, DECK_KEYWORDS, KEYWORDS, ORDINALS, PRINTED_KEYWORDS, SPELL_TYPES, SUBTYPES,
                    SUBTYPES_OF)

THIS = "Saga|Room|creature|land|artifact|enchantment|spell|permanent|card|token|[Aa]ura|[Ee]quipment|[Vv]ehicle|Spacecraft|Background|Shrine|Siege|Class"


def _apart(text, keyword):
    """The rule of an ability that something may have been given twice. Each works (rule 113.2c), but CLIPS merges facts that are the
    same, so where its keyword is in the list tells them apart."""
    found = f"(keywords $? {keyword} $?)"
    changed = re.sub(r"\(assert \((trigger-pending|effect) (?!.*\(which )", r"\g<0>(which (length$ ?before)) ", text)
    return changed.replace(found, f"(keywords $?before {keyword} $?)") if found in text and "?self" in text else text


@dataclass
class Parsed:
    clips: str | None  # the card's rules, or None if any clause could not be read
    problems: list = field(default_factory=list)  # those clauses


def parse_face(card, face_number):
    """Reads one side of a card, in the importer's format."""
    face = card["faces"][face_number]
    keywords = {k.lower().replace(" ", "-") for k in card["keywords"]}
    size = tuple((face.get(stat) or {"value": 0})["value"] for stat in ("power", "toughness"))
    return _parse(face["name"], face["oracleText"], tuple(face["types"]), tuple(face["subtypes"]), frozenset(keywords), size,
                  len(card["faces"]) > 1, "X" in (face["manaCost"] or {"symbols": ()})["symbols"] or bool(re.search(r"^(?:Megam|M)orph \{X\}|^Disguise \{X\}", face["oracleText"], re.M)),
                  "Legendary" in face["supertypes"], tuple((face["manaCost"] or {"symbols": ()})["symbols"]), face.get("rules"))


@functools.lru_cache(None)
def _parse(name, text, types, subtypes, keywords, size, two_sided, costs_x, legendary, mana_cost, key=None):
    """`key` is what its rules call it, if that isn't its name."""
    reader = CardReader(name, types, subtypes, keywords, costs_x)
    reader.key = key or reader.key
    reader.mana_cost, reader.size = mana_cost, size
    # A word before a dash that has reminder text means something. Flavor words have none of their own, and are written as titles.
    reader.explained = {word.lower() for word in re.findall(r"^(?:• )?([^—\n]+) — [^\n]*\(", text, re.M)
                        if not re.fullmatch(r"[A-Z]\S*(?: [A-Z]\S*)+", word)}
    problems = []
    # Its partner may share a word with it, so this is read before its own name is taken out of the text.
    if partner := re.search(r"^Partner with ([^(\n]+?) *(?:\(.*)?$", text, re.M):
        text = text.replace(partner[0], "")
        reader.seen.add("partner")
        reader.read(f"When ~ enters, target player may search their library for a card named ⟨{partner[1]}⟩, reveal it, put it into their hand, then shuffle.")
    for line in paragraphs(name, text, legendary):
        try:
            reader.read(line)
        except Unread as error:
            problems.append(str(error))
    if any(value is None and stat not in reader.sized for value, stat in zip(size, ("power", "toughness"))) and not problems:
        problems.append("power or toughness is *")
    # The engine gives a card every keyword in its data, so one it lacks rules for would be ignored without a word.
    problems += [k for k in sorted(keywords - reader.seen) if not two_sided and (k in KEYWORDS or k in PRINTED_KEYWORDS) and not problems]
    if reader.is_room and not problems:  # on the battlefield its rules find it by its door, so these would never match
        problems += [f"a Room with {kind}" for kind in reader.by_card()]
    if problems:
        return Parsed(None, problems)
    facts = [f"(deffacts {reader.key}\n   " + "\n   ".join(dict.fromkeys(reader.facts)) + ")"] if reader.facts else []
    return Parsed("\n\n".join([*facts, *reader.out]) + "\n")


def paragraphs(name, text, legendary=False):
    """The card's abilities, with its own name as ~ and without reminder text. The modes of one ability stay together."""
    text = re.sub(r"\s*\([^)]*\)", "", text).replace("−", "-").replace("’", "'")
    for one in [name, *(short_names(name) if legendary else [name.split(",")[0]])]:
        text = re.sub(rf"(?<![\w-]){re.escape(one)}(?![\w-])", "~", text)
    text = re.sub(rf"\b[Tt]his (?:{THIS})\b", "~", text)
    if legendary:  # only the legend itself is called he or she
        text = re.sub(r"\b(?:[Hh]is|[Hh]er) (?=power|toughness|controller|owner|mana|counters|name|base)", "~'s ", text)
        text = re.sub(r"\b(?:[Hh]e|[Ss]he)'s\b", "~ is", text)
        text = re.sub(r"\b(?:[Hh]e|[Ss]he|him|her)\b", "~", text)
    if re.search(r"^Hideaway \d", text, re.M):  # these are linked (rule 607.2a)
        text = text.replace("the exiled card", "the hidden card")
    # So are these, if just one instruction exiles anything and it is one that notes what it exiled.
    if len(re.findall(r"\bexiles?\b", text, re.I)) == 1 and re.search(rf"{EXILE_TOP}\.$", text, re.I | re.M):
        text = text.replace("cards exiled with ~", "the linked cards")
    text = re.sub(r"\n(?=[•+] )", " ", text)
    # A paragraph that says what happens instead belongs to the one before it.
    text = re.sub(rf"(?<=\.)\n(?:(?:{'|'.join(ABILITY_WORDS)}) — )?(?=If [^,.\n]+, instead )", " ", text, flags=re.I)
    return [line.strip() for line in text.split("\n") if line.strip()]


def short_names(name):
    """What the text of a legend may call it: "Boro", or "Ensign Chekov" for Ensign Pavel Chekov."""
    first = name.split(",")[0]
    words = first.split()
    found = [first, re.split(r" (?:of|the|from|and|in|at) ", first)[0], f"{words[0]} {words[-1]}", words[-1], words[0]]
    return [one for one in found if one[0].isupper() and one not in ("The", "A", "An") and (one not in SUBTYPES or one in SUBTYPES_OF["Planeswalker"])
            and one.lower() not in CARD_TYPES and one.lower() not in KEYWORDS and one.lower() not in COMMON]


COMMON = """tap untap exile destroy counter draw return target create put search sacrifice discard choose double turn power life mana
    all each when whenever at if you your equip ward add enters master commander player combat upkeep""".split()


def reduced(cost, by):
    """A cost less another: coloured mana first takes away the same colour, and anything over takes away generic mana."""
    left, generic = [s for s in cost if not s.isdigit()], sum(int(s) for s in cost if s.isdigit())
    for symbol in by:
        if symbol.isdigit():
            generic -= int(symbol)
        elif symbol in left:
            left.remove(symbol)
        elif "/" in symbol or symbol == "X":
            raise Unread("a cost less a hybrid one")
        else:
            generic -= 1
    return " ".join([str(max(generic, 0))] * (generic > 0 or not left) + left)


ATTACKS = "time it has attacked this turn"
SETTLED = ("you cast it", "it was cast from your graveyard")  # conditions that can't change once they are true
ROMAN_NUMERALS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
TITLE = r"^(?!Choose )[A-Z][^\s—{:.]*(?: (?:[A-Z][^\s—{:.]*|a|an|and|for|in|of|on|the|to))* — "  # flavor words (rule 207.2d)
ROMAN = rf"(?:{'|'.join(ROMAN_NUMERALS)})"


@dataclass
class Trigger:
    lhs: list  # patterns on what happened, with ?event as its ID
    event: dict = field(default_factory=dict)  # what the ability can remember, as in Ability
    once: bool = False


class CardReader:
    def __init__(self, name, types, subtypes, keywords, costs_x):
        self.key, self.types, self.subtypes, self.keywords = card_key(name), set(types), set(subtypes), keywords
        self.costs_x = costs_x
        self.is_spell = bool(self.types & SPELL_TYPES)
        self.is_room = "Room" in self.subtypes
        self.called = name
        self.given = False  # an ability in quotation marks, which is found by a keyword of its own instead of by a card
        self.out, self.facts, self.seen, self.count = [], [], set(), 0
        self.spell = None
        self.explained = set()
        self.buried = False  # whether the ability being read now works in the graveyard (rule 113.6k)
        self.only = []  # conditions for the ability being read now, as patterns
        self.sized = set()  # which of power and toughness an ability sets
        self.mana_cost = ()
        self.size = None, None  # the power and toughness printed on it
        self.escalate = None
        self.sacrifices = False  # whether one thing is sacrificed to cast it
        self.creature_at = None  # which rule makes a Spacecraft a creature

    def name(self):
        self.count += 1
        return f"{self.key}-{self.count}"

    unique = name

    def fact(self, kind, text):
        self.facts.append(f"({kind} (card {self.key}){' ' if text else ''}{text})")

    def me(self, slots="", left=" (left FALSE)"):
        """A pattern for this permanent, as ?self."""
        if self.buried:
            if slots or self.given:
                raise Unread("an ability that works in the graveyard")
            return f"(zone-card (id ?self) (zone graveyard) (card {self.key}) (owner ?c))"
        slot = "keywords" if self.given else "doors" if self.is_room else None  # each unlocked door has its own rules
        named = f"({slot} $? {self.key} $?)" if slot else f"(card {self.key})"
        return f"(permanent (id ?self) {named} (controller ?c){slots}{left})"

    def by_card(self):
        """The kinds of facts in its rules that name the card itself."""
        text = "\n".join([*self.facts, *self.out])
        first = r"^ *(?:\(logical )?(?:\?[\w-]+ <- )?\((?!assert|action|resolving|happened|grants)([\w-]+) "
        return sorted(set(re.findall(rf"{first}[^\n]*\(card {self.key}\)", text, re.M)))

    def write(self, lhs, rhs, salience=0):
        self.out.append(rule(self.name(), lhs, rhs, salience))

    # --- One paragraph ---

    def read(self, line):
        if match := re.match(r"Max speed — ", line):
            return self.at_max_speed(line[match.end():])
        if '"' in line and self.granted_mana(line):
            return
        line = self.named(self.unquoted(line))
        if match := re.match(rf"({ROMAN}(?:, {ROMAN})*) — (.+)", line):
            return self.chapter([ROMAN_NUMERALS[n] for n in match[1].split(", ")], re.sub(TITLE, "", self.unlabelled(match[2])))
        if match := re.match(r"Boast — (.+?)\.?$", line):  # rule 702.142a
            line = f"{match[1]}. Activate only if ~ attacked this turn and only once each turn."
        line = self.unlabelled(line)
        kept = len(self.out), len(self.facts), self.count, self.spell and vars(self.spell).copy()
        if "defending player controls" in line and not line.startswith(("Whenever ~ attacks, ", "~ can't attack unless ")):
            raise Unread(line.rstrip("."))  # it is about the attack that triggered it (rule 508.5)
        for reader in (self.keyword_line, self.keyword_with_value, self.modal, self.once_only, self.exert, self.more_mana, self.trigger, self.loyalty, self.activated, self.casting,
                       self.entering,
                       self.static, self.spell_effect):
            try:
                if reader(line):
                    return
            except Unread as error:
                if reader in (self.modal, self.exert, self.more_mana, self.trigger, self.loyalty, self.activated, self.spell_effect):
                    raise Unread(self._clause(error, line)) from error
            del self.out[kept[0]:], self.facts[kept[1]:]
        raise Unread(line.rstrip("."))

    def at_max_speed(self, line):
        """An ability this has only while its controller's speed is 4 (rule 702.178a). That is another condition for each rule that
        lets it be used, watches for its event or makes its effect last."""
        try:
            self.only_while(MAX_SPEED, line)
        except Unread:
            raise Unread("Max speed — " + line.rstrip("."))

    def only_while(self, needs, line):
        """An ability that this has only while this pattern matches."""
        first, facts = len(self.out), len(self.facts)
        self.only = [needs]
        try:
            self.read(line)
        finally:
            self.only = []
        starts = [text for text in self.out[first:] if not re.search(r"\((?:resolving|picking) |-used\n", text)]
        if not starts or not all(needs in text for text in starts) or any(
                not re.match(r"\((needs-target|object-cost|modes?|could-produce) ", fact) for fact in self.facts[facts:]):
            raise Unread(line.rstrip("."))

    def unquoted(self, line):
        """With a keyword in place of each ability in quotation marks, and of "this ability". Whatever gets that keyword, as a
        token, a copy or for as long as an effect lasts, has the ability (rule 707.9a)."""
        def keyword(match):
            text, after = match[1], line[match.end():]
            name = self.ward(text[len("Ward—"):]) if text.startswith("Ward—") else self.give(text.rstrip(".,") + ".")
            return name + "." * (text.endswith(".") and bool(re.match(r"$| [A-Z~]", after)))
        line = line.replace('"legend rule"', "legend rule")
        line = re.sub(r'\bemblem with "([^"]+)"', lambda match: f"emblem with {emblem(self, match[1])}" + "." * match[1].endswith("."), line)
        line = re.sub(r'"([^"]+)"', keyword, line)  # first, since such an ability may give itself
        line = re.sub(rf"\b(have|has|gains?|and|with) ({PLAIN})(?= until|[.,]|$)",
                      lambda match: f"{match[1]} {self.give(' '.join(meaning(match[2])))}", line)
        this = r"((?:has|have|and) )this ability\b"
        if re.search(rf"\bcopy of .+, except .*{this}", line):
            line = re.sub(this, rf"\1{self.key if self.given else self.give(line)}", line)
        return line

    def give(self, text):
        """Writes the rules of an ability that something is given, and returns the keyword that they look for."""
        reader = CardReader(f"has-{self.name()}", (), (), set(), False)
        reader.given, reader.called, reader.explained = True, self.called, self.explained
        reader.read(text)
        if reader.by_card() or not reader.out:  # its rules would look for a card, or say nothing
            raise Unread(text)
        self.out += [_apart(text, reader.key) for text in reader.out]
        self.facts += reader.facts
        return reader.key

    def named(self, line):
        """Marks where a name ends, for a copy or for a card to look for, and writes it out in full."""
        def name(match):
            text = match[1].rstrip()
            return "⟨" + (self.called if text == "~" else text.replace("~", self.called.split(",")[0])) + "⟩"
        line = re.sub(r"(?:(?<=\blibrary for a card named )|(?<=\blibrary and/or graveyard for a card named ))([A-Z~][\w' ,~-]*?)(?=, (?:reveal|put|then) )", name, line)
        return re.sub(r"(?<=\bname is )([A-Z~][\w' ,~-]*?)(?=,? and |, (?:it|he|she|they|~)[ ']|\.|$)", name, line)

    def once_only(self, line):
        """Exhaust, and power-up, which also costs less by its mana cost on the turn it enters."""
        match = re.match(rf"(Exhaust|Power-up) — ({MANA}): ", line)
        if not match or match[1].lower() not in self.keywords:
            return False
        name, cost = self.name(), symbols(match[2])
        text, speed, needs, once = self.limits(line[match.end():])
        if once:
            raise Unread(line)
        self.ability_body(name, text, itself=True)
        self.out.append(rule(f"{name}-used", [f"(happened (action activate) (ability {name}) (object ?self))"],
                             [f"(assert (note (name used-up) (source ?self) (data {name})))"]))
        unused, new = f"(not (note (name used-up) (source ?self) (data {name})))", "(note (name this-turn) (data new ?self))"
        slots = f"(action activate) (ability {name}){speed}"
        if match[1] == "Exhaust":
            self.offer(name, f"{slots} (cost {cost})", [*needs, unused])
        else:
            self.offer(name, f"{slots} (cost {cost})", [*needs, unused, f"(not {new})"])
            self.offer(f"{name}-new", f"{slots} (cost {reduced(cost.split(), self.mana_cost)})", [*needs, unused, new])
        return True

    def limits(self, text):
        """Takes "Activate only ..." off the end. Returns what is left, the speed, what must be true, and how many times a turn, or 0."""
        limits = []
        while found := re.fullmatch(r"(.+?\.) (Activate (?:only|no more than) [^.]+)\.?", text):
            limits += re.split(r" and only (?=once|if|as)", found[2])
            text = found[1]
        speed, needs, once = "", [], 0
        for limit in limits:
            limit = limit if limit.startswith("Activate") else f"Activate only {limit}"
            if limit == "Activate only as a sorcery":
                speed = " (speed sorcery)"
            elif limit == "Activate only during your turn":
                needs.append("(turn (active ?c))")
            elif limit == "Activate only once each turn":
                once = 1
            elif found := re.fullmatch(rf"Activate no more than (twice|{NUMBER} times) each turn", limit):
                once = 2 if found[1] == "twice" else number(found[1].split()[0])
            elif found := re.fullmatch(r"Activate only if (.+)", limit):
                needs += condition(None, self.any_land(found[1]))
            else:
                raise Unread(limit)
        return text, speed, needs, once

    def unlabelled(self, line):
        """Without an ability word or flavor word in front, which have no rules meaning (rules 207.2c and d)."""
        if match := re.match(r"([A-Z][^—{:.]*) — ", line):
            word = match[1].lower().replace(" ", "-")
            if word in ABILITY_WORDS or word in self.keywords and word not in DASH_KEYWORDS and match[1].lower() not in self.explained:
                return line[match.end():]
        return line

    @staticmethod
    def _clause(error, line):
        """The sentence at fault, if the error names one, or the whole paragraph."""
        clause = str(error)
        return clause if clause and clause in line else line.rstrip(".")

    # --- Keywords ---

    def keyword_line(self, line):
        parts = [p.strip() for p in re.split(r"[,;] ", line)]
        words = [p.lower().replace(" ", "-") for p in parts]
        if re.fullmatch(r"Partner—.+|Choose a Background|Doctor's companion", line):
            return True  # these only say who may lead a deck together (rule 702.124a)
        if line == "Unleash" or line == "Ascend" and self.is_spell:
            return False
        if all(w in KEYWORDS or w in PRINTED_KEYWORDS or w in DECK_KEYWORDS for w in words) and len(set(words)) == len(words):
            if "hexproof" in words and "hexproof-from" in self.keywords:  # the engine takes those two together for the second alone
                raise Unread(line)
            if missing := [p for p, w in zip(parts, words) if w not in DECK_KEYWORDS and w not in self.keywords]:
                raise Unread(", ".join(missing))
            self.seen.update(words)
            return True
        if len(words) > 1 and set(words) == {"cascade"} <= self.keywords:
            self.fact("has-times", f"(keyword cascade) (times {len(words)})")
            self.seen.add("cascade")
            return True
        if len(set(words)) < len(words):  # the engine gives a card each keyword once
            return False
        return any(self.keyword_with_value(part) for part in [line]) or (
            len(parts) > 1 and all(self.keyword_line(p) for p in parts))

    def keyword_with_value(self, line):
        if sentences := meaning(line):
            for sentence in sentences:
                if "{power}" in sentence and not self.size[0]:
                    raise Unread(line)
                self.read(sentence.replace("{power}", str(self.size[0])))
            return True
        if match := re.fullmatch(rf"Echo ({MANA})", line, re.I):
            self.echo(match[1])
        elif line == "Unleash":
            self.fact("unleashes", "")
            self.seen.add("unleash")
        elif line == "Ascend" and self.is_spell:  # rule 702.131a
            Ability.write(self.spell_ability(), ["(test (>= (length$ (find-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (eq ?f:left FALSE)))) 10))"],
                          ["(assert (note (name citys-blessing) (data ?c)))"])
            self.spell_text.append(line)
            self.seen.add("ascend")
        elif match := re.fullmatch(r"Toxic (\d+)", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords toxic-{match[1]}")
        elif match := re.fullmatch(rf"Entwine ({MANA})", line, re.I):  # rule 702.42a
            modes = sum(fact.startswith("(mode (card") for fact in self.facts)
            if not modes:
                raise Unread(line)
            self.fact("cast-option", f"(name entwine) (cost {symbols(match[1])}) (least {modes}) (most {modes})")
        elif match := re.fullmatch(r"(Jump-start|Retrace)", line, re.I):  # rules 702.133a and 702.81a
            card = "land card" if match[1].lower() == "retrace" else "card"
            self.fact("graveyard-cast", f"(name {match[1].lower()}) (cost {' '.join(self.mana_cost)}) (pay-with {object_cost(self, 'discard', 'a', card)})")
        elif match := re.fullmatch(r"Escape—([^.]+)\.?", line, re.I):  # rule 702.138a
            cost = read_cost(self, match[1])
            if set(cost) - {"cost", "pay-with"}:
                raise Unread(line)
            self.fact("graveyard-cast", f"(name escape) {cost_slots(cost)}")
        elif match := re.fullmatch(r"Ward \{(\d+)\}", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords ward-{match[1]}")
        elif match := re.fullmatch(r"Ward—(.+)", line):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {self.ward(match[1])}")
        elif match := re.fullmatch(r"(?:~ has )?ward \{X\}, where X is ([^.]+)\.?", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {self.ward_x(match[1])}")
        elif match := re.fullmatch(r"Firebending (\d+)", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords firebending-{match[1]}")
        elif match := re.fullmatch(r"Firebending X, where X is ([^.]+)\.?", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {self.firebending_x(match[1])}")
        elif match := re.fullmatch(r"Protection from (white|blue|black|red|green)(?: and from (white|blue|black|red|green))?", line, re.I):
            words = " ".join(f"protection-from-{COLORS[c.lower()]}" for c in match.groups() if c)
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {words}")
        elif re.fullmatch(rf"Hexproof from {FROM}", line, re.I):  # rule 702.11f
            self.seen.add("hexproof")  # the card's data names that as well
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {' '.join(keyword_words(line))}")
        elif match := re.fullmatch(rf"Equip ({MANA})", line, re.I):
            self.fact("equip", f"(cost {symbols(match[1])})")
        elif match := re.fullmatch(rf"Equip ({'|'.join(SUBTYPES)}|legendary) (?:creature )?({MANA})", line, re.I):
            self.activated(f"{match[2]}: Attach ~ to target {match[1]} creature you control. Activate only as a sorcery.")
        elif line == "Read ahead":
            self.fact("read-ahead", "")
        elif match := re.fullmatch(rf"Reconfigure ({MANA})", line, re.I):
            self.fact("reconfigure", f"(cost {symbols(match[1])})")
        elif match := re.fullmatch(rf"Bestow ({MANA})", line, re.I):
            self.fact("cast-option", f"(name bestow) (cost {symbols(match[1])}) (instead TRUE)")
            self.fact("enchant", "(types Creature)")
        elif match := re.fullmatch(rf"Cycling ({MANA})", line, re.I):
            self.fact("hand-ability", f"(does cycling) (cost {symbols(match[1])})")
        elif match := re.fullmatch(rf"(Basic land|{'|'.join(SUBTYPES)})cycling ({MANA})", line, re.I):
            self.landcycling(match[1], match[2])
        elif match := re.fullmatch(rf"(Kicker|Buyback) ({MANA})", line, re.I):
            self.fact("cast-option", f"(name {match[1].lower()}) (cost {symbols(match[2])})")
            if match[1].lower() == "buyback":
                self.out.append(rule(f"{self.key}-buyback", [
                    f"(resolving (ability spell) (card {self.key}) (object ?spell) (paid buyback))"],
                    ["(assert (todo (action move) (object ?spell) (to hand)))"], -1000))
        elif match := re.fullmatch(rf"Flashback ({MANA})", line, re.I):
            self.fact("graveyard-cast", f"(name flashback) (cost {symbols(match[1])})")
        elif match := re.fullmatch(r"Flashback—([^.]+)\.?", line, re.I):
            cost = read_cost(self, match[1])
            if set(cost) - {"cost", "pay-with"}:
                raise Unread(line)
            self.fact("graveyard-cast", f"(name flashback) {cost_slots(cost)}")
        elif match := re.fullmatch(rf"(Embalm|Eternalize) ({MANA})", line, re.I):  # rules 702.128a and 702.129a
            name = self.name()
            self.offer(name, f"(action activate) (ability {name}) (cost {symbols(match[2])}) (exile TRUE) (speed sorcery)", [], buried=True)
            self.out.append(rule(f"{name}-does", [f"(resolving (ability {name}) (source ?self) (controller ?c))"], [
                "(assert (todo (action create-token) (player ?c) (count 1) (copy ?self) (without mana-cost) (subtypes Zombie) (set colors) "
                + ("(colors W)" if match[1] == "Embalm" else "(colors B) (power 4) (toughness 4)") + "))"]))
        elif match := re.fullmatch(rf"Mayhem ({MANA})", line, re.I):
            self.fact("graveyard-cast", f"(name mayhem) (cost {symbols(match[1])})")
        elif line == "Mayhem":  # without a cost, it may be played as a land (rule 702.187c)
            self.write(["(choosing (player ?c))", f"(zone-card (id ?self) (zone graveyard) (card {self.key}) (owner ?c) (discarded TRUE))"],
                       ["(assert (permit (player ?c) (object ?self) (duration choice) (play TRUE)))"])
        elif match := re.fullmatch(rf"Beam me up ({MANA})", line, re.I):
            self.fact("graveyard-cast", f"(name beam-me-up) (cost {symbols(match[1])}) "
                      f"(pay-with {object_cost(self, 'return', 'a', 'creature you control to its owner' + chr(39) + 's hand')})")
        elif match := re.fullmatch(rf"Evoke ({MANA})", line, re.I):
            self.fact("cast-option", f"(name evoke) (cost {symbols(match[1])}) (instead TRUE)")
        elif match := re.fullmatch(rf"Dash ({MANA})", line, re.I):
            self.fact("cast-option", f"(name dash) (cost {symbols(match[1])}) (instead TRUE)")
        elif match := re.fullmatch(rf"Blitz ({MANA})", line, re.I):
            self.fact("cast-option", f"(name blitz) (cost {symbols(match[1])}) (instead TRUE)")
        elif match := re.fullmatch(rf"(Morph|Megamorph|Disguise)(?: ({MANA})|—([^.]+)\.?)", line, re.I):
            cost = read_cost(self, match[2] or match[3])
            if set(cost) - {"cost", "pay-with"}:
                raise Unread(line)
            self.fact("turn-up", f"(name {match[1].lower()}) {cost_slots(cost)}")
        elif match := re.fullmatch(rf"As ~ is turned face up, put ({NUMBER}) ({COUNTER}) counters? on it\.", line):
            self.fact("turns-up-with", f"(counters {match[2]} {number(match[1])})")
        elif match := re.fullmatch(r"Hideaway (\d+)", line, re.I):
            self.write(["(happened (id ?event) (action enter-battlefield) (object ?self))", self.me(left="")], [
                f"(assert (trigger-pending (ability hideaway-{match[1]}) (source ?self) (controller ?c) (event ?event)))"])
        elif line == "Riot":
            self.write([f"(entering (line ?line) (object ?self) (card {self.key}))"], ["(propose-riot ?line ?self)"])
        elif match := re.fullmatch(rf"Sneak ({MANA})", line, re.I):
            self.fact("cast-option", f"(name sneak) (cost {symbols(match[1])}) (instead TRUE) (pay-with sneak)")
        elif match := re.fullmatch(r"Teamwork (\d+)", line, re.I):
            self.facts.append(f"(object-cost (ability teamwork-{match[1]}) (does tap) (total {match[1]}))")
            self.fact("cast-option", f"(name teamwork) (pay-with teamwork-{match[1]})")
        elif match := re.fullmatch(r"Affinity for (.+)", line, re.I):
            self.cheaper(1, how_many(Ability(self.key, "x", [], []), match[1] + " you control"))
        elif match := re.fullmatch(r"Crew (\d+)", line, re.I):
            self.facts.append(f"(object-cost (ability crew-{match[1]}) (does tap) (total {match[1]}))")
            self.offer(self.name(), f"(action activate) (ability crew) (pay-with crew-{match[1]})", [])
            self.seen.add("crew")
        elif match := re.fullmatch(rf"Escalate ({MANA})", line, re.I):
            self.escalate = symbols(match[1])
        elif re.fullmatch(r"Increment", line):
            if "increment" not in self.keywords:
                raise Unread(line)
            self.seen.add("increment")
        elif re.fullmatch(r"Station\.?", line):
            if "station" not in self.keywords:
                raise Unread(line)
            self.seen.add("station")
        elif match := re.fullmatch(r"(\d+)\+ \| (.+)", line):
            self.stationed(int(match[1]), match[2])
        elif match := re.fullmatch(rf"Foretell ({MANA})", line, re.I):
            self.fact("foretell", f"(cost {symbols(match[1])})")
        elif match := re.fullmatch(rf"Overload ({MANA})", line, re.I):
            self.fact("cast-option", f"(name overload) (cost {symbols(match[1])}) (instead TRUE)")
            self.with_overload()
        elif (match := re.fullmatch(r"Enchant ([A-Z]\w+)", line)) and match[1] in SUBTYPES:
            self.fact("enchant", f"(subtypes {SUBTYPES[match[1]]})")
        elif match := re.fullmatch(r"Enchant (creature|permanent|land|artifact|enchantment|planeswalker|player|opponent)"
                                   r"(?: or (creature|land|artifact|planeswalker))?( you control| an opponent controls)?", line, re.I):
            first = match[1].lower()
            kinds = [m.capitalize() for m in match.groups()[:2] if m and m.lower() not in ("permanent", "player", "opponent")]
            whose = "opponent" if first == "opponent" or "opponent" in (match[3] or "") else "you" if match[3] else None
            self.fact("enchant", " ".join([*([f"(types {' '.join(kinds)})"] if kinds else []),
                                           *([f"(controller {whose})"] if whose else []),
                                           *(["(player TRUE)"] if first in ("player", "opponent") else [])]))
        else:
            return False
        return True

    def echo(self, cost):
        """Paid once by each player who controls it, at the first upkeep they get (rule 702.30a)."""
        owed, self.only = self.only, [*self.only, "(not (note (name echoed) (source ?self) (player ?c)))"]
        try:
            self.read(f"At the beginning of your upkeep, sacrifice ~ unless you pay {cost}.")
        finally:
            self.only = owed
        self.write([self.me(), "(happened (action begin-step) (step upkeep) (player ?c))"],
                   ["(assert (note (name echoed) (source ?self) (player ?c)))"], -9500)

    def ward(self, text):
        """The keyword for a ward whose cost isn't just mana. A ward fact says what that cost is."""
        keyword, text = f"ward-{self.name()}", text.rstrip(".,")
        first, _, second = text.partition(" or ")
        if second and re.match(r"(?:pay|discard|sacrifice) ", second):  # offered in turn, so that they can choose either
            other = self.ward(second[0].upper() + second[1:])
            self.ward_fact(keyword, first, f" (or-else {other})", f", or else {second}")
        else:
            self.ward_fact(keyword, text)
        return keyword

    def ward_x(self, text):
        """The keyword for a ward {X}. X is worked out as the ability resolves (rule 702.21b)."""
        keyword = f"ward-{self.name()}"
        ability = Ability(self.key, keyword, self.out, self.facts)
        ability.itself = True
        value = quantity(ability, text)
        ability.write([*value.lhs, "(resolving (about ?item))", "(stack-item (id ?item) (controller ?o))"],
                      [f"(bind ?cost {value.expr})", "(assert (todo (action offer) (player ?o) (cost ?cost) (otherwise ward-counter)\n"
                       '                 (reason (str-cat "Ward: pay {" ?cost "}."))))'])
        return keyword

    def firebending_x(self, text):
        """The keyword for "firebending X". X is worked out as the ability resolves."""
        keyword = f"firebending-{self.name()}"
        ability = Ability(self.key, keyword, self.out, self.facts)
        ability.itself = True
        value = quantity(ability, text)
        ability.write(value.lhs, [f"(assert (todo (action add-mana) (player ?c) (duration combat) (mana (mana-list R {value.expr}))))"])
        return keyword

    def ward_fact(self, keyword, text, more="", also=""):
        if re.fullmatch(r"Pay life equal to ~'s power", text):
            slots = "(life power)"
        else:
            cost = read_cost(self, text)
            if set(cost) - {"cost", "pay-with", "waterbend"} or "X" in cost.get("cost", "").split():
                raise Unread(f"Ward—{text}")
            slots = cost_slots(cost)
        shown = text[0].lower() + text[1:].replace("~", "this") + also
        self.facts.append(f'(ward (keyword {keyword}) {slots}{more} (reason "Ward: {shown}."))')

    def stationed(self, many, text):
        """What a Spacecraft has with this many charge counters. With the most, it is also a creature."""
        words = [w.strip().lower().replace(" ", "-") for w in text.split(",")]
        if any(w not in KEYWORDS for w in words):
            raise Unread(text)
        self.seen.update(words)
        if self.creature_at is not None:  # it is only a creature with the most, and they are printed fewest first
            self.out[self.creature_at] = self.out[self.creature_at].replace("layer 4 add-types Creature ", "")
        self.creature_at = len(self.out)
        charged = f" (timestamp ?t) (counters $?charge&:(>= (counter-count charge ?charge) {many}))"
        self.lasting([self.me(charged)], "?self", f"layer 4 add-types Creature layer 6 add-keywords {' '.join(words)}")

    def cheaper(self, each, times, needs=()):
        """This spell costs this much less for each. What it is cast for is worked out as the player is offered it."""
        self.write([f"(action (action cast) (card {self.key}) (player ?c) (object ?self))", *times.lhs, *needs],
                   [f"(assert (cost-change (player ?c) (object ?self) (card {self.key}) (source ?self) (amount (* -{each} {times.expr}))))"])

    def landcycling(self, kind, cost):
        name = self.name()
        self.fact("hand-ability", f"(does {name}) (cost {symbols(cost)})")
        wanted = "basic land" if kind.lower() == "basic land" else SUBTYPES[kind.capitalize()]
        ability = Ability(self.key, name, self.out, self.facts)
        read_sentence(ability, f"search your library for a {wanted} card, reveal it, put it into your hand, then shuffle")

    def with_overload(self):
        """Its text again with "each" for "target" (rule 702.96a). The version with targets needs them only without it."""
        if self.spell is None:
            raise Unread("Overload")
        for text in self.spell_text:
            if len(re.findall(r"\btarget\b", text)) != 1:
                raise Unread("Overload")
        self.facts[:] = [f[:-1] + " (without overload))" if f.startswith("(needs-target") else f for f in self.facts]
        body = " ".join(re.sub(r"\btarget\b", "each", t) for t in self.spell_text)
        name = f"{self.key}-overload"
        self.out.append(rule(name, [f"(resolving (ability spell) (card {self.key}) (paid overload))"],
                             [f"(assert (todo (action then) (ability {name})))"]))
        read_effects(Ability(self.key, name, self.out, self.facts), body)

    # --- Spells ---

    def spell_ability(self):
        if self.spell is None:
            self.spell = Ability(self.key, "spell", self.out, self.facts, spell=True, x=Amount("?x") if self.costs_x else None)
            self.spell.name, self.spell.sacrifices = f"{self.key}-spell", self.sacrifices
            self.spell_text = []
        return self.spell

    def spell_effect(self, line):
        if not self.is_spell:
            return False
        ability = self.spell_ability()
        read_effects(ability, line)
        self.spell_text.append(line)
        return True

    def casting(self, line):
        """How it may be cast, and what that costs."""
        if re.fullmatch(r"~ can't be countered\.?", line):
            self.fact("cant-be-countered", "")
        elif match := re.fullmatch(r"Cast ~ only (?:(during combat)(?: (on your turn|on an opponent's turn))?|(during your turn)|if (.+?))\.?", line):
            combat, whose, mine, needs = match.groups()
            pattern = condition(None, needs) if needs else ["(turn" + (f" (step {COMBAT})" if combat else "")
                                                            + (" (active ?c)" if mine or whose == "on your turn" else " (active ~?c)" if whose else "") + ")"]
            self.write([f"?action <- (action (action cast) (card {self.key}) (player ?c))",
                        f"(not (and {' '.join(pattern)}))" if len(pattern) > 1 else f"(not {pattern[0]})"], ["(retract ?action)"])
        elif re.fullmatch(r"~ can be your commander\.?", line):
            pass
        elif match := re.fullmatch(r"As an additional cost to cast ~, (.+?)\.?", line):
            self.additional_cost(match[1])
        elif match := re.fullmatch(r"~ costs \{(\d+|X)\} less to cast(?: for each (.+?)|, where X is (.+?)| if (.+?))\.?", line):
            many, each, x, needs = match.groups()
            ability = Ability(self.key, "x", [], [])
            if (many == "X") != bool(x) or needs and "target" in needs:
                raise Unread(line)
            times = how_many(ability, each) if each else quantity(ability, x) if x else Amount("1")
            self.cheaper(1 if x else int(many), times, condition(None, needs) if needs else ())
        elif match := re.fullmatch(r"You may cast ~ from your graveyard(?: as long as (.+?))?\.?", line):
            self.write(["(choosing (player ?c))", f"(zone-card (id ?self) (zone graveyard) (card {self.key}) (owner ?c))",
                        *(condition(None, match[1]) if match[1] else [])], ["(assert (permit (player ?c) (object ?self) (duration choice)))"])
        elif match := re.fullmatch(r"If (you control .+?), you may cast ~ without paying its mana cost\.?", line):
            pattern = condition(None, match[1])
            self.instead("free", "", pattern)
        elif match := re.fullmatch(r"(?:If (.+?), y|Y)ou may ((?:pay|sacrifice|discard|exile|return|tap) .+?) rather than pay ~'s mana cost(?: if (.+?))?\.?", line):
            cost = read_cost(self, match[2])
            if match[1] and match[3] or set(cost) - {"cost", "pay-with"}:
                raise Unread(line)
            needs = match[1] or match[3]
            self.instead("alternative", f" {cost_slots(cost)}", condition(None, needs) if needs else [])
        elif match := re.fullmatch(rf"~ costs ({MANA}) more to cast for each target beyond the first\.?", line):
            self.fact("strive", f"(cost {symbols(match[1])})")
        else:
            return False
        return True

    def instead(self, name, cost, needs):
        """A cost that may be paid in place of its mana cost while these patterns match (rule 118.9)."""
        self.fact("cast-option", f"(name {name}){cost} (instead TRUE)")
        if needs:
            negated = f"(not (and {' '.join(needs)}))" if len(needs) > 1 else f"(not {needs[0]})"
            self.write([f"?action <- (action (action cast) (card {self.key}) (player ?c) (paid {name}))", negated], ["(retract ?action)"])

    def additional_cost(self, text):
        """One that must be paid, or a choice of two, each offered as a cast-option in place of casting it plainly."""
        if text == "pay X life" and not self.costs_x and self.spell is None:
            self.costs_x = True
            return self.fact("cast-cost", "(cost life-X)")
        choices = re.split(r" or (?=pay |discard |sacrifice |exile |tap |return |blight )", text)
        costs = [read_cost(self, choice) for choice in choices]
        if any(set(cost) - {"cost", "pay-with"} for cost in costs) or len(costs) > 2:
            raise Unread(text)
        if len(costs) == 1:
            self.sacrifices = bool(re.match(r"sacrifice an? ", text))
            return self.fact("cast-cost", cost_slots(costs[0]))
        if any(f.startswith("(cast-option") for f in self.facts):
            raise Unread(text)
        for n, (choice, cost) in enumerate(zip(choices, costs), 1):
            self.fact("cast-option", f"(name either-{n}) {cost_slots(cost)}")
        self.write([f"?action <- (action (action cast) (card {self.key}) (paid nil))"], ["(retract ?action)"])

    # --- Activated abilities ---

    def loyalty(self, line):
        match = re.fullmatch(r"([+-]?(?:\d+|X)): (.+)", line)
        if not match or "Planeswalker" not in self.types:
            return False
        name = self.name()
        self.fact("loyalty-ability", f"(does {name}) (loyalty {match[1].lstrip('+')})")
        self.ability_body(name, match[2], x=Amount("?x") if "X" in match[1] else None)
        return True

    def activated(self, line):
        if match := re.fullmatch(r"(\{[^:]+\}) or (\{[^:]+\}): (.+)", line):  # a choice of costs is the same ability offered for each
            return all(self.activated(f"{cost}: {match[3]}") for cost in match.groups()[:2])
        match = re.fullmatch(rf"((?:{MANA}|Sacrifice|Discard|Tap|Pay|Return|Exile|Put|Remove|[A-Z])[^:.]*): (.+)", line)
        if not match:
            return False
        text, less = match[2], None
        if cheaper := re.fullmatch(r"(.+?\.) This ability costs \{1\} less to activate for each ([^.]+)\.?", text):
            text, less = cheaper[1], how_many(Ability(self.key, "x", [], []), cheaper[2])
        whole = text
        text, extra, needs, once = self.limits(text)
        limits, lhs = text != whole, [*self.only, *needs]
        if self.is_spell and not re.search(r"\bDiscard ~$", match[1], re.I):  # which only works in a hand
            raise Unread(line)
        price = re.sub(r"(?:^|, )Pay life equal to the number of colors in your commanders?'s? color identity", "", match[1].replace("commanders'", "commander's"))
        cost = read_cost(self, price) if price else {}
        if price != match[1]:
            cost["cost"] = f"{cost.get('cost', '')} (sym-cat life- (length$ ?identity))".strip()
            lhs.append("(player (id ?c) (identity $?identity))")
        if "exile-from-hand" in cost:
            made = re.fullmatch(r"Add ((?:\{[WUBRGC]\})+)(?: or ((?:\{[WUBRGC]\})+))?", text.rstrip("."))
            if not made or len(cost) > 1 or lhs or limits or self.given:
                raise Unread(line)
            self.fact("hand-mana", f"(adds {' '.join(''.join(re.findall(r'{(.)}', part)) for part in made.groups() if part)})")
            return True
        buried = "exile" in cost and "from your graveyard" in match[1] or re.search(r"(?:return|put) ~ from your graveyard", text, re.I)
        if less is None and self.mana_ability(cost, text.rstrip("."), lhs, extra or once, limits):
            return True
        name = self.name()
        if less:
            self.write([f"(action (action activate) (ability {name}) (player ?c) (object ?self))", *less.lhs],
                       [f"(assert (cost-change (player ?c) (object ?self) (ability {name}) (amount (* -1 {less.expr}))))"])
        ability = self.ability_body(name, text, x=Amount("?x") if "X" in cost.get("cost", "").split() else None,
                                    sacrifices="pay-with" in cost, itself=True)
        if "discard" in cost:
            if set(cost) - {"cost", "discard", "pay-with"} or lhs or extra or once:
                raise Unread(line)
            del cost["discard"]
            self.fact("hand-ability", f"(does {name}) {cost_slots(cost)}")
            return True
        if buried and (set(cost) - {"cost", "pay-with", "exile"} or re.search(r"~'s (?:power|toughness|mana value)", text)):
            raise Unread(line)  # by then it is somewhere else
        if once:
            lhs.append(f"(not (note (name used-this-turn) (source ?self) (data {name})))" if once == 1 else
                       "(test (< (length$ (find-all-facts ((?n note)) (and (eq ?n:name used-this-turn) (eq ?n:source ?self) "
                       f"(eq (nth$ 1 ?n:data) {name})))) {once}))")
            self.out.append(rule(f"{name}-used", [
                f"(happened {'' if once == 1 else '(id ?event) '}(action activate) (ability {name}) (object ?self))"],
                [f"(assert (note (name used-this-turn) (source ?self) (data {name}{'' if once == 1 else ' ?event'}) (duration turn)))"]))
        self.offer(name, f"(action activate) (ability {name}) {cost_slots(cost)}{extra}", lhs, buried)
        return True

    def offer(self, name, slots, lhs, buried=False):
        if "Land" in self.types and (adds := re.search(r"\(action mana\).*\(adds (.*)", slots)):  # for lands like Reflecting Pool
            letters = "".join(dict.fromkeys("".join(re.findall(r"(?<![\w?$-])[WUBRGC]+(?![\w-])", adds[1].split("(only")[0]))))
            if letters:
                self.fact("could-produce", f"(mana {' '.join(letters)})")
            if "?chosen-color" in adds[1]:
                self.fact("could-produce", "(chosen TRUE)")
        me = f"(zone-card (id ?self) (zone graveyard) (card {self.key}) (owner ?c))" if buried else self.me()
        self.out.append(rule(name, ["(choosing (player ?c))", me, *lhs],
                             [f"(assert (action (player ?c) (object ?self) (card {self.key}) {slots}))"]))

    def ability_body(self, name, text, x=None, event=None, sacrifices=False, itself=False):
        ability = Ability(self.key, name, self.out, self.facts, x=x, event=event)
        ability.itself = itself
        ability.sacrifices = sacrifices
        if match := re.match(r"(choose .+?) — • ", text, re.I):
            self.modes(ability, match[1], text[match.end():], f"(ability {name})")
        else:
            read_effects(ability, text)
        return ability

    ONLY = (r"(?:an? |)(.+?) spells?( of the chosen type)?"
            r"(?: or (?:to )?activate (?:an ability|abilities) of (?:an? )?(.+?) sources?( of the chosen type)?)?")

    def only_for(self, text):
        """ "Spend this mana only to cast Elf spells", as slots of the action."""
        match = re.fullmatch(r"Spend this mana only to cast " + self.ONLY, text)
        if not match:
            raise Unread(text)
        slots = ""
        for slot, kinds, chosen in (("only", match[1], match[2]), ("only-ability", match[3], match[4])):
            if not kinds:
                continue
            words = re.split(r" or | ", kinds)
            names = [CARD_TYPES.get(w) or SUBTYPES.get(w) or {"legendary": "Legendary"}.get(w) for w in words]
            if None in names or chosen and len(words) > 1 or len(words) > 1 and " or " not in kinds:
                raise Unread(text)
            slots += f" ({slot} {'all' if chosen else 'any'} {' '.join(names)}{' ?chosen-type' if chosen else ''})"
        return slots

    def granted_mana(self, line):
        """ "Lands you control have "{T}: Add one mana of any color."" """
        match = re.fullmatch(r'(?:Each )?(.+?) (?:has|have) "\{T\}: Add (one mana of any color|(?:\{[WUBRGC]\})+)\."', line)
        if not match or self.is_spell:
            return False
        if match[1].lower() in ("equipped creature", "enchanted creature"):
            whose = ["(permanent (id ?self) (attached-to ?q&~nil))", "(permanent (id ?q) (card ?q-card) (controller ?c) (tapped FALSE))"]
            me = f"(permanent (id ?self) (card {self.key}) (left FALSE))"
        else:
            things, me = read_things(match[1]), self.me()
            if things.kind != "permanent" or "(eq {controller} ?c)" not in things.tests:
                raise Unread(line)
            whose = things.pattern("q", [" (card ?q-card)".strip(), "(tapped FALSE)"])
        adds = "W U B R G" if "any" in match[2] else "".join(re.findall(r"\{(\w)\}", match[2]))
        self.write(["(choosing (player ?c))", me, *whose],
                   [f"(assert (action (action mana) (player ?c) (object ?q) (card ?q-card) (tap TRUE) (adds {adds})))"])
        return True

    def mana_rider(self, kind, shares, text):
        """ "When that mana is spent to cast a creature spell, scry 1." Returns the name of the ability, which the mana carries."""
        name, things = self.name(), read_things(kind)
        self.out.append(rule(f"{name}-trigger", [
            f"(happened (id ?event) (action spend-mana) (ability {name}) (object ?cast) (source ?self) (player ?c){' (shares TRUE)' * bool(shares)})",
            *things.pattern("cast")], [f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (event ?event)))"]))
        self.ability_body(name, text)
        return name

    def write_rider(self, name, patterns, note, slots=""):
        """What mana does at once for the spell it is spent on, as a note for the turn."""
        if self.given:
            raise Unread("mana that does something")
        self.out.append(rule(f"{name}-spent", [f"(happened (action spend-mana) (ability {name}) (object ?cast) (source ?self){slots})", *patterns],
                             [f"(assert (note (name {note}) (source ?self) (duration turn)))"]))

    def mana_ability(self, cost, text, lhs, limited, limits, after=None, rider=""):
        """ "{T}: Add {G}." These don't use the stack (rule 605.1a). `after` is an ability that follows at once, and `rider` one
        that triggers as the mana is spent."""
        only = ""
        if found := re.fullmatch(r"(Add [^.]+)\. When that mana is spent to cast an? (.+? spell)( that shares a creature type with your commander)?, (.+)", text):
            if self.given:
                raise Unread(text)
            return self.mana_ability(cost, found[1], lhs, limited, limits, rider=self.mana_rider(*found.groups()[1:]))
        if found := re.fullmatch(rf"(Add [^.]+)\. If any of that mana is spent on an? (.+? spell), it gains ({KEYWORDS_LIST}) until end of turn", text):
            rider = self.name()
            self.write_rider(rider, read_things(found[2]).pattern("cast"), f"enters-gaining) (data ?cast {' '.join(keyword_words(found[3]))}")
            return self.mana_ability(cost, found[1], lhs, limited, limits, rider=rider)
        if found := re.fullmatch(rf"(Add [^.]+)\. If you spend this mana to cast your commander, it enters with a number of additional ({COUNTER}) counters "
                                 "on it equal to the number of times it's been cast from the command zone this game", text):
            rider = self.name()
            self.write_rider(rider, [], f"enters-with-more) (data ?cast {found[2]} ?times", " (amount ?times&~nil)")
            return self.mana_ability(cost, found[1], lhs, limited, limits, rider=rider)
        if (found := re.fullmatch(r"(Add [^.]+)\. (?!Spend this mana|~ deals)(.+)", text)) and not re.search(r"\btarget\b", found[2]):
            name = self.name()
            if not self.mana_ability(cost, found[1], lhs, limited, limits, after=name):
                return False
            self.ability_body(name, found[2], itself=True)
            return True
        if found := re.fullmatch(r"(Add [^.]+\. Spend this mana only to cast [^.]+), and that spell can't be countered", text):
            text, rider = found[1], self.name()
            self.out.append(rule(f"{rider}-protects", [f"(happened (action spend-mana) (ability {rider}) (object ?cast))"],
                                 ["(assert (note (name cant-be-countered) (data ?cast) (duration turn)))"]))
        if found := re.fullmatch(r"(Add [^.]+)\. (Spend this mana only [^.]+)", text):
            text, only = found[1], self.only_for(found[2])
        if match := re.fullmatch(r"Add X mana in any combination of colors, where X is (.+)", text):
            if limited or set(cost) - {"tap", "cost"} or "X" in cost.get("cost", "").split() or "life-" in cost.get("cost", "") or only:
                raise Unread(text)
            name = self.name()
            value = quantity(Ability(self.key, name, [], []), match[1])
            slots = "".join(f" ({k} {v})" for k, v in cost.items() if v)
            self.offer(name, f"(action mana){slots} (adds W U B R G) (mix {value.expr})", [*lhs, *value.lhs, f"(test (> {value.expr} 0))"])
            return True
        if match := re.fullmatch(r"Add one mana of any (?:(color)|type) that (?:a land (?:an opponent controls|(you) control)|"
                                 r"lands your opponents control) could produce", text):
            if set(cost) != {"tap"} or lhs or limits:
                raise Unread(text)
            self.fact("copies-mana", f"(whose {'yours' if match[2] else 'opponents'}) (colorless {'FALSE' if match[1] else 'TRUE'})")
            return True
        if match := re.fullmatch(r"Add (?:an amount of (\{[WUBRGC]\}) equal to (.+)|X (\{[WUBRGC]\}), where X is (.+))", text):
            if limited or set(cost) != {"tap"} or only:
                raise Unread(text)
            name = self.name()
            value = quantity(Ability(self.key, name, [], []), match[2] or match[4])
            self.offer(name, f"(action mana) (tap TRUE) (adds (mana-times {(match[1] or match[3])[1]} {value.expr}))",
                       [*lhs, *value.lhs, f"(test (> {value.expr} 0))"])
            return True
        if text == "For each color among permanents you control, add one mana of that color":
            if limited or set(cost) != {"tap"} or only:
                raise Unread(text)
            self.offer(self.name(), "(action mana) (tap TRUE) (adds (sym-cat (expand$ (colors-of ?c))))", [*lhs, "(test (> (length$ (colors-of ?c)) 0))"])
            return True
        match = re.fullmatch(r"Add ((?:\{[WUBRGC]\})+(?:(?:, or |, | or )(?:\{[WUBRGC]\})+)*|one mana of any color|"
                             r"(?:\{[WUBRGC]\} or )?one mana of the chosen color|one mana of any color in your commander's color identity|(?:two|three|four|five) mana of any one color|"
                             r"(?:two|three) mana in any combination of (?:colors|\{\w\} and/or \{\w\}))"
                             r"(?: for each (.+)| if (.+))?(?:\. ~ deals ([12]) damage to you)?", text)
        if not match:
            if re.match(r"Add ", text):
                raise Unread(text)
            return False
        if limited or match[3] or set(cost) - {"tap", "cost", "sacrifice", "pay-with", "exert"}:
            raise Unread(text)
        after = after or {"1": "pain", "2": "pain-2"}.get(match[4])
        parts = cost.get("cost", "").split()
        if life := next((s for s in parts if s.startswith("life-")), None):
            # Paying life is losing it, so it is done along with adding the mana.
            if life != "life-1" or after:
                raise Unread(text)
            after = "pays-1-life"
            cost = {**cost, "cost": " ".join(s for s in parts if s != life)}
        if "X" in parts:
            raise Unread(text)
        if only and (match[2] or "commander" in match[1] or after):
            raise Unread(text)
        slots = "".join(f" ({k} {v})" for k, v in cost.items() if v) + (f" (ability {after})" if after else "") + (f" (rider {rider})" if rider else "")
        name = self.name()
        if "commander" in match[1]:
            if "Land" in self.types:
                self.fact("could-produce", "(identity TRUE)")
            self.offer(name, f"(action mana){slots} (adds ?first ?rest)", [*lhs, "(player (id ?c) (identity ?first $?rest))"])
            return True
        words = match[1].split()
        adds = ["W", "U", "B", "R", "G"] if "any color" in match[1] else [c * number(words[0]) for c in "WUBRG"] if "any one" in match[1] else [
            "".join(mix) for mix in itertools.combinations_with_replacement(re.findall(r"\{(\w)\}", match[1]) or "WUBRG", number(words[0]))
        ] if "combination" in match[1] else [
            "".join(re.findall(r"\{(\w)\}", part)) for part in re.split(r", or |, | or ", match[1])]
        if match[2]:
            if len(adds) > 1 or len(adds[0]) > 1:
                raise Unread(text)
            times = how_many(Ability(self.key, name, [], []), match[2])
            many = times.expr
            self.offer(name, f"(action mana){slots} (adds (mana-times {adds[0]} {many}))", [*lhs, *times.lhs, f"(test (> {many} 0))"])
        elif "chosen" in match[1] or only:
            if "chosen" in match[1]:
                adds = [*re.findall(r"\{(\w)\}", match[1]), "?chosen-color"]
            self.offer(name, f"(action mana){slots} (adds {' '.join(adds)}){only}", lhs)
        elif not lhs and not self.given and not rider and set(cost) <= {"tap", "cost"} and "tap" in cost:
            self.fact("taps-for", f"(mana {' '.join(adds)})" + (f" (cost {cost['cost']})" if cost.get("cost") else "")
                      + (f" (ability {after})" if after else ""))
        else:
            self.offer(name, f"(action mana){slots} (adds {' '.join(adds)})", lhs)
        return True

    # --- Modes ---

    def chapter(self, numbers, text):
        """ "I, II — Draw a card." One ability of a Saga, which each of these chapters triggers."""
        if "Saga" not in self.subtypes:
            raise Unread(text)
        name = self.name()
        try:
            self.ability_body(name, text)
        except Unread as error:
            raise Unread(self._clause(error, text)) from error
        for number in numbers:
            self.fact("chapter", f"(number {number}) (does {name})")

    def modal(self, line):
        if self.is_spell and re.match(r"(Spree|Tiered) [+•] ", line):
            return self.priced_modes(line)
        if match := re.match(r"Choose one\. If ~ was (kicked|cast using teamwork), choose both instead\. • ", line):
            self.both_modes("kicker" if match[1] == "kicked" else "teamwork", line[match.end():])
            line = "Choose one — • " + line[match.end():]
        elif match := re.match(r"Choose one\. If ~ was kicked, choose any number instead\. • ", line):
            self.more_modes("kicker", 0, line[match.end():].count("• ") + 1)
            line = "Choose one — • " + line[match.end():]
        elif match := re.match(r"Choose one\. If ([^.]+?) as you cast ~, you may choose (both|two) instead\. • ", line):
            if (line.count("• ") == 2) != (match[2] == "both"):
                raise Unread(line)
            # It is true or not as the player is offered the spell, which is just before they cast it.
            self.write([f"?action <- (action (action cast) (card {self.key}) (player ?c) (most nil))", *condition(None, match[1])],
                       ["(modify ?action (most 2))"])
            line = "Choose one — • " + line[match.end():]
        match = re.match(r"(Choose .+?) — • ", line)
        if not self.is_spell or not match:
            return False
        ability = self.spell_ability()
        self.spell_text.append("a choice of modes")
        self.modes(ability, match[1], line[match.end():], f"(card {self.key})")
        return True

    def both_modes(self, option, text):
        """With this cast-option, which an earlier line gave it, both modes are chosen and not one."""
        if text.count("• ") != 1:
            raise Unread("choose both instead")
        self.more_modes(option, 2, 2)

    def more_modes(self, option, least, most):
        n = next((n for n, fact in enumerate(self.facts) if fact.startswith("(cast-option") and f"(name {option})" in fact), None)
        if n is None:
            raise Unread("Choose one")
        self.facts[n] = self.facts[n][:-1] + f" (least {least}) (most {most}))"

    def priced_modes(self, line):
        """Spree, and tiered: each mode has a cost of its own."""
        spree = line.startswith("Spree")
        parts = [re.fullmatch(rf"(?:[A-Z][^—]*? — )?({MANA}) — (.+)", self.unlabelled(p.strip())) for p in line.split("+ " if spree else "• ")[1:]]
        if not all(parts):
            raise Unread(line)
        ability = self.spell_ability()
        self.spell_text.append("a choice of modes")
        self.modes(ability, "choose one or more" if spree else "choose one", "• ".join(p[2] for p in parts), f"(card {self.key})",
                   [symbols(p[1]) for p in parts])
        return True

    def modes(self, ability, how, text, about, costs=None):
        # The name of a mode, as in "Hire a Mercenary — ", means nothing in the rules (rule 207.2d).
        texts = [re.sub(r"^[A-Z][^—{:.]* — ", "", self.unlabelled(t.strip())).rstrip(".") for t in text.split("• ")]
        limits = {"choose one": (1, 1), "choose two": (2, 2), "choose three": (3, 3), "choose one or both": (1, 2),
                  "choose one or more": (1, len(texts)), "choose any number": (0, len(texts)), "choose up to one": (0, 1),
                  "choose up to two": (0, 2), "choose up to three": (0, 3)}
        if how.lower() not in limits:
            raise Unread(how)
        extra = f" (extra-cost {self.escalate})" if self.escalate and ability.spell else ""
        self.facts.append("(modes {} (min {}) (max {}){})".format(about, *limits[how.lower()], extra))
        for n, mode in enumerate(texts, 1):
            shown = mode.replace("~", "It").replace('"', "")
            self.facts.append(f'(mode {about} (number {n}) (text "{shown}")' + (f" (cost {costs[n - 1]})" if costs else "") + ")")
            name = f"{ability.name}-mode-{n}"
            ability._rank -= 1
            self.out.append(rule(name, [f"(resolving {ability.step} (modes $? {n} $?))"],
                                 [f"(assert (todo (action then) (ability {name})))"], ability._rank))
            ability.mode, ability.it, ability.they, ability.removed = f" (mode {n})", None, None, {}
            ability.branch(name, lambda: read_effects(ability, mode))
        ability.mode = ""

    # --- Triggered abilities ---

    def more_mana(self, line):
        """A triggered mana ability, such as "Whenever enchanted land is tapped for mana, its controller adds an additional {G}"
        (rule 605.1b). It doesn't use the stack, so a payment can count on it."""
        match = re.fullmatch(r"Whenever (?:(you|a player|an opponent) taps? an? (.+?)|enchanted (land|creature|permanent|artifact|[A-Z]\w+) is tapped) for mana, (.+)", line)
        if not match or not re.search(r"\badds?\b", match[4]):
            return False
        whose = {"you": "", "a player": "that player "}.get(match[1]) if match[1] else "its controller "
        adds = re.fullmatch(rf"{whose}adds? (?:an additional )?((?:\{{[WUBRGC]\}})+|one mana of (?:any color|the chosen color|any type that \w+ produced))\.?", match[4])
        if whose is None or not adds:
            raise Unread(match[4].rstrip("."))
        made = {"any color": "(adds W U B R G)", "the chosen color": "(adds ?chosen-color)"}.get(
            adds[1].removeprefix("one mana of "), "(same TRUE)") if adds[1].startswith("one") else f"(adds {re.sub(r'[{}]', '', adds[1])})"
        if match[1]:
            land = read_things(match[2] + " you control" * (match[1] == "you"))
            if land.kind != "permanent":
                raise Unread(line)
            seen = [self.me(), *land.pattern("e")]
        else:
            seen = [self.me(" (attached-to ?e)")]
        self.write(["(choosing (player ?who))", *seen, *self.only, "(permanent (id ?e) (controller ?who))"],
                   [f"(assert (mana-bonus (object ?e) (source ?self) {made}))"])
        return True

    def exert(self, line):
        """An optional cost to attack, and an ability that triggers when it is paid (rules 701.39 and 508.1g)."""
        match = re.fullmatch(r"(?:You may exert ~|(If ~ hasn't been exerted this turn, )you may exert (?:it|him|her|them)) as (?:it|he|she|they) attacks?\."
                             r" When you do, (.+)", line)
        if not match:
            return False
        name, fresh = self.name(), ["(not (note (name this-turn) (data exerted ?self)))"] if match[1] else []
        self.ability_body(name, match[2], event={"it": ("?self", ABOUT)}, itself=True)
        self.write(["(action (action attack) (object ?self))", self.me(), *self.only, *fresh], ["(assert (may-exert (object ?self)))"])
        self.out.append(rule(f"{name}-trigger", ["(happened (id ?event) (action exert) (object ?self))", self.me(left="")], [
            f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (event ?event) (about ?self)))"]))
        return True

    def trigger(self, line):
        match = re.match(r"(When|Whenever|At) ", line)
        if not match or self.is_spell and re.search(r" this turn, ", line):  # that one is an effect
            return False
        once = False
        if line.endswith(" This ability triggers only once each turn."):
            line, once = line[:-len(" This ability triggers only once each turn.")], True
        for comma in re.finditer(", ", line):
            event_text = line[match.end():comma.start()]
            self.buried = "~ from your graveyard" in line[comma.end():] and "~" not in event_text
            try:
                found = self.events(event_text)
            except Unread:
                continue
            finally:
                buried, self.buried = self.buried, False
            text, needs = line[comma.end():], list(self.only)
            if re.match(r"(?:\w+, )*(?:and/or|and|or) ", text):  # the comma was inside a list
                continue
            name = self.name()
            if condition_text := re.match(r"if (.+?), ", text):
                about = re.sub(r"^it's (?=(?:not )?your |the first |day|night|neither )", "", condition_text[1])
                if about == "you haven't added mana with this ability this turn":  # both of these are checked again too
                    needs.append(mana_not_added(name))
                elif re.fullmatch(SAME_NAME, condition_text[1]) and "it" in found[0].event:
                    for one in found:
                        one.lhs.append(f"(test (not (shares-its-name {one.event['it'][0]} ?c)))")
                elif not re.search(r"\b(?:it|its|that|they)\b", about) or condition_text[1] in SETTLED:
                    # It is checked as it triggers and again as it resolves (rule 603.4).
                    needs += condition(None, condition_text[1])
                    if condition_text[1] in SETTLED:
                        text = text[condition_text.end():]  # which can't change
                    elif condition_text[1].startswith("~ ") and "it" not in found[0].event:  # what "it" then means
                        text = re.sub(r"^(if .+?, )it ", r"\1~ ", text)
            if had := re.match(rf"if it had (no|an?) ({COUNTER}) counters? on it, ", text):  # which can't change any more
                if "it" not in found[0].event:
                    raise Unread(line)
                for one in found:
                    one.lhs.append(f"(permanent (id {one.event['it'][0]}) (counters $?had&:({'=' if had[1] == 'no' else '>'} (counter-count {had[2]} ?had) 0)))")
                text = text[had.end():]
            if condition_text and all(self.past_condition(one, condition_text[1]) for one in found):
                text = text[condition_text.end():] if text.startswith(condition_text[0]) else text
            if self.is_spell and not buried and "cycling" not in " ".join(found[0].lhs):
                raise Unread(line)
            x = None
            if self.costs_x and all(re.search(r"(?:enter-battlefield|turn-face-up)\) \(object \?self\)", one.lhs[0]) for one in found):
                x = Amount("?paid-x", ["(permanent (id ?self) (x ?paid-x&~nil))"])
            # An ability with two events can remember only what both have.
            event = {k: v for k, v in found[0].event.items() if all(k in one.event for one in found)}
            ability = self.ability_body(name, text, x=x, event=event)
            for n, one in enumerate(found, 1):
                lhs, rhs = [*one.lhs, *needs], []
                if once:
                    lhs.append(f"(not (note (name used-this-turn) (source ?self) (data {name})))")
                    rhs.append(f"(assert (note (name used-this-turn) (source ?self) (data {name}) (duration turn)))")
                about = f" (about {one.event[ability.about][0]})" if ability.about else ""
                about += f" (much {one.event['amount'][0]})" if ability.much else ""
                self.out.append(rule(f"{name}-trigger" + (f"-{n}" if n > 1 else ""), lhs, [
                    *rhs, f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (event ?event){about}{' (single TRUE)' * once}))"]))
            return True
        raise Unread(line.split(", ")[0])

    def past_condition(self, trigger, text):
        """A condition about how something was done, which can't change later. It is added to what the trigger waits for."""
        if text == "it isn't a mana ability":  # those aren't reported as activated
            return any("(action activate)" in pattern for pattern in trigger.lhs)
        if "it" not in trigger.event:
            return False
        it = trigger.event["it"][0]
        if re.fullmatch(r"no mana was spent to cast (?:it|that spell)", text):
            trigger.lhs.append(f"(stack-item (id {it}) (spent 0))")
        elif re.fullmatch(r"the amount of mana spent to cast (?:it|that spell) was less than its mana value", text):
            trigger.lhs.append(f"(stack-item (id {it}) (card ~nil) (spent ?was-spent) (mana-value ?its-value))")
            trigger.lhs.append("(test (< ?was-spent ?its-value))")
        elif text == "it shares a card type with the exiled card":
            trigger.lhs.append(f"(test (shares-type-with-exiled {it} ?self))")
        else:
            return False
        return True

    def events(self, text):
        """The event a trigger waits for, or two: "~ enters or dies", "~ enters and whenever you cast a spell"."""
        if match := re.fullmatch(r"~ or ((?:enchanted|equipped) creature) (.+)", text):
            return [self.event(f"~ {match[2]}"), self.event(f"{match[1]} {match[2]}")]
        try:
            return [self.event(text)]
        except Unread:
            pass
        for joint in re.finditer(r" (?:and (?:when|whenever|at)|or(?: when| whenever)?) ", text):
            first, second = text[:joint.start()], text[joint.end():]
            who = re.match(r"(.+?) (?:enters?|attacks?|dies|deals?|becomes|blocks|leaves|is|plays?|casts?)\b", first)
            for right in (second, f"{who[1]} {second}" if who else second):
                try:
                    return [self.event(first), self.event(re.sub(r"^it ", "~ ", right) if first.startswith("~") else right)]
                except Unread:
                    pass
        raise Unread(text)

    def event(self, text):
        """What a trigger waits for, or Unread."""
        for pattern, fn in EVENTS:
            if match := pattern.fullmatch(text):
                try:
                    return fn(self, match)
                except Unread:
                    pass
        raise Unread(text)

    # --- Entering the battlefield ---

    def entering(self, line):
        line = re.sub(r"^~ enters tapped\. As it enters, choose", "~ enters tapped and choose", line.rstrip("."))
        if match := re.fullmatch(r"(?:As ~ enters,|~ enters tapped and) choose (?:a (creature type|color)(?: other than (\w+))?)", line):
            if "tapped" in line:
                self.fact("enters-tapped", "")
            what = "type" if match[1] == "creature type" else "color"
            if match[2] and match[2] not in COLORS:
                raise Unread(line)
            self.fact("enters-choosing", f"(what {what})" + (f" (without {COLORS[match[2]]})" if match[2] else ""))
            return True
        if match := re.fullmatch(r"As ~ enters, choose (?:(odd or even)|a number between (\d+) and (\d+))", line):
            values = ["odd", "even"] if match[1] else range(int(match[2]), int(match[3]) + 1)
            self.fact("enters-choosing", f"(what value) (options {' '.join(map(str, values))})")
            return True
        if match := re.fullmatch(r"As ~ enters, choose ([A-Z]\w+) or ([A-Z]\w+)\. • \1 — (.+?) • \2 — (.+)", line):
            one, other, *texts = match.groups()  # rule 614.12b
            self.fact("enters-choosing", f"(what value) (options {one} {other})")
            for choice, text in zip((one, other), texts):
                self.only_while(f"(permanent (id ?self) (chosen-value {choice}))", text)
            return True
        if (match := re.fullmatch(rf"(?:Each )?([^~]+?) enters? with ({NUMBER}) additional ({COUNTER}) counters? on (?:it|them)", line)) \
                and not re.match(r"As |If |That ", line):
            return self.others_enter_with(read_things(match[1]), match[3], number(match[2]))
        if match := re.fullmatch(r"(?:You may have ~ enter as a copy of|As ~ enters, you may have it become a copy of) (?:any|an?) (.+?)"
                                 r"( until end of turn)?(?:, except (.+))?", line):
            if line.startswith("You") and match[2]:
                raise Unread(line)
            things = read_things(match[1])
            name = self.name()
            self.fact("enters-as-copy", f"(picks {name}){' (duration turn)' * bool(match[2])}{exceptions(match[3], entering=True)}")
            self.write([f"(picking (id ?id) (ability {name}) (controller ?c) (source ?self))", *things.pattern("p")],
                       ["(assert (may-pick (for ?id) (object ?p)))"])
            return True
        if match := re.fullmatch(r"(.+?) (your opponents control )?enters?(?: the battlefield)? tapped(?: and don't untap.*)?", line):
            if "untap" not in line and not re.match(r"~|As |If ", line):
                things = read_things(re.sub(r"^(?:Each|All) ", "", match[1]))
                slots = set(re.findall(r"\{([\w-]+)\}", " ".join(things.tests)))
                if things.kind != "permanent" or slots - {"types", "mana-value"}:
                    raise Unread(line)
                test = " ".join(things.tests).replace("{types}", "?types").replace("{mana-value}", "?value")
                if len(things.tests) > 1:
                    test = f"(and {test})"
                whose = " (controller ~?c)" if match[2] else ""
                self.write([self.me(), f"(entering (line ?line){whose} (types $?types) (mana-value ?value))", *([f"(test {test})"] if test else [])],
                           ["(propose-tapped ?line)"])
                return True
        arriving = f"(entering (line ?line) (object ?self) (card {self.key}) (controller ?c))"
        if line == "If it's neither day nor night, it becomes day as ~ enters":
            self.write([arriving, "(turn (time nil))"], ["(assert (todo (action become-day)))"])
            return True
        if line == "~ enters prepared":
            self.fact("enters-prepared", "")
            return True
        if line == "~ enters tapped":
            self.fact("enters-tapped", "")
        elif match := re.fullmatch(r"~ enters tapped unless (.+)", line):
            if re.fullmatch(r"you have two or more opponents", match[1]):
                pattern = ["(player (id ?a&~?c))", "(player (id ?b&~?c&~?a))"]
            else:
                pattern = condition(None, self.any_land(match[1]), lasting=True)
            self.write([arriving, f"(not (and {' '.join(pattern)}))" if len(pattern) > 1 else f"(not {pattern[0]})"], ["(propose-tapped ?line)"])
        elif match := re.fullmatch(r"As ~ enters, you may pay (\d+) life\. If you don't, (?:it|~) enters tapped", line):
            self.fact("enters-tapped-unless", f"(life {match[1]})")
        elif match := re.fullmatch(r"As ~ enters, you may reveal an? (\w+) or (\w+) card from your hand\. If you don't, (?:it|~) enters tapped", line):
            if not {match[1], match[2]} <= SUBTYPES.keys():
                raise Unread(line)
            self.fact("enters-tapped-unless", f"(reveal {match[1]} {match[2]})")
        elif (match := re.fullmatch(r"If ([^,]+), (~ enters with .+)", line)) and "~" not in match[1]:
            before, self.only = self.only, condition(None, match[1])
            try:
                return self.entering(match[2])
            finally:
                self.only = before
        elif match := re.fullmatch(rf"~ enters with ({NUMBER}|X) (?:additional )?({COUNTER}) counters? on it(?: for each (.+))?", line):
            x = "?x" if match[1] == "X" and self.costs_x else str(number(match[1]))
            if match[3]:
                x = f"(* {x} {how_many(Ability(self.key, 'x', [], []), match[3]).expr})"
            slot = " (x ?x&~nil)" if "?x" in x else ""
            self.write([arriving[:-1] + slot + ")", *self.only], [
                f"(if (> {x} 0) then (assert (proposal (line ?line) (rule enters-with-counters) (counters {match[2]} {x}))))"])
        else:
            return False
        return True

    def others_enter_with(self, things, counter, many):
        """What is about to enter isn't a permanent yet, so an entering fact says what it will be (rule 614.12)."""
        names = {"id": "?object", "controller": "?p", "types": "?types", "subtypes": "?subtypes", "token": "?token", "mana-value": "?value"}
        slots = set(re.findall(r"\{([\w-]+)\}", tests := " ".join(things.tests)))
        if things.kind != "permanent" or slots - names.keys() or "id" not in slots and "Creature" in self.types:  # it would count itself
            raise Unread("enters with")
        for slot in slots:
            tests = tests.replace(f"{{{slot}}}", names[slot])
        found = "".join(f" ({'object' if slot == 'id' else slot} {'$' * slot.endswith('types')}{names[slot]})" for slot in sorted(slots))
        self.write([self.me(), *self.only, f"(entering (line ?line){found})", f"(test (and TRUE {tests}))"],
                   [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (counters {counter} {many})))"])
        return True

    @staticmethod
    def any_land(text):
        """ "you control a Plains or an Island" -> "you control a Plains or Island"."""
        return re.sub(r"\b(or) an? ", r"\1 ", text)

    # --- Static abilities ---

    def lasting(self, logical, affects, operations, extra=""):
        printed = f"(id ?self) (card {self.key})" in logical[0]  # and not in quotation marks, or behind a door
        logical = [logical[0].replace(f"(id ?self) (card {self.key})", f"(id ?self) (prints {self.key})"), *logical[1:]]
        self.write([f"(logical {(chr(10) + '            ').join(logical)})"],
                   [f"(assert (effect (source ?self) (timestamp ?t) (duration source){' (printed TRUE)' if printed else ''} (affects {affects}){extra}",
                    f"                (operations {operations})))"])

    def static(self, line):
        if self.is_spell:
            return False
        if match := re.fullmatch(r"(During your turn, )?[Ee]ach (.+ cards? in your graveyard) has (mayhem|flashback)\. "
                                 r"The \3 cost is equal to (?:its|that card's) mana cost\.", line):
            things = read_things(match[2])
            self.write(["(choosing (player ?c))", self.me(), *(["(turn (active ?c))"] if match[1] else []),
                        *things.pattern("q", ["(discarded TRUE)"] if match[3] == "mayhem" else [])],
                       [f"(assert (permit (player ?c) (object ?q) (duration choice) (paid {match[3]})))"])
            return True
        if match := re.fullmatch(r"(Creatures you control are every creature type)\. The same is true for creature spells you control and "
                                 r"creature cards you own that aren't on the battlefield\.", line):
            self.write([f"(logical {self.me()})"], ["(assert (note (name every-creature-type) (source ?self) (player ?c)))"])
            line = match[1]
        lines = re.split(r"\. (?=[A-Z~])", line.rstrip("."))
        for one in lines:
            self.static_sentence(one)
        return True

    def static_sentence(self, line):
        needs = list(self.only)
        if match := re.fullmatch(r"As long as ~ is paired with another creature, (?:both|each of those) (creatures .+)", line):
            _, operations, each = self.gives(match[1])
            if each:
                raise Unread(line)
            paired = "(note (name paired) (data ?one ?other&:(or (eq ?one ?self) (eq ?other ?self))))"
            return self.lasting([self.me(" (timestamp ?t)"), *needs, paired], "?one ?other", operations)
        if match := re.fullmatch(r"As long as (.+?), (.+)", line):
            needs, line = needs + condition(None, match[1], lasting=True), match[2]
        elif match := re.fullmatch(r"(.+) as long as (.+)", line):
            needs, line = needs + condition(None, match[2], lasting=True), match[1]
        elif match := re.fullmatch(r"(~ can't (?:attack|block|attack or block)) unless (you .+)", line):
            needs, line = [*needs, f"(not (and {' '.join(condition(None, match[2], lasting=True))}))"], match[1]
        elif match := re.fullmatch(r"During your turn, (.+)", line) or re.fullmatch(r"(~ (?:has|gets) .+) during your turn", line):
            needs, line = [*needs, "(turn (active ?c))"], match[1]
        if match := re.fullmatch(rf"~ can't have more than ({NUMBER}) ({COUNTER}) counters? on it", line):
            if needs:
                raise Unread(line)
            return self.fact("counter-limit", f"(kind {match[2]}) (most {number(match[1])})")
        if self.triggers_again(line, needs):
            return
        if match := re.fullmatch(r"The legend rule doesn't apply to (.+)", line):
            line = f"{match[1]} ignore the legend rule"
        if self.combat_limit(line, needs) or self.untargetable(line, needs) or self.combat_cost(line, needs) or self.changes_what_happens(line, needs) or self.changes_costs(line, needs) or self.helps_pay(line, needs) or self.helps_spells(line, needs) or self.permits(line, needs) or self.kinds(line, needs):
            return
        if match := re.fullmatch(r"~'s (power|toughness|power and toughness) (?:is|are each) equal to (.+)", line):
            if needs:
                raise Unread(line)
            return self.set_size(match[1].split(" and "), match[2])
        if match := re.fullmatch(r"(~) gets \+(X|\d+)/\+(X|\d+)(?: and has (.+?))?, where X is (.+)", line):
            _, power, toughness, words, x = match.groups()
            slots = [stat for stat, many in (("power", power), ("toughness", toughness)) if many == "X"]
            if {power, toughness} - {"X", "0"} or needs:
                raise Unread(line)
            if words:
                self.static_sentence(f"~ has {words}")
            return self.grow(slots, x, "layer 7c", "")
        if match := re.fullmatch(r"Untap (~|all (.+)) during each other player's untap step", line):
            whose = [self.me(" (tapped TRUE)")] if match[1] == "~" else [self.me(), *read_things(match[2]).pattern("each", ["(tapped TRUE)"])]
            if needs:
                raise Unread(line)
            return self.write(["(happened (action begin-step) (step untap) (player ?other))", *whose, "(test (neq ?other ?c))"],
                              [f"(assert (todo (action untap) (object {'?self' if match[1] == '~' else '?each'})))"])
        if re.fullmatch(r"~ doesn't untap during your untap step", line) and not needs:
            return self.fact("stays-tapped-itself", "")
        if match := re.fullmatch(r"You have no maximum hand size", line):
            return self.allow("hand-size", 1, needs)
        if match := re.fullmatch(r"You may play (an|two) additional lands? on each of your turns", line):
            return self.allow("lands", number(match[1]), needs)
        if re.fullmatch(r"~ can't attack a player it has already attacked this turn", line):
            return self.write(["?action <- (action (action attack) (object ?self) (defender ?player) (attacked nil))", self.me(), *needs,
                               "(note (name attacked) (data ?self ? ?player ?))"], ["(retract ?action)"])
        if re.fullmatch(r"~ attacks each combat if able", line):
            return self.lasting([self.me(" (timestamp ?t)"), *needs], "?self", "layer 6 add-keywords attacks-if-able")
        if match := re.fullmatch(r"Prevent all (combat |noncombat )?damage that would be dealt to (~|you)", line):
            kind = {None: "", "combat ": " (combat TRUE)", "noncombat ": " (combat ~TRUE)"}[match[1]]
            return self.write([self.me(), *needs, f"?line <- (todo (action damage) ({'object ?self' if match[2] == '~' else 'player ?c'}){kind})"], ["(retract ?line)"])
        if re.fullmatch(r"Skip your draw step", line):
            return self.allow("skip-draw", 1, needs)
        if match := re.fullmatch(r"(Enchanted|Equipped) (?:creature|permanent|artifact|land) (.+)", line):
            return self.on_host(match[2], needs)
        if match := re.fullmatch(r"(.+?) get \+(X|0)/\+(X|0), where X is (.+)", line):  # a number that CLIPS can keep watching
            value = quantity(Ability(self.key, "x", [], []), match[4])
            if "find-all-facts" in value.expr or "colors-of" in value.expr or any("?self" in p for p in value.lhs):
                raise Unread(line)
            needs, line = needs + value.lhs, f"{match[1]} get +{int(match[2] == 'X')}/+{int(match[3] == 'X')}"
            subject, operations, each = self.gives(line)
            operations = re.sub(r"(power|toughness) 1\b", lambda m: f"{m[1]} {value.expr}", operations)
        else:
            subject, operations, each = self.gives(line)
        if subject in ("~", "it"):
            logical, affects = [self.me(" (timestamp ?t)"), *needs], "?self"
        else:
            things = read_things(re.sub(r"^(?:Each|All) ", "", subject, flags=re.I))
            if things.kind != "permanent" or not re.match(r"(?:Each|All) ", subject) and not self.plural(subject):
                raise Unread(line)
            watchable(things)
            things.affects = None if each == ATTACKS else things.affects  # which counts for one permanent at a time
            logical = [self.me(" (timestamp ?t)"), *needs]
            if things.affects is not None:
                affects = " ".join(f"{k} {v}" for k, v in things.affects.items())
                if not affects:
                    raise Unread(line)
            else:
                # What an effect changes must not decide what it applies to, or it would switch itself on and off.
                tested = " ".join(things.tests)
                if any(slot in tested and layer in operations for slot, layer in (
                        ("{power}", "layer 7"), ("{toughness}", "layer 7"), ("{keywords}", "layer 6"))):
                    raise Unread(line)
                logical += things.pattern("q")
                affects = "?q"
        extra = ""
        if each and re.fullmatch(r"experience counters? you have", each):
            logical.append("(player (id ?c) (experience ?experience))")
            operations = re.sub(r"(power|toughness) (-?\d+)", r"\1 (* \2 ?experience)", operations)
        elif each == ATTACKS:
            logical.append(f"(note (name attacked) (data {affects} ?each $?))")
            extra = " (each ?each)"
        elif each:
            things = watchable(read_things(each))
            if any(f"{{{slot}}}" in " ".join(things.tests) for slot in ("power", "toughness")):
                raise Unread(line)
            logical += things.pattern("each")
            extra = " (each ?each)"
        self.lasting(logical, affects, operations, extra)

    def grow(self, slots, text, layer, prefix):
        """Power or toughness that depends on a number, as one effect for each thing counted or with the number in it."""
        if match := re.fullmatch(r"the number of (.+)", text):
            try:
                things = read_things(match[1])
                if any(f"{{{slot}}}" in " ".join(things.tests) for slot in ("power", "toughness")):
                    raise Unread(text)
                return self.lasting([self.me(" (timestamp ?t)"), *things.pattern("each")], "?self",
                                    layer + "".join(f" {prefix}{slot} 1" for slot in slots), " (each ?each)")
            except Unread:
                pass
        value = quantity(Ability(self.key, "x", [], []), text)
        if "find-all-facts" in value.expr or "colors-of" in value.expr or any("?self" in p for p in value.lhs):
            raise Unread(text)  # CLIPS can't keep watching this
        self.lasting([self.me(" (timestamp ?t)"), *value.lhs], "?self", layer + "".join(f" {prefix}{slot} {value.expr}" for slot in slots))

    def set_size(self, slots, text):
        self.grow(slots, text, "layer 7a", "add-")
        self.sized.update(slots)

    PRICE = rf"({MANA}|\d+ life)"
    TAXED_ATTACK = (r"attack you( or planeswalkers you control)? unless their controller pays " + PRICE + r" for each "
                    r"(?:creature they control that's attacking you(?: or a planeswalker you control)?|of those creatures)(?:, where X is (.+))?")
    TAXED_BLOCK = (r"block( creatures you control)? unless their controller pays " + PRICE + r" for each "
                   r"(?:blocking creature they control|of those creatures)(?:, where X is (.+))?")

    def combat_cost(self, line, needs):
        """What must be paid to attack or block: "Creatures can't attack you unless their controller pays {2} for each of them"."""
        def tax(option, cost, *patterns):
            self.write([f"(action (id ?option) {option})", self.me(), *needs, *counted, *patterns],
                       [f"(assert (combat-cost (option ?option) (source ?self) (cost {cost})))"])

        def price(text, x=None, each=None):
            """The cost, and the patterns that find what it counts."""
            cost = f"life-{text.split()[0]}" if text.endswith(" life") else symbols(text)
            if ("X" in cost.split()) != bool(x) or each and not cost.isdigit():
                raise Unread(line)
            if not x and not each:
                return cost, []
            many = quantity(Ability(self.key, "x", [], []), x) if x else how_many(Ability(self.key, "x", [], []), each)
            return " ".join(f"(* {s} {many.expr})" if each else many.expr if s == "X" else s for s in cost.split()), many.lhs

        if match := re.fullmatch(rf"(.+?) can't (?:{self.TAXED_ATTACK}|{self.TAXED_BLOCK})", line):
            who, walkers, attack, attack_x, yours, block, block_x = match.groups()
            cost, counted = price(attack or block, attack_x or block_x)
            things = read_things(who[0].lower() + who[1:])
            if things.kind != "permanent" or not self.plural(who):
                raise Unread(line)
            which = [] if who == "Creatures" else things.pattern("p")
            if block:
                tax("(action block) (object ?p) (attacker ?attacker)", cost, *which,
                    *(["(permanent (id ?attacker) (controller ?c))"] if yours else []))
            else:
                tax("(action attack) (object ?p) (defender ?c) (attacked nil)", cost, *which)
                if walkers:
                    tax("(action attack) (object ?p) (defender ?c) (attacked ?attacked&~nil)", cost, *which,
                        "(permanent (id ?attacked) (types $? Planeswalker $?))")
            return True
        if match := re.fullmatch(rf"(~|(?:Enchanted|Equipped) creature) can't (attack|block|attack or block) unless (you|its controller) pays? {self.PRICE}"
                                 r"(?: for each (.+))?", line):
            who, what, _, paid, each = match.groups()
            cost, counted = price(paid, each=each)
            on = [] if who == "~" else ["(permanent (id ?self) (attached-to ?p&~nil))"]
            tax(f"(action {what.replace(' or ', '|')}) (object {'?p' if on else '?self'})", cost, *on)
            return True
        if match := re.fullmatch(rf"(~|(?:Enchanted|Equipped) creature) can't be blocked unless defending player pays {self.PRICE}"
                                 r" for each creature they control that's blocking it", line):
            cost, counted = price(match[2])
            on = [] if match[1] == "~" else ["(permanent (id ?self) (attached-to ?p&~nil))"]
            tax(f"(action block) (attacker {'?p' if on else '?self'})", cost, *on)
            return True
        if match := re.fullmatch(r"No more than (\w+) creatures? can (attack|block)( you)?( or planeswalkers you control)? each combat", line):
            many, action, you, walkers = match.groups()
            if action == "block" and you or walkers and not you:
                raise Unread(line)
            limit = f"(assert (group-limit (option ?option) (group (sym-cat {self.name()}- ?self)) (most {number(many)})))"
            if walkers:
                self.write(["(action (id ?option) (action attack) (defender ?c) (attacked ?attacked))", self.me(), *needs,
                            "(or (test (eq ?attacked nil)) (permanent (id ?attacked) (types $? Planeswalker $?)))"], [limit])
            else:
                self.write([f"(action (id ?option) (action {action}){' (defender ?c) (attacked nil)' if you else ''})", self.me(), *needs], [limit])
            return True
        return False

    def triggers_again(self, line, needs):
        """ "If a creature dying causes a triggered ability of a permanent you control to trigger, that ability triggers an
        additional time." These rules go last, once every trigger of this event is known (rule 603.2d)."""
        match = re.fullmatch(r"[Ii]f (?:(.+) causes )?a triggered ability of (.+?) (?:triggers|to trigger)(?: while (.+))?, "
                             r"(?:that ability|it) triggers an additional time", line)
        if not match or bool(match[1]) != (" to trigger, " in line):
            return False
        cause, whose, limit = match.groups()
        me, name = self.me(left=""), self.name()  # it may have just left too, and abilities look back then (rule 603.10a)
        if whose == "~":
            source = ["(test (eq ?source ?self))"]
        elif whose == "equipped creature":
            source = ["(permanent (id ?self) (attached-to ?source))"]
        elif match := re.fullmatch(r"(?:an?|(another)) (.+)", whose):
            things = read_things(("other " if match[1] else "") + match[2])
            if things.kind != "permanent":
                raise Unread(line)
            source = [p.replace(" (left FALSE)", "") for p in things.pattern("source")]
        else:
            raise Unread(line)
        causes = [[me]]
        if cause:
            causes = [one.lhs for one in self.events(happens(cause))]
        for n, happened in enumerate(causes, 1):
            self.out.append(rule(f"{name}-{n}", [
                *happened,
                f"?trigger <- (trigger-pending (source ?source){' (event ?event)' * bool(cause)} (single nil) (again $?again))",
                *needs, *(condition(None, limit) if limit else []),  # after it, as CLIPS counts things when it gets here
                *source, f"(test (not (member$ (sym-cat {name} - ?self) ?again)))"],
                [f"(modify ?trigger (again ?again (sym-cat {name} - ?self)))"], -9000))
        return True

    def changes_what_happens(self, line, needs):
        """Replacement effects that change or add to what would happen: counters, tokens, damage, life, cards drawn and deaths."""
        if match := re.fullmatch(r"(Players|Your opponents|You) can't gain life", line):
            who = {"Players": "?", "Your opponents": "?p&~?c", "You": "?c"}[match[1]]
            self.write([self.me(), *needs, f"?line <- (todo (action gain-life) (player {who}))"], ["(retract ?line)"])
            return True
        if match := re.fullmatch(r"If (a player|an opponent) would gain life, that player gains no life instead", line):
            return self.changes_what_happens(f"{'Players' if 'a p' in match[1] else 'Your opponents'} can't gain life", needs)
        if re.fullmatch(r"If you would draw a card, draw two cards instead", line):
            self.write([self.me(), *needs, "(todo (id ?line) (action draw) (player ?c) (count ?n&:(> ?n 0)))"],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes count (* 2 ?n))))"])
            return True
        if match := re.fullmatch(r"If (an?|another) (.+) would die, exile it instead", line):
            things = read_things(("other " if match[1] == "another" else "") + match[2])
            if not re.search(r"creature", match[2]):
                raise Unread(line)
            self.write([self.me(), *needs, "(todo (id ?line) (action move) (object ?p) (to graveyard))", *things.pattern("p")],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes to exile)))"])
            return True
        if match := re.fullmatch(r"If a card( or token)? would be put into (a|your|an opponent's) graveyard from anywhere, exile (?:it|that card) instead", line):
            whose = {"a": "", "your": " (owner ?c)", "an opponent's": " (owner ~?c)"}[match[2]]
            self.write([self.me(), *needs, f"(burying (line ?line){whose}{'' if match[1] else ' (token ~TRUE)'})", "(todo (id ?line) (to graveyard))"],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes to exile)))"])
            return True
        if match := re.fullmatch(r"If (?:one or more|an effect would put one or more) (\+1/\+1 )?counters (?:would be put )?on an? (.+?),? "
                                 r"(?:that many plus one|(twice that many)|it puts (twice that many) of those) (?:\+1/\+1 |of each of those kinds of )?"
                                 r"(?:counters )?(?:are put )?on (?:it|that creature|that permanent) instead", re.sub(r", (?=that|twice)", " ", line)):
            things = read_things(match[2])
            if needs or not match[1] or things.kind != "permanent":
                raise Unread(line)
            more = "?n" if match[3] or match[4] else "1"
            found = "(counters $? +1/+1 ?n&:(> ?n 0) $?)"
            proposal = [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (counters +1/+1 {more})))"]
            self.write([self.me(), f"(todo (id ?line) (action add-counters) (object ?p) {found})", *things.pattern("p")], proposal)
            tests = " ".join(things.tests).replace("{types}", "?types").replace("(eq {controller} ?c)", "")
            if "{" in tests or "(eq {controller} ?c)" not in things.tests:
                raise Unread(line)
            self.write([self.me(), f"(todo (id ?line) (action move) (to battlefield) {found})",
                        "(entering (line ?line) (controller ?c) (types $?types))", *([f"(test {tests.strip()})"] if tests.strip() else [])], proposal)
            return True
        if re.fullmatch(r"If (?:an effect would create one or more tokens|one or more tokens would be created) under your control, "
                        r"(?:it creates )?twice that many of those tokens(?: are created)? instead|"
                        r"If you would create one or more tokens, instead create twice that many(?: of those tokens)?", line) and not needs:
            self.write([self.me(), "(todo (id ?line) (action create-token) (player ?c) (count ?n))"],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes count (* 2 (if (integerp ?n) then ?n else 1)))))"])
            return True
        if match := re.fullmatch(r"If an? (\w+ )?source( you control)? would deal (noncombat )?damage to (an opponent|a permanent or player)"
                                 r"( or a permanent an opponent controls)?, it deals (double|triple|that much) (?:that )?damage"
                                 r"(?: plus (\d+))?(?: to that permanent or player)? instead", line):
            color, yours, calm, to, also, times, plus = match.groups()
            if needs or (times == "that much") != bool(plus) or color and color.strip() not in COLORS:
                raise Unread(line)
            amount = f"(+ ?n {plus})" if plus else f"(* {2 if times == 'double' else 3} ?n)"
            tests = ["(eq (controller-of ?source) ?c)"] if yours else []
            if to == "an opponent":
                tests.append("(and (eq ?o nil) (neq ?hit ?c))" if not also else "(if (eq ?o nil) then (neq ?hit ?c) else (neq (controller-of ?o) ?c))")
            if color:
                tests.append(f"(any-factp ((?f permanent stack-item)) (and (eq ?f:id ?source) (member$ {COLORS[color.strip()]} ?f:colors)))")
            self.write([self.me(), "(todo (id ?line) (action damage) (source ?source) (object ?o) (player ?hit) (amount ?n&:(> ?n 0))"
                        + (" (combat ~TRUE)" if calm else "") + ")", *([f"(test (and {' '.join(tests)}))"] if len(tests) > 1 else [f"(test {tests[0]})"] if tests else [])],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes amount {amount})))"])
            return True
        if match := re.fullmatch(r"If you would gain life, you gain (twice that much life|that much life plus (\d+)) instead", line):
            if needs:
                raise Unread(line)
            self.write([self.me(), "(todo (id ?line) (action gain-life) (player ?c) (amount ?n&:(> ?n 0)))"],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) "
                        f"(changes amount {f'(+ ?n {match[2]})' if match[2] else '(* 2 ?n)'})))"])
            return True
        return False

    def helps_pay(self, line, needs):
        """ "Noncreature spells you cast from exile have convoke." """
        match = re.fullmatch(r"(.+? )?[Ss]pells you cast( from your graveyard| from exile)? have (convoke|improvise|delve)", line)
        if not match:
            return False
        pattern = self.spell_offered(f"{match[1] or ''}spell", "?c", match[2])
        pattern[0] = f"?action <- {pattern[0][:-1]} (gains $?gains&:(not (member$ {match[3]} ?gains))))"
        self.write([self.me(), *needs, *pattern], [f"(modify ?action (gains ?gains {match[3]}))"])
        return True

    def helps_spells(self, line, needs):
        """What protects spells you control, or creatures as they enter."""
        if match := re.fullmatch(r"(.+ )?[Ss]pells( you control)? can't be countered", line):
            pattern = read_things(f"{match[1] or ''}spell{match[2] or ''}").pattern("e")
            self.write([self.me(), *needs, "?line <- (todo (action counter) (object ?e))", *pattern], ["(retract ?line)"])
        elif re.fullmatch(r"Nontoken creatures you control have riot", line):
            self.write([self.me(), *needs, "(entering (line ?line) (types $? Creature $?) (controller ?c) (token FALSE))"], ["(propose-riot ?line ?self)"])
        else:
            return False
        return True

    def spell_offered(self, text, player, zone):
        """Patterns for a spell of this kind as the player is offered it, with ?e and ?card for what it is."""
        things = read_things(text)
        things.tests = [test for test in things.tests if test != "(neq {card} nil)"]
        if things.kind != "stack-item" or set(re.findall(r"\{([\w-]+)\}", " ".join(things.tests))) - {
                "types", "subtypes", "supertypes", "colors", "mana-value", "face-down"}:
            raise Unread(text)
        things.tests = [re.sub(r"\(eq \{face-down\} (TRUE|FALSE)\)", lambda m: f"({'neq' if m[1] == 'TRUE' else 'eq'} {{face-down}} nil)", test)
                        for test in things.tests]  # an action says why
        pattern = things.pattern("e")
        zone = f" (from {zone.split()[-1]})" if zone else ""
        pattern[0] = pattern[0].replace("(stack-item (id ?e)", f"(action (action cast) (object ?e){zone} (card ?card) (player {player})")
        return pattern

    def changes_costs(self, line, needs):
        """ "Artifact spells you cast cost {1} less to cast." """
        line = re.sub(r"^(\w+) spells and (\w+) spells ", r"\1 or \2 spells ", line)  # less only once for one that is both
        match = re.fullmatch(r"(?:(Each )?(.+? )?[Ss]pells?)( of the chosen type)?(?: (you|your opponents) casts?)?( from your graveyard| from exile)?( .+)? costs? \{(\d+)\} (less|more) to cast", line)
        if not match:
            return False
        _, kind, chosen, who, zone, after, many, how = match.groups()
        player = {"you": "?c", "your opponents": "?p&~?c", None: "?p"}[who]
        pattern = self.spell_offered(f"{(kind or '')}spell{chosen or ''}{after or ''}", player, zone)
        way = ""
        if "types" in " ".join(pattern):
            pattern[0], way = pattern[0].replace("(card ?card)", "(card ?card) (paid ?paid)"), " (bestow (eq ?paid bestow))"
        self.write([self.me(), *needs, *pattern], [
            f"(assert (cost-change (player {player.split('&')[0]}) (object ?e) (card ?card) (source ?self) "
            f"(amount {'-' if how == 'less' else ''}{many}){way}))"])
        return True

    def combat_limit(self, line, needs):
        """Who can't block these, or whom this can't attack."""
        if match := re.fullmatch(r"~ can't attack unless defending player controls (an? .+)", line):
            things = read_things(re.sub(r"^an? ", "", match[1]))
            things.add("(eq {controller} ?defender)")
            self.write(["?action <- (action (action attack) (object ?self) (defender ?defender))", self.me(), *needs,
                        f"(not (and {' '.join(things.pattern('n'))}))"], ["(retract ?action)"])
            return True
        if not (match := re.fullmatch(r"(~|[^~]+?) can't be blocked (except )?by (.+)", line)):
            return False
        one, mine = self.these(match[1])
        if many := re.fullmatch(rf"({NUMBER}) or more creatures", match[3]):
            if not match[2]:
                raise Unread(line)
            self.write([f"(action (action block) (attacker {one}))", self.me(), *needs, *mine], [f"(assert (limit (attacker {one}) (least {number(many[1])})))"])
            return True
        who = read_things(match[3]).pattern("blocker")
        self.write([f"?action <- (action (action block) (object ?blocker) (attacker {one}))", self.me(), *needs, *mine,
                    *([f"(not (and {' '.join(who)}))"] if match[2] else who)], ["(retract ?action)"])
        return True

    def these(self, text):
        """What a sentence is about: its variable, and the patterns that find it once ?self is known."""
        if text == "~":
            return "?self", []
        if re.fullmatch(r"(?:Enchanted|Equipped) (?:creature|permanent)", text):
            return "?q", ["(permanent (id ?self) (attached-to ?q&~nil))"]
        if not self.plural(text):
            raise Unread(text)
        return "?q", read_things(text).pattern("q")

    def untargetable(self, line, needs):
        if not (match := re.fullmatch(r"(.+) can't be the targets? of spells or abilities( your opponents control)?", line)):
            return False
        one, mine = self.these(match[1])
        self.write(["(picking (id ?id) (targeted TRUE) (controller ?by))", f"?pick <- (may-pick (for ?id) (object {one}))", self.me(), *needs, *mine,
                    *(["(test (neq ?by ?c))"] if match[2] else [])], ["(retract ?pick)"])
        return True

    def permits(self, line, needs):
        """What a player may or can't cast or play."""
        if re.fullmatch(r"You may play lands from your graveyard", line):
            self.write(["(choosing (player ?c))", self.me(), *needs, "(zone-card (id ?land) (zone graveyard) (owner ?c) (types $? Land $?))"],
                       ["(assert (permit (player ?c) (object ?land) (duration choice) (play TRUE)))"])
        elif match := re.fullmatch(r"You may cast (.+? )?spells as though they had flash", line):
            types = [CARD_TYPES.get(w) for w in re.split(r", and |, | and ", match[1].strip())] if match[1] else []
            if None in types:
                raise Unread(line)
            self.write(["(choosing (player ?c))", self.me(), *needs],
                       ["(assert (allowance (player ?c) (what flash) (amount 1) (source ?self)))" if not types else
                        f"(assert (allowance (player ?c) (what flash-types) (types {' '.join(types)}) (source ?self)))"])
        elif re.fullmatch(r"You have hexproof", line):  # rule 702.11c
            self.write(["(picking (id ?id) (targeted TRUE) (controller ?by))", "?pick <- (may-pick (for ?id) (player ?c))", self.me(), *needs,
                        "(test (neq ?by ?c))"], ["(retract ?pick)"])
        elif match := re.fullmatch(r"Your opponents can't cast spells( during your turn)?", line):
            self.write(["?action <- (action (action cast) (player ?p))", self.me().replace("?c", "?c&~?p"), *needs,
                        *(["(turn (active ?c))"] if match[1] else [])], ["(retract ?action)"])
        else:
            return False
        return True

    def kinds(self, line, needs):
        """Changes to what types something has."""
        if re.fullmatch(r"~ isn't a creature", line):
            self.lasting([self.me(" (timestamp ?t)"), *needs], "?self", "layer 4 remove-types Creature")
            return True
        every = re.fullmatch(r"(.+?) (?:is|are) every creature type", line)
        match = every or re.fullmatch(r"(~|Each .+?|.+?) (?:is an?|is(?= the chosen type )|are) (.+?) in addition to (?:its|their) other (?:land |creature |card )?types"
                                      r"( and has base power and (?:base )?toughness each equal to its mana value)?", line)
        if not match:
            return False
        if not every and match[1] == "~" and match[2] == "the chosen type" and not match[3]:
            self.lasting([self.me(" (timestamp ?t)"), *needs], "?self", "layer 4 add-subtypes ?chosen-type")
            return True
        colors, types, subtypes = ([], [], ["every-creature-type"]) if every else read_kinds(match[2])
        if colors:
            raise Unread(line)
        change = "layer 4" + (f" add-types {' '.join(types)}" if types else "") + (f" add-subtypes {' '.join(subtypes)}" if subtypes else "")
        if not every and match[3]:
            change += " layer 7b power mana-value toughness mana-value"
        if match[1] == "~":
            self.lasting([self.me(" (timestamp ?t)"), *needs], "?self", change)
            return True
        things = read_things(re.sub(r"^Each ", "", match[1]))
        if things.kind != "permanent" or not things.affects:
            raise Unread(line)
        self.lasting([self.me(" (timestamp ?t)"), *needs], " ".join(f"{k} {v}" for k, v in things.affects.items()), change)
        return True

    @staticmethod
    def plural(subject):
        first = re.split(r" (?:you|your|an|with|without|and|or)\b", subject)[0].split()[-1]
        return first.endswith(("s", "folk", "children", "i"))

    def allow(self, what, many, needs):
        if needs:
            raise Unread("a condition on this")
        self.fact("grants", f"(what {what}) (amount {many})")

    def gives(self, text):
        """Splits "creatures you control get +1/+1 and have flying" into who, the operations, and "for each" what."""
        if match := re.fullmatch(rf"(.+?) gets? {SIZE}(?:,? and (?:has|have) ({KEYWORDS_LIST}))?(?: for each (.+))?", text, re.I):
            if "X" in match[2] + match[3] or match[4] and match[5]:
                raise Unread(text)
            words = f"layer 6 add-keywords {' '.join(keyword_words(match[4]))} " if match[4] else ""
            return match[1], f"{words}layer 7c power {int(match[2])} toughness {int(match[3])}", match[5]
        if match := re.fullmatch(r"(.+?) can attack as though (?:it|they) didn't have defender", text, re.I):
            return match[1], "layer 6 add-keywords attacks-despite-defender", None
        if match := re.fullmatch(rf"(.+?) (?:has|have) ({KEYWORDS_LIST})", text, re.I):
            return match[1], f"layer 6 add-keywords {' '.join(keyword_words(match[2]))}", None
        if match := re.fullmatch(rf"(.+?) can't ({'|'.join(sorted(CANT, key=len, reverse=True))})", text, re.I):
            return match[1], f"layer 6 add-keywords {' '.join(CANT[match[2]])}", None
        if match := re.fullmatch(r"All creatures able to block (.+?) do so", text, re.I):
            return match[1], "layer 6 add-keywords lure", None
        if match := re.fullmatch(r"(.+?) ignore the legend rule", text, re.I):
            return match[1], "layer 6 add-keywords no-legend-rule", None
        if match := re.fullmatch(r"(.+?) (?:is|are) all colors", text, re.I):
            return match[1], "layer 5 set-colors W U B R G", None
        if match := re.fullmatch(rf"(.+?) can block {MORE_BLOCKS}(?: each combat)?", text, re.I):
            return match[1], f"layer 6 add-keywords {blocks_more(match)}", None
        if match := re.fullmatch(rf"(.+?) loses? all abilities(?: and (?:has|have) {BASE_SIZE})?", text, re.I):
            return match[1], "layer 6 lose-all TRUE" + (f" layer 7b power {match[2]} toughness {match[3]}" if match[2] else ""), None
        if match := re.fullmatch(rf"(.+?) loses all abilities and is an? (.+?) with {BASE_SIZE}", text, re.I):
            return match[1], something_else(match[2], match.group(3, 4)), None
        if match := re.fullmatch(rf"(.+?) (?:has|have) {BASE_SIZE}", text, re.I):
            return match[1], f"layer 7b power {match[2]} toughness {match[3]}", None
        if (match := re.fullmatch(r"(~|.*\blands?) (?:is an?|are) (\w+)", text, re.I)) and SUBTYPES.get(match[2]) in BASIC_LAND_TYPES:
            return match[1], f"layer 4 set-land-types {SUBTYPES[match[2]]}", None  # instead of what it was (rule 305.7)
        raise Unread(text)

    def on_host(self, text, needs):
        """What an Aura or Equipment does to the permanent it is on."""
        if match := re.fullmatch(r"(?:(.+) and )?is goaded", text):
            self.write([f"(logical {' '.join([self.me(' (attached-to ?host&~nil)'), *needs])})"], ["(assert (note (name goaded) (source ?self) (data ?host ?c)))"])
            return self.on_host(match[1], needs) if match[1] else None
        if re.fullmatch(r"doesn't untap during its controller's untap step", text) and not needs:
            return self.fact("attached-cant", "(what untap)")
        _, operations, each = self.gives(f"~ {text}")
        if needs or each:
            logical = [self.me(" (timestamp ?t) (attached-to ~nil)"), *needs]
            if each:
                logical += read_things(each).pattern("each")
            return self.lasting(logical, "attached source", operations, " (each ?each)" if each else "")
        self.fact("attached-gets", f"(operations {operations})")


# --- What triggers wait for ---

HAPPENS = {"entering": "enters", "leaving": "leaves", "dying": "dies", "attacking": "attacks", "dealing": "deals", "drawing": "draws",
           "gaining": "gains", "losing": "loses", "casting": "casts", "copying": "copies", "being dealt": "is dealt",
           "discarding": "discards", "sacrificing": "sacrifices"}


def happens(text):
    """ "A creature you control dealing combat damage" as a trigger puts it: "a creature you control deals combat damage"."""
    if match := re.fullmatch(r"turning an? (?:face-down )?permanent face up", text):
        return "a permanent is turned face up"
    you = text.startswith("you ")
    if not re.search(rf" (?:{'|'.join(HAPPENS)})\b", text):
        raise Unread(text)

    def verb(match):
        said = HAPPENS[match[0]]
        return {"copies": "copy", "loses": "lose"}.get(said, said.rstrip("s")) if you else said
    return re.sub(rf"\b(?:{'|'.join(HAPPENS)})\b", verb, text)


EVENTS = []
ABOUT = Ref("?about")
ABOUT_PLAYER = Ref("?about", kind="player")
ABOUT_CARD = Ref("?about", kind="zone-card")


def event(pattern):
    def keep(fn):
        EVENTS.append((re.compile(pattern), fn))
        return fn
    return keep


def subject(reader, text):
    """What an event may be about: ~, or some things. Returns alternatives, each as (patterns given ?e, is it itself)."""
    if text == "~":
        return None
    match = re.fullmatch(r"(?:~ or )?(another|an?|one or more(?: other)?) (.+)", text)
    if not match:
        raise Unread(text)
    words = match[2]
    if match[1] == "another" and not text.startswith("~ or "):
        words = "other " + words
    elif match[1] == "one or more other":
        words = "other " + words
    things = read_things(words)
    if things.kind != "permanent":
        raise Unread(text)
    return things


def _seen(reader, text, var="e"):
    """Patterns for the permanent ?e that an event is about, and what the trigger can remember of it."""
    things = subject(reader, text)
    if things is None:
        return None
    # It may have just left, and then it is shown as it last was.
    patterns = [p.replace(" (left FALSE)", "") for p in things.pattern(var)]
    if text.startswith("~ or "):
        whole = things.query().replace("(eq ?f:left FALSE)", "TRUE")
        return [f"(permanent (id ?{var}))",
                f"(test (or (eq ?{var} ?self) (any-factp ((?f permanent)) (and (eq ?f:id ?{var}) {whole}))))"]
    return patterns


def _first_only(text, *slots):
    """ "One or more" things at once trigger only once, so later facts of the same batch don't count."""
    return [f"(not (happened (id ?sooner&:(< ?sooner ?event)) {' '.join(slots)}))"] if text.startswith("one or more") else []


@event(r"~ enters untapped")
def _enters_untapped(reader, match):
    return Trigger(["(happened (id ?event) (action enter-battlefield) (object ?self))", reader.me(" (tapped FALSE)", left="")],
                   {"it": ("?self", ABOUT)})


@event(r"(~|an? .+?|another .+?) enters(?: the battlefield)?( under your control)? from (a graveyard|your graveyard|exile)")
def _enters_from(reader, match):
    if match[3] == "your graveyard" and match[1] == "~":
        raise Unread(match[0])  # it says "a graveyard", as its controller need not be its owner
    found = _enters(reader, re.fullmatch(ENTERS, f"{match[1]} enters{match[2] or ''}"))
    owner = " (player ?c)" if match[3] == "your graveyard" else ""
    found.lhs[0] = found.lhs[0].replace("enter-battlefield)", f"enter-battlefield) (from {match[3].split()[-1]}){owner}")
    return found


ENTERS = r"(.+?) enters?(?: the battlefield)?( or attacks)?( under your control)?"


@event(ENTERS)
def _enters(reader, match):
    text, attacks = match[1], match[2]
    if attacks and text != "~":
        raise Unread(match[0])
    if match[3]:
        text += " you control"
    if text == "~":
        actions = "enter-battlefield|attack" if attacks else "enter-battlefield"
        return Trigger([f"(happened (id ?event) (action {actions}) (object ?self))", reader.me(left="")], {"it": ("?self", ABOUT)})
    if text.startswith("one or more"):
        things = subject(reader, text)
        earlier = things.query().replace("(eq ?f:left FALSE)", "TRUE")
        batch = [f"(test (not (any-factp ((?h happened) (?f permanent)) (and (eq ?h:action enter-battlefield) (< ?h:id ?event) "
                 f"(eq ?f:id ?h:object) {earlier}))))"]
        return Trigger(["(happened (id ?event) (action enter-battlefield) (object ?e))", reader.me(left=""), *_seen(reader, text), *batch])
    theirs = "an opponent controls" in text
    return Trigger(["(happened (id ?event) (action enter-battlefield) (object ?e))", reader.me(left=""), *_seen(reader, text),
                    *(["(permanent (id ?e) (controller ?whose))"] if theirs else [])],
                   {"it": ("?e", ABOUT), **({"player": ("?whose", ABOUT_PLAYER)} if theirs else {})})


@event(r"(an?|another) creature dealt damage (?:this turn by (.+?)|by (.+?) this turn) dies")
def _damaged_dies(reader, match):
    """What dealt the damage counts as it was then, and this may not have been here yet. So a second rule notes each creature
    that such a source damages."""
    source, name = match[2] or match[3], reader.name()
    if source == "~":
        by, whose = [reader.me(left="")], "?self"
    else:
        by, whose = _seen(reader, re.sub(r"\byou controlled$", "you control", source), "by"), "?c"
        if "?self" in " ".join(by) or "?c" not in " ".join(by):
            raise Unread(match[0])
        # The second rule has no ?c yet, so the source's own controller is it.
        by = [p.replace("(eq ?by-controller ?c)", "TRUE").replace("?by-controller", "?c") for p in by]
    damaged = f"(happened (action damage) (object ?e&~nil) (source {'?self' if source == '~' else '?by'}))"
    reader.out.append(rule(f"{name}-note", [damaged, *by], [f"(assert (note (name {name}) (data {whose} ?e) (duration turn)))"]))
    died = _dies(reader, re.fullmatch(r"(.+?) (dies)", f"{match[1]} creature dies"))
    died.lhs.append(f"(exists (note (name {name}) (data {whose} ?e)))")
    return died


@event(r"(.+?) is put into your graveyard from the battlefield")
def _dies_as_yours(reader, match):
    found = _dies(reader, re.fullmatch(r"(.+?) (is put into a graveyard from the battlefield)", f"{match[1]} is put into a graveyard from the battlefield"))
    found.lhs.append("(happened (id ?event) (player ?c))")
    return found


@event(r"(.+?) (dies|die|is put into a graveyard from the battlefield|is put into exile|leaves the battlefield)")
def _dies(reader, match):
    where = "" if "leaves" in match[2] else " (to exile)" if "exile" in match[2] else " (to graveyard)"
    text = match[1]
    if "exile" in match[2] and not re.match(r"~|equipped|enchanted", text):
        raise Unread(match[0])
    if (match[2] == "die") != text.startswith("one or more"):
        raise Unread(match[0])
    if match[2] == "die":  # only the first of those that die together counts
        things = subject(reader, text)
        if not any("Creature" in test for test in things.tests):
            raise Unread(match[0])
        earlier = things.query().replace("(eq ?f:left FALSE)", "TRUE")
        return Trigger(["(happened (id ?event) (from battlefield) (to graveyard) (was ?e))", reader.me(left=""), *_seen(reader, text),
                        "(test (not (any-factp ((?h happened) (?f permanent)) (and (eq ?h:from battlefield) (eq ?h:to graveyard) "
                        f"(< ?h:id ?event) (eq ?f:id ?h:was) {earlier}))))"])
    if text in ("equipped creature", "enchanted creature", "enchanted permanent"):
        return Trigger([f"(happened (id ?event) (from battlefield){where} (was ?e) (object ?gone))",
                        f"(permanent (id ?self) (card {reader.key}) (controller ?c) (attached-to ?e))"],
                       {"it": ("?e", ABOUT), "card": ("?gone", ABOUT_CARD)})
    if text == "~":
        return Trigger([f"(happened (id ?event) (from battlefield){where} (was ?self) (object ?gone))", reader.me(left="")],
                       {"it": ("?self", ABOUT), "card": ("?gone", ABOUT_CARD), "dying": True})
    seen = _seen(reader, text)
    if match[2] == "dies" and "Creature" not in " ".join(seen) and not re.search(r"\{?subtypes", " ".join(seen)):
        raise Unread(match[0])
    named = re.search(r"any-of \(create\$[^)]*\bCreature\b", " ".join(seen))  # as in "creature or planeswalker"
    creature = ["(permanent (id ?e) (types $? Creature $?))"] if match[2] == "dies" and not named else []
    return Trigger([f"(happened (id ?event) (from battlefield){where} (was ?e) (object ?gone))", reader.me(left=""), *seen, *creature],
                   {"it": ("?e", ABOUT), "card": ("?gone", ABOUT_CARD)})


WHO = {"you": ("?c", "?c"), "an opponent": ("?p&~?c", "?p"), "a player": ("?p", "?p")}  # how a pattern names them, and its variable
YOUR_WALKER = "(defender ?c) (attacked ?at)"  # you, or a planeswalker you control, but not a battle you protect
ATTACKED = {" a player": "(player ?hit&~nil)", " you or a planeswalker you control": YOUR_WALKER, " an opponent": "(player ?hit&~nil&~?c)", " one of your opponents": "(player ?hit&~nil&~?c)",
            " you": "(player ?c)"}


@event(rf"({NUMBER}) or more (.+) attack (a player|you|an opponent)")
def _several_attack(reader, match):
    """Triggers once for each player that this many of them attack: as CLIPS is told of the last one it takes."""
    many, things = number(match[1]), read_things(match[2])
    who = ATTACKED[f" {match[3]}"]
    var = "?c" if match[3] == "you" else "?hit"
    count = (f"(length$ (find-all-facts ((?h happened)) (and (eq ?h:action attack) (eq ?h:player {var}) (<= ?h:id ?event) "
             f"(any-factp ((?f permanent)) (and (eq ?f:id ?h:object) {things.query()})))))")
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action attack) (object ?e) {who})",
                    *things.pattern("e"), f"(test (= {count} {many}))"],
                   {"player": (var, ABOUT_PLAYER)})


@event(r"(?!you )(.+?) attacks?( a player| an opponent| one of your opponents| you| you or a planeswalker you control)")
def _attacks_someone(reader, match):
    whom, remembers = ATTACKED[match[2]], {"player": ("?c" if match[2].startswith(" you") else "?hit", ABOUT_PLAYER)}
    if whom == YOUR_WALKER and match[1].startswith("one or more"):
        raise Unread(match[0])
    if match[1].startswith("one or more"):  # once for each player they attack
        found = _attack_together(reader, match[1], whom.replace("&~nil", "").replace("&~?c", ""))
        found.lhs = [found.lhs[1], found.lhs[0].replace("(player ?hit)", whom), *found.lhs[2:]]
        return Trigger(found.lhs, {**found.event, **remembers})
    seen = [] if match[1] == "~" else _seen(reader, match[1])
    one = "?self" if match[1] == "~" else "?e"
    if whom == YOUR_WALKER:
        seen.append("(not (permanent (id ?at) (types $? Battle $?)))")
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action attack) (object {one}) {whom})", *seen], {"it": (one, ABOUT), **remembers})


@event(r"(.+?) attacks?( alone)?")
def _attacks(reader, match):
    alone = " (amount 1)" if match[2] else ""
    if match[1] == "you" and not alone:
        return Trigger(["(happened (id ?event) (action attack) (by ?c))", reader.me(left=""),
                        "(not (happened (id ?sooner&:(< ?sooner ?event)) (action attack)))"])
    if match[1] == "~":
        return Trigger([f"(happened (id ?event) (action attack) (object ?self){alone})", reader.me(left="")], {"it": ("?self", ABOUT)})
    if match[1] in ("equipped creature", "enchanted creature"):
        return Trigger([f"(happened (id ?event) (action attack) (object ?e){alone})",
                        f"(permanent (id ?self) (card {reader.key}) (controller ?c) (attached-to ?e))"], {"it": ("?e", ABOUT)})
    if match[1].startswith("one or more"):
        if alone:
            raise Unread(match[0])
        return _attack_together(reader, match[1], "(by ?by)")
    return Trigger([f"(happened (id ?event) (action attack) (object ?e){alone})", reader.me(left=""), *_seen(reader, match[1])],
                   {"it": ("?e", ABOUT)})


def _attack_together(reader, text, slots):
    """Triggers once for all of these that attacked, and can remember how many did."""
    which = subject(reader, text).query().replace("(eq ?f:left FALSE)", "TRUE")
    test = " ".join(f"(eq ?h:{slot} ?{var})" for slot, var in re.findall(r"\((\w+) \?(\w+)[&)]", slots))
    same = f"((?h happened)) (and (eq ?h:action attack) {test} (any-factp ((?f permanent)) (and (eq ?f:id ?h:object) {which}))"
    return Trigger([f"(happened (id ?event) (action attack) (object ?e) {slots})", reader.me(left=""), *_seen(reader, text),
                    f"(test (not (any-factp {same} (< ?h:id ?event)))))"],
                   {"amount": (f"(length$ (find-all-facts {same})))", Amount("?about"))})


@event(r"(you|an opponent|a player) taps? (an? .+?) for mana")
def _tapped_for_mana(reader, match):
    who = {"you": "?c", "an opponent": "?p&~?c", "a player": "?p"}[match[1]]
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action tap-for-mana) (object ?e) (player {who}))", *_seen(reader, match[2])],
                   {"it": ("?e", ABOUT), "player": ("?c" if who == "?c" else "?p", ABOUT_PLAYER)})


@event(r"you attack a player with (one or more (?:creatures|[A-Z]\w+s)(?: with .+)?)")
def _attack_player_with(reader, match):
    found = _attack_together(reader, f"{match[1]} you control", "(by ?c) (player ?hit&~nil)")
    found.event["player"] = "?hit", ABOUT_PLAYER
    return found


@event(r"~ transforms into ~")
def _transforms(reader, match):
    return Trigger([f"(happened (id ?event) (action transform) (object ?self) (card {reader.key}))", reader.me(left="")],
                   {"it": ("?self", ABOUT)})


@event(r"(.+?) is turned face up|you turn (an? .+) face up")
def _turned_up(reader, match):
    if match[2]:
        return Trigger(["(happened (id ?event) (action turn-face-up) (object ?e) (player ?c))", reader.me(left=""), *_seen(reader, match[2])],
                       {"it": ("?e", ABOUT)})
    if match[1] == "~":
        return Trigger(["(happened (id ?event) (action turn-face-up) (object ?self))", reader.me(left="")], {"it": ("?self", ABOUT)})
    if match[1].startswith("one or more"):
        raise Unread(match[0])
    return Trigger(["(happened (id ?event) (action turn-face-up) (object ?e))", reader.me(left=""), *_seen(reader, match[1])], {"it": ("?e", ABOUT)})


@event(r"you manifest dread")
def _manifests_dread(reader, match):
    return Trigger(["(happened (id ?event) (action manifest-dread) (player ?c))", reader.me(left="")])


@event(r"day becomes night or night becomes day")
def _day_changes(reader, match):
    return Trigger(["(happened (id ?event) (action become-day|become-night) (from ~nil))", reader.me()])


@event(r"~ (blocks|becomes blocked by) (an? .+)")
def _meets(reader, match):
    """Once for each such creature, which is what "it" then means (rules 509.3b and 509.3d)."""
    mine, theirs = ("object", "attacker") if match[1] == "blocks" else ("attacker", "object")
    return Trigger([f"(happened (id ?event) (action block) ({mine} ?self) ({theirs} ?e))", reader.me(left=""), *_seen(reader, match[2])],
                   {"it": ("?e", ABOUT)})


@event(r"~ and at least one other creature with (greater power|power greater than ~'s power) attack")
def _attacks_with_stronger(reader, match):
    return Trigger(["(happened (id ?event) (action attack) (object ?self))", reader.me(" (power ?power)", left=""),
                    "(exists (happened (action attack) (object ?other&~?self)) (permanent (id ?other) (power ?more&:(> ?more ?power))))"],
                   {"it": ("?self", ABOUT)})


@event(r"~ attacks the player with the most life or tied for most life")
def _attacks_the_leader(reader, match):
    return Trigger(["(happened (id ?event) (action attack) (object ?self) (player ?hit&~nil))", reader.me(left=""),
                    "(player (id ?hit) (life ?life))", "(not (player (life ?more&:(> ?more ?life))))"], {"it": ("?self", ABOUT)})


@event(rf"the last ({COUNTER}) counter is removed from ~")
def _last_counter_goes(reader, match):
    return Trigger([f"(happened (id ?event) (action add-counters) (object ?self) (counters $? {match[1]} ?less&:(< ?less 0) $?))",
                    reader.me(f" (counters $?left&:(= (counter-count {match[1]} ?left) 0))")], {"it": ("?self", ABOUT)})


@event(r"~ (?:becomes (monstrous|renowned)|(exploits) a creature)")
def _own_deed(reader, match):
    did = f"(action become) (tag {match[1]})" if match[1] else "(action exploit)"
    return Trigger([f"(happened (id ?event) {did} (object ?self))", reader.me(left="")], {"it": ("?self", ABOUT)})


@event(r"~ (blocks|becomes blocked|becomes tapped|becomes untapped)( during your untap step)?")
def _own_state(reader, match):
    if match[1] == "becomes blocked":  # once, however many creatures block it (rule 509.3c)
        if match[2]:
            raise Unread(match[0])
        return Trigger(["(happened (id ?event) (action block) (attacker ?self))", reader.me(left=""),
                        "(not (happened (id ?sooner&:(< ?sooner ?event)) (action block) (attacker ?self)))"], {"it": ("?self", ABOUT)})
    once = ["(not (happened (id ?sooner&:(< ?sooner ?event)) (action block) (object ?self)))"] if match[1] == "blocks" else []  # rule 509.3a
    when = ["(turn (step untap) (active ?c))"] if match[2] else []
    action = {"blocks": "block", "becomes tapped": "tap", "becomes untapped": "untap"}[match[1]]
    return Trigger([f"(happened (id ?event) (action {action}) (object ?self))", reader.me(left=""), *when, *once], {"it": ("?self", ABOUT)})


@event(r"(.+?) deals? (combat )?damage to (a player|an opponent|a player or planeswalker)")
def _hits(reader, match):
    text, combat = match[1], " (combat TRUE)" if match[2] else ""
    who = "?hit&~nil" + ("&~?c" if match[3] == "an opponent" else "")
    walker = "planeswalker" in match[3]
    if text.startswith("one or more"):  # once for each player they hit together
        if walker:
            raise Unread(match[0])
        batch = _seen(reader, text)
        earlier = subject(reader, text).query().replace("(eq ?f:left FALSE)", "TRUE")
        return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source ?e) (player {who}))", *batch,
                        "(test (not (any-factp ((?h happened) (?f permanent)) (and (eq ?h:action damage) (< ?h:id ?event) "
                        f"(eq ?h:player ?hit) (eq ?f:id ?h:source) {earlier}))))"], {"player": ("?hit", ABOUT_PLAYER)})
    remembers = {"player": ("?hit", ABOUT_PLAYER), "amount": ("?much", Amount("?about"))}
    if text == "~":
        source, seen = "?self", []
        remembers["it"] = "?self", ABOUT
    elif text in ("equipped creature", "enchanted creature"):
        source, seen = "?e", ["(permanent (id ?self) (attached-to ?e))"]
        remembers["it"] = "?e", ABOUT
    else:
        source, seen = "?e", _seen(reader, text)
        remembers["it"] = "?e", ABOUT
    if walker:
        del remembers["player"]
        who = "?hit) (object ?struck"
        seen = [*seen, "(test (or (neq ?hit nil) (any-factp ((?f permanent)) (and (eq ?f:id ?struck) (member$ Planeswalker ?f:types)))))"]
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source {source}) (player {who}) (amount ?much))",
                    *seen], remembers)


@event(r"(.+?) deals? (combat |noncombat )?damage(?: to (a creature|an opponent|a player|a player or planeswalker))?")
def _deals(reader, match):
    """To anything at all, once however many it damages together, or to one kind of thing."""
    text, combat = match[1], {None: "", "combat ": " (combat TRUE)", "noncombat ": " (combat FALSE)"}[match[2]]
    if text.startswith("one or more"):
        raise Unread(match[0])
    source, seen = "?e", []
    if text == "~":
        source = "?self"
    elif text in ("equipped creature", "enchanted creature"):
        seen = ["(permanent (id ?self) (attached-to ?e))"]
    elif text == "a source you control":
        combat += " (by ?c)"
    else:
        seen = _seen(reader, text)
    about = {} if text == "a source you control" else {"it": (source, ABOUT)}
    if match[3] == "a creature":
        return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source {source}) (object ?struck&~nil) (amount ?much))",
                        "(permanent (id ?struck) (types $? Creature $?))", *seen], {"it": ("?struck", ABOUT), "amount": ("?much", Amount("?about"))})
    if match[3]:
        if "walker" in match[3]:
            raise Unread(match[0])
        who = "?hit&~nil" + ("&~?c" if match[3] == "an opponent" else "")
        return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source {source}) (player {who}) (amount ?much))", *seen],
                       {**about, "player": ("?hit", ABOUT_PLAYER), "amount": ("?much", Amount("?about"))})
    same = f"(happened (id ?sooner&:(< ?sooner ?event)) (action damage){combat} (source {source}))"
    kind = {None: "", "combat ": " (eq ?h:combat TRUE)", "noncombat ": " (eq ?h:combat FALSE)"}[match[2]]
    total = f"(total-of (find-all-facts ((?h happened)) (and (eq ?h:action damage) (eq ?h:source {source}){kind})) amount)"
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source {source}))", *seen, f"(not {same})"],
                   {**about, "amount": (total, Amount("?about"))})


@event(r"~ is dealt damage")
def _is_hurt(reader, match):
    return Trigger(["(happened (id ?event) (action damage) (object ?self) (amount ?much))", reader.me(left="")],
                   {"it": ("?self", ABOUT), "amount": ("?much", Amount("?about"))})


@event(r"(you|an opponent|a player) casts? (or copy |or copies )?(an?|another|(?:your|their) (\w+)) (.*?)spells?( with .+?| that .+?| of the chosen type)??"
       r"(?: from (your hand|your graveyard|exile))?( each turn| during (?:an opponent's|your) turn)?")
def _casts(reader, match):
    who = {"you": "?c", "an opponent": "?p&~?c", "a player": "?p"}[match[1]]
    var = "?c" if who == "?c" else "?p"
    copies, nth, kind, limit, when = match[2], match[4], match[5], match[6], match[8] or ""
    origin = f" (from {match[7].split()[-1]})" if match[7] else ""
    things = read_things(f"{kind}spell{limit or ''}".strip())
    extra = []
    if nth:
        if nth not in ORDINALS or when != " each turn" or limit or copies or origin:
            raise Unread(match[0])
        extra = [f"(player (id {var}) (spells {ORDINALS[nth]}))"]
        if kind:  # these are counted by a rule of their own, as this may not have been here for the others
            seen, extra = things.pattern("e"), []
            if re.search(r"\?(c|self)\b", " ".join(seen)):
                raise Unread(match[0])
            note = f"{reader.name()}-cast"
            reader.out.append(rule(note, ["(happened (id ?event) (action cast) (player ?p) (object ?e))", *seen],
                                   [f"(assert (note (name {note}) (data ?p ?event) (duration turn)))"], -9500))
            sooner = [f"(note (name {note}) (data {var} ?sooner{i}{f'&:(> ?sooner{i} ?sooner{i - 1})' if i > 1 else ''}))"
                      for i in range(1, ORDINALS[nth])]
            before = (f"(not (note (name {note}) (data {var} ?)))" if not sooner else
                      f"(test (= (length$ (find-all-facts ((?n note)) (and (eq ?n:name {note}) (eq (nth$ 1 ?n:data) {var})))) {len(sooner)}))")
            extra = [before]
    elif when == " each turn":
        raise Unread(match[0])
    elif when:
        extra = ["(turn (active ?c))" if "your" in when else "(turn (active ~?c))"]
    return Trigger([reader.me(), f"(happened (id ?event) (action cast{'|copy' if copies else ''}) (player {who}) (object ?e){origin})",
                    *things.pattern("e"), *extra],
                   {"it": ("?e", Ref("?about", kind="stack-item")), "player": (var, ABOUT_PLAYER)})


@event(r"you cast ~")
def _cast_itself(reader, match):
    return Trigger([f"(happened (id ?event) (action cast) (object ?self) (card {reader.key}) (player ?c))"],
                   {"it": ("?self", Ref("?about", kind="stack-item"))})


@event(r"you unlock this door")
def _unlocks(reader, match):
    return Trigger([f"(happened (id ?event) (action unlock) (object ?self) (card {reader.key}))", reader.me(left="")])


@event(r"you fully unlock a Room")
def _fully_unlocks(reader, match):
    return Trigger([reader.me(), "(happened (id ?event) (action fully-unlock) (object ?e) (player ?c))"], {"it": ("?e", ABOUT)})


@event(r"you complete a dungeon")
def _completes_dungeon(reader, match):
    return Trigger([reader.me(), "(happened (id ?event) (action complete-dungeon) (player ?c))"])


@event(r"you (scry|surveil|scry or surveil)")
def _scries(reader, match):
    return Trigger([reader.me(), f"(happened (id ?event) (action {match[1].replace(' or ', '|')}) (player ?c))"])


def _printed(kind):
    """The slot of a card that moved for "creature", "nonland" or "artifact and/or creature"."""
    if not kind:
        return ""
    names = re.split(r" or | and/or ", kind.strip())
    if len(names) == 1 and names[0].startswith("non") and names[0][3:].lower() in CARD_TYPES:
        return f" (types $?printed&:(not (member$ {CARD_TYPES[names[0][3:].lower()]} ?printed)))"
    if any(name.lower() not in CARD_TYPES for name in names):
        raise Unread(kind)
    return f" (types $? {'|'.join(CARD_TYPES[name.lower()] for name in names)} $?)"


def _cards_move(reader, many, slots, **remembers):
    """For each of the cards that move so, or for "one or more" the first of those that do together."""
    first = [f"(not (happened (id ?sooner&:(< ?sooner ?event)) (was ~nil) {slots.replace('?printed', '?sooner-printed')}))"] if many.startswith("one") else []
    return Trigger([reader.me(left=""), f"(happened (id ?event) (was ~nil) (object ?gone) {slots})", *first],
                   {"card": ("?gone", ABOUT_CARD), **remembers} if not first else remembers)


@event(r"(an?|one or more) (.+ )?cards? leaves? your graveyard")
def _leaves_graveyard(reader, match):
    return _cards_move(reader, match[1], f"(from graveyard) (player ?c){_printed(match[2])}")


@event(r"(an?|one or more) (.+ )?cards? (?:is|are) put into (your|an opponent's|a) graveyard from (anywhere|(?:your|their) library|anywhere other than the battlefield)")
def _reaches_graveyard(reader, match):
    origin = "" if match[4] == "anywhere" else " (from library)" if "library" in match[4] else " (from ~battlefield)"
    who, var = {"your": ("?c", "?c"), "an opponent's": ("?p&~?c", "?p"), "a": ("?p", "?p")}[match[3]]
    many = match[1].startswith("one")
    if many and var == "?p":
        raise Unread(match[0])
    found = _cards_move(reader, match[1], f"(to graveyard) (player {who}){origin}{_printed(match[2])}", player=(var, ABOUT_PLAYER))
    if not many:  # a token isn't a card (rule 111.1)
        found.lhs[1] = found.lhs[1].replace("(was ~nil)", "(was ?was&~nil)")
        found.lhs.append("(not (permanent (id ?was) (token TRUE)))")
    return found


@event(r"(you|an opponent|a player) mills? (one or more) cards")
def _mills(reader, match):
    who, var = WHO[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action mill) (player {who}))"], {"player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) plays? a land")
def _plays_land(reader, match):
    who, var = WHO[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action play-land) (player {who}) (object ?e))"],
                   {"it": ("?e", ABOUT), "player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) (shuffles?|searches|search|proliferates?|loses?) (?:(your|their) library|the game)|you (proliferate)")
def _does(reader, match):
    if match[4]:
        return Trigger([reader.me(), "(happened (id ?event) (action proliferate) (player ?c))"])
    who, var = WHO[match[1]]
    deed = match[2][:3]
    if deed == "pro" or (deed == "los") != match[0].endswith("the game"):
        raise Unread(match[0])
    action = {"shu": "shuffle", "sea": "search", "los": "lose-game"}[deed]
    return Trigger([reader.me(), f"(happened (id ?event) (action {action}) (player {who}))"], {"player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) activates? an ability that isn't a mana ability")
def _uses_ability(reader, match):
    who, var = WHO[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action activate) (player {who}))"], {"player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) activates? (?:(a loyalty ability)|an ability of (an? .+))")
def _uses_ability_of(reader, match):
    """Loyalty abilities, or those of a permanent, which may have been sacrificed for it."""
    who, var = WHO[match[1]]
    of = " (tag loyalty)" if match[2] else " (object ?e)"
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action activate) (player {who}){of})", *(_seen(reader, match[3]) if match[3] else [])],
                   {"player": (var, ABOUT_PLAYER)})


@event(r"you (become the monarch|cycle a card|win a coin flip|lose a coin flip)")
def _your_deed(reader, match):
    did = {"become": "(action become-monarch)", "cycle": "(action activate) (ability cycling)", "win": "(action flip) (tag wins)",
           "lose": "(action flip) (tag loses)"}[match[1].split()[0]]
    return Trigger([reader.me(), f"(happened (id ?event) {did} (player ?c))"])


@event(r"(~|an? .+) explores")
def _explores(reader, match):
    seen = [] if match[1] == "~" else _seen(reader, match[1])
    one = "?self" if match[1] == "~" else "?e"
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action explore) (object {one}))", *seen], {"it": (one, ABOUT)})


@event(r"(you|an opponent|a player) creates? (an?|one or more) (.*?)tokens?")
def _makes_tokens(reader, match):
    (who, var), things = WHO[match[1]], read_things(f"{match[3]}token")
    made = "(action enter-battlefield) (was nil)"
    first = [f"(test (not (any-factp ((?h happened) (?f permanent)) (and (eq ?h:action enter-battlefield) (eq ?h:was nil) (< ?h:id ?event) "
             f"(eq ?h:player {var}) (eq ?f:id ?h:object) {things.query()}))))"] if match[2].startswith("one") else []
    return Trigger([reader.me(), f"(happened (id ?event) {made} (object ?e) (player {who}))", *things.pattern("e"), *first],
                   {"player": (var, ABOUT_PLAYER), **({"it": ("?e", ABOUT)} if not first else {})})


@event(rf"(?:(you) put (an?|one or more) ({COUNTER}) counters? on|(an?|one or more) ({COUNTER}) counters? (?:is|are) put on) ((?:an?|another) .+)")
def _counters_put(reader, match):
    if (match[2] or match[4]) not in ("one or more",):
        raise Unread(match[0])  # once for each counter
    by = " (by ?c)" if match[1] else ""
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action add-counters) (object ?e){by} (counters $? {match[3] or match[5]} ?put&:(> ?put 0) $?))",
                    *_seen(reader, match[6])], {"it": ("?e", ABOUT), "amount": ("?put", Amount("?about"))})


@event(r"you attack with (\w+) or more creatures")
def _attack_with(reader, match):
    return Trigger([f"(happened (id ?event) (action attack) (by ?c) (amount ?many&:(>= ?many {number(match[1])})))", reader.me(left=""),
                    "(not (happened (id ?sooner&:(< ?sooner ?event)) (action attack)))"])


@event(r"~ becomes the target of (a spell|a spell or ability)(?: an opponent controls)?")
def _targeted(reader, match):
    spell = ["(stack-item (id ?aims) (card ~nil))"] if match[1] == "a spell" else []
    return Trigger([reader.me(), f"(happened (id ?event) (action become-target) (object ?self) (source ?aims) (by {'?p&~?c' if 'opponent' in match[0] else '?p'}))", *spell],
                   {"it": ("?self", ABOUT), "caster": ("?p", ABOUT_PLAYER)})


@event(r"((?:an?|another) .+?) becomes the target of (a spell|a spell or ability)( you control| an opponent controls)?")
def _others_targeted(reader, match):
    by = {None: "?p", " you control": "?p&?c", " an opponent controls": "?p&~?c"}[match[3]]
    spell = ["(stack-item (id ?aims) (card ~nil))"] if match[2] == "a spell" else []
    return Trigger([reader.me(), f"(happened (id ?event) (action become-target) (object ?e) (source ?aims) (by {by}))", *_seen(reader, match[1]), *spell],
                   {"it": ("?e", ABOUT), "player": ("?p", ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) draws? a card except the first one (?:you|they) draw in each of (?:your|their) draw steps")
def _draws_more(reader, match):
    who, var = WHO[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action draw-card) (player {who}))",
                    f"(not (and (turn (step draw) (active {var}) (nth ?nth)) "
                    f"(not (note (name drew-in-step) (data {var} ?nth ?sooner&:(< ?sooner ?event))))))"], {"player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) loses? life for the first time (each turn|during each of (?:your|their) turns)")
def _first_loss(reader, match):
    """What was lost before this was here counts too."""
    who, var = WHO[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action lose-life) (player {who}))", *([f"(turn (active {var}))"] if "during" in match[2] else []),
                    f"(not (note (name life-lost) (data {var} ?sooner&:(< ?sooner ?event) ?)))"], {"player": (var, ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) draws? (a card|(?:your|their) (\w+) card each turn)")
def _draws(reader, match):
    who = {"you": "?c", "an opponent": "?p&~?c", "a player": "?p"}[match[1]]
    if match[3] and match[3] not in ORDINALS:
        raise Unread(match[0])
    nth = f" (nth {ORDINALS[match[3]]})" if match[3] else ""
    return Trigger([reader.me(), f"(happened (id ?event) (action draw-card) (player {who}){nth})"],
                   {"player": ("?c" if who == "?c" else "?p", ABOUT_PLAYER)})


@event(r"(you|an opponent|a player) (gains?|loses?) life")
def _life_changes(reader, match):
    who = {"you": "?c", "an opponent": "?p&~?c", "a player": "?p"}[match[1]]
    return Trigger([reader.me(), f"(happened (id ?event) (action {match[2].rstrip('s') if match[2] != 'lose' else 'lose'}-life) "
                    f"(player {who}) (amount ?much&:(> ?much 0)))"],
                   {"player": ("?c" if who == "?c" else "?p", ABOUT_PLAYER), "amount": ("?much", Amount("?about"))})


@event(r"(you|an opponent|a player) (?:cycles? or )?discards? (an?|one or more|another) (.+ )?cards?")
def _discarded(reader, match):
    """Cycling a card discards it (rule 702.29d)."""
    who, var = WHO[match[1]]
    if match[2] == "one or more":  # of one player
        who = who.replace("?p", "?p&~nil", 1)
    found = _cards_move(reader, "a" if match[2] == "another" else match[2], f"(from hand) (to graveyard) (player {who}){_printed(match[3])}",
                        player=(var, ABOUT_PLAYER))
    if match[2] == "one or more":
        found.lhs[-1] = found.lhs[-1].replace(who, var)
    return found


@event(r"(an opponent|a player) sacrifices (.+)")
def _others_sacrifice(reader, match):
    if match[2].startswith("one or more"):
        raise Unread(match[0])
    who = "?p&~?c" if "opponent" in match[1] else "?p"
    return Trigger([reader.me(left=""), "(happened (id ?event) (action sacrifice) (object ?e))",
                    f"(permanent (id ?e) (controller {who}))", *_seen(reader, match[2])], {"it": ("?e", ABOUT), "player": ("?p", ABOUT_PLAYER)})


@event(r"you sacrifice (.+)")
def _sacrificed(reader, match):
    if match[1].startswith("one or more"):
        raise Unread(match[0])
    return Trigger([reader.me(left=""), "(happened (id ?event) (action sacrifice) (object ?e))",
                    "(permanent (id ?e) (controller ?c))", *_seen(reader, match[1])], {"it": ("?e", ABOUT)})


@event(rf"one or more ({COUNTER}) counters are put on ~")
def _gets_counters(reader, match):
    return Trigger([f"(happened (id ?event) (action add-counters) (object ?self) (counters $? {match[1]} ?put&:(> ?put 0) $?))",
                    reader.me(left="")], {"it": ("?self", ABOUT), "amount": ("?put", Amount("?about"))})


@event(r"you cycle ~")
def _cycled(reader, match):
    return Trigger([f"(happened (id ?event) (action activate) (ability cycling) (card {reader.key}) (object ?self) (player ?c))"])


STEPS = {"upkeep": "upkeep", "draw step": "draw", "end step": "end", "first main phase": "main-1", "precombat main phase": "main-1",
         "postcombat main phase": "main-2", "postcombat main phases": "main-2", "main phases": "main-1|main-2",
         "combat": "begin-combat"}


@event(r"the beginning of (?:(your|each|each player's|each opponent's|the|each of your|(?:each of )?enchanted player's) "
       r"(?:(first) )?(upkeep|draw step|end step|first main phase|precombat main phase|postcombat main phases?|main phases)( each turn)?|"
       r"(combat) on (your) turn|(each) (combat))")
def _step_begins(reader, match):
    whose = match[1] or match[6] or match[7]
    step = STEPS[match[3] or "combat"]
    who = {"your": "?c", "each of your": "?c", "each opponent's": "?p&~?c"}.get(whose, "?p")
    if bool(match[2]) != bool(match[4]) or ("each of" in whose) != (match[3] or "").endswith("s"):
        raise Unread(match[0])
    nth = " (nth 1)" if match[2] else ""
    me = reader.me(" (attached-player ?p)") if "enchanted" in whose else reader.me()
    return Trigger([me, f"(happened (id ?event) (action begin-step) (step {step}) (player {who}){nth})"],
                   {"player": ("?c" if who == "?c" else "?p", ABOUT_PLAYER)})
