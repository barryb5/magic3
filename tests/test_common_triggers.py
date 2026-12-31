"""Common things that triggers wait for, and conditions about the turn, one wording of each kind."""
from magic3.engine import combat
from tests.test_engine import run
from tests.test_text_keywords import Keywords

GAIN = "you gain 1 life."


class Events(Keywords):
    def waits(self, event, *, types="Enchantment", players=2, **details):
        """A Tester that gains 1 life whenever this happens, controlled by player 0."""
        text = f"{event}, {GAIN}"
        self.assertEqual(self.problems(text, types, **details), [], text)
        tester = self.permanent(text, types, **details)
        if players > 2:
            self.new_game(players, tester=self.cards["tester"])
            tester = self.put("tester")
        return tester

    def problems(self, text, types="Enchantment", **details):
        from tests.test_parser import parse
        return parse(text, types, **details).problems

    def gains(self, many, *lines, choices=()):
        """How much life these lines lead to."""
        before = self.life()
        if lines:
            self.do(*lines, choices=choices)
        self.go()
        self.assertEqual(self.life() - before, many)

    def go(self):
        """Everything on the stack resolves. Triggers go there in any order."""
        self.auto(self.game.settle())
        while self.game.state.zone("stack"):
            self.auto(self.game.resolve_top())
            self.auto(self.game.settle())

    def auto(self, steps, first=None):
        """Makes this choice as soon as it is offered, and otherwise passes, or takes the first of the options."""
        try:
            decision = next(steps)
            while True:
                option = next((o for o in decision.options if first and first in o.label), None)
                first = None if option else first
                option = option or next((o for o in decision.options if o.label == "Pass"), decision.options[0])
                decision = steps.send(option.id)
        except StopIteration:
            self.assertIsNone(first)

    def cast_one(self, key, player=0, zone="hand", mana="GGG"):
        self.game.state.active = player
        self.put(key, player, zone)
        self.pool(mana, player)
        self.auto(self.game.priority(), "Cast")
        self.go()


class CardsTest(Events):
    def test_discard_one_or_more_cards_is_once(self):
        self.waits("Whenever you discard one or more cards")
        for _ in range(3):
            self.put("bear", zone="hand")
        self.gains(1, {"action": "discard", "player": 0, "count": 3})

    def test_an_opponent_discards_a_card(self):
        self.waits("Whenever an opponent discards a card")
        for player in (0, 1, 1):
            self.put("bear", player, "hand")
        self.gains(2, {"action": "discard", "player": 1, "count": 2})
        self.gains(0, {"action": "discard", "player": 0, "count": 1})

    def test_creature_cards_put_into_your_graveyard_from_anywhere(self):
        self.waits("Whenever one or more creature cards are put into your graveyard from anywhere")
        cards = [self.put("bear", zone="library") for _ in range(2)]
        self.gains(1, *[{"action": "move", "object": c.id, "to": "graveyard"} for c in cards])
        self.gains(0, {"action": "move", "object": self.put("forest", zone="library").id, "to": "graveyard"})

    def test_creature_cards_put_into_your_graveyard_from_your_library(self):
        self.waits("Whenever one or more creature cards are put into your graveyard from your library")
        self.gains(0, {"action": "move", "object": self.put("bear", zone="hand").id, "to": "graveyard"})
        self.gains(1, {"action": "move", "object": self.put("bear", zone="library").id, "to": "graveyard"})

    def test_mill_one_or_more_cards(self):
        self.waits("Whenever you mill one or more cards")
        self.gains(1, {"action": "mill", "player": 0, "count": 3})
        self.gains(0, {"action": "mill", "player": 1, "count": 3})

    def test_a_creature_card_leaves_your_graveyard(self):
        self.waits("Whenever a creature card leaves your graveyard")
        self.gains(1, {"action": "move", "object": self.put("bear", zone="graveyard").id, "to": "exile"})
        self.gains(0, {"action": "move", "object": self.put("forest", zone="graveyard").id, "to": "exile"})

    def test_you_play_a_land(self):
        self.waits("Whenever you play a land")
        self.put("forest", zone="hand")
        self.game.state.active = 0
        self.auto(self.game.priority(), "Play Forest")
        self.go()
        self.assertEqual(self.life(), 41)
        self.gains(0, {"action": "move", "object": self.put("forest", zone="hand").id, "to": "battlefield"})

    def test_cycle_or_discard_a_card(self):
        self.waits("Whenever you cycle or discard a card")
        self.put("bear", zone="hand")
        self.gains(1, {"action": "discard", "player": 0, "count": 1})


class SpellsTest(Events):
    def test_from_your_hand_from_your_graveyard_and_from_exile(self):
        for zone, others in (("your hand", "your graveyard"), ("your graveyard", "exile"), ("exile", "your hand")):
            self.waits(f"Whenever you cast a spell from {zone}")
            for origin, many in ((zone, 1), (others, 0)):
                spell = self.put("bear", zone="stack")
                spell.choices["from"] = origin.split()[-1]
                self.game.happened("cast", player=0, object=spell.id, card=spell.key, **{"from": spell.choices["from"]})
                self.game._react()
                before = self.life()
                run(self.game.settle())
                self.assertEqual(len(self.game.state.zone("stack")), 1 + many, (zone, origin))
                for id in self.game.state.zone("stack")[:]:
                    self.game.state.remove(self.game.state.objects[id])

    def test_the_real_game_says_where_a_spell_was_cast_from(self):
        self.waits("Whenever you cast a creature spell from your hand")
        self.cast_one("bear")
        self.assertEqual(self.life(), 41)

    def test_first_noncreature_spell_each_turn(self):
        self.waits("Whenever an opponent casts their first noncreature spell each turn")
        self.cast_one("bear", 1)
        self.assertEqual(self.life(), 40)
        for _ in range(2):
            self.cast_one("tester", 1)
        self.assertEqual(self.life(), 41)

    def test_another_spell_of_a_kind(self):
        self.waits("Whenever you cast another Bear spell")
        self.cast_one("bear")
        self.assertEqual(self.life(), 41)

    def test_of_the_chosen_type(self):
        tester = self.waits("Whenever you cast a creature spell of the chosen type")
        tester.kind = "Elf"
        self.cast_one("bear")
        self.assertEqual(self.life(), 40)
        tester.kind = "Bear"
        self.cast_one("bear")
        self.assertEqual(self.life(), 41)


class TokensTest(Events):
    LINE = {"action": "create-token", "player": 0, "count": 2, "name": "Elf", "types": ["Creature"], "subtypes": ["Elf"], "power": 1, "toughness": 1}

    def test_create_a_token(self):
        self.waits("Whenever you create a token")
        self.gains(2, self.LINE)
        self.gains(0, {**self.LINE, "player": 1})

    def test_create_one_or_more_tokens(self):
        self.waits("Whenever you create one or more creature tokens")
        self.gains(1, self.LINE)

    def test_put_counters_on_a_creature(self):
        self.waits("Whenever you put one or more +1/+1 counters on a creature you control")
        self.gains(1, {"action": "add-counters", "object": self.put("bear").id, "counters": {"+1/+1": 2}})
        self.gains(0, {"action": "add-counters", "object": self.put("bear", 1).id, "counters": {"+1/+1": 2}})


class DamageTest(Events):
    def hit(self, source, amount=2, **more):
        return {"action": "damage", "source": source.id, "amount": amount, **more}

    def test_deals_damage(self):
        for word in ("", "combat "):
            tester = self.waits(f"Whenever this creature deals {word}damage", types="Creature")
            self.gains(1, self.hit(tester, player=1, combat=True))
            self.gains(1, self.hit(tester, 1, object=self.put("bear").id, combat=True))
            self.gains(0 if word else 1, self.hit(tester, player=1))

    def test_a_source_deals_noncombat_damage_to_an_opponent(self):
        self.waits("Whenever a source you control deals noncombat damage to an opponent")
        bear = self.put("bear")
        self.gains(1, self.hit(bear, player=1))
        self.gains(0, self.hit(bear, player=1, combat=True))
        self.gains(0, self.hit(self.put("bear", 1), player=1))

    def test_a_creature_you_control_becomes_the_target(self):
        self.waits("Whenever a creature you control becomes the target of a spell or ability an opponent controls")
        for bear, by, many in ((self.put("bear"), 1, 1), (self.put("bear"), 0, 0), (self.put("bear", 1), 1, 0)):
            self.game.happened("become-target", object=bear.id, source=0, by=by)
            self.game._react()
            self.gains(many)


class AttackTest(Events):
    def test_attacks_a_player(self):
        self.waits("Whenever this creature attacks a player", types="Creature")
        self.attack()
        self.gains(1)

    def test_a_creature_attacks_you(self):
        self.waits("Whenever a creature attacks you")
        self.put("bear", 1)
        self.put("bear", 1)
        self.attack("Bear", "Bear", active=1)
        self.gains(2)

    def test_a_creature_attacks_one_of_your_opponents(self):
        self.waits("Whenever a creature attacks one of your opponents", players=3)
        self.put("bear", 1)
        self.attack("player 2", active=1)
        self.gains(1)
        self.game.state.permanents()[-1].tapped = False
        self.attack("player 0", active=1)
        self.gains(0)

    def test_equipped_creature_deals_combat_damage(self):
        tester = self.waits("Whenever equipped creature deals combat damage", types="Artifact", subtypes=["Equipment"])
        bear = self.put("bear")
        tester.host = {"object": bear.id}
        self.gains(1, {"action": "damage", "source": bear.id, "player": 1, "amount": 1, "combat": True})

    def test_a_nontoken_creature_is_put_into_your_graveyard(self):
        self.waits("Whenever a nontoken creature is put into your graveyard from the battlefield")
        self.gains(1, {"action": "destroy", "object": self.put("bear").id})
        self.gains(0, {"action": "destroy", "object": self.put("bear", 1).id})


class DeedsTest(Events):
    def test_shuffle_search_and_lose(self):
        self.waits("Whenever you shuffle your library")
        self.gains(1, {"action": "shuffle", "player": 0})
        self.waits("Whenever an opponent searches their library")
        self.gains(1, {"action": "search", "player": 1, "count": 1, "to": "hand", "types": ["Land"]}, choices=["Forest"])
        self.waits("Whenever a player loses the game", players=3)
        self.gains(1, {"action": "lose-game", "player": 1, "reason": "0 life"})

    def test_701_34_proliferate(self):
        self.waits("Whenever you proliferate")
        self.new_game(tester=self.cards["tester"], other=self.other("When this enchantment enters, proliferate."))
        self.put("tester")
        self.enter("other")
        self.go()
        self.assertEqual(self.life(), 41)

    def other(self, text):
        from tests.test_engine import card
        return card("Other", "Enchantment", "{G}", text)

    def test_activate_an_ability(self):
        self.waits("Whenever you activate an ability that isn't a mana ability")
        self.game.happened("activate", player=0, ability="clue", object=0, card="clue")
        self.game._react()
        self.gains(1)


class ConditionTest(Events):
    def upkeep(self):
        self.game.happened("begin-step", step="upkeep", player=0, nth=1)
        self.game._react()
        self.go()

    def upkeep_gains(self, many):
        before = self.life()
        self.upkeep()
        self.assertEqual(self.life() - before, many)

    def test_an_opponent_controls_more(self):
        for kind, key in (("lands", "forest"), ("creatures", "bear")):
            self.waits(f"At the beginning of your upkeep, if an opponent controls more {kind} than you")
            self.put(key, 1)
            self.upkeep_gains(1)
            self.put(key)
            self.upkeep_gains(0)

    def test_what_cant_be_kept_up_to_date_is_refused(self):
        self.assertTrue(self.problems("This creature gets +1/+1 as long as an opponent controls more creatures than you.", "Creature"))

    def test_you_didnt_cast_a_spell_this_turn(self):
        self.waits("At the beginning of your upkeep, if you didn't cast a spell this turn")
        self.upkeep_gains(1)
        self.cast_one("bear")
        self.upkeep_gains(0)

    def test_two_or_more_spells(self):
        self.waits("At the beginning of your upkeep, if you've cast two or more spells this turn")
        self.cast_one("bear")
        self.upkeep_gains(0)
        self.cast_one("bear")
        self.upkeep_gains(1)

    def test_it_had_a_counter_on_it(self):
        tester = self.waits("When this creature dies, if it had a +1/+1 counter on it", types="Creature")
        tester.counters["+1/+1"] = 1
        self.gains(1, {"action": "destroy", "object": tester.id})

    def test_greatest_power(self):
        self.waits("At the beginning of your upkeep, if you control the creature with the greatest power or tied for the greatest power")
        self.upkeep_gains(0)
        self.put("bear")
        self.put("bear", 1)
        self.upkeep_gains(1)

    def test_drew_two_or_more_cards(self):
        self.waits("At the beginning of your upkeep, if you drew two or more cards this turn")
        self.do({"action": "draw", "player": 0, "count": 1})
        self.upkeep_gains(0)
        self.do({"action": "draw", "player": 0, "count": 1})
        self.upkeep_gains(1)
