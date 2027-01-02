"""The game state. Only the engine changes it; card rules see a copy of the public part on the whiteboard."""
import functools
import itertools
from collections import Counter
from dataclasses import dataclass, field

from ..importer.deck import card_key
from ..parser.words import CREATURE_TYPES
from .wording import reworded

SHARED_ZONES = {"battlefield", "stack", "exile", "phased-out"}  # every other zone belongs to one player


def _once(keywords):
    """Each keyword once, but every ability in quotation marks, as each of those works."""
    found = []
    for name in keywords:
        if name not in found or name.startswith("has-"):
            found.append(name)
    return found


@functools.lru_cache(4096)
def _as_rules_write(keywords):
    found = tuple(k.lower().replace(" ", "-") for k in _once(keywords))
    return tuple(k for k in found if k != "hexproof") if "hexproof-from" in found else found  # the data names both for the second


def face_keywords(data, face):
    """The keywords on one side of a card. Scryfall lists those of both sides together."""
    if len(data["faces"]) == 1:
        return [*data["keywords"], *data.get("given", ())]
    text = data["faces"][face]["oracleText"].lower()
    return [k for k in data["keywords"] if k.lower() in text] + data.get("given", [])


def face_key(face):
    """What card rules call a face. A copy with a name of its own keeps the rules of what it copies."""
    return face.get("rules") or card_key(face["name"])


def prepare_spell(data):
    """The card data that a prepared permanent copies its spell from, or None. The spell is its second side."""
    return data if data["layout"] == "prepare" else data.get("prepares")


def bestowed_face(face):
    """This side of a card as an Aura that isn't a creature (rule 702.103b)."""
    return {**face, "types": [t for t in face["types"] if t != "Creature"],
            "subtypes": [t for t in face["subtypes"] if t not in CREATURE_TYPES] + ["Aura"]}


def blank_card(ward):
    """What a face-down spell or permanent is: a 2/2 creature with nothing else, or with ward {2} (rules 708.2a and 702.168a)."""
    face = {"name": "", "rules": "face-down", "manaCost": None, "oracleText": "Ward {2}" if ward else "", "supertypes": [], "types": ["Creature"],
            "subtypes": [], "colors": [], "power": {"value": 2}, "toughness": {"value": 2}}
    return {"name": "", "layout": "token", "manaValue": 0, "keywords": ["Ward-2"] if ward else [], "colorIdentity": [], "faces": [face]}


BLANK, WARDED = blank_card(False), blank_card(True)


def is_room(data):
    """Whether its halves are doors, each unlocked on its own while it is on the battlefield (rule 709.5)."""
    return len(data["faces"]) == 2 and all("Room" in face["subtypes"] for face in data["faces"])


def joined(data, halves):
    """These halves of a split card as one (rule 709.4). A Room with neither door unlocked has no name, cost or text."""
    faces = [data["faces"][n] for n in halves]
    costs = [face["manaCost"] for face in faces if face["manaCost"]]
    whole = {slot: list(dict.fromkeys(name for face in faces or data["faces"] for name in face[slot]))
             for slot in ("supertypes", "types", "subtypes")}
    return {**whole, "name": " // ".join(face["name"] for face in faces), "oracleText": "\n".join(face["oracleText"] for face in faces),
            "colors": list(dict.fromkeys(color for face in faces for color in face["colors"])),
            "manaCost": {"raw": "".join(cost["raw"] for cost in costs), "symbols": [s for cost in costs for s in cost["symbols"]],
                         "manaValue": sum(cost["manaValue"] for cost in costs)} if costs else None}


@dataclass
class Card:
    """A physical card. It keeps its ID all game, unlike the objects that represent it."""
    id: int
    owner: int
    key: str
    data: dict
    commander: bool = False
    token: bool = False  # or a copy of a spell: not a real card, so it exists only in play


@dataclass
class GameObject:
    """A card, or an ability on the stack, for as long as it stays in one zone (rule 400.7)."""
    id: int
    card: Card | None
    zone: str
    controller: int
    timestamp: int
    face: int = 0
    tapped: bool = False
    ready: bool = False  # controlled since its controller's turn began, so no summoning sickness
    damage: int = 0
    deathtouched: bool = False
    shields: int = 0  # how many times it can still regenerate this turn (rule 701.19a)
    counters: Counter = field(default_factory=Counter)
    ability: dict | None = None  # for an ability on the stack: its name, source and event
    choices: dict = field(default_factory=dict)  # for a spell or ability on the stack: modes, x, paid, targets
    cast: dict = field(default_factory=dict)  # for a permanent: x, paid and cast-from, from the spell it was
    adventured: bool = False  # exiled by its Adventure, so its owner may cast the other side
    prepared: int | None = None  # for a prepared permanent, the copy of its spell that waits in exile (rule 723.3c)
    exile_instead: bool = False  # goes to exile when it would go anywhere else from the stack (rule 702.34a)
    suspended: bool = False
    level: int = 1  # for a Class
    doors: tuple = ()  # for a Room on the battlefield, which halves are unlocked, by number
    host: dict | None = None  # what an Aura or Equipment is attached to: {"object": 7} or {"player": 0}
    color: str | None = None  # chosen as it entered
    kind: str | None = None  # the creature type chosen as it entered
    value: int | str | None = None  # a number, or odd or even, chosen as it entered
    bestowed: bool = False  # a spell cast with bestow, or the Aura it became, until that comes off
    copies: list = field(default_factory=list)  # what this permanent is a copy of, the latest last: card data, and how long for
    words: list = field(default_factory=list)  # changes to its text, in order: the kind of word, the old one, the new one, and how long for
    entered: int | None = None  # the turn it entered the battlefield
    protector: int | None = None  # for a battle, the player who defends it
    loyalty_turn: int | None = None  # the last turn one of its loyalty abilities was activated
    foretold: int | None = None  # the turn it was foretold
    face_down: bool = False  # exiled by hideaway, so rules can't see what it is
    down: str | None = None  # for a face-down spell or permanent, why it is: morph, disguise, manifest, cloak or effect
    drawn: int | None = None  # for a card in a hand, the turn it was drawn, if it was
    discarded: int | None = None  # for a card in a graveyard, the turn it was discarded, if it was
    granted: list = field(default_factory=list)  # keywords it keeps, such as haste from suspend
    command_zone_declined: bool = False
    room: int | None = None  # for a dungeon in the command zone, the number of the room its owner's venture marker is in
    sector: str | None = None  # alpha, beta or gamma, while something has space sculptor
    phased: dict | None = None  # while phased out: {"by": the player who controlled it} or {"with": what it is attached to}
    from_card: tuple | None = field(default=None, repr=False, compare=False)  # kept by layers._from_card

    @property
    def copy_of(self):
        """For a permanent that is a copy, the card data it has instead of its own. What is face down has that of a blank card,
        whatever it copies (rule 708.10)."""
        if self.down:
            return WARDED if self.down in ("disguise", "cloak") else BLANK
        return self.copies[-1]["data"] if self.copies else None

    @property
    def beneath(self):
        """The side that something face down would have if it were face up."""
        return self.copies[-1]["data"]["faces"][0] if self.copies else self.card.data["faces"][self.face]

    @property
    def title(self):
        """What to call it, though some things have no name."""
        return self.printed["name"] or ("a face-down creature" if self.down else "a locked Room" if is_room(self.data) else "a nameless creature")

    @property
    def data(self):
        return self.copy_of or self.card.data

    @property
    def printed(self):
        if not (self.copies or self.down or self.words or self.bestowed):
            data = self.card.data  # the same as below, but sooner, as nearly everything is just a card with no halves that count
            if len(faces := data["faces"]) == 1 or data["layout"] != "split" and "Room" not in faces[0]["subtypes"]:
                return faces[self.face]
        return bestowed_face(self.worded(self.copiable)) if self.bestowed else self.worded(self.copiable)

    def worded(self, face):
        """This face with the changes to its text, which aren't copied either (rule 707.2)."""
        for change in self.words:
            face = reworded(face, change["kind"], change["old"], change["new"])
        return face

    @property
    def copiable(self):
        """The side that is up, as a copy of it would have it. Bestow's changes aren't copied (rule 707.2)."""
        if (halves := self.halves) is not None:
            return joined(self.data, halves)
        return self.copy_of["faces"][0] if self.copy_of else self.card.data["faces"][self.face]

    @property
    def halves(self):
        """The halves of a split card that count now, or None if it isn't one, or is cast as one half (rules 709.3 to 709.5)."""
        if self.zone == "battlefield":
            return self.doors if is_room(self.data) else None
        return (0, 1) if self.zone != "stack" and self.card and self.data["layout"] == "split" else None

    @property
    def key(self):
        """What card rules call this card: the key of the face that is up. Rules find a Room by its door_keys instead."""
        if not (self.copies or self.down or self.words or self.bestowed) and len(faces := self.card.data["faces"]) == 1:  # as in printed
            return face_key(faces[self.face]) or "locked-room"
        if self.zone != "battlefield" and self.halves:
            return card_key(self.data["faces"][self.face]["name"])
        return face_key(self.printed) or "locked-room"

    @property
    def door_keys(self):
        return [card_key(self.data["faces"][n]["name"]) for n in self.halves or ()] if self.zone == "battlefield" else []

    @property
    def keywords(self):
        """The card's own, as card rules write them: lower case, with hyphens."""
        if not (self.copies or self.down or self.words) and len((data := self.card.data)["faces"]) == 1:  # as in printed
            return list(_as_rules_write((*data["keywords"], *data.get("given", ()))))
        sides = [0 if self.copy_of else self.face] if self.halves is None else self.halves
        found = list(_as_rules_write(tuple(k for n in sides for k in face_keywords(self.data, n))))
        for change in self.words:
            if change["kind"] == "land":
                found = [f"{change['new'].lower()}walk" if k == f"{change['old'].lower()}walk" else k for k in found]
        return found

    def how_cast(self):
        """What a permanent remembers of the spell that became it (rule 400.7d)."""
        return {name: self.choices.get(key) for name, key in (("x", "x"), ("paid", "paid"), ("cast-from", "from"))} \
            | {"spent": self.choices.get("spent", 0)}

    @property
    def mana_value(self):
        """X counts only while the spell is on the stack (rule 202.3e)."""
        face = self.data["faces"][0] if self.data["layout"] == "transform" else self.printed  # rule 202.3b
        cost = face["manaCost"]
        return cost["manaValue"] + cost["symbols"].count("X") * self.choices.get("x", 0) if cost else 0


@dataclass
class Player:
    id: int
    life: int = 40
    poison: int = 0
    experience: int = 0
    rad: int = 0
    speed: int = 0  # 0 is no speed (rule 702.179f)
    completed: list = field(default_factory=list)  # the keys of the dungeons they have completed
    pool: list = field(default_factory=list)  # unspent mana, one letter each
    kept: Counter = field(default_factory=Counter)  # how much of it, by letter, isn't lost until end of combat
    kept_all_turn: Counter = field(default_factory=Counter)  # and how much more isn't lost until end of turn
    riders: list = field(default_factory=list)  # (letter, ability, source) for mana in it that triggers something as it is spent
    mana_spent: int = 0  # all game, not counting mana that went into making other mana
    mana_lost: int = 0  # all game, left in the pool as a step ended
    lands_played: int = 0
    turns: int = 0  # how many turns they have begun
    lost: bool = False
    drew_from_empty: bool = False
    draws: int = 0  # this turn, by anyone's effect
    spells: int = 0  # cast this turn
    identity: list = field(default_factory=list)  # the colours of their commander
    commander_casts: Counter = field(default_factory=Counter)  # card ID -> casts from the command zone
    commander_damage: Counter = field(default_factory=Counter)  # card ID -> combat damage taken


class State:
    def __init__(self, players):
        self.players = [Player(p) for p in range(players)]
        self.objects = {}
        self.tokens = {}  # those of them that are tokens or copies of spells, in the same order
        self.zones = {}  # (zone, owner or None) -> object IDs. The last is the top of a library or the stack.
        self.pending = []  # triggered abilities waiting to go on the stack
        self.became = {}  # old object ID -> its ID after changing zones
        self.gone = {}  # what has left the battlefield or the stack, as they were, by their ID
        self.turn = 0  # one for each turn of any player
        self.cycle = 1  # goes up as regular turns come back round to, or past, whoever went first
        self.active = 0
        self.winner = None  # set if an effect says that a player wins
        self.drawn = False  # set if the game is a draw though players are left
        self.first = 0  # who went first
        self.regular = 0  # whose turn it last was, not counting extra turns
        self.extra_turns = []  # players, the next one last
        self.attacks = {}  # attacker ID -> combat.Attack, during combat
        self.out_of_combat = set()  # creatures removed from this combat, though still on the battlefield (rule 506.4)
        self.struck_first = set()  # creatures that dealt damage in this combat's first-strike step
        self.last_known = {}  # permanents that left this turn, as rules last saw them (rule 113.7a)
        self.skips = Counter()  # (player, "turn", a phase or a step) -> how many to skip
        self.steps = []  # still to come this turn
        self.begun = Counter()  # step -> how many of them have begun this turn
        self.ending = False  # an effect has ended the turn, and cleanup comes next
        self.resolved = Counter()  # (source, ability) -> times it has resolved this turn
        self.time = None  # "day" or "night", or None until something makes it one of them (rule 732.1)
        self.initiative = None  # the player who has it (rule 727)
        self.monarch = None  # the player who is it (rule 724)
        self.worlds = {}  # world permanents, by ID -> when they became one, which is the same time for those that did together
        self.cast_last_turn = None  # how many spells the player whose turn it was cast in the last turn
        self.step = "setup"
        self.priority = None
        self.characteristics = None  # the last ones, and what they came from, kept by layers.characteristics
        self._ids = itertools.count(1)
        self._timestamps = itertools.count(1)

    def zone(self, name, player=None):
        return self.zones.setdefault((name, None if name in SHARED_ZONES else player), [])

    def library(self, player):
        return self.zone("library", player)

    def permanents(self):
        return list(map(self.objects.__getitem__, self.zone("battlefield")))

    def turn_order(self, start=None):
        """Players still in the game, beginning with `start` or the active player."""
        start = self.active if start is None else start
        order = self.players[start:] + self.players[:start]
        return [p.id for p in order if not p.lost]

    def next_timestamp(self):
        return next(self._timestamps)

    def add_card(self, player, key, data, zone, commander=False):
        return self._place(Card(next(self._ids), player, key, data, commander), zone, player)

    def add_ability(self, controller, ability):
        return self._place(None, "stack", controller, ability=ability)

    def add_token(self, controller, data, zone="battlefield", **fields):
        """A token, or a copy of a spell. Whoever creates it owns it (rule 111.2)."""
        card = Card(next(self._ids), controller, card_key(data["name"]), data, token=True)
        return self._place(card, zone, controller, **fields)

    def move(self, obj, zone, controller=None, face=0, below=0):
        """`below` is how many cards of a library to leave above it."""
        self.remove(obj)
        new = self._place(obj.card, zone, obj.card.owner if controller is None else controller, below, face=face)
        self.became[obj.id] = new.id
        return new

    def remove(self, obj):
        if obj.zone in ("battlefield", "stack"):
            self.gone[obj.id] = obj
        del self.objects[obj.id]
        self.tokens.pop(obj.id, None)
        self.zone(obj.zone, obj.card and obj.card.owner).remove(obj.id)

    def phase(self, obj, zone):
        """Between the battlefield and "phased-out". Unlike a move, it stays the same object (rule 702.26d)."""
        self.zone(obj.zone).remove(obj.id)
        self.zone(zone).append(obj.id)
        obj.zone = zone

    def _place(self, card, zone, controller, below=0, **fields):
        obj = GameObject(next(self._ids), card, zone, controller, self.next_timestamp(), **fields)
        self.objects[obj.id] = obj
        if card and card.token:
            self.tokens[obj.id] = obj
        ids = self.zone(zone, card and card.owner)
        ids.insert(max(len(ids) - below, 0), obj.id)
        return obj
