"""A bot that plays any seat. It develops its board, attacks and blocks, removes threats and protects what it has.

Every choice is scored from what a player could see: its own hand, the battlefield, the graveyards and the stack. It never
looks ahead, so it doesn't plan combos or bluff. Mana values are the common measure: a card that costs 5 is worth about 5.
"""
import re
from collections import Counter

from ..report.pilot import Pilot, is_land
from . import roles
from .roles import aim, amount, can_hit, cards_drawn, clean, line_of, modes

WORTH_IT = 4  # what removal, a counterspell or protection must gain
ENGINE = 3  # what a card that keeps drawing cards is worth on top of its cost
IN_VAIN = 2  # how many attacks in a row on a player may come to nothing before it leaves them alone for the turn
RECORD = 12  # the most that what a permanent has done so far adds to its worth
REACTIONS = {"counterspell", "protection", "redirect", "fog", "pump"}
NEVER = (-1,)
GIVES_UP = "sacrifice", "return", "exile", "discard", "destroy", "put on"  # words in a prompt that takes something away
TAKES = "battlefield", "to your hand", "graveyard"  # and in one that brings something back


class Bot(Pilot):
    """What every style shares. styles.py changes these numbers, and here and there how it chooses."""
    order = {"ramp": 8, "wipe": 7.5, "draw-engine": 7, "commander": 6.5, "removal": 6, "team-pump": 6, "extra-combat": 6, "creature": 5,
             "draw": 4.5, "haste": 4, "big": 4, "other": 4}  # what to cast first
    behind = 5  # how far behind on board it must be to wipe it
    damage = 10  # what an opponent's whole life total is worth, so damage matters more as it falls
    safe = 0.7  # the share of its life it lets one opponent's creatures threaten, as more could join them
    crowds = True  # whether it attacks past blockers that will kill a few
    holds = True  # whether it keeps mana for a reaction
    dear = 2  # how many times it casts its commander before other spells come first

    def __init__(self, game, player=0, labels=None, **options):
        super().__init__(game, labels or {}, player, **options)
        self.used = set()  # abilities activated this turn
        self.turn = None
        self.last = None  # the kind of its last decision
        self.text = ""  # what it is choosing modes and targets for
        self.aimed = []  # the objects it has just targeted, for dividing damage among them
        self.modal = False  # whether that is a mode it has just chosen
        self.saving = set()  # what its next protection is for
        self.also = set()  # and further blocks by creatures that can block several, as (creature, attacker)
        self.boost = 0  # how much its creatures will grow as they attack
        self.read, self.hurt, self.drew = 0, Counter(), Counter()  # how much of the log it has read, and what each permanent did to
        # or for each player, as (permanent, player) -> life lost or cards drawn
        self.fights = {}  # its attacks or blocks, planned together: creature -> whom or what

    def choose(self, decision):
        if self.turn != (now := self.game.state.turn):
            self.turn, self.used = now, set()
        self.decision, first = decision, decision.kind != self.last
        self.last = decision.kind
        if decision.kind in ("attack", "block") and "action" in decision.options[0].data:
            if first or decision.kind == "attack" and not self.fights:
                options = [o.data for o in decision.options if o.data["action"] != "done"]
                if decision.kind == "attack":
                    vain = {p for p in {o["defender"] for o in options} if self._in_vain(p)}
                    self.fights = self._plan_attacks([o for o in options if o["defender"] not in vain])
                else:
                    self.fights = self._plan_blocks(options)
        elif decision.kind == "priority":
            self.saving = set()
        elif decision.kind == "target":
            self.text = self._text_for(decision.prompt) or self.text
            if first:
                self.aimed = []
        picked = super().choose(decision)
        data = decision.options[picked].data or {}
        if decision.kind == "target" and "object" in data:
            self.aimed.append(data["object"])
        elif decision.kind == "divide" and "count" in data:
            self.aimed = self.aimed[1:]
        elif decision.kind == "cast" and data.get("action") == "cast":
            self.text, self.modal = self._does(data), False
        if decision.kind == "priority":
            self.text = self._does(data) if data["action"] in ("cast", "activate") else ""
            self.modal = False
            if data["action"] == "activate":
                self.used.add((data["object"], data.get("ability")))
        elif decision.kind == "modes":
            self.text, self.modal = clean(data.get("text") or self.text), True
        return picked

    # --- What it can see ---

    def _seen(self, controller=None):
        """(permanent, its characteristics) for one player, or for everyone."""
        found = ((obj, self.game.look(obj)) for obj in self.game.state.permanents())
        return [(obj, seen) for obj, seen in found if controller is None or seen["controller"] == controller]

    def _look(self, obj):
        """A creature's characteristics, as big as it is about to be."""
        seen = self.game.look(obj)
        if not self.boost or seen["controller"] != self.player or "Creature" not in seen["types"]:
            return seen
        return {**seen, "power": seen["power"] + self.boost, "toughness": seen["toughness"] + self.boost}

    def _opponents(self):
        return [p.id for p in self.game.state.players if p.id != self.player and not p.lost]

    def _roles(self, obj, face=None):
        return roles.roles(obj.printed if face is None else obj.card.data["faces"][face]) if obj.card else frozenset()

    def worth(self, obj, seen=None):
        """How much losing this permanent, or having this card or spell, matters."""
        if not obj.card:
            return 2
        face, engine, extra = obj.printed, ENGINE * ("draw-engine" in self._roles(obj)), 2 * obj.card.commander
        if obj.zone == "battlefield":
            seen = seen or self.game.look(obj)
            hurt, drew = self._record(obj, seen["controller"])
            extra += min(max(ENGINE * drew, engine) + hurt, max(RECORD, engine))
            if "Land" in seen["types"] and "Creature" not in seen["types"]:
                return 1.5
            size = (seen["power"] + seen["toughness"]) / 2 if "Creature" in seen["types"] else 0
            return max(seen["mana-value"], size, 0.5) + extra
        return 1.5 if "Land" in face["types"] else obj.mana_value + engine + extra

    def _record(self, obj, controller):
        """How much life this has cost its controller's opponents, and how many cards it has drawn its controller, each turn cycle."""
        log = self.game.log
        for event in log[self.read:]:
            if event["action"] == "damage" and event["combat"] and "player" in event:
                self.hurt[event["source"], event["player"]] += event["amount"]
            elif event["action"] == "lose-life" and "cause" in event:  # which damage that isn't combat damage leads to as well
                self.hurt[event["cause"], event["player"]] += event["amount"]
            elif event["action"] == "draw-card" and "cause" in event:
                self.drew[event["cause"], event["player"]] += 1
        self.read = len(log)
        state = self.game.state
        cycles = max((state.turn - (state.turn if obj.entered is None else obj.entered)) / max(sum(not p.lost for p in state.players), 1), 1)
        return sum(self.hurt[obj.id, p.id] for p in state.players if p.id != controller) / cycles, self.drew[obj.id, controller] / cycles

    def _board(self, player):
        return sum(self.worth(obj, seen) for obj, seen in self._seen(player) if "Land" not in seen["types"])

    def _creatures(self, player):
        return [(obj, seen) for obj, seen in self._seen(player) if "Creature" in seen["types"]]

    def _danger(self, player):
        """How much it would like this opponent weakened: a strong board, or little life left."""
        return self._board(player) + max(40 - self.game.state.players[player].life, 0) / 5

    # --- What a card would do now ---

    def _does(self, action):
        """The words of a spell or an activated ability."""
        obj = self.game.state.objects[action["object"]]
        if action["action"] == "cast":
            return clean(obj.card.data["faces"][action["face"]]["oracleText"])
        return line_of(obj.printed["oracleText"], action)

    def _text_for(self, prompt):
        """The words of what a target is being chosen for. Prompts name a spell, or an ability by its card's key and a number."""
        name, state = prompt.partition(" for ")[2], self.game.state
        if prompt.startswith("New target for "):  # the words that matter are those of what it turns away
            other = next((obj for id in state.zone("stack") if (obj := state.objects[id]).controller != self.player), None)
            source = other and (other if other.card else state.objects.get(other.ability.get("source")))
            return clean(source.printed["oracleText"]) if source and source.card else ""
        if self.modal or not name:
            return ""
        stack = [state.objects[id] for id in reversed(state.zone("stack"))]
        spell = next((obj for obj in stack if obj.card and obj.printed["name"] == name), None)
        if spell:
            return clean(spell.printed["oracleText"])
        if self.text and self.last != "target" and "target" in self.text:
            return self.text
        source = next((obj for obj in state.objects.values() if obj.card and obj.key == name.rpartition("-")[0]), None)
        lines = [line for line in clean(source.printed["oracleText"]).split("\n") if "target" in line] if source else []
        return lines[0] if len(lines) == 1 else "\n".join(line for line in lines if ":" not in line) or "\n".join(lines)

    def _in_reach(self, obj, seen, text):
        """Whether this could be targeted by an opponent's effect with these words, and would then go."""
        if not can_hit(text) & set(seen["types"]) or {"hexproof", "shroud"} & set(seen["keywords"]):
            return False
        damage = amount(text)
        if roles.FIGHTS.search(text):
            mine, look = max(self._creatures(self.player), key=lambda pair: pair[1]["power"], default=(None, {"power": 0}))
            damage = look["power"]
            if mine and re.search(r"\bfights? ", text) and self._beats([obj], mine) and self.worth(mine, look) >= self.worth(obj, seen):
                return False
        if isinstance(damage, int):
            if "Creature" not in seen["types"]:
                return True
            if seen["toughness"] - obj.damage > damage:
                return False
        return not ("indestructible" in seen["keywords"] and ("destroy" in text or " damage" in text))

    def _best_harm(self, text, among=None):
        found = [self.worth(obj, seen) for obj, seen in self._seen() if seen["controller"] != self.player
                 and self._in_reach(obj, seen, text) and (among is None or obj.id in among)]
        return max(found, default=0)

    def _wiped(self, text, x=None):
        """What a wipe would take from it, and from each opponent, in mana."""
        hit = {t for t in ("Creature", "Artifact", "Enchantment", "Planeswalker") if t.lower() in text} \
            or {"Creature", "Artifact", "Enchantment", "Planeswalker"}
        value = re.search(r"mana value (\d+|x) or less", text)
        shrink = re.search(r"gets? (?:twice )?-(?:\d+|x)/-(\d+|x)", text)

        def goes(obj, seen):
            if not hit & set(seen["types"]) or "Land" in seen["types"] or "indestructible" in seen["keywords"] and "destroy" in text:
                return False
            for found, size in ((value, seen["mana-value"]), (shrink, seen["toughness"] - obj.damage)):
                limit = found and (int(found[1]) if found[1].isdigit() else x)
                if limit is not None and size > limit * (1 + ("twice" in text)):
                    return False
            return True
        lost = {p: sum(self.worth(obj, seen) for obj, seen in self._seen(p) if goes(obj, seen)) for p in (self.player, *self._opponents())}
        mine = lost.pop(self.player)
        return 0 if "you don't control" in text or "your opponents control" in text else mine, lost

    def _wipe(self, text):
        """What a wipe would gain. Only one that spares its own side is worth it from ahead."""
        mine, lost = self._wiped(text)
        gain = max(lost.values(), default=0) - mine
        return gain if gain >= self.behind else 0

    def gain(self, text):
        """What these words would do for it now, in mana. The best of its modes, if it has them."""
        return max(self._gain(mode) for mode in modes(text))

    def _gain(self, text):
        found = roles._roles(text, ("Sorcery",))
        total = 0
        if "wipe" in found:
            total += self._wipe(text)
        if "removal" in found:
            if roles.SACRIFICES.search(text):
                total += max((min((self.worth(o, s) for o, s in self._creatures(p)), default=0) for p in self._opponents()), default=0)
            else:
                total += self._best_harm(text)
        if {"draw", "draw-engine"} & found:
            total += 1.5 * min(cards_drawn(text), 7) if self._library() > cards_drawn(text) + 5 else -99
        total += 3 * ("ramp" in found) + 4 * ("tutor" in found)
        if "recursion" in found:
            state = self.game.state
            total += min(max((self.worth(state.objects[id]) for id in state.zone("graveyard", self.player)), default=0), 5)
        if "additional combat" in text:
            total += self._again()
        elif "team-pump" in found and self._before_combat():
            ready = [seen["power"] for obj, seen in self._creatures(self.player) if not obj.tapped and (obj.ready or "haste" in seen["keywords"])]
            total += 2 * len(ready) if len(ready) > 1 or sum(ready) >= 4 else 0
        total += 2 * ("create " in text and "token" in text)
        total += 1.5 * ("counter on" in text and aim(text) >= 0 and bool(self._creatures(self.player)))
        total += 1 * ("damage to each opponent" in text or "each opponent loses" in text or "any target" in text)
        total += 0.5 * ("you gain" in text and "life" in text)
        if "pump" in found and self._creatures(self.player):
            total += 1
        return total

    def _again(self):
        """What another combat phase would be worth now."""
        fought = [seen["power"] for obj, seen in self._creatures(self.player) if obj.tapped and seen["power"] > 1]
        return sum(fought) if self.game.state.step == "main-2" and self.game.state.active == self.player else 0

    def _before_combat(self):
        return self.game.state.active == self.player and self.game.state.step == "main-1"

    # --- Priority ---

    def _priority(self, data):
        state = self.game.state
        if data["action"] == "pass":
            return (1,)
        if data.get("pay-with") and data["action"] == "cast" and self._costs_its_commander(data):
            return NEVER
        if state.zone("stack"):
            top = state.objects[state.zone("stack")[-1]]
            return (self._respond(data, top),) if top.controller != self.player else NEVER
        if state.active == self.player and state.step.startswith("main"):
            return self._main(data)
        if state.attacks and state.step in ("declare-attackers", "declare-blockers"):
            return (self._in_combat(data),)
        if state.step == "end" and state.turn_order(state.active)[1:2] == [self.player] and data["action"] in ("cast", "activate"):
            return self._at_the_end(data)
        return NEVER

    def _main(self, data):
        action = data["action"]
        if action == "play-land":
            return 10, *self._land_score(data)
        if action == "unlock":
            return 4.5, len(data["cost"])
        if action == "turn-face-up":  # once it is better than the 2/2 it is now, or what turning it does is
            up = self.game.state.objects[data["object"]].beneath
            size = sum((up.get(slot) or {}).get("value") or 0 for slot in ("power", "toughness")) / 2
            does = re.search(r"turned face up, ([^\n]+)", clean(up["oracleText"]))
            better = max(size, (up["manaCost"] or {"manaValue": 0})["manaValue"]) - 2 + (self.gain(does[1]) if does else 0)
            return (self.order["creature"], better) if better > 0 else NEVER
        if action == "cast":
            score = self._cast_score(data)
            if self.holds and 0 < score < self._reserve() and self._short_of_reaction(data):
                return NEVER
            return (score, self._mana(data), "Ramp" in self.labels.get(data["card"], [])) if score > 1 else NEVER
        if action == "activate":
            return (self._ability_score(data), self._mana(data))
        return NEVER

    def _costs_its_commander(self, data):
        """Whether the only creature it could sacrifice to cast this is its commander."""
        found = re.search(r"sacrifice an? (nontoken )?(white |blue |black |red |green )?creature", self._does(data))
        if not found:
            return False
        letter = {"white ": "W", "blue ": "U", "black ": "B", "red ": "R", "green ": "G"}.get(found[2])
        able = [obj for obj, seen in self._creatures(self.player) if (not letter or letter in seen["colors"]) and not (found[1] and not obj.card)]
        return bool(able) and all(obj.card and obj.card.commander for obj in able)

    def _reserve(self):
        """It would rather keep mana for a reaction than cast what scores less than this."""
        return self.order["removal"]

    def _mana(self, data):
        return sum(int(s) if str(s).isdigit() else s != "X" for s in data.get("cost", []) if not str(s).startswith(("life", "poison")))

    def _cast_score(self, data):
        obj = self.game.state.objects[data["object"]]
        face = obj.card.data["faces"][data["face"]]
        if data.get("face-down"):
            return 2  # a 2/2 for three is better than nothing
        text, found, types = clean(face["oracleText"]), self._roles(obj, data["face"]), set(face["types"])
        if "X" in data.get("cost", []) and self.unused_mana() - self._mana(data) < 2:
            return 0
        if types & {"Instant", "Sorcery"}:
            return self._spell_score(text, found, types)
        mine = self._seen(self.player)
        if "Legendary" in face["supertypes"] and any(seen["name"] == face["name"] for _, seen in mine):
            return 0
        if "Aura" in face["subtypes"]:
            helps = aim(text) > 0
            if helps and "enchant land" not in text and "enchant forest" not in text and "enchant player" not in text \
                    and not any(can_hit(text) & set(seen["types"]) for _, seen in mine):
                return 0
            if not helps:
                return self.order["removal"] if self._best_harm(text) >= WORTH_IT else 0
        if "wipe" in found and not types & {"Creature"} and not self.gain(text):
            return 2
        if "ramp" in found and "Land" not in types and self._sources() < 7 and self._mana(data) <= 4:
            return self.order["ramp"]
        if "draw-engine" in found:
            return self.order["draw-engine"]
        if obj.card.commander:  # unless it now costs much more than it is worth
            return self.order["commander"] if self.game.state.players[self.player].commander_casts[obj.card.id] < self.dear else 4.5
        if types & {"Creature", "Planeswalker"}:
            return self.order["creature"]
        return self.order["haste" if "have haste" in text or "gain haste" in text else "other"]

    def _sources(self):
        """Permanents that make mana."""
        return sum("Land" in seen["types"] or "ramp" in self._roles(obj) for obj, seen in self._seen(self.player))

    def _spell_score(self, text, found, types):
        """For an instant or sorcery in its own main phase."""
        if "wipe" in found:
            if gain := self._wipe(text):
                return self.order["wipe"]
            if not found - {"wipe", *REACTIONS}:
                return 0
        if found & REACTIONS and not found & {"team-pump", "removal", "draw", "ramp", "tutor"}:
            return 0
        if "ramp" in found and self._sources() < 7:
            return self.order["ramp"]
        gain = self.gain(text)
        if "removal" in found and not found & {"draw", "tutor", "ramp"}:
            return self.order["removal"] if gain >= WORTH_IT else 0
        if "team-pump" in found:
            return self.order["extra-combat" if "additional combat" in text else "team-pump"] if gain >= WORTH_IT else 0
        if "Instant" in types:
            return 0 if gain < 2 * WORTH_IT else 4  # it can wait for the end of an opponent's turn
        if not found:
            return self.order["big"] if "target creature" not in text or self._creatures(self.player) else 0  # something big, that no role describes
        return self.order["draw"] if gain > 1 else 0

    def _short_of_reaction(self, data):
        """Whether casting this would leave too little mana for a reaction it holds, with something in play worth protecting."""
        costs = [self._price(card) for card in self._hand()
                 if {"counterspell", "protection", "redirect"} & roles.roles(card.data["faces"][0]) and "Instant" in card.data["faces"][0]["types"]
                 and card.key != data["card"] and card.data["faces"][0]["manaCost"]]
        if not costs or max((self.worth(obj, seen) for obj, seen in self._seen(self.player)), default=0) < 5:
            return False
        return 0 <= self.unused_mana() - self._mana(data) < min(costs) <= self.unused_mana()

    def _price(self, card, power=0):
        """What a card in hand costs, where what it has in play makes it cheaper, or would with a creature of this power."""
        text, mine = clean(card.data["faces"][0]["oracleText"]), self._creatures(self.player)
        if "if you control a commander, you may cast this spell without paying" in text and any(obj.card and obj.card.commander for obj, _ in mine):
            return 0
        less = re.search(r"costs \{(\d)\} less to cast if you control a creature with power (\d)", text)
        helped = less and max([power, *(seen["power"] for _, seen in mine)]) >= int(less[2])
        return self._mana({"cost": card.data["faces"][0]["manaCost"]["symbols"]}) - (int(less[1]) if helped else 0)

    def _ability_score(self, data):
        """Each ability once a turn, so nothing goes round for ever."""
        if (data["object"], data.get("ability")) in self.used:
            return -1
        obj, text = self.game.state.objects[data["object"]], self._does(data)
        if "loyalty" in data:
            return 5 + self.gain(text) / 10 + (data["loyalty"] <= -6)
        if data.get("pay-with") or any(str(s).startswith("life") for s in data.get("cost", [])) and self._life() <= 10:
            return -1
        if obj.zone == "battlefield" and "land" in text and "onto the battlefield" in text:
            return 3
        if data.get("ability") == "equip":
            return 3.5 if not obj.host and self._creatures(self.player) else -1
        if re_level(text):
            return 2.5
        gain = self.gain(text) if text else 0
        if data.get("sacrifice") and gain < self.worth(obj) + 1:
            return -1
        return 3 if gain >= (WORTH_IT if "removal" in roles._roles(text, ("Sorcery",)) else 1.4) else -1

    def _library(self):
        return len(self.game.state.zone("library", self.player))

    def _life(self):
        return self.game.state.players[self.player].life

    def _at_the_end(self, data):
        """The end of the turn before its own, when its mana would go to waste."""
        if data["action"] == "activate":
            return (self._ability_score(data),)
        face = self.game.state.objects[data["object"]].card.data["faces"][data["face"]]
        text, found = clean(face["oracleText"]), roles.roles(face)
        if not {"Instant", "Sorcery"} & set(face["types"]):
            return 5, self._mana(data)
        if found & {"counterspell", "fog", "protection"} and not found & {"draw", "removal"}:
            return NEVER
        gain = self.gain(text)
        return (gain, self._mana(data)) if gain >= (WORTH_IT if "removal" in found else 1.4) else NEVER

    # --- Reacting ---

    def _respond(self, data, top):
        if data["action"] != "cast":
            return -1
        text, found = self._does(data), self._roles(self.game.state.objects[data["object"]], data["face"])
        lost, how = self._at_stake(top)
        stake = sum(map(self.worth, lost))
        if "counterspell" in found and top.card and (stake >= WORTH_IT or self.worth(top) > WORTH_IT):
            return 5
        if "protection" in found and stake >= WORTH_IT and self._shields(text, how):
            self.saving = {obj.id for obj in lost}
            return 6 - self._mana(data) / 10
        if "redirect" in found and stake >= WORTH_IT and (aimed := top.choices.get("targets", [])) and (len(aimed) == 1 or "single target" not in text):
            self.saving = {obj.id for obj in lost}
            return 5.5 - self._mana(data) / 10
        return -1

    def _at_stake(self, top):
        """What of its own an opponent's spell or ability would take, and the words that would do it."""
        if top.card:
            text = clean(top.printed["oracleText"])
        else:
            source = self.game.state.objects.get(top.ability.get("source"))
            text = clean(source.printed["oracleText"]) if source and source.card else ""
        found = roles._roles(text, ("Sorcery",))
        mine = {obj.id: (obj, seen) for obj, seen in self._seen(self.player)}
        if "wipe" in found and top.card:
            hit = {t for t in ("Creature", "Artifact", "Enchantment", "Planeswalker") if t.lower() in text} or {"Creature", "Artifact", "Enchantment"}
            lost = [(obj, seen) for obj, seen in mine.values() if hit & set(seen["types"])]
            return [obj for obj, seen in lost if not ("indestructible" in seen["keywords"] and "destroy" in text)], "all " + text
        aimed = [mine[t["object"]] for t in top.choices.get("targets", []) if t.get("object") in mine]
        return [obj for obj, seen in aimed if aim(text) < 0 and self._in_reach(obj, seen, text)], text

    def _shields(self, text, how):
        """Whether protection with these words stops an effect with those."""
        if "phase" in text and "out" in text:
            return True
        if (roles.RETURNS.search(text) or "indestructible" in text) and ("destroy" in how or " damage" in how) and "exile" not in how:
            return True
        return not how.startswith("all ") and any(word in text for word in ("hexproof", "protection from", "shroud"))

    def _in_combat(self, data):
        if data["action"] != "cast":
            return -1
        state = self.game.state
        obj = state.objects[data["object"]]
        text, found = self._does(data), self._roles(obj, data["face"])
        at_me = [obj for obj, attack in self._attackers() if attack.defender == self.player]
        blocked = state.step == "declare-blockers"
        coming = sum(self.game.look(a)["power"] for a in at_me if not (blocked and state.attacks[a.id].blocked))
        if "fog" in found and at_me:
            takes = "attacking creature" in text and sum(map(self.worth, at_me)) >= 2 * WORTH_IT
            return 6 if takes or coming >= self._life() and (blocked or "prevent" not in text) else -1
        if "removal" in found and "Instant" in obj.printed["types"]:
            if self._best_harm(text, {a.id for a in at_me}) >= WORTH_IT:
                return 5
        if blocked and found & {"protection", "pump"}:
            dying = [obj for obj in self._dying() if self.worth(obj) >= WORTH_IT]
            if dying and ("indestructible" in text or "phase" in text or "gets +" in text or "get +" in text):
                self.saving = {obj.id for obj in dying}
                return 5
        return -1

    def _attackers(self):
        """Each creature that is still attacking, and how. One that has left or phased out isn't (rule 506.4)."""
        attacks = self.game.state.attacks
        return [(obj, attacks[obj.id]) for obj in self.game.state.permanents() if obj.id in attacks]

    def _dying(self):
        """Its creatures that this combat will kill."""
        here = {obj.id: obj for obj in self.game.state.permanents()}
        for attacker, attack in self._attackers():
            blockers = [here[b] for b in attack.blockers if b in here]
            if self.game.look(attacker)["controller"] == self.player:
                if blockers and self._beats(blockers, attacker):
                    yield attacker
            else:
                yield from (b for b in blockers if self._beats([attacker], b) and self.game.look(b)["controller"] == self.player)

    # --- Combat ---

    def _beats(self, creatures, other):
        """Whether these together would kill the other in a fight."""
        seen = self._look(other)
        if "indestructible" in seen["keywords"]:
            return False
        each = [self._look(c) for c in creatures]
        if any("deathtouch" in s["keywords"] and s["power"] > 0 for s in each):
            return True
        return sum(max(s["power"], 0) * (1 + ("double-strike" in s["keywords"])) for s in each) >= seen["toughness"] - other.damage

    def _wins(self, one, other):
        """Whether this creature would kill the other and live, or at least live."""
        fast = {"first-strike", "double-strike"}
        first = fast & set(self._look(one)["keywords"]) and not fast & set(self._look(other)["keywords"]) and self._beats([one], other)
        return bool(first) or not self._beats([other], one)

    def _can_block(self, blocker, attacker):
        if blocker.tapped:
            return False
        flies = {"flying"} & set(self.game.look(attacker)["keywords"])
        words = clean(attacker.printed["oracleText"])
        return "can't be blocked" not in words.split("except")[0] and (
            not flies or bool({"flying", "reach"} & set(self.game.look(blocker)["keywords"])))

    def _plan_attacks(self, options):
        state = self.game.state
        mine = {o["object"]: state.objects[o["object"]] for o in options if not o.get("cost")}
        look = {id: self._look(obj) for id, obj in mine.items()}
        at = {}
        for o in options:
            if o["object"] in mine and "attacked" not in o:
                at.setdefault(o["defender"], []).append(o["object"])
        guards = {p: [obj for obj, _ in self._creatures(p) if not obj.tapped] for p in at}
        for p, able in sorted(at.items(), key=lambda pair: state.players[pair[0]].life):
            power = sorted((look[id]["power"] for id in able if any(self._can_block(g, mine[id]) for g in guards[p])), reverse=True)
            free = sum(look[id]["power"] for id in able if not any(self._can_block(g, mine[id]) for g in guards[p]))
            if free + sum(power[len(guards[p]):]) >= state.players[p].life:
                return {id: {"defender": p} for id in able if look[id]["power"] > 0}

        def good(id, p):
            obj = mine[id]
            if look[id]["power"] <= 0 or "ramp" in self._roles(obj) and look[id]["power"] <= 2:
                return False
            against = [g for g in guards[p] if self._can_block(g, obj)]
            return all(self._wins(obj, g) or self._beats([obj], g) and self.worth(g) >= self.worth(obj) for g in against)

        plan = {}
        while at:  # whoever is left is judged by the creatures that aren't already going elsewhere
            left = {p: [id for id in able if id not in plan] for p, able in at.items()}
            useful = {p: self._send(able, [id for id in able if good(id, p)], mine, look, guards[p], p) for p, able in left.items()}
            first = max(useful, key=lambda p: self._rank_target(sum(look[id]["power"] for id in useful[p]), p))
            plan.update({id: {"defender": first} for id in useful[first]})
            del at[first]
        for o in sorted((o for o in options if "attacked" in o and o["object"] in plan), key=lambda o: look[o["object"]]["power"]):
            walker = state.objects[o["attacked"]]
            sent = sum(look[id]["power"] for id, target in plan.items() if target.get("attacked") == walker.id)
            if "attacked" not in plan[o["object"]] and good(o["object"], o["defender"]) and sent < walker.counters["loyalty"]:
                plan[o["object"]] = {"defender": o["defender"], "attacked": walker.id}
        return self._keep_some_home(plan, mine, look)

    def _send(self, able, safe, mine, look, guards, player):
        """Which of the creatures that are able to should attack this player. The safe ones needn't fear any one blocker."""
        return safe or self.crowds * self._crowd(able, mine, look, guards, self.game.state.players[player].life)

    def _rank_target(self, power, player):
        """Whom to attack first, with this much power that could go there."""
        return power > 0, self._danger(player) + 20 * power / max(self.game.state.players[player].life, 1)

    def _crowd(self, able, mine, look, guards, life):
        """All of these, if the blockers can stop so few that the damage is worth more than what is lost."""
        able = [id for id in able if look[id]["power"] > 0 and not ("ramp" in self._roles(mine[id]) and look[id]["power"] <= 2)]
        beaten = sorted((id for id in able if any(self._can_block(g, mine[id]) and not self._wins(mine[id], g) for g in guards)),
                        key=lambda id: self.worth(mine[id], look[id]), reverse=True)[:len(guards)]
        damage = sum(look[id]["power"] for id in able if id not in beaten)
        return able if damage * self.damage / max(life, 5) > sum(self.worth(mine[id], look[id]) for id in beaten) else []

    def _in_vain(self, player):
        """Whether its last attacks on this player this turn came to nothing, as when all combat damage is prevented. If something
        gives another combat each time, that would never end, and it isn't noticed as a loop while an attacker grows."""
        log, start = self.game.log, len(self.game.log)
        while start and log[start - 1]["turn"] == self.game.state.turn:
            start -= 1
        vain, declaring, aimed = 0, False, set()
        for event in log[start:]:
            action = event["action"]
            if action == "attack":
                if not declaring:
                    declaring, aimed = True, set()
                if event["defender"] == player:
                    vain += not aimed
                    aimed.add(event.get("attacked"))
                continue
            declaring = False
            if action == "damage" and event["combat"] and event["by"] == self.player:
                useful = event["player"] == player if "player" in event else event["object"] in aimed
            else:
                useful = action == "draw-card" and event["player"] == self.player \
                    or action == "move" and event["player"] == player and event["from"] == "battlefield"
            if useful:
                vain = 0
        return vain >= IN_VAIN

    def _keep_some_home(self, plan, mine, look):
        """Takes attackers back until no opponent could kill it on the way back."""
        others = [[max(seen["power"], 0) for _, seen in self._creatures(p)] for p in self._opponents()]
        home = [obj for obj, _ in self._creatures(self.player) if not obj.tapped and obj.id not in plan]
        stays = len(home) + sum("vigilance" in look[id]["keywords"] for id in plan)

        def deadly(blockers):
            return any(sum(sorted(powers, reverse=True)[blockers:]) >= self.safe * self._life() for powers in others)
        for id in sorted((id for id in plan if "vigilance" not in look[id]["keywords"]), key=lambda id: look[id]["power"]):
            if not deadly(stays):
                break
            del plan[id]
            stays += 1
        return plan

    def _attack(self, data):
        if "action" not in data:  # something that enters attacking
            return self._danger(data["defender"]), "attacked" not in data
        if data["action"] == "done":
            return (1,)
        target = self.fights.get(data["object"])
        return (2,) if target and target["defender"] == data["defender"] and target.get("attacked") == data.get("attacked") else \
            (0, -self.worth(self.game.state.objects[data["object"]]))

    def _plan_blocks(self, options):
        state, plan = self.game.state, {}
        objects = {id: state.objects[id] for o in options for id in (o["object"], o["attacker"])}
        able = {}
        for o in options:
            if not o.get("cost"):
                able.setdefault(o["attacker"], []).append(o["object"])
        coming = [obj for obj, a in self._attackers() if a.defender == self.player and a.attacked is None]
        power = {a.id: max(self.game.look(a)["power"], 0) for a in coming}
        for id in sorted(able, key=lambda id: self.worth(objects[id]), reverse=True):
            attacker = objects[id]
            if "menace" in self.game.look(attacker)["keywords"]:
                continue

            def score(b):
                kills, lives = self._beats([objects[b]], attacker), self._wins(objects[b], attacker)
                fair = kills and self.worth(objects[b]) <= self.worth(attacker)
                return 3 if kills and lives else 2 if fair else 1 if lives and power.get(id) else 0
            free = [b for b in able[id] if b not in plan]
            best = max(free, key=lambda b: (score(b), -self.worth(objects[b])), default=None)
            if best is not None and score(best):
                plan[best] = id

        def left():
            total = 0
            for a in coming:
                blockers = [b for b, target in plan.items() if target == a.id]
                stopped = sum(self.game.look(objects[b])["toughness"] for b in blockers)
                total += power[a.id] if not blockers else max(power[a.id] - stopped, 0) if "trample" in self.game.look(a)["keywords"] else 0
            return total
        for a in sorted(coming, key=lambda a: (self._kills_as_commander(a, power[a.id]), power[a.id]), reverse=True):
            if a.id in plan.values() or not (left() >= self._life() or self._kills_as_commander(a, power[a.id])):
                continue
            free = [b for b in able.get(a.id, []) if b not in plan]
            need = 2 if "menace" in self.game.look(a)["keywords"] else 1
            if len(free) >= need:
                plan.update(dict.fromkeys(sorted(free, key=lambda b: self.worth(objects[b]))[:need], a.id))
        self.also = self._further_blocks(options, plan, objects, power)
        return plan

    def _further_blocks(self, options, plan, objects, power):
        """A creature that can block several takes on others that aren't blocked, the strongest first, while it would survive them all."""
        found, stopped = set(), set(plan.values())
        room = {o["object"]: o["blocks"] - 1 for o in options if o.get("blocks", 1) > 1 and o["object"] in plan and not o.get("cost")}
        for blocker, more in room.items():
            against = [objects[plan[blocker]]]
            able = [objects[o["attacker"]] for o in options if o["object"] == blocker and not o.get("cost") and o["attacker"] in power]
            for attacker in sorted(able, key=lambda a: power[a.id], reverse=True):
                if len(against) <= more and attacker.id not in stopped and "menace" not in self.game.look(attacker)["keywords"] \
                        and not self._beats([*against, attacker], objects[blocker]):
                    against.append(attacker)
                    stopped.add(attacker.id)
                    found.add((blocker, attacker.id))
        return found

    def _kills_as_commander(self, attacker, power):
        taken = self.game.state.players[self.player].commander_damage
        return bool(attacker.card and attacker.card.commander) and taken[attacker.card.id] + power >= 21

    def _block(self, data):
        if data["action"] == "done":
            return 1
        return 2 if self.fights.get(data["object"]) == data["attacker"] or (data["object"], data["attacker"]) in self.also else 0

    def _assign(self, data):
        return data.get("lethal", False), -data.get("amount", 0)

    # --- Targets, modes and the rest ---

    def _target(self, data):
        if data.get("done"):
            return 0
        helps = aim(self.text)
        fights = roles.FIGHTS.search(self.text)
        if "player" in data:
            p = data["player"]
            if p == self.player:
                return 5 if helps > 0 else -20
            if helps > 0:
                return -self._danger(p) if len(self._opponents()) > 1 else -1
            damage = amount(self.text)
            if isinstance(damage, int):
                return 100 if damage >= self.game.state.players[p].life else 1 + self._danger(p) / 100
            return 1 + self._danger(p)
        obj = self.game.state.objects.get(data.get("object"))
        if obj is None:
            return 0
        if obj.zone == "graveyard":
            theirs = obj.card.owner != self.player
            return -self.worth(obj) if (helps < 0) != theirs and "graveyard" in self.text and "exile" in self.text else self.worth(obj)
        mine = (self.game.look(obj)["controller"] if obj.zone == "battlefield" else obj.controller) == self.player
        if fights and obj.zone == "battlefield":
            seen = self.game.look(obj)
            return seen["power"] if mine else self.worth(obj, seen) if self._in_reach(obj, seen, self.text) else 0.1
        if obj.id in self.saving and helps >= 0:
            return 100 + self.worth(obj)
        if helps < 0 and not mine and obj.zone == "battlefield" and not self._in_reach(obj, self.game.look(obj), self.text) and can_hit(self.text):
            return self.worth(obj) / 10
        return self.worth(obj) * (1 if mine == (helps >= 0) else -1)

    def _modes(self, data):
        text = clean(data.get("text") or "")
        gain = self._gain(text)
        if self.game.state.zone("stack") and self.saving and (roles.SHIELDS.search(text) or roles.REDIRECTS.search(text)):
            gain += 10
        lost = sum(map(int, re.findall(r"you lose (\d+) life", text)))
        if lost and self._life() - lost < 8:
            gain -= 100 * lost
        return gain, "counter target" in text

    def _choose(self, data):
        prompt = self.decision.prompt.lower()
        gives = any(word in prompt for word in GIVES_UP) and not any(word in prompt for word in TAKES)
        if "object" not in data:
            return (0,)
        obj = self.game.state.objects[data["object"]]
        if gives and obj.zone == "battlefield" and "Land" in obj.printed["types"]:
            newest = max(self.game.state.zone("battlefield"))
            return 1, obj.id != newest, obj.tapped
        mine = (self.game.look(obj)["controller"] if obj.zone == "battlefield" else obj.card.owner if obj.card else obj.controller) == self.player
        return (self.worth(obj) * (-1 if gives and mine or not gives and not mine and obj.zone == "battlefield" else 1),)

    def _cost(self, data):
        return -self.worth(self.game.state.objects[data["object"]]) if "object" in data else 0

    def _copy(self, data):
        return self.worth(self.game.state.objects[data["copy"]]) if data.get("copy") in self.game.state.objects else 0

    def _search(self, data):
        """A land while it has few, and otherwise the best card it could cast before long."""
        if "object" not in data:
            return (-1,)
        obj, lands = self.game.state.objects[data["object"]], len(self._lands_in_play())
        if is_land(obj.card.data):
            short = lands + sum(is_land(card.data) for card in self._hand()) < 5
            return (20 if short else 0, *self._land_score({"object": obj.id, "face": 0}))
        return (self.worth(obj) - 2 * max(obj.mana_value - lands - 2, 0) + 0.1,)

    _dig = _search

    def _surveil(self, data):
        return self._scry(data)

    def _cast(self, data):
        """A spell it may cast for nothing."""
        if data["action"] != "cast":
            return 1
        obj = self.game.state.objects[data["object"]]
        face = obj.card.data["faces"][data["face"]]
        if "Land" in face["types"] or not {"Instant", "Sorcery"} & set(face["types"]):
            return 2 + self.worth(obj)
        if self.game.state.active == self.player and "attacking creatures" in clean(face["oracleText"]):
            return 0  # they are its own
        found = self._roles(obj, data["face"])
        if "wipe" in found and not self._wipe(clean(face["oracleText"])) or found <= {"counterspell", "removal"} and found and not self.gain(clean(face["oracleText"])):
            return 0
        return 2 + self.worth(obj)

    def _offer(self, data):
        prompt = self.decision.prompt.lower()
        if prompt.startswith("have that player "):  # it is someone else's loss
            return data.get("accept", False)
        costly = self._life() <= 8 and "life" in prompt and "gain" not in prompt or "sacrifice" in prompt \
            or "draw" in prompt and self._library() <= cards_drawn(prompt) + 5
        return data.get("accept", False) != costly

    def _command_zone(self, data):
        """Its commander goes back there, unless a trigger is about to return it to play."""
        state = self.game.state
        waiting = [trigger.get("about") for trigger in state.pending] + [(state.objects[id].ability or {}).get("about") for id in state.zone("stack")]
        gone = {obj.id for obj in state.objects.values() if obj.card and obj.card.commander and obj.card.owner == self.player
                and obj.zone in ("graveyard", "exile") and obj.printed["name"] in self.decision.prompt}
        return data["move"] != bool(gone & set(waiting))

    def _as_enters(self, data):
        return not data.get("life") or self._life() > 10, bool(data.get("life") or data.get("reveal"))

    def _value(self, data):
        """The number that most cards in play or in a graveyard have somewhere, or whether more of its own hand is odd or even."""
        value, state = data["value"], self.game.state
        if value in ("odd", "even"):
            return sum(card.data["manaValue"] % 2 == (value == "odd") for card in self._hand() if not is_land(card.data))
        shown = [(seen["mana-value"], seen["power"], seen["toughness"]) for _, seen in self._seen() if "Land" not in seen["types"]]
        shown += [(state.objects[id].mana_value,) for p in state.players for id in state.zone("graveyard", p.id)]
        return sum(value in numbers for numbers in shown)

    def _discard(self, data):
        """Lands it doesn't need, then what it can't cast for a long time, then the least of the rest."""
        obj, lands = self.game.state.objects[data["object"]], len(self._lands_in_play())
        if is_land(obj.card.data):
            return (9 if lands + sum(is_land(card.data) for card in self._hand()) > 6 else 0, 0)
        late = obj.mana_value - lands - 2
        return (1 + max(late, 0), -self.worth(obj))

    def _x(self, data):
        """As much as it can pay for, except that a wipe takes the X that gains most, and life isn't spent for nothing."""
        x, life = data["x"], "pay x life" in self.text
        if "wipe" in roles._roles(self.text, ("Sorcery",)):
            mine, lost = self._wiped(self.text, x)
            return sum(lost.values()) - mine - (x if x < self._life() - 3 else 99) * (0.5 if life else 0.01)
        if life:
            tough = [seen["toughness"] - obj.damage for obj, seen in self._seen() if seen["controller"] != self.player and "Creature" in seen["types"]]
            enough = (sum if "divided" in self.text else max)(tough or [0]) if "damage" in self.text and "creature" in self.text else x
            return -x if x > min(enough, self._life() // 3) else x
        return x

    def _divide(self, data):
        """Damage goes where it kills, and none is wasted."""
        state = self.game.state
        left = [self.game.look(state.objects[id])["toughness"] - state.objects[id].damage if id in state.objects else 1 for id in self.aimed]
        if "shares" in data:
            return sum(self.worth(state.objects[id]) for id, need, share in zip(self.aimed, left, data["shares"]) if share >= need), \
                -sum(max(share - need, 0) for need, share in zip(left, data["shares"]))
        return -abs(data["count"] - left[0]) if left else 0

    def _color(self, data):
        """Its commander's colors first, and of those the one its hand needs most."""
        wanted = [s for card in self._hand() for face in card.data["faces"] if face["manaCost"] for s in face["manaCost"]["symbols"]]
        color = data.get("color")
        return color in self.game.state.players[self.player].identity, sum(str(color) in str(s) for s in wanted)

    def _creature_type(self, data):
        """The most common type among the creatures it can see of its own."""
        kind = next((v for v in data.values() if isinstance(v, str)), "")
        cards = [face for card in self._hand() for face in card.data["faces"]] + [obj.printed for obj, _ in self._creatures(self.player)]
        return sum(kind.lower() in map(str.lower, face["subtypes"]) for face in cards)


def re_level(text):
    """Whether this levels up a Class."""
    return text.startswith("level ") and text[6:7].isdigit()
