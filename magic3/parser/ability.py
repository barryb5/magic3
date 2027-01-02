"""Writes the CLIPS rules for one ability: its targets, and what it does as it resolves.

An ability resolves in steps. Rules in one step all see the game as it was when the step began, and their lines are carried
out in the order written. Something that must see the result of an earlier instruction goes in a new step.
"""
import itertools
import re
from dataclasses import dataclass, field

from .things import Things, Unread

# Slots of the resolving fact, by the variable that rules use for them.
RESOLVING = {"?c": "controller", "?self": "source", "?t": "timestamp", "?x": "x", "?about": "about", "?much": "much", "?spell": "object"}
PICKING = {"?c": "controller", "?self": "source", "?x": "x"}


def uses(text, var):
    return re.search(re.escape(var) + r"(?![\w-])", text) is not None


def head(kind, about, text, variables, extra=""):
    """(resolving (ability ...) (controller ?c) ...), with only the variables that the text uses."""
    slots = "".join(f" ({slot} {var})" for var, slot in variables.items() if uses(text, var))
    return f"({kind} {about}{slots}{extra})"


def rule(name, lhs, rhs, salience=0):
    chosen = " ".join(f"({slot} ?{slot}&~nil)" for slot in ("chosen-type", "chosen-color", "chosen-value", "attached-player")
                      if f"?{slot}" in (text := " ".join([*lhs, *rhs])) and f"({slot} ?{slot})" not in text)
    if chosen:  # what was chosen as this entered, or the player it is on. A logical pattern must come first
        first = f"(permanent (id ?self) {chosen})"
        lhs = [lhs[0].replace("(logical ", f"(logical {first}\n            ", 1), *lhs[1:]] if lhs[0].startswith("(logical ") else \
            [lhs[0], first, *lhs[1:]]
    lines = [f"(declare (salience {salience}))"] if salience else []
    return f"(defrule {name}\n   " + "\n   ".join([*lines, *lhs]) + "\n   =>\n   " + "\n   ".join(rhs) + ")"


@dataclass
class Ref:
    """Objects or players that an instruction is about. `lhs` finds each of them as `var`."""
    var: str
    lhs: list = field(default_factory=list)
    kind: str = "permanent"  # or zone-card, stack-item, player
    plural: bool = False
    group: bool = False  # found by looking at the board, so it changes as the board does
    chosen: int | None = None  # which choice this was
    any_target: bool = False  # may be a permanent or a player
    step: str | None = None  # the step that first mentioned a group
    token: bool = False  # tokens that this effect made
    theirs: bool = False  # a target that the text says an opponent controls, who can then be "that player"

    def slot(self, name, var):
        """A pattern that finds more about it. Something that has gone is seen as it last was, if this step removed it."""
        return f"({self.kind} (id {self.var}) ({name} {var}))"


@dataclass
class Amount:
    """A number, as a CLIPS expression, with any patterns it needs."""
    expr: str
    lhs: list = field(default_factory=list)
    reads: bool = False  # depends on the game at the moment it is worked out
    settled: bool = False  # stays the same while this resolves, so later sentences may use it as X

    @property
    def fixed(self):
        return re.fullmatch(r"-?\d+", self.expr) is not None

    def times(self, n):
        return self if n == 1 else Amount(str(int(self.expr) * n) if self.fixed else f"(* {n} {self.expr})", self.lhs, self.reads)

    def negative(self):
        return self.times(-1)


class Ability:
    def __init__(self, card, name, output, facts, *, spell=False, event=None, x=None):
        self.card, self.name, self.out, self.facts, self.spell = card, name, output, facts, spell
        self.step = f"(ability spell) (card {card})" if spell else f"(ability {name})"
        self.event = event or {}  # what a trigger can remember: "it", "player" or "amount" -> (variable, Ref or Amount)
        self.about = None  # which of those it does remember
        self.much = False  # whether it remembers the amount beside that
        self.x = x  # an Amount, if X has a value
        self.it = self.they = self.amount = None  # what "it", "that player" and "that much" now mean
        self.removed = {}  # variable -> the step in which that object left
        self.changed = False  # whether this step does anything yet
        self.waiting = False
        self.overload = False
        self.sacrifices = False  # whether something was sacrificed to pay for this
        self.exiled = None  # the one thing that the last instruction to exile something exiled
        self.milled = False  # whether "those cards" are what the last instruction milled
        self.made = 0  # how many instructions made tokens
        self.itself = False  # whether "it" means the source when nothing else has been mentioned
        self.notes_mana = None  # the name of an ability that asks whether it has added mana this turn
        self.picks_type = False  # whether an instruction had a creature type chosen
        self.limit = ""  # the cast-option that these targets need, or that does without them
        self.targets = ()  # the mode and slot of each group of targets so far
        self._slots, self._steps, self._rules = itertools.count(1), itertools.count(2), itertools.count(1)
        self._vars, self._choices, self._rank = itertools.count(1), itertools.count(1), 0
        self.latest_choice = None

    # --- Writing rules ---

    def var(self):
        return f"o{next(self._vars)}"

    def write(self, lhs, rhs, reads=False, changes=True):
        """An instruction. With `reads`, it must see the results of the instructions before it."""
        seen = "(did " in " ".join(lhs)  # what earlier steps did
        if self.waiting or (reads or seen) and self.changed:
            self.next_step()
        # Something that left in an earlier step can't be seen any more, unless it was a target.
        if any(f"(id {var})" in " ".join(lhs) and not re.fullmatch(r"\?t\d+", var) for var, step in self.removed.items() if step != self.step):
            raise Unread("something that left too long ago")
        self._rank -= 1
        text = " ".join([*lhs, *rhs])
        first = head("resolving", self.step, text, {**RESOLVING, **({"?chosen-type": "chosen-type"} if self.picks_type else {})})
        self.out.append(rule(f"{self.name}-does-{next(self._rules)}", [first, *lhs], rhs, self._rank))
        self.changed = self.changed or changes

    def todo(self, lhs, line, reads=False):
        if self.notes_mana and re.search(r"\(action add-mana(?:-of)?\)", line):
            line += f" (source ?self) (ability {self.notes_mana})"
        self.write(lhs, [f"(assert (todo {line}))"], reads)

    def new_name(self):
        return f"{self.name}-step-{next(self._steps)}"

    unique = new_name

    def begin(self, name):
        self.step, self.changed, self.waiting, self._rank = f"(ability {name})", False, False, 0

    def next_step(self):
        name = self.new_name()
        self.waiting = False
        self.write([], [f"(assert (todo (action then) (ability {name})))"])
        self.begin(name)

    def branch(self, name, body):
        """Writes `body` as a side step that a line already written leads to, then goes on after it."""
        outer = self.step, self._rank
        self.begin(name)
        body()
        self.step, self._rank = outer
        self.changed = self.waiting = True  # a side step runs after the other lines of this step, so what follows waits

    # --- What it is about ---

    def remember(self, name):
        """What the trigger was about. An ability can remember one thing, and an amount."""
        if name not in self.event:
            raise Unread(f"no {name} here")
        if name == "amount" and self.about not in (None, name):
            self.much = True
            return Amount("?much")
        if self.about not in (None, name):
            raise Unread(f"both {self.about} and {name}")
        self.about = name
        return self.event[name][1]

    def target(self, things, least="1", most="1", *, player=None, divide=None, others=False, each_opponent=False):
        """Needs a target among these Things. `player` is any, opponent or None. With `others`, not one that was targeted before.
        With `each_opponent`, one from each of them who has any."""
        slot = next(self._slots)
        about = f"(card {self.card})" if self.spell else f"(ability {self.name})"
        self.facts.append(f"(needs-target {about}{self.mode} (slot {slot}) (min {least}) (max {most})"
                          + (f" (divide {divide})" if divide else "") + (" (each-opponent TRUE)" if each_opponent else "")
                          + (f" (other-than {' '.join(self.earlier())})" if others else "") + (" (without overload)" if self.overload else "") + self.limit + ")")
        self.targets += ((self.mode, slot),)
        picking = f"(ability spell) (card {self.card})" if self.spell else f"(ability {self.name})"
        for n, one in enumerate(things):
            patterns, pick = one.pattern("p"), "(object ?p)"
            self.pick_rule(f"{self.name}-target-{slot}-{n}", picking + self.mode, patterns, f"(slot {slot}) {pick}")
        if player:
            other = "&~?c" if player == "opponent" else ""
            self.pick_rule(f"{self.name}-target-{slot}-player", picking + self.mode, [f"(player (id ?p{other}))"],
                           f"(slot {slot}) (player ?p)")
        var = f"?t{slot}"
        both = bool(things) and bool(player)
        fields = f"(object {var}&~nil)" if things else f"(player {var}&~nil)"
        ref = Ref(var, [f"(target (slot {slot}) {fields})"], things[0].kind if things else "player",
                  plural=most != "1" or each_opponent, any_target=both)
        return ref

    mode = ""

    def earlier(self):
        """The slots of the targets that this mode already has."""
        return [str(slot) for mode, slot in self.targets if mode == self.mode]

    def pick_rule(self, name, picking, patterns, pick):
        text = " ".join(patterns)
        self.out.append(rule(name, [head("picking", f"(id ?id) {picking}", text, PICKING), *patterns],
                             [f"(assert (may-pick (for ?id) {pick}))"]))

    def choose(self, who, things, least, most, reason, body):
        """`who` picks among these Things without targeting them. `body` is then called with what was chosen."""
        name = self.new_name()
        self.pick_rule(f"{name}-choices", f"(ability {name})", things.pattern("p"), "(object ?p)")
        self.write(who.lhs, [f'(assert (todo (action choose) (player {who.var}) (count {most}) (least {least}) (ability {name})',
                             f'              (reason "{reason}")))'])
        self.latest_choice = n = next(self._choices)
        chosen = Ref("?chosen", ["(chosen (object ?chosen))"], things.kind, plural=str(most) != "1", chosen=n)
        self.branch(name, lambda: body(chosen))
        return chosen

    def current(self, ref):
        """Checks that this reference still works, or raises Unread."""
        if ref is None:
            raise Unread("a pronoun with nothing before it")
        if ref.chosen and ref.chosen != self.latest_choice:
            raise Unread("a choice made too long ago")
        return ref

    def about_ref(self, ref, name, var):
        """Patterns that find a slot of something an instruction mentioned, even if this step has just moved it."""
        return [*ref.lhs, ref.slot(name, var)]


YOU = Ref("?c", kind="player")
SELF = Ref("?self", kind="permanent")
