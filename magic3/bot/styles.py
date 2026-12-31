"""Four ways to play a deck. Each is the shared bot with its own priorities, and a deck's file names the one it wants."""
import re

from .player import Bot
from .roles import clean, roles


class Value(Bot):
    """Builds slowly: engines first, mana kept for protection, and attacks only when nothing is risked."""
    order = {**Bot.order, "draw-engine": 7.6, "commander": 7}
    crowds = False


class Aggro(Bot):
    """Creatures first, then a swing every turn at whoever is closest to dying. It races rather than guards."""
    order = {**Bot.order, "creature": 7, "commander": 6.9, "extra-combat": 7.5, "team-pump": 7.2, "haste": 6.8, "draw-engine": 6.5,
             "wipe": 3}
    damage = 30
    safe = 1
    behind = 15
    holds = False

    def _rank_target(self, power, player):
        life = self.game.state.players[player].life
        return power > 0, power / max(life, 1), -life


class Control(Bot):
    """Draws cards, answers threats and wipes the board whenever it fills up. It doesn't try to win quickly."""
    order = {**Bot.order, "wipe": 9, "draw-engine": 7.6, "draw": 6.8, "removal": 6.5, "commander": 5.5, "creature": 4.6}
    many = 5  # opposing creatures
    crowds = False

    def _wipe(self, text):
        mine, lost = self._wiped(text)
        theirs = [(p, seen) for p in self._opponents() for _, seen in self._creatures(p)]
        most = max((sum(seen["power"] for q, seen in theirs if q == p) for p in self._opponents()), default=0)
        gain = sum(lost.values()) - mine
        crowded = len(theirs) >= self.many or most >= self._life() / 2
        return gain if gain > 0 and (crowded or gain >= 3 * self.behind and len(theirs) > 2) else 0

    def _cast_score(self, data):
        """With a wipe in hand, two creatures are enough to have in play."""
        obj = self.game.state.objects[data["object"]]
        if "Creature" in obj.card.data["faces"][data["face"]]["types"] and not obj.card.commander and len(self._creatures(self.player)) >= 2 \
                and any("wipe" in roles(card.data["faces"][0]) for card in self._hand() if card.key != data["card"]):
            return 0
        return super()._cast_score(data)


class BigSpells(Bot):
    """Gets a commander that casts things for free into play and attacking, and otherwise casts the biggest spell it can."""
    order = {**Bot.order, "commander": 8.5, "ramp": 8.4, "big": 7.2, "haste": 6.4}
    dear = 3
    prize = 5  # the least mana value worth risking its commander for

    def _strikers(self):
        """Its commanders in play that do something by attacking."""
        return [obj for obj, _ in self._creatures(self.player) if obj.card and obj.card.commander
                and re.search(r"whenever [^,.]*\battacks", clean(obj.printed["oracleText"]))]

    def _waiting(self):
        """A commander that could attack now if it had haste."""
        return [obj for obj in self._strikers() if self._before_combat() and not obj.ready and not obj.tapped
                and "haste" not in self.game.look(obj)["keywords"]]

    def _cast_score(self, data):
        text = self._does(data)
        if "each player exiles the top" in text and self._library() <= 2 * self._mana(data) + 5:
            return 0  # it would soon have no card to draw
        obj = self.game.state.objects[data["object"]]
        if re.search(r"(?:gains?|has|have) (?:[\w ]+ and )?haste", text) and "Creature" not in obj.card.data["faces"][data["face"]]["types"]:
            if self._waiting():
                return 8.6
            if {"Instant", "Sorcery"} & set(obj.card.data["faces"][data["face"]]["types"]):
                return 0 if "draw" not in text else super()._cast_score(data)
            state = self.game.state
            home = [state.objects[id] for id in state.zone("command", self.player) if state.objects[id].card.commander]
            prices = [c.mana_value + 2 * state.players[self.player].commander_casts[c.card.id] for c in home]
            return 8.6 if prices and self.unused_mana() - self._mana(data) >= min(prices) else self.order["haste"]
        return super()._cast_score(data)

    def _ability_score(self, data):
        score = super()._ability_score(data)
        text = self._does(data) + " " + clean(self.game.state.objects[data["object"]].printed["oracleText"]) * (data.get("ability") == "equip")
        fresh = (data["object"], data.get("ability")) not in self.used
        return 8.6 if fresh and "haste" in text and self._waiting() else score

    def _target(self, data):
        score = super()._target(data)
        return score + 50 if score > 0 and any(obj.id == data.get("object") for obj in self._strikers()) else score

    def _has_prize(self, boss):
        """Whether attacking would cast something big. Only the cards it exiled itself count, if those are what it casts."""
        if "exiled with" not in clean(boss.printed["oracleText"]):
            return True
        objects = self.game.state.objects
        found = [objects[note["data"][0]] for note in self.game.board.facts("note") if note["name"] == "exiled-with" and note["source"] == boss.id
                 and note["data"][0] in objects]
        return any(obj.zone == "exile" and obj.mana_value >= self.prize and {"Instant", "Sorcery"} & set(obj.card.data["faces"][0]["types"])
                   and self._cast({"action": "cast", "object": obj.id, "face": 0}) > 0 for obj in found)

    def _plan_attacks(self, options):
        plan, state = super()._plan_attacks(options), self.game.state
        for boss in self._strikers():
            at = {o["defender"] for o in options if o["object"] == boss.id and "attacked" not in o and not o.get("cost")}
            if at and boss.id not in plan and self._has_prize(boss):
                def risk(p):
                    return sum(self._can_block(g, boss) and self._beats([g], boss) for g, _ in self._creatures(p)), state.players[p].life
                plan[boss.id] = {"defender": min(at, key=risk)}
        return plan


STYLES = {"aggro": Aggro, "control": Control, "value": Value, "big-spells": BigSpells}


def bot_for(deck, game, player, labels=None, **options):
    """The bot for the style this deck's file names, or the one that plays for value."""
    name = deck.get("playstyle", "value")
    if name not in STYLES:
        raise ValueError(f"No playstyle is called {name!r}. There are {', '.join(sorted(STYLES))}.")
    return STYLES[name](game, player, labels, **options)
