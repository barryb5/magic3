"""Reads what spells and abilities do: "Destroy target creature. Its controller draws a card."

Each pattern below must match a whole sentence, or a whole part of one joined by "and" or "then". A pattern that matches may
still turn a sentence down by raising Unread, and then the next is tried.
"""
import re
from dataclasses import replace

from ..importer.deck import card_key
from .ability import SELF, YOU, Ability, Amount, Ref, rule
from .costs import MANA, cost_slots, read_cost, symbols
from .things import COUNTER, KEYWORD, NUMBER, Things, Unread, number, read_things, watchable
from .words import CARD_TYPES, COLORS, PRINTED_KEYWORDS, ROLES, SPELL_TYPES, SUBTYPES, SUPERTYPES

EFFECTS = []
LONG = []  # patterns for instructions that take several sentences
N = rf"(?:{NUMBER}|X)"
WHO = (r"(?:you|defending player|target (?:player|opponent)|each (?:player|opponent|other player)|that player|they|its controller|its owner|"
       r"(?:enchanted|equipped) creature's controller|that (?:creature|permanent|spell|artifact|land)'s (?:controller|owner)|that spell or ability's controller)")
COLOR = "white|blue|black|red|green"
LANDS = {"Plains", "Island", "Swamp", "Mountain", "Forest"}


def effect(pattern):
    """The function gets the ability and the match. Patterns are tried in the order written."""
    def keep(fn):
        EFFECTS.append((re.compile(pattern, re.I), fn))
        return fn
    return keep


def long_effect(pattern):
    """The same for an instruction of several sentences, such as looking at cards and then saying where they go."""
    def keep(fn):
        LONG.append((re.compile(rf"(?:Then )?{pattern}(?:\.\s+|\.?$)", re.I), fn))
        return fn
    return keep


# --- Sentences ---

def read_effects(ability, text):
    """Reads one or more sentences. Raises Unread with the first that can't be read."""
    text = re.sub(r"\b(each of )?your opponents(?= (?:each )?(?:lose|discard|sacrifice|mill|draw)s?\b)", "each opponent", text, flags=re.I)
    text = re.sub(r"(half that creature's toughness)\. Round (up|down) each time", r"\1, rounded \2", text)
    while text := text.strip():
        for pattern, fn in LONG:
            if (match := pattern.match(text)) and _carefully(ability, fn, match):
                text = text[match.end():]
                break
        else:
            sentence, _, text = _first_sentence(text)
            read_sentence(ability, sentence)


def _first_sentence(text):
    match = re.search(r"\.\s+(?!(?:If|When) (?:you do(?:n't)?|they don't|th(?:at|e) player doesn't), )", text)
    return (text[:match.start()], ".", text[match.end():]) if match else (text.rstrip("."), "", "")


def read_sentence(ability, sentence):
    if not _attempt(ability, re.sub(r"^Then,? (?=[a-z~])", "", sentence)):
        raise Unread(sentence)


def _carefully(ability, fn, match):
    """Runs this, or undoes what it did if it can't read the text."""
    saved = _save(ability)
    try:
        fn(ability, match)
        return True
    except Unread:
        _restore(ability, saved)
        return False


def _attempt(ability, text):
    """Reads this as a whole, or else as two parts, the first as long as possible."""
    if _whole(ability, text):
        return True
    for joint in (r", then |, and then | then ", r", and |, | and "):
        for match in reversed(list(re.finditer(joint, text))):
            first, second = text[:match.start()], text[match.end():]
            saved = _save(ability)
            if _attempt(ability, first):
                # "Target player draws a card and loses 1 life" leaves out who loses it. "Draw a card and lose 1 life" doesn't.
                if any(_attempt(ability, f"{who} {second}") for who in _subject(first)):
                    return True
                if not THIRD_PERSON.match(second) and _attempt(ability, second):
                    return True
            _restore(ability, saved)
    return False


THIRD_PERSON = re.compile(r"(draw|lose|gain|discard|mill|sacrifice|create|scrie|surveil|return|put|searche|shuffle|exile)s\b", re.I)


def _subject(text):
    """Who the first part was about, for a second part that leaves it out."""
    match = re.match(rf"({WHO}) ", text, re.I)
    if not match or match[1].lower() == "you":
        return []
    return ["that player"] if match[1].lower().startswith("target") else [match[1]]


def _whole(ability, text):
    for pattern, fn in EFFECTS:
        if (match := pattern.fullmatch(text)) and _carefully(ability, fn, match):
            return True
    return False


def _save(ability):
    plain = {k: (dict(v) if isinstance(v, dict) else v) for k, v in vars(ability).items() if not hasattr(v, "__next__")}
    return plain, len(ability.out), len(ability.facts)


def _restore(ability, saved):
    plain, rules, facts = saved
    vars(ability).update({k: (dict(v) if isinstance(v, dict) else v) for k, v in plain.items()})
    del ability.out[rules:], ability.facts[facts:]


# --- Amounts ---

def amount(ability, text):
    """ "two", "X", "that many" or "twice X"."""
    text = text.lower()
    if text == "x":
        if ability.x is None:
            raise Unread("X without a value")
        return ability.x
    if text in ("that many", "that much"):
        if ability.amount is not None:
            return ability.amount
        return ability.remember("amount")
    if text.startswith("twice "):
        return amount(ability, text[6:]).times(2)
    return Amount(str(number(text)))


DAMAGED = "(find-all-facts ((?f did)) (eq ?f:action damage))"


def quantity(ability, text):
    """What follows "equal to" or "where X is": "the number of creatures you control", "its power"."""
    if match := re.fullmatch(r"twice (.+)", text, re.I):
        return quantity(ability, match[1]).times(2)
    if match := re.fullmatch(rf"({NUMBER}) plus (.+)", text, re.I):
        base = quantity(ability, match[2])
        return Amount(f"(+ {number(match[1])} {base.expr})", base.lhs, base.reads)
    if (match := re.fullmatch(r"(.+) you controlled as you cast ~", text, re.I)) and ability.spell:
        value, name = quantity(ability, f"{match[1]} you control"), ability.new_name()
        ability.out.append(rule(name, [f"(happened (action cast) (card {ability.card}) (object ?spell) (player ?c))", *value.lhs],
                                [f"(assert (note (name {name}) (data ?spell {value.expr}) (duration turn)))"]))
        return Amount("?then", [f"(note (name {name}) (data ?spell ?then))"], settled=True)
    if match := re.fullmatch(r"(.+) plus (one|two|1|2)", text, re.I):
        base = quantity(ability, match[1])
        return Amount(f"(+ {number(match[2])} {base.expr})", base.lhs, base.reads)
    if match := re.fullmatch(r"the number of (.+) you've sacrificed this turn", text, re.I):
        name = ability.new_name()
        ability.out.append(rule(name, ["(happened (action sacrifice) (object ?gone))", "(permanent (id ?gone) (controller ?p))",
                                       *(p.replace(" (left FALSE)", "") for p in read_things(match[1]).pattern("gone"))],
                                [f"(assert (note (name {name}) (player ?p) (data ?gone) (duration turn)))"]))
        return Amount(f"(length$ (find-all-facts ((?f note)) (and (eq ?f:name {name}) (eq ?f:player ?c))))", [], True, settled=True)
    if match := re.fullmatch(r"the number of (.+)", text, re.I):
        return how_many(ability, match[1])
    if match := re.fullmatch(r"(its|~'s|that (?:creature|permanent|card|spell|artifact)'s|the sacrificed creature's) (power|toughness|mana value)", text, re.I):
        kept = exiled(ability.exiled) if ability.exiled and match[1].lower() == "that card's" and ability.it and ability.it.kind != "zone-card" else None  # in exile
        whose = SELF if match[1] == "~'s" else paid_with(ability) if "sacrificed" in match[1] else kept or pronoun(ability)
        if whose.plural:
            raise Unread(text)
        if "sacrificed" in match[1]:
            ability.it = whose
        slot = match[2].lower().replace(" ", "-")
        var = f"?{ability.var()}-{slot}"
        return Amount(f"(max 0 {var})", ability.about_ref(whose, slot, var), reads=whose.var not in ability.removed)
    if match := re.fullmatch(r"(target .+?)'s (power|toughness|mana value)", text, re.I):
        whose, slot = on_battlefield(what(ability, match[1])), match[2].lower().replace(" ", "-")
        var = f"?{ability.var()}-{slot}"
        return Amount(f"(max 0 {var})", ability.about_ref(whose, slot, var), reads=True)
    if re.fullmatch(r"the amount of mana spent to cast ~", text, re.I) and not ability.spell:
        return Amount("?spent", ["(permanent (id ?self) (spent ?spent))"])
    if re.fullmatch(r"the amount of mana spent to cast that spell", text, re.I):
        if "it" not in ability.event:  # a spell that this may have countered already
            ref = pronoun(ability)
            if ref.kind != "stack-item":
                raise Unread(text)
            return Amount("?spent", [*ref.lhs, f"(stack-item (id ?counted&:(eq ?counted {ref.var})) (spent ?spent))"], True)
        ref = that_spell(ability)
        return Amount("?spent", [*ref.lhs, f"(stack-item (id {ref.var}) (spent ?spent))"], True)
    if re.fullmatch(r"the life (?:they|that player) lost this turn", text, re.I):
        player = who(ability, "they")
        return Amount(f"(life-lost {player.var})", player.lhs, True)
    if match := re.fullmatch(rf"your devotion to {DEVOTION}", text, re.I):
        return Amount(f"(counter-count {devoted(match)} ?devotion)", ["(player (id ?c) (devotion $?devotion))"], True)
    if re.fullmatch(r"the total mana value of other spells you've cast this turn", text, re.I) and ability.spell:
        ability.out.append(rule(ability.new_name(), ["(happened (action cast) (object ?spell) (player ?p))", "(stack-item (id ?spell) (mana-value ?value))"],
                                ["(assert (note (name cast-value) (player ?p) (data ?spell ?value) (duration turn)))"]))
        return Amount("(values-cast ?c ?spell)", [], True)
    if re.fullmatch(r"the total mana value of those cards", text, re.I) and ability.milled:
        ability.waiting = True
        return Amount("(total-of (cards-milled) mana-value)", [], True)
    if match := re.fullmatch(r"the total (power|toughness|mana value) of (.+)", text, re.I):
        things = read_things(match[2])
        return Amount(f"(total-of (find-all-facts ((?f {things.kind})) {things.query()}) {match[1].replace(' ', '-')})", [], True)
    if re.fullmatch(r"the number of colors among permanents you control", text, re.I):
        return Amount("(length$ (colors-of ?c))", [], True)
    if re.fullmatch(r"the life lost this way", text, re.I):
        ability.waiting = True
        return Amount("(done-this-way lose-life)", [], True)
    if re.fullmatch(r"(?:that excess damage|the amount of excess damage dealt this way)", text, re.I):
        return Amount(f"(total-of {DAMAGED} excess)", [], True)
    if re.fullmatch(r"your speed", text, re.I):
        return Amount("?speed", ["(player (id ?c) (speed ?speed))"], True)
    if match := re.fullmatch(r"your life total", text, re.I):
        return Amount("?life", ["(player (id ?c) (life ?life))"], True)
    if match := re.fullmatch(r"the greatest (power|toughness|mana value) among (.+?)( they control)?", text, re.I):
        things = read_things(match[2])
        lhs = []
        if match[3]:
            player = ability.current(ability.they)
            if player.plural:
                raise Unread(text)
            things.add(f"(eq {{controller}} {player.var})")
            lhs = player.lhs
        slot = match[1].lower().replace(" ", "-")
        return Amount(f"(greatest-of (find-all-facts ((?f {things.kind})) {things.query()}) {slot})", lhs, True)
    raise Unread(text)


def how_many(ability, text):
    """The number of these: "Elves you control", "cards in your hand", "+1/+1 counters on ~", "opponents you have"."""
    if re.fullmatch(r"cards? in your hand", text, re.I):
        return Amount("?hand", ["(player (id ?c) (hand ?hand))"], True)
    if re.fullmatch(r"experience counters? you have", text, re.I):
        return Amount("?experience", ["(player (id ?c) (experience ?experience))"], True)
    if match := re.fullmatch(rf"({COUNTER}) counters? on (~|it)", text, re.I):
        whose = SELF if match[2] == "~" else pronoun(ability)
        var = f"{ability.var()}-counters"
        return Amount(f"(counter-count {match[1]} ?{var})", ability.about_ref(whose, "counters", f"$?{var}"), True)
    if match := re.fullmatch(r"(?:(.+) )?spells? (you|they)'ve cast this turn", text, re.I):
        player = who(ability, match[2])
        if not match[1]:
            return Amount("?spells", [*player.lhs, f"(player (id {player.var}) (spells ?spells))"], True)
        if ability.name == "x":  # nobody would write the rule that counts them
            raise Unread(text)
        name = ability.new_name()
        ability.out.append(rule(name, ["(happened (id ?event) (action cast) (player ?p) (object ?e))", *read_things(f"{match[1]} spell").pattern("e")],
                                [f"(assert (note (name {name}) (data ?p ?event) (duration turn)))"]))
        return Amount(f"(length$ (find-all-facts ((?f note)) (and (eq ?f:name {name}) (eq (nth$ 1 ?f:data) {player.var}))))", player.lhs, True)
    if re.fullmatch(r"opponents? you(?:'ve)? attacked this turn", text, re.I):
        return Amount("(length$ (find-all-facts ((?f note)) (and (eq ?f:name attacked-player) (eq (nth$ 1 ?f:data) ?c))))", [], True)
    if match := re.fullmatch(r"(.+) (target (?:player|opponent)) controls", text, re.I):
        player, things = who(ability, match[2]), read_things(match[1])
        if things.kind != "permanent":
            raise Unread(text)
        things.add(f"(eq {{controller}} {player.var})")
        return Amount(things.count(), player.lhs, True)
    if match := re.fullmatch(r"(.+) they control", text, re.I):
        player, things = who(ability, "they"), read_things(match[1])
        if things.kind != "permanent":
            raise Unread(text)
        things.add(f"(eq {{controller}} {player.var})")
        return Amount(things.count(), player.lhs, True)
    if re.fullmatch(r"counters? on ~", text, re.I):
        return Amount("(all-counters ?all-counters)", ability.about_ref(SELF, "counters", "$?all-counters"), True)
    if match := re.fullmatch(r"(?:creature|permanent|artifact|enchantment|land|card)s? (destroyed|sacrificed|discarded) this way", text, re.I):
        if match[1] == "discarded" or not re.match("creature|permanent", text, re.I):
            raise Unread(text)
        ability.waiting = True  # it counts what the step before did
        return Amount(f"(times-done {match[1][:-2] if match[1] == 'destroyed' else 'sacrifice'})", [], True)
    if re.fullmatch(r"(?:colors? among permanents you control)", text, re.I):
        return Amount("(length$ (colors-of ?c))", [], True)
    if re.fullmatch(r"creatures? (?:it's|~ is) blocking", text, re.I):
        return Amount("(length$ ?blocks)", pronoun(ability).lhs + [pronoun(ability).slot("blocks", "$?blocks")], True)
    if re.fullmatch(r"unlocked doors among Rooms you control", text, re.I):
        return Amount("(length$ (doors-of ?c))", [], True)
    if re.fullmatch(r"(?:your )?opponents?(?: you have)?", text, re.I):
        return Amount("(- (length$ (find-all-facts ((?f player)) TRUE)) 1)", [], True)
    return Amount(read_things(text).count(), [], True)


def for_each(ability, text):
    """ "draw a card" for "draw a card for each creature you control", with how many times."""
    if match := re.fullmatch(r"(.+?) for each (.+)", text, re.I):
        return match[1], how_many(ability, match[2])
    return text, Amount("1")


def multiply(first, second):
    if second.expr == "1":
        return first
    expr = second.expr if first.expr == "1" else f"(* {first.expr} {second.expr})"
    return Amount(expr, first.lhs + second.lhs, first.reads or second.reads)


# --- Who and what ---

def that_spell(ability):
    """The spell a trigger was about, even if the text has mentioned something else since."""
    ref = ability.remember("it")
    if ref.kind != "stack-item":
        raise Unread("no spell here")
    return ref


def pronoun(ability):
    ref = ability.it or (ability.remember("it") if "it" in ability.event else None) or (SELF if ability.itself else None)
    return ability.current(ref)


def paid_with(ability):
    if not getattr(ability, "sacrifices", False):
        raise Unread("nothing was sacrificed")
    return Ref("?gone", ["(resolving (paid-with ?gone))"])


def who(ability, text):
    text = text.lower()
    if text == "you":
        return YOU
    if text in ("target player", "target opponent"):
        ability.they = ability.target([], player="opponent" if "opponent" in text else "any")
        return ability.they
    if text == "each player":
        ability.they = Ref("?each", ["(player (id ?each))"], "player", plural=True)
        return ability.they
    if text in ("each opponent", "each other player"):
        ability.they = Ref("?each", ["(player (id ?each&~?c))"], "player", plural=True)
        return ability.they
    if text == "defending player":  # rule 508.5
        ability.they = Ref("?defending", ["(player (id ?defending&:(eq ?defending (defending-player ?self))))"], "player")
        return ability.they
    if re.fullmatch(r"that spell(?: or ability)?'s controller", text) and "caster" in ability.event:
        ability.they = ability.remember("caster")
        return ability.they
    if text == "that player" and not ability.they and "player" not in ability.event and ability.it and ability.it.theirs:
        return who(ability, "its controller")
    if text in ("that player", "they"):
        return ability.current(ability.they or (ability.remember("player") if "player" in ability.event else None))
    if match := re.fullmatch(r"(?:its|that [a-z]+'s|(enchanted|equipped) creature's) (controller|owner)", text):
        whose = _what(ability, f"{match[1]} creature") if match[1] else pronoun(ability)
        match = re.search(r"(controller|owner)$", text)
        if whose.token:
            raise Unread(text)
        if whose.plural or whose.kind == "zone-card" and match[1] == "controller":
            raise Unread(text)
        if match[1] == "owner" and whose.kind == "stack-item":
            raise Unread(text)
        var = f"?{ability.var()}-{match[1]}"
        ability.they = Ref(var, ability.about_ref(whose, match[1], var), "player")
        return ability.they
    raise Unread(text)


def what(ability, text, main=True):
    """What an instruction acts on: "target creature", "~", "it", "all artifacts", "each creature you control"."""
    ref = _what(ability, text)
    if main:
        ability.it = ref
        ref.step = ability.step
    return ref


def _what(ability, text):
    text = re.sub(r"^each of (?=(?:up to|them|those|\w+ (?:other )?target)\b)", "", text, flags=re.I)
    if text == "~" or re.fullmatch(r"this (?:creature|permanent)", text, re.I):
        return SELF
    if re.fullmatch(r"(?:it|that (?:creature|permanent|card|land|artifact|token|enchantment|spell))", text, re.I):
        ref = pronoun(ability)
        if ref.plural:
            raise Unread(text)
        return ref
    if re.fullmatch(r"(?:them|they|those (?:creatures|permanents|cards|lands|tokens|artifacts))", text, re.I):
        ref = pronoun(ability)
        if not ref.plural:
            raise Unread(text)
        if ref.group:  # the same things as before, so they are not looked for again
            if ref.step != ability.step or ability.waiting:
                raise Unread(text)
            return replace(ref, group=False)
        return ref
    if match := re.fullmatch(r"(?:enchanted|equipped) (creature|permanent|artifact|land)", text, re.I):
        return Ref("?host", ["(permanent (id ?self) (attached-to ?host&~nil))"])
    if match := re.fullmatch(r"any (other )?target", text, re.I):
        if match[1] and (ability.spell or ability.earlier()):
            raise Unread(text)  # other than something else
        return ability.target([read_things(f"{match[1] or ''}creature, planeswalker, or battle")], player="any")
    if match := re.fullmatch(r"(one or two|one, two, or three) target (.+)", text, re.I):
        return ability.target([read_things(match[2])], "1", "2" if "two" == match[1].lower()[-3:] else "3")
    if match := re.fullmatch(r"target (player|opponent) or planeswalker", text, re.I):
        return ability.target([read_things("planeswalker")], player="opponent" if match[1].lower() == "opponent" else "any")
    if match := re.fullmatch(rf"(?:(up to )?({N}) |(any number of ))?((?:other |another )?)target (.+)", text, re.I):
        few, count, every, other, rest = match.groups()
        few, count = (few or every), "99" if every else count
        others = bool(other and ability.earlier())  # with nothing targeted before, it means other than this permanent
        things = read_things(rest if others else other + rest)
        if count and count.lower() == "x":
            most = "X"
            if ability.x is None or ability.x.expr != "?x":
                raise Unread(text)
        else:
            most = str(number(count)) if count else "1"
        ref = ability.target([things], "0" if few else most, most, others=others)
        ref.theirs = most == "1" and rest.endswith("an opponent controls")
        return ref
    if match := re.fullmatch(r"(all|each) (\w+)( [^,]+)? and \1 (\w+)\3", text, re.I):  # "all artifacts you own and all lands you own"
        return group(read_things(f"{match[2]} and {match[4]}{match[3] or ''}"))
    if match := re.fullmatch(r"(?:all|each) (.+)", text, re.I):
        return group(read_things(match[1]))
    raise Unread(text)


def group(things):
    return Ref("?all", things.pattern("all"), things.kind, plural=True, group=True)


def several(ability, text):
    """A plural with no "all": "creatures you control", as the subject of a sentence."""
    text = re.sub(r"(targets? .+) each$", r"\1", text, flags=re.I)
    text = re.sub(r"^(?:each|all) (?=.+ target (?:player|opponent) controls$)", "", text, flags=re.I)
    if re.match(r"(?:target|each|all|up to|any number of|another target|one or two |one, two, |~|it$|that |those |they$|enchanted|equipped)\b", text, re.I) or text == "~":
        return what(ability, text)
    if match := re.fullmatch(r"you and (.+)", text, re.I):
        raise Unread(text)
    if match := re.fullmatch(r"(.+) target (player|opponent) controls", text, re.I):
        player, things = ability.target([], player=match[2].lower()), read_things(match[1])
        if things.kind != "permanent":
            raise Unread(text)
        ability.it, ability.they, ref = None, player, group(things)
        ref.lhs = [*player.lhs, *ref.lhs, f"(permanent (id {ref.var}) (controller {player.var}))"]
        ability.it, ref.step = ref, ability.step
        return ref
    first = re.split(r" (?:you|your|an|with|without|and|or|of the chosen)\b", text)[0].split()[-1].strip(",")
    if not first.endswith(("s", "i", "ves", "folk", "men", "children")):
        raise Unread(text)  # "creature you control" alone can't be a subject
    ability.it = ref = group(read_things(text))
    ref.step = ability.step
    return ref


# --- Unless, which is read before the rest of its sentence ---

@effect(rf"(.+) unless you pay ((?:\{{[^}}]+\}})+|\d+ life) for each (.+)")
def _unless_paid_for_each(ability, match):
    many, cost = how_many(ability, match[3]), f"life-{match[2].split()[0]}" if match[2].endswith("life") else symbols(match[2])
    if "X" in cost.split() or "/" in cost:
        raise Unread(match[0])
    name = ability.new_name()
    ability.next_step()
    ability.write(many.lhs, [f"(assert (todo (action offer) (player ?c) (cost (cost-times {many.expr} {cost})) (otherwise {name})",
                             f'              (reason "Pay {match[2]} for each {match[3].replace("~", "this")}?")))'], reads=True)
    ability.branch(name, lambda: _must_read(ability, match[1]))


@effect(rf"(.+) unless (that player|its controller|they|you) pays? ((?:\{{[^}}]+\}})+)")
def _unless_paid(ability, match):
    if targeted := re.fullmatch(r"counter (target .+)", match[1], re.I):
        ref = what(ability, targeted[1])
        if ref.kind != "stack-item" or match[2].lower() != "its controller":
            raise Unread(match[0])
        return _offer(ability, who(ability, "its controller"), "", f"Pay {match[3]}, or your spell is countered.",
                      f" (cost {symbols(match[3])})", otherwise="counter it")
    text = match[1]
    if match[2].lower() == "its controller" and (targeted := re.fullmatch(r"(.*?)(target .+?)( to its owner's hand)?", text, re.I)):
        ref = what(ability, targeted[2])  # which is "it", and not what the ability is on
        if ref.any_target or ref.kind != "permanent":
            raise Unread(match[0])
        text = f"{targeted[1]}it{targeted[3] or ''}"
    _offer(ability, who(ability, match[2]), "", f"Pay {match[3]}?", f" (cost {symbols(match[3])})", otherwise=text)


@effect(r"(.+) unless (that player|its controller|they|you) ((?:sacrifice|discard|pay)s? .+)")
def _unless_objects(ability, match):
    """Another price, such as discarding a card."""
    player = who(ability, match[2])
    price = re.sub(r"^(\w+?)s? ", r"\1 ", re.sub(r" of their choice$", "", match[3]))
    found = read_cost(ability, price)
    if player.plural or set(found) - {"cost", "pay-with"} or "X" in found.get("cost", "").split():
        raise Unread(match[0])
    _offer(ability, player, "", f"{price}?", " " + cost_slots(found), otherwise=match[1])


# --- Instructions about permanents, spells and cards ---

@effect(r"attach (it|~) to (target .+|it|that creature)")
def _attach(ability, match):
    mine = what(ability, match[1], main=False)
    host = on_battlefield(what(ability, match[2]))
    if mine.var == host.var or mine.plural or host.plural or mine.kind != "permanent":
        raise Unread(match[0])
    ability.todo([*mine.lhs, *host.lhs], f"(action attach) (object {mine.var}) (host {host.var})")
    ability.it = host


@effect(r"look at target (player|opponent)'s hand|target (player|opponent) reveals their hand")
def _see_hand(ability, match):
    """Only the target matters: what a player has seen isn't kept track of."""
    ability.they = ability.target([], player=(match[1] or match[2]).lower())


@effect(r"you may cast spells this turn as though they had flash")
def _flash_for_now(ability, match):
    ability.write([], ["(assert (note (name may-flash) (data ?c) (duration turn)))"])


@effect(r"choose ((?:up to \w+ |any number of )?(?:other |another )?target .+)")
def _choose_target(ability, match):
    if match[1].lower() in ("target player", "target opponent"):
        who(ability, match[1])
        return
    if what(ability, match[1]).any_target:
        raise Unread(match[0])


def act(ability, ref, line, leaves=False):
    """One to-do line for each of these."""
    if ref.any_target or ref.kind == "player":
        raise Unread("a player here")
    ability.todo(ref.lhs, line.format(ref.var), reads=ref.group and ref.var not in ability.removed)
    if leaves:
        ability.removed[ref.var] = ability.step


def on_battlefield(ref, text=""):
    if ref.kind != "permanent":
        raise Unread(text or "not a permanent")
    return ref


@effect(r"for each opponent, (.+?) target ([^,]+?) that player controls")
def _one_from_each(ability, match):
    """A target for each opponent who has any. The instruction then acts on all of them."""
    things = read_things(match[2])
    if things.kind != "permanent":
        raise Unread(match[0])
    things.add("(neq {controller} ?c)")
    ability.it = ability.target([things], each_opponent=True)
    if match[1].lower() not in ("destroy", "exile", "tap", "goad"):
        raise Unread(match[0])
    _must_read(ability, f"{match[1]} them")


@effect(r"(destroy|exile|tap|untap) (target [^,]+(?:, target [^,]+)*),? and (target [^,]+)")
def _each_target(ability, match):
    """ "Destroy target artifact, target creature, and target land": each is a target of its own, and it all happens at once."""
    line, leaves = {"exile": ("(action move) (object {}) (to exile)", True), "destroy": ("(action destroy) (object {})", True)}.get(
        match[1].lower(), (f"(action {match[1].lower()}) (object {{}})", False))
    for text in [*match[2].split(", "), match[3]]:
        act(ability, on_battlefield(what(ability, text)), line, leaves=leaves)
    ability.it = ability.exiled = None


@effect(r"(destroy|tap|untap|sacrifice|goad|regenerate) (.+)")
def _simple(ability, match):
    verb, text = match[1].lower(), match[2]
    if verb in ("tap", "untap") and (some := re.fullmatch(rf"(up to )?({NUMBER}) (.+)", text, re.I)) and "target" not in text:
        many = number(some[2])
        if some[2].lower() in ("a", "an") and some[1] is None:
            raise Unread(text)
        ability.choose(YOU, read_things(some[3]), 0 if some[1] else many, many, f"Choose what to {verb}.",
                       lambda chosen: act(ability, chosen, f"(action {verb}) (object {{}})"))
        return
    if verb == "sacrifice":
        if text != "~" and not re.fullmatch(r"it|them|(?:that|those) (?:tokens?|creatures?|permanents?)", text, re.I):
            raise Unread(text)
        ref = what(ability, text)
        if ref.kind != "permanent":
            raise Unread(text)
        # Only its controller can sacrifice it (rule 701.21a).
        return act(ability, Ref(ref.var, [*ref.lhs, f"(permanent (id {ref.var}) (controller ?c) (left FALSE))"]),
                   "(action sacrifice) (object {})", leaves=True)
    ref = on_battlefield(what(ability, text), text)
    if verb == "goad":
        return ability.write(ref.lhs, [f"(goad {ref.var} ?c)"], reads=ref.group)
    act(ability, ref, f"(action {verb}) (object {{}})", leaves=verb == "destroy")


@effect(r"(?:They|It|That creature|Those creatures) can't be regenerated")
def _no_regeneration(ability, match):
    """What the instruction before this destroys (rule 701.19c)."""
    last = next((n for n in range(len(ability.out) - 1, -1, -1) if "(todo (action destroy)" in ability.out[n]), None)
    if last is None:
        raise Unread(match[0])
    ability.out[last] = ability.out[last].replace("(todo (action destroy)", "(todo (action destroy) (regenerate FALSE)")


@effect(r"(.+?) explores?")
def _explore(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    ability.todo(ref.lhs, f"(action explore) (object {ref.var})", reads=ref.group)


@effect(r"populate")
def _populate(ability, match):
    """Rule 701.32a."""
    ability.choose(YOU, read_things("creature token you control"), 1, 1, "Create a copy of which token?",
                   lambda chosen: ability.todo(chosen.lhs, "(action create-token) (player ?c) (count 1) (copy ?chosen)"))
    ability.it = None


@effect(rf"({WHO}) becomes? the monarch")
def _become_monarch(ability, match):
    player = who(ability, match[1])
    if player.plural:
        raise Unread(match[0])
    ability.todo(player.lhs, f"(action become-monarch) (player {player.var})")


@effect(rf"monstrosity ({NUMBER}|X)")
def _monstrosity(ability, match):
    """Rule 701.37a."""
    _must_read(ability, f"if ~ isn't monstrous, put {match[1]} +1/+1 counters on ~, then ~ becomes monstrous")


@effect(rf"bolster ({NUMBER})")
def _bolster(ability, match):
    """Rule 701.39a."""
    things = read_things("creature you control")
    things.add("(<= {toughness} (least-toughness ?c))")
    ability.choose(YOU, things, 1, 1, "Bolster which creature?",
                   lambda chosen: act(ability, chosen, f"(action add-counters) (object {{}}) (counters +1/+1 {number(match[1])})"))
    ability.it = None


@effect(r"(?:~|it) endures (\d+)")
def _endure(ability, match):
    """Rule 701.63a."""
    many = match[1]
    _offer(ability, YOU, f"put {many} +1/+1 counters on ~", "Endure",
           f' (yes "Put {many} +1/+1 counters on this") (no "Create a {many}/{many} Spirit")', f"create a {many}/{many} white Spirit creature token")


@long_effect(r"flip a coin\. If you (win|lose) the flip, ([^.]+)(?:\. If you (win|lose) the flip, ([^.]+))?")
def _flip_coin(ability, match):
    first, does, second, otherwise = match.groups()
    if first == second:
        raise Unread(match[0])
    names = {word: ability.new_name() for word in (first, second) if word}
    slots = "".join(f" ({slot} {names[word]})" for word, slot in (("win", "ability"), ("lose", "otherwise")) if word in names)
    ability.write([], [f"(assert (todo (action flip) (player ?c){slots}))"])
    before = ability.it
    for word, part in ((first, does), (second, otherwise)):
        if word:
            ability.it = before
            ability.branch(names[word], lambda: _must_read(ability, part))


@effect(r"exploit a creature")
def _exploit(ability, match):
    """Rule 702.110a. What notices it needs to know only that this did."""
    def give_up(chosen):
        act(ability, chosen, "(action sacrifice) (object {})", leaves=True)
        ability.write(["(exists (chosen))"], ["(assert (todo (action exploit) (object ?self)))"])
    ability.choose(YOU, read_things("creature you control"), 1, 1, "Choose what to exploit.", give_up)
    ability.it = None


@effect(r"~ becomes (monstrous|renowned)")
def _becomes_so(ability, match):
    ability.todo(["(permanent (id ?self) (left FALSE))"], f"(action become) (object ?self) (tag {match[1]})")


@effect(rf"move an? ({COUNTER}) counter from (.+?) onto (.+)")
def _move_counter(ability, match):
    """Nothing happens if there is none to move, or nowhere for it to go (rule 122.5)."""
    first, second = on_battlefield(what(ability, match[2], main=False)), on_battlefield(what(ability, match[3]))
    if first.plural or second.plural or first.var == second.var:
        raise Unread(match[0])
    there = f"(permanent (id {first.var}) (left FALSE) (counters $?moving&:(> (counter-count {match[1]} ?moving) 0)))"
    here = f"(permanent (id {second.var}) (left FALSE))"
    ability.write([*first.lhs, *second.lhs, there, here], [
        f"(assert (todo (action add-counters) (object {first.var}) (counters {match[1]} -1)))",
        f"(assert (todo (action add-counters) (object {second.var}) (counters {match[1]} 1)))"], reads=True)


@effect(r"exile (an? (?:.+ )?card from (?:a|an opponent's|your) graveyard)")
def _exile_linked(ability, match):
    """Not a target. It is then "the exiled card" (rule 607.2a)."""
    def exile(chosen):
        act(ability, chosen, "(action move) (object {}) (to exile)", leaves=True)
        ability.write(["(did (action move) (to exile) (object ?card))"], ["(assert (note (name exiled-with) (source ?self) (data ?card)))"])
    ability.choose(YOU, read_things(match[1].split(" ", 1)[1]), 1, 1, "Choose a card to exile.", exile)
    ability.it = None


@effect(r"exile (.+)")
def _exile(ability, match):
    text = match[1]
    if found := re.fullmatch(r"(target player|target opponent|that player|each opponent)'s graveyard|all graveyards", text, re.I):
        player = who(ability, found[1]) if found[1] else None
        cards = Things("zone-card", ["(eq {zone} graveyard)", *([f"(eq {{owner}} {player.var})"] if player else [])])
        ref = Ref("?all", [*(player.lhs if player else []), *cards.pattern("all")], "zone-card", True, True)
        return act(ability, ref, "(action move) (object {}) (to exile)")
    ref = what_card(ability, text)
    act(ability, ref, "(action move) (object {}) (to exile)", leaves=True)
    ability.exiled = None if ref.plural else ref


@effect(r"exile (.+) until ~ leaves the battlefield")
def _exile_until(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    ability.write(ref.lhs, [f"(exile-until-left ?self {ref.var})"])
    ability.removed[ref.var] = ability.step


@effect(r"return (.+?) to (?:its owner's hand|their owners' hands|their owner's hand|your hand)")
def _to_hand(ability, match):
    if some := re.fullmatch(rf"(up to )?({NUMBER}) (.+)", match[1], re.I):
        if "target" not in some[3]:
            many = number(some[2])
            ability.choose(YOU, read_things(some[3]), 0 if some[1] else many, many, "Choose what to return to hand.",
                           lambda chosen: act(ability, chosen, "(action move) (object {}) (to hand)", leaves=True))
            return
    act(ability, what_card(ability, match[1]), "(action move) (object {}) (to hand)", leaves=True)


def what_card(ability, text):
    """Like `what`, for moving a card. One that has just died is a new object in the graveyard."""
    if re.fullmatch(r"~ from your graveyard", text):
        if ability.event.get("dying"):
            return ability.remember("card")
        return Ref("?self", ["(zone-card (id ?self) (zone graveyard))"], "zone-card")
    alone = re.fullmatch(r"it|that card", text, re.I) and ability.it is None or text == "~" and ability.event.get("dying")
    if alone and "card" in ability.event:
        return ability.remember("card")
    return what(ability, text)


@effect(r"(?:return|put) (.+?) (?:to|onto) the battlefield( tapped)?(?: and(?= transformed))?( transformed)?( under (?:your|its owner's|their owners'|their owner's) control)?"
        rf"(?: with ({NUMBER}) (?:additional )?({COUNTER}) counters? on (?:it|them|each of them))?")
def _to_battlefield(ability, match):
    some = re.fullmatch(rf"(up to )?({NUMBER}) (.+)", match[1], re.I)
    more = f" (counters {match[6]} {number(match[5])})" if match[5] else ""
    if some and "target" not in some[3] and not match[3]:
        things, many = read_things(some[3]), number(some[2])
        if things.kind != "zone-card":
            raise Unread(match[0])
        line = "(action move) (object {}) (to battlefield)" + (" (controller ?c)" if "your control" in (match[4] or "") else "") \
            + (" (tapped TRUE)" if match[2] else "") + more
        ability.choose(YOU, things, 0 if some[1] else many, many, "Choose what to put onto the battlefield.",
                       lambda chosen: act(ability, chosen, line, leaves=True))
        ability.it = Ref("?gone", chosen=-1)  # a later "it" would mean this, which can't be found any more
        return
    ref = what_card(ability, match[1])
    there = ref.kind == "zone-card"
    if ref.kind == "permanent":
        if ref.var not in ability.removed:
            raise Unread(match[0])
        # It was exiled a moment ago, so it is a new object there.
        ref = exiled(ref)
        ability.next_step()
    elif ref.kind != "zone-card":
        raise Unread(match[0])
    line = "(action move) (object {}) (to battlefield)"
    line += " (face 1)" if match[3] else ""
    line += " (controller ?c)" if match[4] and "your" in match[4] else ""
    act(ability, ref, line + (" (tapped TRUE)" if match[2] else "") + more, leaves=there)
    if not ref.group:
        ability.it = returned(ref)


@effect(r"put (.+?) on (?:the )?(top|bottom) of (?:its owner's|your|their owners'|their owner's) (?:library|libraries)")
def _to_library(ability, match):
    ref = what(ability, match[1])
    act(ability, ref, "(action move) (object {}) (to library)" + (" (bottom TRUE)" if match[2] == "bottom" else ""), leaves=True)


@effect(r"counter (.+)")
def _counter(ability, match):
    ref = what(ability, match[1])
    if ref.kind != "stack-item":
        raise Unread(match[0])
    act(ability, ref, "(action counter) (object {})", leaves=True)


@effect(r"(target .*spell) can't be countered(?: this turn)?")
def _cant_be_countered(ability, match):
    ref = what(ability, match[1])
    if ref.kind != "stack-item":
        raise Unread(match[0])
    ability.write(ref.lhs, [f"(assert (note (name cant-be-countered) (data {ref.var}) (duration turn)))"])


SPELL_COLORS = rf"((?:{COLOR})(?: or (?:{COLOR}))*) spells"


@effect(rf"spells you control can't be countered(?: by {SPELL_COLORS})? this turn")
def _spells_cant_be_countered(ability, match):
    if match[1]:
        ability.write([], [f"(assert (note (name spells-cant-be-countered-by) (data ?c {_letters(match[1])}) (duration turn)))"])
    else:
        ability.write([], ["(assert (note (name spells-cant-be-countered) (data ?c) (duration turn)))"])


@effect(r"(.+ )?spells you cast this turn can't be countered")
def _later_spells_cant_be_countered(ability, match):
    """Those cast from now on. Their colors and types are looked at as they are cast."""
    name = ability.new_name()
    ability.out.append(rule(name, [f"(note (name {name}) (player ?c))", "(happened (action cast) (player ?c) (object ?e))",
                                   *read_things(f"{match[1] or ''}spell").pattern("e")],
                            ["(assert (note (name cant-be-countered) (data ?e) (duration turn)))"]))
    ability.write([], [f"(assert (note (name {name}) (player ?c) (duration turn)))"])


@effect(rf"(.+) can't be the targets? of {SPELL_COLORS} this turn")
def _untargetable_by_color(ability, match):
    """It changes the rules for these permanents, so it is also for those that arrive later (rule 611.2c)."""
    things, name = read_things(match[1]), ability.new_name()
    if things.kind != "permanent" or "?self" in " ".join(things.tests):
        raise Unread(match[0])
    ability.out.append(rule(name, [f"(note (name {name}) (player ?c) (data $?colors))",
                                   "(picking (id ?id) (targeted TRUE) (ability spell) (colors $?its&:(any-of ?colors ?its)))",
                                   "?pick <- (may-pick (for ?id) (object ?q))", *things.pattern("q")], ["(retract ?pick)"]))
    ability.write([], [f"(assert (note (name {name}) (player ?c) (data {_letters(match[2])}) (duration turn)))"])


def _letters(text):
    """ "blue or black" as U B."""
    return " ".join(COLORS[color.lower()] for color in re.findall(COLOR, text, re.I))


@effect(rf"put ({N}|that many) ({COUNTER}) counters? on (.+?)((?: for each| equal to) .+)?(?:, where X is (.+))?")
def _put_counters(ability, match):
    many = _worth(ability, match[1], None, match[5])
    if match[4]:
        if not match[4].startswith(" for each"):
            raise Unread(match[0])
        many = multiply(many, how_many(ability, match[4][10:]))
    ref = on_battlefield(what(ability, match[3]))
    ability.todo([*ref.lhs, *many.lhs], f"(action add-counters) (object {ref.var}) (counters {match[2]} {many.expr})",
                 reads=ref.group or many.reads)


@effect(rf"double the number of ({COUNTER}) counters on (.+)")
def _double_counters(ability, match):
    ref = on_battlefield(what(ability, match[2]))
    var = f"?{ability.var()}-counters"
    ability.todo(ability.about_ref(ref, "counters", "$" + var),
                 f"(action add-counters) (object {ref.var}) (counters {match[1]} (counter-count {match[1]} {var}))", reads=True)


@effect(rf"put a number of ({COUNTER}) counters on (.+?) equal to (.+)")
def _put_counters_equal(ability, match):
    ref = on_battlefield(what(ability, match[2]))
    many = quantity(ability, match[3])
    ability.todo([*ref.lhs, *many.lhs], f"(action add-counters) (object {ref.var}) (counters {match[1]} {many.expr})",
                 reads=ref.group or many.reads)


@effect(rf"remove ({NUMBER}) ({COUNTER}) counters? from (.+)")
def _remove_counters(ability, match):
    ref = on_battlefield(what(ability, match[3]))
    act(ability, ref, f"(action add-counters) (object {{}}) (counters {match[2]} {-number(match[1])})")


@effect(rf"distribute ({NUMBER}) \+1/\+1 counters among (one or two|one, two, or three|up to {NUMBER}|any number of) target (.+)")
def _distribute(ability, match):
    many = number(match[1])
    ref = on_battlefield(_divided(ability, many, match[2], [read_things(match[3])]))
    ability.it = ref
    ability.todo(ref.lhs, f"(action add-counters) (object {ref.var}) (counters +1/+1 ?share)")


def _divided(ability, many, among, things, player=None):
    among = among.lower()
    least = "0" if among.startswith(("up to", "any number")) else "1"
    if many == "X":
        if among != "any number of" or ability.x is None or ability.x.expr != "?x":
            raise Unread(among)
        most = "X"
    else:
        most = min(many, {"one or two": 2, "one, two, or three": 3, "any number of": many}.get(among) or number(among.split()[-1]))
    ref = ability.target(things, least, str(most), divide=many, player=player)
    ref.lhs = [ref.lhs[0][:-1] + " (share ?share))"]
    ref.plural = True
    return ref


@effect(rf"support ({NUMBER})")
def _support(ability, match):
    ref = ability.target([read_things("other creature" if not ability.spell else "creature")], "0", str(number(match[1])))
    act(ability, ref, "(action add-counters) (object {}) (counters +1/+1 1)")


@effect(rf"adapt ({NUMBER})")
def _adapt(ability, match):
    ability.todo(["(permanent (id ?self) (counters $?had) (left FALSE))", "(test (= (counter-count +1/+1 ?had) 0))"],
                 f"(action add-counters) (object ?self) (counters +1/+1 {number(match[1])})", reads=True)


def _give_counters_to_one(ability, wanted, reason, line, token):
    """Puts counters on one of these, picked by you, first making `token` if there is none. `line` takes the object."""
    things = read_things(f"{'planeswalker' if wanted == 'Jace' else 'Army'} you control")
    if wanted == "Jace":
        things.add("(member$ Jace {subtypes})")
        things.add("(eq {token} TRUE)")
    has, none = ability.new_name(), ability.new_name()
    patterns = " ".join(things.pattern("h"))
    ability.write([f"(exists {patterns})"], [f"(assert (todo (action then) (ability {has})))"], reads=True)
    ability.write([f"(not (and {patterns}))"], [f"(assert (todo (action create-token) (player ?c) (count 1) {token} (ability {none})))"])
    ability.branch(none, lambda: ability.todo(["(chosen (object ?made))"], line.format("?made")))
    ability.branch(has, lambda: ability.choose(YOU, things, 1, 1, reason, lambda chosen: act(ability, chosen, line)))
    ability.it = None


@effect(rf"amass ([A-Z]\w+) ({N})")
def _amass(ability, match):
    kind, many = SUBTYPES.get(match[1]), amount(ability, match[2])
    if not kind or many.lhs:
        raise Unread(match[0])
    _give_counters_to_one(ability, "Army", "Choose an Army.", f"(action add-counters) (object {{}}) (counters +1/+1 {many.expr})",
                          f'(name "{kind} Army") (types Creature) (subtypes {kind} Army) (colors B) (power 0) (toughness 0)')


@effect(r"empower Jace (\d+)")
def _empower(ability, match):
    _give_counters_to_one(ability, "Jace", "Choose a Jace.",
                          f"(action add-counters) (object {{}}) (counters loyalty {match[1]})",
                          '(name "Jace") (types Planeswalker) (subtypes Jace) (colors U)')


@effect(rf"(?:({WHO}) )?blights? (\d+)")
def _blight(ability, match):
    player = who(ability, match[1] or "you")
    ability.choose(player, read_things("creature you control"), 1, 1, "Choose a creature to blight.",
                   lambda chosen: act(ability, chosen, f"(action add-counters) (object {{}}) (counters -1/-1 {match[2]})"))
    ability.it = None


@effect(r"earthbend (\d+)")
def _earthbend(ability, match):
    ref = ability.it = ability.target([read_things("land you control")])
    ability.write(ref.lhs, [f"(earthbend {ref.var} ?c ?t)",
                            f"(assert (todo (action add-counters) (object {ref.var}) (counters +1/+1 {match[1]})))"])


def _loot(ability):
    """Draws a card and then discards one. Returns a pattern that is true afterwards if that wasn't a land."""
    ability.todo([], "(action draw) (player ?c) (count 1)")
    ability.next_step()
    ability.todo([], "(action discard) (player ?c) (count 1)")
    ability.next_step()
    return ["(exists (did (action move) (from hand) (to graveyard) (object ?card)) "
            "(zone-card (id ?card) (types $?types&:(not (member$ Land ?types)))))"]


@effect(r"(.+?) connives?")
def _connive(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    if ref.plural:
        raise Unread(match[0])
    found = _loot(ability)
    ability.todo([*found, *ref.lhs], f"(action add-counters) (object {ref.var}) (counters +1/+1 1)")


@effect(r"recruit")
def _recruit(ability, match):
    found = _loot(ability)
    ability.todo(found, '(action create-token) (player ?c) (count 1) (name "Human Soldier") (types Creature) (subtypes Human Soldier) '
                 "(colors W) (power 1) (toughness 1)")
    ability.it = None


@effect(r"transform ~")
def _transform(ability, match):
    ability.todo(["(permanent (id ?self) (left FALSE))"], "(action transform) (object ?self)")


@effect(r"turn (.+) face (up|down)")
def _turn_over(ability, match):
    act(ability, on_battlefield(what(ability, match[1])), f"(action turn-face-{match[2].lower()}) (object {{}})")


MANIFESTS = {"manifest": "manifest", "manifests": "manifest", "cloak": "cloak", "cloaks": "cloak"}


@effect(rf"(?:({WHO}) )?({'|'.join(MANIFESTS)}) the top (?:({N}) )?cards? of (?:your|their) library")
def _manifest(ability, match):
    _put_down(ability, match[1], match[3], MANIFESTS[match[2].lower()])


@effect(rf"put the top (?:({N}) )?cards? of your library onto the battlefield face down")
def _put_top_down(ability, match):
    _put_down(ability, None, match[1], "effect")


def _put_down(ability, player, many, how):
    """Cards from the top of a library go onto the battlefield face down, and are what "it" or "them" then means."""
    player, count = who(ability, player or "you"), amount(ability, many) if many else Amount("1")
    ability.todo([*player.lhs, *count.lhs], f"(action manifest) (player {player.var}) (count {count.expr}) (face-down {how})", reads=count.reads)
    ability.it = _put_there("library", many is not None and many.lower() != "one")


@effect(r"put a commander you own from the command zone onto the battlefield")
def _put_commander(ability, match):
    name = ability.new_name()
    ability.todo([], f'(action choose) (player ?c) (from command) (count 1) (least 1) (ability {name}) (reason "Put which commander onto the battlefield?")')
    ability.branch(name, lambda: ability.todo(["(chosen (object ?chosen))"], "(action move) (object ?chosen) (to battlefield) (controller ?c)"))
    ability.it = _put_there("command")


@effect(r"return (it|them) to the command zone")
def _to_command_zone(ability, match):
    act(ability, on_battlefield(what(ability, match[1])), "(action move) (object {}) (to command)", leaves=True)


def _put_there(zone, plural=False):
    return Ref("?there", [f"(did (action enter-battlefield) (from {zone}) (object ?there))"], plural=plural)


@effect(r"manifest dread")
def _manifest_dread(ability, match):
    ability.todo([], "(action manifest-dread) (player ?c)")
    ability.it = _put_there("library")


@effect(rf"(manifest|cloak) (up to )?({NUMBER}) cards? from your hand")
def _manifest_from_hand(ability, match):
    most = number(match[3])
    _choose_in_hand(ability, 0 if match[2] else most, most, "", f"Choose what to {match[1].lower()}.",
                    f"(action move) (object ?chosen) (to battlefield) (controller ?c) (face-down {match[1].lower()})")
    ability.it = _put_there("hand", most > 1)


@effect(r"it becomes (day|night)")
def _day_or_night(ability, match):
    ability.todo([], f"(action become-{match[1].lower()})")


@effect(r"(.+?) phases? out")
def _phase_out(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    act(ability, ref, "(action phase-out) (objects {})")


@effect(r"proliferate")
def _proliferate(ability, match):
    ability.write([], ['(assert (todo (action choose) (player ?c) (count 1000) (ability proliferate)',
                       '              (reason "Proliferate: give this another of each counter it has?")))',
                       "(assert (todo (action proliferated) (player ?c)))"])


# --- Until end of turn ---

@effect(r"(.+?) becomes? an? ([^,]+?) in addition to (?:its|their) other (?:types|creature types)( until end of turn)?")
def _also_becomes(ability, match):
    """It stays so for good unless the text says for how long."""
    ref = on_battlefield(several(ability, match[1]))
    colors, types, subtypes = read_kinds(match[2])
    if colors or types and "Creature" in types:
        raise Unread(match[0])
    ability.write(ref.lhs, [f"(assert (effect (source nil) (timestamp ?t) (duration {'turn' if match[3] else 'always'}) (affects {ref.var})",
                            f"                (operations layer 4{f' add-types {chr(32).join(types)}' if types else ''}"
                            f"{f' add-subtypes {chr(32).join(subtypes)}' if subtypes else ''})))"], reads=ref.group)


SPAN = {"until end of turn": "(duration turn)", "this turn": "(duration turn)",
        "until your next turn": "(duration next-turn) (player ?c)"}
SIZE = r"([+-](?:\d+|X))/([+-](?:\d+|X))"
FROM = rf"(?:each color|(?:{COLOR})(?:,? and from (?:{COLOR}))*)"
GIVEN = rf"(?:hexproof from {FROM}|{KEYWORD}|ward \{{\d+\}}|ward-[\w-]+|has-[\w-]+|(?:firebending|toxic) \d+|protection from {FROM})"
KEYWORDS_LIST = rf"{GIVEN}(?:(?:, and |, | and ){GIVEN})*"


def keyword_words(text):
    """ "flying, ward {2}, and protection from red" as rules write them: flying, ward-2, protection-from-R."""
    words = []
    for given in re.findall(GIVEN, text, re.I):
        if " from " in given:
            words += [f"{given.split()[0].lower()}-from-{COLORS[c.lower()]}" for c in (COLORS if "each color" in given else re.findall(COLOR, given, re.I))]
        else:
            words.append(re.sub(r"[ {}]+", "-", given.lower()).strip("-"))
    return words


@effect(r"(.+?) gets? twice ([+-]X)/([+-]X) (until end of turn|until your next turn)")
def _pump_twice(ability, match):
    subject, power, toughness, span = match.groups()
    _pump_all(ability, subject, f"{power[0]}twice X", f"{toughness[0]}twice X", None, span, None, None)


def _signed(ability, text):
    value = amount(ability, text[1:])
    return value.negative() if text[0] == "-" else value


def _for_a_while(ability, ref, operations, span, lhs=(), reads=False):
    ability.write([*ref.lhs, *lhs], [f"(assert (effect (timestamp ?t) {SPAN[span.lower()]} (affects {ref.var})",
                                     f"                (operations {operations})))"], reads=ref.group or reads)


@effect(rf"(until end of turn|until your next turn), (.+)")
def _span_first(ability, match):
    if not _whole(ability, f"{match[2]} {match[1].lower()}"):
        raise Unread(match[0])


@effect(rf"(.+?) gets? {SIZE}(?:,? and gains? ({KEYWORDS_LIST}))? (until end of turn|until your next turn)(?:, where X is (.+))?"
        rf"(?: for each (.+))?")
def _pump(ability, match):
    subject, power, toughness, words, span, x, each = match.groups()
    _pump_all(ability, subject, power, toughness, words, span, x, each)


@effect(rf"(it|that token|those tokens|they) gains? ({KEYWORDS_LIST})")
def _gain_for_good(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    ability.write(ref.lhs, [f"(assert (effect (source nil) (timestamp ?t) (duration always) (affects {ref.var}) "
                            f"(operations layer 6 add-keywords {' '.join(keyword_words(match[2]))})))"])


@effect(rf"(.+?) gets? {SIZE} (until end of turn|until your next turn) for each (.+)")
def _pump_for_each(ability, match):
    _pump_all(ability, match[1], match[2], match[3], None, match[4], None, match[5])


@effect(rf"(.+?) gets? {SIZE} for each (.+) (until end of turn)")
def _pump_for_each_first(ability, match):
    _pump_all(ability, match[1], match[2], match[3], None, match[5], None, match[4])


@effect(r"until end of turn, ([^,]+), where X is (.+)")
def _pump_first(ability, match):
    _must_read(ability, f"{match[1]} until end of turn, where X is {match[2]}")


@effect(rf"(.+?) gains? ({KEYWORDS_LIST}),? and gets? {SIZE} (until end of turn)(?:, where X is (.+))?")
def _gain_and_pump(ability, match):
    subject, words, power, toughness, span, x = match.groups()
    _pump_all(ability, subject, power, toughness, words, span, x, None)


ALL_TYPES = "layer 4 add-subtypes every-creature-type "


@effect(rf"(.+?) gets? {SIZE} and gains? all creature types (until end of turn|until your next turn)")
def _pump_all_types(ability, match):
    _pump_all(ability, match[1], match[2], match[3], None, match[4], None, None, ALL_TYPES)


@effect(r"(.+?) gains? all creature types (until end of turn|until your next turn)")
def _gain_all_types(ability, match):
    _for_a_while(ability, on_battlefield(several(ability, match[1])), ALL_TYPES, match[2])


def _pump_all(ability, subject, power, toughness, words, span, x, each, more=""):
    ref = on_battlefield(several(ability, subject))
    outer = ability.x
    if x:
        ability.x = quantity(ability, x)
    power, toughness = _signed(ability, power), _signed(ability, toughness)
    ability.x = outer
    if each:
        times = how_many(ability, each)
        power, toughness = multiply(times, power), multiply(times, toughness)
    operations = more + (f"layer 6 add-keywords {' '.join(keyword_words(words))} " if words else "") \
        + f"layer 7c power {power.expr} toughness {toughness.expr}"
    lhs = list(dict.fromkeys(power.lhs + toughness.lhs))
    _for_a_while(ability, ref, operations, span, lhs, power.reads or toughness.reads)


@effect(rf"(.+?) gains? ({KEYWORDS_LIST}) (until end of turn|until your next turn)")
def _gain(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    _for_a_while(ability, ref, f"layer 6 add-keywords {' '.join(keyword_words(match[2]))}", match[3])


@effect(rf"you and (.+?) gain (hexproof(?: from {FROM})?) until end of turn")
def _all_gain_hexproof(ability, match):
    """Rules 702.11c and d."""
    _must_read(ability, f"{match[1]} gain {match[2]} until end of turn")
    colors = " ".join(word[-1] for word in keyword_words(match[2]) if "-" in word)
    ability.write([], [f"(assert (note (name player-hexproof{'-from' * bool(colors)}) (data ?c{f' {colors}' if colors else ''}) (duration turn)))"])


@effect(r"(.+?) gains? protection from (each color|white|blue|black|red|green) (until end of turn)")
def _gain_protection(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    colors = COLORS.values() if match[2] == "each color" else [COLORS[match[2].lower()]]
    _for_a_while(ability, ref, "layer 6 add-keywords " + " ".join(f"protection-from-{c}" for c in colors), match[3])


@effect(r"(.+?) gains? protection from the color of your choice (until end of turn)")
def _gain_chosen_protection(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    if ref.group:
        raise Unread(match[0])
    name = ability.new_name()
    ability.write([], [f"(assert (todo (action choose-color) (player ?c) (ability {name})))"])
    ability.branch(name, lambda: ability.write(
        ["(resolving (color ?color))", *ref.lhs],
        [f"(assert (effect (timestamp ?t) (duration turn) (affects {ref.var})",
         "                (operations layer 6 add-keywords (sym-cat protection-from- ?color))))"]))


BASE_SIZE = r"base power and toughness (\d+)/(\d+)"


WORDS = {"color word": "color", "basic land type": "land", "creature type": "creature"}
INSTEAD = rf"one ({'|'.join(WORDS)})(?: or ({'|'.join(WORDS)}))? with another"


@long_effect(rf"change the text of (.+?) by replacing all instances of {INSTEAD}(?: or {INSTEAD})?( until end of turn)?"
             r"(?:\. The new creature type can't be (\w+))?")
def _change_text(ability, match):
    subject, *kinds, span, barred = match.groups()
    if subject == "target spell or permanent":
        ref = ability.it = ability.target([read_things("spell"), read_things("permanent")])
    else:
        ref = on_battlefield(what(ability, subject))
    if ref.group or barred and barred not in SUBTYPES:
        raise Unread(match[0])
    ability.todo(ref.lhs, f"(action change-text) (object {ref.var}) (player ?c) (either {' '.join(WORDS[k] for k in kinds if k)})"
                 + (" (duration turn)" if span else "") + (f" (without {SUBTYPES[barred]})" if barred else ""))


@effect(rf"(.+?) loses? all abilities(?: and (?:has|have) {BASE_SIZE})? (until end of turn)")
def _lose_all(ability, match):
    size = f" layer 7b power {match[2]} toughness {match[3]}" if match[2] else ""
    _for_a_while(ability, on_battlefield(several(ability, match[1])), "layer 6 lose-all TRUE" + size, match[4])


@effect(r"(.+?) (?:has|have) base power and toughness (\d+|X)/(\d+|X)(?: and (?:(gains? all creature types)|becomes? an? (.+?) in addition to (?:its|their) other creature types))? "
        r"(until end of turn|until your next turn)")
def _base_size(ability, match):
    subject, *size, every, kinds, span = match.groups()
    ref = on_battlefield(several(ability, subject))
    power, toughness = (amount(ability, n) for n in size)
    change = ALL_TYPES if every else ""
    if kinds:
        colors, types, subtypes = read_kinds(kinds)
        if colors or types or not subtypes:
            raise Unread(match[0])
        change = f"layer 4 add-subtypes {' '.join(subtypes)} "
    _for_a_while(ability, ref, f"{change}layer 7b power {power.expr} toughness {toughness.expr}", span, list(dict.fromkeys(power.lhs + toughness.lhs)),
                 power.reads or toughness.reads)


BECOMES = (rf"(.+?) becomes? an? (?:(\d+)/(\d+) )?(.+?)(?: with base power and toughness (\d+)/(\d+))?(?: (?:with|and gains) ({KEYWORDS_LIST}))?"
        rf"( in addition to its other (?:types|creature types))?(?: and gains ({KEYWORDS_LIST}))? (until end of turn)")


@long_effect(BECOMES + r"(\. (?:It|~)(?:'s| is) still a land)")
@effect(BECOMES + "()")
def _become(ability, match):
    who_, power, toughness, text, power2, toughness2, words, also, more, span, still = match.groups()
    ref = on_battlefield(several(ability, who_))
    if ref.plural and ref.group:
        raise Unread(match[0])
    every = text.endswith(" with all creature types")
    colors, types, subtypes = read_kinds(text.removesuffix(" with all creature types"))
    subtypes = subtypes or ["every-creature-type"] * every
    # Unless the text says that it keeps its other types, only an artifact or a land becoming a creature surely does.
    creature = re.search(r"creature", who_, re.I) is not None
    if not also and not still and ("Artifact" not in types or creature and "Creature" not in types):
        raise Unread(match[0])
    slots = "layer 4" + (f" add-types {' '.join(types)}" if types else "")
    slots += f" {'add' if also or still or not creature else 'set'}-subtypes {' '.join(subtypes)}" if subtypes else ""
    slots += f" layer 5 set-colors {' '.join(colors)}" if colors else ""
    given = keyword_words(words or "") + keyword_words(more or "")
    slots += f" layer 6 add-keywords {' '.join(given)}" if given else ""
    size = (power, toughness) if power else (power2, toughness2)
    if size[0] is None and "Creature" in types and not creature:
        raise Unread(match[0])
    slots += f" layer 7b power {size[0]} toughness {size[1]}" if size[0] else ""
    _for_a_while(ability, ref, slots, span)


def something_else(text, size):
    """The operations for "loses all abilities and is a blue Frog creature with base power and toughness 1/1". A card type takes the
    place of its others and their subtypes. Without one, only its creature types are replaced (rule 205.1a)."""
    colors, types, subtypes = read_kinds(text)
    if types not in ([], ["Creature"]) or not subtypes:
        raise Unread(text)
    kinds = f"layer 4 set-types Creature set-subtypes {' '.join(subtypes)}" if types else f"layer 4 set-creature-types {' '.join(subtypes)}"
    return (kinds + (f" layer 5 set-colors {' '.join(colors)}" if colors or "colorless" in text else "")
            + f" layer 6 lose-all TRUE layer 7b power {size[0]} toughness {size[1]}")


@effect(rf"(.+?) loses? all abilities and becomes? an? (.+?) with {BASE_SIZE} (until end of turn|until your next turn)")
def _something_else(ability, match):
    _for_a_while(ability, on_battlefield(several(ability, match[1])), something_else(match[2], match.group(3, 4)), match[5])


def read_kinds(text):
    """Colours, types and subtypes from words such as "white Bird artifact creature"."""
    colors, types, subtypes = [], [], []
    for word in re.split(r", and |, | and | ", text):
        if word in COLORS:
            colors.append(COLORS[word])
        elif word in SUBTYPES:
            subtypes.append(SUBTYPES[word])
        elif word in CARD_TYPES:
            types.append(CARD_TYPES[word])
        elif word != "colorless":
            raise Unread(text)
    return colors, types, subtypes


CANT = {"be blocked": ["cant-be-blocked"], "block": ["cant-block"], "attack": ["cant-attack"],
        "attack or block": ["cant-attack", "cant-block"]}


def _in_combat(ability, text, does, span):
    """What a group such as "creatures you control" can't or must do in combat. This changes the rules of combat and not the
    creatures, so it also covers those that arrive later (rule 611.2c). False if the text isn't about such a group."""
    if re.match(r"(?:those|these|they|them|it|that|each of|~|target|another|up to|enchanted|equipped|one or two|one, two)\b|~", text, re.I):
        return False
    ref = several(ability, text)
    if not ref.group or ref.kind != "permanent":
        return False
    whose = re.fullmatch(r"(.+) target (?:player|opponent) controls", text, re.I)
    things = read_things(whose[1] if whose else re.sub(r"^(?:all|each) ", "", text, flags=re.I))
    pattern = things.pattern("one")
    if set(re.findall(r"\?[\w-]+", " ".join(things.tests))) - {"?c", "?self"}:
        raise Unread(text)  # an amount that is known only as this resolves
    name = ability.new_name()
    data = f" (data {ability.they.var})" if whose else ""
    ability.write(ability.they.lhs if whose else [],
                  [f"(assert (note (name {name}) (source ?self) (player ?c){data} {SPAN[span.lower()].split(' (player')[0]}))"])
    note = f"(note (name {name}) (source ?self) (player ?c)" + (" (data ?whose))" if whose else ")")
    pattern += ["(permanent (id ?one) (controller ?whose))"] * bool(whose)
    must = does.startswith("must ")
    for n, action in enumerate(["attack", "block"] if does == "attack or block" else ["block" if "block" in does else "attack"]):
        slot = "attacker" if does == "be blocked" else "object"
        option = f"(action (action {action}) (id ?option) ({slot} ?one))"
        ability.out.append(rule(f"{name}-in-combat-{n + 1}", [note, option if must else f"?action <- {option}", *pattern],
                                [f"(assert (obeys (option ?option) (object ?one) (requirement {action}s-if-able)))" if must
                                 else "(retract ?action)"]))
    return True


@effect(r"until your next turn, (.+) attacks? each combat if able and attacks? a player other than you if able")
def _all_goaded(ability, match):
    """As goad does, but it changes what must attack and not the creatures, so it covers those that arrive later (rule 611.2c)."""
    things, name = read_things(match[1]), ability.new_name()
    if things.kind != "permanent" or set(re.findall(r"\?[\w-]+", " ".join(things.tests))) - {"?c", "?self"}:
        raise Unread(match[0])
    ability.write([], [f"(assert (note (name {name}) (source ?self) (player ?c) (duration next-turn)))"])
    for n, (where, requirement) in enumerate((("", "goaded"), (" (defender ~?c) (attacked nil)", "goaded-elsewhere")), 1):
        ability.out.append(rule(f"{name}-attack-{n}", [
            f"(note (name {name}) (source ?self) (player ?c))", f"(action (action attack) (id ?option) (object ?one){where})", *things.pattern("one")],
            [f"(assert (obeys (option ?option) (object ?one) (requirement {requirement}) (source ?c)))"]))


MORE_BLOCKS = rf"(?:an additional(?: ({NUMBER}))? creatures?|(any number of creatures))"


def blocks_more(match):
    """The keyword for how many more attackers something can block (rule 509.1b)."""
    return f"blocks-more-{99 if match[3] else number(match[2]) if match[2] else 1}"


@effect(rf"(.+?) can block {MORE_BLOCKS} (this turn|until your next turn)")
def _block_more(ability, match):
    _for_a_while(ability, on_battlefield(several(ability, match[1])), f"layer 6 add-keywords {blocks_more(match)}", match[4])


@effect(r"all creatures able to block (.+?) this turn do so")
def _lure(ability, match):
    _for_a_while(ability, on_battlefield(what(ability, match[1])), "layer 6 add-keywords lure", "this turn")


@effect(r"double (?:the power of (.+)|(.+?)'s power) (until end of turn)")
def _double_power(ability, match):
    ref = on_battlefield(what(ability, match[1] or match[2]))
    _for_a_while(ability, ref, "layer 7c power (max 0 ?power) toughness 0", match[3],
                 [f"(permanent (id {ref.var}) (power ?power))"], reads=True)


@effect(rf"(.+?) can't ({'|'.join(sorted(CANT, key=len, reverse=True))}) (this turn|until your next turn)")
def _cant(ability, match):
    if _in_combat(ability, match[1], match[2], match[3]):
        return
    ref = on_battlefield(several(ability, match[1]))
    _for_a_while(ability, ref, f"layer 6 add-keywords {' '.join(CANT[match[2]])}", match[3])


@effect(r"(.+?) (attacks?|blocks?) this turn if able")
def _must(ability, match):
    if _in_combat(ability, match[1], "must " + match[2].rstrip("s"), "this turn"):
        return
    ref = on_battlefield(several(ability, match[1]))
    _for_a_while(ability, ref, "layer 6 add-keywords " + ("attacks" if "attack" in match[2] else "blocks") + "-if-able", "this turn")


@effect(r"(.+?) must be blocked (?:each combat )?this turn if able")
def _must_be_blocked(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    if ref.group:
        raise Unread(match[0])
    _for_a_while(ability, ref, "layer 6 add-keywords must-be-blocked", "this turn")


@effect(r"(.+?) becomes? (prepared|unprepared)")
def _prepared(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    ability.todo(ref.lhs, f"(action {match[2].lower()[:-1]}) (object {ref.var})", reads=ref.group)


@effect(r"gain control of (.+?) for as long as you control ~")
def _control_while(ability, match):
    """Ends for good once you don't (rule 611.2b)."""
    ref, name = on_battlefield(what(ability, match[1])), ability.new_name()
    ability.write(ref.lhs, [f"(assert (note (name {name}) (source ?self) (player ?c) (data {ref.var}) (timestamp ?t)))"], reads=ref.group)
    mine = "(permanent (id ?self) (controller ?c) (left FALSE))"
    ability.out.append(rule(f"{name}-lasts", [f"(logical (note (name {name}) (source ?self) (player ?c) (data ?e) (timestamp ?t))\n            {mine})"],
                            ["(assert (effect (source ?self) (timestamp ?t) (duration source) (affects ?e) (operations layer 2 controller ?c)))"]))
    ability.out.append(rule(f"{name}-ends", [f"?note <- (note (name {name}) (source ?self) (player ?c))", f"(not {mine})"], ["(retract ?note)"]))


@effect(r"gain control of (.+?)( until end of turn)?")
def _control(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    duration = "turn" if match[2] else "always"
    ability.write(ref.lhs, [f"(assert (effect (timestamp ?t) (duration {duration}) (affects {ref.var})",
                            "                (operations layer 2 controller ?c)))"], reads=ref.group)


@effect(r"(.+?) (?:doesn't|don't) untap during (?:its|their) controller's next untap step")
def _stays_tapped(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    ability.write(ref.lhs, [f"(assert (note (name stays-tapped) (data {ref.var})))"])


@effect(r"if (that creature|that permanent|it|a creature dealt damage this way|that creature or planeswalker) would die this turn, exile it instead")
def _exile_if_dies(ability, match):
    ref = on_battlefield(what(ability, "it" if match[1].startswith("a ") or " or " in match[1] else match[1]))
    ability.write(ref.lhs, [f"(assert (note (name exile-if-dies) (data {ref.var}) (duration turn)))"])


@effect(r"if it would leave the battlefield, exile it instead of putting it anywhere else")
def _exile_if_leaves(ability, match):
    ref = on_battlefield(pronoun(ability))
    ability.write(ref.lhs, [f"(assert (note (name exile-if-leaves) (data {ref.var})))"])


@effect(r"(.+) at the beginning of (the|your) next (end step|upkeep)")
def _at_next(ability, match):
    _later(ability, match[1], match[2], match[3])


@effect(r"(.+) at end of combat")
def _at_end_of_combat(ability, match):
    _later(ability, match[1], "the", "end-combat")


@effect(r"at the beginning of (the|your) next (end step|upkeep), (.+)")
def _at_next_first(ability, match):
    _later(ability, match[3], match[1], match[2])


def _later(ability, text, whose, step, lasts=""):
    """A delayed triggered ability. It remembers one thing, so several things have a trigger each. It waits for the next step of
    this kind, or the next of yours, or for the one with a tag."""
    name, ref = ability.new_name(), None
    if re.search(r"\b(?:it|its|them|that (?:card|creature|permanent|token|artifact)|those (?:cards|creatures|tokens|permanents))\b", text, re.I):
        ref = pronoun(ability)
        if ref.kind not in ("permanent", "zone-card"):
            raise Unread(text)
        if ref.var in ability.removed:
            ref = exiled(ref)
    seen = Ref("?about", kind=ref.kind, plural=ref.plural) if ref else None
    then = Ability(ability.card, name, ability.out, ability.facts, event={"it": ("", seen), "card": ("", seen)} if ref else {})
    then.it = then.remember("it") if ref else None
    _must_read(then, text)
    whose = {"the": "any", "your": "?c"}.get(whose.lower(), whose)
    data = f"{name} {step.split()[0].lower()} {whose} {ref.var if ref else 'nil'}"
    ability.write(ref.lhs if ref else [], [f"(assert (note (name later) (source ?self) (player ?c) (data {data}) (timestamp ?t){lasts}))"],
                  reads=bool(ref) and ref.group)


@effect(r"add an amount of \{([WUBRGC])\} equal to (.+?)( at the beginning of your next main phase)?")
def _add_amount(ability, match):
    """The amount is worked out now, even if the mana comes later."""
    value = quantity(ability, match[2])
    if not match[3]:
        return ability.todo(value.lhs, f"(action add-mana) (player ?c) (mana (mana-list {match[1]} {value.expr}))", reads=value.reads)
    name = ability.new_name()
    Ability(ability.card, name, ability.out, ability.facts).todo([], f"(action add-mana) (player ?c) (mana (mana-list {match[1]} ?much))")
    ability.write(value.lhs, [f"(assert (note (name later) (source ?self) (player ?c) (data {name} main ?c nil {value.expr}) (timestamp ?t)))"],
                  reads=value.reads)


@effect(rf"that (?:creature|planeswalker|permanent) enters with ({NUMBER}) additional ({COUNTER}) counters? on it(?: for each (.+))?")
def _enters_with_more(ability, match):
    """About a spell that isn't on the battlefield yet."""
    spell = that_spell(ability)
    many = multiply(Amount(str(number(match[1]))), how_many(ability, match[3]) if match[3] else Amount("1"))
    ability.write(many.lhs, [f"(assert (note (name enters-with-more) (source ?self) (data {spell.var} {match[2]} {many.expr}) (duration turn)))"], reads=many.reads)


def exiled(ref):
    """What this effect has just exiled, which is a new object there."""
    return Ref("?back", [*ref.lhs, f"(did (action move) (was {ref.var}) (to exile) (object ?back))"], "zone-card", ref.plural)


def returned(ref):
    """What this effect has just put onto the battlefield, which is a new object there."""
    before = [p for p in ref.lhs if not p.startswith(f"(zone-card (id {ref.var})")]  # it isn't there any more
    return Ref("?there", [*before, f"(did (action enter-battlefield) (was {ref.var}) (object ?there))"], plural=ref.plural, chosen=ref.chosen)


@effect(r"prevent all combat damage that would be dealt this turn by (.+)")
def _prevent_by(ability, match):
    """Which creatures those are is seen as they would deal it."""
    things, name = read_things(match[1]), ability.new_name()
    if things.kind != "permanent":
        raise Unread(match[0])
    ability.out.append(rule(name, [f"(note (name {name}) (source ?self) (player ?c))", "?line <- (todo (action damage) (combat TRUE) (source ?p))",
                                   *(p.replace(" (left FALSE)", "") for p in things.pattern("p"))], ["(retract ?line)"]))
    ability.write([], [f"(assert (note (name {name}) (source ?self) (player ?c) (duration turn)))"])


@effect(r"prevent all (combat )?damage that would be dealt( to you)? this turn")
def _prevent(ability, match):
    ability.write([], ["(assert (prevention (duration turn)" + (" (combat TRUE)" if match[1] else "")
                       + (" (to-player ?c)" if match[2] else "") + "))"])


# --- Damage ---

@effect(rf"(~|it) deals ({N}) damage to (.+?) and ({N}) damage to (.+)")
def _damage_twice(ability, match):
    _deal(ability, match[1], match[2], match[3], None)
    _deal(ability, match[1], match[4], match[5], None)


@effect(r"(target .+?|enchanted creature|equipped creature|that creature|it) deals damage equal to its power to (.+)")
def _bite(ability, match):
    """A creature that deals damage equal to its power, so nothing happens if it has gone."""
    source = on_battlefield(what(ability, match[1]))
    if source.plural or source.kind == "player" or source.var in ability.removed:
        raise Unread(match[0])
    var = f"?{ability.var()}-power"
    value = Amount(f"(max 0 {var})", ability.about_ref(source, "power", var), True)
    rules = len(ability.out)
    for part in re.split(r" and (?=each )", match[2]):
        _deal_to(ability, source, value, part)
    # "Each other creature" is each but the one that deals the damage.
    ability.out[rules:] = [text.replace("(neq ?all ?self)", f"(neq ?all {source.var})") for text in ability.out[rules:]]
    ability.it = source


@effect(rf"(~|it) deals? ({N}|that much|twice X) damage to (.+?)(?:, where X is (.+))?")
def _damage(ability, match):
    _deal(ability, match[1], match[2], match[3], match[4])


@effect(r"(~|it) deals? damage to (.+?) equal to (.+)")
def _damage_equal(ability, match):
    _deal(ability, match[1], "X", match[2], match[3])


@effect(r"(~|it) deals? damage equal to (.+?) to (.+)")
def _damage_equal_first(ability, match):
    _deal(ability, match[1], "X", match[3], "~'s power" if match[1] == "~" and match[2] == "its power" else match[2])


def _deal(ability, source, many, text, x):
    text, times = for_each(ability, text)
    source = SELF if source == "~" else pronoun(ability)
    if source.plural or source.kind == "player":
        raise Unread("the source of this damage")
    kept, outer = ability.it, ability.x
    if x:
        ability.x = quantity(ability, x)
    value = multiply(amount(ability, many), times)
    ability.x = outer
    for part in re.split(r" and (?=each |(?:~|it) deals )", text):
        _deal_to(ability, source, value, part)
    ability.it = ability.it or kept


def _deal_to(ability, source, value, text):
    if text.lower() == "them" and not (ability.it and ability.it.plural) and (ability.they or "player" in ability.event):
        text = "they"
    if re.fullmatch(WHO, text, re.I):
        refs = [(who(ability, text), "player")]
    else:
        ref = what(ability, text)
        if ref.any_target:
            slot = ref.lhs[0].split("(object")[0]
            refs = [(ref, "object"), (Ref(ref.var, [f"{slot}(player {ref.var}&~nil))"], "player"), "player")]
        else:
            refs = [(on_battlefield(ref), "object")]
    for ref, slot in refs:
        lhs = list(dict.fromkeys([*source.lhs, *ref.lhs, *value.lhs]))
        ability.todo(lhs, f"(action damage) (source {source.var}) ({slot} {ref.var}) (amount {value.expr})",
                     reads=(ref.group or value.reads) and slot == refs[0][1])


@effect(rf"~ deals ({N}) damage divided as you choose among (one or two|one, two, or three|any number of|up to {NUMBER}) (targets|target .+)")
def _damage_divided(ability, match):
    many = "X" if match[1].upper() == "X" else number(match[1])
    anything = match[3].lower() == "targets"
    ref = _divided(ability, many, match[2], [read_things("creature, planeswalker, or battle" if anything else match[3][7:])],
                   player="any" if anything else None)
    slot = ref.lhs[0]
    ability.todo([slot], f"(action damage) (source ?self) (object {ref.var}) (amount ?share)")
    if anything:
        ability.todo([slot.replace("(object ", "(player ")], f"(action damage) (source ?self) (player {ref.var}) (amount ?share)")


@effect(r"(.+?) fights (.+)")
def _fight(ability, match):
    first, second = on_battlefield(what(ability, match[1])), on_battlefield(what(ability, match[2]))
    if first.plural or second.plural or first.var == second.var:
        raise Unread(match[0])
    if ability.changed:
        ability.next_step()
    for one, other in ((first, second), (second, first)):
        ability.todo([*first.lhs, *second.lhs, f"(permanent (id {one.var}) (power ?power) (types $? Creature $?) (left FALSE))",
                      f"(permanent (id {other.var}) (types $? Creature $?) (left FALSE))"],
                     f"(action damage) (source {one.var}) (object {other.var}) (amount (max 0 ?power))")


# --- Instructions to players ---

@effect(r"you and (target (?:player|opponent)|that player) each (\w+)( .+)?")
def _both(ability, match):
    they, verb, rest = match.groups()
    if verb.lower() not in ("draw", "gain", "lose", "discard", "mill", "create", "sacrifice"):
        raise Unread(match[0])
    _must_read(ability, f"you {verb}{rest or ''}")
    _must_read(ability, f"{they} {verb}s{rest or ''}")


def _give_amount(ability, player, action, slot, value, extra=""):
    lhs = [*player.lhs, *value.lhs]
    line = f"(assert (todo (action {action}) (player {player.var}) ({slot} {value.expr}){extra}))"
    ability.write(lhs, [line if value.fixed else f"(if (> {value.expr} 0) then {line})"], reads=value.reads)


@effect(rf"(?:({WHO}) )?draws? ({N}|that many) (?:additional )?cards?(?: for each (.+)|, where X is (.+))?")
def _draw(ability, match):
    value = _worth(ability, match[2], match[3], match[4])
    _give_amount(ability, who(ability, match[1] or "you"), "draw", "count", value)


def _worth(ability, many, each, x):
    outer = ability.x
    if x:
        ability.x = quantity(ability, x)
        outer = ability.x if ability.x.settled else outer
    value = amount(ability, many)
    ability.x = outer
    return multiply(value, how_many(ability, each)) if each else value


@effect(rf"(?:({WHO}) )?draws? cards equal to (.+)")
def _draw_equal(ability, match):
    value = quantity(ability, match[2])
    _give_amount(ability, who(ability, match[1] or "you"), "draw", "count", value)


@effect(rf"(?:({WHO}) )?(gain|lose)s? ({N}|that much|twice X) life(?: for each (.+)|, where X is (.+))?")
def _life(ability, match):
    player = who(ability, match[1] or "you")  # first, since X may be about "creatures they control"
    _give_amount(ability, player, f"{match[2].lower()}-life", "amount", _worth(ability, match[3], match[4], match[5]))


@effect(rf"(?:({WHO}) )?(gain|lose)s? life equal to (.+)")
def _life_equal(ability, match):
    player = who(ability, match[1] or "you")  # first, since this may be about "the life they lost"
    _give_amount(ability, player, f"{match[2].lower()}-life", "amount", quantity(ability, match[3]))


@effect(rf"(?:({WHO}) )?(gain|lose)s? half (?:your|their) life, rounded (up|down)")
def _half_life(ability, match):
    player = who(ability, match[1] or "you")
    half = "(div (+ (max 0 ?life) 1) 2)" if match[3].lower() == "up" else "(div (max 0 ?life) 2)"
    _give_amount(ability, player, f"{match[2].lower()}-life", "amount", Amount(half, [f"(player (id {player.var}) (life ?life))"], True))


@effect(rf"({WHO}|your opponents|players) can't gain life (this turn|for the rest of the game)")
def _no_life(ability, match):
    player = who(ability, {"your opponents": "each opponent", "players": "each player"}.get(match[1].lower(), match[1]))
    ability.write(player.lhs, [f"(assert (note (name no-life-gain) (data {player.var}){' (duration turn)' if 'turn' in match[2] else ''}))"])


@effect(r"if a player is dealt damage this way, they (.+)")
def _if_a_player_was_hurt(ability, match):
    ability.they = Ref("?hurt", ["(did (action damage) (player ?hurt&~nil))"], "player")
    _must_read(ability, f"they {match[1]}")


@effect(rf"(?:({WHO}) )?(mill|discard|scry|surveil)s? ({N}|that many)(?: cards?)?(?:, where X is (.+))?")
def _cards(ability, match):
    if ("card" in match[0]) != (match[2].lower() in ("mill", "discard")):
        raise Unread(match[0])
    value = _worth(ability, match[3], None, match[4])
    _give_amount(ability, who(ability, match[1] or "you"), match[2].lower(), "count", value)
    ability.milled = match[2].lower() == "mill"


@effect(rf"discover ({N})(?:, where X is (.+))?")
def _discover(ability, match):
    value = _worth(ability, match[1], None, match[2])
    ability.todo(value.lhs, f"(action dig-until) (player ?c) (without Land) (ability cast-discovered) (amount {value.expr})", reads=value.reads)


@long_effect(rf"(?:([^.]+), then |({WHO}) )exiles? cards from the top of (?:your|their) library until (?:you|they) exile an? (.+?) card( with a different name than that spell)?\. "
             r"(?:You|They) may cast (?:that card|it) without paying its mana cost\. "
             r"(?:Then (?:they|you) put|Put) the exiled cards(?: not cast this way)? on the bottom of (?:your|their) library in a random order")
def _dig_for_a_spell(ability, match):
    first, whom, kind, unlike = match.groups()
    spell = ability.it
    if first:
        _must_read(ability, first)
        ability.waiting = True  # the cards that go first must be gone
        whom = "they"
    player = who(ability, whom)
    if unlike and (spell is None or spell.kind != "stack-item") or player.plural or kind != "nonland":
        raise Unread(match[0])
    name = ability.new_name()
    ability.todo([*player.lhs, *(spell.lhs if unlike else [])], f"(action dig-until) (player {player.var}) (without Land) (ability {name})"
                 + (f" (unlike {spell.var})" if unlike else ""))
    ability.branch(name, lambda: ability.todo(["(chosen (object ?card))", "(resolving (asked ?asked))"], "(action cast) (object ?card) (player ?asked)"))
    ability.it = None


@long_effect(r"(target .+?)'s controller sacrifices it, then (creates? [^.]+)")
def _controller_sacrifices(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    player = who(ability, "its controller")
    ability.todo(player.lhs, f"(action sacrifice) (object {ref.var})")
    ability.removed[ref.var] = ability.step
    _must_read(ability, f"that player {match[2]}")


@effect(rf"(?:({WHO}) )?discards? (?:all the cards in )?(?:your|their) hand, then (draws?|creates?) that many (.+)")
def _discard_hand_then(ability, match):
    """The same player does both, once for each card that they discarded."""
    if ability.changed:
        raise Unread(match[0])
    whom, outer = match[1] or "you", ability.amount
    player = who(ability, whom)
    _give_amount(ability, player, "discard", "count", Amount("1000"))
    ability.next_step()
    ability.amount = Amount(f"(length$ (find-all-facts ((?f did)) (and (eq ?f:action move) (eq ?f:from hand) (eq ?f:player {player.var}))))", [], True)
    _must_read(ability, f"{'that player' if whom.lower().startswith('target') else whom} {match[2]} that many {match[3]}")
    ability.amount = outer


@effect(rf"(?:({WHO}) )?mills? half (?:your|their) library, rounded (up|down)")
def _mill_half(ability, match):
    player = who(ability, match[1] or "you")
    many = "(div ?library 2)" if match[2].lower() == "down" else "(div (+ ?library 1) 2)"
    _give_amount(ability, player, "mill", "count", Amount(many, [f"(player (id {player.var}) (library ?library))"], True))


@effect(rf"(?:(up to )?({NUMBER})|(any number of)) target (player|opponent)s each (.+)")
def _several_players(ability, match):
    few, many, every, kind, does = match.groups()
    most = "99" if every else str(number(many))
    ability.they = ability.target([], "0" if few or every else most, most, player="opponent" if kind.lower() == "opponent" else "any")
    ability.they.plural = True
    _must_read(ability, f"they {does}")


@effect(rf"you ((?:return|put|destroy|exile|tap|untap|counter|search) .+)")
def _you_do(ability, match):
    _must_read(ability, match[1])


@effect(rf"(?:({WHO}) )?discards? (?:your|their) hand")
def _discard_hand(ability, match):
    _give_amount(ability, who(ability, match[1] or "you"), "discard", "count", Amount("1000"))


@effect(rf"({WHO} )?sacrifices? ({NUMBER}) (.+?)(?: of (?:their|your) choice)?(?: with the greatest (power|toughness|mana value) among (.+?) (?:they|you) control)?")
def _sacrifice(ability, match):
    player = who(ability, (match[1] or "you").strip())
    many = number(match[2])
    things = read_things(match[3])
    if things.kind != "permanent" or "{controller}" in " ".join(things.tests):
        raise Unread(match[0])
    things.add("(eq {controller} ?c)")  # as rules see the choice, ?c is the player choosing
    if match[4]:
        slot, others = match[4].lower().replace(" ", "-"), read_things(match[5])
        others.add("(eq {controller} ?c)")
        things.add(f"(= {{{slot}}} (greatest-of (find-all-facts ((?f {others.kind})) {others.query()}) {slot}))")
    ability.choose(player, things, many, many, "Choose what to sacrifice.",
                   lambda chosen: act(ability, chosen, "(action sacrifice) (object {})", leaves=True))
    ability.it = None


@effect(rf"(?:({WHO}) )?takes? ({NUMBER}) extra turns? after this one")
def _extra_turn(ability, match):
    player = who(ability, match[1] or "you")
    if player.plural:
        raise Unread(match[0])
    ability.todo(player.lhs, f"(action extra-turn) (player {player.var}) (count {number(match[2])})")


PHASES = {"beginning": "beginning", "combat": "combat", "main": "main-2"}
ADDED_STEPS = {"upkeep": "upkeep", "draw": "draw", "end": "end"}


@effect(rf"(?:there(?: is| are|'s)|({WHO}) gets?) ({N}|that many) additional (?:(beginning|combat|main) phases?|(upkeep|draw|end) steps?) "
        r"after this (step|phase|one)")
def _extra_step(ability, match):
    if (match[5] == "step") > bool(match[4]) or match[5] == "one" and match[4]:
        raise Unread(match[0])
    line = f"(action extra-phase) (step {PHASES[match[3].lower()]})" if match[3] else f"(action extra-step) (step {ADDED_STEPS[match[4].lower()]})"
    line += " (after phase)" if match[4] and match[5] == "phase" else ""
    _give_steps(ability, match, line)


@long_effect(r"(?:if ([^,.]+), )?(?:there's an additional combat phase after this phase|after this phase, there is an additional combat phase)\. "
             r"At the beginning of that combat, ([^.]+)")
def _extra_combat_then(ability, match):
    """The combat has a tag of its own, which the delayed trigger waits for."""
    tag = f"(sym-cat {ability.new_name()}- ?t)"
    ability.todo(condition(ability, match[1]) if match[1] else [], f"(action extra-phase) (step combat) (tag {tag})")
    _later(ability, match[2], tag, "begin-combat", " (duration turn)")


@effect(rf"after this (?:main |combat )?phase, there are ({N}) additional combat phases")
def _more_combats(ability, match):
    ability.todo([], f"(action extra-phase) (step combat) (count {number(match[1])})")


@effect(r"after this (?:main |combat )?phase, there is an additional (combat|main) phase(?: followed by an additional (main) phase)?|"
        r"there is an additional (combat) phase after this (?:phase|one)(?:,? followed by an additional (main) phase)?")
def _extra_phases(ability, match):
    for phase in (match[2] or match[4], match[1] or match[3]):  # the latest one made comes first (rule 500.8)
        if phase:
            ability.todo([], f"(action extra-phase) (step {PHASES[phase.lower()]})")


def _give_steps(ability, match, line):
    player = who(ability, match[1]) if match[1] else None  # who gets it, which only works in their own turn (rule 500.10a)
    value = amount(ability, match[2])
    given = f" (player {player.var})" if player else ""
    ability.todo([*(player.lhs if player else []), *value.lhs], f"{line} (count {value.expr}){given}")


@effect(r"venture into the dungeon")
def _venture(ability, match):
    ability.todo([], "(action venture) (player ?c)")


@effect(r"(?:you )?take the initiative")
def _take_initiative(ability, match):
    ability.todo([], "(action take-initiative) (player ?c)")


@effect(rf"({WHO}) gets? ({N}|that many) (poison|experience|rad) counters?")
def _player_counters(ability, match):
    _give_amount(ability, who(ability, match[1]), f"add-{match[3].lower()}", "amount", amount(ability, match[2]))


@effect(r"choose 1, 2,(?: 3,)*(?: 4,)*(?: 5,)* or (\d) at random")
def _random_number(ability, match):
    if [int(n) for n in re.findall(r"\d", match[0])] != list(range(1, int(match[1]) + 1)):
        raise Unread(match[0])
    ability.todo([], f"(action random-number) (count {match[1]})")
    ability.amount = Amount("?rolled", ["(did (action random-number) (amount ?rolled))"])


@effect(r"your life total can't change( and you gain protection from everything)? (this turn|until end of turn|until your next turn)")
def _life_cant_change(ability, match):
    for name in ["life-cant-change", *["player-protected"] * bool(match[1])]:
        ability.write([], [f"(assert (note (name {name}) (data ?c) {SPAN[match[2].lower()]}))"])


@effect(rf"({WHO}) (win|lose)s? the game")
def _game_over(ability, match):
    player = who(ability, match[1])
    ability.todo(player.lhs, f"(action {match[2].lower()}-game) (player {player.var})"
                 + (' (reason "a card said so")' if match[2].lower() == "lose" else ""))


@effect(r"add ((?:\{[WUBRGC]\})+)(?: for each (.+))?")
def _add_mana(ability, match):
    mana = re.findall(r"\{(\w)\}", match[1])
    if match[2]:
        times = how_many(ability, match[2])
        ability.todo(times.lhs, f"(action add-mana) (player ?c) (mana (mana-list {' '.join(mana)} {times.expr}))", reads=times.reads)
        if len(mana) > 1:
            raise Unread(match[0])
    else:
        ability.todo([], f"(action add-mana) (player ?c) (mana {' '.join(mana)})")


@effect(r"add ((?:\{[WUBRGC]\}(?:, or |, | or )?){2,})(?: for each (.+))?")
def _add_mana_of(ability, match):
    mana = re.findall(r"\{(\w)\}", match[1])
    if len(re.split(r", or |, | or ", match[1])) != len(mana):
        raise Unread(match[0])
    times = how_many(ability, match[2]) if match[2] else Amount("1")
    ability.todo(times.lhs, f"(action add-mana-of) (player ?c) (mana {' '.join(mana)}) (count {times.expr})", reads=times.reads)


@effect(rf"add ({N}|that much) mana in any combination of ((?:\{{[WUBRGC]\}}(?:, and/or |, | and/or )?){{2,}})")
def _add_combination(ability, match):
    many = amount(ability, match[1])
    ability.todo(many.lhs, f"(action add-mana-of) (player ?c) (mana {' '.join(re.findall(r'{(.)}', match[2]))}) (count {many.expr})", reads=many.reads)


@long_effect(r"(add [^.]+)\. Until end of turn, you don't lose this mana as steps and phases end")
def _add_lasting_mana(ability, match):
    first = len(ability.out)
    _must_read(ability, match[1])
    ability.out[first:] = [re.sub(r"\(action add-mana(-of)?\)", r"\g<0> (duration turn)", text) for text in ability.out[first:]]


@effect(r"add X mana of any one color, where X is (.+)")
def _add_much_of_any(ability, match):
    value, name = quantity(ability, match[1]), ability.new_name()
    ability.write([], [f"(assert (todo (action choose-color) (player ?c) (ability {name})))"])
    ability.branch(name, lambda: ability.todo(["(resolving (color ?color))", *value.lhs], f"(action add-mana) (player ?c) (mana (mana-list ?color {value.expr}))"))


@effect(r"add (one|two|three|four|five) mana of any (?:one )?color")
def _add_any_mana(ability, match):
    many = number(match[1])
    if (many > 1) != ("any one" in match[0]):
        raise Unread(match[0])
    name = ability.new_name()
    ability.write([], [f"(assert (todo (action choose-color) (player ?c) (ability {name})))"])
    ability.branch(name, lambda: ability.todo(["(resolving (color ?color))"], "(action add-mana) (player ?c) (mana" + " ?color" * many + ")"))


# --- Libraries ---

SEARCH = (rf"(?:({WHO}) )?search(?:es)? (?:your|their) library for (?:an?|(?:up to )?({NUMBER})) (?:(.+?) )?cards?( with [^,]+?| named ⟨[^⟩]+⟩)?,? (?:and )?"
          r"(?:reveal (?:it|that card|them|those cards),? )?(?:and )?"
          r"put (?:it|that card|them|those cards|(one onto the battlefield tapped and the other)) "
          r"(into (?:your|their) (?:hand|graveyard)|onto the battlefield)( tapped)?"
          r"(?:,? then shuffle|, then that player shuffles)")


@long_effect(rf"search ({WHO})'s library for an? (.+?) card and put (?:that card|it) onto the battlefield under your control(?:\. Then|, then) that player shuffles")
def _search_theirs(ability, match):
    player = who(ability, match[1])
    if player.plural:
        raise Unread(match[0])
    ability.todo(player.lhs, f"(action search) (player ?c){_reveals(match[0])} (whose {player.var}) (count 1) {_library_card(match[2])} (to battlefield)")


@long_effect(r"search your library for an? (?:(.+?) )?card with mana value (\d+), reveal it, and put it into your hand\. "
             r"Then repeat this process for \1 cards with mana values ((?:\d+, )*\d+,? and \d+)\. Then shuffle")
def _search_for_each(ability, match):
    wanted = _library_card(match[1]) if match[1] else ""
    for value in [match[2], *re.findall(r"\d+", match[3])]:
        ability.todo([], f"(action search) (player ?c){_reveals(match[0])} (count 1) {wanted} (exact {value}) (to hand) (shuffle FALSE)")
    ability.next_step()
    ability.todo([], "(action shuffle) (player ?c)")


@effect(r"search your library for up to X (?:(.+?) )?cards?, where X is (.+), put (?:them|those cards) (onto the battlefield|into your hand)( tapped)?, then shuffle")
def _search_for_x(ability, match):
    many = quantity(ability, match[2])
    ability.todo(many.lhs, f"(action search) (player ?c){_reveals(match[0])} (count {many.expr}) {_library_card(match[1]) if match[1] else ''} "
                 f"(to {'hand' if 'hand' in match[3] else 'battlefield'})" + (" (tapped TRUE)" if match[4] else ""), reads=many.reads)


@effect(SEARCH)
def _search(ability, match):
    player = who(ability, match[1] or "you")
    many = number(match[2]) if match[2] else 1
    wanted = _library_card((match[3] or "") + (match[4] or ""), ability)
    to = "battlefield" if "onto" in match[6] else match[6].split()[-1].lower()
    tapped = " (tapped TRUE)" if match[7] else ""
    if match[5]:
        if many != 2 or to != "hand":
            raise Unread(match[0])
        to, tapped = "battlefield", " (tapped TRUE) (rest hand)"
    ability.todo(player.lhs, f"(action search) (player {player.var}){_reveals(match[0])} (count {many}) {wanted} (to {to}){tapped}")


@long_effect(r"search your library and/or graveyard for an? (?:(.+?) )?card( with [^,]+?| named ⟨[^⟩]+⟩)?,? (?:reveal it,? )?and put it "
             r"(onto the battlefield|into your hand)( tapped)?\. If you search your library this way, shuffle")
def _search_either_place(ability, match):
    wanted = _library_card((match[1] or "") + (match[2] or ""), ability)
    ability.todo([], f"(action search) (player ?c){_reveals(match[0])} (count 1) (from either) {wanted} (to {'hand' if 'hand' in match[3] else 'battlefield'})"
                 + (" (tapped TRUE)" if match[4] else ""))


@long_effect(rf"search your library for ({NUMBER}) (.+?) cards and reveal them\. If you reveal \1 cards with different names, choose one of them at random and "
             r"put that card into your hand\. Shuffle the rest into your library")
def _search_for_unalike(ability, match):
    many = number(match[1])
    ability.todo([], f"(action search) (player ?c) (count {many}) {_library_card(match[2])} (reveals taken) (to hand) (unalike {many})")
    ability.it = None


@long_effect(r"the owner of (target .+?) shuffles it into their library, then reveals the top card of their library\. "
             r"If it's an? (.+?) card, they put it onto the battlefield")
def _shuffled_for_the_top_card(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    owner = who(ability, "its owner")
    ability.todo(owner.lhs, f"(action move) (object {ref.var}) (to library)")
    ability.todo(owner.lhs, f"(action shuffle) (player {owner.var})")
    ability.todo(owner.lhs, f"(action reveal-until) (player {owner.var}) (count 1) {_library_card(match[2])} (to battlefield) (rest top)")
    ability.removed[ref.var] = ability.step


@effect(r"shuffle ~ into its owner's library")
def _shuffle_itself(ability, match):
    """The spell, as it resolves. A copy of one ceases to exist there."""
    if not ability.spell:
        raise Unread(match[0])
    ability.todo([], "(action move) (object ?spell) (to library)", reads=True)
    ability.next_step()
    ability.todo(["(did (action move) (to library) (object ?there) (player ?owner))"], "(action shuffle) (player ?owner)")


@long_effect(r"search your library for an? (.+?) card with mana value X or less, where X is ([^.]+)\. "
             r"Put that card (onto the battlefield|into your hand)( tapped)?, then shuffle")
def _search_up_to(ability, match):
    most = quantity(ability, match[2])
    ability.todo(most.lhs, f"(action search) (player ?c){_reveals(match[0])} (count 1) {_library_card(match[1])} (amount {most.expr}) "
                 f"(to {'hand' if 'hand' in match[3] else 'battlefield'})" + (" (tapped TRUE)" if match[4] else ""), reads=most.reads)


@long_effect(r"search your library for an? (.+?) card and reveal it\. Put it onto the battlefield( tapped)? if it's an? (\w+) card\. "
             r"Otherwise, put it into your hand\. Then shuffle")
def _search_either(ability, match):
    if match[3].lower() not in CARD_TYPES:
        raise Unread(match[0])
    ability.todo([], f"(action search) (player ?c){_reveals(match[0])} (count 1) {_library_card(match[1])} (to battlefield) (only {CARD_TYPES[match[3].lower()]}) (rest hand)"
                 + (" (tapped TRUE)" if match[2] else ""))


@effect(rf"search your library for an? (?:(.+?) )?card,(?: reveal (?:it|that card),)? then shuffle and put (?:it|the card|that card) on top")
def _search_to_top(ability, match):
    wanted = _library_card(match[1]) if match[1] else ""
    ability.todo([], f"(action search) (player ?c){_reveals(match[0])} (count 1) {wanted} (to library)")


@effect(r"your opponents can't cast spells this turn|each opponent can't cast spells this turn")
def _silence(ability, match):
    ability.write(["(player (id ?each&~?c))"], ["(assert (note (name cant-cast) (data ?each) (duration turn)))"])


@effect(r"double your life total")
def _double_life(ability, match):
    ability.todo(["(player (id ?c) (life ?life&:(> ?life 0)))"], "(action gain-life) (player ?c) (amount ?life)", reads=True)


@effect(r"(unlock a locked|lock or unlock a) door of (.+)")
def _use_door(ability, match):
    ref = what(ability, match[2])
    if ref.kind != "permanent" or ref.plural:
        raise Unread(match[0])
    ability.todo(ref.lhs, f"(action {'unlock' if 'locked' in match[1] else 'lock-or-unlock'}) (player ?c) (object {ref.var})")


@effect(r"you may play an additional land this turn")
def _extra_land(ability, match):
    ability.write([], ["(assert (note (name extra-land) (source ?self) (player ?c) (duration turn)))"])


PERMANENT_TYPES = [name for name in dict.fromkeys(CARD_TYPES.values()) if name not in SPELL_TYPES]


def _library_card(text, ability=None):
    """Which cards in a hand or library fit, as slots of a to-do line. Each slot lists alternatives. `ability` gives X its value."""
    if text.strip() == "land with a basic land type":
        return f"(either {' or '.join(f'Land {name}' for name in sorted(LANDS))})"
    try:
        return _one_kind(text, ability)
    except Unread:
        return f"(either {_either_kind(text)})"


def _either_kind(text):
    """ "red creature card or an artifact creature": each kind as words that must all fit."""
    kinds = []
    for kind in re.split(r" cards? or (?:an? )?", text):
        words = [COLORS.get(word) or CARD_TYPES.get(word) or SUPERTYPES.get(word) or SUBTYPES.get(word) for word in kind.split()]
        if not words or None in words:
            raise Unread(text)
        kinds.append(" ".join(words))
    return " or ".join(kinds)


def _one_kind(text, ability):
    slots = {}
    text = text.strip()
    if ability and ability.x and not ability.x.lhs and (match := re.fullmatch(r"(.*?) ?with mana value X or less", text)):
        slots["amount"], text = [ability.x.expr], match[1]
    if match := re.fullmatch(r"(.*?) ?named ⟨(.+)⟩", text):
        slots["name"], text = [f'"{match[2]}"'], match[1]
    if match := re.fullmatch(r"(.*?) ?with (power|toughness|mana value) (\d+)(?: or less)", text):
        slots["amount" if match[2] == "mana value" else match[2]] = [match[3]]
        text = match[1]
    if match := re.fullmatch(r"(.*?) ?with mana value (\d+)", text):
        slots["exact"], text = [match[2]], match[1]
    while match := re.match(r"(basic|legendary|snow|white|blue|black|red|green|non(?:land|creature|artifact|legendary)),? ?", text, re.I):
        word = match[1].lower()
        if word in COLORS:
            slots.setdefault("colors", []).append(COLORS[word])
        elif word.startswith("non") and word[3:] in CARD_TYPES:
            slots.setdefault("without", []).append(CARD_TYPES[word[3:]])
        elif word.startswith("non") or "supertypes" in slots:
            raise Unread(text)
        else:
            slots["supertypes"] = [word.capitalize()]
        text = text[match.end():]
    if len(slots.get("colors", [])) > 1:
        raise Unread(text)
    if text == "permanent":
        slots["types"], text = PERMANENT_TYPES, ""
    for word in re.split(r", or |, | or ", text) if text else []:
        if word.lower() in CARD_TYPES:
            slots.setdefault("types", []).append(CARD_TYPES[word.lower()])
        elif word in SUBTYPES:
            slots.setdefault("subtypes", []).append(SUBTYPES[word])
        else:
            raise Unread(text)
    if "types" in slots and "subtypes" in slots:
        raise Unread(text)
    return " ".join(f"({slot} {' '.join(names)})" for slot, names in slots.items())


# --- The top of a library, and cards from hand ---

def _reveals(text):
    """Which of the cards that a player looks at in a library everyone sees."""
    return " (reveals all)" if re.match("(?:then )?reveal the top", text, re.I) else " (reveals taken)" if re.search(r"\breveal\b", text, re.I) else ""


LOOK = rf"(?:look at|reveal) the top ({N}) cards of your library(?:, where X is ([^.]+?))?"
REST = (r"(?:(?:\. Put|,? and| and put|, then put) the (?:rest|other)(?: of (?:them|the cards|those cards))?"
        r"|\. Then put all cards revealed this way that weren't put onto the battlefield) "
        r"(on the bottom(?: of your library)?(?: in any order| in a random order)?|into your graveyard|(?:back )?on top of your library in any order)")
ENDS = {"graveyard": "graveyard", "top": "top", "any order": "bottom-ordered"}


def _dig(ability, text, many, x, wanted, least, most, to, tapped, rest, more=""):
    count = _worth(ability, many, None, x)
    where = next((end for words, end in ENDS.items() if words in rest), "bottom")
    ability.todo(count.lhs, f"(action dig) (player ?c) (count {count.expr}) {wanted} (least {least}) (most {most}) "
                 f"(to {'hand' if 'hand' in to else 'battlefield'}){' (tapped TRUE)' if tapped else ''} (rest {where}){more}{_reveals(text)}", reads=count.reads)


@long_effect(r"(?:look at|reveal) the top card of your library\. If it's an? (.+?) card, (you may )?(?:reveal it and )?put it (into your hand|onto the battlefield)( tapped)?"
             r"(?:\. Otherwise, put (?:it|that card) (into your hand|into your graveyard|on the bottom of your library))?")
def _top_card(ability, match):
    kind, may, to, tapped, rest = match.groups()
    if may and rest:
        raise Unread(match[0])  # they may leave a card that fits, which isn't what "otherwise" is about
    where = {None: "top", "into your hand": "hand", "into your graveyard": "graveyard", "on the bottom of your library": "bottom"}[rest]
    ability.todo([], f"(action dig) (player ?c) (count 1) {_library_card(kind)} (least {0 if may else 1}) (most 1) "
                 f"(to {'hand' if 'hand' in to else 'battlefield'}){' (tapped TRUE)' if tapped else ''} (rest {where}){_reveals(match[0])}")
    ability.it = None


@long_effect(rf"({WHO}) reveals (?:their|your) hand\. You (may )?choose an? (?:(.+?) )?card from it\. "
             r"(?:That player discards that card|(Exile) that card)")
def _pick_from_hand(ability, match):
    player = who(ability, match[1])
    kind = re.sub(r"(non\w+), (?=non)", r"\1 ", match[3] or "")
    if player.plural:
        raise Unread(match[0])
    ability.todo(player.lhs, f"(action take-from-hand) (player ?c) (whose {player.var}) {_library_card(kind)} (least {0 if match[2] else 1}) "
                 f"(to {'exile' if match[4] else 'graveyard'})")
    ability.it = None


@long_effect(LOOK + rf"\. (You may )?put (up to )?({NUMBER}) of (?:them|those cards) (into your hand|onto the battlefield)( tapped)?" + REST)
def _look_and_take(ability, match):
    many, x, may, few, most, to, tapped, rest = match.groups()
    most = number(most)
    _dig(ability, match[0], many, x, "", 0 if may or few else most, most, to, tapped, rest)


@long_effect(rf"look at the top ({N}) cards of your library, (manifest|cloak) ({NUMBER}) of them, (and put the rest .+)")
def _look_and_put_down(ability, match):
    many = number(match[3])
    if not (rest := re.fullmatch(REST, " " + match[4].rstrip("."))):
        raise Unread(match[0])
    _dig(ability, match[0], match[1], None, "", many, many, "battlefield", "", rest[1], f" (face-down {match[2].lower()})")


@long_effect(rf"look at the top ({N}) cards of (target (?:player|opponent))'s library\. Put one (?:of them )?back and the rest into that player's graveyard")
def _keep_one_of_theirs(ability, match):
    player, many = who(ability, match[2]), amount(ability, match[1])
    ability.todo([*player.lhs, *many.lhs], f"(action dig) (player ?c) (whose {player.var}) (count {many.expr}) (least 1) (to library) (rest graveyard)")


@long_effect(r"look at the top card of (target (?:player|opponent))'s library\. You may put that card on the bottom of that player's library")
def _maybe_bottom_theirs(ability, match):
    player = who(ability, match[1])
    ability.todo(player.lhs, f"(action dig) (player ?c) (whose {player.var}) (count 1) (to library) (bottom TRUE) (rest top)")
    ability.it = None


@effect(r"exile all cards from (.+?)(?:'s)? library")
def _exile_library(ability, match):
    player = who(ability, match[1].replace("your", "you"))
    ability.todo(player.lhs, f"(action exile-top) (player {player.var}) (count 1000000) (ability {ability.new_name()})")
    ability.it = None


@effect(rf"(?:({WHO}) )?shuffles? (?:your|their) (hand|graveyard) into (?:your|their) library")
def _shuffle_hand_in(ability, match):
    player = who(ability, match[1] or "you")
    ability.todo(player.lhs, f"(action shuffle) (player {player.var}) (from {match[2].lower()})")
    ability.it = None


@long_effect(r"exile any number of cards from your hand face down\. Put that many cards from the top of your library into your hand\. "
             r"Then look at the exiled cards and put them on top of your library in any order")
def _swap_with_library(ability, match):
    name = ability.new_name()
    ability.write([], [f'(assert (todo (action choose) (player ?c) (from hand) (count 1000000) (least 0) (ability {name}) (reason "Exile which cards?")))'])

    def swap():
        ability.write(["(chosen (object ?card))"], ["(assert (todo (action move) (object ?card) (to exile) (face-down TRUE)))"])
        ability.write(["(exists (chosen))"], ["(assert (todo (action take-top) (player ?c) (count (length$ (all-chosen)))))"])
        ability.next_step()
        ability.write(["(exists (did (action move) (from hand) (to exile)))"],
                      ["(assert (todo (action to-library) (objects (exiled-this-way none)) (bottom FALSE)))"])
    ability.branch(name, swap)
    ability.it = None


@long_effect(rf"for each (player|opponent), choose an? (.+?) card in that player's graveyard\. Put those cards onto the battlefield( tapped)? under your control")
def _one_from_each_graveyard(ability, match):
    things, name = read_things(f"{match[2]} card in a graveyard"), ability.new_name()
    things.add("(eq {owner} ?each)")
    each = "?each" if match[1].lower() == "player" else "?each&~?c"
    ability.write([f"(player (id {each}))"], [f"(bind ?found (ids-of (find-all-facts ((?f zone-card)) {things.query()})))", "(if (> (length$ ?found) 0) then",
                  f"   (assert (todo (action choose) (player ?c) (count 1) (least 1) (objects ?found) (ability {name})",
                  '                 (reason "Choose a card from this graveyard."))))'], reads=True)
    ability.branch(name, lambda: ability.todo(["(chosen (object ?card))"], "(action move) (object ?card) (to battlefield) (controller ?c)"
                                              + (" (tapped TRUE)" if match[3] else "")))
    ability.it = None


@long_effect(LOOK + rf"\. You may (?:reveal|put) (up to )?({NUMBER}|any number of) (?:(.+?) )?cards?( with [^,.]+?)? from among (?:them|those cards)"
             r"(?:,? and put (?:it|them|that card|those cards))? (into your hand|onto the battlefield)( tapped)?" + REST)
def _look_for(ability, match):
    many, x, few, most, kind, limit, to, tapped, rest = match.groups()
    _dig(ability, match[0], many, x, _library_card((kind or "") + (limit or ""), ability), 0, 1000 if most.lower() == "any number of" else number(most),
         to, tapped, rest)


@long_effect(LOOK.replace(f"the top ({N}) cards of", f"(?:the top ({N})|(that many)) cards (?:of|from the top of)")
             + r"\. You may put an? (\w+) card and/or an? (\w+) card from among (?:them|those cards) (into your hand|onto the battlefield)( tapped)?" + REST)
def _look_for_one_of_each(ability, match):
    top, many, x, first, second, to, tapped, rest = match.groups()
    kinds = [CARD_TYPES.get(kind.lower()) for kind in (first, second)]
    if None in kinds:
        raise Unread(match[0])
    _dig(ability, match[0], top or many, x, f"(types {' '.join(kinds)})", 0, 2, to, tapped, rest, " (one-each TRUE)")


@long_effect(LOOK + rf"\. Put all (.+?) cards (?:revealed this way|from among them) (into your hand|onto the battlefield)( tapped)?" + REST)
def _take_all(ability, match):
    many, x, kind, to, tapped, rest = match.groups()
    _dig(ability, match[0], many, x, _library_card(kind), 1000, 1000, to, tapped, rest)


@effect(LOOK + r",? (?:then|and) put them back in any order")
def _reorder(ability, match):
    _dig(ability, match[0], match[1], match[2], "", 0, 0, "hand", None, "top")


@effect(rf"(you may )?put (an?|up to (?:{NUMBER})|any number of) (?:(.+?) )?cards?( with [^,.]+?)? from your hand onto the battlefield( tapped)?")
def _from_hand(ability, match):
    may, many, kind, limit, tapped = match.groups()
    if not may and many.lower() in ("a", "an"):
        raise Unread(match[0])
    most = 1000 if many.lower() == "any number of" else number(many.split()[-1])
    _choose_in_hand(ability, 0, most, _library_card((kind or "") + (limit or ""), ability), "Choose what to put onto the battlefield.",
                    "(action move) (object ?chosen) (to battlefield) (controller ?c)" + (" (tapped TRUE)" if tapped else ""))
    if most == 1:
        ability.it = Ref("?there", ["(did (action enter-battlefield) (from hand) (object ?there))"])


@effect(rf"put ({NUMBER}) cards? from your hand on (?:the )?(top|bottom) of your library(?: in any order)?")
def _hand_to_library(ability, match):
    many = number(match[1])
    _choose_in_hand(ability, many, many, "", f"Choose what to put on the {match[2]}. The last one ends up "
                    + ("on top." if match[2] == "top" else "at the very bottom."),
                    "(action move) (object ?chosen) (to library)" + (" (bottom TRUE)" if match[2] == "bottom" else ""))


def _choose_in_hand(ability, least, most, wanted, reason, line):
    name = ability.new_name()
    ability.write([], [f'(assert (todo (action choose) (player ?c) (from hand) {wanted} (count {most}) (least {least}) (ability {name})',
                       f'              (reason "{reason}")))'])
    ability.latest_choice = None
    ability.branch(name, lambda: ability.todo(["(chosen (object ?chosen))"], line))
    ability.it = None


@effect(rf"({WHO}) shuffles?|shuffle(?: your library)?")
def _shuffle(ability, match):
    player = who(ability, match[1] or "you")
    ability.todo(player.lhs, f"(action shuffle) (player {player.var})")


# --- Tokens ---

@effect(rf"(?:({WHO}) )?creates? ({N}|that many) (tapped )?(Treasure|Clue|Food|Mutagen|Blood|Map) tokens?(?: for each (.+)|, where X is (.+))?")
def _named_token(ability, match):
    value = _worth(ability, match[2], match[4 + 1], match[6])
    kind = match[4].capitalize()
    _create(ability, match[1], value, f'(name "{kind}") (types Artifact) (subtypes {kind})', match[3])


@effect(r"create a number of (.+ tokens?(?: with .+)?) equal to (.+)")
def _token_number(ability, match):
    _must_read(ability, f"create X {match[1]}, where X is {match[2]}")


@effect(r"create (?:your choice of )?an? (.+?) token or an? (.+?) token")
def _one_token_or_another(ability, match):
    first, second = match.groups()
    _offer(ability, YOU, f"create a {first} token", "Which token?", f' (yes "{first}") (no "{second}")', f"create a {second} token")
    ability.it = None


@effect(rf"(?:for each (.+?), )?create an? ({'|'.join(ROLES)}) Role token attached to (.+)")
def _role(ability, match):
    each, role, host = match.groups()
    if each is None:
        on = what(ability, host)
        if on.plural:
            raise Unread(match[0])
        if on.kind == "zone-card" and on.var in ability.removed:
            ability.it = on = returned(on)
    elif not re.fullmatch(r"it|that \w+", host, re.I):
        raise Unread(match[0])
    else:
        on = what(ability, each[3:]) if each.startswith("of those ") else group(read_things(each))
    if on_battlefield(on).kind != "permanent":
        raise Unread(match[0])
    ability.todo(on.lhs, f'(action create-token) (player ?c) (count 1) (name "{role.title()}") (types Enchantment) (subtypes Aura Role) '
                 f"(host {on.var})", reads=on.group)


@effect(r"investigate( twice)?")
def _investigate(ability, match):
    _create(ability, None, Amount("2" if match[1] else "1"), '(name "Clue") (types Artifact) (subtypes Clue)', None)


@effect(rf"(?:({WHO}) )?create ([A-Z][\w' ]*), (a legendary .+)")
def _legendary_token(ability, match):
    if not _whole(ability, f"create {match[3]} named {match[2]}"):
        raise Unread(match[0])


TOKEN_WORDS = KEYWORDS_LIST.replace(GIVEN, f"(?:changeling|{GIVEN})")  # changeling is only printed on things (rule 702.73a)


@effect(rf"(?:({WHO}) )?creates? ({N}|that many) (tapped )?(legendary )?(\d+|X)/(\d+|X) (.+?) tokens?(?: with ({TOKEN_WORDS}))?"
        r"(?: named ([A-Z][\w' -]*?))?(?: with ({TOKEN_WORDS}))?( that(?:'s| are) tapped and attacking)?(?: for each (.+)|, where X is (.+))?".replace("{TOKEN_WORDS}", TOKEN_WORDS))
def _token(ability, match):
    player, many, tapped, legendary, power, toughness, text, words, named, more, attacking, each, x = match.groups()
    words = words or more
    value = _worth(ability, many, each, x)
    outer = ability.x
    if x:
        ability.x = quantity(ability, x)
    size = [amount(ability, n) for n in (power, toughness)]
    ability.x = outer
    colors, types, subtypes = read_kinds(text)
    if "Creature" not in types or not subtypes:
        raise Unread(text)
    types.sort(key=["Artifact", "Enchantment", "Land", "Creature"].index)
    line = (f'(name "{named or " ".join(subtypes)}") (types {" ".join(types)}) (subtypes {" ".join(subtypes)})'
            + (f" (colors {' '.join(colors)})" if colors else "")
            + (f" (keywords {' '.join(['changeling'] * ('changeling' in words) + keyword_words(words))})" if words else "") + (" (supertypes Legendary)" if legendary else "")
            + f" (power {size[0].expr}) (toughness {size[1].expr})")
    value = Amount(value.expr, list(dict.fromkeys(value.lhs + size[0].lhs + size[1].lhs)),
                   value.reads or size[0].reads or size[1].reads)
    _create(ability, player, value, line + (" (attacking TRUE)" if attacking else ""), tapped or attacking)
    if ability.made == 1:
        ability.it = _new_tokens(value.expr != "1")


def _create(ability, player, value, line, tapped):
    _give_amount(ability, who(ability, player or "you"), "create-token", "count", value,
                 " " + line + (" (tapped TRUE)" if tapped else ""))
    ability.made += 1
    ability.it = None  # more than one of these can't be told apart


# What follows "a copy of that, except", said the same way whatever it is about.
_ALIKE = [(r"(?<![\w~])(?:they're|it's|(?:they|the tokens?|those \w+) are|(?:the token|~) is)(?= )", "it is"),
          (r"(?<![\w~])(?:(?:they|the tokens?|those \w+) aren't|(?:the token|that token|~) isn't|it is not)(?= )", "it isn't"),
          (r"(?<![\w~])(?:they have|the tokens have|(?:the token|~) has)(?= )", "it has"), (r"(?<![\w~])(?:their|~'s)(?= )", "its")]
_IT_IS = (rf"it is (?:an? )?(?:(\d+)/(\d+)(?: |$))?(.*?)(?: ?with ({KEYWORDS_LIST}))?"
          r"(?: ?in addition to its other ((?:creature |card )?types|colors and types))?")


def exceptions(text, entering=False, becoming=False):
    """What follows "a copy of that, except", as slots for a create-token or become-copy line, or an enters-as-copy fact."""
    text = text or ""
    for pattern, usual in _ALIKE:
        text = re.sub(pattern, usual, text, flags=re.I)
    slots = {}
    if match := re.fullmatch(r"(.+?)(?:,? and |, )?its power is half that creature's power and its toughness is half that creature's toughness,"
                             r" rounded (up|down)", f" {text}", re.I):
        text, slots["halved"] = match[1].strip(), [match[2].lower()]
    for part in re.split(r"(?:,? and |, )(?=(?:it|its|has|is|isn't|loses|enters) )", text) if text else []:
        part = part if re.match("its? ", part, re.I) else "it " + part
        if part == "it isn't legendary":
            slots["without"] = ["Legendary"]
        elif match := re.fullmatch(rf"it has ({KEYWORDS_LIST})", part, re.I):
            slots.setdefault("keywords", []).extend(keyword_words(match[1]))
        elif part.startswith("it has ") and part[len("it has "):] in PRINTED_KEYWORDS:  # a copy has it as if it were printed
            slots.setdefault("keywords", []).append(part[len("it has "):])
        elif match := re.fullmatch(r"its name is ⟨(.+)⟩", part):
            slots["name"] = [f'"{match[1]}"']
        elif part == "it doesn't copy that creature's color" and (entering or becoming):  # it keeps its own (rule 707.9d)
            slots["keeps"] = ["colors"]
        elif part == "it loses all other card types" and "types" in slots:
            slots["set"] = list(dict.fromkeys([*slots.get("set", []), "types"]))
        elif entering and (match := re.fullmatch(rf"it enters with ({NUMBER}|X) (?:additional )?({COUNTER}) counters? on it(?: if it is an? (\w+))?", part)):
            if match[3] and match[3] not in CARD_TYPES:
                raise Unread(part)
            slots.setdefault("enters-with", []).extend(
                [CARD_TYPES[match[3]] if match[3] else "any", match[2], "X" if match[1] == "X" else str(number(match[1]))])
        elif (match := re.fullmatch(_IT_IS, part, re.I)) and (match[1] or match[3]):
            _changed_kinds(slots, *match.groups())
        else:
            raise Unread(text)
    return "".join(f" ({slot} {' '.join(names)})" for slot, names in slots.items() if names)


def _changed_kinds(slots, power, toughness, text, words, besides):
    """ "It's a 4/4 black Zombie" takes the place of what it was, but only for what it names (rules 205.1a and 707.9b)."""
    if power:
        slots["power"], slots["toughness"] = [power], [toughness]
    if words:
        slots.setdefault("keywords", []).extend(keyword_words(words))
    supertypes = [word for word in ("legendary", "snow") if re.search(rf"\b{word}\b", text)]
    slots.setdefault("supertypes", []).extend(word.capitalize() for word in supertypes)
    text = re.sub(r"^and |\b(?:legendary|snow)\b(?: and)? ?", "", text).strip()
    if not text:
        return
    for slot, names in zip(("colors", "types", "subtypes"), read_kinds(text)):
        slots.setdefault(slot, []).extend(names)
        if (names or slot == "colors" and "colorless" in text) and not (besides and (slot != "colors" or "colors" in besides)):
            slots.setdefault("set", []).append(slot)


@effect(r"(?:have )?(.+?) becomes? a copy of (.+?)( until end of turn| until your next turn)?(?:, except (.+?))?( until end of turn| until your next turn)?")
def _become_copy(ability, match):
    subject, of, first, but, last = match.groups()
    if first and last:
        raise Unread(match[0])
    original = what(ability, of, main=False)
    ref = what(ability, subject)
    if ref.kind != "permanent" or original.kind not in ("permanent", "zone-card") or original.plural or original.var in ability.removed:
        raise Unread(match[0])
    span = first or last
    apart = [f"(test (neq {ref.var} {original.var}))"] if subject.lower().startswith("each other") else []
    ability.todo([*ref.lhs, *original.lhs, *apart], f"(action become-copy) (object {ref.var}) (copy {original.var}){exceptions(but, becoming=True)}"
                 + (f" (duration {'turn' if 'end' in span else 'next-turn'}) (player ?c)" if span else ""), reads=ref.group)


@effect(rf"(?:({WHO}) )?creates? ({N}|that many) (tapped )?(and attacking )?tokens? that(?:'s| are) (?:a )?cop(?:y|ies) of (.+?)(?:,? except (.+?))?"
        r"(?:, where X is (.+))?")
def _copy_token(ability, match):
    player, many, tapped, attacking, of, but, x = match.groups()
    value = _worth(ability, many, None, x)
    ref = what(ability, of)
    if ref.kind not in ("permanent", "zone-card") or ref.plural and not ref.group or ref.var in ability.removed and ref.kind != "permanent":
        raise Unread(match[0])  # a permanent that has left is copied as it last was (rule 608.2h)
    maker = who(ability, player or "you")
    ability.todo([*ref.lhs, *maker.lhs, *value.lhs], f"(action create-token) (player {maker.var}) (count {value.expr}) (copy {ref.var}){exceptions(but)}"
                 + (" (tapped TRUE)" if tapped else "") + (" (attacking TRUE)" if attacking else ""), reads=ref.group or value.reads)
    ability.made += 1
    ability.it = _new_tokens(many != "a" or ref.group) if ability.made == 1 else None


@effect(r"for each of (?:them|those (?:creatures|permanents)), (create .+)")
def _token_for_each(ability, match):
    """Each of these in turn is "that creature"."""
    ref = on_battlefield(what(ability, "them"))
    ability.it = replace(ref, plural=False)
    _must_read(ability, match[1])
    ability.it = ability.it and replace(ability.it, plural=True)


def _new_tokens(plural):
    return Ref("?new", ["(did (action enter-battlefield) (object ?new) (was nil))"], plural=plural, token=True)


@long_effect(r"copy (target .+?|that spell|it)\. You may choose new targets for the copy")
def _copy_spell(ability, match):
    ref = what(ability, match[1])
    if ref.kind != "stack-item":
        raise Unread(match[0])
    ability.todo(ref.lhs, f"(action copy) (object {ref.var}) (player ?c)")
    ability.it = None


@effect(r"(?:change the target of|(you may) choose new targets for) (target .+?|that spell|it)")
def _new_targets(ability, match):
    ref = what(ability, match[2])
    if ref.kind != "stack-item" or not match[1] and "(eq {targets} 1)" not in read_things(re.sub("^target ", "", match[2])).tests:
        raise Unread(match[0])
    ability.todo(ref.lhs, f"(action new-targets) (object {ref.var}) (player ?c)" + ("" if match[1] else " (least 1)"))


# --- Cards exiled to be played ---

SPANS = {"this turn": "turn", "until end of turn": "turn", "until the end of your next turn": "end-next-turn"}
WHEN = "|".join(SPANS)


EXILE_TOP = rf"(?:({WHO}) )?exiles? the top (?:({N}) )?cards? of (?:your|their) library(?:, where X is ([^.]+))?"
IMPULSE = (rf"exile the top (?:({N}) )?cards? of (your|(?:that|each) player's|each opponent's) library(?:, where X is ([^.]+?))?(, then choose one of them)?"
           rf"(?:\. |, then )(?:({WHEN}), )?you may (play|cast) (?:it|that card|them|those cards)(?: ({WHEN}))?")


@long_effect(IMPULSE)
@effect(IMPULSE)  # as what follows "if you do"
def _impulse(ability, match):
    many, whose, x, one, first, verb, last = match.groups()
    if bool(first) == bool(last):
        raise Unread(match[0])
    count = _worth(ability, many or "a", None, x)
    player = who(ability, whose.lower().removesuffix("'s").replace("your", "you"))
    name = ability.new_name()
    ability.todo([*player.lhs, *count.lhs], f"(action exile-top) (player {player.var}) (count {count.expr}) (ability {name})", reads=count.reads)
    if one:
        if player.plural:
            raise Unread(match[0])
        among, name = name, ability.new_name()
        ability.branch(among, lambda: ability.write(["(exists (chosen))"], [
            f'(assert (todo (action choose) (player ?c) (count 1) (least 1) (objects (all-chosen)) (ability {name}) (reason "Choose one of them.")))']))
    ability.branch(name, lambda: ability.write(["(chosen (object ?chosen))"], [
        f"(assert (permit (player ?c) (object ?chosen) (duration {SPANS[(first or last).lower()]}){' (play TRUE)' if verb == 'play' else ''}))"]))
    ability.it = None


@long_effect(rf"you may draw ({NUMBER}) additional cards\. If you do, choose ({NUMBER}) cards in your hand drawn this turn\. "
             r"For each of those cards, pay (\d+) life or put the card on top of your library")
def _draw_and_pay(ability, match):
    def pay_for_them(ability, _):
        ability.todo([], f"(action draw) (player ?c) (count {number(match[1])})")
        picked, back = ability.new_name(), ability.new_name()
        ability.next_step()
        ability.todo([], f"(action choose) (player ?c) (from hand) (drawn TRUE) (count {number(match[2])}) (least {number(match[2])}) "
                     f'(ability {picked}) (reason "Choose a card drawn this turn.")')
        ability.branch(picked, lambda: ability.write(["(chosen (object ?card))"], [
            f"(assert (todo (action offer) (player ?c) (cost life-{match[3]}) (objects ?card) (otherwise {back})",
            f'              (reason "Pay {match[3]} life, or put a card on top of your library?")))']))
        ability.branch(back, lambda: ability.todo(["(chosen (object ?card))"], "(action move) (object ?card) (to library)"))
    _offer(ability, YOU, match[0], f"Draw {match[1]} additional cards?", read=pay_for_them)
    ability.it = None


@long_effect(rf"(you may [^.]+)\. If you do, {IMPULSE}")
def _impulse_if(ability, match):
    _must_read(ability, match[0].strip().rstrip("."))


@long_effect(rf"([^.]+?) and ({IMPULSE})")
def _and_impulse(ability, match):
    _must_read(ability, match[1])
    _must_read(ability, match[2])


@long_effect(rf"({WHO} )?exiles? cards from the top of (?:their|your) library until (?:they|you) exile an? (nonland )?card\. You may cast "
             r"(?:(any number of spells|a spell) from among (?:the nonland cards exiled this way|those nonland cards) without paying (?:their mana costs|its mana cost)"
             r"|(?:that card|it) without paying its mana cost)")
def _exile_until(ability, match):
    player = who(ability, (match[1] or "you").strip())
    if not match[2] or player.plural and not match[3]:
        raise Unread(match[0])
    ability.todo(player.lhs, f"(action dig-until) (player {player.var}) (without Land) (rest exile)")
    ability.next_step()
    many = 1000 if (match[3] or "").lower().startswith("any") else 1
    ability.write([], ["(bind ?found (exiled-this-way Land))", "(if (> (length$ ?found) 0) then",
                       f"   (assert (todo (action cast) (player ?c) (objects ?found) (count {many}))))"])
    ability.it = None


@effect(rf"you may cast an? (?:(.+?) )?spell(?: with mana value ({NUMBER}) or less)? from your hand without paying its mana cost")
def _cast_from_hand(ability, match):
    kind = f" {_library_card(match[1])}" if match[1] else ""
    most = f" (amount {number(match[2])})" if match[2] else ""
    ability.todo([], f"(action cast) (player ?c){kind}{most}")
    ability.it = None


FROM_GRAVEYARD = r"(?:([^.]+), then )?you may cast an? ([^.]+?) spell from (your|that player's) graveyard without paying its mana cost"


@long_effect(FROM_GRAVEYARD + r"(\. If that spell would be put into a graveyard, exile it instead)")
@effect(FROM_GRAVEYARD + "()")
def _cast_from_graveyard(ability, match):
    if match[1]:
        _must_read(ability, match[1])
    player = YOU if match[3] == "your" else who(ability, "that player")
    if player.plural:
        raise Unread(match[0])
    ability.write(player.lhs, [
        f"(bind ?found (ids-of (find-all-facts ((?f zone-card)) (and (eq ?f:zone graveyard) (eq ?f:owner {player.var})))))",
        "(if (> (length$ ?found) 0) then",
        f"   (assert (todo (action cast) (player ?c) (objects ?found) {_library_card(match[2])}{' (exile TRUE)' * bool(match[4])})))"], reads=True)
    ability.it = None


@effect(r"you have no maximum hand size for the rest of the game")
def _no_maximum_hand_size(ability, match):
    ability.write([], ["(assert (note (name no-maximum-hand-size) (player ?c)))"])


@long_effect(r"exile the top card of your library\. You may cast (?:that card|it)\. If you don't, ([^.]+)")
def _cast_top_or_else(ability, match):
    """It is cast now, for its cost (rule 608.2g). If it can't be, or there is no card, that is not casting it."""
    name, otherwise = ability.new_name(), ability.new_name()
    ability.todo([], f"(action exile-top) (player ?c) (count 1) (ability {name})")

    def cast(ability=ability):
        ability.todo(["(chosen (object ?chosen))"], f"(action cast) (object ?chosen) (player ?c) (pays TRUE) (otherwise {otherwise})")
        ability.write(["(not (chosen))"], [f"(assert (todo (action then) (ability {otherwise})))"])
    ability.it = None
    ability.branch(name, cast)
    ability.branch(otherwise, lambda: _must_read(ability, match[1]))
    ability.it = None


@effect(r"you get an emblem with (emblem-[\w-]+)")
def _get_emblem(ability, match):
    """CardReader has written the emblem's rules. It is a note that never ends, and its timestamp tells it from others like it."""
    ability.write([], [f"(assert (note (name {match[1]}) (player ?c) (timestamp ?t)))"])


def emblem(reader, text):
    """Writes the rules of an emblem with this triggered ability, and returns the name of its note (rule 114.4)."""
    match = re.fullmatch(r"(?:Whenever|When|At) (.+?), (.+?)\.?", text.replace("this emblem", "~").replace("This emblem", "~"))
    if not match or "~" in match[1]:
        raise Unread(text)
    name = f"emblem-{reader.name()}"
    found = type(reader).event(_Lasting(f"(note (name {name}) (player ?c) (timestamp ?made))"), match[1])
    then = Ability(reader.key, name, reader.out, reader.facts, event=found.event)
    read_effects(then, match[2])
    remembered = (f" (about {found.event[then.about][0]})" if then.about else "") + (f" (much {found.event['amount'][0]})" if then.much else "")
    reader.out.append(rule(f"{name}-trigger", found.lhs, [
        f"(assert (trigger-pending (ability {name}) (controller ?c) (event ?event){remembered} (which ?made)))"]))
    return name


@effect(EXILE_TOP)
def _exile_top(ability, match):
    """Notes what it exiled, for "cards exiled with ~"."""
    player, count = who(ability, match[1] or "you"), _worth(ability, match[2] or "a", None, match[3])
    name = ability.new_name()
    ability.todo([*player.lhs, *count.lhs], f"(action exile-top) (player {player.var}) (count {count.expr}) (ability {name})", reads=count.reads)
    ability.branch(name, lambda: ability.write(["(chosen (object ?card))"], ["(assert (note (name exiled-with) (source ?self) (data ?card)))"]))
    ability.it = None


@effect(rf"you may cast an? (?:(.+?) )?spell(?: with mana value ({NUMBER}) or less)? from among the linked cards without paying its mana cost")
def _cast_linked(ability, match):
    kind = f" {_library_card(match[1])}" if match[1] else ""
    most = f" (amount {number(match[2])})" if match[2] else ""
    ability.write([], ["(bind ?found (exiled-with ?self))", "(if (> (length$ ?found) 0) then",
                       f"   (assert (todo (action cast) (player ?c) (objects ?found){kind}{most})))"])
    ability.it = None


@effect(r"you may play the hidden card without paying its mana cost(?: if (.+))?")
def _play_hidden(ability, match):
    """The card that this exiled with hideaway. CardReader words it so for cards that have hideaway."""
    needs = condition(ability, match[1]) if match[1] else []
    ability.todo([*needs, "(note (name hidden) (source ?self) (data ?hidden))"],
                 "(action cast) (object ?hidden) (player ?c) (play TRUE)", reads=bool(needs))
    ability.it = None


# --- Choices and conditions ---

@long_effect(r"(create [^.]+ tokens?)\. If ([^,.]+), (?:it|they) enters? tapped and attacking")
def _tokens_attack_if(ability, match):
    _either(ability, match[1], match[2], f"{match[1]} that are tapped and attacking")


@long_effect(r"([^.]+)\. If ([^,.]+), (?:instead ([^.]+)|([^.]+?) instead)")
def _or_instead(ability, match):
    """One thing, or if this is true, another. Both know the same targets, so the second can't have targets of its own."""
    plain, needs, second = match[1], match[2], match[3] or match[4]
    if re.match(r"(?:you do|they do|you don't)\b", needs):
        raise Unread(match[0])
    if re.search(r"\btarget\b", second):  # its targets depend on how it was cast
        if needs != "~ was kicked" or not ability.spell or ability.limit:
            raise Unread(match[0])
        return _either(ability, plain, needs, second, (" (without kicker)", " (with kicker)"))
    if re.match(r"~ deals ", plain):
        second = re.sub(r"^it deals ", "~ deals ", second)
    _either(ability, plain, needs, second)


@long_effect(r"If ([^,.]+), ([^.]+)\. Otherwise, ([^.]+)")
def _if_or_otherwise(ability, match):
    if re.search(r"\btarget\b", match[2] + match[3]):
        raise Unread(match[0])
    _either(ability, match[3], match[1], match[2])


def _either(ability, plain, needs, second, limits=("", "")):
    lhs = condition(ability, needs)
    first, other = ability.new_name(), ability.new_name()
    ability.write(lhs, [f"(assert (todo (action then) (ability {other})))"], reads=True)
    ability.write([f"(not (and {' '.join(lhs)}))"], [f"(assert (todo (action then) (ability {first})))"])
    limit, ability.limit = ability.limit, limits[0] or ability.limit
    ability.branch(first, lambda: _must_read(ability, plain))
    it, made = ability.it, ability.made
    ability.made, ability.limit = 0, limits[1] or limit
    ability.branch(other, lambda: _must_read(ability, second))
    ability.limit = limit
    ability.it = None if made or ability.made or any(limits) else it
    ability.made += made


@effect(r"you may (.+)")
def _you_may(ability, match):
    if re.match(r"(?:pay|cast|play|choose|reveal|have(?! .+ become a copy of)|look|put a .* from your hand)\b", match[1], re.I):
        raise Unread(match[0])
    _offer(ability, YOU, match[1], f"{match[1]}?")


@effect(r"you may ([^.]+)\. If you don't, ([^.]+)")
def _you_may_or_else(ability, match):
    if re.match(r"(?:pay|cast|play|choose|reveal|look)\b", match[1], re.I):
        raise Unread(match[0])
    _offer(ability, YOU, match[1], f"{match[1]}?", otherwise=match[2])


@effect(rf"((?:{WHO}) may .+?) if (its power is .+)")
def _may_if(ability, match):
    _must_read(ability, f"if {match[2]}, {match[1]}")


@effect(rf"({WHO}) may have (.+?)\. If (?:th(?:at|e) player|they) (?:doesn't|don't), (.+)")
def _may_have(ability, match):
    player = who(ability, match[1])
    if player.plural:
        raise Unread(match[0])
    _offer(ability, player, match[2], f"Have this happen: {match[2]}?", otherwise=match[3])


@effect(r"you may have (.+?)(?:\. If you do, (.+))?")
def _you_may_have(ability, match):
    """ "You may have that player lose 2 life." You are asked, and "that player" is still who it was."""
    if re.search(r"\bbecomes? a copy of\b", match[1]):
        raise Unread(match[0])
    they = ability.they

    def read(ability, text):
        ability.they = they
        _must_read(ability, text)
        if match[2]:
            _must_read(ability, match[2])
    _offer(ability, YOU, match[1], f"Have {match[1]}?", read=read)


@effect(r"(each (?:other )?(?:player|opponent)) may ((?:draw|gain|lose) .+)")
def _each_may(ability, match):
    """Nothing here depends on what the players before them chose."""
    _offer(ability, who(ability, match[1]), f"that player {match[2]}", f"{match[2]}?")


@effect(rf"({WHO}) may (.+)")
def _they_may(ability, match):
    player = who(ability, match[1])
    if player.plural or re.match(r"(?:pay|cast|play|choose|reveal|have|look)\b", match[2], re.I):
        raise Unread(match[0])
    _offer(ability, player, f"that player {match[2]}", f"{match[2]}?")


@effect(rf"({WHO}) faces a villainous choice — (.+), or (.+)")
def _villainous_choice(ability, match):
    """They may choose something that can't be done (rule 701.55b)."""
    player = who(ability, match[1])
    labels = [text[0].upper() + text[1:].replace('"', "").replace("~", "this") for text in match.groups()[1:]]
    _offer(ability, player, match[2], "A villainous choice", f' (yes "{labels[0]}") (no "{labels[1]}")', otherwise=match[3])


def _offer(ability, player, text, reason, cost="", otherwise=None, read=None):
    """Asks this player, and then reads `text` as what follows a yes and `otherwise` as what follows a no."""
    read = read or _must_read
    yes, no = text and ability.new_name(), otherwise and ability.new_name()
    reason = reason[0].upper() + reason[1:]
    ability.write(player.lhs, [f"(assert (todo (action offer) (player {player.var}){cost}"
                               + (f" (ability {yes})" if yes else "") + (f" (otherwise {no})" if no else ""),
                               '              (reason "' + reason.replace('"', "").replace("~", "this") + '")))'])
    before = ability.it, ability.they
    for name, part in ((yes, text), (no, otherwise)):
        if part:
            ability.it, ability.they = before[0], Ref("?asked", ["(resolving (asked ?asked))"], "player")
            ability.branch(name, lambda: read(ability, part))
    ability.they = before[1]


def _must_read(ability, text):
    if not _attempt(ability, text):
        raise Unread(text)


@effect(r"you may ((?:gain|draw) .+?)\. If you do, (.+)")
def _you_may_and(ability, match):
    _offer(ability, YOU, match[1], f"{match[1]}?", read=lambda ability, text: (_must_read(ability, text), _must_read(ability, match[2])))


@long_effect(r"(return [^.]+ to the battlefield(?: under your control)?)\. When you do, ([^.]+)")
def _return_and_then(ability, match):
    """A reflexive triggered ability about what came back."""
    _must_read(ability, match[1])
    ref, name = on_battlefield(pronoun(ability)), ability.new_name()
    if ref.plural:
        raise Unread(match[0])
    then = Ability(ability.card, name, ability.out, ability.facts, event={"it": ("", Ref("?about"))})
    _must_read(then, match[2])
    ability.write(ref.lhs, [f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (about {ref.var}) (single TRUE)))"])


class _Lasting:
    """What an event that is waited for this turn is read with. A note stands for the permanent that would otherwise wait."""
    key = given = None

    def __init__(self, note):
        self.note = note

    def me(self, slots="", left=""):
        if slots:
            raise Unread(slots)
        return self.note


@long_effect(r"whenever (.+?) this turn, copy the exiled card\. You may cast the copy without paying its mana cost")
def _copies_this_turn(ability, match):
    """A delayed triggered ability about the card that this has just exiled."""
    from .card import CardReader  # card.py imports this file
    if ability.exiled is None:
        raise Unread(match[0])
    name, ref = ability.new_name(), exiled(ability.exiled)
    found = CardReader.event(_Lasting(f"(note (name {name}) (source ?self) (player ?c) (data ?card) (timestamp ?made))"), match[1])
    Ability(ability.card, name, ability.out, ability.facts).todo([], "(action cast-copy) (object ?about) (player ?c)")
    ability.out.append(rule(f"{name}-trigger", found.lhs, [
        f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (event ?event) (about ?card) (which ?made) (single TRUE)))"]))
    ability.write(ref.lhs, [f"(assert (note (name {name}) (source ?self) (player ?c) (data {ref.var}) (duration turn) (timestamp ?t)))"])


@effect(r"(?:whenever|at) (.+?) this turn, (.+)")
def _whenever_this_turn(ability, match):
    """A delayed triggered ability that lasts the turn (rule 603.7a). "That creature" is remembered in its note."""
    from .card import CardReader  # card.py imports this file
    name, ref = ability.new_name(), None
    text = re.sub(r"^that (?:creature|permanent)\b", "~", match[1])
    if text != match[1]:
        ref = on_battlefield(pronoun(ability))
        if ref.plural:
            raise Unread(match[0])
    aimed = ability.they if text.endswith(" to that player") else None  # the only player it is about
    if aimed:
        if ref or aimed.plural:
            raise Unread(match[0])
        text = text.removesuffix("that player") + "a player"
    source, about = ("?from", "?self") if ref else ("?self", "nil ?whose" if aimed else "nil")
    found = CardReader.event(_Lasting(f"(note (name {name}) (source {source}) (player ?c) (data {about}) (timestamp ?made))"), text)
    if aimed:
        found.lhs.append(f"(test (eq {found.event['player'][0]} ?whose))")
    then = Ability(ability.card, name, ability.out, ability.facts, event=found.event)
    _must_read(then, match[2])
    remembered = f" (about {found.event[then.about][0]})" if then.about else ""
    remembered += f" (much {found.event['amount'][0]})" if then.much else ""
    ability.out.append(rule(f"{name}-trigger", found.lhs, [
        f"(assert (trigger-pending (ability {name}) (source {source}) (controller ?c) (event ?event){remembered} (which ?made) (single TRUE)))"]))
    ability.write((ref or aimed).lhs if ref or aimed else [], [
        f"(assert (note (name {name}) (source ?self) (player ?c) (data {ref.var if ref else f'nil {aimed.var}' if aimed else 'nil'}) "
                                           "(duration turn) (timestamp ?t)))"])


@long_effect(r"choose a creature type\. (.+)")
def _choose_type(ability, match):
    name = ability.new_name()
    ability.write([], [f"(assert (todo (action choose-type) (player ?c) (ability {name})))"])
    ability.picks_type = True
    ability.branch(name, lambda: read_effects(ability, match[1]))


@long_effect(r"(you may )?reveal cards from the top of your library until you reveal an? (.+?) card\. "
             r"Put that card (into your hand|onto the battlefield)( tapped)?( and attacking)? and the rest on the bottom of your library in (?:a random|any) order")
def _reveal_until(ability, match):
    line = f"(action reveal-until) (player ?c) {_library_card(match[2])} (to {'hand' if 'hand' in match[3] else 'battlefield'})" \
        + (" (tapped TRUE)" if match[4] else "") + (" (attacking TRUE)" if match[5] else "")
    if match[1]:
        _offer(ability, YOU, match[2], f"Reveal cards until you reveal a {match[2]} card?", read=lambda ability, _: ability.todo([], line))
    else:
        ability.todo([], line)


@effect(rf"remove up to ({N}) counters from (.+)")
def _remove_any_counters(ability, match):
    many, ref = amount(ability, match[1]), on_battlefield(what(ability, match[2]))
    if ref.plural:
        raise Unread(match[0])
    ability.todo([*ref.lhs, *many.lhs], f"(action remove-counters) (player ?c) (object {ref.var}) (count {many.expr})")


def _when_you_do(ability, text):
    """A reflexive triggered ability, which chooses its targets once it triggers (rule 603.12)."""
    name = ability.new_name()
    ability.write([], [f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c) (single TRUE)))"])
    read_effects(Ability(ability.card, name, ability.out, ability.facts), text)


@effect(r"you may pay ((?:\{[^}]+\})+)\. If you do, (.+)")
def _pay_to(ability, match):
    _offer(ability, YOU, match[2], f"Pay {match[1]}?", f" (cost {symbols(match[1])})")


@effect(rf"({WHO}) may pay ((?:\{{[^}}]+\}})+)\. If (?:th(?:at|e) player|they) (?:doesn't|don't), (.+)")
def _they_pay_or(ability, match):
    player = who(ability, match[1])
    if player.plural:
        raise Unread(match[0])
    _offer(ability, player, "", f"Pay {match[2]}?", f" (cost {symbols(match[2])})", otherwise=match[3])


@effect(r"you may (sacrifice|discard) (.+?)\. If you do, (.+)")
def _sacrifice_to(ability, match):
    if match[1].lower() == "discard" or not (some := re.fullmatch(rf"({NUMBER}) (.+)", match[2], re.I)):
        raise Unread(match[0])
    things = read_things(some[2])
    if things.kind != "permanent":
        raise Unread(match[0])
    things.add("(eq {controller} ?c)")
    name = ability.new_name()
    ability.choose(YOU, things, 0, number(some[1]), "Choose what to sacrifice.",
                   lambda chosen: (act(ability, chosen, "(action sacrifice) (object {})", leaves=True),
                                   ability.write(["(exists (chosen))"], [f"(assert (todo (action then) (ability {name})))"])))
    if number(some[1]) != 1:
        raise Unread(match[0])
    ability.it = None
    ability.branch(name, lambda: _must_read(ability, match[3]))


@effect(r"you may ((?:pay|sacrifice|discard|tap|exile|return|blight|collect evidence) .+?)\. (If|When) you do, (.+)")
def _pay_with_objects(ability, match):
    """Any other price, such as "discard a card" or "pay {1} and 2 life"."""
    price, how, text = match.groups()
    itself = re.fullmatch(r"sacrifice (?:~|it)", price, re.I)
    if itself:
        if ability.it not in (None, SELF) and price.endswith("it"):
            raise Unread(match[0])
        text, cost = f"sacrifice ~{'. ' if how == 'When' else ', then '}{text}", ""
        if how == "When":
            raise Unread(match[0])
    else:
        found = read_cost(ability, price)
        if set(found) - {"cost", "pay-with"} or "X" in found.get("cost", "").split():
            raise Unread(match[0])
        cost = " " + cost_slots(found)
    kept, ability.sacrifices = ability.sacrifices, "sacrifice" in price.lower() and not itself
    player = Ref("?c", ["(permanent (id ?self) (controller ?c) (left FALSE))"], "player") if itself else YOU
    _offer(ability, player, text, f"{price}?".replace("~", "This"), cost, read=_when_you_do if how == "When" else None)
    ability.sacrifices = kept


@effect(r"([^.]+?) if (.+)")
def _trailing_if(ability, match):
    """The condition is checked first all the same, so it can't be about what the instruction mentions."""
    if re.search(r"\b(?:it|its|that|they|them|those|able|instead)\b", match[2], re.I) or re.match(r"if |you may ", match[1], re.I):
        raise Unread(match[0])
    _must_read(ability, f"if {match[2]}, {match[1]}")


@effect(r"if (.+?), (.+?)")
def _if(ability, match):
    lhs = condition(ability, match[1])
    name = ability.new_name()
    ability.write(lhs, [f"(assert (todo (action then) (ability {name})))"], reads=True)
    ability.branch(name, lambda: _must_read(ability, match[2]))


def _happened(what, player="?c"):
    return [f"(exists (note (name this-turn) (data {what} {player})))"]


HISTORY = {  # what a condition about this turn asks for, as in 2-shared.clp, and of which player
    r"you gained life this turn": ("gain-life", "?c"), r"you lost life this turn": ("lose-life", "?c"),
    r"an opponent was dealt damage this turn": ("damage", "~?c"), r"~ attacked this turn": ("attacked", "?self"),
    r"an opponent lost life this turn": ("lose-life", "~?c"), r"an opponent was dealt combat damage this turn": ("combat-damage", "~?c"),
    r"you attacked(?: with a creature)? this turn": ("attack", "?c"), r"a creature died this turn": ("died", "?"),
    r"a creature died under your control this turn": ("died", "?c"),
    r"a permanent (?:you controlled left the battlefield|left the battlefield under your control) this turn": ("left", "?c"),
    r"you dealt combat damage to a player this turn with an Assassin or commander": ("freerunning", "?c"),
    r"you sacrificed a permanent this turn": ("sacrificed", "?c"), r"you've scried or surveilled this turn": ("scry|surveil", "?c"),
    r"you(?:'ve drawn| drew) two or more cards this turn": ("draw-2", "?c"), r"you've cast a spell this turn": ("cast", "?c")}


COMBAT = "begin-combat|declare-attackers|declare-blockers|first-strike-damage|combat-damage|end-combat"
MAX_SPEED = "(player (id ?c) (speed 4))"  # rule 702.178a
COUNTED = {"or more": ">=", "or fewer": "<=", "or less": "<="}


SAME_NAME = r"it doesn't have the same name as another creature you control or a creature card in your graveyard"


def mana_not_added(name):
    """What is true until the ability with this name has added mana this turn."""
    return f"(not (note (name added-mana) (source ?self) (data {name})))"


def condition(ability, text, lasting=False):
    """Patterns that match while this is true. A lasting one must be patterns CLIPS can keep watching, not a query."""
    try:
        return _condition(ability, text, lasting)
    except Unread:
        first, _, second = text.partition(" or if ")
        if not second:
            raise
    either = [_condition(ability, part, lasting) for part in (first, second)]
    return ["(not (and " + " ".join(f"(not (and {' '.join(patterns)}))" for patterns in either) + "))"]


DEVOTION = rf"({COLOR})(?: and ({COLOR}))?"


def devoted(match, first=1):
    """What the devotion that DEVOTION matched is called in a player fact."""
    found = {COLORS[color.lower()] for color in match.group(first, first + 1) if color}
    return "/".join(sorted(found, key="WUBRG".index))


def _condition(ability, text, lasting):
    for pattern, (event, player) in HISTORY.items():
        if re.fullmatch(pattern, text, re.I):
            return _happened(event, player)
    if (match := re.fullmatch(r"(you've|an opponent has) cast an? (.+ spell) this turn", text, re.I)) and ability is not None and match[2].lower() != "another spell":
        name = ability.new_name()
        ability.out.append(rule(name, ["(happened (action cast) (player ?p) (object ?e))", *read_things(match[2]).pattern("e")],
                                [f"(assert (note (name {name}) (data ?p) (duration turn)))"]))
        return [f"(exists (note (name {name}) (data {'' if match[1].lower()[0] == 'y' else '~'}?c)))"]
    if match := re.fullmatch(r"an? (\w+) entered the battlefield under your control this turn", text, re.I):
        if match[1].lower() in CARD_TYPES:
            return _happened(f"entered-{CARD_TYPES[match[1].lower()]}")
    if re.fullmatch(r"(?:~|it) entered(?: the battlefield)? this turn", text, re.I) and (ability is None or text[0] == "~"):
        return _happened("new", "?self")
    if (match := re.fullmatch(rf"X is ({NUMBER}) or more", text, re.I)) and ability is not None and ability.x:
        return [*ability.x.lhs, f"(test (>= {ability.x.expr} {number(match[1])}))"]
    if re.fullmatch(r"~ was cast from exile", text, re.I) and ability is not None:
        return ["(resolving (from exile))"] if ability.spell else ["(permanent (id ?self) (cast-from exile))"]
    if match := re.fullmatch(rf"there are ({NUMBER}) or more (.+ on the battlefield)", text, re.I):
        return at_least(number(match[1]), read_things(match[2]), lasting)
    if re.fullmatch(r"you cast (?:it|~)", text, re.I) and ability is None:
        return ["(permanent (id ?self) (cast-from ~nil))"]
    if re.fullmatch(r"it was cast from your graveyard", text, re.I) and ability is None:
        return ["(permanent (id ?self) (cast-from graveyard))"]
    if re.fullmatch(r"excess damage was dealt this way", text, re.I) and ability is not None:
        ability.waiting = True  # it looks at what the step before did
        return [f"(test (> (total-of {DAMAGED} excess) 0))"]
    if re.fullmatch(r"(?:that creature|it) dies this way", text, re.I) and ability is not None:
        ability.waiting = True
        return [f"(exists (did (action move) (was {on_battlefield(pronoun(ability)).var}) (from battlefield) (to graveyard)))"]
    if re.fullmatch(SAME_NAME, text, re.I) and ability is not None:
        ref = on_battlefield(pronoun(ability))
        if ref.plural:
            raise Unread(text)
        return [*ref.lhs, f"(test (not (shares-its-name {ref.var} ?c)))"]
    if re.fullmatch(r"you haven't added mana with this ability this turn", text, re.I) and ability is not None:
        ability.notes_mana = ability.name
        return [mana_not_added(ability.name)]
    if match := re.fullmatch(r"(?:~|it) (is|isn't) (monstrous|renowned)", text, re.I):
        found = f"(exists (note (name become) (data ?self {match[2].lower()})))"
        return [found if match[1] == "is" else f"(not {found})"]
    if re.fullmatch(r"you have the city's blessing", text, re.I):
        return ["(exists (note (name citys-blessing) (data ?c)))"]
    if re.fullmatch(r"you (?:didn't|haven't) cast a spell this turn", text, re.I):
        return ["(player (id ?c) (spells 0))"]
    if match := re.fullmatch(rf"you(?:'ve)? cast ({NUMBER}) or more spells this turn", text, re.I):
        return [f"(player (id ?c) (spells ?spells&:(>= ?spells {number(match[1])})))"]
    if re.fullmatch(r"you've cast another spell this turn", text, re.I):  # besides the one that asks
        return ["(player (id ?c) (spells ?spells&:(>= ?spells 2)))"]
    if (match := re.fullmatch(r"an opponent controls more (.+) than you(?: do)?", text, re.I)) and not lasting:
        theirs, mine = read_things(match[1]), read_things(f"{match[1]} you control")
        theirs.add("(eq {controller} ?rich)")
        return [f"(exists (player (id ?rich&~?c)) (test (> {theirs.count()} {mine.count()})))"]
    if match := re.fullmatch(r"an opponent has more (life|cards in hand) than you(?: do)?", text, re.I):
        slot = "life" if match[1].lower() == "life" else "hand"
        return [f"(player (id ?c) ({slot} ?have))", f"(exists (player (id ~?c) ({slot} ?more&:(> ?more ?have))))"]
    if re.fullmatch(r"you control the creature with the greatest power(?: or tied for the greatest power)?|"
                    r"you control a creature with the greatest power among creatures on the battlefield", text, re.I):
        return ["(exists (permanent (controller ?c) (types $? Creature $?) (left FALSE) (power ?greatest))",
                "        (not (permanent (types $? Creature $?) (left FALSE) (power ?more&:(> ?more ?greatest)))))"]
    if re.fullmatch(r"you have max speed", text, re.I):
        return [MAX_SPEED]
    if re.fullmatch(r"you're the monarch", text, re.I):
        return ["(player (id ?c) (monarch TRUE))"]
    if re.fullmatch(r"an opponent is the monarch", text, re.I):
        return ["(exists (player (id ~?c) (monarch TRUE)))"]
    if re.fullmatch(r"you have the initiative", text, re.I):
        return ["(player (id ?c) (initiative TRUE))"]
    if re.fullmatch(r"you've completed a dungeon", text, re.I):
        return ["(player (id ?c) (completed ? $?))"]
    if match := re.fullmatch(r"you haven't completed ([^,]+)", text, re.I):
        return [f"(player (id ?c) (completed $?completed&:(not (member$ {card_key(match[1])} ?completed))))"]
    if re.fullmatch(r"you control your commander", text, re.I):
        return ["(exists (permanent (controller ?c) (owner ?c) (commander TRUE) (left FALSE)))"]
    if re.fullmatch(r"~ is equipped", text, re.I):
        return ["(exists (permanent (attached-to ?self) (subtypes $? Equipment $?) (left FALSE)))"]
    if (match := re.fullmatch(rf"there are ({NUMBER}) or more card types among cards in your graveyard", text, re.I)) and not lasting:
        cards = read_things("cards in your graveyard").query()
        return [f"(test (>= (length$ (types-among (find-all-facts ((?f zone-card)) {cards}))) {number(match[1])}))"]
    if match := re.fullmatch(rf"(?:there(?: is|'s| are)|you have) (?:({NUMBER}) or more|an?) (?:(.+) )?cards? in your graveyard", text, re.I):
        return at_least(number(match[1] or "a"), read_things(f"{match[2] or ''} cards in your graveyard".strip()), lasting)
    if (match := re.fullmatch(rf"(creatures you control) have total (power|toughness) ({NUMBER}) or greater", text, re.I)) and not lasting:
        return [f"(test (>= (total-of (find-all-facts ((?f permanent)) {read_things(match[1]).query()}) {match[2].lower()}) {number(match[3])}))"]
    if re.fullmatch(r"its power is greater than each other creature's power", text, re.I) and ability is not None:
        ref = on_battlefield(pronoun(ability))
        return [*ability.about_ref(ref, "power", "?its-power"),
                f"(not (permanent (id ~{ref.var}) (types $? Creature $?) (left FALSE) (power ?other&:(>= ?other ?its-power))))"]
    if match := re.fullmatch(rf"({NUMBER}) or more cards are in your graveyard", text, re.I):
        return at_least(number(match[1]), read_things("cards in your graveyard"), lasting)
    if text in ("~ was kicked", "it was kicked"):
        if ability is not None and ability.spell:
            return ["(resolving (paid kicker))"]
        return ["(permanent (id ?self) (paid kicker))"]
    if match := re.fullmatch(r"(?:(?:~|it|he|she)'s|its|his|her|their) (sneak|mayhem) cost was paid|~ was cast using (teamwork)", text, re.I):
        paid = f"(paid {(match[1] or match[2]).lower()})"
        return [f"(resolving {paid})" if ability is not None and ability.spell else f"(permanent (id ?self) {paid})"]
    if match := re.fullmatch(r"(?:~|it) (is|isn't) prepared|(?:it|he|she)'s (not )?prepared", text, re.I):
        state = "FALSE" if match[1] == "isn't" or match[2] else "TRUE"
        return [f"(permanent (id ?self) (prepared {state}))"]
    if match := re.fullmatch(r"it's (day|night|neither day nor night)", text, re.I):
        return [f"(turn (time {'nil' if ' ' in match[1] else match[1].lower()}))"]
    if match := re.fullmatch(r"it's the first (upkeep|draw|end) step of the turn", text, re.I):
        return [f"(turn (step {match[1].lower()}) (nth 1))"]
    if re.fullmatch(r"it's your combat phase", text, re.I):
        return [f"(turn (active ?c) (step {COMBAT}))"]
    if re.fullmatch(r"it's your main phase", text, re.I):
        return ["(turn (active ?c) (step main-1|main-2))"]
    if match := re.fullmatch(r"it's (not )?your turn", text, re.I):
        return [f"(turn (active {'~' if match[1] else ''}?c))"]
    if match := re.fullmatch(rf"you have ({NUMBER}) (or more|or less|or fewer) (life|cards in hand)", text, re.I):
        slot = "life" if match[3] == "life" else "hand"
        return [f"(player (id ?c) ({slot} ?level&:({COUNTED[match[2]]} ?level {number(match[1])})))"]
    if re.fullmatch(r"you have no cards in hand", text, re.I):
        return ["(player (id ?c) (hand 0))"]
    if match := re.fullmatch(rf"(~|it) has (?:({NUMBER}) or more|an?) ({COUNTER}) counters? on it", text, re.I):
        if match[1] != "~" and lasting:
            raise Unread(text)
        ref = SELF if match[1] == "~" else pronoun(ability)
        return [*ref.lhs, f"(permanent (id {ref.var}) (counters $?had))",
                f"(test (>= (counter-count {match[3]} ?had) {number(match[2] or 'a')}))"]
    if match := re.fullmatch(rf"there are ({NUMBER}) or more ({COUNTER}) counters on ~", text, re.I):
        return [f"(permanent (id ?self) (counters $?had&:(>= (counter-count {match[2]} ?had) {number(match[1])})))"]
    if re.fullmatch(r"~ isn't a creature", text, re.I):
        return ["(permanent (id ?self) (types $?self-types&:(not (member$ Creature ?self-types))))"]
    if (match := re.fullmatch(rf"({NUMBER}) or more mana was spent to cast (that spell|it)", text, re.I)) and ability is not None:
        ref = that_spell(ability)
        return [*ref.lhs, f"(stack-item (id {ref.var}) (spent ?spent&:(>= ?spent {number(match[1])})))"]
    if match := re.fullmatch(r"~ is (tapped|untapped|attacking)", text, re.I):
        return ["(permanent (id ?self) " + {"tapped": "(tapped TRUE)", "untapped": "(tapped FALSE)",
                                             "attacking": "(attacking ~nil)"}[match[1].lower()] + ")"]
    if match := re.fullmatch(rf"your devotion to {DEVOTION} is (less than|greater than or equal to) ({NUMBER})", text, re.I):
        return [f"(player (id ?c) (devotion $?devotion&:({'<' if 'less' in match[3] else '>='} (counter-count {devoted(match)} "
                f"?devotion) {number(match[4])})))"]
    if (match := re.fullmatch(rf"an opponent lost ({NUMBER}) or more life this turn", text, re.I)) and not lasting:
        return [f"(exists (player (id ?loser&~?c)) (test (>= (life-lost ?loser) {number(match[1])})))"]
    if match := re.fullmatch(rf"you control ({NUMBER}) or fewer (other )?(.+)", text, re.I):
        things = read_things(("other " if match[2] else "") + match[3] + " you control")
        found, = at_least(number(match[1]) + 1, things, lasting)
        return [f"(not (and {found}))"]
    if match := re.fullmatch(r"you control (an? \w+) and (an? \w+)", text, re.I):
        return [pattern for thing in match.groups() for pattern in _condition(ability, f"you control {thing}", lasting)]
    if match := re.fullmatch(rf"(you|an opponent) controls? (?:(no)|({NUMBER}) or more|an?)( other| another)? ?(.+)", text, re.I):
        return controls(match, lasting)
    raise Unread(text)


def controls(match, lasting):
    owner, none, many, other, text = match.groups()
    things = read_things(("other " if other else "") + text + (" you control" if owner.lower() == "you" else ""))
    many = number(many) if many else 1
    if owner.lower() != "you" and many > 1:
        raise Unread(match[0])  # one opponent must have them all
    if owner.lower() != "you":
        things.add("(neq {controller} ?c)")
    if none:
        return [f"(not (and {' '.join(things.pattern('n'))}))"]
    return at_least(many, things, lasting)


def at_least(many, things, lasting):
    if lasting:
        watchable(things)
    if many == 1:
        return [f"(exists {' '.join(things.pattern('n'))})"]
    if lasting and many > 3:
        raise Unread("too many things to watch")
    if lasting:
        found = []
        for i in range(1, many + 1):
            found += things.pattern(f"n{i}")
            found += [f"(test (< ?n{i - 1} ?n{i}))"] if i > 1 else []
        return [f"(exists {' '.join(found)})"]
    return [f"(test (>= {things.count()} {many}))"]
