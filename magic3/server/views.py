"""What each player may know. Everything the server says about a game is worked out here.

Nothing is sent unless this file names it: events and their fields are listed in SHOWN, and pictures of cards are built field by
field. Something new in the engine is therefore left out until it is added here.
"""
import re
from operator import attrgetter

from ..engine.layers import characteristics
from ..parser.words import CREATURE_TYPES
from .messages import DecisionRequest

OPEN = {"battlefield", "stack", "graveyard", "command", "phased-out"}  # exile and hands depend on the card and the player
WATCHER = "watcher"  # stands for a player in all of this: sees every hand and face-down card, but no library
CARDS = {"object", "source", "host", "attacker", "attacked"}  # fields that hold the ID of an object
SHOWN = {
    "begin-step": ("player",), "extra-turn": ("player",), "become-day": (), "become-night": (),
    "enter-battlefield": ("object",), "move": ("player", "object"), "draw-card": ("player", "object"), "draw-from-empty": ("player",),
    "reveal": ("player", "object"), "shuffle": ("player",),
    "dig": ("player", "amount"), "scry": ("player", "amount"), "surveil": ("player", "amount"),
    "cast": ("player", "object"), "activate": ("player", "object"), "trigger": ("player", "object"), "copy": ("player", "object"),
    "become-target": ("source", "object", "player"), "new-targets": ("player", "object"), "counter": ("object",), "fizzle": ("object",),
    "tap": ("object",), "untap": ("object",), "add-mana": ("player", "mana", "source"),
    "attack": ("object", "defender", "attacked"), "block": ("player", "object", "attacker"), "exert": ("player", "object"),
    "damage": ("source", "amount", "combat", "object", "player"), "gain-life": ("player", "amount"), "lose-life": ("player", "amount"),
    "add-poison": ("player", "amount"), "add-experience": ("player", "amount"), "add-rad": ("player", "amount"),
    "gain-speed": ("player", "amount"), "add-counters": ("object", "counters"), "chapter": ("object", "nth"), "level-up": ("object", "amount"),
    "destroy": ("object",), "sacrifice": ("object",), "regenerate": ("object",), "attach": ("object", "host", "player"),
    "unattach": ("object", "host", "player"), "transform": ("object",), "turn-face-up": ("player", "object"), "turn-face-down": ("player", "object"), "manifest-dread": ("player",), "become-copy": ("object",), "change-text": ("object",), "phase-out": ("object",),
    "phase-in": ("object",), "prepare": ("object",), "unprepare": ("object",), "rebound": ("player", "object"),
    "lock": ("player", "object"), "unlock": ("player", "object"), "fully-unlock": ("player", "object"),
    "choose-protector": ("player", "object"), "assign-sector": ("object",), "enter-room": ("player", "object", "nth"),
    "complete-dungeon": ("player",), "take-initiative": ("player",), "become-monarch": ("player",), "flip": ("player", "tag"), "explore": ("player", "object"),
    "lose-game": ("player", "reason"), "win-game": ("player",), "draw-game": ("reason",),
}
FOR_OPTIONS = {"action": str, "object": int, "player": int}  # what an option may say besides its label
LAID = attrgetter("face", "doors", "tapped", "ready", "damage", "level", "protector", "color", "kind", "value", "sector",
                  "card.data", "card.token", "card.commander")  # all that _draw_permanent reads besides the characteristics and counters


class Views:
    """Listens to a game that hasn't started, and shows it to its players."""

    def __init__(self, game):
        self.game = game
        self.waiting = []  # what has happened since the players were last told
        self.revealed_by, self.revealed = None, set()  # what is resolving, and the cards revealed while it does
        self.exiled = {}  # object ID -> what is or was in exile, and who may look at it if it is face down
        self.drawn = {}  # object ID -> what its card was last drawn from, and how it was. Only of what was in the last snapshot
        self.laid = {}  # the same for permanents
        self.commanders = {obj.card.id: (obj.printed["name"], obj.card.owner) for obj in game.state.objects.values()
                           if obj.card and obj.card.commander}
        self._happened, game.happened = game.happened, self._notice

    def may_see(self, player, obj):
        """Whether this player may know what this is."""
        if player == WATCHER:
            return obj.zone != "library"
        if obj.zone == "hand":
            return obj.card.owner == player
        if obj.zone == "exile":
            if obj.foretold is not None:
                return obj.card.owner == player
            return not obj.face_down or player == self.exiled.get(obj.id, (obj, None))[1]
        return obj.zone in OPEN

    def _find(self, id):
        """An object by its ID, even if it has just left the battlefield or the stack, or as what it has become."""
        state = self.game.state
        return state.objects.get(id) or state.gone.get(id) or state.objects.get(state.became.get(id))

    def _name(self, obj):
        if obj.card:
            return obj.title
        source = self._find(obj.ability.get("source"))
        return f"{self._name(source)}'s ability" if source and source.card and source.zone in OPEN else obj.ability["ability"]

    def _shown(self, player, obj, name=None):
        """How an event or a snapshot points at an object. An empty one is something this player can't see."""
        return {"id": obj.id, "name": name or self._name(obj)} if obj and self.may_see(player, obj) else {}

    # --- Events ---

    def _notice(self, action, **details):
        """Stands in for game.happened. Objects are looked up at once, as they may be gone by the time players are told."""
        self._happened(action, **details)
        if details.get("to") == "exile":
            controller, obj = self.game.resolving.get("controller"), self.game.state.objects[details["object"]]
            self.exiled[obj.id] = obj, obj.card.owner if controller is None else controller
        if action not in SHOWN:
            return
        if action == "trigger":
            details["object"] = self.game.state.zone("stack")[-1]
        found = {field: self._find(details[field]) if field in CARDS and type(details[field]) is int else details[field]
                 for field in SHOWN[action] if details.get(field) is not None}
        if action == "enter-battlefield":
            found["player"] = found["object"].controller  # the engine names its owner
        self.waiting.append({
            "action": action, "turn": self.game.state.turn, "cycle": self.game.state.cycle,
            "taken": self.game.state.players[self.game.state.active].turns, "step": self.game.state.step, "details": details, "found": found,
            "names": {field: self._name(found[field]) for field in found if field in CARDS and found[field]}, "open": self._was_revealed(action, details)})

    def _was_revealed(self, action, details):
        """Whether everyone knows what card this is about, as the engine says that it is or was revealed. That lasts only while the
        same thing resolves: afterwards, a card that stayed in a library is hidden again."""
        if self.revealed_by is not self.game.resolving:
            self.revealed_by, self.revealed = self.game.resolving, set()
        if action == "reveal":
            self.revealed.add(details["object"])
        return action == "reveal" or details.get("was") in self.revealed

    def add_mulligan(self, player, kept):
        """Everyone hears this, but the engine doesn't report it."""
        self.waiting.append({"action": "keep-hand" if kept else "mulligan", "turn": 0, "cycle": 1, "taken": 0, "step": "setup", "details": {}, "found": {"player": player},
                             "names": {}, "open": False})

    def take(self):
        """What has happened since this was last called, for `events`."""
        taken, self.waiting = self.waiting, []
        return taken

    def events(self, player, happened):
        """What this player is told of it. Cards that go to a library together are told in the order of their names, as the order they
        lie in there is a secret."""
        told, run = [], []
        for event in [*happened, None]:
            if event and event["details"].get("to") == "library":
                run.append(event)
                continue
            told += [self._event(player, e) for e in sorted(run, key=lambda e: e["names"]["object"])]
            run = []
            if event:
                told.append(self._event(player, event))
        return [event for event in told if event]

    def _event(self, player, event):
        details = event["details"]
        told = {field: event[field] for field in ("action", "turn", "cycle", "taken", "step")}
        for field, value in event["found"].items():
            told[field] = self._shown(player, value, event["names"].get(field)) if field in CARDS else value
        name = {"name": event["names"].get("object")}
        if event["open"]:
            told["object"] = told["object"] or name
        if "from" in details and "to" in details:  # a spell also says where it was cast from, and day what it was before
            origin, to = told["from"], told["to"] = details["from"], details["to"]
            known = origin in OPEN or origin == "hand" and player in (details["player"], WATCHER) \
                or origin == "exile" and details["was"] in self.exiled and self.may_see(player, self.exiled[details["was"]][0])
            if known:
                told["object"] = told["object"] or name
                told["was"] = details["was"]
            if not told["object"] and origin == to:
                return None  # a library was put in another order
        return told

    # --- The whole table ---

    def snapshot(self, player):
        state = self.game.state
        battlefield = set(state.zone("battlefield"))
        effects = [e for e in self.game.board.facts("effect") if e["duration"] != "source" or e["source"] in battlefield]
        now = characteristics(state, effects)
        before, self.drawn = self.drawn, {}
        laid, self.laid = self.laid, {}
        givers = None

        def hasteners(obj):
            """What gives haste to a creature that came this turn. Working that out takes far longer than all else, and is rarely needed."""
            nonlocal givers
            if obj.ready or "Creature" not in now[obj.id]["types"]:
                return ()
            if givers is None:
                givers = {}
                if any("haste" in e["operations"]["6"].get("add-keywords", ()) for e in effects if "6" in e["operations"]):
                    characteristics(state, effects, givers)
            return givers.get((obj.id, "haste"), ())

        def cards(zone, owner=None):
            return [self._card(player, state.objects[id], before) for id in state.zone(zone, owner)]
        return {
            "you": None if player == WATCHER else player, "turn": state.turn, "cycle": state.cycle, "turns": [p.turns for p in state.players],
            "step": state.step, "active": state.active, "time": state.time, "initiative": state.initiative, "monarch": state.monarch,
            "players": [{
                "id": p.id, "lost": p.lost, "life": p.life, "poison": p.poison, "experience": p.experience, "rad": p.rad, "speed": p.speed,
                "hand": len(state.zone("hand", p.id)), "library": len(state.library(p.id)), "mana": list(p.pool),
                "commander_damage": [{"commander": self.commanders[id][0], "owner": self.commanders[id][1], "damage": n}
                                     for id, n in p.commander_damage.items() if id in self.commanders],
                "command": cards("command", p.id), "graveyard": cards("graveyard", p.id)} for p in state.players],
            **({"hands": [cards("hand", p.id) for p in state.players]} if player == WATCHER else {"hand": cards("hand", player)}), "exile": cards("exile"), "phased_out": cards("phased-out"),
            "battlefield": [self._permanent(player, obj, now[obj.id], hasteners(obj), laid) for obj in state.permanents()],
            "stack": [self._on_stack(player, state.objects[id]) for id in state.zone("stack")],  # the last is the top
            "combat": [self._attack(player, id, attack) for id, attack in state.attacks.items() if id in state.objects]}

    def _card(self, player, obj, before):
        """A card outside the battlefield. Most stay as they were in the last snapshot, so that one is used again, as nobody changes
        it. Other players who may see a card see the same of it, unless it is face down. Its zone matters only to a Room, which
        is never both here and on the battlefield."""
        if not self.may_see(player, obj):
            return {"face_down": True, "owner": obj.card.owner}
        if obj.down or obj.bestowed or obj.copies or obj.words:  # rare here, and some of these are changed in place
            return self._draw_card(player, obj)
        drawn_from = obj.face, tuple(obj.counters.items())  # in their order, as they are shown in it
        drawn = before.get(obj.id)
        if drawn is None or drawn[0] != drawn_from:
            drawn = drawn_from, self._draw_card(player, obj)
        self.drawn[obj.id] = drawn
        return drawn[1]

    def _draw_card(self, player, obj):
        card = {"id": obj.id, "owner": obj.card.owner, **_side(obj.printed), "name": self._name(obj), **self._beneath(player, obj, obj.controller)}
        others = [face for face in obj.data["faces"] if face["name"] not in obj.printed["name"]]
        if others:
            card["other_side"] = _side(others[0])
        if obj.counters:
            card["counters"] = _counters(obj)
        return card

    def _beneath(self, player, obj, controller):
        """What a face-down spell or permanent really is, for whoever controls it (rule 708.5)."""
        if not obj.down:
            return {}
        return {"face_down": True, **({"beneath": _side(obj.beneath)} if player in (controller, WATCHER) else {})}

    def _permanent(self, player, obj, now, hasteners, before):
        """Most permanents stay as they were in the last snapshot too. Not used again are those that show something of another object,
        or not the same to everybody, or that have a list which may be changed in place."""
        if hasteners or obj.host or obj.down or obj.bestowed or obj.copies or obj.words:
            return self._draw_permanent(player, obj, now, hasteners)
        drawn_from = LAID(obj), tuple(obj.counters.items()), now
        drawn = before.get(obj.id)
        if drawn is None or drawn[0] != drawn_from:
            drawn = drawn_from, self._draw_permanent(player, obj, now)
        self.laid[obj.id] = drawn
        return drawn[1]

    def _draw_permanent(self, player, obj, now, hasteners=()):
        kinds = now["subtypes"]
        if len(kinds) >= len(CREATURE_TYPES) and len(CREATURE_TYPES & set(kinds)) == len(CREATURE_TYPES):
            kinds = [kind for kind in kinds if kind not in CREATURE_TYPES] + ["(every creature type)"]
            now = {**now, "subtypes": kinds}
        seen = {"id": obj.id, "name": self._name(obj), "owner": obj.card.owner, "controller": now["controller"],
                "type": _type_line(now), "colors": list(now["colors"]), "keywords": list(dict.fromkeys(now["keywords"])),
                "text": obj.printed["oracleText"], "tapped": obj.tapped, "damage": obj.damage, "counters": _counters(obj),
                "token": obj.card.token, "commander": obj.card.commander, "sick": "Creature" in now["types"] and not obj.ready,
                **self._beneath(player, obj, now["controller"])}
        if "Creature" in now["types"]:
            seen.update({"power": now["power"], "toughness": now["toughness"]})
        if seen["sick"] and (names := [name for id in hasteners if (name := self._giver(player, id))]):
            seen["haste_from"] = list(dict.fromkeys(names))
        if obj.card.token and obj.printed.get("power"):
            seen["printed_size"] = f"{obj.printed['power']['value']}/{obj.printed['toughness']['value']}"
        if obj.host:
            seen["attached_to"] = self._target(player, obj.host)
        if "Class" in kinds:
            seen["level"] = obj.level
        if obj.protector is not None:
            seen["protector"] = obj.protector
        if chosen := [value for value in (obj.color, obj.kind, obj.value, obj.sector) if value is not None]:
            seen["chosen"] = chosen
        return seen

    def _giver(self, player, id):
        """The name of the card behind an effect, if this player may know it."""
        obj = self._find(id)
        if obj and not obj.card:
            obj = self._find(obj.ability.get("source"))
        return self._name(obj) if obj and obj.card and self.may_see(player, obj) else None

    def _on_stack(self, player, obj):
        seen = {"id": obj.id, "name": self._name(obj), "controller": obj.controller,
                "targets": [self._target(player, target) for target in obj.choices.get("targets") or []]}
        if obj.card:
            seen.update(self._beneath(player, obj, obj.controller))
        source = obj if obj.card else self._find(obj.ability.get("source"))
        if source and source.card and self.may_see(player, source):
            seen["text"] = source.printed["oracleText"]
        if obj.choices.get("x"):
            seen["x"] = obj.choices["x"]
        return seen

    def _target(self, player, target):
        if "object" not in target:
            return {"player": target["player"]}
        state = self.game.state
        return self._shown(player, state.objects.get(target["object"]) or state.gone.get(target["object"]))

    def _attack(self, player, id, attack):
        state = self.game.state
        seen = {"attacker": self._target(player, {"object": id}), "player": attack.defender, "blocked": attack.blocked,
                "blockers": [self._target(player, {"object": blocker}) for blocker in attack.blockers if blocker in state.objects]}
        if attack.attacked is not None:
            seen["attacked"] = self._target(player, {"object": attack.attacked})
        return seen

    # --- Decisions ---

    def request(self, player, number, decision):
        """The decision as it is put to the player who makes it."""
        options = []
        for option in decision.options:
            shown = {"id": option.id, "label": self._clean(player, option.label)}
            for name, kind in FOR_OPTIONS.items():
                value = (option.data or {}).get(name)
                if type(value) is kind and (name != "object" or self._target(player, {"object": value})):
                    shown[name] = value
            options.append(shown)
        return DecisionRequest(number, decision.kind, self._clean(player, decision.prompt), options)

    def _clean(self, player, text):
        """The engine numbers objects in its labels. A hidden card loses its number, and a face-down one its name too."""
        for number in re.findall(r"#(\d+)", text):
            obj = self.game.state.objects.get(int(number))
            if obj and not self.may_see(player, obj):
                if obj.zone == "exile":
                    text = text.replace(f"{obj.printed['name']} #{number}", "a face-down card")
                text = re.sub(rf" ?#{number}\b", "", text)
        return text


def _type_line(face):
    return " ".join([*face["supertypes"], *face["types"]]) + (" — " + " ".join(face["subtypes"]) if face["subtypes"] else "")


def _side(face):
    """One side of a card, as printed."""
    side = {"name": face["name"], "cost": (face.get("manaCost") or {}).get("raw", ""), "type": _type_line(face), "text": face["oracleText"]}
    for size in ("power", "toughness"):
        if face.get(size):
            side[size] = face[size].get("raw", face[size]["value"])
    return side


def _counters(obj):
    return {name: many for name, many in obj.counters.items() if many}
