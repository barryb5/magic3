"""The game state. Only the engine changes it; card rules see a copy of the public part on the whiteboard."""
import itertools
from collections import Counter
from dataclasses import dataclass, field

from ..importer.deck import card_key

SHARED_ZONES = {"battlefield", "stack", "exile", "phased-out"}  # every other zone belongs to one player


def face_keywords(data, face):
    """The keywords on one side of a card. Scryfall lists those of both sides together."""
    text = data["faces"][face]["oracleText"].lower()
    return [k for k in data["keywords"] if len(data["faces"]) == 1 or k.lower() in text]


def prepare_spell(data):
    """The card data that a prepared permanent copies its spell from, or None. The spell is its second side."""
    return data if data["layout"] == "prepare" else data.get("prepares")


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
    counters: Counter = field(default_factory=Counter)
    ability: dict | None = None  # for an ability on the stack: its name, source and event
    choices: dict = field(default_factory=dict)  # for a spell or ability on the stack: modes, x, paid, targets
    cast: dict = field(default_factory=dict)  # for a permanent: x, paid and cast-from, from the spell it was
    adventured: bool = False  # exiled by its Adventure, so its owner may cast the other side
    prepared: int | None = None  # for a prepared permanent, the copy of its spell that waits in exile (rule 723.3c)
    exile_instead: bool = False  # goes to exile when it would go to a graveyard from the stack
    suspended: bool = False
    level: int = 1  # for a Class
    host: dict | None = None  # what an Aura or Equipment is attached to: {"object": 7} or {"player": 0}
    color: str | None = None  # chosen as it entered
    kind: str | None = None  # the creature type chosen as it entered
    copy_of: dict | None = None  # for a permanent that is a copy, the card data it has instead of its own
    protector: int | None = None  # for a battle, the player who defends it
    loyalty_turn: int | None = None  # the last turn one of its loyalty abilities was activated
    foretold: int | None = None  # the turn it was foretold
    granted: list = field(default_factory=list)  # keywords it keeps, such as haste from suspend
    command_zone_declined: bool = False
    phased: dict | None = None  # while phased out: {"by": the player who controlled it} or {"with": what it is attached to}

    @property
    def data(self):
        return self.copy_of or self.card.data

    @property
    def printed(self):
        return self.copy_of["faces"][0] if self.copy_of else self.card.data["faces"][self.face]

    @property
    def key(self):
        """What card rules call this card: the key of the face that is up."""
        return card_key(self.printed["name"])

    @property
    def keywords(self):
        """The card's own, as card rules write them: lower case, with hyphens."""
        return [k.lower().replace(" ", "-") for k in face_keywords(self.data, 0 if self.copy_of else self.face)]

    def how_cast(self):
        """What a permanent remembers of the spell that became it (rule 400.7d)."""
        return {name: self.choices.get(key) for name, key in (("x", "x"), ("paid", "paid"), ("cast-from", "from"))}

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
    pool: list = field(default_factory=list)  # unspent mana, one letter each
    mana_spent: int = 0  # all game, not counting mana that went into making other mana
    mana_lost: int = 0  # all game, left in the pool as a step ended
    lands_played: int = 0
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
        self.zones = {}  # (zone, owner or None) -> object IDs. The last is the top of a library or the stack.
        self.pending = []  # triggered abilities waiting to go on the stack
        self.became = {}  # old object ID -> its ID after changing zones
        self.gone = {}  # what has left the battlefield or the stack, as they were, by their ID
        self.turn = 0
        self.active = 0
        self.winner = None  # set if an effect says that a player wins
        self.regular = 0  # whose turn it last was, not counting extra turns
        self.extra_turns = []  # players, the next one last
        self.attacks = {}  # attacker ID -> combat.Attack, during combat
        self.struck_first = set()  # creatures that dealt damage in this combat's first-strike step
        self.last_known = {}  # permanents that left this turn, as rules last saw them (rule 113.7a)
        self.skips = Counter()  # (player, "turn", a phase or a step) -> how many to skip
        self.steps = []  # still to come this turn
        self.ending = False  # an effect has ended the turn, and cleanup comes next
        self.resolved = Counter()  # (source, ability) -> times it has resolved this turn
        self.step = "setup"
        self.priority = None
        self._ids = itertools.count(1)
        self._timestamps = itertools.count(1)

    def zone(self, name, player=None):
        return self.zones.setdefault((name, None if name in SHARED_ZONES else player), [])

    def library(self, player):
        return self.zone("library", player)

    def permanents(self):
        return [self.objects[i] for i in self.zone("battlefield")]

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
        self.zone(obj.zone, obj.card and obj.card.owner).remove(obj.id)

    def phase(self, obj, zone):
        """Between the battlefield and "phased-out". Unlike a move, it stays the same object (rule 702.26d)."""
        self.zone(obj.zone).remove(obj.id)
        self.zone(zone).append(obj.id)
        obj.zone = zone

    def _place(self, card, zone, controller, below=0, **fields):
        obj = GameObject(next(self._ids), card, zone, controller, self.next_timestamp(), **fields)
        self.objects[obj.id] = obj
        ids = self.zone(zone, card and card.owner)
        ids.insert(max(len(ids) - below, 0), obj.id)
        return obj
