"""Reads what spells and abilities do: "Destroy target creature. Its controller draws a card."

Each pattern below must match a whole sentence, or a whole part of one joined by "and" or "then". A pattern that matches may
still turn a sentence down by raising Unread, and then the next is tried.
"""
import re
from dataclasses import replace

from .ability import SELF, YOU, Ability, Amount, Ref, rule
from .costs import MANA, cost_slots, read_cost, symbols
from .things import COUNTER, KEYWORD, NUMBER, Things, Unread, number, read_things
from .words import CARD_TYPES, COLORS, SPELL_TYPES, SUBTYPES

EFFECTS = []
LONG = []  # patterns for instructions that take several sentences
N = rf"(?:{NUMBER}|X)"
WHO = (r"(?:you|target (?:player|opponent)|each (?:player|opponent|other player)|that player|they|its controller|its owner|"
       r"(?:enchanted|equipped) creature's controller|that (?:creature|permanent|spell|artifact|land)'s (?:controller|owner))")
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


def quantity(ability, text):
    """What follows "equal to" or "where X is": "the number of creatures you control", "its power"."""
    if match := re.fullmatch(r"twice (.+)", text, re.I):
        return quantity(ability, match[1]).times(2)
    if match := re.fullmatch(r"(.+) plus (one|two|1|2)", text, re.I):
        base = quantity(ability, match[1])
        return Amount(f"(+ {number(match[2])} {base.expr})", base.lhs, base.reads)
    if match := re.fullmatch(r"the number of (.+)", text, re.I):
        return how_many(ability, match[1])
    if match := re.fullmatch(r"(its|~'s|that (?:creature|permanent|card|spell|artifact)'s|the sacrificed creature's) (power|toughness|mana value)", text, re.I):
        whose = SELF if match[1] == "~'s" else paid_with(ability) if "sacrificed" in match[1] else pronoun(ability)
        if whose.plural:
            raise Unread(text)
        slot = match[2].lower().replace(" ", "-")
        var = f"?{ability.var()}-{slot}"
        return Amount(f"(max 0 {var})", ability.about_ref(whose, slot, var), reads=whose.var not in ability.removed)
    if re.fullmatch(r"the amount of mana spent to cast that spell", text, re.I):
        ref = that_spell(ability)
        return Amount("?spent", [*ref.lhs, f"(stack-item (id {ref.var}) (spent ?spent))"], True)
    if match := re.fullmatch(rf"your devotion to ({COLOR})", text, re.I):
        return Amount(f"(counter-count {COLORS[match[1].lower()]} ?devotion)", ["(player (id ?c) (devotion $?devotion))"], True)
    if match := re.fullmatch(r"the total (power|toughness|mana value) of (.+)", text, re.I):
        things = read_things(match[2])
        return Amount(f"(total-of (find-all-facts ((?f {things.kind})) {things.query()}) {match[1].replace(' ', '-')})", [], True)
    if re.fullmatch(r"the number of colors among permanents you control", text, re.I):
        return Amount("(length$ (colors-of ?c))", [], True)
    if re.fullmatch(r"the life lost this way", text, re.I):
        ability.waiting = True
        return Amount("(done-this-way lose-life)", [], True)
    if match := re.fullmatch(r"your life total", text, re.I):
        return Amount("?life", ["(player (id ?c) (life ?life))"], True)
    if match := re.fullmatch(r"the greatest (power|toughness|mana value) among (.+)", text, re.I):
        things = read_things(match[2])
        slot = match[1].lower().replace(" ", "-")
        return Amount(f"(greatest-of (find-all-facts ((?f {things.kind})) {things.query()}) {slot})", [], True)
    raise Unread(text)


def how_many(ability, text):
    """The number of these: "Elves you control", "cards in your hand", "+1/+1 counters on ~", "opponents you have"."""
    if re.fullmatch(r"cards? in your hand", text, re.I):
        return Amount("?hand", ["(player (id ?c) (hand ?hand))"], True)
    if match := re.fullmatch(rf"({COUNTER}) counters? on (~|it)", text, re.I):
        whose = SELF if match[2] == "~" else pronoun(ability)
        var = f"{ability.var()}-counters"
        return Amount(f"(counter-count {match[1]} ?{var})", ability.about_ref(whose, "counters", f"$?{var}"), True)
    if match := re.fullmatch(r"(?:creature|permanent|artifact|enchantment|land|card)s? (destroyed|sacrificed|discarded) this way", text, re.I):
        if match[1] == "discarded" or not re.match("creature|permanent", text, re.I):
            raise Unread(text)
        ability.waiting = True  # it counts what the step before did
        return Amount(f"(times-done {match[1][:-2] if match[1] == 'destroyed' else 'sacrifice'})", [], True)
    if re.fullmatch(r"(?:colors? among permanents you control)", text, re.I):
        return Amount("(length$ (colors-of ?c))", [], True)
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
    if re.fullmatch(r"any target", text, re.I):
        return ability.target([read_things("creature, planeswalker, or battle")], player="any")
    if match := re.fullmatch(r"target (player|opponent) or planeswalker", text, re.I):
        return ability.target([read_things("planeswalker")], player="opponent" if match[1].lower() == "opponent" else "any")
    if match := re.fullmatch(rf"(?:(up to )?({N}) )?((?:other |another )?)target (.+)", text, re.I):
        few, count, other, rest = match.groups()
        things = read_things(other + rest)
        if count and count.lower() == "x":
            most = "X"
            if ability.x is None or ability.x.expr != "?x":
                raise Unread(text)
        else:
            most = str(number(count)) if count else "1"
        return ability.target([things], "0" if few else most, most)
    if match := re.fullmatch(r"(?:all|each) (.+)", text, re.I):
        return group(read_things(match[1]))
    raise Unread(text)


def group(things):
    return Ref("?all", things.pattern("all"), things.kind, plural=True, group=True)


def several(ability, text):
    """A plural with no "all": "creatures you control", as the subject of a sentence."""
    if re.match(r"(?:target|each|all|up to|another target|~|it$|that |those |they$|enchanted|equipped)\b", text, re.I) or text == "~":
        return what(ability, text)
    if match := re.fullmatch(r"you and (.+)", text, re.I):
        raise Unread(text)
    if match := re.fullmatch(r"(.+) target (player|opponent) controls", text, re.I):
        player, things = ability.target([], player=match[2].lower()), read_things(match[1])
        if things.kind != "permanent":
            raise Unread(text)
        ability.they, ref = player, group(things)
        ref.lhs = [*player.lhs, *ref.lhs, f"(permanent (id {ref.var}) (controller {player.var}))"]
        ability.it, ref.step = ref, ability.step
        return ref
    first = re.split(r" (?:you|your|an|with|without|and|or)\b", text)[0].split()[-1].strip(",")
    if not first.endswith(("s", "i", "ves", "folk", "men", "children")):
        raise Unread(text)  # "creature you control" alone can't be a subject
    ability.it = ref = group(read_things(text))
    ref.step = ability.step
    return ref


# --- Unless, which is read before the rest of its sentence ---

@effect(rf"(.+) unless (that player|its controller|they|you) pays? ((?:\{{[^}}]+\}})+)")
def _unless_paid(ability, match):
    if targeted := re.fullmatch(r"counter (target .+)", match[1], re.I):
        ref = what(ability, targeted[1])
        if ref.kind != "stack-item" or match[2].lower() != "its controller":
            raise Unread(match[0])
        return _offer(ability, who(ability, "its controller"), "", f"Pay {match[3]}, or your spell is countered.",
                      f" (cost {symbols(match[3])})", otherwise="counter it")
    _offer(ability, who(ability, match[2]), "", f"Pay {match[3]}?", f" (cost {symbols(match[3])})", otherwise=match[1])


# --- Instructions about permanents, spells and cards ---

@effect(r"attach (it|~) to (target .+|it|that creature)")
def _attach(ability, match):
    mine = what(ability, match[1])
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


@effect(r"choose ((?:up to \w+ )?(?:other |another )?target .+)")
def _choose_target(ability, match):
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


@effect(r"(destroy|tap|untap|sacrifice|goad) (.+)")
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
        if text != "~" and text.lower() != "it":
            raise Unread(text)
        ref = what(ability, text)
        if ref.kind != "permanent" or ref.plural:
            raise Unread(text)
        # Only its controller can sacrifice it (rule 701.21a).
        return act(ability, Ref(ref.var, [*ref.lhs, f"(permanent (id {ref.var}) (controller ?c) (left FALSE))"]),
                   "(action sacrifice) (object {})", leaves=True)
    ref = on_battlefield(what(ability, text), text)
    if verb == "goad":
        return ability.write(ref.lhs, [f"(goad {ref.var} ?c)"], reads=ref.group)
    act(ability, ref, f"(action {verb}) (object {{}})", leaves=verb == "destroy")


@effect(r"They can't be regenerated|It can't be regenerated")
def _no_regeneration(ability, match):
    """Regeneration isn't built, so nothing can be regenerated."""


@effect(r"exile (.+)")
def _exile(ability, match):
    text = match[1]
    if found := re.fullmatch(r"(target player|target opponent|that player|each opponent)'s graveyard|all graveyards", text, re.I):
        player = who(ability, found[1]) if found[1] else None
        cards = Things("zone-card", ["(eq {zone} graveyard)", *([f"(eq {{owner}} {player.var})"] if player else [])])
        ref = Ref("?all", [*(player.lhs if player else []), *cards.pattern("all")], "zone-card", True, True)
        return act(ability, ref, "(action move) (object {}) (to exile)")
    act(ability, what_card(ability, text), "(action move) (object {}) (to exile)", leaves=True)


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
        return Ref("?self", ["(zone-card (id ?self) (zone graveyard))"], "zone-card")
    alone = re.fullmatch(r"it|that card", text, re.I) and ability.it is None or text == "~" and ability.event.get("dying")
    if alone and "card" in ability.event:
        return ability.remember("card")
    return what(ability, text)


@effect(r"(?:return|put) (.+?) (?:to|onto) the battlefield( tapped)?( under (?:your|its owner's|their owners'|their owner's) control)?")
def _to_battlefield(ability, match):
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
    line += " (controller ?c)" if match[3] and "your" in match[3] else ""
    act(ability, ref, line + (" (tapped TRUE)" if match[2] else ""), leaves=there)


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


@effect(rf"put ({N}|that many) ({COUNTER}) counters? on (.+?)((?: for each| equal to) .+)?")
def _put_counters(ability, match):
    many = amount(ability, match[1])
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
    most = {"one or two": 2, "one, two, or three": 3, "any number of": many}.get(among) or number(among.split()[-1])
    ref = ability.target(things, least, str(min(most, many)), divide=many, player=player)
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


@effect(r"(.+?) phases? out")
def _phase_out(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    act(ability, ref, "(action phase-out) (objects {})")


@effect(r"proliferate")
def _proliferate(ability, match):
    ability.write([], ['(assert (todo (action choose) (player ?c) (count 1000) (ability proliferate)',
                       '              (reason "Proliferate: give this another of each counter it has?")))'])


# --- Until end of turn ---

SPAN = {"until end of turn": "(duration turn)", "this turn": "(duration turn)",
        "until your next turn": "(duration next-turn) (player ?c)"}
SIZE = r"([+-](?:\d+|X))/([+-](?:\d+|X))"
COLOR = "white|blue|black|red|green"
GIVEN = rf"(?:{KEYWORD}|ward \{{\d+\}}|protection from (?:each color|(?:{COLOR})(?:,? and from (?:{COLOR}))*))"
KEYWORDS_LIST = rf"{GIVEN}(?:(?:, and |, | and ){GIVEN})*"


def keyword_words(text):
    """ "flying, ward {2}, and protection from red" as rules write them: flying, ward-2, protection-from-R."""
    words = []
    for given in re.findall(GIVEN, text, re.I):
        if given.lower().startswith("protection"):
            words += [f"protection-from-{COLORS[c.lower()]}" for c in (COLORS if "each color" in given else re.findall(COLOR, given, re.I))]
        else:
            words.append(re.sub(r"[ {}]+", "-", given.lower()).strip("-"))
    return words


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


@effect(rf"(.+?) gains? ({KEYWORDS_LIST}),? and gets? {SIZE} (until end of turn)(?:, where X is (.+))?")
def _gain_and_pump(ability, match):
    subject, words, power, toughness, span, x = match.groups()
    _pump_all(ability, subject, power, toughness, words, span, x, None)


def _pump_all(ability, subject, power, toughness, words, span, x, each):
    ref = on_battlefield(several(ability, subject))
    outer = ability.x
    if x:
        ability.x = quantity(ability, x)
    power, toughness = _signed(ability, power), _signed(ability, toughness)
    ability.x = outer
    if each:
        times = how_many(ability, each)
        power, toughness = multiply(times, power), multiply(times, toughness)
    operations = (f"layer 6 add-keywords {' '.join(keyword_words(words))} " if words else "") \
        + f"layer 7c power {power.expr} toughness {toughness.expr}"
    lhs = list(dict.fromkeys(power.lhs + toughness.lhs))
    _for_a_while(ability, ref, operations, span, lhs, power.reads or toughness.reads)


@effect(rf"(.+?) gains? ({KEYWORDS_LIST}) (until end of turn|until your next turn)")
def _gain(ability, match):
    ref = on_battlefield(several(ability, match[1]))
    _for_a_while(ability, ref, f"layer 6 add-keywords {' '.join(keyword_words(match[2]))}", match[3])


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


@effect(r"(.+?) loses? all abilities (until end of turn)")
def _lose_all(ability, match):
    _for_a_while(ability, on_battlefield(several(ability, match[1])), "layer 6 lose-all TRUE", match[2])


@effect(r"(.+?) (?:has|have) base power and toughness (\d+)/(\d+) (until end of turn)")
def _base_size(ability, match):
    _for_a_while(ability, on_battlefield(several(ability, match[1])), f"layer 7b power {match[2]} toughness {match[3]}", match[4])


@effect(rf"(.+?) becomes? an? (?:(\d+)/(\d+) )?(.+?)(?: with base power and toughness (\d+)/(\d+))?(?: (?:with|and gains) ({KEYWORDS_LIST}))?"
        rf"( in addition to its other (?:types|creature types))?(?: and gains ({KEYWORDS_LIST}))? (until end of turn)(\. (?:It|~) is still a land)?")
def _become(ability, match):
    who_, power, toughness, text, power2, toughness2, words, also, more, span, still = match.groups()
    ref = on_battlefield(several(ability, who_))
    if ref.plural and ref.group:
        raise Unread(match[0])
    colors, types, subtypes = read_kinds(text)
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
    if re.match(r"(?:those|these|they|them|it|that|each of|~|target|another|up to|enchanted|equipped)\b|~", text, re.I):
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


@effect(r"(.+?) becomes? (prepared|unprepared)")
def _prepared(ability, match):
    ref = on_battlefield(what(ability, match[1]))
    ability.todo(ref.lhs, f"(action {match[2].lower()[:-1]}) (object {ref.var})", reads=ref.group)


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


@effect(r"(.+) at the beginning of (the|your) next (end step|upkeep)")
def _at_next(ability, match):
    _later(ability, match[1], match[2], match[3])


@effect(r"at the beginning of (the|your) next (end step|upkeep), (.+)")
def _at_next_first(ability, match):
    _later(ability, match[3], match[1], match[2])


def _later(ability, text, whose, step):
    """A delayed triggered ability. It remembers one thing, so several things have a trigger each."""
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
    data = f"{name} {step.split()[0].lower()} {'any' if whose.lower() == 'the' else '?c'} {ref.var if ref else 'nil'}"
    ability.write(ref.lhs if ref else [], [f"(assert (note (name later) (source ?self) (player ?c) (data {data})))"],
                  reads=bool(ref) and ref.group)


def exiled(ref):
    """What this effect has just exiled, which is a new object there."""
    return Ref("?back", [*ref.lhs, f"(did (action move) (was {ref.var}) (to exile) (object ?back))"], "zone-card", ref.plural)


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
    text = re.sub(r"^another target", "other target", match[2])
    if text.startswith("other target"):
        raise Unread(match[0])
    for part in re.split(r" and (?=each )", text):
        _deal_to(ability, source, value, part)
    ability.it = source


@effect(rf"(~|it) deals ({N}|that much|twice X) damage to (.+?)(?:, where X is (.+))?")
def _damage(ability, match):
    _deal(ability, match[1], match[2], match[3], match[4])


@effect(r"(~|it) deals damage to (.+?) equal to (.+)")
def _damage_equal(ability, match):
    _deal(ability, match[1], "X", match[2], match[3])


@effect(r"(~|it) deals damage equal to (.+?) to (.+)")
def _damage_equal_first(ability, match):
    _deal(ability, match[1], "X", match[3], match[2])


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


@effect(rf"~ deals ({NUMBER}) damage divided as you choose among (one or two|one, two, or three|any number of|up to {NUMBER}) (targets|target .+)")
def _damage_divided(ability, match):
    many = number(match[1])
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
    value = amount(ability, many)
    ability.x = outer
    return multiply(value, how_many(ability, each)) if each else value


@effect(rf"(?:({WHO}) )?draws? cards equal to (.+)")
def _draw_equal(ability, match):
    value = quantity(ability, match[2])
    _give_amount(ability, who(ability, match[1] or "you"), "draw", "count", value)


@effect(rf"(?:({WHO}) )?(gain|lose)s? ({N}|that much|twice X) life(?: for each (.+)|, where X is (.+))?")
def _life(ability, match):
    value = _worth(ability, match[3], match[4], match[5])
    _give_amount(ability, who(ability, match[1] or "you"), f"{match[2].lower()}-life", "amount", value)


@effect(rf"(?:({WHO}) )?(gain|lose)s? life equal to (.+)")
def _life_equal(ability, match):
    value = quantity(ability, match[3])
    _give_amount(ability, who(ability, match[1] or "you"), f"{match[2].lower()}-life", "amount", value)


@effect(rf"(?:({WHO}) )?(mill|discard|scry|surveil)s? ({N}|that many)(?: cards?)?(?:, where X is (.+))?")
def _cards(ability, match):
    if ("card" in match[0]) != (match[2].lower() in ("mill", "discard")):
        raise Unread(match[0])
    value = _worth(ability, match[3], None, match[4])
    _give_amount(ability, who(ability, match[1] or "you"), match[2].lower(), "count", value)


@effect(rf"(?:({WHO}) )?discards? (?:your|their) hand")
def _discard_hand(ability, match):
    _give_amount(ability, who(ability, match[1] or "you"), "discard", "count", Amount("1000"))


@effect(rf"({WHO} )?sacrifices? ({NUMBER}) (.+?)(?: of (?:their|your) choice)?")
def _sacrifice(ability, match):
    player = who(ability, (match[1] or "you").strip())
    many = number(match[2])
    things = read_things(match[3])
    if things.kind != "permanent" or "{controller}" in " ".join(things.tests):
        raise Unread(match[0])
    things.add("(eq {controller} ?c)")  # as rules see the choice, ?c is the player choosing
    ability.choose(player, things, many, many, "Choose what to sacrifice.",
                   lambda chosen: act(ability, chosen, "(action sacrifice) (object {})", leaves=True))
    ability.it = None


@effect(r"take an extra turn after this one")
def _extra_turn(ability, match):
    ability.todo([], "(action extra-turn) (player ?c)")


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


@effect(r"add (one|two|three|four|five) mana of any (?:one )?color")
def _add_any_mana(ability, match):
    many = number(match[1])
    if (many > 1) != ("any one" in match[0]):
        raise Unread(match[0])
    name = ability.new_name()
    ability.write([], [f"(assert (todo (action choose-color) (player ?c) (ability {name})))"])
    ability.branch(name, lambda: ability.todo(["(resolving (color ?color))"], "(action add-mana) (player ?c) (mana" + " ?color" * many + ")"))


# --- Libraries ---

SEARCH = (rf"(?:({WHO}) )?search(?:es)? (?:your|their) library for (?:an?|(?:up to )?({NUMBER})) (?:(.+?) )?cards?( with [^,]+?)?,? (?:and )?"
          r"(?:reveal (?:it|that card|them|those cards),? )?(?:and )?"
          r"put (?:it|that card|them|those cards|(one onto the battlefield tapped and the other)) "
          r"(into (?:your|their) (?:hand|graveyard)|onto the battlefield)( tapped)?"
          r"(?:,? then shuffle|, then that player shuffles)")


@effect(SEARCH)
def _search(ability, match):
    player = who(ability, match[1] or "you")
    many = number(match[2]) if match[2] else 1
    wanted = _library_card((match[3] or "") + (match[4] or ""))
    to = "battlefield" if "onto" in match[6] else match[6].split()[-1].lower()
    tapped = " (tapped TRUE)" if match[7] else ""
    if match[5]:
        if many != 2 or to != "hand":
            raise Unread(match[0])
        to, tapped = "battlefield", " (tapped TRUE) (rest hand)"
    ability.todo(player.lhs, f"(action search) (player {player.var}) (count {many}) {wanted} (to {to}){tapped}")


@effect(rf"search your library for an? (?:(.+?) )?card,(?: reveal (?:it|that card),)? then shuffle and put (?:it|the card|that card) on top")
def _search_to_top(ability, match):
    wanted = _library_card(match[1]) if match[1] else ""
    ability.todo([], f"(action search) (player ?c) (count 1) {wanted} (to library)")


@effect(r"your opponents can't cast spells this turn|each opponent can't cast spells this turn")
def _silence(ability, match):
    ability.write(["(player (id ?each&~?c))"], ["(assert (note (name cant-cast) (data ?each) (duration turn)))"])


@effect(r"double your life total")
def _double_life(ability, match):
    ability.todo(["(player (id ?c) (life ?life&:(> ?life 0)))"], "(action gain-life) (player ?c) (amount ?life)", reads=True)


@effect(r"you may play an additional land this turn")
def _extra_land(ability, match):
    ability.write([], ["(assert (note (name extra-land) (source ?self) (player ?c) (duration turn)))"])


PERMANENT_TYPES = [name for name in dict.fromkeys(CARD_TYPES.values()) if name not in SPELL_TYPES]


def _library_card(text):
    """Which cards in a hand or library fit, as slots of a to-do line. Each slot lists alternatives."""
    slots = {}
    text = text.strip()
    if match := re.fullmatch(r"(.*?) ?with (power|toughness|mana value) (\d+)(?: or less)", text):
        slots["amount" if match[2] == "mana value" else match[2]] = [match[3]]
        text = match[1]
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

LOOK = rf"(?:look at|reveal) the top ({N}) cards of your library(?:, where X is ([^.]+?))?"
REST = (r"(?:\. Put|,? and| and put|, then put) the (?:rest|other)(?: of (?:them|the cards|those cards))? "
        r"(on the bottom of your library(?: in any order| in a random order)?|into your graveyard|(?:back )?on top of your library in any order)")
ENDS = {"graveyard": "graveyard", "top": "top", "any order": "bottom-ordered"}


def _dig(ability, many, x, wanted, least, most, to, tapped, rest):
    count = _worth(ability, many, None, x)
    where = next((end for words, end in ENDS.items() if words in rest), "bottom")
    ability.todo(count.lhs, f"(action dig) (player ?c) (count {count.expr}) {wanted} (least {least}) (most {most}) "
                 f"(to {'hand' if 'hand' in to else 'battlefield'}){' (tapped TRUE)' if tapped else ''} (rest {where})", reads=count.reads)


@long_effect(LOOK + rf"\. (You may )?put (up to )?({NUMBER}) of (?:them|those cards) (into your hand|onto the battlefield)( tapped)?" + REST)
def _look_and_take(ability, match):
    many, x, may, few, most, to, tapped, rest = match.groups()
    most = number(most)
    _dig(ability, many, x, "", 0 if may or few else most, most, to, tapped, rest)


@long_effect(LOOK + rf"\. You may (?:reveal|put) (up to )?({NUMBER}) (?:(.+?) )?cards?( with [^,.]+?)? from among (?:them|those cards)"
             r"(?:,? and put (?:it|them|that card|those cards))? (into your hand|onto the battlefield)( tapped)?" + REST)
def _look_for(ability, match):
    many, x, few, most, kind, limit, to, tapped, rest = match.groups()
    _dig(ability, many, x, _library_card((kind or "") + (limit or "")), 0, number(most), to, tapped, rest)


@long_effect(LOOK + rf"\. Put all (.+?) cards (?:revealed this way|from among them) (into your hand|onto the battlefield)( tapped)?" + REST)
def _take_all(ability, match):
    many, x, kind, to, tapped, rest = match.groups()
    _dig(ability, many, x, _library_card(kind), 1000, 1000, to, tapped, rest)


@effect(LOOK + r",? (?:then|and) put them back in any order")
def _reorder(ability, match):
    _dig(ability, match[1], match[2], "", 0, 0, "hand", None, "top")


@effect(rf"you may put (an?|up to {NUMBER}) (?:(.+?) )?cards?( with [^,.]+?)? from your hand onto the battlefield( tapped)?")
def _from_hand(ability, match):
    many, kind, limit, tapped = match.groups()
    _choose_in_hand(ability, 0, number(many.split()[-1]), _library_card((kind or "") + (limit or "")), "Choose what to put onto the battlefield.",
                    "(action move) (object ?chosen) (to battlefield) (controller ?c)" + (" (tapped TRUE)" if tapped else ""))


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

@effect(rf"(?:({WHO}) )?creates? ({N}|that many) (tapped )?(Treasure|Clue|Food|Mutagen) tokens?(?: for each (.+)|, where X is (.+))?")
def _named_token(ability, match):
    value = _worth(ability, match[2], match[4 + 1], match[6])
    kind = match[4].capitalize()
    _create(ability, match[1], value, f'(name "{kind}") (types Artifact) (subtypes {kind})', match[3])


@effect(r"investigate( twice)?")
def _investigate(ability, match):
    _create(ability, None, Amount("2" if match[1] else "1"), '(name "Clue") (types Artifact) (subtypes Clue)', None)


@effect(rf"(?:({WHO}) )?create ([A-Z][\w' ]*), (a legendary .+)")
def _legendary_token(ability, match):
    if not _whole(ability, f"create {match[3]} named {match[2]}"):
        raise Unread(match[0])


@effect(rf"(?:({WHO}) )?creates? ({N}|that many) (tapped )?(legendary )?(\d+|X)/(\d+|X) (.+?) tokens?(?: with ({KEYWORDS_LIST}))?"
        r"(?: named ([A-Z][\w' -]*?))?(?: with ({KEYWORDS_LIST}))?( that(?:'s| are) tapped and attacking)?(?: for each (.+)|, where X is (.+))?".replace("{KEYWORDS_LIST}", KEYWORDS_LIST))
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
            + (f" (keywords {' '.join(keyword_words(words))})" if words else "") + (" (supertypes Legendary)" if legendary else "")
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


EXCEPT = {r"(?:it|the token|that token) isn't legendary": "(without Legendary)", rf"(?:it|the token) has ({KEYWORDS_LIST})": "keywords",
          r"(?:it|the token) is an? (.+?) in addition to its other (?:types|creature types|colors and types)": "types",
          r"(?:it|the token) is (\d+)/(\d+)": "size", r"it is an? (\d+)/(\d+) (.+?) in addition to its other (?:types|colors and types)": "both"}


def exceptions(text):
    """What follows "a copy of that, except", as slots for a create-token line."""
    slots = {}
    for part in re.split(r",? and (?=it |the token |has )|, (?=it |the token )", text.replace("it's ", "it is ") if text else ""):
        if not part:
            continue
        part = "it " + part if part.startswith("has ") else part
        found = next(((kind, m) for pattern, kind in EXCEPT.items() if (m := re.fullmatch(pattern, part, re.I))), None)
        if not found:
            raise Unread(text)
        kind, match = found
        if kind.startswith("("):
            slots["without"] = ["Legendary"]
        elif kind == "keywords":
            slots["keywords"] = keyword_words(match[1])
        if kind in ("size", "both"):
            slots["power"], slots["toughness"] = [match[1]], [match[2]]
        if kind in ("types", "both"):
            for slot, names in zip(("colors", "types", "subtypes"), read_kinds(match[3] if kind == "both" else match[1])):
                if names:
                    slots[slot] = names
    return "".join(f" ({slot} {' '.join(names)})" for slot, names in slots.items())


@effect(rf"(?:({WHO}) )?creates? (a|two|three) (tapped )?tokens? that(?:'s| are) (?:a )?cop(?:y|ies) of (.+?)(?:, except (.+))?")
def _copy_token(ability, match):
    player, many, tapped, of, but = match.groups()
    ref = what(ability, of)
    if ref.kind not in ("permanent", "zone-card") or ref.plural and not ref.group or ref.var in ability.removed:
        raise Unread(match[0])
    maker = who(ability, player or "you")
    ability.todo([*ref.lhs, *maker.lhs], f"(action create-token) (player {maker.var}) (count {number(many)}) (copy {ref.var}){exceptions(but)}"
                 + (" (tapped TRUE)" if tapped else ""), reads=ref.group)
    ability.made += 1
    ability.it = _new_tokens(many != "a" or ref.group) if ability.made == 1 else None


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


@long_effect(rf"exile the top (?:({N}) )?cards? of your library(?:, where X is ([^.]+?))?(?:\. |, then )(?:({WHEN}), )?"
             rf"you may (play|cast) (?:it|that card|them|those cards)(?: ({WHEN}))?")
def _impulse(ability, match):
    many, x, first, verb, last = match.groups()
    if bool(first) == bool(last):
        raise Unread(match[0])
    count = _worth(ability, many or "a", None, x)
    name = ability.new_name()
    ability.todo(count.lhs, f"(action exile-top) (player ?c) (count {count.expr}) (ability {name})", reads=count.reads)
    ability.branch(name, lambda: ability.write(["(chosen (object ?chosen))"], [
        f"(assert (permit (player ?c) (object ?chosen) (duration {SPANS[(first or last).lower()]}){' (play TRUE)' if verb == 'play' else ''}))"]))
    ability.it = None


# --- Choices and conditions ---

@long_effect(r"(create [^.]+ tokens?)\. If ([^,.]+), (?:it|they) enters? tapped and attacking")
def _tokens_attack_if(ability, match):
    _either(ability, match[1], match[2], f"{match[1]} that are tapped and attacking")


@long_effect(r"([^.]+)\. If ([^,.]+), (?:instead ([^.]+)|([^.]+?) instead)")
def _or_instead(ability, match):
    """One thing, or if this is true, another. Both know the same targets, so the second can't have targets of its own."""
    plain, needs, second = match[1], match[2], match[3] or match[4]
    if re.search(r"\btarget\b", second) or re.match(r"(?:you do|they do|you don't)\b", needs):
        raise Unread(match[0])
    if re.match(r"~ deals ", plain):
        second = re.sub(r"^it deals ", "~ deals ", second)
    _either(ability, plain, needs, second)


def _either(ability, plain, needs, second):
    lhs = condition(ability, needs)
    first, other = ability.new_name(), ability.new_name()
    ability.write(lhs, [f"(assert (todo (action then) (ability {other})))"], reads=True)
    ability.write([f"(not (and {' '.join(lhs)}))"], [f"(assert (todo (action then) (ability {first})))"])
    ability.branch(first, lambda: _must_read(ability, plain))
    it, made = ability.it, ability.made
    ability.made = 0
    ability.branch(other, lambda: _must_read(ability, second))
    ability.it = None if made or ability.made else it
    ability.made += made


@effect(r"you may (.+)")
def _you_may(ability, match):
    if re.match(r"(?:pay|cast|play|choose|reveal|have|look|put a .* from your hand)\b", match[1], re.I):
        raise Unread(match[0])
    _offer(ability, YOU, match[1], f"{match[1]}?")


@effect(rf"({WHO}) may (.+)")
def _they_may(ability, match):
    player = who(ability, match[1])
    if player.plural or re.match(r"(?:pay|cast|play|choose|reveal|have|look)\b", match[2], re.I):
        raise Unread(match[0])
    _offer(ability, player, f"that player {match[2]}", f"{match[2]}?")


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


def _when_you_do(ability, text):
    """A reflexive triggered ability, which chooses its targets once it triggers (rule 603.12)."""
    name = ability.new_name()
    ability.write([], [f"(assert (trigger-pending (ability {name}) (source ?self) (controller ?c)))"])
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


@effect(r"you may ((?:pay|sacrifice|discard|tap|exile|return|blight) .+?)\. (If|When) you do, (.+)")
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
    r"an opponent lost life this turn": ("lose-life", "~?c"), r"an opponent was dealt combat damage this turn": ("combat-damage", "~?c"),
    r"you attacked(?: with a creature)? this turn": ("attack", "?c"), r"a creature died this turn": ("died", "?"),
    r"a creature died under your control this turn": ("died", "?c"),
    r"a permanent (?:you controlled left the battlefield|left the battlefield under your control) this turn": ("left", "?c"),
    r"you sacrificed a permanent this turn": ("sacrificed", "?c"), r"you've scried or surveilled this turn": ("scry|surveil", "?c"),
    r"you've drawn two or more cards this turn": ("draw-2", "?c"), r"you've cast a spell this turn": ("cast", "?c")}


COUNTED = {"or more": ">=", "or fewer": "<=", "or less": "<="}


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


def _condition(ability, text, lasting):
    for pattern, (event, player) in HISTORY.items():
        if re.fullmatch(pattern, text, re.I):
            return _happened(event, player)
    if match := re.fullmatch(r"an? (\w+) entered the battlefield under your control this turn", text, re.I):
        if match[1].lower() in CARD_TYPES:
            return _happened(f"entered-{CARD_TYPES[match[1].lower()]}")
    if re.fullmatch(r"(?:~|it) entered(?: the battlefield)? this turn", text, re.I) and (ability is None or text[0] == "~"):
        return _happened("new", "?self")
    if re.fullmatch(r"you cast (?:it|~)", text, re.I) and ability is None:
        return ["(permanent (id ?self) (cast-from ~nil))"]
    if re.fullmatch(r"you control your commander", text, re.I):
        return ["(exists (permanent (controller ?c) (owner ?c) (commander TRUE) (left FALSE)))"]
    if re.fullmatch(r"~ is equipped", text, re.I):
        return ["(exists (permanent (attached-to ?self) (subtypes $? Equipment $?) (left FALSE)))"]
    if match := re.fullmatch(rf"(?:there (?:is|are)|you have) (?:({NUMBER}) or more|an?) (?:(.+) )?cards? in your graveyard", text, re.I):
        return at_least(number(match[1] or "a"), read_things(f"{match[2] or ''} cards in your graveyard".strip()), lasting)
    if match := re.fullmatch(rf"({NUMBER}) or more cards are in your graveyard", text, re.I):
        return at_least(number(match[1]), read_things("cards in your graveyard"), lasting)
    if text in ("~ was kicked", "it was kicked"):
        if ability is not None and ability.spell:
            return ["(resolving (paid kicker))"]
        return ["(permanent (id ?self) (paid kicker))"]
    if match := re.fullmatch(r"(?:(?:~|it|he|she)'s|its|his|her|their) sneak cost was paid|~ was cast using (teamwork)", text, re.I):
        paid = f"(paid {match[1] or 'sneak'})"
        return [f"(resolving {paid})" if ability is not None and ability.spell else f"(permanent (id ?self) {paid})"]
    if match := re.fullmatch(r"(?:~|it) (is|isn't) prepared|(?:it|he|she)'s (not )?prepared", text, re.I):
        state = "FALSE" if match[1] == "isn't" or match[2] else "TRUE"
        return [f"(permanent (id ?self) (prepared {state}))"]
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
    if match := re.fullmatch(rf"your devotion to ({COLOR}) is (less than|greater than or equal to) ({NUMBER})", text, re.I):
        return [f"(player (id ?c) (devotion $?devotion&:({'<' if 'less' in match[2] else '>='} (counter-count {COLORS[match[1].lower()]} "
                f"?devotion) {number(match[3])})))"]
    if match := re.fullmatch(rf"you control ({NUMBER}) or fewer (other )?(.+)", text, re.I):
        things = read_things(("other " if match[2] else "") + match[3] + " you control")
        found, = at_least(number(match[1]) + 1, things, lasting)
        return [f"(not (and {found}))"]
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
