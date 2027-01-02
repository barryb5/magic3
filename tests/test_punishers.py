"""Wordings of cards that punish what players do: losing life, drawing, casting, and keeping them from gaining any back."""
from magic3.bot.player import Bot
from tests.test_combat import attack, fight
from tests.test_common_triggers import Events
from tests.test_engine import card, names, run
from tests.test_parser import parse


class Punishers(Events):
    def start(self, text, types="Enchantment", players=2, **more):
        """A game with a Tester of player 0, and any other cards given by name."""
        details = {key: more.pop(key) for key in ("pt", "subtypes", "keywords", "supertypes") if key in more}
        if "Creature" in types:
            details.setdefault("pt", (2, 2))
        self.assertEqual(parse(text, types, **details).problems, [], text)
        self.new_game(players, tester=card("Tester", types, "{G}", text, **details), **more)
        return self.put("tester")

    def new_game(self, players=2, **extra):
        super().new_game(players, **extra)
        self.game.state.active = 0

    def loses(self, many, *lines, player=1, choices=()):
        before = self.life(player)
        if lines:
            self.do(*lines)
        self.answer(*choices)
        self.assertEqual(before - self.life(player), many)

    def answer(self, *choices):
        """Everything on the stack resolves. Each choice answers the next decision that offers it."""
        choices = list(choices)
        self.go_on(self.game.settle(), choices)
        while self.game.state.zone("stack"):
            self.go_on(self.game.resolve_top(), choices)
            self.go_on(self.game.settle(), choices)
        self.assertEqual(choices, [])

    def go_on(self, steps, choices):
        try:
            decision = next(steps)
            while True:
                option = next((o for o in decision.options if choices and choices[0] in o.label), None)
                if option:
                    choices.pop(0)
                else:
                    option = next((o for o in decision.options if o.label == "Pass"), decision.options[0])
                decision = steps.send(option.id)
        except StopIteration:
            pass

    def loss(self, player, amount=1):
        return {"action": "lose-life", "player": player, "amount": amount}

    def draw(self, player, count=1):
        return {"action": "draw", "player": player, "count": count}

    def begin(self, step, player):
        self.game.state.active, self.game.state.step = player, step
        self.game.happened("begin-step", step=step, player=player, nth=1)
        self.game._react()

    def next_turn(self, player):
        self.do({"action": "end-turn"})
        self.game.state.turn += 1
        self.game.state.active = player
        for p in self.game.state.players:
            p.spells = p.draws = 0

    def spell(self, player, key, mana=None, *choices, zone="hand"):
        """Casts this card. With `mana` as nothing, it is a spell for which no mana was spent."""
        obj = self.put(key, player, zone)
        self.game.state.active = player
        choices = ["Cast " + self.cards[key]["name"], *choices]
        self.pool(mana or "", player)
        self.go_on(self.game.priority() if mana else self.game.carry_out([{"action": "cast", "object": obj.id, "player": player}]), choices)
        self.answer(*choices)


class RecordTest(Punishers):
    """The log says which permanent made a player lose life or draw, and the bots judge it by that."""

    def worth(self, obj):
        return Bot(self.game, 1).worth(obj)

    def enters(self, player):
        self.do({"action": "move", "object": self.put("bear", player, "hand").id, "to": "battlefield", "controller": player})

    def test_life_lost_to_an_ability(self):
        tester = self.start("Whenever a creature enters, each opponent loses 2 life.", players=3)
        before = self.worth(tester)
        self.enters(2)
        self.answer()
        self.assertEqual(self.worth(tester), before + 4)

    def test_damage_from_an_ability_counts_once(self):
        tester = self.start("Whenever a creature enters, Tester deals 3 damage to each opponent.", players=3)
        before = self.worth(tester)
        self.enters(2)
        self.answer()
        self.assertEqual(self.worth(tester), before + 6)

    def test_cards_drawn(self):
        """Drawing one a turn cycle is what an engine is expected to do, and more than that adds to its worth."""
        tester = self.start("Whenever a creature enters, draw two cards.")
        for _ in range(4):
            self.put("bear", 0, "library")
        before = self.worth(tester)
        self.enters(1)
        self.answer()
        self.assertEqual(self.worth(tester), before + 3)

    def test_the_draw_for_the_turn_has_no_cause(self):
        self.start("Whenever a creature enters, draw a card.")
        self.put("bear", 0, "library")
        self.do(self.draw(0))
        self.assertNotIn("cause", next(e for e in self.game.log if e["action"] == "draw-card"))


class LifeLostTest(Punishers):
    FIRST = "Whenever an opponent loses life for the first time during each of their turns, put a +1/+1 counter on Tester and draw a card."

    def test_only_the_first_time(self):
        tester = self.start(self.FIRST, "Creature")
        self.game.state.active = 1
        for _ in range(2):
            self.do(self.loss(1))
            self.answer()
        self.assertEqual((self.size(tester), self.hand()), ((3, 3), 1))

    def test_only_in_that_players_turn(self):
        tester = self.start(self.FIRST, "Creature", players=3)
        self.do(self.loss(1), self.loss(0))
        self.answer()
        self.game.state.active = 1
        self.do(self.loss(2))
        self.answer()
        self.assertEqual(self.size(tester), (2, 2))

    def test_what_was_lost_before_it_came_counts(self):
        self.start(self.FIRST, "Creature")
        self.do({"action": "move", "object": self.game.state.permanents()[0].id, "to": "hand"})
        self.game.state.active = 1
        self.do(self.loss(1))
        tester = self.put("tester")
        self.do(self.loss(1))
        self.answer()
        self.assertEqual(self.size(tester), (2, 2))

    def test_again_in_the_next_turn_and_for_damage(self):
        tester = self.start(self.FIRST, "Creature")
        for _ in range(2):
            self.game.state.active = 1
            self.do({"action": "damage", "player": 1, "amount": 2, "source": tester.id})
            self.answer()
            self.next_turn(0)
        self.assertEqual(self.size(tester), (4, 4))

    def test_each_turn(self):
        self.start("Whenever a player loses life for the first time each turn, you gain 1 life.")
        self.gains(1, self.loss(1))
        self.gains(0, self.loss(1))

    def test_life_lost_this_turn_is_lost_again(self):
        self.start("At the beginning of each end step, each opponent loses life equal to the life they lost this turn.", players=3)
        self.do(self.loss(1, 2), self.loss(0, 5))
        self.do(self.loss(1, 3))
        self.begin("end", 0)
        self.loses(5)
        self.assertEqual((self.life(2), self.life(0)), (40, 35))

    def test_if_an_opponent_lost_two_or_more_life(self):
        tester = self.start("At the beginning of each end step, if an opponent lost 2 or more life this turn, you may put a quest counter on Tester.", players=3)
        self.do(self.loss(1), self.loss(2), self.loss(0, 4))  # one opponent must have lost it all
        self.begin("end", 0)
        self.answer()
        self.assertEqual(tester.counters["quest"], 0)
        self.do(self.loss(1))
        self.begin("end", 0)
        self.answer("Yes")
        self.assertEqual(tester.counters["quest"], 1)

    def test_half_their_life(self):
        self.start("At the beginning of each player's upkeep, that player loses half their life, rounded up.")
        self.game.state.players[1].life = 7
        self.begin("upkeep", 1)
        self.loses(4)


class ThatPlayerTest(Punishers):
    def test_you_may_have_the_controller_of_a_creature_that_enters_lose_life(self):
        self.start("Whenever a creature an opponent controls enters, you may have that player lose 1 life.", players=3)
        self.enter_for("bear", 2)
        self.loses(1, player=2, choices=["Yes"])
        self.enter_for("bear", 2)
        self.loses(0, player=2, choices=["Don't"])
        self.enter_for("bear", 0)
        self.loses(0, player=0)

    def enter_for(self, key, player):
        obj = self.put(key, player, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})

    def test_deals_damage_to_the_controller(self):
        self.start("Whenever a creature an opponent controls enters, Tester deals 1 damage to that player.", "Creature")
        self.enter_for("bear", 1)
        self.loses(1)

    def test_a_card_put_into_an_opponents_graveyard(self):
        tester = self.start("Whenever a card is put into an opponent's graveyard from anywhere, if Tester has three or more quest counters on it, "
                             "you may have that player lose 2 life. If you do, you gain 2 life.", token=card("Token", "Creature", pt=(1, 1)))
        self.loses(0, {"action": "mill", "player": 1, "count": 1})
        tester.counters["quest"] = 3
        self.loses(2, {"action": "mill", "player": 1, "count": 1}, choices=["Yes"])
        self.assertEqual(self.life(), 42)
        self.loses(0, {"action": "mill", "player": 0, "count": 1})
        self.loses(0, {"action": "mill", "player": 1, "count": 1}, choices=["Don't"])
        self.assertEqual(self.life(), 42)

    def test_111_1_a_token_is_not_a_card(self):
        self.start("Whenever a card is put into an opponent's graveyard from anywhere, that player loses 2 life.")
        self.do({"action": "create-token", "player": 1, "count": 1, "name": "Elf", "types": ["Creature"], "power": 1, "toughness": 1})
        self.loses(0, {"action": "destroy", "object": self.game.state.permanents()[-1].id})

    def test_untapped_lands_they_control(self):
        self.start("At the beginning of each player's end step, Tester deals X damage to that player, where X is the number of untapped lands they control.")
        self.lands(3, 1), self.lands(1, 0)
        self.game.state.permanents()[1].tapped = True
        self.begin("end", 1)
        self.loses(2)

    def test_damage_to_them(self):
        self.start("Whenever an opponent draws a card, Tester deals 1 damage to them.", "Creature")
        self.loses(2, self.draw(1, 2))

    def test_if_you_control_a_red_permanent_you_may_have_it_deal_damage(self):
        text = "Whenever an opponent draws a card, if you control a red permanent, you may have Tester deal 1 damage to that player."
        red = card("Red", "Creature", "{R}", pt=(1, 1))
        red["faces"][0]["colors"] = ["R"]
        self.start(text, "Creature", red=red)
        self.loses(0, self.draw(1))
        self.put("red")
        self.loses(1, self.draw(1), choices=["Yes"])

    def test_except_the_first_card_of_each_draw_step(self):
        self.start("When Tester enters and whenever an opponent draws a card except the first one they draw in each of their draw steps, "
                    "Tester deals 1 damage to any target.", "Creature", players=3)
        self.enter_for("tester", 0)
        self.loses(1, choices=["Player 1"])
        self.loses(1, self.draw(1), choices=["Player 1"])  # not a draw step
        self.begin("draw", 1)
        self.loses(0, self.draw(1))
        self.loses(1, self.draw(1), choices=["Player 1"])
        self.loses(1, self.draw(2), choices=["Player 1"])  # not their own draw step


class SpellsTest(Punishers):
    def cards_(self):
        return {"opt": card("Opt", "Instant", "{G}", "You gain 0 life."), "big": card("Big", "Sorcery", "{3}", "You gain 0 life.")}

    def spells(self, text, types="Enchantment", **more):
        return self.start(text, types, free=card("Free", "Instant", "{2}", "Draw a card."), **more)

    def test_no_mana_was_spent(self):
        self.spells("Whenever a player casts a spell, if no mana was spent to cast that spell, Tester deals 5 damage to that player.")
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 40)
        self.spell(1, "free")
        self.assertEqual(self.life(1), 35)

    def test_less_mana_than_its_mana_value(self):
        self.start("Whenever a player casts a spell, if the amount of mana spent to cast it was less than its mana value, Tester & Friend deal 3 damage to that player.".replace("Tester & Friend", "Tester"),
                    "Creature", free=card("Free", "Instant", "{2}", "Draw a card."))
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 40)
        self.spell(1, "free")
        self.assertEqual(self.life(1), 37)

    def test_spells_they_have_cast_this_turn(self):
        self.spells("Whenever a player casts a spell, they lose 1 life for each spell they've cast this turn.")
        for left in (39, 37, 34):
            self.spell(1, "free", "GG")
            self.assertEqual(self.life(1), left)

    def test_noncreature_spells_they_have_cast_this_turn(self):
        self.spells("Whenever a player casts a noncreature spell, Tester deals damage to that player equal to the number of noncreature spells they've cast this turn.", "Creature")
        self.spell(1, "bear", "GG")
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 39)
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 37)

    def test_damage_equal_to_its_own_power(self):
        self.spells("Whenever an opponent casts a noncreature spell, Tester deals damage equal to its power to that player.", "Creature", pt=(3, 3))
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 37)

    def test_unless_they_discard_a_card(self):
        self.spells("Whenever an opponent casts a spell, that player loses 5 life unless they discard a card.")
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 35)  # with no cards in hand
        self.put("bear", 1, "hand"), self.put("bear", 1, "hand")
        self.game.state.players[1].life = 40
        self.spell(1, "free", "GG", "Yes")
        self.assertEqual((self.life(1), self.hand(1)), (40, 3))

    def test_unless_they_sacrifice_a_creature(self):
        self.start("At the beginning of each opponent's upkeep, Tester deals 2 damage to that player unless they sacrifice a creature of their choice.")
        bear = self.put("bear", 1)
        self.put("bear", 0)
        self.begin("upkeep", 1)
        self.loses(0, choices=["Yes"])
        self.assertNotIn(bear.id, self.game.state.objects)
        self.begin("upkeep", 1)
        self.loses(2)

    def test_becomes_the_target_of_a_spell(self):
        hit = card("Hit", "Instant", "{G}", "Destroy target enchantment.")
        poke = card("Poke", "Artifact", "{1}", "{T}: Tap target permanent.")
        self.start("Whenever Tester becomes the target of a spell, that spell's controller loses 5 life.", hit=hit, poke=poke)
        self.spell(1, "hit", "G")
        self.assertEqual(self.life(1), 35)
        self.put("tester")
        self.put("poke", 1)
        self.game.state.active = 1
        run(self.game.priority(), "Activate Poke", "Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(1), 35)

    def test_activates_a_loyalty_ability(self):
        walker = card("Walker", "Planeswalker", "{1}", "+1: You gain 1 life.")
        walker["faces"][0]["loyalty"] = {"raw": "3", "value": 3}
        self.start("Whenever an opponent activates a loyalty ability, Tester deals 1 damage to that player.", "Creature", walker=walker,
                    rod=card("Rod", "Artifact", "{1}", "{T}: You gain 1 life."))
        self.put("walker", 1).counters["loyalty"] = 3
        self.put("rod", 1)
        self.game.state.active = 1
        self.auto(self.game.priority(), "+1")
        self.answer()
        self.assertEqual(self.life(1), 40)  # one less and one more
        self.auto(self.game.priority(), "Activate Rod")
        self.answer()
        self.assertEqual(self.life(1), 41)

    def test_activates_an_ability_of_a_permanent(self):
        self.start("Whenever an opponent activates an ability of an artifact, creature, or land on the battlefield, if it isn't a mana ability, "
                    "Tester deals 2 damage to that player.", "Creature", rod=card("Rod", "Artifact", "{1}", "{T}, Sacrifice Rod: You gain 1 life."),
                    shrine=card("Font", "Enchantment", "{1}", "Sacrifice Font: You gain 1 life."))
        self.game.state.active = 1
        for key, left in (("rod", 39), ("shrine", 40)):
            self.put(key, 1)
            self.auto(self.game.priority(), "Activate")
            self.answer()
            self.assertEqual(self.life(1), left)
        self.lands(1, 1)
        self.spell(1, "bear", "G")  # taps the land for mana
        self.assertEqual(self.life(1), 40)

    def test_shares_a_card_type_with_the_exiled_card(self):
        self.start("When Tester enters, exile a card from a graveyard.\nWhenever a player plays a land or casts a spell, if it shares a card type "
                    "with the exiled card, Tester deals 2 damage to that player.", "Creature", free=card("Free", "Instant", "{2}", "Draw a card."))
        self.game.state.move(self.game.state.permanents()[0], "hand")
        self.put("forest", 1, "graveyard")
        obj = self.put("tester", 0, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        self.answer()
        self.assertEqual(names(self.game, "exile"), ["forest"])
        self.spell(1, "free", "GG")
        self.assertEqual(self.life(1), 40)
        self.put("forest", 1, "hand")
        self.auto(self.game.priority(), "Play Forest")
        self.answer()
        self.assertEqual(self.life(1), 38)


class NoLifeTest(Punishers):
    GAIN = {"action": "gain-life", "player": 1, "amount": 3}

    def test_gains_no_life_instead(self):
        self.start("If a player would gain life, that player gains no life instead.")
        self.loses(0, self.GAIN)

    def test_your_opponents_cant_gain_life_this_turn(self):
        self.start("{G}: Your opponents can't gain life this turn.")
        self.pool("G")
        self.auto(self.game.priority(), "Activate")
        self.answer()
        self.loses(0, self.GAIN)
        self.loses(-3, {**self.GAIN, "player": 0}, player=0)
        self.next_turn(1)
        self.loses(-3, self.GAIN)

    def test_a_player_dealt_damage_this_way_for_the_rest_of_the_game(self):
        text = ("Whenever Tester is dealt damage, it deals that much damage to any other target. If a player is dealt damage this way, "
                "they can't gain life for the rest of the game.")
        tester = self.start(text, "Creature", pt=(3, 9), players=3)
        hurt = {"action": "damage", "object": tester.id, "amount": 4, "source": tester.id}
        self.do(hurt)
        asked = []
        steps = self.game.settle()
        decision = next(steps)
        asked += [o.label for o in decision.options]
        self.assertFalse(any("Tester" in label for label in asked), asked)
        try:
            steps.send(next(o.id for o in decision.options if "Player 1" in o.label))
        except StopIteration:
            pass
        self.answer()
        self.assertEqual(self.life(1), 36)
        self.next_turn(0)
        self.do({"action": "destroy", "object": tester.id})
        self.loses(0, self.GAIN)
        self.loses(-3, {**self.GAIN, "player": 2}, player=2)

    def test_damage_it_deals_to_a_creature_stops_nobody(self):
        tester = self.start("Whenever Tester is dealt damage, it deals that much damage to any other target. If a player is dealt damage this way, "
                             "they can't gain life for the rest of the game.", "Creature", pt=(3, 9))
        self.put("bear", 1)
        self.do({"action": "damage", "object": tester.id, "amount": 4, "source": tester.id})
        self.answer("Bear")
        self.assertEqual(names(self.game, "graveyard", 1), ["bear"])
        self.loses(-3, self.GAIN)

    def test_any_source_deals_double_damage(self):
        self.start("If a source would deal damage to a permanent or player, it deals double that damage to that permanent or player instead.")
        bear = self.put("bear", 1)
        self.loses(4, {"action": "damage", "player": 0, "amount": 2, "source": bear.id}, player=0)
        self.loses(4, {"action": "damage", "player": 1, "amount": 2, "source": bear.id})


class DelayedTest(Punishers):
    def test_603_7_that_player_loses_that_much_life(self):
        """A delayed trigger remembers both the player and the amount."""
        self.start("{G}: Whenever a creature you control deals combat damage to a player this turn, that player loses that much life.")
        bear = self.put("bear")
        self.pool("G")
        self.auto(self.game.priority(), "Activate")
        self.answer()
        fight(self.game, attack(bear, 1))
        self.assertEqual(self.life(1), 36)


class GoadTest(Punishers):
    def attacks(self, **more):
        """Who a Bear of player 1 may attack as attackers are declared."""
        self.game.state.active = 1
        asked = fight(self.game, *more.get("choices", ()))
        found = [d for d in asked if any("attacks player" in o.label for o in d.options)]
        return [o.label.split(" attacks ")[1] for o in found[0].options if " attacks " in o.label], any(o.label == "Done" for o in found[0].options)

    def must_attack_player_2(self, bear):
        self.game.state.active = 1
        decision = self.declare()
        self.assertFalse(any(o.label == "Done" for o in decision.options), [o.label for o in decision.options])
        self.assertEqual([o.label for o in decision.options if "attacks" in o.label], [f"Bear #{bear.id} attacks player 2"])

    def declare(self):
        self.game.state.steps = ["begin-combat", "declare-attackers", "declare-blockers", "combat-damage", "end-combat"]
        steps = self.game._play_steps()
        decision = next(steps)
        while not any("attacks player" in o.label for o in decision.options):
            decision = steps.send(next(o.id for o in decision.options if o.label == "Pass"))
        return decision

    def test_equipped_creature_is_goaded(self):
        tester = self.start("Equipped creature gets +2/+0 and is goaded.\n{1}: Attach this Equipment to target creature an opponent controls. Activate only as a sorcery.",
                             "Artifact", subtypes=["Equipment"], players=3)
        bear = self.put("bear", 1)
        self.game.state.active = 0
        self.pool("G")
        self.auto(self.game.priority(), "Activate")
        self.answer()
        self.assertEqual((tester.host, self.size(bear)), ({"object": bear.id}, (4, 2)))
        self.must_attack_player_2(bear)

    def test_creatures_attack_someone_else_until_your_next_turn(self):
        self.start("When Tester enters, until your next turn, creatures your opponents control attack each combat if able and attack a player other than you if able.",
                    "Creature", players=3)
        self.do({"action": "move", "object": self.put("tester", 0, "hand").id, "to": "battlefield"})
        self.answer()
        self.must_attack_player_2(self.put("bear", 1))  # which came later (rule 611.2c)

    def test_each_opponent_you_attacked(self):
        cheap = card("Cheap", "Sorcery", "{4}{R}", "Tester costs {1} less to cast for each opponent you attacked this turn.\nDraw a card.".replace("Tester", "This spell"))
        self.start("", "Creature", players=4, cheap=cheap)
        bears = [self.put("bear") for _ in range(3)]
        fight(self.game, attack(bears[0], 1), attack(bears[1], 2), attack(bears[2], 2))
        self.game.state.step = "main-2"
        self.put("cheap", 0, "hand")
        self.pool("RGG")
        self.assertTrue(any("Cheap" in self.game.label(a) for a in self.game.available_actions(0)))
        self.pool("RG")
        self.assertFalse(any("Cheap" in self.game.label(a) for a in self.game.available_actions(0)))


    def test_it_is_no_longer_goaded_without_the_equipment(self):
        tester = self.start("Equipped creature is goaded.", "Artifact", subtypes=["Equipment"], players=3)
        bear = self.put("bear", 1)
        self.game.state.move(tester, "graveyard")
        again = self.put("tester")
        again.host = {"object": bear.id}
        self.must_attack_player_2(bear)
        self.do({"action": "destroy", "object": again.id})
        self.assertTrue(any(o.label == "Done" for o in self.declare().options))


class OthersTest(Punishers):
    def test_first_strike_during_your_turn(self):
        tester = self.start("Tester has first strike during your turn.", "Creature")
        self.assertIn("first-strike", self.seen(tester)["keywords"])
        self.game.state.active = 1
        self.assertNotIn("first-strike", self.seen(tester)["keywords"])

    def test_700_5_devotion_to_two_colors(self):
        pip = card("Pip", "Creature", "{B/R}{B}{G}", pt=(1, 1))
        tester = self.start("As long as your devotion to black and red is less than four, Tester isn't a creature.", "Enchantment Creature", pip=pip)
        self.put("pip")
        self.assertEqual(self.seen(tester)["types"], ["Enchantment"])  # a hybrid symbol counts once
        self.put("pip")
        self.assertCountEqual(self.seen(tester)["types"], ["Enchantment", "Creature"])

    def test_sacrificing_rather_than_paying_its_mana_cost(self):
        black = card("Black", "Creature", "{B}", pt=(1, 1))
        black["faces"][0]["colors"] = ["B"]
        text = "You may sacrifice a nontoken black creature rather than pay this spell's mana cost.\nDraw a card."
        self.start("", "Creature", black=black, flare=card("Flare", "Instant", "{3}", text))
        self.put("flare", 0, "hand"), self.put("bear")
        self.assertFalse([a for a in self.game.available_actions(0) if "Flare" in self.game.label(a)])
        self.put("black")
        self.auto(self.game.priority(), "Cast Flare")
        self.answer()
        self.assertEqual((names(self.game, "graveyard", 0), self.hand()), (["black", "flare"], 1))

    def test_the_owner_shuffles_and_puts_a_permanent_card_onto_the_battlefield(self):
        text = "The owner of target permanent shuffles it into their library, then reveals the top card of their library. If it's a permanent card, they put it onto the battlefield."
        for rest, found in (("bear", True), ("warp", False)):
            self.start("", "Creature", warp=card("Warp", "Instant", "{G}", text))
            for id in list(self.game.state.library(1)):
                self.game.state.remove(self.game.state.objects[id])
            target = self.put(rest if found else "forest", 1)
            if not found:
                target.printed["types"][:] = ["Instant"]  # so that what is on top can't be a permanent
            self.spell(0, "warp", "G", f"#{target.id}")
            self.assertEqual(names(self.game, "battlefield"), ["tester", "bear"] if found else ["tester"])
            self.assertEqual(len(self.game.state.library(1)), 0 if found else 1)
            if not found:
                self.cards["forest"]["faces"][0]["types"][:] = ["Land"]

    def test_enchanted_permanent_dies_or_is_put_into_exile(self):
        text = "Enchant creature or planeswalker you control\nWhen enchanted permanent dies or is put into exile, return that card to the battlefield under your control."
        for line, back in (({"action": "destroy"}, True), ({"action": "move", "to": "exile"}, True), ({"action": "move", "to": "hand"}, False)):
            tester = self.start(text, subtypes=["Aura"])
            bear = self.put("bear")
            tester.host = {"object": bear.id}
            self.do({**line, "object": bear.id})
            self.answer()
            self.assertEqual("bear" in names(self.game, "battlefield"), back, line)
            self.assertEqual("tester" in names(self.game, "graveyard", 0), True)

    def test_one_or_two_target_creatures_cant_block(self):
        self.start("", "Creature", daze=card("Daze", "Instant", "{G}", "One or two target creatures can't block this turn."))
        bears = [self.put("bear", 1) for _ in range(3)]
        self.put("daze", 0, "hand")
        self.pool("G")
        run(self.game.priority(), "Cast Daze", f"#{bears[0].id}", f"#{bears[1].id}", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(["cant-block" in self.seen(b)["keywords"] for b in bears], [True, True, False])
