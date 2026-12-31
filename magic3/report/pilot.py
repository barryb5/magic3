"""Plays the deck in the consistency report. It aims to develop: lands, ramp, card draw and threats.

When a permanent rewards the second spell in a turn, as Ms. Bumbleflower does, it casts two smaller spells rather than
one bigger one. It holds instants, and anything labelled as a reaction, because the other seats give it nothing to react
to. It never attacks. Of activated abilities, it uses only those that put a land onto the battlefield.
"""
from ..engine.mana import plan_payment
from ..engine.state import face_keywords

HELD = {"Removal", "Boardwipes", "Protection", "Fog", "Counterspell", "Counterspells"}
CAST_NOW = {"Ramp", "Draw"}  # labels that make an instant or sorcery worth casting as soon as possible
KEEP_LANDS = 2, 5
LAST_MULLIGAN = 3


def is_land(card):
    """A card that can be played as a land, on either side."""
    return any("Land" in face["types"] for face in card["faces"])


def keeps(hand, taken, lands=KEEP_LANDS):
    """A hand with this many lands and something else to play by turn 3 in their colors, or any hand after enough mulligans."""
    mine = [card for card in hand if is_land(card)]
    early = any(not is_land(card) and card["manaValue"] <= 3 and _in_colors(card, mine) for card in hand)
    return taken >= LAST_MULLIGAN or lands[0] <= len(mine) <= lands[1] and early


def _in_colors(card, lands):
    """Whether these lands make every color the front of this card costs. One that makes no mana can find any color."""
    cost = card["faces"][0]["manaCost"]
    makes = {color for land in lands for color in land["producedMana"] or "WUBRG"}
    return cost is not None and all(any(part in makes or part in ("X", "P") or part.isdigit() for part in symbol.split("/"))
                                    for symbol in cost["symbols"])


def spare(card, hand):
    """How little a card in hand is needed: lands beyond the fourth first, then the most expensive spells."""
    return (2, 0) if is_land(card) and sum(map(is_land, hand)) > 4 else (0, 0) if is_land(card) else (1, card["manaValue"])


def finds_land(card):
    return any(":" in line and "land card" in line and "onto the battlefield" in line
               for line in card["faces"][0]["oracleText"].split("\n"))


class Pilot:
    def __init__(self, game, labels, player=0, keep_lands=KEEP_LANDS):
        self.game, self.labels, self.player, self.keep_lands = game, labels, player, keep_lands

    def choose(self, decision):
        """The ID of the option to pick. Where nothing below decides, that is the first one."""
        score = getattr(self, "_" + decision.kind.replace("-", "_"), None)
        return max(decision.options, key=lambda option: score(option.data)).id if score else 0

    # --- What it can see ---

    def _card(self, id):
        return self.game.state.objects[id].card

    def _hand(self):
        return [self._card(id) for id in self.game.state.zone("hand", self.player)]

    def _lands_in_play(self):
        found = [obj for obj in self.game.state.permanents() if obj.card and self.game.look(obj)["controller"] == self.player]
        return [obj for obj in found if "Land" in self.game.look(obj)["types"]]

    def unused_mana(self):
        """The most its untapped permanents could still make. Only right while it has priority."""
        gains, ready = 0, False
        for abilities in self.game.sources.values():
            costs = [sum(int(s) if s.isdigit() else 1 for s in a.get("cost", [])) for a in abilities]
            gains += max((a.get("mix") or max(map(len, a["adds"]))) - cost for a, cost in zip(abilities, costs))
            ready = ready or 0 in costs
        return gains if ready else 0  # something has to pay for the first land that needs mana

    def _can_pay(self, card):
        """For the front of this card in hand, at its printed cost. X is 0 and Phyrexian mana is paid with life."""
        cost = card.data["faces"][0]["manaCost"]
        symbols = [s for s in cost["symbols"] if s != "X" and "P" not in s] if cost else []
        return cost is not None and plan_payment(symbols, self.game.state.players[self.player].pool, self.game.sources) is not None

    def affordable(self):
        """The categories of the spells it has the mana for, whether or not there is any reason to cast them."""
        cards = [card for card in self._hand() if self._can_pay(card)]
        cards += [self._card(o.data["object"]) for o in self.game.decision.options if o.data.get("action") == "cast"]
        return {self.labels[card.key][0] for card in cards} - {"Land"}

    def could_respond(self):
        """Whether it has mana to spare, and enough for an instant or a card with flash that it is holding."""
        return self.unused_mana() > 0 and any(self._can_pay(card) for card in self._hand()
                                              if "Instant" in card.data["faces"][0]["types"] or "Flash" in face_keywords(card.data, 0))

    def _develops(self, card):
        """Worth casting as soon as possible, rather than holding."""
        labels, types = self.labels.get(card.key, []), card.data["faces"][0]["types"]
        if HELD & set(labels) or "Land" in types:
            return False
        return not {"Instant", "Sorcery"} & set(types) or bool(CAST_NOW & set(labels))

    def _wants_a_pair(self):
        """Whether it has a permanent that rewards the second trigger in a turn, and has had none of them yet."""
        state = self.game.state
        return any(obj.controller == self.player and "second time this ability has resolved this turn" in obj.printed["oracleText"]
                   and not any(source == obj.id and times for (source, _), times in state.resolved.items())
                   for obj in state.permanents())

    def _best_pair(self, data):
        """The total mana value of this spell and the biggest other one it could also pay for, or 0 if there is none."""
        if not self._wants_a_pair():
            return 0
        card, pool = self._card(data["object"]), self.game.state.players[self.player].pool
        others = [(self._card(other["object"]), other["cost"]) for option in self.game.decision.options
                  if (other := option.data)["action"] == "cast" and other["object"] != data["object"]]
        return max((card.data["manaValue"] + other.data["manaValue"] for other, cost in others if self._develops(other)
                    and plan_payment(data["cost"] + cost, pool, self.game.sources) is not None), default=0)

    # --- Choices, each scored so that the best is highest ---

    def _mulligan(self, data):
        return data["keep"] == keeps([card.data for card in self._hand()], data["taken"], self.keep_lands)

    def _priority(self, data):
        state = self.game.state
        nothing = (0,)
        if data["action"] == "pass":
            return (1,)
        if state.active != self.player or state.zone("stack") or not state.step.startswith("main"):
            return nothing
        if data["action"] == "play-land":
            return 4, *self._land_score(data)
        if data["action"] == "cast" and self._develops(card := self._card(data["object"])):
            if data.get("face-down"):
                return (2.8,)
            return 3, self._best_pair(data), card.data["manaValue"], card.commander, "Ramp" in self.labels.get(card.key, [])
        if data["action"] == "turn-face-up":
            return (2.9,)
        if data["action"] == "unlock":
            return 2.5, len(data["cost"])
        if data["action"] == "activate" and state.objects[data["object"]].zone == "battlefield" \
                and finds_land(self._card(data["object"]).data):
            return (2,)
        return nothing

    def _land_score(self, data):
        """Real lands before cards that are also spells. A land that enters tapped if the mana isn't needed yet, and
        otherwise one that doesn't. Then whichever adds the most new colours."""
        card, mine = self._card(data["object"]).data, self._lands_in_play()
        identity = set(self.game.state.players[self.player].identity)
        have = {color for obj in mine for color in obj.card.data.get("producedMana") or []}
        makes = set(card.get("producedMana") or identity)
        text = card["faces"][data["face"]]["oracleText"]
        bounces = "return a land you control" in text
        slow = "enters tapped." in text or bounces or finds_land(card)
        waiting = [c for c in self._hand() if self._develops(c)] + [
            self._card(id) for id in self.game.state.zone("command", self.player)]
        needed = any(c.data["manaValue"] == len(mine) + 1 for c in waiting)
        return not bounces or bool(mine), "Land" in card["faces"][0]["types"], slow != needed, len(makes & identity - have)

    def _bottom(self, data):
        return spare(self._card(data["object"]).data, [card.data for card in self._hand()])

    _discard = _bottom

    def _search(self, data):
        if "object" not in data:
            return (-1,)
        return self._land_score({"object": data["object"], "face": 0})

    _dig = _search

    def _scry(self, data):
        """Keeps a land when the hand has fewer than two, and a spell otherwise."""
        short = sum(is_land(c.data) for c in self._hand()) < 2
        return data["keep"] == (is_land(self._card(data["object"]).data) == short)

    def _choose(self, data):
        """What to return to hand: an older land, tapped if possible, not the one that has just entered."""
        if "object" not in data:
            return (-1,)
        newest = max(self.game.state.zone("battlefield"))
        return data["object"] != newest, self.game.state.objects[data["object"]].tapped

    def _target(self, data):
        """Opponents, and its own permanents."""
        if "player" in data:
            return data["player"] != self.player
        obj = self.game.state.objects.get(data.get("object"))
        return obj is not None and obj.controller == self.player

    def _attack(self, data):
        return data["action"] == "done"

    def _cast(self, data):
        return data["action"] != "cast"


class Bystander:
    """An opponent who plays lands, declines offers and does nothing else."""

    def choose(self, decision):
        for option in decision.options:
            data = option.data or {}
            if data.get("action") in ("play-land", "done") or data.get("keep") or data.get("accept") is False:
                return option.id
        return 0
