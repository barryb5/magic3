"""The whiteboard: small facts that the engine and card rules both read and edit.

Card rules run in CLIPS, which keeps its own copy (see rules.py). magic3/rules/1-facts.clp lists every field.
Kinds of fact:

  written by the engine, read-only for card rules
    player, permanent, stack-item, turn    the game picture
    entering                               a card a todo line would put onto the battlefield
    burying                                a card or token a todo line would put into a graveyard
    choosing                               the player about to be offered actions
    happened                               what just took place
    resolving, target, chosen              the spell or ability resolving now, and what was picked for it
    picking                                a choice of targets, or another choice, about to be offered
    zone-card                              a card in a graveyard or exile
    phased-out                             a permanent that is phased out, which has no permanent fact
    did                                    something the effect resolving now has already done
  open to card rules
    todo              what is about to happen
    action            what the player with priority may do
    proposal          a replacement effect's suggested change to a todo line
    trigger-pending   a triggered ability waiting to go on the stack
    may-pick          a legal answer to a picking fact
    permit            a card a player may cast from an unusual place
    allowance         a change to a player's limits: extra land plays, or no maximum hand size
    cost-change       makes a player's next spell cost more or less
    effect            a continuous effect, applied by the layers
    note              anything a rule wants to remember
"""
import itertools

ENGINE = "engine"
READ_ONLY = {"player", "permanent", "stack-item", "turn", "entering", "burying", "choosing", "happened", "resolving",
             "picking", "target", "chosen", "zone-card", "phased-out", "did"}


class Fact:
    def __init__(self, id, kind, fields):
        self.id, self.kind, self.fields = id, kind, fields
        self.version = 0  # goes up on every change, so rules can match the fact again

    def __getitem__(self, name):
        return self.fields[name]

    def __contains__(self, name):
        return name in self.fields

    def get(self, name, default=None):
        return self.fields.get(name, default)

    def __repr__(self):
        return f"({self.kind} {' '.join(f'({k} {v})' for k, v in self.fields.items())})"


class Offer(dict):
    """The fields of an action fact that the engine posts again each time it offers the same thing. They are never edited, so the
    key by which rules.py finds what it sent CLIPS for them before is kept here."""
    __slots__ = ("key",)

    def __init__(self, **fields):
        super().__init__(fields)
        self.key = repr(self)


class Whiteboard:
    def __init__(self):
        self.writer = ENGINE  # the rule now firing, or the engine
        self.on_edit = None  # called with (writer, verb, fact), for tracing
        self._facts = {}  # kind -> {fact id: fact}
        self.touched = {}  # fact id -> each fact posted, changed or erased since rules.py last sent CLIPS the changes
        self._ids = itertools.count(1)

    def facts(self, kind):
        found = self._facts.get(kind)
        return list(found.values()) if found else []

    def versions(self, but):
        """The ID and version of every fact that isn't of the kind `but`. While these stay the same, so do the facts."""
        return [(id, fact.version) for kind, facts in self._facts.items() if kind != but for id, fact in facts.items()]

    def has(self, fact):
        return fact.id in self._facts.get(fact.kind, {})

    def post(self, kind, **fields):
        self._check(kind)
        if (facts := self._facts.get(kind)) is None:
            facts = self._facts[kind] = {}
        if kind != "todo":  # like CLIPS, an exact duplicate is not added twice
            for fact in facts.values():
                if fact.fields == fields:
                    return fact
        fact = Fact(next(self._ids), kind, fields)
        facts[fact.id] = self.touched[fact.id] = fact
        self._report("add", fact)
        return fact

    def change(self, fact, **fields):
        self._check(fact.kind)
        fact.fields = {**fact.fields, **fields}
        fact.version += 1
        self.touched[fact.id] = fact
        self._report("rewrite", fact)

    def erase(self, fact):
        self._check(fact.kind)
        self._facts[fact.kind].pop(fact.id, None)
        self.touched[fact.id] = fact
        self._report("erase", fact)

    def clear(self, kind):
        for fact in self.facts(kind):
            self.erase(fact)

    def _check(self, kind):
        if self.writer != ENGINE and kind in READ_ONLY:
            raise PermissionError(f"Rule {self.writer} tried to edit a {kind} fact, which only the engine may do.")

    def _report(self, verb, fact):
        if self.on_edit:
            self.on_edit(self.writer, verb, fact)
