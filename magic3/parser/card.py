"""Reads all of a card's text and writes its rules, or says which clauses it couldn't read."""
import functools
import itertools
import re
from dataclasses import dataclass, field

from ..importer.deck import card_key
from .ability import SELF, Ability, Amount, Ref, head, rule
from .costs import MANA, cost_slots, object_cost, read_cost, symbols
from .effects import (CANT, KEYWORDS_LIST, SIZE, condition, exceptions, how_many, keyword_words, quantity, read_effects, read_kinds,
                      read_sentence)
from .things import COUNTER, NUMBER, Unread, number, read_things
from .words import (ABILITY_WORDS, CARD_TYPES, COLORS, DASH_KEYWORDS, DECK_KEYWORDS, KEYWORDS, ORDINALS, PRINTED_KEYWORDS, SPELL_TYPES, SUBTYPES)

THIS = "creature|land|artifact|enchantment|spell|permanent|card|token|[Aa]ura|[Ee]quipment|[Vv]ehicle|Spacecraft|Background|Shrine"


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
                  len(card["faces"]) > 1, "X" in (face["manaCost"] or {"symbols": ()})["symbols"],
                  "Legendary" in face["supertypes"], tuple((face["manaCost"] or {"symbols": ()})["symbols"]))


@functools.lru_cache(None)
def _parse(name, text, types, subtypes, keywords, size, two_sided, costs_x, legendary, mana_cost):
    reader = CardReader(name, types, subtypes, keywords, costs_x)
    reader.mana_cost = mana_cost
    # A word before a dash that has reminder text means something. Flavor words have none.
    reader.explained = {word.lower() for word in re.findall(r"^(?:• )?([^—\n]+) — [^\n]*\(", text, re.M)}
    problems = []
    for line in paragraphs(name, text, legendary):
        try:
            reader.read(line)
        except Unread as error:
            problems.append(str(error))
    if any(value is None and stat not in reader.sized for value, stat in zip(size, ("power", "toughness"))) and not problems:
        problems.append("power or toughness is *")
    # The engine gives a card every keyword in its data, so one it lacks rules for would be ignored without a word.
    problems += [k for k in sorted(keywords - reader.seen) if not two_sided and (k in KEYWORDS or k in PRINTED_KEYWORDS) and not problems]
    if "Room" in subtypes:
        problems.append("a Room's other door")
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
    text = re.sub(r"\n(?=[•+] )", " ", text)
    return [line.strip() for line in text.split("\n") if line.strip()]


def short_names(name):
    """What the text of a legend may call it: "Boro", or "Ensign Chekov" for Ensign Pavel Chekov."""
    first = name.split(",")[0]
    words = first.split()
    found = [first, re.split(r" (?:of|the|from|and|in|at) ", first)[0], f"{words[0]} {words[-1]}", words[-1], words[0]]
    return [one for one in found if one[0].isupper() and one not in ("The", "A", "An") and one not in SUBTYPES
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
        self.out, self.facts, self.seen, self.count = [], [], set(), 0
        self.spell = None
        self.explained = set()
        self.sized = set()  # which of power and toughness an ability sets
        self.mana_cost = ()
        self.escalate = None
        self.creature_at = None  # which rule makes a Spacecraft a creature

    def name(self):
        self.count += 1
        return f"{self.key}-{self.count}"

    unique = name

    def fact(self, kind, text):
        self.facts.append(f"({kind} (card {self.key}){' ' if text else ''}{text})")

    def me(self, slots="", left=" (left FALSE)"):
        """A pattern for this permanent, as ?self."""
        return f"(permanent (id ?self) (card {self.key}) (controller ?c){slots}{left})"

    def write(self, lhs, rhs, salience=0):
        self.out.append(rule(self.name(), lhs, rhs, salience))

    # --- One paragraph ---

    def read(self, line):
        if '"' in line:
            if self.granted_mana(line):
                return
            raise Unread(line)
        line = self.unlabelled(line)
        kept = len(self.out), len(self.facts), self.count, self.spell and vars(self.spell).copy()
        for reader in (self.keyword_line, self.keyword_with_value, self.modal, self.once_only, self.trigger, self.loyalty, self.activated, self.casting,
                       self.entering,
                       self.static, self.spell_effect):
            try:
                if reader(line):
                    return
            except Unread as error:
                if reader in (self.modal, self.trigger, self.loyalty, self.activated, self.spell_effect):
                    raise Unread(self._clause(error, line)) from error
            del self.out[kept[0]:], self.facts[kept[1]:]
        raise Unread(line.rstrip("."))

    def once_only(self, line):
        """Exhaust, and power-up, which also costs less by its mana cost on the turn it enters."""
        match = re.match(rf"(Exhaust|Power-up) — ({MANA}): ", line)
        if not match or match[1].lower() not in self.keywords:
            return False
        name, cost = self.name(), symbols(match[2])
        self.ability_body(name, line[match.end():], itself=True)
        self.out.append(rule(f"{name}-used", [f"(happened (action activate) (ability {name}) (object ?self))"],
                             [f"(assert (note (name used-up) (source ?self) (data {name})))"]))
        unused, new = f"(not (note (name used-up) (source ?self) (data {name})))", "(note (name this-turn) (data new ?self))"
        slots = f"(action activate) (ability {name})"
        if match[1] == "Exhaust":
            self.offer(name, f"{slots} (cost {cost})", [unused])
        else:
            self.offer(name, f"{slots} (cost {cost})", [unused, f"(not {new})"])
            self.offer(f"{name}-new", f"{slots} (cost {reduced(cost.split(), self.mana_cost)})", [unused, new])
        return True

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
        if all(w in KEYWORDS or w in PRINTED_KEYWORDS or w in DECK_KEYWORDS for w in words) and len(set(words)) == len(words):
            if missing := [p for p, w in zip(parts, words) if w not in DECK_KEYWORDS and w not in self.keywords]:
                raise Unread(", ".join(missing))
            self.seen.update(words)
            return True
        return any(self.keyword_with_value(part) for part in [line]) or (
            len(parts) > 1 and all(self.keyword_line(p) for p in parts))

    def keyword_with_value(self, line):
        if match := re.fullmatch(r"Ward \{(\d+)\}", line, re.I):
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords ward-{match[1]}")
        elif match := re.fullmatch(r"Protection from (white|blue|black|red|green)(?: and from (white|blue|black|red|green))?", line, re.I):
            words = " ".join(f"protection-from-{COLORS[c.lower()]}" for c in match.groups() if c)
            self.lasting([self.me(" (timestamp ?t)")], "?self", f"layer 6 add-keywords {words}")
        elif match := re.fullmatch(rf"Equip ({MANA})", line, re.I):
            self.fact("equip", f"(cost {symbols(match[1])})")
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
        elif match := re.fullmatch(rf"Beam me up ({MANA})", line, re.I):
            self.fact("graveyard-cast", f"(name beam-me-up) (cost {symbols(match[1])}) "
                      f"(pay-with {object_cost(self, 'return', 'a', 'creature you control to its owner' + chr(39) + 's hand')})")
        elif match := re.fullmatch(rf"Evoke ({MANA})", line, re.I):
            self.fact("cast-option", f"(name evoke) (cost {symbols(match[1])}) (instead TRUE)")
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
            self.spell.name = f"{self.key}-spell"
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
            self.fact("cast-option", "(name free) (instead TRUE)")
            negated = f"(not (and {' '.join(pattern)}))" if len(pattern) > 1 else f"(not {pattern[0]})"
            self.write([f"?action <- (action (action cast) (card {self.key}) (player ?c) (paid free))", negated], ["(retract ?action)"])
        else:
            return False
        return True

    def additional_cost(self, text):
        """One that must be paid, or a choice of two, each offered as a cast-option in place of casting it plainly."""
        choices = re.split(r" or (?=pay |discard |sacrifice |exile |tap |return |blight )", text)
        costs = [read_cost(self, choice) for choice in choices]
        if any(set(cost) - {"cost", "pay-with"} for cost in costs) or len(costs) > 2:
            raise Unread(text)
        if len(costs) == 1:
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
        match = re.fullmatch(rf"((?:{MANA}|Sacrifice|Discard|Tap|Pay|Return|Exile|Put|Remove|[A-Z])[^:.]*): (.+)", line)
        if not match:
            return False
        limits, text = [], match[2]
        less = None
        if cheaper := re.fullmatch(r"(.+?\.) This ability costs \{1\} less to activate for each ([^.]+)\.?", text):
            text, less = cheaper[1], how_many(Ability(self.key, "x", [], []), cheaper[2])
        while found := re.fullmatch(r"(.+?\.) (Activate only [^.]+)\.?", text):
            limits += re.split(r" and only (?=once|if)", found[2])
            text = found[1]
        limits = [limit if limit.startswith("Activate") else f"Activate only {limit}" for limit in limits]
        extra, lhs, once = "", [], False
        for limit in limits:
            if limit == "Activate only as a sorcery":
                extra = " (speed sorcery)"
            elif limit == "Activate only during your turn":
                lhs.append("(turn (active ?c))")
            elif limit == "Activate only once each turn":
                once = True
            elif found := re.fullmatch(r"Activate only if (.+)", limit):
                lhs += condition(None, self.any_land(found[1]))
            else:
                raise Unread(limit)
        if self.is_spell:
            raise Unread(line)
        cost = read_cost(self, match[1])
        buried = "exile" in cost or re.search(r"(?:return|put) ~ from your graveyard", text, re.I)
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
        if buried and set(cost) - {"cost", "pay-with", "exile"}:
            raise Unread(line)
        if once:
            lhs.append(f"(not (note (name used-this-turn) (source ?self) (data {name})))")
            self.out.append(rule(f"{name}-used", [
                f"(happened (action activate) (ability {name}) (object ?self))"],
                [f"(assert (note (name used-this-turn) (source ?self) (data {name}) (duration turn)))"]))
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

    def mana_ability(self, cost, text, lhs, limited, limits):
        """ "{T}: Add {G}." These don't use the stack (rule 605.1a)."""
        only = ""
        if found := re.fullmatch(r"(Add [^.]+)\. (Spend this mana only [^.]+)", text):
            text, only = found[1], self.only_for(found[2])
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
        match = re.fullmatch(r"Add ((?:\{[WUBRGC]\})+(?:(?:, or |, | or )(?:\{[WUBRGC]\})+)*|one mana of any color|"
                             r"(?:\{[WUBRGC]\} or )?one mana of the chosen color|one mana of any color in your commander's color identity|(?:two|three|four|five) mana of any one color|"
                             r"(?:two|three) mana in any combination of (?:colors|\{\w\} and/or \{\w\}))"
                             r"(?: for each (.+)| if (.+))?(?:\. ~ deals ([12]) damage to you)?", text)
        if not match:
            if re.match(r"Add ", text):
                raise Unread(text)
            return False
        if limited or match[3] or set(cost) - {"tap", "cost", "sacrifice", "pay-with"}:
            raise Unread(text)
        after = {"1": "pain", "2": "pain-2"}.get(match[4])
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
        slots = "".join(f" ({k} {v})" for k, v in cost.items() if v) + (f" (ability {after})" if after else "")
        name = self.name()
        if "commander" in match[1]:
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
        elif not lhs and set(cost) <= {"tap", "cost"} and "tap" in cost:
            self.fact("taps-for", f"(mana {' '.join(adds)})" + (f" (cost {cost['cost']})" if cost.get("cost") else "")
                      + (f" (ability {after})" if after else ""))
        else:
            self.offer(name, f"(action mana){slots} (adds {' '.join(adds)})", lhs)
        return True

    # --- Modes ---

    def modal(self, line):
        if self.is_spell and re.match(r"(Spree|Tiered) [+•] ", line):
            return self.priced_modes(line)
        if match := re.match(r"Choose one\. If ~ was (kicked|cast using teamwork), choose both instead\. • ", line):
            self.both_modes("kicker" if match[1] == "kicked" else "teamwork", line[match.end():])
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
        n = next((n for n, fact in enumerate(self.facts) if fact.startswith("(cast-option") and f"(name {option})" in fact), None)
        if n is None or text.count("• ") != 1:
            raise Unread("choose both instead")
        self.facts[n] = self.facts[n][:-1] + " (least 2) (most 2))"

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
        texts = [self.unlabelled(t.strip()).rstrip(".") for t in text.split("• ")]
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

    def trigger(self, line):
        match = re.match(r"(When|Whenever|At) ", line)
        if not match:
            return False
        once = False
        if line.endswith(" This ability triggers only once each turn."):
            line, once = line[:-len(" This ability triggers only once each turn.")], True
        for comma in re.finditer(", ", line):
            try:
                found = self.events(line[match.end():comma.start()])
            except Unread:
                continue
            text, needs = line[comma.end():], []
            name = self.name()
            if condition_text := re.match(r"if (.+?), ", text):
                if not re.search(r"\b(?:it|its|that|they)\b", condition_text[1]) or condition_text[1] == "you cast it":
                    # It is checked as it triggers and again as it resolves (rule 603.4).
                    needs = condition(None, condition_text[1])
                    if condition_text[1] == "you cast it":
                        text = text[condition_text.end():]  # which can't change
                    elif condition_text[1].startswith("~ ") and "it" not in found[0].event:  # what "it" then means
                        text = re.sub(r"^(if .+?, )it ", r"\1~ ", text)
            if self.is_spell and "cycling" not in " ".join(found[0].lhs):
                raise Unread(line)
            x = None
            if self.costs_x and all(re.search(r"enter-battlefield\) \(object \?self\)", one.lhs[0]) for one in found):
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
                self.out.append(rule(f"{name}-trigger" + (f"-{n}" if n > 1 else ""), lhs, [
                    *rhs, f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (event ?event){about}))"]))
            return True
        raise Unread(line.split(", ")[0])

    def events(self, text):
        """The event a trigger waits for, or two: "~ enters or dies", "~ enters and whenever you cast a spell"."""
        try:
            return [self.event(text)]
        except Unread:
            pass
        for joint in re.finditer(r" (?:and (?:when|whenever|at)|or(?: when| whenever)?) ", text):
            first, second = text[:joint.start()], text[joint.end():]
            who = re.match(r"(.+?) (?:enters?|attacks?|dies|deals?|becomes|blocks|leaves)\b", first)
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
        if match := re.fullmatch(r"You may have ~ enter as a copy of (?:any|an?) (.+?)(?:, except (.+))?", line):
            things = read_things(match[1])
            name = self.name()
            self.fact("enters-as-copy", f"(picks {name}){exceptions((match[2] or '').replace('~', 'it'))}")
            self.write([f"(picking (id ?id) (ability {name}) (controller ?c) (source ?self))", *things.pattern("p")],
                       ["(assert (may-pick (for ?id) (object ?p)))"])
            return True
        if match := re.fullmatch(r"(.+?) (your opponents control )?enter(?: the battlefield)? tapped(?: and don't untap.*)?", line):
            if "untap" not in line and not line.startswith("~"):
                things = read_things(match[1])
                slots = set(re.findall(r"\{([\w-]+)\}", " ".join(things.tests)))
                if things.kind != "permanent" or slots - {"types"} or not match[2]:
                    raise Unread(line)
                test = " ".join(things.tests).replace("{types}", "?types")
                self.write([self.me(), "(entering (line ?line) (controller ~?c) (types $?types))", *([f"(test {test})"] if test else [])],
                           ["(propose-tapped ?line)"])
                return True
        arriving = f"(entering (line ?line) (object ?self) (card {self.key}) (controller ?c))"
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
        elif match := re.fullmatch(rf"~ enters with ({NUMBER}|X) (?:additional )?({COUNTER}) counters? on it(?: for each (.+))?", line):
            x = "?x" if match[1] == "X" and self.costs_x else str(number(match[1]))
            if match[3]:
                x = f"(* {x} {how_many(Ability(self.key, 'x', [], []), match[3]).expr})"
            slot = " (x ?x&~nil)" if "?x" in x else ""
            self.write([arriving[:-1] + slot + ")"], [
                f"(if (> {x} 0) then (assert (proposal (line ?line) (rule enters-with-counters) (counters {match[2]} {x}))))"])
        else:
            return False
        return True

    @staticmethod
    def any_land(text):
        """ "you control a Plains or an Island" -> "you control a Plains or Island"."""
        return re.sub(r"\b(or) an? ", r"\1 ", text)

    # --- Static abilities ---

    def lasting(self, logical, affects, operations, extra=""):
        self.write([f"(logical {(chr(10) + '            ').join(logical)})"],
                   [f"(assert (effect (source ?self) (timestamp ?t) (duration source) (affects {affects}){extra}",
                    f"                (operations {operations})))"])

    def static(self, line):
        if self.is_spell:
            return False
        lines = re.split(r"\. (?=[A-Z~])", line.rstrip("."))
        for one in lines:
            self.static_sentence(one)
        return True

    def static_sentence(self, line):
        needs = []
        if match := re.fullmatch(r"As long as (.+?), (.+)", line):
            needs, line = condition(None, match[1], lasting=True), match[2]
        elif match := re.fullmatch(r"(.+) as long as (.+)", line):
            needs, line = condition(None, match[2], lasting=True), match[1]
        elif match := re.fullmatch(r"During your turn, (.+)", line):
            needs, line = ["(turn (active ?c))"], match[1]
        if self.attack_cost(line, needs) or self.changes_what_happens(line, needs) or self.changes_costs(line, needs) or self.permits(line, needs) or self.kinds(line, needs):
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
        if re.fullmatch(r"~ attacks each combat if able", line):
            return self.lasting([self.me(" (timestamp ?t)"), *needs], "?self", "layer 6 add-keywords attacks-if-able")
        if re.fullmatch(r"Prevent all damage that would be dealt to ~", line) and not needs:
            return self.write([self.me(), "?line <- (todo (action damage) (object ?self))"], ["(retract ?line)"])
        if match := re.fullmatch(r"(Enchanted|Equipped) (?:creature|permanent|artifact|land) (.+)", line):
            return self.on_host(match[2], needs)
        subject, operations, each = self.gives(line)
        if subject in ("~", "it"):
            logical, affects = [self.me(" (timestamp ?t)"), *needs], "?self"
        else:
            things = read_things(re.sub(r"^(?:Each|All) ", "", subject, flags=re.I))
            if things.kind != "permanent" or not re.match(r"(?:Each|All) ", subject) and not self.plural(subject):
                raise Unread(line)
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
        if each:
            things = read_things(each)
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

    def attack_cost(self, line, needs):
        """ "Creatures can't attack you unless their controller pays {2} for each of them"."""
        match = re.fullmatch(rf"Creatures can't attack you( or planeswalkers you control)? unless their controller pays ({MANA}) for each "
                             r"(?:creature they control that's attacking you(?: or a planeswalker you control)?|of those creatures)"
                             r"(?:, where X is (.+))?", line)
        if not match:
            return False
        cost, counted = symbols(match[2]), []
        if ("X" in cost.split()) != bool(match[3]):
            raise Unread(line)
        if match[3]:
            many = quantity(Ability(self.key, "x", [], []), match[3])
            cost, counted = " ".join(many.expr if s == "X" else s for s in cost.split()), many.lhs
        for what in ("nil", "?attacked&~nil") if match[1] else ("nil",):
            self.write([f"(action (action attack) (id ?option) (defender ?c) (attacked {what}))", self.me(), *needs, *counted,
                        *(["(permanent (id ?attacked) (types $? Planeswalker $?))"] if what != "nil" else [])],
                       [f"(assert (attack-cost (option ?option) (source ?self) (cost {cost})))"])
        return True

    def changes_what_happens(self, line, needs):
        """Replacement effects that add to what would happen: counters, tokens, damage and life."""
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
                        r"(?:it creates )?twice that many of those tokens(?: are created)? instead", line) and not needs:
            self.write([self.me(), "(todo (id ?line) (action create-token) (player ?c) (count ?n))"],
                       [f"(assert (proposal (line ?line) (rule {self.key}) (source ?self) (changes count (* 2 (if (integerp ?n) then ?n else 1)))))"])
            return True
        if match := re.fullmatch(r"If an? (\w+ )?source you control would deal (noncombat )?damage to (an opponent|a permanent or player)"
                                 r"( or a permanent an opponent controls)?, it deals (double|triple|that much) (?:that )?damage"
                                 r"(?: plus (\d+))?(?: to that permanent or player)? instead", line):
            color, calm, to, also, times, plus = match.groups()
            if needs or (times == "that much") != bool(plus) or color and color.strip() not in COLORS or (to == "an opponent") and not also:
                raise Unread(line)
            amount = f"(+ ?n {plus})" if plus else f"(* {2 if times == 'double' else 3} ?n)"
            tests = ["(eq (controller-of ?source) ?c)"]
            if to == "an opponent":
                tests.append("(if (eq ?o nil) then (neq ?hit ?c) else (neq (controller-of ?o) ?c))")
            if color:
                tests.append(f"(any-factp ((?f permanent stack-item)) (and (eq ?f:id ?source) (member$ {COLORS[color.strip()]} ?f:colors)))")
            self.write([self.me(), "(todo (id ?line) (action damage) (source ?source) (object ?o) (player ?hit) (amount ?n&:(> ?n 0))"
                        + (" (combat ~TRUE)" if calm else "") + ")", f"(test (and {' '.join(tests)}))" if len(tests) > 1 else f"(test {tests[0]})"],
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

    def changes_costs(self, line, needs):
        """ "Artifact spells you cast cost {1} less to cast." """
        match = re.fullmatch(r"(?:(Each )?(.+? )?[Ss]pells?)( of the chosen type)?(?: (you|your opponents) casts?)?( .+)? costs? \{(\d+)\} (less|more) to cast", line)
        if not match:
            return False
        _, kind, chosen, who, after, many, how = match.groups()
        things = read_things(f"{(kind or '')}spell{chosen or ''}{after or ''}")
        tests = [test for test in things.tests if test != "(neq {card} nil)"]
        if things.kind != "stack-item" or set(re.findall(r"\{([\w-]+)\}", " ".join(tests))) - {
                "types", "subtypes", "supertypes", "colors", "mana-value"}:
            raise Unread(line)
        things.tests = tests
        pattern = things.pattern("e")
        player = {"you": "?c", "your opponents": "?p&~?c", None: "?p"}[who]
        pattern[0] = pattern[0].replace("(stack-item (id ?e)", f"(action (action cast) (object ?e) (card ?card) (player {player})")
        self.write([self.me(), *needs, *pattern], [
            f"(assert (cost-change (player {player.split('&')[0]}) (object ?e) (card ?card) (source ?self) (amount {'-' if how == 'less' else ''}{many})))"])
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
        match = re.fullmatch(r"(~|Each .+?|.+?) (?:is an?|are) (.+?) in addition to (?:its|their) other (?:land |creature |card )?types", line)
        if not match:
            return False
        if match[1] == "~" and re.fullmatch(r"the chosen type", match[2]):
            raise Unread(line)
        colors, types, subtypes = read_kinds(match[2])
        if colors:
            raise Unread(line)
        change = "layer 4" + (f" add-types {' '.join(types)}" if types else "") + (f" add-subtypes {' '.join(subtypes)}" if subtypes else "")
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
        if match := re.fullmatch(rf"(.+?) (?:has|have) ({KEYWORDS_LIST})", text, re.I):
            return match[1], f"layer 6 add-keywords {' '.join(keyword_words(match[2]))}", None
        if match := re.fullmatch(rf"(.+?) can't ({'|'.join(sorted(CANT, key=len, reverse=True))})", text, re.I):
            return match[1], f"layer 6 add-keywords {' '.join(CANT[match[2]])}", None
        if match := re.fullmatch(r"(.+?) loses? all abilities", text, re.I):
            return match[1], "layer 6 lose-all TRUE", None
        raise Unread(text)

    def on_host(self, text, needs):
        """What an Aura or Equipment does to the permanent it is on."""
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


@event(r"(.+?) enters?(?: the battlefield)?( or attacks)?( under your control)?")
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
    return Trigger(["(happened (id ?event) (action enter-battlefield) (object ?e))", reader.me(left=""), *_seen(reader, text)],
                   {"it": ("?e", ABOUT)})


@event(r"(.+?) (dies|die|is put into a graveyard from the battlefield|leaves the battlefield)")
def _dies(reader, match):
    where = "" if "leaves" in match[2] else " (to graveyard)"
    text = match[1]
    if match[2] == "die" or text.startswith("one or more"):
        raise Unread(match[0])
    if text in ("equipped creature", "enchanted creature"):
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
        raise Unread(match[0])
    return Trigger([f"(happened (id ?event) (action attack) (object ?e){alone})", reader.me(left=""), *_seen(reader, match[1])],
                   {"it": ("?e", ABOUT)})


@event(r"~ (blocks|becomes blocked|becomes tapped|becomes untapped)")
def _own_state(reader, match):
    if match[1] == "becomes blocked":
        raise Unread(match[0])
    action = {"blocks": "block", "becomes tapped": "tap", "becomes untapped": "untap"}[match[1]]
    return Trigger([f"(happened (id ?event) (action {action}) (object ?self))", reader.me(left="")], {"it": ("?self", ABOUT)})


@event(r"(.+?) deals? (combat )?damage to (a player|an opponent|a player or planeswalker)")
def _hits(reader, match):
    text, combat = match[1], " (combat TRUE)" if match[2] else ""
    if "planeswalker" in match[3]:
        raise Unread(match[0])
    who = "?hit&~nil" + ("&~?c" if match[3] == "an opponent" else "")
    if text.startswith("one or more"):  # once for each player they hit together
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
    return Trigger([reader.me(left=""), f"(happened (id ?event) (action damage){combat} (source {source}) (player {who}) (amount ?much))",
                    *seen], remembers)


@event(r"~ is dealt damage")
def _is_hurt(reader, match):
    return Trigger(["(happened (id ?event) (action damage) (object ?self) (amount ?much))", reader.me(left="")],
                   {"it": ("?self", ABOUT), "amount": ("?much", Amount("?about"))})


@event(r"(you|an opponent|a player) casts? (or copy |or copies )?(an?|(?:your|their) (\w+)) (.*?)spells?( with .+?| that .+?)??"
       r"( each turn| during (?:an opponent's|your) turn)?")
def _casts(reader, match):
    who = {"you": "?c", "an opponent": "?p&~?c", "a player": "?p"}[match[1]]
    var = "?c" if who == "?c" else "?p"
    copies, nth, kind, limit, when = match[2], match[4], match[5], match[6], match[7] or ""
    things = read_things(f"{kind}spell{limit or ''}".strip())
    extra = []
    if nth:
        if nth not in ORDINALS or when != " each turn" or kind or limit or copies:
            raise Unread(match[0])
        extra = [f"(player (id {var}) (spells {ORDINALS[nth]}))"]
    elif when == " each turn":
        raise Unread(match[0])
    elif when:
        extra = ["(turn (active ?c))" if "your" in when else "(turn (active ~?c))"]
    return Trigger([reader.me(), f"(happened (id ?event) (action cast{'|copy' if copies else ''}) (player {who}) (object ?e))",
                    *things.pattern("e"), *extra],
                   {"it": ("?e", Ref("?about", kind="stack-item")), "player": (var, ABOUT_PLAYER)})


@event(r"you cast ~")
def _cast_itself(reader, match):
    return Trigger([f"(happened (id ?event) (action cast) (object ?self) (card {reader.key}) (player ?c))"],
                   {"it": ("?self", Ref("?about", kind="stack-item"))})


@event(r"you (scry|surveil|scry or surveil)")
def _scries(reader, match):
    return Trigger([reader.me(), f"(happened (id ?event) (action {match[1].replace(' or ', '|')}) (player ?c))"])


@event(r"(a|one or more) (?:(.+) )?cards? leaves? your graveyard")
def _leaves_graveyard(reader, match):
    if match[2]:
        raise Unread(match[0])
    first = ["(not (happened (id ?sooner&:(< ?sooner ?event)) (from graveyard) (player ?c)))"] if match[1] != "a" else []
    return Trigger([reader.me(left=""), "(happened (id ?event) (from graveyard) (player ?c))", *first])


@event(r"you attack with (\w+) or more creatures")
def _attack_with(reader, match):
    return Trigger([f"(happened (id ?event) (action attack) (by ?c) (amount ?many&:(>= ?many {number(match[1])})))", reader.me(left=""),
                    "(not (happened (id ?sooner&:(< ?sooner ?event)) (action attack)))"])


@event(r"~ becomes the target of a spell or ability(?: an opponent controls)?")
def _targeted(reader, match):
    return Trigger([reader.me(), f"(happened (id ?event) (action become-target) (object ?self) (by {'?p&~?c' if 'opponent' in match[0] else '?p'}))"],
                   {"it": ("?self", ABOUT)})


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


@event(r"you discard a card")
def _discarded(reader, match):
    return Trigger([reader.me(), "(happened (id ?event) (action move) (from hand) (to graveyard) (player ?c))"])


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
         "combat": "begin-combat"}


@event(r"the beginning of (?:(your|each|each player's|each opponent's|the) (upkeep|draw step|end step|first main phase|"
       r"precombat main phase)|(combat) on (your) turn|(each) (combat))")
def _step_begins(reader, match):
    whose = match[1] or match[4] or match[5]
    step = STEPS[match[2] or "combat"]
    who = {"your": "?c", "each opponent's": "?p&~?c"}.get(whose, "?p")
    return Trigger([reader.me(), f"(happened (id ?event) (action begin-step) (step {step}) (player {who}))"],
                   {"player": ("?c" if who == "?c" else "?p", ABOUT_PLAYER)})
