"""Six ways to play a deck. Each is the shared bot with its own priorities, and a deck's file names the one it wants."""
import re
from itertools import combinations

from ..engine.state import face_keywords
from ..parser.words import SUBTYPES
from ..report.pilot import in_colors, is_land, keeps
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


STYLES = {"aggro": Aggro, "control": Control, "value": Value, "big-spells": BigSpells, "tribal": Tribal, "punisher": Punisher}


def bot_for(deck, game, player, labels=None, **options):
    """The bot for the style this deck's file names, or the one that plays for value."""
    name = deck.get("playstyle", "value")
    if name not in STYLES:
        raise ValueError(f"No playstyle is called {name!r}. There are {', '.join(sorted(STYLES))}.")
    return STYLES[name](game, player, labels, **options)
