"""The core engine. It knows the rules of Magic but no cards.

The engine is a Python generator: it runs until a player must choose, pauses, and carries on with the answer.
Every method written with `yield from` can pause this way.

Every change goes through carry_out: write the plan on the whiteboard, let card rules edit it, then do what is left.
"""
import functools
import inspect
import itertools
import random
import re
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from operator import attrgetter
from types import SimpleNamespace

from ..importer.deck import card_key
from ..parser.words import CREATURE_TYPES, SUBTYPES_OF
from . import announce, attachments, combat, handlers, loops
from .checks import CHECKS, chapters, day_and_night, forget
from .handlers import HANDLERS
from .layers import characteristics, subtypes_of
from .rules import ClipsRules
from .state import BLANK, State, bestowed_face, face_key, face_keywords, is_room, prepare_spell
from .whiteboard import Offer, Whiteboard

NO_PRIORITY = {"untap", "cleanup"}
STEPS = ["untap", "upkeep", "draw", "main-1", "begin-combat", "declare-attackers", "declare-blockers",
         "first-strike-damage", "combat-damage", "end-combat",
         "main-2", "end", "cleanup"]
PHASES = {step: phase for phase, steps in {
    "beginning": ["untap", "upkeep", "draw"], "main-1": ["main-1"], "main-2": ["main-2"], "ending": ["end", "cleanup"],
    "combat": ["begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage", "combat-damage",
               "end-combat"]}.items() for step in steps}
# These lines ask a player something or start a further step of an effect, so they wait for the rest of the plan.
LAST = {"then", "choose", "choose-color", "choose-type", "choose-sector", "offer", "offer-each", "cast", "cast-copy"}
BOTTOM = float("inf")  # more cards than any library holds
BASIC_LAND_MANA = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}
COLORS = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}
HAND_SIZE = 7
FIRST_STEPS = ("untap", "begin-combat", "main-2")  # these always start a new phase, even straight after another of its kind
DID_FIELDS = ("action", "object", "was", "from", "to", "player", "amount", "excess", "counters")
NAP_LIMIT = 100
# Lines after which the picture is still right. It has no mana pools, and the others do everything by carrying out lines of their own,
# which ends with the picture right.
UNSEEN = {"add-mana", "draw", "then"}
OFFERS_KEPT = 1_000  # cards and lands whose offers are kept to post again, after which it starts afresh
CAUSED = "draw-card", "lose-life"  # events whose entries in the log say which permanent's ability did it
COST_LINES = {"sacrifice": {"action": "sacrifice"}, "tap": {"action": "tap"}, "discard": {"action": "move", "to": "graveyard"},
              "exile": {"action": "move", "to": "exile"}, "return": {"action": "move", "to": "hand"}}


def _is_pictured(line):
    """Whether the picture shows what this line would do, as an entering or burying fact."""
    return line["action"] == "create-token" or line["action"] == "move" and line["to"] in ("battlefield", "graveyard")


def _cost_line(does):
    if does.startswith("blight-"):
        return {"action": "add-counters", "counters": {"-1/-1": int(does[len("blight-"):])}}
    return COST_LINES[does]


class IllegalAnswer(Exception):
    """The answer was refused. The same decision stays open."""


@dataclass
class Option:
    id: int
    label: str
    data: dict  # what the option means, for programs


@dataclass
class Decision:
    id: int
    player: int
    kind: str
    prompt: str
    options: list

    def to_json(self):
        return asdict(self)


def _add_bonuses(ability, bonuses):
    """Adds what mana-bonus facts say to each choice of a mana ability. Its `bonuses` say how much of each choice is whose."""
    whole = {}
    if "mix" in ability:  # only one colour of it, to keep the choices few
        many = ability.pop("mix")
        ability["adds"] = [mana * many for mana in ability["adds"]]
    for made in ability["adds"]:
        picks = [[(bonus["source"], list(more)) for more in ([[m] for m in dict.fromkeys(made)] if bonus.get("same") else bonus["adds"])]
                 for bonus in bonuses]
        for pick in itertools.product(*picks):
            extra = [m for _, more in pick for m in more]
            whole.setdefault((*made, *extra), list(pick))
    ability["adds"], ability["bonuses"] = [list(mana) for mana in whole], list(whole.values())


def _made(ability, mana):
    """Splits this choice into what the ability itself makes, and what each bonus adds."""
    more = ability["bonuses"][ability["adds"].index(mana)] if "bonuses" in ability else []
    return mana[:len(mana) - sum(len(extra) for _, extra in more)], more


def _change_cost(cost, change):
    """More generic mana, or less but never below zero (rule 601.2f)."""
    generic = max(sum(int(s) for s in cost if s.isdigit()) + change, 0)
    return ([str(generic)] if generic else []) + [s for s in cost if not s.isdigit()]


def copy_data(obj, changes, own=None):
    """The copiable values of a permanent or card, "except" for these changes (rule 707.2). `own` is the face of what becomes the
    copy, for what it keeps."""
    if is_room(obj.data):  # both halves are copied, but not which are unlocked (rule 709.5b)
        return {**obj.data, "faces": [_changed(face, changes) for face in obj.data["faces"]],
                "given": [*obj.data.get("given", []), *(changes.get("keywords") or [])]}
    face = _changed(obj.copiable, changes)
    if own and "colors" in (changes.get("keeps") or []):
        face["colors"] = list(own["colors"])
    keywords = face_keywords(obj.data, 0 if obj.copy_of else obj.face)
    keywords += [name for name in changes.get("keywords") or [] if name not in keywords or name.startswith("has-")]
    return {**obj.data, "layout": "token", "keywords": keywords, "faces": [face], "prepares": prepare_spell(obj.data)}


def token_data(obj, changes):
    """The card data of a token that is a copy of this, and which face is up. One of something double-faced has both faces, with these
    changes to each (rule 707.8a)."""
    data = obj.card.data
    if obj.copies or obj.down or data["layout"] not in ("transform", "modal_dfc"):
        return copy_data(obj, changes), 0
    given = [*data.get("given", []), *(changes.get("keywords") or [])]
    return {**data, "faces": [_changed(face, changes) for face in data["faces"]], "given": given}, obj.face


def _changed(face, changes):
    face = deepcopy(face)
    without, replaced = changes.get("without") or [], changes.get("set") or []
    if "colors" in replaced:
        face["colors"] = []
    if "types" in replaced:  # its subtypes go too, unless they belong to a type it still has (rule 205.1a)
        face["types"] = []
        face["subtypes"] = [name for name in face["subtypes"] if any(name in SUBTYPES_OF.get(kind, ()) for kind in changes["types"])]
    if "subtypes" in replaced:
        kinds = [names for names in SUBTYPES_OF.values() if names & set(changes["subtypes"])]
        face["subtypes"] = [name for name in face["subtypes"] if not any(name in names for names in kinds)]
    if "name" in changes:
        face["rules"], face["name"] = face_key(face), changes["name"]
    face["supertypes"] = [name for name in face["supertypes"] if name not in without]
    for slot in ("supertypes", "types", "subtypes", "colors"):
        face[slot] = face[slot] + [name for name in changes.get(slot) or [] if name not in face[slot]]
    if "mana-cost" in without:
        face["manaCost"] = None
    for slot in ("power", "toughness"):
        if slot in changes:
            face[slot] = {"value": changes[slot]}
    return face


def _card_picture(obj, turn, subtypes):
    if obj.face_down:
        return {"id": obj.id, "zone": obj.zone, "owner": obj.card.owner}
    face = obj.printed
    return {"id": obj.id, "zone": obj.zone, "card": obj.key, "name": face["name"], "owner": obj.card.owner, "types": face["types"],
            "subtypes": subtypes, "supertypes": face["supertypes"], "mana-value": obj.mana_value,
            "counters": dict(obj.counters), "suspended": obj.suspended, "discarded": obj.discarded == turn}


# All that can change in the pictures of a permanent, a card in a graveyard or exile, and a player, so that a part of the picture is kept
# while these are the same. What else they show is compared there: characteristics, counters, and the sizes of a hand and library.
BESIDES = attrgetter("protector", "color", "kind", "value", "sector", "prepared", "cast")
IN_PILE = attrgetter("id", "face", "face_down", "suspended", "discarded", "down", "bestowed", "choices", "copies", "words")
SEATED = attrgetter("id", "life", "poison", "experience", "rad", "speed", "spells", "lost", "completed")
COUNTERS = attrgetter("counters")


@functools.lru_cache(1024)
def _devotion(symbols):
    """What these mana symbols add to their controller's devotion, by colour."""
    count = Counter()
    for symbol in symbols:
        colors = [color for color in "WUBRG" if color in symbol]
        # And for each two colours, as a hybrid symbol counts once for both (rule 700.5).
        count.update(colors + [f"{a}/{b}" for a, b in itertools.combinations("WUBRG", 2) if a in colors or b in colors])
    return tuple(count.items())


class Game:
    """Create one, call start(), then answer game.decision until it is None."""

    def __init__(self, decks, seed=0, rules=None, unsupported="uncastable"):
        """unsupported: a card whose text has no rules is "uncastable", or is played as if its text were "blank"."""
        self.random = random.Random(seed)
        self.rules = rules or ClipsRules(decks)
        self.unsupported = unsupported
        self.board = Whiteboard()
        self.state = State(len(decks))
        self.decision = None
        self.choices = []  # every option ID picked; with the seed, this replays the game
        self.log = []  # everything that has happened
        self.recalled = []  # a spell that has left the stack, for an ability about it that is resolving now
        self.departed = {}  # permanents that just left, as they last were, for "when this dies" triggers
        self.fighters = {}  # permanent ID -> what it is doing in combat
        self.hosts_found = None  # what Auras and Equipment could be on at the last check, and all that rules saw then
        self.hosts_kept = None  # the same, and only what that answer came from, kept by attachments.hosts_to_keep
        self.words_seen = None, frozenset()  # kept by checks.words_in_play
        self.answers = {}  # what rules last said may be picked, for announce.candidates
        self.settled = False  # whether the last check of state-based actions ended with nothing to do
        self.sources = {}  # permanent ID -> the mana abilities the player now choosing could use
        self.plans = {}  # payments already worked out for those sources, and under "kept", for those that each player had last
        self.offered = None  # the last answer of find_actions: what it came from, the actions, and what it left in the fields above
        self.declined = {}  # player -> that answer, if they passed and nothing has been done since
        self._offered = {}  # what a card's offers turn on -> the card data they were made from, and the offers, to post again
        self._ruled = {}  # name and text of a side of a card -> whether it has rules, which stays so all game
        self.resolving = {}  # the spell or ability whose instructions are being carried out
        self._events = []  # what has happened but is not on the whiteboard yet
        self._characteristics = {}
        self._picture = {}  # key -> the whiteboard fact showing it
        self._shown = ()  # the parts of the last picture, in order, each of them key -> what that fact was last given
        self._drawn = {}  # permanent ID -> what its picture adds to its characteristics, and the picture
        self._worlds = []  # the permanents that are worlds, for as long as the characteristics are the same
        self._table = None, {}  # what the pictures of all permanents add to their characteristics, and that part of the picture
        self._seats = None, {}, None  # what the pictures of the players were drawn from, that part, and the devotion in it
        self._piles = None, {}  # what the pictures of cards in exile and graveyards were drawn from, and that part
        self._devoted = None, {}  # who controls which mana symbols, and the devotion that comes to
        self._card_pictures = {}  # ID of a card in a graveyard or exile -> what its picture was drawn from, and the picture
        self.loop = loops.LoopWatch()
        self._running = None
        self._decisions = 0
        for player, deck in enumerate(decks):
            self.state.players[player].identity = [
                color for color in "WUBRG" if any(color in deck["cards"][key]["colorIdentity"] for key in deck["commanders"])]
            for key in deck["commanders"]:
                self.state.add_card(player, key, deck["cards"][key], "command", commander=True)
            for item in deck["main"]:
                for _ in range(item["count"]):
                    self.state.add_card(player, item["card"], deck["cards"][item["card"]], "library")

    # --- Talking to players ---

    def start(self):
        self._running = self._play()
        self._advance(None)

    def answer(self, decision_id, option_id):
        if self.decision is None or decision_id != self.decision.id:
            raise IllegalAnswer("That decision is not open.")
        if option_id not in range(len(self.decision.options)):
            raise IllegalAnswer("That option was not offered.")
        self.choices.append(option_id)
        self._advance(option_id)

    def _advance(self, option_id):
        try:
            self.decision = self._running.send(option_id)
        except StopIteration:
            self.decision = None

    def ask(self, player, kind, prompt, options):
        """Options are (label, data) pairs. Returns the data of the one picked."""
        self._decisions += 1
        picked = yield Decision(self._decisions, player, kind, prompt,
                                [Option(i, label, data) for i, (label, data) in enumerate(options)])
        if loops.optional(kind, options, options[picked][1]):
            self.loop.acted()
        return options[picked][1]

    def ask_command_zone(self, obj):
        choice = yield from self.ask(obj.card.owner, "command-zone", f"Where should {self.name(obj.id)} go?", [
            ("Put it in the command zone", {"move": True}), ("Leave it", {"move": False})])
        return choice["move"]

    def ask_player(self, player, kind, prompt, players):
        """Which of these players, without asking if there is only one."""
        if len(players) == 1:
            return players[0]
        return (yield from self.ask(player, kind, prompt, [(f"Player {p}", {"player": p}) for p in players]))["player"]

    def ask_color(self, player, without=None):
        return (yield from self.ask(player, "color", "Choose a color.",
                                    [(name, {"color": letter}) for name, letter in COLORS.items() if letter != without]))["color"]

    def ask_creature_type(self, player, without=()):
        """Offers the types on this player's own cards, commonest first, and those of what is in play. Others are legal, but
        nobody has a use for them."""
        found = Counter(kind for obj in self.state.objects.values() if obj.card and (obj.card.owner == player or obj.zone == "battlefield")
                        for face in obj.card.data["faces"] for kind in face["subtypes"] if kind in CREATURE_TYPES and kind not in without)
        names = [kind for kind, _ in sorted(found.items(), key=lambda pair: (-pair[1], pair[0]))] or ["Human"]
        return (yield from self.ask(player, "creature-type", "Choose a creature type.", [(k, {"kind": k}) for k in names]))["kind"]

    def learn_words(self, obj):
        """Has rules read for each side of something whose text was changed, as it is now worded."""
        for number, face in enumerate(obj.data["faces"] if obj.words else ()):
            if (worded := obj.worded(face)) is not face:
                self.rules.learn(obj.data, number, worded)

    def ask_chapter(self, player, card):
        """Where a Saga with read ahead starts (rule 702.155b)."""
        last = max(chapter["number"] for chapter in self.rules.stated("chapter", card))
        options = [(f"Chapter {n}", {"chapter": n}) for n in range(1, last + 1)]
        return (yield from self.ask(player, "chapter", "Which chapter does it start with?", options))["chapter"]

    @property
    def over(self):
        left = len(self.state.turn_order())
        return self.state.winner is not None or self.state.drawn or left == 0 or (left == 1 and len(self.state.players) > 1)

    @property
    def winner(self):
        if self.state.winner is not None:
            return self.state.winner
        if self.state.drawn:
            return None
        left = self.state.turn_order()
        return left[0] if self.over and left else None

    def name(self, object_id):
        return self.state.objects[object_id].title

    def look(self, obj):
        """A permanent's current characteristics, after continuous effects."""
        return self._characteristics.get(obj.id) or characteristics(self.state, self.board.facts("effect"))[obj.id]

    def _every_kind(self):
        """The players for whom an every-creature-type note is on the whiteboard."""
        return {note.fields["player"] for note in self.board.facts("note") if note.fields["name"] == "every-creature-type"}

    def kinds_of(self, obj, face, caster=None, every=None):
        """The subtypes of this side of a card that isn't on the battlefield. For some players, every creature card they own and
        every creature spell they control is every creature type. An every-creature-type note says for whom.
        `every` is those players, if they are known already."""
        sides = obj.card.data["faces"]
        keywords = obj.keywords if face is obj.printed else [k.lower() for k in face_keywords(obj.card.data, sides.index(face))] if face in sides else []
        if "Creature" in face["types"]:
            player = caster if caster is not None else obj.controller if obj.zone == "stack" else obj.card.owner
            if player in (self._every_kind() if every is None else every):
                keywords = [*keywords, "changeling"]
        return subtypes_of(face, keywords)

    def _zone_card_picture(self, obj, every):
        """A card in a graveyard or exile, drawn again only if something that its picture shows has changed."""
        if obj.down or obj.bestowed or obj.copies or obj.words:  # rare there, and some of these are changed in place
            return _card_picture(obj, self.state.turn, self.kinds_of(obj, obj.printed, every=every))
        drawn_from = (obj.face, obj.face_down, obj.suspended, obj.discarded == self.state.turn, obj.choices.get("x", 0),
                      obj.card.owner in every, dict(obj.counters) if obj.counters else {})
        drawn = self._card_pictures.get(obj.id)
        if drawn is None or drawn[0] != drawn_from:
            drawn = self._card_pictures[obj.id] = drawn_from, _card_picture(obj, self.state.turn, self.kinds_of(obj, obj.printed, every=every))
        return drawn[1]

    def picture_of(self, permanent, seen=None):
        """What card rules see. `left` marks one that has just gone, shown as it last was. `seen` is its characteristics, if they
        have only just been worked out. They have its key too, unless it has lost its abilities."""
        return self._permanent_picture(seen or self.look(permanent), self._besides(permanent, seen))

    def _besides(self, permanent, seen):
        """All that a permanent's picture shows besides its characteristics. What can change in place is copied, so that this can
        be compared with the next. What can change has to be in BESIDES too."""
        return (seen and seen["card"] or permanent.key, dict(permanent.counters) if permanent.counters else {},
                permanent.protector, permanent.color, permanent.kind, permanent.value, permanent.sector, permanent.card.token,
                permanent.prepared is not None, dict(permanent.cast) if permanent.cast else {}, self.fighters.get(permanent.id))

    def _permanent_picture(self, seen, besides):
        """Made from these alone, because _draw_picture keeps the picture for as long as they are the same."""
        prints, counters, protector, color, kind, value, sector, token, prepared, cast, fighting = besides
        return {**seen, "prints": prints, "counters": counters, "left": False,
                "protector": protector, "chosen-color": color, "chosen-type": kind, "chosen-value": value,
                "sector": sector, "token": token,
                "prepared": prepared, "spent": 0, **cast,
                "attacking": None, "attacked": None, "blocking": None, "blocks": [], "blocked": None, **(fighting or {})}

    # --- The whiteboard ---

    def nap(self, drawn=False):
        """Lets card rules edit the whiteboard until they have nothing more to do. `drawn` is for a caller that has changed
        nothing since the last nap that the picture shows, so it needn't be drawn again."""
        for _ in range(NAP_LIMIT):
            if not drawn:
                self._draw_picture()
            drawn, before = False, self._behind_picture()
            # Rules can't change the game, so if they left these facts alone the picture is right, and they have nothing new to see.
            if not self.rules.run(self.board) or self._behind_picture() == before:
                return
        raise RuntimeError("Card rules and the game picture keep changing each other and never settle.")

    def _behind_picture(self):
        """Every fact that rules may edit and _draw_picture reads, by ID and version."""
        return self._lasting() + [(line.id, line.version) for line in self.board.facts("todo")]

    def _lasting(self):
        """Those of them that aren't about a line: effects, and the one kind of note that the picture depends on."""
        return [(fact.id, fact.version) for kind in ("effect", "note") for fact in self.board.facts(kind)
                if kind == "effect" or fact.fields["name"] == "every-creature-type"]

    def carry_out(self, lines, drawn=False):
        """Plans these lines, lets rules edit them, does what is left, then lets rules react. True if anything happened.
        `drawn` is for a caller that has changed nothing the picture shows since it was last right, such as since the last reaction."""
        before = len(self.log)
        while True:
            for line in lines:
                self.board.post("todo", **line)
            yield from self._edit_plan(drawn)
            plan = self.board.facts("todo")
            if not plan:
                return len(self.log) > before
            self.declined.clear()
            self.board.clear("todo")
            now = [line for line in plan if line["action"] not in LAST] or plan[:1]
            if now[0]["action"] == "offer":  # players offered the same thing answer in turn order (rule 101.4)
                order = self.state.turn_order()
                now = sorted((line for line in plan if line["action"] == "offer" and line.get("reason") == now[0].get("reason")
                              and line["player"] in order), key=lambda line: order.index(line["player"]))[:1] or now
            if now[0]["action"] == "choose":  # players who choose for the same instruction do so before any of it happens
                now = [line for line in plan if line["action"] == "choose" and line["ability"] == now[0]["ability"]]
            later = [line.fields for line in plan if line not in now]
            unseen = UNSEEN.issuperset(line["action"] for line in plan)
            lines = []
            order = self.state.turn_order(self.state.active)
            if len({line["action"] for line in now}) == 1 and all(line.get("player") in order for line in now):
                now.sort(key=lambda line: order.index(line["player"]))
            if now[0]["action"] == "choose":
                yield from handlers.choose_together(self, now)
                now = []
            for line in now:
                if line["action"] not in HANDLERS:
                    raise ValueError(f"The engine can't carry out {line['action']!r}.")
                if line.get("object") in self.state.zone("phased-out"):
                    continue  # it is treated as though it doesn't exist (rule 702.26d)
                if line["action"] == "draw":
                    result = handlers.draw(self, line, drawn=unseen)
                else:
                    result = HANDLERS[line["action"]](self, line)
                if inspect.isgenerator(result):
                    result = yield from result
                lines += result or []
            lines += later
            self._react(drawn=unseen)
            drawn = True  # reacting leaves the picture right, and nothing has changed since

    def happened(self, action, **details):
        event = {"action": action, **details}
        self._events.append(event)
        if action in CAUSED and self.resolving.get("source"):
            event = {**event, "cause": self.resolving["source"]}  # for whoever reads the log. Rules see the event without it
        self.log.append({"turn": self.state.turn, "step": self.state.step, **event})

    def _react(self, drawn=False):
        """Shows rules what happened and collects the triggers they post. It leaves the picture right. `drawn` is as for nap."""
        for event in self._events:
            self.board.post("happened", **event)
        self._events = []
        self.nap(drawn)
        for fact in self.board.facts("trigger-pending"):
            trigger = {k: v for k, v in fact.fields.items() if k not in ("which", "single", "again")}
            self.state.pending += [dict(trigger) for _ in range(1 + len(fact.get("again") or []))]  # rule 603.2d
        for kind in ("trigger-pending", "happened"):
            self.board.clear(kind)
        if self.departed:  # otherwise the nap left the picture as it should be
            self.departed = {}
            self._draw_picture()

    def _edit_plan(self, drawn=False):
        """Naps until no replacement effect has a new change to propose (rule 616.1). `drawn` says that the picture was right
        before these lines were planned."""
        while True:
            # A source of damage that has gone is seen as it last was (rule 113.7a).
            self.departed.update({id: self.state.last_known[id] for line in self.board.facts("todo") if line["action"] == "damage"
                                  and (id := line.get("source")) in self.state.last_known and id not in self.state.objects})
            self.nap(drawn and not self.departed and not any(map(_is_pictured, self.board.facts("todo"))))
            drawn = False  # a line may be about to change
            waiting = [(line, found) for line in self.board.facts("todo") if (found := self._proposals(line))]
            if not waiting:
                if (yield from self._ask_as_enters()):
                    continue  # the line has changed, so rules look at it again
                self.board.clear("proposal")
                return
            line, proposals = waiting[0]
            chosen = yield from self._choose_proposal(line, proposals)
            # Each effect gets one chance to change a line (rule 614.5).
            used = [chosen] if chosen else proposals
            if chosen and (yield from self._pays_to_avoid(line, chosen)):
                chosen = None
            considered = line.get("considered", []) + [p["key"] for p in used]
            if chosen and chosen.get("riot") == "unleash":  # rule 702.98a
                chosen = (yield from self.ask(self._affected_player(line), "as-enters", "Unleash it?", [
                    ("With a +1/+1 counter", {**chosen, "counters": {"+1/+1": 1}}), ("Pass, without one", chosen)]))
            elif chosen and chosen.get("riot"):  # rule 702.136a
                chosen = (yield from self.ask(self._affected_player(line), "as-enters", f"How does {self.name(line['object']) if 'object' in line else 'the token'} enter?", [
                    ("With a +1/+1 counter", {**chosen, "counters": {"+1/+1": 1}}), ("With haste", {**chosen, "changes": {"haste": True}})]))
            changes = dict(chosen["changes"]) if chosen else {}
            if chosen and chosen["counters"]:
                counters = line.get("counters") or {}
                changes["counters"] = {**counters, **{k: counters.get(k, 0) + n for k, n in chosen["counters"].items()}}
            self.board.change(line, considered=considered, **changes)
            for proposal in self.board.facts("proposal"):  # rules look at this line again, but not at the others
                if proposal["line"] == line.id:
                    self.board.erase(proposal)

    def _proposals(self, line):
        found = [{"key": f"{p['rule']}:{p.get('source')}", "label": p["rule"], "changes": p.get("changes") or {},
                  "counters": p.get("counters"),
                  "optional": False, "riot": p.get("riot"), "life": p.get("unless-life"), "reveal": p.get("unless-reveal")}
                 for p in self.board.facts("proposal") if p["line"] == line.id]
        obj = self.state.objects.get(line.get("object"))
        if "object" in line and (obj is None or obj.zone == "phased-out"):
            return []  # it has already left, so there is nothing to change
        if line["action"] == "move" and line["to"] in ("hand", "library") and obj.card.commander:
            # Rule 903.9b. The engine proposes this one itself, because it is a rule of the format.
            found.append({"key": "command-zone", "label": "Put it in the command zone",
                          "changes": {"to": "command"}, "counters": None, "optional": True})
        if line["action"] == "move" and obj.exile_instead and line["to"] in ("graveyard", *(("hand", "library") if obj.zone == "stack" else ())):
            found.append({"key": "exile-instead", "label": "Exile it", "changes": {"to": "exile"},
                          "counters": None, "optional": False})
        return [p for p in found if p["key"] not in line.get("considered", [])]

    def _ask_as_enters(self):
        """What a player chooses as a permanent enters: what to enchant, for an Aura that wasn't cast, and any colour the
        card asks for. True if a line changed."""
        for line in self.board.facts("todo"):
            obj = self.state.objects.get(line.get("object"))
            if line["action"] != "move" or line["to"] != "battlefield" or obj is None or line.get("face-down"):
                continue  # what is face down has no abilities to ask for (rule 708.3)
            player = obj.card.owner if line.get("controller") is None else line["controller"]
            card = card_key(obj.card.data["faces"][self.side(obj, line)]["name"])
            if "copy" not in line and (copies := next(iter(self.rules.stated("enters-as-copy", card)), None)):
                found, = announce.candidates(self, [{"ability": copies["picks"], "source": obj.id, "controller": player}])
                options = [(announce.describe(self, c), {"copy": c["object"]}) for c in found[1]]
                pick = {"copy": "none"}
                if options:
                    pick = yield from self.ask(player, "copy", "Enter as a copy of what?", [*options, ("Copy nothing", pick)])
                self.board.change(line, copy=pick["copy"])
                if (original := self.state.objects.get(pick["copy"])) and "enters-with" in copies:
                    has, more, stated = copy_data(original, copies)["faces"][0]["types"], Counter(line.get("counters", {})), copies["enters-with"]
                    for kind, name, many in zip(stated[::3], stated[1::3], stated[2::3]):
                        if kind in ("any", *has):
                            more[name] += obj.choices.get("x", 0) if many == "X" else many
                    self.board.change(line, counters=dict(more))
                return True
            face = self.arriving(obj, line)["faces"][0]
            if "Aura" in face["subtypes"] and not attachments.host_in(line):
                hosts = attachments.hosts_as_enters(self, obj, face_key(face), player)
                if hosts:
                    host = hosts[0] if len(hosts) == 1 else (yield from self.ask(
                        player, "enchant", f"What does {face['name']} enchant?",
                        [(announce.describe(self, h), h) for h in hosts]))
                    self.board.change(line, **attachments.as_line(host))
                elif obj.zone == "stack":
                    self.board.change(line, to="graveyard")
                else:
                    self.board.erase(line)  # it stays where it is (rule 303.4g)
                return True
            if self.rules.stated("read-ahead", face_key(face)) and "lore" not in line.get("counters", {}):
                start = yield from self.ask_chapter(player, face_key(face))
                self.board.change(line, counters={**line.get("counters", {}), "lore": start})
                return True
            for choice in self.rules.stated("enters-choosing", face_key(face)):
                if choice["what"] == "color" and "color" not in line:
                    self.board.change(line, color=(yield from self.ask_color(player, choice.get("without"))))
                    return True
                if choice["what"] == "value" and "chosen-value" not in line:
                    options = [(str(value), {"value": value}) for value in choice["options"]]
                    self.board.change(line, **{"chosen-value": (yield from self.ask(player, "value", f"Choose for {face['name']}.", options))["value"]})
                    return True
                if choice["what"] == "type" and "chosen-type" not in line:
                    self.board.change(line, **{"chosen-type": (yield from self.ask_creature_type(player))})
                    return True
        return False

    def side(self, obj, line):
        """Which side is up once this line has moved it. At night a card with daybound enters with its other side up
        (rule 702.145b)."""
        data = obj.card.data
        if line.get("face-down"):
            return 0
        side = min(line.get("face") or 0, len(data["faces"]) - 1)
        if side == 0 and line["to"] == "battlefield" and self.state.time == "night" and data["layout"] == "transform" \
                and line.get("copy") not in self.state.objects and "Daybound" in face_keywords(data, 0):
            return 1
        return side

    def _value_on_battlefield(self, obj, line, face):
        """Its mana value once it is there, where X is 0."""
        if obj.card.data["layout"] == "transform" and not line.get("face-down") and line.get("copy") not in self.state.objects:
            face = obj.card.data["faces"][0]  # rule 202.3b
        return (face.get("manaCost") or {}).get("manaValue", 0)

    def arriving(self, obj, line):
        """The card data that this will have on the battlefield once this line moves it there."""
        if line.get("face-down"):
            return BLANK
        side = self.side(obj, line)
        original = self.state.objects.get(line.get("copy"))
        if original is None:
            if obj.bestowed:
                return {**obj.card.data, "faces": [obj.printed]}
            return obj.card.data if side == 0 else {**obj.card.data, "faces": obj.card.data["faces"][side:]}
        return copy_data(original, self._as_copy(obj, line), own=obj.card.data["faces"][side])

    def _as_copy(self, obj, line):
        """What its "enter as a copy" says."""
        changes, = self.rules.stated("enters-as-copy", card_key(obj.card.data["faces"][self.side(obj, line)]["name"]))
        return changes

    def copies_for(self, obj, line):
        """How long this will be a copy of what this line has it enter as, or None for good."""
        return self._as_copy(obj, line).get("duration")

    def _choose_proposal(self, line, proposals):
        may_decline = all(p["optional"] for p in proposals)
        if len(proposals) == 1 and not may_decline:
            return proposals[0]
        options = [(p["label"], p) for p in proposals] + [("Leave it", None)] * may_decline
        return (yield from self.ask(self._affected_player(line), "replacement",
                                    f"Which change applies to {line['action']}?", options))

    def _pays_to_avoid(self, line, proposal):
        """For "you may pay 2 life" or "you may reveal a card", as a land enters. If they do, nothing is changed."""
        player = self._affected_player(line)
        options = []
        if (life := proposal.get("life")) and self.can_pay_life(player, life):
            options.append((f"Pay {life} life", {"life": life}))
        if types := proposal.get("reveal"):
            options += [(f"Reveal {self.name(id)}", {"reveal": id}) for id in self.state.zone("hand", player)
                        if set(types) & set(self.state.objects[id].printed["subtypes"])]
        if not options:
            return False
        name = self.name(line["object"])
        paid = yield from self.ask(player, "as-enters", f"How does {name} enter?", [*options, ("Enter tapped", {})])
        if "life" in paid:  # part of the same plan, because a plan is already under way
            self.board.post("todo", action="lose-life", player=player, amount=life)
        elif paid:
            self.happened("reveal", player=player, object=paid["reveal"], card=self.state.objects[paid["reveal"]].key)
        return bool(paid)

    def can_pay_life(self, player, amount):
        """Life that can't change can't be paid (rule 119.8). Rules say so with a life-cant-change note."""
        return amount == 0 or self.state.players[player].life >= amount and not any(
            note["name"] == "life-cant-change" and note["data"] == [player] for note in self.board.facts("note"))

    def _affected_player(self, line):
        obj = self.state.objects.get(line.get("object"))
        if obj is None:
            return line["player"]
        return self.look(obj)["controller"] if obj.zone == "battlefield" else obj.card.owner

    def _turn_picture(self):
        state = self.state
        return {"number": state.turn, "active": state.active, "step": state.step, "priority": state.priority, "time": state.time,
                "nth": state.begun[state.step]}

    def _draw_turn(self):
        """Does what _draw_picture would if the picture was right until the step or who has priority changed."""
        self.board.change(self._picture["turn", 0], **self._turn_picture())

    def _draw_picture(self):
        """Brings the whiteboard's picture of the game up to date, touching only what changed."""
        state, board = self.state, self.board
        battlefield = set(state.zone("battlefield"))
        for effect in board.facts("effect"):
            if effect["duration"] == "source" and effect["source"] not in battlefield:
                board.erase(effect)
        before, self._characteristics = self._characteristics, characteristics(state, board.facts("effect"))
        if self._characteristics is not before:
            self._worlds = [id for id, seen in self._characteristics.items() if "World" in seen["supertypes"]]
        worlds = self._worlds
        if worlds or state.worlds:
            now = state.next_timestamp()  # the same for all that became one together
            state.worlds = {id: state.worlds.get(id, now) for id in [*worlds, *(id for id in state.zone("phased-out") if id in state.worlds)]}
        self.fighters = combat.fighters(self) if state.attacks else {}
        turn = {("turn", 0): self._turn_picture()}
        permanents = self._permanents_part(before)
        if self.departed:
            permanents = {**permanents, **{("permanent", id): seen for id, seen in self.departed.items()}}
        players, every, wanted = self._players_part(), self._every_kind(), {}
        for id in [*state.zone("stack"), *self.recalled]:
            obj = state.objects.get(id) or state.gone[id]
            targets = obj.choices.get("targets", [])
            wanted["stack-item", id] = {
                "id": id, "card": obj.card and obj.key, "controller": obj.controller, "targets": len(targets),
                "spent": obj.choices.get("spent", 0),
                **{size: obj.printed[size]["value"] for size in ("power", "toughness") if obj.card and obj.printed.get(size)},
                "target-objects": [t["object"] for t in targets if "object" in t],
                "target-players": [t["player"] for t in targets if "player" in t]}
            wanted["stack-item", id].update(
                {"types": obj.printed["types"], "colors": obj.printed["colors"], "keywords": obj.keywords,
                 "subtypes": self.kinds_of(obj, obj.printed, every=every), "supertypes": obj.printed["supertypes"],
                 "face-down": obj.down is not None, "costs-x": "X" in (obj.printed["manaCost"] or {"symbols": ()})["symbols"], "mana-value": obj.mana_value} if obj.card else {"ability": obj.ability["ability"]})
        for id in state.zone("phased-out"):
            wanted["phased-out", id] = {"id": id}
        stack, wanted = wanted, {}
        for line in board.facts("todo"):
            obj = state.objects.get(line.get("object"))
            if line["action"] == "move" and line["to"] == "graveyard" and obj and obj.card:
                wanted["burying", line.id] = {"line": line.id, "object": obj.id, "owner": obj.card.owner, "token": obj.card.token}
            if line["action"] == "move" and line["to"] == "battlefield" and obj:
                controller = line.get("controller")
                wanted["entering", line.id] = {
                    "line": line.id, "object": obj.id, "round": len(line.get("considered") or []),
                    "card": face_key(face := self.arriving(obj, line)["faces"][0]), "types": face["types"], "token": obj.card.token,
                    "controller": (player := obj.card.owner if controller is None else controller), "subtypes": self.kinds_of(obj, face, player), "mana-value": self._value_on_battlefield(obj, line, face),
                    **(obj.how_cast() if obj.zone == "stack" else {})}
            elif line["action"] == "create-token":
                original = state.objects.get(line.get("copy")) or state.gone.get(line.get("copy"))
                copy = copy_data(original, line) if original else {**line.fields, "faces": [{"subtypes": [], "types": [], **line.fields, "name": line.get("name") or "Token"}]}
                face, keywords = copy["faces"][0], [word.lower() for word in copy.get("keywords") or []]
                wanted["entering", line.id] = {
                    "line": line.id, "round": len(line.get("considered") or []), "card": face_key(face), "types": face["types"], "token": True,
                    "subtypes": subtypes_of(face, keywords),
                    "controller": line["player"], "mana-value": (face.get("manaCost") or {}).get("manaValue", 0)}
        # A part or picture that was kept is the same dictionary as last time, which is much quicker to see than that two are equal.
        parts = [turn, permanents, players, stack, self._piles_part(every), wanted]
        changed = [(was, part) for was, part in zip(self._shown or [{}] * len(parts), parts) if part is not was]
        self._shown = parts
        for shown, wanted in changed:
            for key in [key for key, fields in shown.items() if wanted.get(key) is not fields]:
                fact, fields = self._picture[key], wanted.get(key)
                if fields == fact.fields:
                    continue
                if fields is None and key[0] == "zone-card":
                    self._card_pictures.pop(key[1], None)
                if fields is None or fact.fields.keys() - fields.keys():  # it has gone, or turned face down
                    board.erase(self._picture.pop(key))
                else:
                    board.change(fact, **fields)
        for _, wanted in changed:  # after all that went, as the whiteboard keeps its facts in order
            for key, fields in wanted.items():
                if key not in self._picture:
                    self._picture[key] = board.post(key[0], **fields)

    def _permanents_part(self, before):
        """The pictures of all permanents. `before` is the characteristics that the last ones were drawn from. If they are the same
        dictionary, all that layers._shown lists is the same too, and with it each permanent's key, mana cost and controller.
        Counters are compared all the same, as most kinds don't matter to characteristics."""
        objects = self.state.objects
        permanents = [*map(objects.__getitem__, self._characteristics)]
        besides = [*map(BESIDES, permanents)], [(obj.id, dict(obj.counters)) for obj in permanents if obj.counters], self.fighters
        if self._characteristics is before and self._table[0] == besides:
            return self._table[1]
        # What a spell was cast with can be changed in place, so that is copied.
        part, last = {}, ([(*rest, dict(cast)) for *rest, cast in besides[0]], *besides[1:])
        drawn, self._drawn, costs = self._drawn, {}, []
        for obj, (id, seen) in zip(permanents, self._characteristics.items()):
            was, kept, more = before.get(id), drawn.get(id), self._besides(obj, seen)
            if kept is None or kept[0] != more or was is not seen and was != seen:
                if was and was["controller"] != seen["controller"]:
                    obj.ready = False  # its new controller hasn't had it since their turn began (rule 302.6)
                kept = more, self._permanent_picture(seen, more)
            self._drawn[id] = kept
            part["permanent", id] = kept[1]
            if cost := obj.printed.get("manaCost"):
                costs.append((seen["controller"], cost["symbols"]))
        if costs != self._devoted[0]:
            self._devoted = costs, defaultdict(Counter)
            for player, symbols in costs:
                count = self._devoted[1][player]
                for color, many in _devotion(tuple(symbols)):
                    count[color] += many
        self._table = last, part
        return part

    def _players_part(self):
        """The pictures of the players, for as long as all they show is the same. Devotion is a new dictionary if it has changed."""
        state, devotion = self.state, self._devoted[1]
        basis = ([(SEATED(p), len(state.zone("hand", p.id)), len(state.library(p.id))) for p in state.players],
                 state.initiative, state.monarch)
        if self._seats[0] == basis and self._seats[2] is devotion:
            return self._seats[1]
        part = {("player", p.id): {"id": p.id, "life": p.life, "poison": p.poison, "experience": p.experience, "rad": p.rad,
                                   "speed": p.speed, "completed": list(p.completed), "initiative": state.initiative == p.id, "monarch": state.monarch == p.id,
                                   "hand": len(state.zone("hand", p.id)),
                                   "library": len(state.library(p.id)), "identity": p.identity,
                                   "spells": p.spells, "devotion": devotion[p.id]}
                for p in state.players if not p.lost}
        seats = [((*rest, list(completed)), hand, library) for (*rest, completed), hand, library in basis[0]]  # as it can grow in place
        self._seats = (seats, *basis[1:]), part, devotion
        return part

    def _piles_part(self, every):
        """The pictures of the cards in exile and graveyards, for as long as all they show is the same. Counters and other things that
        are rare there, and can be changed in place, have every card looked at again."""
        state = self.state
        cards = [state.objects[id] for pile in (state.zone("exile"), *(state.zone("graveyard", p.id) for p in state.players)) for id in pile]
        basis, plain = ([*map(IN_PILE, cards)], state.turn, every), not any(map(COUNTERS, cards))
        if plain and self._piles[0] == basis:
            return self._piles[1]
        part = {("zone-card", obj.id): self._zone_card_picture(obj, every) for obj in cards}
        if plain and not any(obj.choices or obj.copies or obj.words for obj in cards):
            # Empty ones of its own, as those of the cards may be filled later.
            basis = [(*rest, {}, [], []) for *rest, _, _, _ in basis[0]], state.turn, every
        else:
            basis = None
        self._piles = basis, part
        return part

    # --- Turns ---

    def _play(self):
        self.state.active = self.state.regular = self.state.first = self.random.randrange(len(self.state.players))
        yield from self._opening_hands()
        while not self.over:
            yield from self._take_turn()
            if not self.over:
                self._pass_the_turn()

    def _pass_the_turn(self):
        """Extra turns come first, the latest one created before the others (rule 500.7)."""
        state = self.state
        state.cast_last_turn = state.players[state.active].spells
        while True:
            if state.extra_turns:
                player = state.extra_turns.pop()
                if state.players[player].lost:
                    continue
            else:
                player = state.turn_order((state.regular + 1) % len(state.players))[0]
                state.cycle += (player - state.first) % len(state.players) <= (state.regular - state.first) % len(state.players)
                state.regular = player
            if not self._skips(player, "turn"):
                state.active = player
                return

    def _skips(self, player, part):
        """True if this player's next turn, phase or step of this kind is to be skipped. Uses up one skip."""
        skipped = self.state.skips[player, part] > 0
        self.state.skips[player, part] -= skipped
        return skipped

    def _active_lost(self):
        return self.state.players[self.state.active].lost

    def _opening_hands(self):
        """London mulligan (rule 103.5): everyone still deciding declares, then those who mulligan draw seven and put cards
        on the bottom, then they decide again. The first is free in a multiplayer game."""
        for p in self.state.turn_order():
            self.random.shuffle(self.state.library(p))
            self._deal(p)
        deciding, taken, to_bottom = self.state.turn_order(), 0, 0
        while deciding:
            again = []
            for p in deciding:
                options = [("Mulligan", {"keep": False, "taken": taken})] * (to_bottom < HAND_SIZE) + [("Keep", {"keep": True, "taken": taken})]
                if not (yield from self.ask(p, "mulligan", f"Mulligans taken: {taken}. Keep this hand?", options))["keep"]:
                    again.append(p)
            for p in again:
                for id in list(self.state.zone("hand", p)):
                    self.state.move(self.state.objects[id], "library")
                self.random.shuffle(self.state.library(p))
                self._deal(p)
            deciding, taken = again, taken + 1
            to_bottom = max(taken - (len(self.state.players) > 1), 0)
            for p in again:
                for _ in range(min(to_bottom, len(self.state.zone("hand", p)))):
                    card = yield from self._ask_card_in_hand(p, "bottom", "Put a card on the bottom of your library.")
                    self.state.move(card, "library", below=BOTTOM)

    def _deal(self, player):
        for _ in range(min(HAND_SIZE, len(self.state.library(player)))):
            self.state.move(self.state.objects[self.state.library(player)[-1]], "hand")

    def _ask_card_in_hand(self, player, kind, prompt):
        options = [(self.name(id), {"object": id}) for id in self.state.zone("hand", player)]
        return self.state.objects[(yield from self.ask(player, kind, prompt, options))["object"]]

    def _take_turn(self):
        state = self.state
        state.turn += 1
        state.players[state.active].turns += 1
        for p in state.players:
            p.lands_played = p.draws = p.spells = 0
        state.resolved.clear()
        state.begun.clear()
        state.last_known.clear()
        self.expire("next-turn", state.active)
        self.start_lasting(state.active)
        for obj in state.permanents():
            obj.ready = obj.ready or self.look(obj)["controller"] == state.active
        state.steps, state.ending = list(STEPS), False
        yield from self._play_steps()

    def _play_steps(self):
        """Plays state.steps, which effects may change along the way."""
        state, phase, fighting = self.state, None, False
        drawn = False  # whether nothing the picture shows, besides the turn, has changed since it was last right
        while state.steps and not self.over:
            step = state.steps.pop(0)
            if PHASES[step] != phase or step in FIRST_STEPS:
                phase, fighting = PHASES[step], False
                drawn = drawn and not state.attacks
                state.attacks, state.struck_first, state.out_of_combat = {}, set(), set()  # creatures leave combat (rule 511.3)
                if self._skips(state.active, phase):
                    while state.steps and PHASES[state.steps[0]] == phase and state.steps[0] not in FIRST_STEPS:
                        state.steps.pop(0)
                    continue
            if self._skips(state.active, step):
                continue
            if step == "begin-combat" and state.begun[step] >= loops.MOST_COMBATS:  # a house rule
                yield from self.carry_out([{"action": "draw-game", "reason": f"more than {loops.MOST_COMBATS} combats in one turn"}])
                continue
            if step in ("declare-blockers", "first-strike-damage", "combat-damage") and not fighting:
                continue  # nothing attacked (rule 508.8)
            if step == "first-strike-damage" and not combat.any_strike_first(self):
                continue
            if step == "draw" and state.turn == 1 and len(state.players) == 2:
                continue  # rule 103.8a
            if step == "draw" and "skip-draw" in self._allowances(state.active):
                continue
            state.step, tag = str(step), getattr(step, "tag", None)
            state.ending = state.ending and step != "cleanup"
            state.begun[step] += 1
            self.happened("begin-step", step=step, player=state.active, nth=state.begun[step], **({"tag": tag} if tag else {}))
            if drawn:
                self._draw_turn()
            self._react(drawn)
            if step == "untap":
                if state.zone("phased-out"):
                    yield from self.carry_out([{"action": "phase-in", "player": state.active}])
                if state.time == "day" and state.cast_last_turn == 0:  # rule 732.2a
                    yield from self.carry_out([{"action": "become-night"}])
                elif state.time == "night" and (state.cast_last_turn or 0) >= 2:
                    yield from self.carry_out([{"action": "become-day"}])
                yield from self.carry_out([{"action": "untap", "object": o.id} for o in state.permanents()
                                           if o.tapped and self.look(o)["controller"] == state.active], drawn=True)
            elif step == "draw" and not self._active_lost():
                yield from self.carry_out([{"action": "draw", "player": state.active, "count": 1}], drawn=True)
            elif step == "main-1":  # rules 505.4 and 715.3c
                yield from self.carry_out([{"action": "add-counters", "object": o.id, "counters": {"lore": 1}}
                                           for o in state.permanents() if chapters(self, o)
                                           and self.look(o)["controller"] == state.active], drawn=True)
            elif step == "declare-attackers":
                fighting = yield from combat.declare_attackers(self)
            elif step == "declare-blockers":
                yield from combat.declare_blockers(self)
            elif step in ("first-strike-damage", "combat-damage"):
                yield from combat.deal_damage(self, first=step == "first-strike-damage")
            elif step == "cleanup":
                yield from self._clean_up()
            if step not in NO_PRIORITY:
                yield from self.priority()
            # Untapping ends with a reaction, and priority with somebody being offered actions and passing. Both leave the picture right.
            drawn = not state.ending
            self._empty_pools()

    def _clean_up(self):
        drawn = True  # the step began with a reaction, and discarding ends with one
        while not self.over:
            if not self._active_lost():
                yield from self._discard_to_hand_size()
            yield from self.carry_out([{"action": "end-turn"}], drawn)
            if not (yield from self.settle()):
                return
            yield from self.priority()  # something happened, so players may act and cleanup repeats (rule 514.3a)
            self._empty_pools()
            drawn = False

    def _discard_to_hand_size(self):
        """All the cards are chosen first and discarded together (rule 514.1)."""
        player = self.state.active
        hand = list(self.state.zone("hand", player))
        if len(hand) <= HAND_SIZE or "hand-size" in self._allowances(player):
            return
        chosen = []
        while len(hand) > HAND_SIZE:
            pick = yield from self.ask(player, "discard", "Discard to seven cards.",
                                       [(self.name(id), {"object": id}) for id in hand])
            hand.remove(pick["object"])
            chosen.append(pick["object"])
        yield from self.carry_out([{"action": "move", "object": id, "to": "graveyard"} for id in chosen])

    def expire(self, duration, player=None):
        """Ends what lasted only this long: "turn", "next-turn" for one player, or "choice"."""
        # Only facts last for a choice, never a copy or a changed word. That is asked at each priority, so it skips every object.
        for obj in self.state.objects.values() if duration != "choice" else ():
            if not (obj.copies or obj.words):
                continue
            obj.copies = [copy for copy in obj.copies if copy.get("duration") != duration or player not in (None, copy["player"])]
            obj.words = [change for change in obj.words if change["duration"] != duration or player not in (None, change["player"])]
        for kind in ("effect", "note", "permit", "prevention"):
            for fact in self.board.facts(kind):
                if fact.get("duration") == duration and (player is None or fact.get("player") == player):
                    self.board.erase(fact)

    def start_lasting(self, player):
        """What lasts until the end of this player's next turn now ends with the turn."""
        for fact in self.board.facts("permit"):
            if fact.get("duration") == "end-next-turn" and fact["player"] == player:
                self.board.change(fact, duration="turn")

    def _empty_pools(self):
        """Unspent mana is lost as each step ends (rule 106.4), except what lasts until end of combat, as from firebending, or until
        end of turn."""
        in_combat = PHASES.get(self.state.step) == "combat" and self.state.step != "end-combat" and not self.state.ending
        for p in self.state.players:
            if not in_combat:
                p.kept.clear()
            if self.state.step == "cleanup":
                p.kept_all_turn.clear()
            stays = p.kept + p.kept_all_turn
            p.mana_lost += len(p.pool) - stays.total()
            p.pool, p.riders = list(stays.elements()), []

    # --- Priority and the stack ---

    def priority(self):
        """Players act or pass in turn until all pass with the stack empty (rule 117)."""
        state, player, passes = self.state, self.state.active, 0
        while True:
            if (yield from self.settle(passed=passes > 0)):
                self.declined.clear()
            order = state.turn_order(player)
            if self.over or state.ending:
                break  # an effect has ended the turn, so nobody gets priority (rule 725.1)
            player = order[0]  # the next player, if this one has just lost
            state.priority = player
            options = [("Pass", {"action": "pass"})] + [(self.label(a), a) for a in self.available_actions(player)]
            action = yield from self.ask(player, "priority", f"Turn cycle {state.cycle}, {state.step}.", options)
            if action["action"] != "pass":
                self.declined.clear()
                yield from self._take_action(action)
                passes = 0
                continue
            self.declined[player] = self.offered
            passes += 1
            if passes < len(order):
                player = order[1]
            elif state.zone("stack"):
                self.declined.clear()
                if self.loop.is_draw(self):
                    yield from self.carry_out([{"action": "draw-game", "reason": "a loop that nobody can stop"}])
                else:
                    yield from self.resolve_top(drawn=True)  # somebody was just offered actions, and passed
                player, passes = state.active, 0
            else:
                break
        state.priority = None

    def settle(self, passed=False):
        """State-based actions, then waiting triggers, until neither has more to do. True if anything changed. `passed` says that
        since the last time, a player was only offered actions and passed."""
        # Offering actions changes nothing but the whiteboard, where it can set off an effect. If not, there is still nothing to do.
        if passed and self.settled and attachments.nothing_new(self):
            return False
        changed = self.settled = False
        while not self.over:
            if (turning := list(day_and_night(self))) and (yield from self.carry_out(turning)):
                changed = True
                continue
            lines = []
            for check in CHECKS:  # two reasons for the same thing make it happen once (rule 704.7)
                lines += [line for line in check(self) if line not in lines]
            forget(self)
            # Rules may erase every line, as indestructible does. Then nothing happened and we stop.
            if lines and (yield from self.carry_out(lines)):
                changed = True
            elif self.state.pending:
                yield from self._stack_triggers()
                changed = True
            else:
                self.settled = not lines
                break
        return changed

    def _stack_triggers(self):
        """The active player's triggers go on first, so they resolve last (rule 603.3b)."""
        pending, self.state.pending = self.state.pending, []
        for player in self.state.turn_order():
            mine = [t for t in pending if t["controller"] == player]
            while mine:
                chosen = mine[0]
                if any(t != chosen for t in mine):
                    chosen = yield from self.ask(player, "order-triggers", "Which goes on the stack next?",
                                                 [(t["ability"], t) for t in mine])
                mine.remove(chosen)
                choices = yield from announce.announce_trigger(self, player, chosen)
                if choices is None:
                    continue
                obj = self.state.add_ability(player, chosen)
                obj.choices = choices
                self.happened("trigger", ability=chosen["ability"], player=player)
                self.report_targets(obj)
        self._react()

    def report_targets(self, obj, targets=None):
        """Lets rules notice that something became a target, as ward does."""
        for target in obj.choices.get("targets", []) if targets is None else targets:
            self.happened("become-target", source=obj.id, by=obj.controller,
                          **{k: target[k] for k in ("object", "player") if k in target})

    def resolve_top(self, drawn=False):
        """`drawn` is as for carry_out."""
        state = self.state
        obj = state.objects[state.zone("stack")[-1]]
        targets = obj.choices.get("targets", [])
        if targets:
            source = obj.ability and obj.ability.get("source")
            if source not in state.objects and source in state.last_known:  # what it can target may depend on it (rule 608.2h)
                self.departed = {source: state.last_known[source]}
            legal = announce.legal_targets(self, obj)
            if not legal and obj.bestowed:  # it goes on as a creature spell (rules 608.3b and 702.103e)
                obj.bestowed, targets = False, []
        if targets:
            if not legal:  # rule 608.2b
                self.happened("fizzle", object=obj.id, card=obj.card and obj.key)
                yield from self._leave_stack(obj)
                return
            targets = legal
        if obj.card and not {"Instant", "Sorcery"} & set(obj.printed["types"]):
            aura = "Aura" in obj.printed["subtypes"] and targets
            yield from self.carry_out([{"action": "move", "object": obj.id, "to": "battlefield",
                                        "controller": obj.controller, "face": obj.face, **({"face-down": obj.down} if obj.down else {}),
                                        **(attachments.as_line(targets[0]) if aura else {})}])
            if (new := state.objects.get(state.became.get(obj.id))) and new.zone == "battlefield":
                new.granted = [*new.granted, *obj.granted]
            return
        about = {**announce.about_stack_object(obj), "object": obj.id,
                 **{k: obj.choices.get(k) for k in ("modes", "x", "paid", "paid-with", "from", "promised")},
                 "since": len(self.log),
                 "targets": targets}
        key = about.get("source"), about["ability"]
        state.resolved[key] += 1
        yield from self.follow_rules({**about, "nth": state.resolved[key]}, drawn)
        if obj.id in state.objects:
            yield from self._leave_stack(obj, done=True)

    def _leave_stack(self, obj, done=False):
        """Once `done`, an Adventure is exiled (rule 716.3d) and an Omen is shuffled into its owner's library."""
        kinds = obj.printed["subtypes"] if obj.card and done and not obj.card.token else []
        if "Adventure" in kinds:
            yield from self.carry_out([{"action": "move", "object": obj.id, "to": "exile"}])
            if (new := self.state.objects.get(self.state.became.get(obj.id))) and new.zone == "exile":
                new.adventured = True
        elif "Omen" in kinds:
            yield from self.carry_out([{"action": "move", "object": obj.id, "to": "library"}])
            yield from self.carry_out([{"action": "shuffle", "player": obj.card.owner}])
        elif done and obj.card and "rebound" in obj.keywords and obj.choices.get("from") == "hand":
            yield from self.carry_out([{"action": "move", "object": obj.id, "to": "exile"}])
            if (new := self.state.objects.get(self.state.became.get(obj.id))) and new.zone == "exile":
                self.happened("rebound", object=new.id, card=new.key, player=obj.controller)
                self._react()
        elif obj.card:
            yield from self.carry_out([{"action": "move", "object": obj.id, "to": "graveyard"}])
        else:
            self.state.remove(obj)
            self._react()

    def follow_rules(self, about, drawn=False):
        """Carries out what card rules say this spell or ability does. `drawn` is as for carry_out."""
        known = self.state.last_known
        moved = {event.get("was") for event in self.log[about.get("since", len(self.log)):] if event.get("from") == "battlefield"}
        targets = [target.get("object") for target in about.get("targets") or [] if target.get("object") in moved]  # that this has just removed
        self.departed = {id: known[id] for id in (about.get("about"), about.get("source"), *(about.get("paid-with") or []), *targets) if id in known}
        self.recalled = [id for id in {about.get("about"), *(target.get("object") for target in about.get("targets") or [])} if id in self.state.gone and self.state.gone[id].zone == "stack"]
        if not drawn or self.departed or self.recalled:
            self._draw_picture()
        drawn, before = not self.departed and not self.recalled, self._lasting()
        self.departed, self.recalled = {}, []
        fields = {k: v for k, v in about.items() if k not in ("targets", "chosen", "since") and v is not None}
        posted = [self.board.post("resolving", **fields, timestamp=self.state.next_timestamp())]
        for kind, picks in (("target", about.get("targets")), ("chosen", about.get("chosen"))):
            posted += [self.board.post(kind, **{k: v for k, v in pick.items() if v is not None}) for pick in picks or []]
        since = about.get("since", len(self.log))
        posted += [self.board.post("did", id=n, **{k: event[k] for k in DID_FIELDS if event.get(k) is not None})
                   for n, event in enumerate(self.log[since:])]
        # One run, not a whole nap: a rule must not match again because its own effect changed the picture.
        self.rules.run(self.board)
        for fact in posted:
            self.board.erase(fact)
        outer, self.resolving = self.resolving, about
        yield from self.carry_out([], drawn=drawn and self._lasting() == before)
        self.resolving = outer

    # --- What a player may do ---

    def available_actions(self, player):
        """Lists the plays the rules of Magic allow, lets card rules edit the list, then drops what can't be done."""
        self.state.priority = player
        return sorted(self.find_actions(player), key=lambda a: a["action"] != "mana")

    def find_actions(self, player, free=None, face=None, land=False, paying=False):
        """What a player may do now. `free` lists cards to offer instead of the usual ones, as spells that cost no
        mana and ignore timing, `face` picks a side of them, and with `land` they may be played as lands too. `paying` if they do cost it. Afterwards self.sources holds the mana abilities they could use."""
        state, board = self.state, self.board
        self.offered = basis = None
        if free is None:
            self._draw_picture()
            basis = self._offers_depend_on(player)
            if (last := self.declined.get(player)) and last[0] == basis:
                self.offered = last
                _, found, self.sources, self.plans, self.flash_types, self.own_main = last
                return list(found)
        choosing = board.post("choosing", player=player)
        self.nap(drawn=free is None)
        self.flash_types = {kind for fact in board.facts("allowance") if fact["player"] == player and fact["what"] == "flash-types"
                            for kind in fact["types"]}
        limits = self._read_allowances(player)
        controlled = [obj for obj in state.permanents() if self.look(obj)["controller"] == player]
        for obj in controlled:
            seen = self.look(obj)
            if "Land" in seen["types"] and (basics := [t for t in seen["subtypes"] if t in BASIC_LAND_MANA]):
                self._offer_mana(obj, player, basics)
        self.own_main = own_main = player == state.active and state.step in ("main-1", "main-2") and not state.zone("stack")
        timely = own_main or "flash" in limits
        has_land_play = state.players[player].lands_played < 1 + limits.get("lands", 0)
        if free is None:
            may_play_land = own_main and has_land_play
            for zone in ("hand", "command"):
                for id in state.zone(zone, player):
                    if state.objects[id].room:
                        continue  # a dungeon can't be cast (rule 309.2c)
                    self._offer_card(state.objects[id], player, timely, may_play_land)
                    if zone == "hand" and "free-spells" in limits:
                        self._offer_card(state.objects[id], player, timely, free=True)
            for id in state.zone("hand", player):
                self._offer_hand_abilities(state.objects[id], player)
            for obj in controlled:
                self._offer_loyalty_abilities(obj, player)
                self._offer_doors(obj, player)
                self._offer_turning_up(obj, player)
                if obj.prepared in state.objects:
                    self._offer_card(state.objects[obj.prepared], player, timely, face=1)
            for id in state.zone("exile"):
                obj = state.objects[id]
                if obj.adventured and obj.card.owner == player:
                    self._offer_card(obj, player, timely, may_play_land, permit={"play": True})
                if obj.foretold is not None and obj.foretold < state.turn and obj.card.owner == player:
                    self._offer_card(obj, player, timely, foretold=True)
            for permit in board.facts("permit"):
                obj = state.objects.get(permit["object"])
                if obj is None:
                    board.erase(permit)
                elif permit["player"] == player and permit.get("paid"):
                    self._offer_from_graveyard(obj, player, timely, permit)
                elif permit["player"] == player:
                    self._offer_card(obj, player, timely, may_play_land and bool(permit.get("play")), permit=permit)
            for id in state.zone("graveyard", player):
                self._offer_from_graveyard(state.objects[id], player, timely)
        else:
            for obj in free:
                self._offer_card(obj, player, True, land and player == state.active and has_land_play, free=not paying, face=face)  # rule 305.3
        self.nap(drawn=True)  # offering only posts actions
        board.erase(choosing)
        found = [dict(a.fields) for a in board.facts("action")
                 if self._can_tap(a) and self._has_counters(a) and (own_main or a.get("speed") != "sorcery")]
        changes = [change for change in board.facts("cost-change") if change["player"] == player]
        extra = defaultdict(list)
        for bonus in board.facts("mana-bonus"):
            extra[bonus["object"]].append(bonus)
        for a in found:
            if a["action"] == "mana" and a.get("tap") and a["object"] in extra:
                _add_bonuses(a, extra[a["object"]])
        for kind in ("action", "cost-change", "mana-bonus"):
            board.clear(kind)
        self.expire("choice")

        found.sort(key=lambda a: "ability" in a or "exert" in a or "face-down" in a)  # plain mana first, before any with a side effect such as damage
        self.sources, self.plans = {}, {"kept": self.plans.get("kept", {})}
        for a in found:
            if a["action"] == "mana" and "pay-with" not in a:  # those are used only if the player chooses to
                self.sources.setdefault(a["object"], []).append(a)
            elif a["action"] in ("cast", "activate") and (discount := sum(
                    c["amount"] for c in changes if c.get("object") in (None, a["object"]) and c.get("card") in (None, a["card"])
                    and c.get("bestow") in (None, a.get("paid") == "bestow")
                    and c.get("ability") == (a["ability"] if a["action"] == "activate" else None))):
                a["cost"] = _change_cost(a.get("cost", []), discount)
        # Mana that can only be spent on some things is made while paying for one of them, not before.
        found = [a for a in found if "only" not in a and "only-ability" not in a]
        for a in found:
            for shown in ("types", "subtypes", "supertypes", "colors", "mana-value"):
                a.pop(shown, None)
        if free is not None:
            found = [a for a in found if a["action"] in ("cast", "play-land")]
        found = announce.possible(self, found)
        # If asking left something on the whiteboard, asking again might find more.
        if free is None and self._offers_depend_on(player) == basis:
            self.offered = basis, list(found), self.sources, self.plans, self.flash_types, self.own_main
        return found

    def _offers_depend_on(self, player):
        """All that can change what this player may do while everybody only passes, from one step to the next. Anything else changes
        by an action, by something resolving or by a line carried out, and each of those empties self.declined. The picture has to
        be right. The step matters only to the engine's own timing rules, and to those card rules that name it."""
        state, whose, stack = self.state, self.state.players[player], self.state.zone("stack")
        active, step = player == state.active, state.step
        named = self.rules.steps_named()
        return (state.turn, state.active, state.time, active and step in ("main-1", "main-2") and not stack, active and step == "declare-blockers",
                (step, state.begun[step]) if named is None else [step in steps for steps, own in named if active or not own],
                list(whose.pool), list(whose.riders), [obj.ready for obj in state.permanents()], self.board.versions(but="turn"))

    def _allowances(self, player):
        choosing = self.board.post("choosing", player=player)
        self.nap()
        self.board.erase(choosing)
        for kind in ("action", "cost-change"):
            self.board.clear(kind)
        self.expire("choice")
        return self._read_allowances(player)

    def _read_allowances(self, player):
        # What cards are offered by turns on this too. It stays the same until the offers are made.
        self.every_kind = self._every_kind()
        self.offering = (player in self.every_kind, len(self.state.turn_order()) < 2,
                         self.state.step == "declare-blockers" and self.state.active == player)
        limits = {}
        for fact in self.board.facts("allowance"):
            if fact["player"] == player:
                limits[fact["what"]] = limits.get(fact["what"], 0) + fact.get("amount", 1)
        self.board.clear("allowance")
        return limits

    def _offer_card(self, obj, player, timely, may_play_land=False, permit=None, free=False, face=None,
                    foretold=False):
        """timely: whether a sorcery could be cast now, or this player's spells have flash."""
        # A card is mostly offered as it was the last time this player could act, so its offers are kept, by all that
        # _card_offers looks at but the rules, and but the card itself, which is replaced if it changes.
        permitted = None if permit is None else repr(permit if isinstance(permit, dict) else permit.fields)
        casts = self.state.players[player].commander_casts[obj.card.id] if obj.zone == "command" else 0
        about = (obj.id, player, bool(timely), may_play_land, permitted, free, face, foretold, self.own_main, frozenset(self.flash_types),
                 self.offering, obj.zone, obj.face, obj.adventured, casts)
        changed = obj.words or obj.copies or obj.down or obj.bestowed  # it isn't just its card, which is rare, so nothing is kept
        known = None if changed else self._offered.get(about)
        if known is None or known[0] is not obj.card.data:
            known = obj.card.data, list(self._card_offers(obj, player, timely, may_play_land, permit, free, face, foretold))
            if not changed:
                self._keep_offers(about, known)
        for offer in known[1]:
            self._offer(offer)

    def _offer(self, offer):
        """Posts an Offer. The fact gets this very Offer for its fields, and not an equal dict, for what rules.py keeps in it."""
        self.board.post("action", **offer).fields = offer

    def _keep_offers(self, about, offers):
        if len(self._offered) >= OFFERS_KEPT:
            self._offered.clear()
        self._offered[about] = offers

    def _offer_mana(self, obj, player, basics):
        """The mana ability that a land has for each of its basic land types (rule 305.6)."""
        about = (obj.id, player, obj.key, *basics)
        if (offer := self._offered.get(about)) is None:
            offer = Offer(action="mana", player=player, object=obj.id, card=obj.key, tap=True, adds=[[BASIC_LAND_MANA[t]] for t in basics])
            self._keep_offers(about, offer)
        self._offer(offer)

    def _card_offers(self, obj, player, timely, may_play_land, permit, free, face, foretold):
        """What _offer_card posts. If this comes to look at anything more, that has to go into `about` there."""
        in_blocks = self.state.step == "declare-blockers" and self.state.active == player
        data = obj.card.data
        two = data["layout"] in ("modal_dfc", "split", "adventure") and not obj.adventured
        sides = range(len(data["faces"]) if two else 1) if face is None else [face]
        for face_number in sides:
            face = data["faces"][face_number]
            offer = {"player": player, "object": obj.id, "card": card_key(face["name"]), "face": face_number,
                     "from": obj.zone}
            if not self._has_rules(face):
                continue
            if face_number == 0 and not free and not foretold:
                yield from self._offer_face_down(obj, offer, timely, permit or {})
            options = self.rules.stated("cast-option", offer["card"])
            sneaking = in_blocks and any(option["name"] == "sneak" for option in options)
            usual = self._timely(data, face_number, timely) or any(option["name"] == "flash" for option in options)
            if "Land" in face["types"]:
                if may_play_land and (obj.zone == "hand" or permit or free):
                    yield Offer(action="play-land", **offer)
            elif (face["manaCost"] or free) and (usual or sneaking):
                if permit:
                    offer.update({k: permit[k] for k in ("exile", "permit") if k in permit})
                if free:
                    offer["free"] = True
                # Additional costs apply however the spell is cast (rule 118.9d).
                must = self.rules.stated("cast-cost", offer["card"])
                extra = [symbol for cost in must for symbol in cost.get("cost", [])]
                pay_with = [name for cost in [permit or {}, *must] for name in cost.get("pay-with") or []]
                if obj.zone == "command" and (casts := self.state.players[player].commander_casts[obj.card.id]):
                    extra.append(str(2 * casts))
                if foretold:
                    for option in self.rules.stated("foretell", offer["card"]):
                        yield self._offer_cast(offer, option["cost"] + extra, pay_with, paid="foretold")
                    continue
                cost = [] if free else list(face["manaCost"]["symbols"])
                late = not self.own_main and any(option["name"] == "flash" for option in options)
                if usual and not late:
                    yield self._offer_cast(offer, cost + extra, pay_with)
                for option in options:
                    if not (in_blocks if option["name"] == "sneak" else late if option["name"] == "flash" else usual and not late):
                        continue
                    if option.get("instead") and free:
                        continue  # only one alternative cost can apply (rule 118.9a)
                    if option.get("gift") and len(self.state.turn_order()) < 2:
                        continue
                    price = option.get("cost", []) if option.get("instead") else cost + option.get("cost", [])
                    yield self._offer_cast(offer, price + extra, pay_with + option.get("pay-with", []), paid=option["name"],
                                           **{k: option[k] for k in ("gift", "least", "most") if k in option})

    def _offer_face_down(self, obj, offer, timely, permit):
        """For {3}, with morph or disguise. It is then a creature spell with no abilities (rules 702.37c and 708.4)."""
        for way in self.rules.stated("turn-up", offer["card"])[:1]:
            if timely or "Creature" in self.flash_types:
                tax = 2 * self.state.players[offer["player"]].commander_casts[obj.card.id] if obj.zone == "command" else 0
                hidden = {**offer, **{k: permit[k] for k in ("exile", "permit") if k in permit}, "card": BLANK["faces"][0]["rules"]}
                yield self._offer_cast(hidden, ["3"] + [str(tax)] * bool(tax), permit.get("pay-with") or [], paid=way["name"],
                                       **{"face-down": "disguise" if way["name"] == "disguise" else "morph"})

    def _offer_turning_up(self, obj, player):
        """A face-down permanent for its morph or disguise cost, or for its mana cost if it was manifested or cloaked and is a
        creature card (rules 702.37e and 701.40b)."""
        if not obj.down or self.look(obj)["controller"] != player or not self._has_rules(face := obj.beneath):
            return
        ways = self.rules.stated("turn-up", face_key(face))
        if obj.down in ("manifest", "cloak") and "Creature" in face["types"] and face["manaCost"]:
            ways = [*ways, {"name": obj.down, "cost": face["manaCost"]["symbols"]}]
        for way in ways:
            self.board.post("action", action="turn-face-up", ability="turn-face-up", player=player, object=obj.id, card=face_key(face),
                            paid=way["name"], cost=way.get("cost", []), **({"pay-with": way["pay-with"]} if way.get("pay-with") else {}))

    def _timely(self, data, face_number, timely):
        """Whether this side can be cast now, if `timely` is whether a sorcery could."""
        types = data["faces"][face_number]["types"]
        return timely or self.flash_types & set(types) or "Instant" in types or "Flash" in face_keywords(data, face_number)

    def _offer_from_graveyard(self, obj, player, timely, permit=None):
        """Flashback, mayhem and other ways to cast a card from the graveyard for a cost of their own. A permit gives it one that
        costs its mana cost."""
        face = obj.card.data["faces"][obj.face]
        ways = self.rules.stated("graveyard-cast", obj.key)
        if permit:
            ways = [{"name": permit["paid"], "cost": face["manaCost"]["symbols"]}] if face["manaCost"] else []
        if ways and self._has_rules(face) and self._timely(obj.card.data, obj.face, timely):
            must = self.rules.stated("cast-cost", obj.key)
            for way in ways:
                if way["name"] == "mayhem" and obj.discarded != self.state.turn:
                    continue  # rule 702.187b
                offer = {"player": player, "object": obj.id, "card": obj.key, "face": obj.face, "from": "graveyard",
                         "exile": way["name"] not in ("mayhem", "retrace", "escape")}
                self._offer(self._offer_cast(offer, way.get("cost", []) + [s for cost in must for s in cost.get("cost", [])],
                                             [name for cost in (way, *must) for name in cost.get("pay-with") or []], paid=way["name"]))

    def _offer_cast(self, offer, cost, pay_with, **how):
        """The Offer, for _offer to post. Shows rules what kind of spell it is too, for those that change what it costs."""
        obj = self.state.objects[offer["object"]]
        face = obj.card.data["faces"][offer["face"]]
        if how.get("paid") == "bestow":
            face = bestowed_face(face)
        if how.get("face-down"):
            face = BLANK["faces"][0]
        shown = {"types": face["types"], "subtypes": self.kinds_of(obj, face, offer["player"], self.every_kind),
                 "supertypes": face["supertypes"], "colors": face["colors"], "mana-value": (face["manaCost"] or {"manaValue": 0})["manaValue"]}
        return Offer(action="cast", cost=cost, **shown, **offer, **how, **({"pay-with": pay_with} if pay_with else {}))

    def _offer_hand_abilities(self, obj, player):
        if not self._has_rules(obj.card.data["faces"][obj.face]):
            return
        if player == self.state.active and self.rules.stated("foretell", obj.key):
            self.board.post("action", action="foretell", player=player, object=obj.id, card=obj.key, cost=["2"])
        for ability in self.rules.stated("hand-mana", obj.key):
            self.board.post("action", action="mana", player=player, object=obj.id, card=obj.key, exile=True, adds=[list(mana) for mana in ability["adds"]])
        for ability in self.rules.stated("hand-ability", obj.key):
            self.board.post("action", action="activate", player=player, object=obj.id, card=obj.key,
                            ability=ability["does"], cost=ability.get("cost", []), discard=True,
                            **({"pay-with": ability["pay-with"]} if "pay-with" in ability else {}))

    def _offer_loyalty_abilities(self, obj, player):
        """One a turn for each planeswalker, whenever a sorcery could be cast (rule 606.3)."""
        seen = self.look(obj)
        if "Planeswalker" in seen["types"] and seen["controller"] == player and obj.loyalty_turn != self.state.turn:
            for ability in self.rules.stated("loyalty-ability", seen["card"]):
                if ability["loyalty"] == "-X" or obj.counters["loyalty"] >= -ability["loyalty"]:
                    self.board.post("action", action="activate", player=player, object=obj.id, card=obj.key,
                                    ability=ability["does"], loyalty=ability["loyalty"], speed="sorcery")

    def _offer_doors(self, obj, player):
        """The locked doors of a Room, for their mana costs, whenever a sorcery could be cast (rule 709.5e)."""
        if is_room(obj.data) and self.look(obj)["controller"] == player:
            for number, face in enumerate(obj.data["faces"]):
                if number not in obj.doors and self._has_rules(face):
                    self.board.post("action", action="unlock", player=player, object=obj.id, card=card_key(face["name"]), face=number,
                                    cost=face["manaCost"]["symbols"], speed="sorcery")

    def _has_rules(self, face):
        about = face["name"], face["oracleText"]
        if (known := self._ruled.get(about)) is None:
            text = re.sub(r"\([^)]*\)", "", face["oracleText"]).strip()  # reminder text has no effect
            known = self._ruled[about] = not text or self.unsupported == "blank" or self.rules.covers(card_key(face["name"]))
        return known

    def _can_tap(self, action):
        if not action.get("tap"):
            return True
        obj = self.state.objects[action["object"]]
        seen = self.look(obj)
        return not obj.tapped and (obj.ready or "Creature" not in seen["types"] or "haste" in seen["keywords"])

    def _has_counters(self, action):
        """Whether it has the counters that this would remove as a cost."""
        has = self.state.objects[action["object"]].counters
        return all(has[name] >= n for name, n in (action.get("counters") or {}).items())

    def label(self, action):
        obj = self.state.objects[action["object"]]
        name = obj.beneath["name"] if action["action"] == "turn-face-up" else obj.data["faces"][action.get("face", 0 if obj.copy_of else obj.face)]["name"]
        cost = "".join(f"{{{s}}}" for s in action.get("cost", []))
        mana = " or ".join("".join(f"{{{m}}}" for m in option) for option in action.get("adds", []))
        how = " for free" * bool(action.get("free")) + (f" ({action['paid']})" if "paid" in action else "")
        if "pay-with" in action:
            cost += " with " + " and ".join(action["pay-with"])
        if "loyalty" in action:
            cost = "[-X]" if action["loyalty"] == "-X" else f"[{action['loyalty']:+d}]"
        return {"turn-face-up": f"Turn {name} face up {cost}", "foretell": f"Foretell {name} {cost}", "unlock": f"Unlock {name} {cost}", "mana": f"{'Exile' if action.get('exile') else 'Tap'} {name} for {mana}" + f", paying {cost}" * bool(cost),
                "play-land": f"Play {name}", "cast": f"Cast {name}{how} {cost}",
                "activate": f"Activate {name} {cost}" + " to unattach it" * (action.get("ability") == "unattach")}[action["action"]]

    def _take_action(self, action):
        player, state = action["player"], self.state
        if action["action"] == "mana":
            mana = action["adds"][0]
            if "mix" in action:
                mana, colors = [], [m for m, in action["adds"]]
                for color in colors[:-1]:
                    options = [(f"{n} {color}", {"count": n}) for n in range(action["mix"] - len(mana) + 1)]
                    mana += [color] * (yield from self.ask(player, "mana", f"How much {color} mana?", options))["count"]
                mana += colors[-1:] * (action["mix"] - len(mana))
            elif len(action["adds"]) > 1:
                options = [("Add " + "".join(m), {"mana": m}) for m in action["adds"]]
                mana = (yield from self.ask(player, "mana", "Which mana?", options))["mana"]
            if action.get("cost") or action.get("pay-with"):
                yield from self.pay(player, (yield from announce.pay_for_mana(self, action)))
            yield from self._use_mana_ability(action, mana)
        elif action["action"] == "play-land":
            yield from self.play_land(action)
        elif action["action"] == "cast":
            yield from self.cast(action, drawn=True)  # this was just offered
        elif action["action"] == "foretell":  # it doesn't use the stack (rule 702.143b)
            yield from self.pay(player, announce.payments(self, action, action["cost"])[0])
            yield from self.carry_out([{"action": "move", "object": action["object"], "to": "exile"}])
            if card := state.objects.get(state.became.get(action["object"])):
                card.foretold = state.turn
        elif action["action"] == "turn-face-up":  # nor does this (rule 116.2b)
            obj, choice = state.objects[action["object"]], SimpleNamespace(card=None, id=None, choices={})
            yield from self.pay(player, (yield from announce.announce(self, action, choice)))
            if "X" in action["cost"]:
                obj.cast = {**obj.cast, "x": choice.choices["x"]}  # rule 702.37f
            yield from self.carry_out([{"action": "turn-face-up", "object": obj.id, "counters": {"+1/+1": 1} if action["paid"] == "megamorph" else {}}])
        elif action["action"] == "unlock":  # nor does this (rule 116.2m)
            yield from self.pay(player, announce.payments(self, action, action["cost"])[0])
            yield from self.carry_out([{"action": "unlock", "object": action["object"], "player": player, "face": action["face"]}])
        else:
            yield from self._activate(action)

    def play_land(self, action):
        self.state.players[action["player"]].lands_played += 1
        yield from self.carry_out([{"action": "move", "object": action["object"], "to": "battlefield",
                                    "controller": action["player"], "face": action["face"]}])
        self.happened("play-land", player=action["player"], object=self.state.became.get(action["object"]))
        self._react(drawn=True)

    def _activate(self, action):
        """The ability goes on the stack before its cost is paid (rule 602.2)."""
        player, source = action["player"], action["object"]
        obj = self.state.add_ability(player, {"ability": action["ability"], "source": source})
        payment = yield from announce.announce(self, action, obj)
        if action.get("tap"):
            yield from self.carry_out([{"action": "tap", "object": source}])
        yield from self.pay(player, payment)
        if "loyalty" in action:
            change = -obj.choices["x"] if action["loyalty"] == "-X" else action["loyalty"]
            self.state.objects[source].loyalty_turn = self.state.turn
            yield from self.carry_out([{"action": "add-counters", "object": source,
                                        "counters": {"loyalty": change}}])
        if action.get("to-hand"):
            yield from self.carry_out([{"action": "move", "object": source, "to": "hand"}])
        if action.get("counters"):
            yield from self.carry_out([{"action": "add-counters", "object": source,
                                        "counters": {name: -n for name, n in action["counters"].items()}}])
        if action.get("sacrifice"):
            yield from self.carry_out([{"action": "sacrifice", "object": source}])
        if action.get("exert"):
            self._exert(action)
        if action.get("exile"):
            yield from self.carry_out([{"action": "move", "object": source, "to": "exile"}])
        if action.get("discard"):
            yield from self.carry_out([{"action": "move", "object": source, "to": "graveyard"}])
        if source not in self.state.objects and source in self.state.last_known:  # it may have gone to pay for this
            self.departed[source] = self.state.last_known[source]
        self.happened("activate", player=player, ability=action["ability"], object=source, card=action["card"],
                      **({"tag": "loyalty"} if "loyalty" in action else {}))
        self.report_targets(obj)
        self._react()

    def cast(self, action, drawn=False):
        """The spell goes on the stack, its choices are made, and then its cost is paid (rule 601.2). `drawn` is as for carry_out."""
        player, old = action["player"], self.state.objects[action["object"]]
        yield from self.carry_out([{"action": "move", "object": old.id, "to": "stack", "controller": player,
                                    "face": action["face"], **({"face-down": action["face-down"]} if action.get("face-down") else {})}], drawn)
        spell = self.state.objects.get(self.state.became.get(old.id))
        if spell is None or spell.zone != "stack":
            return  # a rule erased or changed the plan
        spell.bestowed = action.get("paid") == "bestow"
        payment = yield from announce.announce(self, action, spell)
        spell.exile_instead = action.get("exile", False)
        spell.granted = action.get("granted", [])
        spell.choices["from"] = old.zone
        if action.get("gift"):
            spell.choices["promised"] = yield from self.ask_player(
                player, "gift", "Who is promised the gift?", self.state.turn_order(player)[1:])
        if action.get("paid") == "sneak":  # it will attack what the creature returned for it was attacking (rule 702.190b)
            spell.choices["attacks"] = next((self.state.attacks.get(id) for does, id in payment["objects"] if does == "return"), None)
        before = self.state.players[player].mana_spent
        riders = yield from self.pay(player, payment)
        spell.choices["spent"] = self.state.players[player].mana_spent - before
        if old.zone == "command":
            self.state.players[player].commander_casts[spell.card.id] += 1
        self.state.players[player].spells += 1
        for obj in self.state.permanents():
            if obj.prepared == old.id:
                obj.prepared = None
        self.happened("cast", player=player, object=spell.id, card=spell.key, source=action.get("permit"), **{"from": old.zone})
        for _, ability, source in riders:
            self.happened("spend-mana", player=player, object=spell.id, ability=ability, source=source,
                          shares=self._shares_type_with_commander(player, spell),
                          **({"amount": self.state.players[player].commander_casts[spell.card.id]} if spell.card.commander else {}))
        self.report_targets(spell)
        self._react()

    def _shares_type_with_commander(self, player, spell):
        """Wherever the commander is."""
        def kinds(obj):
            return CREATURE_TYPES & set(self.look(obj)["subtypes"] if obj.zone == "battlefield" else self.kinds_of(obj, obj.printed))
        return any(kinds(spell) & kinds(obj) for obj in self.state.objects.values()
                   if obj.card and obj.card.commander and obj.card.owner == player)

    def pay(self, player, payment):
        """Uses the mana abilities in the payment's order, then spends the mana, life and objects. Returns the riders of the mana
        spent, which is taken to be the mana that has them if other mana is the same."""
        pool, riders, used = self.state.players[player].pool, self.state.players[player].riders, []

        def spend(mana):
            pool.remove(mana)
            if rider := next((r for r in riders if r[0] == mana), None):
                riders.remove(rider)
                return [rider]
            return []
        before, narrow = Counter(pool), Counter()
        drawn = False  # each of these leaves the picture right for the next
        for step in payment["steps"]:
            ability = step["ability"]
            for mana in step["spend"]:
                spend(mana)
            if ability["action"] in ("waterbend", "delve"):  # this pays for one mana directly, without making any
                yield from self.carry_out([{"action": "tap", "object": ability["object"]} if ability["action"] == "waterbend"
                                           else {"action": "move", "object": ability["object"], "to": "exile"}])
                if step["mana"] != ["waterbend"]:
                    pool += step["mana"]
                    self.state.players[player].mana_spent -= 1
                drawn = False
            else:
                if "only" in ability or "only-ability" in ability:
                    narrow.update(_made(ability, step["mana"])[0])
                yield from self._use_mana_ability(ability, step["mana"], drawn)
            drawn = True
        for mana in payment["spend"]:
            if mana != "waterbend":
                used += spend(mana)
                self.state.players[player].mana_spent += 1
        for mana in ((Counter(pool) - before) & narrow).elements():
            pool.remove(mana)  # it can't be spent on anything else, so it isn't kept
            if rider := next((r for r in reversed(riders) if r[0] == mana), None):
                riders.remove(rider)
        whose = self.state.players[player]  # what lasts longest was spent last
        whose.kept_all_turn &= Counter(pool)
        whose.kept &= Counter(pool) - whose.kept_all_turn
        if payment.get("life"):
            yield from self.carry_out([{"action": "lose-life", "player": player, "amount": payment["life"]}])
        if payment.get("poison"):
            yield from self.carry_out([{"action": "add-poison", "player": player, "amount": payment["poison"]}])
        if payment.get("objects"):
            yield from self.carry_out([{**_cost_line(does), "object": id} for does, id in payment["objects"]])
        return used

    def _exert(self, action):
        """As a cost, even if it has been exerted already (rule 701.39)."""
        self.happened("exert", object=action["object"], card=action["card"], player=action["player"])
        self._react()

    def _use_mana_ability(self, ability, mana, drawn=False):
        """Mana abilities don't use the stack (rule 605.3b). `drawn` is as for carry_out."""
        if ability.get("tap"):
            yield from self.carry_out([{"action": "tap", "object": ability["object"]}], drawn)
        if ability.get("sacrifice"):
            yield from self.carry_out([{"action": "sacrifice", "object": ability["object"]}])
        if ability.get("exile"):
            yield from self.carry_out([{"action": "move", "object": ability["object"], "to": "exile"}])
        if ability.get("exert"):
            self._exert(ability)
        made, more = _made(ability, mana)
        if ability.get("tap"):
            self.happened("tap-for-mana", object=ability["object"], card=ability["card"], player=ability["player"])
        yield from self.carry_out([{"action": "add-mana", "player": ability["player"], "mana": made,
                                    "source": ability["object"], **({"rider": ability["rider"]} if "rider" in ability else {})},
                                   *({"action": "add-mana", "player": ability["player"], "mana": extra, "source": source}
                                     for source, extra in more)],
                                  drawn=any(map(ability.get, ("tap", "sacrifice", "exile", "exert"))))  # the last of these drew it
        if ability.get("ability"):  # it also does something else, such as deal damage
            yield from self.follow_rules({"ability": ability["ability"], "source": ability["object"],
                                          "controller": ability["player"]})
        # Mana abilities this triggered don't use the stack either (rule 605.4a).
        while trigger := next((t for t in self.state.pending if t.get("mana")), None):
            self.state.pending.remove(trigger)
            yield from self.follow_rules({k: v for k, v in trigger.items() if k != "mana"})
