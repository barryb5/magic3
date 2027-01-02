"""Seven ways to play a deck. Each is the shared bot with its own priorities, and a deck's file names the one it wants."""
import re
from itertools import combinations

from ..engine import announce
from ..engine.mana import plan_payment
from ..engine.state import card_key, face_keywords
from ..parser.words import SUBTYPES
from ..report.pilot import LAST_MULLIGAN, in_colors, is_land, keeps
from . import roles
from .player import NEVER, WORTH_IT, Bot
from .roles import clean, effect

BIG = 4  # the least power that makes a creature a threat


class Value(Bot):
    """Builds slowly: engines first, mana kept for protection, and attacks only when nothing is risked."""
    order = {**Bot.order, "draw-engine": 7.6, "commander": 7}
    crowds = False


LEAD = 2  # how much more being ahead matters than the share of a player's life that an attack would take
PAIRED = 8  # blockers it looks at in pairs


def _hurts_most(self, power, player):
    """Ranks the players to attack by the share of their life that would take."""
    life = self.game.state.players[player].life
    return power > 0, power / max(life, 1), -life


def _cheap_ramp(card):
    return not is_land(card) and card["manaValue"] <= 2 and "ramp" in roles.roles(card["faces"][0])


def _is_plan(face):
    """Whether this is a big creature, or draws more than one card, or finds another card."""
    found, size = roles.roles(face), (face.get("power") or {}).get("value") or 0
    return bool("Creature" in face["types"] and size >= BIG or {"draw-engine", "tutor"} & found
                or "draw" in found and roles.cards_drawn(roles.clean(face["oracleText"])) != 1)


class Aggro(Bot):
    """Creatures first, then a swing every turn at whoever is ahead, if that gains more than it costs. It races rather than guards."""
    order = {**Bot.order, "creature": 7, "commander": 6.9, "extra-combat": 7.5, "team-pump": 7.2, "haste": 6.8, "draw-engine": 6.5,
             "wipe": 3}
    damage = 30
    safe = 1
    behind = 15
    holds = False

    def _mulligan(self, data):
        """Three or four lands, and a threat or cards to draw. Once a mulligan costs a card, five lands will do, or two with ramp."""
        hand = [card.data for card in self._hand()]
        if data["taken"] > 1:
            return super()._mulligan(data)
        lands, ramp = sum(map(is_land, hand)), any(map(_cheap_ramp, hand))
        costs = data["taken"] or len(self.game.state.players) == 2
        enough = 3 <= lands <= 4 or costs and (lands == 5 or lands == 2 and ramp)
        return data["keep"] == bool(enough and self._plans(hand))

    def _plans(self, hand):
        """The threats in this hand, and what draws cards or finds a threat, that it can cast within two turns of playing its lands."""
        lands = [card for card in hand if is_land(card)]
        mana = len(lands) + sum(map(_cheap_ramp, hand)) + 2
        return [card for card in hand if not is_land(card) and card["manaValue"] <= mana and in_colors(card, lands) and _is_plan(card["faces"][0])]

    def _bottom(self, data):
        """Its only threat, or its only way to draw, stays."""
        plans = self._plans([card.data for card in self._hand()])
        return len(plans) != 1 or self.game.state.objects[data["object"]].card.data is not plans[0], *super()._bottom(data)

    def _rank_target(self, power, player):
        """Whoever is furthest ahead, unless it can do far more to another."""
        ahead = {p: self._lead(p) for p in self._opponents()}
        life = max(self.game.state.players[player].life, 1)
        return power > 0, LEAD * ahead[player] / max(*ahead.values(), 1) + min(power / life, 1), -life

    def _lead(self, player):
        """How well an opponent is doing: what it has in play, what that has done so far, and its cards. Life counts the other way, as
        little of it makes an attack worth more."""
        return self._board(player) + len(self.game.state.zone("hand", player))

    def _send(self, able, safe, mine, look, guards, player):
        """The attack that gains most, if the opponent blocks well. None, if its creatures would die for nothing much."""
        able = [id for id in able if look[id]["power"] > 0 and not ("ramp" in self._roles(mine[id]) and look[id]["power"] <= 2)]
        best, most = [], 0
        for going in ([*able], [*safe]):
            while going:
                gain, lost = self._exchange([mine[id] for id in going], guards, player)
                if gain > most or gain == most and not lost and not best:
                    best, most = [*going], gain
                if not lost:
                    break
                going.remove(max(lost, key=self.worth).id)
        return best

    def _exchange(self, going, guards, player):
        """What this attack would gain, in mana, and which attackers it would lose. Each blocker does what is best for its side: kills
        and lives, trades up, joins another to kill something worth more than what that costs, or just stands in the way."""
        free, lost, gain, through = sorted(guards, key=self.worth), [], 0, 0
        for a in sorted(going, key=self.worth, reverse=True):
            seen, able = self._look(a), [g for g in free if self._can_block(g, a)]
            worth, alone = self.worth(a), "menace" not in seen["keywords"]
            dies = {g.id: not self._wins(g, a) for g in able}
            kills = [g for g in able if alone and not self._wins(a, g) and (not dies[g.id] or self.worth(g) < worth)]
            pairs = [pair for pair in combinations(able[:PAIRED], 2) if self._beats(pair, a) and max((self.worth(g) for g in pair if dies[g.id]), default=0) < worth]
            walls = [g for g in able if alone and not dies[g.id]]
            if kills:
                blockers = [min(kills, key=lambda g: (dies[g.id], self.worth(g)))]
            elif pairs:
                blockers = list(min(pairs, key=lambda pair: max((self.worth(g) for g in pair if dies[g.id]), default=0)))
            else:
                blockers = walls[:1]
            if kills or pairs:
                lost.append(a)
                gain += max((self.worth(g) for g in blockers if dies[g.id]), default=0) - worth
            free = [g for g in free if g not in blockers]
            stopped = sum(self.game.look(g)["toughness"] for g in blockers)
            through += max(seen["power"] - stopped, 0) if blockers and "trample" in seen["keywords"] else 0 if blockers else seen["power"]
        return gain + through * self.damage / max(self.game.state.players[player].life, 5), lost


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
                and any("wipe" in roles.roles(card.data["faces"][0]) for card in self._hand() if card.key != data["card"]):
            return 0
        return super()._cast_score(data)


class Leads(Bot):
    """Shared by the styles that play around their commander."""
    guards = False  # whether it moves equipment that protects to its commander

    def _bosses(self):
        """Its commanders in play."""
        return [obj for obj, _ in self._creatures(self.player) if obj.card and obj.card.commander]

    def _strikers(self):
        """Those that do something by attacking."""
        return [obj for obj in self._bosses() if re.search(r"whenever [^,.]*\battacks", clean(obj.printed["oracleText"]))]

    _leaders = _strikers  # the ones that everything else should help

    def _waiting(self):
        """A commander that could attack now if it had haste."""
        return [obj for obj in self._strikers() if self._before_combat() and not obj.ready and not obj.tapped
                and "haste" not in self.game.look(obj)["keywords"]]

    def _cast_score(self, data):
        text = self._does(data)
        obj = self.game.state.objects[data["object"]]
        types = obj.card.data["faces"][data["face"]]["types"]
        if re.search(r"(?:gains?|has|have) (?:[\w ]+ and )?haste", text) and "Creature" not in types:
            if self._waiting():
                return 8.6
            if {"Instant", "Sorcery"} & set(types):
                return 0 if "draw" not in text else super()._cast_score(data)
            state = self.game.state
            home = [state.objects[id] for id in state.zone("command", self.player) if state.objects[id].card.commander]
            prices = [c.mana_value + 2 * state.players[self.player].commander_casts[c.card.id] for c in home]
            return 8.6 if prices and self.unused_mana() - self._mana(data) >= min(prices) else self.order["haste"]
        return super()._cast_score(data)

    def _ability_score(self, data):
        score, obj = super()._ability_score(data), self.game.state.objects[data["object"]]
        words = clean(obj.printed["oracleText"]) if data.get("ability") == "equip" else ""
        if (data["object"], data.get("ability")) in self.used:
            return score
        if "haste" in self._does(data) + " " + words and self._waiting():
            return 8.6
        leaders = {boss.id for boss in self._leaders()}
        return 8 if self.guards and leaders and (obj.host or {}).get("object") not in leaders and re.search(r"hexproof|shroud|indestructible", words) else score

    def _target(self, data):
        score = super()._target(data)
        return score + 50 if score > 0 and any(obj.id == data.get("object") for obj in self._leaders()) else score

    def _as_enters(self, data):
        """Haste, where there is a choice, for a commander that can then attack."""
        prompt = self.decision.prompt
        now = self._before_combat() and any(obj.card and obj.card.commander and obj.card.owner == self.player and obj.printed["name"] in prompt
                                            for obj in self.game.state.objects.values())
        return bool(now and (data.get("changes") or {}).get("haste")), *super()._as_enters(data)

    def _worth_risking(self, boss):
        """Whether attacking with it is worth more than what could block it."""
        return False

    def _refuses(self, boss):
        """Whether attacking with it would do harm."""
        return False

    def _finishes(self, boss, p):
        """Whether it kills this player whatever they do, counting the damage that commanders have dealt (rule 903.10a)."""
        seen, player = self._look(boss), self.game.state.players[p]
        stops = [self.game.look(g)["toughness"] for g, _ in self._creatures(p) if self._can_block(g, boss)]
        through = seen["power"] - sum(stops) if "trample" in seen["keywords"] else 0 if stops else seen["power"]
        return through > 0 and (through >= player.life or through + player.commander_damage[boss.card.id] >= 21)

    def _plan_attacks(self, options):
        plan, state = super()._plan_attacks(options), self.game.state
        for boss in self._leaders():
            at = sorted({o["defender"] for o in options if o["object"] == boss.id and "attacked" not in o and not o.get("cost")})
            kills = [p for p in at if self._finishes(boss, p)]
            if self._refuses(boss):
                plan.pop(boss.id, None)
            elif kills:
                plan[boss.id] = {"defender": kills[0]}
            elif at and boss.id not in plan and self._worth_risking(boss):
                def risk(p):
                    return sum(self._can_block(g, boss) and self._beats([g], boss) for g, _ in self._creatures(p)), state.players[p].life
                plan[boss.id] = {"defender": min(at, key=risk)}
        return plan


class BigSpells(Leads):
    """Gets a commander that casts things for free into play and attacking, and otherwise casts the biggest spell it can."""
    order = {**Bot.order, "commander": 8.5, "ramp": 8.4, "big": 7.2, "haste": 6.4}
    dear = 3
    prize = 5  # the least mana value worth risking its commander for

    def _cast_score(self, data):
        if "each player exiles the top" in self._does(data) and self._library() <= 2 * self._mana(data) + 5:
            return 0  # it would soon have no card to draw
        return super()._cast_score(data)

    def _worth_risking(self, boss):
        """Whether attacking would cast something big. Only the cards it exiled itself count, if those are what it casts."""
        if "exiled with" not in clean(boss.printed["oracleText"]):
            return True
        objects = self.game.state.objects
        found = [objects[note["data"][0]] for note in self.game.board.facts("note") if note["name"] == "exiled-with" and note["source"] == boss.id
                 and note["data"][0] in objects]
        return any(obj.zone == "exile" and obj.mana_value >= self.prize and {"Instant", "Sorcery"} & set(obj.card.data["faces"][0]["types"])
                   and self._cast({"action": "cast", "object": obj.id, "face": 0}) > 0 for obj in found)


class Tribal(Leads):
    """Ramps with its tribe into a commander that counts it, then attacks with that commander every turn, and more often if it can."""
    order = {**Bot.order, "commander": 8.5, "ramp": 8, "extra-combat": 7.5, "multiplies": 7.4, "kin": 7, "haste": 6.8, "draw-engine": 6.6}
    dear = 4
    damage = 20
    safe = 1
    guards = True
    _rank_target = _hurts_most

    def _tribes(self):
        """The creature types that its commander counts."""
        texts = [clean(obj.printed["oracleText"]) for obj in self.game.state.objects.values() if obj.card and obj.card.commander and obj.card.owner == self.player]
        return {SUBTYPES.get(word.title()) for text in texts for word in re.findall(r"(?:number of|for each) (\w+) you control", text)} - {None}

    def _strike(self, boss, every=False, more=0):
        """What one attack by its commander would be worth, in mana, and how much each of its creatures would grow. `every` is if they
        all had every creature type, and `more` is how many more of those there would be."""
        text, mine = clean(boss.printed["oracleText"]), self._creatures(self.player)
        grows = re.search(r"put x \+1/\+1 counters on each creature you control, where x is the number of (\w+) you control", text)
        draws = re.search(r"draw a card for each (\w+) you control", text)

        def count(found):
            kind = found and SUBTYPES.get(found[1].title())
            return (sum(every or kind in seen["subtypes"] for _, seen in mine) + more) if kind else 0
        times = 1 + sum("triggers an additional time" in clean(obj.printed["oracleText"]) for obj, _ in self._seen(self.player) if obj.card)
        size, cards = count(grows) * times, count(draws) * times
        if cards and self._library() <= cards + 2:
            return -99, 0
        if not grows and not draws:
            return max((self.gain(effect(line)) for line in text.split("\n") if re.match(r"whenever [^,.]*\battacks", line)), default=0), 0
        return size * (len(mine) + more) + 1.5 * cards, size

    def _going(self):
        """Its commanders that can attack this turn, before they do."""
        return [obj for obj in self._strikers() if self._before_combat() and not obj.tapped and (obj.ready or "haste" in self.game.look(obj)["keywords"])]

    def _gained(self, **change):
        """How much more those attacks would be worth after this change."""
        return sum(self._strike(boss, **change)[0] - self._strike(boss)[0] for boss in self._going())

    def _again(self):
        state, total = self.game.state, super()._again()
        if state.active == self.player and state.step in ("main-2", "declare-blockers"):
            fought = {note["data"][0] for note in self.game.board.facts("note") if note["name"] == "attacked"}
            total += sum(self._strike(boss)[0] for boss in self._strikers() if boss.id in fought)
        return total

    def _reserve(self):
        return 7.2 if self._strikers() else super()._reserve()

    # --- What it casts ---

    def _cast_score(self, data):
        obj, text = self.game.state.objects[data["object"]], self._does(data)
        face, score = obj.card.data["faces"][data["face"]], super()._cast_score(data)
        if {"Instant", "Sorcery"} & set(face["types"]) or data.get("face-down") or not score:
            return score
        if obj.card.commander:
            return self.order["commander"] if self.game.state.players[self.player].commander_casts[obj.card.id] < self.dear else 4.5
        kin = "Creature" in face["types"] and bool(self._tribes() & set(face["subtypes"]) or "Changeling" in face_keywords(obj.card.data, data["face"]))
        if score == self.order["ramp"]:
            return score + 0.2 * kin + 0.4 * (self._mana(data) <= 1 and bool(re.search(r"add (?:\{\w\}){2}", text)))
        if "triggers an additional time" in text or "every creature type" in text:
            return self.order["multiplies"]
        return max(score, self.order["kin"]) if kin or "changeling" in text else score

    def _spell_score(self, text, found, types):
        if "additional combat phase" in text:
            return self.order["extra-combat"] if self._again() >= WORTH_IT and self.game.state.step == "main-2" and "Sorcery" in types else 0
        if "all creature types" in text:
            return 7.6 if self._gained(every=True) >= 2 * WORTH_IT else 0
        return super()._spell_score(text, found, types)

    def _at_the_end(self, data):
        return NEVER if re.search("additional combat phase|all creature types", self._does(data)) else super()._at_the_end(data)

    def _in_combat(self, data):
        state = self.game.state
        if state.active == self.player and data["action"] == "cast" and "additional combat phase" in self._does(data):
            return 5.5 if state.step == "declare-blockers" and self._again() >= WORTH_IT else -1
        return super()._in_combat(data)

    def _gain(self, text):
        fights = [self.game.look(obj)["power"] for obj, _ in self._attackers()] \
            if "gain double strike" in text and self.game.state.step == "declare-blockers" else []
        return super()._gain(text) + sum(fights) / 2

    def _ability_score(self, data):
        score, text = super()._ability_score(data), self._does(data)
        if (data["object"], data.get("ability")) in self.used or not self._going():
            return score
        gained = 0
        if "all creature types" in text and "creatures you control" in text:
            gained = self._gained(every=True) if "X" not in data.get("cost", []) or self.unused_mana() >= 2 else 0
        elif "all creature types" in text and "becomes a" in text:
            gained = self._gained(more=1)
        elif base := re.search(r"(?:creature|creatures) you control (?:has|have) base power and toughness (\d+)/", text):
            gained = sum(max(int(base[1]) - seen["power"], 0) for obj, seen in self._creatures(self.player) if not obj.tapped and obj.ready
                         and (not self._tribes() & set(re.findall(r"each (\w+) creature", text.title())) or self._tribes() & set(seen["subtypes"]))) / 2
        return max(score, 7.5 if gained >= 2 * WORTH_IT else 4.5 if gained >= WORTH_IT else -1)

    # --- How it attacks, and what it chooses ---

    def _plan_attacks(self, options):
        able = {o["object"] for o in options}
        self.boost = max((self._strike(boss)[1] for boss in self._strikers() if boss.id in able), default=0)
        try:
            return super()._plan_attacks(options)
        finally:
            self.boost = 0

    def _worth_risking(self, boss):
        return self._strike(boss)[0] >= WORTH_IT

    def _refuses(self, boss):
        return self._strike(boss)[0] < 0

    def _land_score(self, data):
        """First of all, one that makes a color which the cheap creatures in its hand need and it has no land for."""
        card = self._card(data["object"]).data
        have = {color for obj in self._lands_in_play() for color in obj.card.data.get("producedMana") or []}
        cheap = [c.data["faces"][0] for c in self._hand() if c.data["manaValue"] <= 2 and "Creature" in c.data["faces"][0]["types"]]
        needs = {symbol for face in cheap if face["manaCost"] for symbol in face["manaCost"]["symbols"]} & set("WUBRG") - have
        return bool(needs & set(card.get("producedMana") or [])), *super()._land_score(data)

    def _creature_type(self, data):
        """Its commander's own, for what makes that trigger again, and then the types that it counts."""
        kind = next((v for v in data.values() if isinstance(v, str)), "")
        mine = {name for obj in self.game.state.objects.values() if obj.card and obj.card.commander and obj.card.owner == self.player for name in obj.printed["subtypes"]}
        return kind in mine, kind in self._tribes(), super()._creature_type(data)


GUARDS = re.compile(r"equipped creature has [^.]*(?:hexproof|shroud|indestructible)|other creatures you control have \"?(?:ward|hexproof|indestructible)")
ENOUGH = 0.7  # of an opponent's turns in which something should hurt them, before its commander comes


class Punisher(Leads):
    """Puts down cards that hurt everybody a little in every turn, then a commander that feeds on that. It protects its commander, and
    attacks with it where that is safe."""
    order = {**Bot.order, "sting": 7.3, "commander": 8.6, "multiplies": 7.1, "guard": 7.6, "draw-engine": 6.6}
    dear = 4
    crowds = False
    guards = True
    _leaders = Leads._bosses
    _rank_target = _hurts_most

    def _wipe(self, text):
        """Its own commander goes only if an attack would otherwise nearly kill it."""
        if self._bosses() and "creature" in text and "you don't control" not in text and "your opponents control" not in text:
            most = max((sum(seen["power"] for _, seen in self._creatures(p)) for p in self._opponents()), default=0)
            if most < self.safe * self._life():
                return 0
        return super()._wipe(text)

    def _mulligan(self, data):
        """It needs its commander on time, so while a mulligan is free it wants three lands."""
        free = data["taken"] == 0 and len(self.game.state.players) > 2
        return data["keep"] == keeps([card.data for card in self._hand()], data["taken"], (3 if free else self.keep_lands[0], self.keep_lands[1]))

    def _stinging(self):
        """How many times its permanents should hurt each opponent in their own turn."""
        return sum(roles.sting(obj.printed["oracleText"]) for obj, _ in self._seen(self.player) if obj.card)

    def worth(self, obj, seen=None):
        kept = 4 * (obj.card is not None and obj.zone == "hand" and self._is_guard(obj.card))
        return super().worth(obj, seen) + kept + (2 * roles.sting(obj.printed["oracleText"]) if obj.card else 0)

    def _is_guard(self, card):
        """Whether this card protects its commander."""
        face = card.data["faces"][0]
        text = clean(face["oracleText"])
        return bool({"protection", "redirect"} & roles.roles(face) or roles.RETURNS.search(text) or GUARDS.search(text))

    def _wait_for_protection(self, data):
        """Whether it would do better to cast its commander next turn, with the mana to protect it as well."""
        boss = self.game.state.objects[data["object"]]
        size = (boss.printed.get("power") or {}).get("value") or 0
        prices = [self._price(card, size) for card in self._hand() if self._is_guard(card) and card.data["faces"][0]["manaCost"]]
        spare = self.unused_mana() - self._mana(data)
        return bool(prices) and spare < min(prices) <= spare + 1 and any("Land" in card.data["faces"][0]["types"] for card in self._hand())

    def _reserve(self):
        return 7.5 if self._bosses() else super()._reserve()

    def _keep_some_home(self, plan, mine, look):
        """Its commander stays home only where that could save it from the next attack."""
        wanted = {boss.id: plan[boss.id] for boss in self._bosses() if boss.id in plan}
        plan = super()._keep_some_home(plan, mine, look)
        home = sum(not obj.tapped for obj, _ in self._creatures(self.player))
        others = [sorted((max(seen["power"], 0) for _, seen in self._creatures(p)), reverse=True) for p in self._opponents()]
        if any(sum(powers[home:]) >= self.safe * self._life() for powers in others):
            plan.update(wanted)
        return plan

    def _hurts(self, data):
        """How often this would hurt an opponent in their own turn, or 0 if it would die of it first."""
        text, players = self._does(data), self.game.state.players
        often = roles.sting(text)
        if {"Instant", "Sorcery"} & set(self.game.state.objects[data["object"]].card.data["faces"][data["face"]]["types"]) or often < 0.4:
            return 0
        both = any("opponent" not in when for when, _ in roles.stings(text))
        return 0 if both and self._life() <= 12 and self._life() <= min((players[p].life for p in self._opponents()), default=0) else often

    def _cast_score(self, data):
        obj, text = self.game.state.objects[data["object"]], self._does(data)
        if obj.card.commander and super()._cast_score(data):
            others = [o.data for o in self.decision.options if o.data["action"] == "cast" and o.data["object"] != data["object"]]
            if self.game.state.players[self.player].commander_casts[obj.card.id] >= self.dear:
                return 4.5
            early = not self.game.state.players[self.player].commander_casts[obj.card.id] and self.unused_mana() <= self._mana(data) + 1
            better = early and any(self._mana(other) >= 2 and self._hurts(other) for other in others)
            ready = self._stinging() >= ENOUGH and not self._wait_for_protection(data)
            return self.order["sting"] - 0.3 if better and not ready else self.order["commander"]
        if roles.sting(text) >= 0.4 and not {"Instant", "Sorcery"} & set(obj.card.data["faces"][data["face"]]["types"]):
            return self.order["sting"] + self._hurts(data) / 10 if self._hurts(data) else 0
        if roles.MULTIPLIES.search(text):
            return self.order["multiplies"] if self._stinging() >= 1 else self.order["other"]
        if "enchant creature" in text and "return that card to the battlefield" in text:
            return self.order["guard"] + 0.6 if self._bosses() else 0  # before equipment that would stop it
        if GUARDS.search(text) and (self._bosses() or self._stinging() >= ENOUGH):
            return self.order["guard"]
        return super()._cast_score(data)

    def _spell_score(self, text, found, types):
        if re.search(r"goad all creatures", text):  # they attack each other, and not this player
            power = sum(seen["power"] for p in self._opponents() for _, seen in self._creatures(p))
            return 6.7 if power >= 10 else 0
        return super()._spell_score(text, found, types)


LANDS, MANA = (2, 3), (4, 6)  # what a hand should have: lands, and mana towards the commander with those lands counted
SETTLED = 7  # lands in play, after which it can discard the rest
PLENTY = 10  # sources of mana, after which more ramp can wait
SPARE_LIFE = 5  # it keeps more than this when it pays life to transform its commander
DEADLY = 10  # poison counters (rule 704.5c)
THIN = 8  # cards in its library: it leaves that many when it draws
COPIES_LEFT = 12  # cards in its library: with fewer it makes no copies, as each exiles some
AWAY = re.compile(r"the owner of target |target [^.\n]*phases? out")  # bad for whoever controls it
DRAWS = re.compile(r"whenever (?:you cast a creature spell|a(?:nother)? (?:nontoken )?creature you control enters)[^\n]*(?<!may )draw a card")
WALKS = re.compile(r"(?:^|\n)\[?(?:\+\d+|0)\]?: add ([^.\n]*)")  # a loyalty ability that makes mana and costs no loyalty
TAKES = 2  # about how many cards what its commander does as it enters takes from its library
ATTACKING = re.compile(r"whenever you attack[^\n.]*, draw (?:a|that many) cards?")
HITS = re.compile(r"whenever (?:a|another) creature you control deals combat damage to a player, draw a card")
CASTING = re.compile(r"whenever (a player|an opponent) casts an? (\w+ )?spell([^\n]*?(?:that player|they lose|(?:that player|who) loses)[^\n]*)")  # hurts who does
POISONS = re.compile(r"deals combat damage to a player, (?:they|that player) gets? that many poison counters")


class CopyCommander(Leads):
    """Ramps into a commander that does something as it enters, as fast as it can, and then copies it to have that happen again. The copies
    die to the legend rule. Once it can make no more, it transforms its commander, if that can be done, and attacks with it."""
    order = {**Bot.order, "commander": 8.9, "transform": 8.8, "mana-now": 8.7, "brings": 8.6, "copies": 8.5, "ramp": 8.4}
    guards = True
    _leaders = Leads._bosses

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.paying = None  # the action that it is tapping mana for
        self.wanted = None  # and the mana that the next of those taps should make
        self.way = None  # what _way found for this decision
        self.doing = {}  # the last thing it cast or activated

    def choose(self, decision):
        self.decision, self.way = decision, None
        picked = self._pick(decision)
        if decision.kind in ("priority", "cast") and (data := decision.options[picked].data)["action"] in ("cast", "activate"):
            self.doing = data
        return picked

    def _pick(self, decision):
        if decision.kind == "priority":
            if self.turn != (now := self.game.state.turn):
                self.turn, self.used = now, set()
            if (tap := self._tap_first(decision)) is not None:
                return tap
        return super().choose(decision)

    # --- Its commander ---

    def _own(self):
        """Its commanders, wherever they are."""
        return [obj for obj in self.game.state.objects.values() if obj.card and obj.card.commander and obj.card.owner == self.player]

    def _prizes(self):
        """Its commanders in play that do something as they enter, on the side that is up. These are worth copying."""
        return [obj for obj in self._bosses() if not obj.copies and roles.ENTERS.search(clean(obj.printed["oracleText"]))]

    def _turned(self):
        """Its commanders in play that have transformed, so that there is nothing to copy."""
        return [obj for obj in self._bosses() if obj.face and not obj.copies and not roles.ENTERS.search(clean(obj.printed["oracleText"]))]

    _strikers = _turned  # which should attack

    def _home(self):
        return [obj for obj in self._own() if obj.zone in ("command", "hand")]

    def _face(self):
        """The front of its commander."""
        return next((obj.card.data["faces"][0] for obj in self._own()), None)

    # --- Mana ---

    def _toward(self, card):
        """How much mana this card adds towards its commander."""
        boss = self._face()
        return 1 if is_land(card) else roles.toward(card["faces"][0], boss) if boss else 0

    def _cost_of(self, face, symbols=None):
        """What this costs, or these symbols do, with what it has in play that makes it cheaper."""
        less = sum(roles.discount(obj.printed["oracleText"], face) for obj, _ in self._seen(self.player) if obj.card)
        cost = []
        for s in symbols or (face["manaCost"] or {"symbols": []})["symbols"]:
            if s.isdigit():
                s, less = str(max(int(s) - less, 0)), max(less - int(s), 0)
            cost.append(s)
        return [s for s in cost if s != "0"]

    def _plan(self, cost, pool, sources, life=False):
        """How to pay this, or None. X is 0, and only with `life` does that pay for Phyrexian mana."""
        symbols = [s.removesuffix("/P") for s in cost if s != "X" and not s.startswith(("life", "poison")) and not (life and s.endswith("/P"))]
        return plan_payment(symbols, pool, sources)

    def _usable(self, action, sources=None, once=True):
        """The mana abilities that could pay for this action. Without `once`, only those that it can use again next turn."""
        found = {}
        for id, abilities in (self.game.sources if sources is None else sources).items():
            left = [a for a in abilities if announce._may_spend(self.game, a, action) and (once or not self._once(a))]
            if left:
                found[id] = left
        return found

    def _once(self, ability):
        """Whether this mana can only be made once."""
        obj = self.game.state.objects.get(ability["object"])
        return bool(ability.get("sacrifice") or ability.get("exile") or ability.get("discard") or obj and obj.zone == "hand")

    def _pool(self):
        return self.game.state.players[self.player].pool

    def _lasting(self, action):
        """How to pay for this without mana that can only be made once, or None."""
        cost = min((play["cost"] for play in action.get("plays") or []), key=lambda cost: super(CopyCommander, self)._mana({"cost": cost}), default=action.get("cost", []))
        sources = self._usable(action, once=False)
        plan = self._plan(cost, self._pool(), sources)
        return self._plan(cost, self._pool(), sources, life=True) if plan is None else plan

    def _spares(self, action):
        """Whether this needs no mana that can only be made once. That is for its commander, and for copies of it."""
        return not any(self._once(a) for abilities in self.game.sources.values() for a in abilities) or self._lasting(action) is not None

    def _tap_first(self, decision):
        """The engine may use up what makes mana only once though lands would do. Then this taps the lands first, one at a time, before
        it does what it wants to."""
        sources = self.game.sources
        if not any(self._once(a) for abilities in sources.values() for a in abilities):
            self.paying = None
            return None
        option = max(decision.options, key=lambda o: self._priority(o.data))
        action, self.paying = option.data, None
        if action["action"] not in ("cast", "activate") or action.get("pay-with"):
            return None
        if "X" in action.get("cost", []):
            return None
        ways = announce.payments(self.game, action, action.get("cost", []))
        if not ways or not any(self._once(step["ability"]) for step in ways[0]["steps"]):
            return None
        plan = self._lasting(action)
        for step in plan["steps"] if plan else []:
            uses = step["ability"]
            tap = next((o for o in decision.options if o.data["action"] == "mana" and o.data["object"] == uses["object"]
                        and o.data.get("ability") == uses.get("ability") and "mix" not in o.data), None)
            if tap is None:
                return None
            self.paying, self.wanted, self.last = self._key(action), step["mana"], decision.kind
            return tap.id
        return None

    def _key(self, action):
        return tuple(action.get(k) for k in ("action", "object", "face", "ability", "paid"))

    def _mana(self, data):
        if self.decision.kind == "mana":  # which mana to make, and not what something costs
            return data.get("mana") == self.wanted
        return super()._mana(data)

    def _x(self, data):
        """No more than it can pay for without mana that can only be made once."""
        cost = [str(data["x"]) if s == "X" else s for s in self.doing.get("cost", [])]
        return (self._lasting({**self.doing, "cost": cost, "plays": []}) is not None or data["x"] == 0, super()._x(data)) if self.doing else super()._x(data)

    def _offer(self, data):
        """It doesn't pay for anything with mana that can only be made once."""
        price = re.match(r"Pay ((?:\{[^}]+\})+)", self.decision.options[0].label)
        if price and self.decision.options[0].data.get("accept"):
            cost = re.findall(r"\{([^}]+)\}", price[1])
            if not self._spares({"action": "offer", "object": None, "cost": cost}):
                return not data["accept"]
        return super()._offer(data)

    def _payment(self, data):
        return -data.get("life", 0)

    def _wants(self):
        """What it wants mana for: (the action, its cost), for its commander or for copies of it."""
        state = self.game.state

        def cast(obj, cost):
            return {"action": "cast", "object": obj.id, "face": 0, "player": self.player}, cost
        for obj in self._home():
            face = obj.card.data["faces"][0]
            tax = 2 * state.players[self.player].commander_casts[obj.card.id] if obj.zone == "command" else 0
            yield cast(obj, self._cost_of(face, [*face["manaCost"]["symbols"], *([str(tax)] if tax else [])]))
        if self._prizes():
            for obj, _, cost, other in self._copiers():
                if other and cost is not None and (obj.zone != "battlefield" or not obj.tapped and obj.ready):
                    yield cast(obj, cost) if obj.zone != "battlefield" else ({"action": "activate", "object": obj.id, "player": self.player}, cost)

    def _way(self):
        """What it can cast now so that the mana from it pays for its commander, or a copy, this turn: cards in the order to cast them,
        and which of the things it wants that pays for. Nothing, if it can pay for one already."""
        if self.way is None:
            wants, pool, sources = [*self._wants()], self._pool(), self.game.sources
            self.way = [], None
            ready = next((action for action, cost in wants if self._plan(cost, pool, self._usable(action)) is not None), None)
            if ready:
                self.way = [], ready["object"]
            else:
                walkers = [obj for obj, seen in self._seen(self.player) if "Planeswalker" in seen["types"] and obj.card]
                makers = [(obj, adds) for obj in [*walkers, *self._held()] if (adds := self._mana_now(obj))]
                for action, cost in wants:
                    if path := self._through_mana(action, cost, [*pool], sources, makers):
                        self.way = path, action["object"]
                        break
        return self.way

    def _held(self):
        return [self.game.state.objects[id] for id in self.game.state.zone("hand", self.player)]

    def _mana_now(self, obj):
        """The choices of mana that this card in hand would make on the turn that it is cast, or this planeswalker when it is used."""
        face = obj.card.data["faces"][0]
        text = clean(face["oracleText"])
        if obj.zone == "battlefield":  # a planeswalker that it hasn't used this turn
            return roles.mana_made(found[1]) if obj.loyalty_turn != self.game.state.turn and (found := WALKS.search(text)) else []
        if "Creature" in face["types"] or "Land" in face["types"] or roles.COPIES.search(text) or "enters tapped" in text:
            return []
        return roles.ritual(face) or [mana for cost, adds, _, only in roles.mana_abilities(text) if not cost and not only and "{t}" in text for mana in adds]

    def _through_mana(self, action, cost, pool, sources, makers, most=3):
        for obj, adds in makers:
            first = {"action": "cast", "object": obj.id, "face": 0, "player": self.player}
            cost_of_it = [] if obj.zone == "battlefield" else self._cost_of(obj.card.data["faces"][0])
            plan = self._plan(cost_of_it, pool, self._usable(first, sources))
            if plan is None:
                continue
            gone, left = {step["ability"]["object"] for step in plan["steps"]}, [*pool]
            for step in plan["steps"]:
                for mana in step["spend"]:
                    left.remove(mana)
                left += step["mana"]
            for mana in plan["spend"]:
                left.remove(mana)
            others = {id: abilities for id, abilities in sources.items() if id not in gone}
            others[obj.id] = [{"object": obj.id, "adds": adds}]
            if self._plan(cost, left, self._usable(action, others)) is not None:
                return [obj]
            rest = most > 1 and self._through_mana(action, cost, left, others, [pair for pair in makers if pair[0] is not obj], most - 1)
            if rest:
                return [obj, *rest]
        return []

    def _all_sources(self):
        """What its permanents could make with all of them untapped, as their text says."""
        found = {}
        for obj, seen in self._seen(self.player):
            if not obj.card:
                continue
            text = clean(obj.printed["oracleText"])
            abilities = [{"object": obj.id, "adds": [[mana] for mana in makes]} for kind in seen["subtypes"]
                         if (makes := {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}.get(kind))]
            abilities += [{"object": obj.id, "adds": adds, **({"cost": cost} if cost else {})} for cost, adds, _, only in roles.mana_abilities(text)
                          if not only and "from your hand" not in text]
            if more := roles.extra_mana(text):
                abilities = [{"object": obj.id, "adds": more}]
            if abilities:
                found[obj.id] = abilities
        return {**{id: abilities for id, abilities in self.game.sources.items() if id not in found}, **found}

    # --- Copies ---

    def _copies(self, text):
        """Whether these words could copy its commander now."""
        found = roles.COPIES.search(text)
        return bool(found) and self._left() >= COPIES_LEFT and any((not found[1] or obj.mana_value <= int(found[1]))
                                   and not ("target" in found[0] and "shroud" in self.game.look(obj)["keywords"]) for obj in self._prizes())

    def _copiers(self):
        """(object, the words that copy, what they cost in mana, whether the rest of the cost can be paid), for each way to copy its commander that
        it has: cards in hand, those in its graveyard with flashback, and abilities in play. One without a cost triggers by itself."""
        state, hand = self.game.state, self.game.state.zone("hand", self.player)

        def payable(words, obj):
            return (not re.search(r"discard (?:a|another) card", words) or any(id != obj.id for id in hand)) \
                and (not re.search(r"sacrifice (?:a|another) creature", words) or any(
                    o.id != obj.id and not (o.card and o.card.commander) for o, _ in self._creatures(self.player)))
        for id in [*hand, *state.zone("graveyard", self.player)]:
            obj = state.objects[id]
            face = obj.card.data["faces"][0]
            text = clean(face["oracleText"])
            if not self._copies(text):
                continue
            costs = " ".join(re.findall(r"as an additional cost [^.]*", text))
            if obj.zone == "hand":
                yield obj, text, self._cost_of(face), payable(costs, obj)
            elif found := re.search(r"(?:^|\n)flashback ((?:\{[^}]+\})+)", text):
                yield obj, text, self._cost_of(face, re.findall(r"\{([^}]+)\}", found[1].upper())), payable(costs, obj)
        for obj, _ in self._seen(self.player):
            if not obj.card or obj.card.commander or obj.copies:
                continue
            for line in clean(obj.printed["oracleText"]).split("\n"):
                if not self._copies(line) or roles.ENTERS_AS.search(line) or roles.ENTERS.match(line):
                    continue
                before, colon, _ = line.partition(":")
                if colon and '"' not in before:
                    yield obj, line, self._cost_of({"manaCost": None}, [s.upper() for s in re.findall(r"\{([^}]+)\}", before) if s != "t"]), payable(before, obj)
                elif re.match(r"(?:[\w' ]+ — )?(?:whenever|at) ", line):
                    yield obj, line, None, True

    def _can_copy_again(self):
        """Whether it could copy its commander this turn or next turn, with all of its mana."""
        sources = self._all_sources()
        return any(other and (cost is None or self._plan(cost, [], sources) is not None) for _, _, cost, other in self._copiers())

    def _words(self, obj):
        """What a spell or ability on the stack does."""
        if obj.card:
            return clean(obj.printed["oracleText"])
        id, state = obj.ability.get("source"), self.game.state
        source = state.objects.get(id) or state.gone.get(id)
        lines = clean(source.printed["oracleText"]).split("\n") if source and source.card else []
        return "\n".join(line for line in lines if (":" in line) != ("event" in obj.ability))

    def _makes_a_copy(self, obj):
        """Whether this is its own spell or ability that is copying its commander."""
        aimed = {target.get("object") for target in obj.choices.get("targets", [])}
        return obj.controller == self.player and bool(roles.COPIES.search(self._words(obj))) and any(boss.id in aimed for boss in self._prizes())

    def _worth_doubling(self, text, obj):
        """Whether these words copy spells or abilities, and this is one to copy: one that is copying its commander, or what its
        commander does as it enters."""
        found = roles.DOUBLES.search(text)
        if not found or obj.controller != self.player or obj.id == (self.game.resolving or {}).get("object"):
            return False
        if obj.card:
            kinds = [kind.lower() for kind in obj.printed["types"]]
            return ("instant" in kinds or "sorcery" in kinds) and self._makes_a_copy(obj) and any(kind in found[1] for kind in kinds)
        if not ("triggered" if "event" in obj.ability else "activated") in found[1]:
            return False
        return self._is_its_entering(obj) and self._left() >= COPIES_LEFT or self._makes_a_copy(obj)

    def _is_its_entering(self, obj):
        """Whether this ability on the stack is what its commander does as it enters."""
        face = self._face()
        return bool(obj.ability and "event" in obj.ability and face and roles.ENTERS.search(clean(face["oracleText"]))
                    and obj.ability["ability"].startswith(card_key(face["name"]) + "-"))

    def _left(self):
        """About how many cards its library will have once those of its own on the stack have taken theirs."""
        stack = [self.game.state.objects[id] for id in self.game.state.zone("stack")]
        return self._library() - TAKES * sum(obj.controller == self.player and self._is_its_entering(obj) for obj in stack)

    def _to_double(self, text):
        state = self.game.state
        return {id for id in state.zone("stack") if self._worth_doubling(text, state.objects[id])}

    # --- What it does ---

    def _priority(self, data):
        state = self.game.state
        if self.paying and self._key(data) == self.paying:
            return (99,)
        if data["action"] == "cast" and state.zone("stack"):
            top = state.objects[state.zone("stack")[-1]]
            if top.controller == self.player:
                able = self._worth_doubling(self._does(data), top) and not (data.get("pay-with") and self._costs_its_commander(data))
                return (5.5, not data.get("pay-with")) if able else NEVER
        if data["action"] == "cast" and (AWAY.search(self._does(data)) and self._misfires(self._does(data)) or self._draws_too_much(data)
                                         or self._costs_mana(self._does(data))):
            return NEVER
        if data["action"] in ("cast", "activate") and not self._is_the_plan(data) and (not self._spares(data) or self._decks_itself(self._does(data))):
            return NEVER
        return super()._priority(data)

    def _decks_itself(self, text):
        """Whether these words would draw so much that it soon has no library."""
        if not re.search(r"(?<!opponent )(?<!player )\bdraws? ", text):
            return False
        many = roles.cards_drawn(text)
        if re.search(r"draws? cards equal to|combat damage to a player[^.]*, draw that many cards", text):
            many = max((max(seen["power"], seen["toughness"]) for _, seen in self._creatures(self.player)), default=0)
        return self._left() - many < THIN

    def _costs_mana(self, text):
        """Whether all that it could sacrifice for this makes mana, which it needs for its commander first."""
        if not self._home() or not re.search(r"as an additional cost [^.]*sacrifice a creature", text):
            return False
        others = [o for o, _ in self._creatures(self.player) if o.card and not o.card.commander]
        return bool(others) and all(any(roles.mana_abilities(o.printed["oracleText"])) for o in others)

    def _draws_too_much(self, data):
        """Whether this is a creature that it can do without, as its own permanents draw for each, and its library is nearly gone."""
        obj = self.game.state.objects[data["object"]]
        if obj.card.commander or "Creature" not in obj.card.data["faces"][data["face"]]["types"]:
            return False
        engines = sum(bool(o.card and DRAWS.search(clean(o.printed["oracleText"]))) for o, _ in self._seen(self.player))
        waiting = sum("Creature" in o.printed["types"] for id in self.game.state.zone("stack") if (o := self.game.state.objects[id]).card and o.controller == self.player)
        return bool(engines) and self._left() - engines * (waiting + 1) < THIN

    def _is_the_plan(self, data):
        """Whether this casts its commander, makes mana for that, or copies it. Only that is worth mana that can be made once."""
        score = self._plan_score(data)
        return score is not None and score > 0 and score != self.order["transform"]

    def _plan_score(self, data):
        """What matters most to this deck, or None for anything else."""
        obj, text, order = self.game.state.objects[data["object"]], self._does(data), self.order
        if data["action"] == "activate":
            if re.match(r"transform ", text):
                if obj in self._prizes():
                    return order["transform"] if self._should_transform(data) else -1
                return -1 if obj.copies or obj.card.token or obj.card.commander else None  # a copy is gone by the end of the turn
            if roles.COPIES.search(text):
                return order["copies"] if self._copies(text) else -1
            return order["mana-now"] if "loyalty" in data and text.startswith("add ") and obj in self._way()[0][:1] else None
        face = obj.card.data["faces"][data["face"]]
        spell = bool({"Instant", "Sorcery"} & set(face["types"]))
        if data.get("face-down"):
            return None
        if obj.card.commander:
            return order["commander"]
        if obj in self._way()[0][:1]:
            return order["mana-now"]
        if roles.ritual(face) or roles.DOUBLES.search(text):
            return 0
        if roles.COPIES.search(text):
            if not self._prizes():
                return None if self._turned() and not spell else 0
            if data.get("paid") == "blitz" and not self._pays_after(data, text):
                return 0
            return order["copies"] if self._copies(text) else 0
        if roles.HAND_MANA.search(text) and not self._turned():
            return 0  # its mana is worth more than the creature
        if roles.BRINGS.search(text):
            away = [boss.id for boss in self._home() if boss.zone == "command"]
            return None if self._turned() else order["brings"] if away and self._way()[1] not in away else 0
        return None

    def _pays_after(self, data, text):
        """Whether it could also use the ability of something that stays for only this turn."""
        costs = [[s.upper() for s in re.findall(r"\{([^}]+)\}", line.split(":")[0]) if s != "t"] for line in text.split("\n")
                 if roles.COPIES.search(line) and ":" in line]
        spare = len(self.game.state.zone("hand", self.player)) > 1 or "discard a card" not in text
        return spare and any(self._plan([*data["cost"], *cost], self._pool(), self._usable(data)) is not None for cost in costs)

    def _should_transform(self, data):
        """Before combat, once no copy can be made. Life pays for it only while enough is left."""
        if not self._before_combat() or self._can_copy_again():
            return False
        life = 2 * sum(s.endswith("/P") for s in data.get("cost", []))
        return self._life() - life > SPARE_LIFE or self._plan(data["cost"], self._pool(), self._usable(data, once=False)) is not None

    def _cast_score(self, data):
        score = self._plan_score(data)
        if score is not None:
            return score
        obj = self.game.state.objects[data["object"]]
        adds = self._toward(obj.card.data) if data["face"] == 0 and not data.get("face-down") else 0
        if adds and self._sources() < PLENTY and self._mana(data) <= 4:
            return self.order["ramp"] + min(adds, 3) / 100
        return super()._cast_score(data)

    def _ability_score(self, data):
        score = self._plan_score(data)
        if score is None:
            return super()._ability_score(data)
        return -1 if (data["object"], data.get("ability")) in self.used else score

    def _land_score(self, data):
        """From the third land on, first one that makes a color of which its commander needs more than its lands make."""
        mine, boss = self._lands_in_play(), self._face()
        makes = self._card(data["object"]).data.get("producedMana") or []
        needs = boss["manaCost"]["symbols"] if boss else []
        short = [c for c in makes if sum(c in (obj.card.data.get("producedMana") or []) for obj in mine) < needs.count(c)]
        return len(mine) >= 2 and bool(short), *super()._land_score(data)

    def _at_the_end(self, data):
        """Nothing that its plan needs on its own turn."""
        return NEVER if self._plan_score(data) is not None else super()._at_the_end(data)

    def _in_combat(self, data):
        return -1 if data["action"] == "cast" and self._plan_score(data) is not None else super()._in_combat(data)

    def _cast(self, data):
        """What its commander's trigger lets it cast. Copies are cast last, so that they resolve before anything else can go wrong."""
        if data["action"] != "cast":
            return 1
        obj = self.game.state.objects[data["object"]]
        face, text = obj.card.data["faces"][data["face"]], self._does(data)
        spell = bool({"Instant", "Sorcery"} & set(face["types"]))
        if data.get("pay-with") and self._costs_its_commander(data):
            return 0
        if spell and roles.COPIES.search(text):
            return 1.5 if self._copies(text) else 0
        if spell and roles.DOUBLES.search(text):
            return 1.2 if self._to_double(text) else 0
        if self._harms_itself(face, text, spell) or CASTING.search(text) and "whenever a player" in text or not self._survives_casting(obj, face) \
                or self._draws_too_much(data):
            return 0
        plays = [clean(play["text"]) for play in data.get("plays") or [] if play.get("modes") and play.get("text")]
        return 0 if spell and plays and all(map(self._misfires, plays)) else super()._cast(data)

    def _survives_casting(self, obj, face):
        """Whether it lives through what is in play that hurts whoever casts a spell, with what it has on the stack already."""
        state, toll = self.game.state, 0
        own = [o for id in state.zone("stack") if (o := state.objects[id]).card and o.controller == self.player]
        spells = [({*o.printed["types"]}, o.mana_value) for o in own] + [({*face["types"]}, obj.mana_value)]
        for source, seen in self._seen():
            found = CASTING.search(clean(source.printed["oracleText"])) if source.card else None
            if not found or found[1] == "an opponent" and seen["controller"] == self.player:
                continue
            most, amount = re.search(r"mana value (\d+) or less", found[3]), re.search(r"(?:deals?|loses?) (\d+)", found[3])
            before = state.players[self.player].spells - len(own)
            for n, (types, value) in enumerate(spells, 1):
                if found[2] == "noncreature " and "Creature" in types or most and value > int(most[1]):
                    continue
                toll += max(before, 0) + n if "cast this turn" in found[3] else int(amount[1]) if amount else seen["power"] or 0
        return not toll or self._life() - toll > SPARE_LIFE

    def _harms_itself(self, face, text, spell):
        """Whether casting this for nothing would do its own side more harm than good. X is 0."""
        found, now = roles.roles(face), text if spell else "\n".join(line for line in text.split("\n") if roles.ENTERS.match(line))
        if spell and "X" in (face["manaCost"] or {"symbols": []})["symbols"]:
            return True
        if any(self._life() - int(n) <= SPARE_LIFE for n in re.findall(r"you lose (\d+) life", now)):
            return True
        if "you may draw" not in now and self._decks_itself(now):
            return True
        if "wipe" in roles._roles(now, ("Sorcery",)):
            mine, lost = self._wiped(now)
            return max(lost.values(), default=0) <= mine
        if "Aura" in face["subtypes"] and "enchant creature" in text:
            return roles.aim(text) < 0 and not self._best_harm(text) or roles.aim(text) > 0 and not self._creatures(self.player)
        return self._misfires(now)

    def _misfires(self, now):
        """Whether these words must hit a target, and its own side has the most to lose by it."""
        stack = [self.game.state.objects[id] for id in self.game.state.zone("stack")]
        if re.search(r"return target spell", now):
            return not any(obj.card and obj.controller != self.player for obj in stack)
        if roles.aim(now) >= 0 and not AWAY.search(now) or "•" in now or re.search(r"up to \w+ (?:other )?target|any target|target (?:player|opponent|spell)", now):
            return False
        mine = theirs = 0  # each thing that it must target, on whichever side has one
        for kind in re.findall(r"target (?:non\w+ )*(artifact|creature|enchantment|land|planeswalker|permanent)", now):
            able = [(seen["controller"] == self.player, self.worth(obj, seen)) for obj, seen in self._seen() if kind == "permanent" or kind.title() in seen["types"]]
            others = [worth for own, worth in able if not own]
            theirs += max(others, default=0)
            mine += 0 if others else min((worth for own, worth in able if own), default=0)
        return mine >= theirs and mine > 0 or bool(AWAY.search(now)) and not theirs

    # --- What it chooses ---

    def _target(self, data):
        if data.get("done"):
            return 0
        prizes, stack = {boss.id for boss in self._prizes()}, self.game.state.zone("stack")
        if doubled := self._to_double(self.text):
            return 100 if data.get("object") in doubled else -50
        again = self.decision.prompt.startswith("New target for ") and bool(stack) and self._makes_a_copy(self.game.state.objects[stack[-1]])
        if again or roles.COPIES.search(self.text):
            obj = self.game.state.objects.get(data.get("object"))
            return (100 if self._left() >= COPIES_LEFT else -99) if data.get("object") in prizes else -50 - (self.worth(obj) / 100 if obj else 0)
        obj = self.game.state.objects.get(data.get("object"))
        if obj and obj.zone == "battlefield" and AWAY.search(self.text) and obj.id not in self.saving:
            return self.worth(obj) * (-1 if self.game.look(obj)["controller"] == self.player else 1)
        return super()._target(data)

    def _modes(self, data):
        text = clean(data.get("text") or "")
        if not self.saving and roles.DOUBLES.search(text) and self._to_double(text):
            return 50 - len(data.get("modes", [])), False
        gain, counters = super()._modes(data)
        return gain - 50 * self._misfires(text), counters

    def _copy(self, data):
        """Its commander, or nothing."""
        return 2 if data.get("copy") in {boss.id for boss in self._prizes()} else data.get("copy") == "none"

    def _keep_legend(self, data):
        obj = self.game.state.objects[data["object"]]
        return obj.card.commander, not obj.card.token

    def _needed(self, obj):
        """Whether its plan needs this card."""
        if not obj.card or obj.card.owner != self.player or self._turned():
            return False
        text = clean(obj.printed["oracleText"])
        copies = roles.COPIES.search(text) and not (obj.zone == "battlefield" and roles.ENTERS_AS.search(text))
        return bool(copies or roles.BRINGS.search(text) or obj.zone == "hand" and self._home() and not is_land(obj.card.data) and self._toward(obj.card.data))

    def _cost(self, data):
        """Never its commander, if anything else will do, and what its plan needs only after the rest."""
        obj = self.game.state.objects.get(data.get("object"))
        if obj is None:
            return super()._cost(data)
        land = obj.zone == "hand" and is_land(obj.card.data) and len(self._lands_in_play()) < SETTLED
        return super()._cost(data) - 1000 * bool(obj.card and obj.card.commander) - 20 * (land or self._needed(obj))

    def _discard(self, data):
        obj = self.game.state.objects[data["object"]]
        return (0.5, -self.worth(obj)) if self._needed(obj) else super()._discard(data)

    # --- Its first hand ---

    def _mulligan(self, data):
        """Two or three lands and some ramp, that make between 4 and 6 mana for its commander together."""
        hand = [card.data for card in self._hand()]
        return data["keep"] == (data["taken"] >= LAST_MULLIGAN or not self._off(hand))

    def _off(self, hand):
        """How far this hand is from that."""
        def outside(value, least, most):
            return max(least - value, value - most, 0)
        lands, ramp = sum(map(is_land, hand)), [self._toward(card) for card in hand if not is_land(card)]
        return 2 * outside(lands, *LANDS) + outside(lands + sum(ramp), *MANA) + 2 * (not any(ramp))

    def _bottom(self, data):
        """What the hand does best without, and then what is dearest, with lands and ramp last."""
        card, hand = self.game.state.objects[data["object"]].card.data, [card.data for card in self._hand()]
        left = [other for other in hand if other is not card]
        left += [card] * (sum(other is card for other in hand) - 1)
        return -self._off(left), not self._toward(card), card["manaValue"]

    # --- How it attacks ---

    def _through(self, boss, p):
        """How much damage it would do to this player if everything that could block it did."""
        seen = self._look(boss)
        stops = [self.game.look(g)["toughness"] - g.damage for g, _ in self._creatures(p) if self._can_block(g, boss)]
        return max(seen["power"] - sum(stops), 0) if "trample" in seen["keywords"] else 0 if stops else seen["power"]

    def _poisons(self, boss):
        return bool(POISONS.search(clean(boss.printed["oracleText"])))

    def _finishes(self, boss, p):
        return super()._finishes(boss, p) or self._poisons(boss) and self._through(boss, p) >= DEADLY - self.game.state.players[p].poison

    def _plan_attacks(self, options):
        """Poison goes where it kills, or else where the blockers stop the least. Before that its commander takes no risk while it can be copied."""
        plan, state = super()._plan_attacks(options), self.game.state
        for boss in self._bosses():
            at = sorted({o["defender"] for o in options if o["object"] == boss.id and "attacked" not in o and not o.get("cost")})
            kills = [p for p in at if self._finishes(boss, p)]
            if kills:
                plan[boss.id] = {"defender": max(kills, key=self._danger)}
            elif self._poisons(boss):
                best = max(at, key=lambda p: (self._through(boss, p), state.players[p].poison, self._danger(p)), default=None)
                if best is not None and self._through(boss, best):
                    plan[boss.id] = {"defender": best}
                    plan = self._keep_some_home(plan, {id: state.objects[id] for id in plan}, {id: self._look(state.objects[id]) for id in plan})
            elif boss.id in plan and boss in self._prizes() and self._can_copy_again():
                free = [p for p in at if not self._could_die(boss, p)]
                if plan[boss.id]["defender"] not in free:
                    plan.pop(boss.id)
                    if free:
                        plan[boss.id] = {"defender": max(free, key=lambda p: self._rank_target(self._through(boss, p), p))}
        return self._leave_cards(plan)

    def _leave_cards(self, plan):
        """No more attackers than it has cards to draw, if it must draw one for each that hits, unless they win the game."""
        draws, objects = sum(bool(o.card and HITS.search(clean(o.printed["oracleText"]))) for o, _ in self._seen(self.player)), self.game.state.objects
        most = max(self._library() - 2, 0) // draws if draws else len(plan)
        if self._library() < sum(bool(o.card and ATTACKING.search(clean(o.printed["oracleText"]))) for o, _ in self._seen(self.player)):
            return {}  # it would lose before any damage
        wins = len(self._opponents()) == 1 and any(boss.id in plan and self._finishes(boss, plan[boss.id]["defender"]) for boss in self._bosses())
        if len(plan) <= most or wins:
            return plan
        best = sorted(plan, key=lambda id: (bool(objects[id].card and objects[id].card.commander), self._look(objects[id])["power"]), reverse=True)
        return {id: plan[id] for id in best[:most]}

    def _could_die(self, boss, p):
        """Whether the creatures of this player could kill it together."""
        able = [g for g, _ in self._creatures(p) if self._can_block(g, boss)]
        return bool(able) and self._beats(able, boss)


STYLES = {"aggro": Aggro, "control": Control, "value": Value, "big-spells": BigSpells, "tribal": Tribal, "punisher": Punisher,
          "copy-commander": CopyCommander}


def bot_for(deck, game, player, labels=None, **options):
    """The bot for the style this deck's file names, or the one that plays for value."""
    name = deck.get("playstyle", "value")
    if name not in STYLES:
        raise ValueError(f"No playstyle is called {name!r}. There are {', '.join(sorted(STYLES))}.")
    return STYLES[name](game, player, labels, **options)
