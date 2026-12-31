"""Tests of wordings the parser reads, each on a small made-up card called Tester."""
import unittest

from magic3.engine import combat
from magic3.parser import parse_face
from tests.test_engine import card, names, run
from tests.test_parser import ParserGame, parse


class Wordings(ParserGame):
    def permanent(self, text, types="Creature", pt=(2, 2), player=0, **details):
        """A game with a Tester already on the battlefield."""
        self.custom(text, types, pt=pt if "Creature" in types else None, **details)
        return self.put("tester", player)

    def cast_steps(self):
        """Casts the Tester in a new hand, up to where it resolves, which is what this returns."""
        self.put("tester", zone="stack")
        return self.game.resolve_top()

    def graveyard(self, player=0):
        return names(self.game, "graveyard", player)

    def offered(self, player=0):
        return [self.game.label(a) for a in self.game.available_actions(player) if "Tester" in self.game.label(a)]

    def refuses(self, text, types="Creature", **details):
        self.assertIsNone(parse(text, types, **details).clips, text)


class NameTest(Wordings):
    def test_this_aura_and_this_equipment(self):
        self.permanent("When this Equipment enters, draw a card.\nEquip {1}", "Artifact", subtypes=["Equipment"])
        self.enter("tester")
        self.assertEqual(self.hand(), 1)

    def test_a_legends_short_name_and_pronoun(self):
        data = card("Boro of the Hill", "Creature", "{G}", "When Boro enters, put a +1/+1 counter on him.", pt=(1, 1),
                    supertypes=["Legendary"])
        self.new_game(boro=data)
        self.assertEqual(self.size(self.enter("boro")), (2, 2))

    def test_flavor_words_mean_nothing(self):
        self.permanent("Tail Swipe — When Tester enters, draw a card.", keywords=["Tail Swipe"])
        self.enter("tester")
        self.assertEqual(self.hand(), 1)

    def test_207_2d_a_flavor_word_before_an_ability_with_reminder_text(self):
        tester = self.permanent("Goblin Formula — This creature has flying. (It can be blocked only by creatures with flying or reach.)",
                                keywords=["Goblin Formula"])
        self.assertIn("flying", self.seen(tester)["keywords"])

    def test_a_dash_word_that_changes_the_ability_is_refused(self):
        self.refuses("Forecast — {1}: Draw a card.", keywords=["Forecast"])
        self.refuses("Newthing — {1}: Draw a card. (Activate each newthing ability only once.)", keywords=["Newthing"])
        self.refuses("Mystery — {1}: Draw a card.")


class ThingsTest(Wordings):
    def targets(self, text):
        self.custom(text)
        for key in ("bear", "sol-ring", "forest", "command-tower", "ornithopter"):
            if key in self.cards:
                self.put(key, 1)
        self.put("tester", zone="hand")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Cast Tester", "", *["Pass"] * 4)
        return sorted(o.label.split(" #")[0] for d in asked if d.kind == "target" for o in d.options)

    def test_adjectives_inside_a_list(self):
        self.assertEqual(len(self.targets("Destroy target artifact, enchantment, or nonbasic land.")), 1)

    def test_a_color_after_the_noun(self):
        self.assertEqual(parse("Destroy target creature or planeswalker that's green or blue.", "Sorcery").problems, [])


class TriggerTest(Wordings):
    def test_enters_or_dies(self):
        self.permanent("When Tester enters or dies, draw a card.")
        obj = self.enter("tester")
        self.assertEqual(self.hand(), 1)
        self.do({"action": "destroy", "object": obj.id})
        self.resolve()
        self.assertEqual(self.hand(), 2)

    def test_enters_and_whenever_it_attacks(self):
        self.permanent("When Tester enters and whenever it attacks, draw a card.")
        self.enter("tester")
        self.assertEqual(self.hand(), 1)

    def test_enters_or_deals_combat_damage(self):
        obj = self.permanent("Whenever Tester enters or deals combat damage to a player, draw a card.")
        self.do({"action": "damage", "source": obj.id, "player": 1, "amount": 2, "combat": True})
        self.resolve()
        self.assertEqual(self.hand(), 1)

    def cast_bolt(self, text, *choices, player=0, active=0):
        """How many triggers a Lightning Bolt cast by this player causes."""
        self.permanent(text)
        bear = self.put("bear", 1)
        self.game.state.active = active
        bolt = self.put("lightning-bolt", player, "hand")
        self.pool("R", player)
        priority = self.game.priority()
        decision = next(priority)
        while decision.player != player:
            decision = priority.send(0)
        choices = ["Cast Lightning Bolt", *choices]
        while choices:
            wanted = choices.pop(0).replace("BEAR", f"#{bear.id}")
            decision = priority.send(next(o.id for o in decision.options if wanted in o.label))
        self.assertNotIn(bolt.id, self.game.state.objects)
        return sum(1 for e in self.game.log if e["action"] == "trigger")

    def test_a_spell_that_targets_a_creature(self):
        text = "Whenever you cast an instant or sorcery spell that targets a creature, you gain 1 life."
        self.assertEqual(self.cast_bolt(text, "BEAR"), 1)
        self.assertEqual(self.cast_bolt(text, "Player 1"), 0)

    def test_a_spell_with_a_mana_value(self):
        self.assertEqual(self.cast_bolt("Whenever you cast a spell with mana value 1 or less, you gain 1 life.", "BEAR"), 1)
        self.assertEqual(self.cast_bolt("Whenever you cast a spell with mana value 4 or greater, you gain 1 life.", "BEAR"), 0)

    def test_a_spell_on_an_opponents_turn(self):
        text = "Whenever you cast a spell during an opponent's turn, you gain 1 life."
        self.assertEqual(self.cast_bolt(text, "BEAR", active=1), 1)
        self.assertEqual(self.cast_bolt(text, "BEAR", active=0), 0)

    def test_modes_of_a_trigger(self):
        self.permanent("When Tester enters, choose one —\n• You gain 3 life.\n• Draw a card.")
        self.put("tester", zone="hand")
        self.enter("tester", "Draw a card")
        self.assertEqual((self.hand(), self.life()), (2, 40))

    def test_labelled_modes(self):
        self.permanent("Whenever Tester attacks, choose one —\n• Sell — You gain 3 life.\n• Buy — Draw a card.",
                       keywords=["Sell", "Buy"])

    def test_one_or_more_deal_combat_damage(self):
        self.permanent("Whenever one or more creatures you control deal combat damage to a player, draw a card.")
        bears = [self.put("bear"), self.put("bear")]
        self.do(*({"action": "damage", "source": b.id, "player": 1, "amount": 2, "combat": True} for b in bears))
        self.assertEqual(len(self.game.state.pending), 1)

    def test_cards_leaving_your_graveyard(self):
        self.permanent("Whenever one or more cards leave your graveyard, you gain 1 life.")
        cards = [self.put("bear", zone="graveyard"), self.put("bear", zone="graveyard")]
        self.do(*({"action": "move", "object": c.id, "to": "exile"} for c in cards))
        self.assertEqual(len(self.game.state.pending), 1)

    def test_you_attack_with_enough_creatures(self):
        self.permanent("Whenever you attack with two or more creatures, draw a card.")
        for n, amount in ((1, 1), (2, 2)):
            for i in range(amount):
                self.game.happened("attack", object=self.put("bear").id, by=0, defender=1, amount=amount)
            self.game._react()
            self.assertEqual(len(self.game.state.pending), n - 1)

    def test_scry_or_surveil(self):
        self.permanent("Whenever you scry or surveil, you gain 1 life.")
        self.do({"action": "scry", "player": 0, "count": 1}, choices=["Keep"])
        self.assertEqual(len(self.game.state.pending), 1)


class HistoryTest(Wordings):
    """Conditions about what has happened this turn."""

    def test_gained_life(self):
        obj = self.permanent("Tester gets +2/+0 as long as you gained life this turn.")
        self.assertEqual(self.size(obj), (2, 2))
        self.do({"action": "gain-life", "player": 0, "amount": 1})
        self.assertEqual(self.size(obj), (4, 2))
        self.do({"action": "end-turn"})
        self.assertEqual(self.size(obj), (2, 2))

    def test_a_creature_died(self):
        self.permanent("At the beginning of your end step, if a creature died this turn, draw a card.")
        self.game.happened("begin-step", step="end", player=0)
        self.game._react()
        self.assertEqual(self.game.state.pending, [])
        self.do({"action": "destroy", "object": self.put("bear", 1).id})
        self.game.happened("begin-step", step="end", player=0)
        self.game._react()
        self.assertEqual(len(self.game.state.pending), 1)

    def test_an_opponent_lost_life(self):
        self.permanent("At the beginning of your end step, if an opponent lost life this turn, draw a card.")
        for player, count in ((0, 0), (1, 1)):
            self.do({"action": "lose-life", "player": player, "amount": 1})
            self.game.happened("begin-step", step="end", player=0)
            self.game._react()
            self.assertEqual(len(self.game.state.pending), count)

    def test_cards_in_your_graveyard(self):
        obj = self.permanent("As long as there are two or more creature cards in your graveyard, Tester gets +2/+2.")
        self.put("bear", zone="graveyard")
        self.assertEqual(self.size(obj), (2, 2))
        self.put("bear", zone="graveyard")
        self.assertEqual(self.size(obj), (4, 4))

    def test_205_3k_spells_have_subtypes_too(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Lesson spells you cast cost {1} less to cast.\n"
                                  "This creature gets +1/+1 as long as there's a Lesson card in your graveyard.", pt=(2, 2)),
                      lesson=card("Study", "Sorcery", "{1}{G}", "Draw a card.", subtypes=["Lesson"]))
        tester = self.put("tester")
        self.put("lesson", zone="hand")
        self.pool("G")
        self.assertEqual(self.size(tester), (2, 2))
        run(self.game.priority(), "Cast Study {G}", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.size(tester), (3, 3))

    def test_during_your_turn(self):
        obj = self.permanent("During your turn, Tester has flying.")
        self.assertIn("flying", self.seen(obj)["keywords"])
        self.game.state.active = 1
        self.assertNotIn("flying", self.seen(obj)["keywords"])


class CostTest(Wordings):
    def test_sacrifice_another_creature(self):
        self.permanent("Sacrifice another creature: You gain 1 life.")
        self.assertFalse([o for o in self.offered() if "Activate" in o])
        self.put("bear")
        self.assertTrue([o for o in self.offered() if "Activate" in o])

    def test_remove_counters_from_it(self):
        obj = self.permanent("{T}, Remove two charge counters from Tester: Draw a card.", "Artifact")
        obj.counters["charge"] = 1
        self.assertEqual(self.offered(), [])
        obj.counters["charge"] = 3
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((obj.counters["charge"], self.hand()), (1, 1))

    def test_from_the_graveyard(self):
        self.custom("{G}, Exile Tester from your graveyard: Draw a card.", "Creature", pt=(1, 1))
        self.put("tester", zone="graveyard")
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), names(self.game, "exile")), (1, ["tester"]))

    def test_return_itself_from_the_graveyard(self):
        self.custom("{G}: Return Tester from your graveyard to your hand.", "Creature", pt=(1, 1))
        self.put("tester")
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.put("tester", zone="graveyard")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((names(self.game, "hand", 0), self.graveyard()), (["tester"], []))

    def test_either_of_two_additional_costs(self):
        text = "As an additional cost to cast this spell, sacrifice a creature or pay {3}.\nDraw two cards."
        self.custom(text)
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.pool("GGGG")
        self.assertEqual(len(self.offered()), 1)
        self.put("bear")
        self.assertEqual(len(self.offered()), 2)
        self.pool("G")
        run(self.game.priority(), "Cast Tester", "Bear", "Pass", "Pass")
        self.assertEqual((self.hand(), sorted(self.graveyard())), (2, ["bear", "tester"]))


class EffectTest(Wordings):
    def test_each_of_two_targets(self):
        self.custom("Put a +1/+1 counter on each of up to two target creatures.")
        bears = [self.put("bear"), self.put("bear")]
        self.cast("tester", "G", *(f"#{b.id}" for b in bears))
        self.assertEqual([self.size(b) for b in bears], [(3, 3), (3, 3)])

    def test_a_creature_deals_damage_equal_to_its_power(self):
        self.custom("Target creature you control deals damage equal to its power to target creature you don't control.")
        mine, theirs = self.put("bear"), self.put("bear", 1)
        mine.counters["+1/+1"] = 1
        self.cast("tester", "G", f"#{mine.id}", f"#{theirs.id}")
        self.assertNotIn(theirs.id, self.game.state.objects)
        self.assertEqual(mine.damage, 0)

    def test_damage_to_two_things(self):
        self.custom("Tester deals 1 damage to any target and 3 damage to you.")
        self.cast("tester", "G", "Player 1")
        self.assertEqual((self.life(), self.life(1)), (37, 39))

    def test_choose_a_target_first(self):
        self.custom("Choose target creature. Put a +1/+1 counter on it. You gain 1 life.")
        bear = self.put("bear")
        self.cast("tester", "G", f"#{bear.id}")
        self.assertEqual((self.size(bear), self.life()), ((3, 3), 41))

    def test_stun_counters_use_up_untaps(self):
        self.custom("Tap target creature and put a stun counter on it.")
        bear = self.put("bear", 1)
        self.cast("tester", "G", f"#{bear.id}")
        self.do({"action": "untap", "object": bear.id})
        self.assertEqual((bear.tapped, bear.counters["stun"]), (True, 0))
        self.do({"action": "untap", "object": bear.id})
        self.assertFalse(bear.tapped)

    def test_exile_it_if_it_would_die_this_turn(self):
        self.custom("Tester deals 3 damage to target creature. If that creature would die this turn, exile it instead.")
        bear = self.put("bear", 1)
        self.cast("tester", "G", f"#{bear.id}")
        self.assertEqual((self.graveyard(1), names(self.game, "exile")), ([], ["bear"]))

    def test_may_discard_to_draw(self):
        self.custom("You may discard a card. If you do, draw two cards.")
        self.put("bear", zone="hand")
        self.cast("tester", "G", "Pass", "Pass", "Yes", "Bear", passes=0)
        self.assertEqual((self.hand(), sorted(self.graveyard())), (2, ["bear", "tester"]))

    def test_may_discard_with_an_empty_hand(self):
        self.custom("You may discard a card. If you do, draw two cards.")
        self.cast("tester", "G")
        self.assertEqual(self.hand(), 0)

    def test_may_sacrifice_another(self):
        self.permanent("When Tester enters, you may sacrifice another creature. If you do, draw a card.")
        bear = self.put("bear")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        run(self.game.resolve_top(), "Yes", f"#{bear.id}")
        self.assertEqual((self.hand(), self.graveyard()), (1, ["bear"]))

    def test_when_you_do_has_targets_of_its_own(self):
        self.permanent("When Tester enters, you may discard a card. When you do, destroy target creature an opponent controls.")
        self.put("sol-ring", zone="hand")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        theirs = self.put("bear", 1)
        run(self.game.resolve_top(), "Yes", "Sol Ring")
        run(self.game.settle(), f"#{theirs.id}")
        run(self.game.resolve_top())
        self.assertNotIn(theirs.id, self.game.state.objects)

    def test_the_token_just_made(self):
        self.custom("Create a 1/1 green Elf Warrior creature token. It gains haste until end of turn. Put a +1/+1 counter on it.")
        self.put("bear")
        self.cast("tester", "G")
        token, = [o for o in self.game.state.permanents() if o.card.token]
        self.assertIn("haste", self.seen(token)["keywords"])
        self.assertEqual(self.size(token), (2, 2))

    def test_a_named_token_and_a_legendary_one(self):
        self.custom("Create a 1/1 colorless Borg artifact creature token named Hugh.")
        self.cast("tester", "G")
        self.assertEqual(self.tokens(), ["hugh"])
        self.custom("Create Mowu, a legendary 3/3 green Dog creature token.")
        self.cast("tester", "G")
        self.assertEqual(self.tokens(), ["mowu"])

    def test_sacrifice_it_at_the_next_end_step(self):
        self.custom("Create a 1/1 green Elf Warrior creature token. Sacrifice it at the beginning of the next end step.")
        self.cast("tester", "G")
        self.do({"action": "end-turn"})
        self.game.happened("begin-step", step="end", player=1)
        self.game._react()
        self.resolve()
        self.assertEqual((self.tokens(), self.game.state.pending), ([], []))
        self.game.happened("begin-step", step="end", player=0)
        self.game._react()
        self.assertEqual(self.game.state.pending, [])

    def test_exile_and_return_at_the_next_end_step(self):
        self.custom("Exile target creature. Return that card to the battlefield under its owner's control at the beginning of the "
                    "next end step.")
        bear = self.put("bear", 1)
        self.cast("tester", "G", f"#{bear.id}")
        self.assertEqual(names(self.game, "battlefield"), [])
        self.game.happened("begin-step", step="end", player=0)
        self.game._react()
        self.resolve()
        self.assertEqual(names(self.game, "battlefield"), ["bear"])

    def test_double_the_counters(self):
        self.custom("Double the number of +1/+1 counters on target creature.")
        bear = self.put("bear")
        bear.counters["+1/+1"] = 3
        self.cast("tester", "G", f"#{bear.id}")
        self.assertEqual(bear.counters["+1/+1"], 6)


class LibraryTest(Wordings):
    def library(self, *keys):
        """These cards on top of the library, the first one uppermost."""
        return [self.put(key, zone="library") for key in reversed(keys)][::-1]

    def test_look_and_take_one(self):
        self.custom("Look at the top three cards of your library. Put one of them into your hand and the rest on the bottom of your "
                    "library in any order.")
        self.library("sol-ring", "bear", "ornithopter" if "ornithopter" in self.cards else "forest")
        self.cast("tester", "G", "Pass", "Pass", "Bear", "Sol Ring", "Forest", passes=0)
        self.assertEqual(names(self.game, "hand", 0), ["bear"])
        self.assertEqual(names(self.game, "library", 0)[:2], ["forest", "sol-ring"])

    def test_look_and_reveal_a_kind_of_card(self):
        self.custom("Look at the top three cards of your library. You may reveal a creature card from among them and put it into your "
                    "hand. Put the rest into your graveyard.")
        self.library("sol-ring", "bear", "sol-ring")
        asked, _ = run(self.cast_steps(), "Bear")
        self.assertEqual(names(self.game, "hand", 0), ["bear"])
        self.assertEqual(sorted(self.graveyard()), ["sol-ring", "sol-ring", "tester"])

    def test_put_them_back_in_any_order(self):
        self.custom("Look at the top three cards of your library, then put them back in any order. Draw a card.")
        self.library("sol-ring", "bear", "forest")
        self.cast("tester", "G", "Pass", "Pass", "Bear", "Sol Ring", "Forest", passes=0)
        self.assertEqual(names(self.game, "hand", 0), ["bear"])
        self.assertEqual(names(self.game, "library", 0)[-2:], ["forest", "sol-ring"])

    def test_search_puts_one_each_way(self):
        self.custom("Search your library for up to two basic land cards, reveal those cards, put one onto the battlefield tapped and "
                    "the other into your hand, then shuffle.")
        self.cast("tester", "G", "Pass", "Pass", "Forest", "Forest", passes=0)
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "hand", 0)), (["forest"], ["forest"]))

    def test_search_to_the_graveyard(self):
        self.custom("Search your library for a card, put that card into your graveyard, then shuffle.")
        self.cast("tester", "G", "Pass", "Pass", "Forest", passes=0)
        self.assertIn("forest", self.graveyard())

    def test_search_with_a_limit(self):
        self.custom("Search your library for a creature card with power 2 or less, reveal it, put it into your hand, then shuffle.")
        self.library("elesh-norn-grand-cenobite", "bear")
        asked, _ = run(self.cast_steps(), "Bear")
        self.assertEqual([o.label for o in asked[0].options], ["Bear", "Find nothing"])

    def test_a_card_from_hand_to_the_battlefield(self):
        self.custom("You may put a land card from your hand onto the battlefield.")
        self.put("bear", zone="hand"), self.put("forest", zone="hand")
        self.cast("tester", "G", "Pass", "Pass", "Forest", passes=0)
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "hand", 0)), (["forest"], ["bear"]))

    def test_cards_from_hand_to_the_top(self):
        self.custom("Draw three cards, then put two cards from your hand on top of your library in any order.")
        self.library("bear", "sol-ring", "forest")
        self.cast("tester", "G", "Pass", "Pass", "Bear", "Sol Ring", passes=0)
        self.assertEqual(names(self.game, "hand", 0), ["forest"])
        self.assertEqual(names(self.game, "library", 0)[-1], "bear")


class ManaTest(Wordings):
    def adds(self):
        return sorted("".join(m) for a in self.game.available_actions(0) if a["action"] == "mana" for m in a["adds"])

    def test_three_of_one_color(self):
        self.permanent("{T}, Sacrifice Tester: Add three mana of any one color.", "Artifact")
        self.assertEqual(self.adds(), ["BBB", "GGG", "RRR", "UUU", "WWW"])

    def test_two_in_any_combination(self):
        self.permanent("{T}: Add two mana in any combination of colors.", "Artifact")
        self.assertEqual(len(self.adds()), 15)

    def test_colors_lands_could_produce(self):
        self.permanent("{T}: Add one mana of any color that a land an opponent controls could produce.", "Land")
        self.assertEqual(self.adds(), [])
        self.put("forest", 1)
        self.assertEqual(self.adds(), ["G"])

    def test_only_if_you_control_a_land_type(self):
        self.permanent("{T}: Add {C}.\n{T}: Add {W}. Activate only if you control a Forest or a Plains.", "Land")
        self.assertEqual(self.adds(), ["C"])
        self.put("forest")
        self.assertIn("W", self.adds())

    def test_doesnt_untap(self):
        obj = self.permanent("Tester doesn't untap during your untap step.", "Artifact")
        obj.tapped = True
        self.game.state.step = "untap"
        self.do({"action": "untap", "object": obj.id})
        self.assertTrue(obj.tapped)
        self.game.state.step = "main-1"
        self.do({"action": "untap", "object": obj.id})
        self.assertFalse(obj.tapped)


class MechanicTest(Wordings):
    """Keyword abilities that whole groups of cards share."""

    def attack_step(self, *creatures):
        for c in creatures:
            self.game.happened("attack", object=c.id, by=c.controller, defender=1 - c.controller, amount=len(creatures))
        self.game._react()

    def test_prowess(self):
        obj = self.permanent("Prowess", keywords=["Prowess"])
        self.put("lightning-bolt", zone="hand")
        self.pool("R")
        run(self.game.priority(), "Cast Lightning Bolt", "Player 1", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.size(obj), (3, 3))

    def test_changeling(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Changeling", pt=(1, 1), subtypes=["Shapeshifter"], keywords=["Changeling"]))
        obj = self.put("tester")
        self.put("elvish-archdruid")
        self.assertEqual(self.size(obj), (2, 2))

    def test_flashback(self):
        self.custom("Draw a card.\nFlashback {G}{G}")
        self.put("tester", zone="graveyard")
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.pool("GG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), names(self.game, "exile")), (1, ["tester"]))

    def test_convoke(self):
        self.custom("Convoke\nDraw a card.", cost="{1}{G}", keywords=["Convoke"])
        self.put("tester", zone="hand")
        bears = [self.put("bear"), self.put("bear")]
        self.assertEqual(self.offered(), [])  # Bear has no colour here, so it can't pay for {G}
        self.pool("G")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), sum(b.tapped for b in bears), self.game.state.players[0].pool), (1, 1, []))

    def test_affinity(self):
        self.custom("Affinity for artifacts\nDraw a card.", cost="{3}{G}", keywords=["Affinity"])
        self.put("tester", zone="hand")
        self.pool("GG")
        self.put("sol-ring").tapped = True
        self.assertEqual(self.offered(), [])
        self.put("sol-ring").tapped = True
        self.assertEqual(self.offered(), ["Cast Tester {1}{G}"])

    def test_storm(self):
        self.custom("Each opponent loses 1 life.\nStorm", keywords=["Storm"])
        self.game.state.players[0].spells = self.game.state.players[1].spells = 1
        self.cast("tester", "G", passes=10)
        self.assertEqual(self.life(1), 37)

    def test_cascade(self):
        self.custom("Cascade", "Creature", cost="{3}{G}", pt=(2, 2), keywords=["Cascade"])
        self.cards["tester"]["faces"][0]["manaCost"]["manaValue"] = 4
        for key in ("bear", "lightning-bolt", "forest", "forest"):
            self.put(key, zone="library")
        before = len(self.game.state.library(0))
        self.cast("tester", "GGGG", "Pass", "Pass", "Cast Lightning Bolt", "Player 1", passes=4)
        self.assertEqual((self.life(1), len(self.game.state.library(0))), (37, before - 1))
        self.assertEqual(names(self.game, "exile"), [])

    def test_evoke(self):
        self.custom("When Tester enters, draw a card.\nEvoke {G}", "Creature", cost="{4}{G}", pt=(2, 2), keywords=["Evoke"])
        self.put("tester", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Cast Tester (evoke)", "Pass", "Pass", "tester", *["Pass"] * 6)
        self.assertEqual((self.hand(), self.graveyard()), (1, ["tester"]))

    def test_an_ability_used_once_in_a_game(self):
        self.permanent("Power-up — {3}{G}: Put a +1/+1 counter on Tester. (Activate each power-up ability only once. Reduce the "
                       "cost by its mana cost if it entered this turn.)", cost="{1}{G}", keywords=["Power-up"])
        self.pool("GGGGGGGG")
        self.assertEqual(self.offered(), ["Activate Tester {3}{G}"])
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.do({"action": "end-turn"})
        self.assertEqual(self.offered(), [])
        self.enter("tester")
        self.assertEqual(self.offered(), ["Activate Tester {2}"])

    def test_blight(self):
        self.permanent("When Tester enters, each opponent blights 1.")
        bear = self.put("bear", 1)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        run(self.game.resolve_top(), "Bear")
        self.assertEqual(self.size(bear), (1, 1))

    def test_earthbend(self):
        self.permanent("When Tester enters, earthbend 2.")
        land = self.put("forest")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle(), "Forest")
        run(self.game.resolve_top())
        self.assertEqual(self.size(land), (2, 2))
        self.assertLessEqual({"Land", "Creature"}, set(self.seen(land)["types"]))
        self.do({"action": "destroy", "object": land.id})
        self.resolve()
        back, = [o for o in self.game.state.permanents() if o.card.key == "forest"]
        self.assertTrue(back.tapped)
        self.assertNotIn("Creature", self.seen(back)["types"])

    def test_connive(self):
        obj = self.permanent("Whenever Tester attacks, it connives.")
        self.put("sol-ring", zone="hand")
        self.attack_step(obj)
        run(self.game.settle())
        run(self.game.resolve_top(), "Sol Ring")
        self.assertEqual(self.size(obj), (3, 3))
        self.attack_step(obj)
        run(self.game.settle())
        run(self.game.resolve_top(), "Forest")
        self.assertEqual(self.size(obj), (3, 3))

    def test_amass(self):
        self.custom("Amass Goblins 2.")
        self.cast("tester", "G")
        self.cast("tester", "G", "Pass", "Pass", "Goblin Army", passes=2)
        army, = [o for o in self.game.state.permanents() if o.card.token]
        self.assertEqual(self.size(army), (4, 4))

    def test_empower_jace(self):
        self.custom("Empower Jace 4.")
        self.cast("tester", "G")
        jace, = [o for o in self.game.state.permanents() if o.card.token]
        self.assertEqual(jace.counters["loyalty"], 4)
        run(self.game.priority(), "Activate Jace [-3]", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), jace.counters["loyalty"]), (1, 1))

    def test_crew(self):
        obj = self.permanent("Trample\nCrew 3", "Artifact", subtypes=["Vehicle"], keywords=["Trample", "Crew"])
        self.cards["tester"]["faces"][0].update(power={"raw": "4", "value": 4}, toughness={"raw": "4", "value": 4})
        first = self.put("bear")
        self.assertEqual(self.offered(), [])
        second = self.put("bear")
        run(self.game.priority(), "Activate Tester", "Bear", "Bear", "Pass", "Pass", "Pass", "Pass")
        self.assertTrue(first.tapped and second.tapped)
        self.assertIn("Creature", self.seen(obj)["types"])
        self.do({"action": "end-turn"})
        self.assertNotIn("Creature", self.seen(obj)["types"])

    def test_station(self):
        obj = self.permanent("Station (Tap another creature you control.)\n2+ | Flying", "Artifact", subtypes=["Spacecraft"],
                             keywords=["Station", "Flying"])
        self.cards["tester"]["faces"][0].update(power={"raw": "4", "value": 4}, toughness={"raw": "4", "value": 4})
        self.put("bear")
        self.assertNotIn("Creature", self.seen(obj)["types"])
        run(self.game.priority(), "Activate Tester", "Bear", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(obj.counters["charge"], 2)
        self.assertIn("Creature", self.seen(obj)["types"])
        self.assertIn("flying", self.seen(obj)["keywords"])


class CopyTest(Wordings):
    def test_a_token_copy(self):
        self.custom("Create a token that's a copy of target creature you control. It gains haste until end of turn.")
        mystic = self.put("llanowar-elves")
        self.cast("tester", "G", f"#{mystic.id}")
        token, = [o for o in self.game.state.permanents() if o.card.token]
        self.assertIn("haste", self.seen(token)["keywords"])
        self.assertEqual(sum(a["action"] == "mana" for a in self.game.available_actions(0)), 2)

    def test_a_copy_that_isnt_legendary(self):
        self.custom("Create a token that's a copy of target creature you control, except it isn't legendary and it has haste.")
        norn = self.put("elesh-norn-grand-cenobite")
        self.cast("tester", "G", f"#{norn.id}")
        self.assertEqual(len([o for o in self.game.state.permanents() if o.key == norn.key]), 2)

    def test_enter_as_a_copy(self):
        self.custom("You may have Tester enter as a copy of any creature on the battlefield.", "Creature", pt=(0, 0))
        elves = self.put("llanowar-elves", 1)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=[f"#{elves.id}"])
        mine, = [o for o in self.game.state.permanents() if o.controller == 0]
        self.assertEqual((self.size(mine), mine.key), ((1, 1), "llanowar-elves"))
        self.do({"action": "move", "object": mine.id, "to": "graveyard"})
        self.assertEqual(self.graveyard(), ["tester"])

    def test_a_copy_of_something_that_has_gone(self):
        self.permanent("When Tester enters, create a token that's a copy of it.")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        self.do({"action": "destroy", "object": self.game.state.became[obj.id]})
        run(self.game.resolve_top())
        self.assertEqual(self.tokens(), ["tester"])

    def test_nothing_to_copy(self):
        self.permanent("You may have Tester enter as a copy of a creature you control.", "Artifact")
        self.do({"action": "destroy", "object": self.game.state.permanents()[0].id})
        self.enter("tester")
        self.assertEqual([o.key for o in self.game.state.permanents()], ["tester"])

    def test_copies_enter_abilities(self):
        self.custom("You may have Tester enter as a copy of a creature you control.", "Creature", pt=(0, 0))
        sage = self.put("solemn-simulacrum")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=[f"#{sage.id}"])
        self.assertEqual(len(self.game.state.pending), 1)

    def test_copy_a_spell(self):
        self.custom("Copy target instant or sorcery spell you control. You may choose new targets for the copy.", "Instant")
        bolt = self.put("lightning-bolt", zone="stack")
        bolt.choices = {"targets": [{"mode": None, "slot": 1, "player": 1}]}
        self.cast("tester", "G", "Lightning Bolt", "Pass", "Pass", "Keep", passes=6)
        self.assertEqual(self.life(1), 34)


class ChoiceTest(Wordings):
    def test_a_creature_type(self):
        self.custom("As Tester enters, choose a creature type.\nCreatures you control of the chosen type get +1/+1.", "Artifact")
        bear, elves = self.put("bear"), self.put("llanowar-elves")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=["Bear"])
        self.assertEqual((self.size(bear), self.size(elves)), ((3, 3), (1, 1)))

    def test_a_color_for_a_land(self):
        self.custom("Tester enters tapped. As it enters, choose a color other than green.\n{T}: Add {G} or one mana of the chosen color.", "Land")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=["Black"])
        land, = self.game.state.permanents()
        self.assertTrue(land.tapped)
        land.tapped = False
        self.assertEqual(sorted("".join(m) for a in self.game.available_actions(0) if a["action"] == "mana" for m in a["adds"]), ["B", "G"])

    def test_mana_for_the_chosen_type_only(self):
        self.custom("As Tester enters, choose a creature type.\n{T}: Add {C}.\n{T}: Add one mana of any color. Spend this mana only to "
                    "cast a creature spell of the chosen type.", "Land")
        obj = self.put("tester", zone="hand")
        self.put("llanowar-elves", zone="hand"), self.put("lightning-bolt", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=["Elf"])
        offered = [self.game.label(a) for a in self.game.available_actions(0)]
        self.assertTrue(any("Llanowar" in o for o in offered))
        self.assertFalse(any("Bolt" in o for o in offered))
        run(self.game.priority(), "Cast Llanowar Elves", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.game.state.players[0].pool, [])


class SpendTest(Wordings):
    def test_spells_that_cost_less(self):
        self.custom("Artifact spells you cast cost {1} less to cast.", "Artifact", cost="{2}")
        self.put("tester"), self.put("tester", zone="hand"), self.put("bear", zone="hand")
        self.pool("GG")
        offered = [self.game.label(a) for a in self.game.available_actions(0) if a["action"] == "cast"]
        self.assertEqual(sorted(offered), ["Cast Bear {1}{G}"] * 2 + ["Cast Tester {1}"])

    def test_opponents_spells_cost_more(self):
        self.permanent("Noncreature spells your opponents cast cost {1} more to cast.")
        self.put("lightning-bolt", zone="hand"), self.put("lightning-bolt", 1, "hand")
        self.pool("R"), self.pool("RR", 1)
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "cast" and a["card"] == "lightning-bolt"])
        action, = [a for a in self.game.available_actions(1) if a["action"] == "cast"]
        self.assertEqual(action["cost"], ["1", "R"])

    def test_it_costs_less_for_each(self):
        self.custom("This spell costs {1} less to cast for each creature you control.\nDraw a card.", cost="{3}{G}")
        self.put("tester", zone="hand"), self.put("bear"), self.put("bear")
        self.pool("GG")
        self.assertEqual(self.offered(), ["Cast Tester {1}{G}"])

    def test_an_ability_that_costs_less(self):
        self.permanent("{4}{G}: Draw a card. This ability costs {1} less to activate for each artifact you control.")
        self.put("sol-ring").tapped = True
        self.pool("GGGG")
        self.assertEqual(self.offered(), ["Activate Tester {3}{G}"])


    def test_an_ability_from_hand_that_costs_less(self):
        self.custom("Channel — {3}{G}, Discard this card: Draw a card. This ability costs {1} less to activate for each legendary "
                    "creature you control.", "Land", keywords=["Channel"])
        self.put("tester", zone="hand"), self.put("elesh-norn-grand-cenobite")
        self.pool("GGG")
        self.assertIn("Activate Tester {2}{G}", self.offered())


class ReplacementTest(Wordings):
    def test_one_more_counter(self):
        self.permanent("If one or more +1/+1 counters would be put on a creature you control, that many plus one +1/+1 counters are "
                       "put on it instead.", "Enchantment")
        bear, theirs = self.put("bear"), self.put("bear", 1)
        self.do(*({"action": "add-counters", "object": o.id, "counters": {"+1/+1": 2}} for o in (bear, theirs)))
        self.assertEqual((bear.counters["+1/+1"], theirs.counters["+1/+1"]), (3, 2))
        self.do({"action": "add-counters", "object": bear.id, "counters": {"+1/+1": -1}})
        self.assertEqual(bear.counters["+1/+1"], 2)

    def test_two_effects_each_apply_once(self):
        self.permanent("If one or more +1/+1 counters would be put on a creature you control, twice that many +1/+1 counters are put on "
                       "that creature instead.", "Enchantment")
        self.put("tester")
        bear = self.put("bear")
        self.do({"action": "add-counters", "object": bear.id, "counters": {"+1/+1": 1}}, choices=["tester"])
        self.assertEqual(bear.counters["+1/+1"], 4)

    def test_twice_as_many_tokens(self):
        self.permanent("If one or more tokens would be created under your control, twice that many of those tokens are created instead.",
                       "Enchantment")
        self.do({"action": "create-token", "player": 0, "name": "Elf", "types": ["Creature"], "power": 1, "toughness": 1, "count": 2})
        self.assertEqual(len(self.tokens()), 4)

    def test_double_damage(self):
        self.permanent("If a source you control would deal damage to an opponent or a permanent an opponent controls, it deals double "
                       "that damage instead.")
        bear = self.put("bear")
        self.do({"action": "damage", "source": bear.id, "player": 1, "amount": 2}, {"action": "damage", "source": bear.id, "player": 0, "amount": 2})
        self.assertEqual((self.life(1), self.life(0)), (36, 38))

    def test_lands_enter_tapped(self):
        self.permanent("Creatures your opponents control enter tapped.", "Enchantment")
        self.assertEqual([self.enter("bear", player=p).tapped for p in (0, 1)], [False, True])


class PermissionTest(Wordings):
    def test_play_the_exiled_card_this_turn(self):
        self.custom("Exile the top card of your library. You may play that card this turn.")
        self.put("forest", zone="library")
        self.cast("tester", "G", passes=2)
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "play-land"])
        self.do({"action": "end-turn"})
        self.assertFalse([a for a in self.game.available_actions(0) if a["action"] == "play-land"])

    def test_until_the_end_of_your_next_turn(self):
        self.custom("Exile the top two cards of your library. Until the end of your next turn, you may play those cards.")
        self.cast("tester", "G", passes=2)
        self.do({"action": "end-turn"})
        self.assertTrue(self.game.board.facts("permit"))
        self.game.expire("next-turn", 0)
        self.game.start_lasting(0)
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "play-land"])
        self.do({"action": "end-turn"})
        self.assertFalse(self.game.board.facts("permit"))

    def test_lands_from_the_graveyard(self):
        self.permanent("You may play lands from your graveyard.")
        self.put("forest", zone="graveyard"), self.put("bear", zone="graveyard")
        self.assertEqual([a["action"] for a in self.game.available_actions(0) if a["action"] != "mana" and a["card"] == "forest"], ["play-land"])

    def test_cast_itself_from_the_graveyard(self):
        self.custom("You may cast Tester from your graveyard as long as you control a Bear.", "Creature", pt=(2, 2))
        self.put("tester", zone="graveyard")
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.put("bear")
        self.assertEqual(self.offered(), ["Cast Tester {G}"])

    def test_spells_as_though_they_had_flash(self):
        self.permanent("You may cast creature spells as though they had flash.")
        self.game.state.active = 1
        self.put("bear", zone="hand"), self.put("nights-whisper", zone="hand")
        self.pool("GGBB")
        self.assertEqual([a["card"] for a in self.game.available_actions(0) if a["action"] == "cast" and a["card"] != "bear"], [])
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "cast"])

    def test_opponents_cant_cast(self):
        self.permanent("Your opponents can't cast spells during your turn.")
        self.put("lightning-bolt", 1, "hand")
        self.pool("R", 1)
        self.assertEqual(self.game.available_actions(1), [])
        self.game.state.active = 1
        self.assertTrue(self.game.available_actions(1))


class SizeTest(Wordings):
    def test_power_and_toughness_equal_to_a_number(self):
        obj = self.permanent("Tester's power and toughness are each equal to the number of creatures you control.", pt=(None, None))
        self.put("bear")
        self.assertEqual(self.size(obj), (2, 2))

    def test_equal_to_cards_in_hand(self):
        obj = self.permanent("Tester's power and toughness are each equal to the number of cards in your hand.", pt=(None, None))
        self.put("bear", zone="hand"), self.put("bear", zone="hand"), self.put("bear", zone="hand")
        self.assertEqual(self.size(obj), (3, 3))

    def test_plus_x_where_x_is(self):
        obj = self.permanent("Tester gets +X/+0, where X is the number of artifacts you control.")
        self.put("sol-ring")
        self.assertEqual(self.size(obj), (3, 2))

    def test_devotion(self):
        self.custom("Each opponent loses X life, where X is your devotion to green.")
        self.put("bear"), self.put("bear")
        self.cast("tester", "G")
        self.assertEqual(self.life(1), 38)

    def test_not_a_creature_without_devotion(self):
        obj = self.permanent("As long as your devotion to green is less than two, Tester isn't a creature.", cost="{G}")
        self.assertNotIn("Creature", self.seen(obj)["types"])
        self.put("bear")
        self.assertIn("Creature", self.seen(obj)["types"])

    def test_becomes_a_creature(self):
        obj = self.permanent("{G}: Tester becomes a 3/2 white Bird artifact creature with flying until end of turn.", "Artifact")
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        seen = self.seen(obj)
        self.assertEqual((self.size(obj), seen["colors"], seen["subtypes"]), ((3, 2), ["W"], ["Bird"]))
        self.assertIn("flying", seen["keywords"])

    def test_every_land_is_a_swamp(self):
        self.permanent("Each land is a Swamp in addition to its other land types.", "Enchantment")
        self.put("forest")
        self.assertEqual(sorted(m[0] for a in self.game.available_actions(0) for m in a.get("adds", [])), ["B", "G"])

    def test_creatures_that_tap_for_mana(self):
        self.permanent('Creatures you control have "{T}: Add {G}."', "Enchantment")
        self.put("bear")
        self.assertEqual(sum(a["action"] == "mana" for a in self.game.available_actions(0)), 1)

    def test_equipped_creature_has_protection(self):
        self.permanent("Equipped creature gets +2/+2 and has protection from red and from blue.\nEquip {2}", "Artifact", subtypes=["Equipment"])
        bear = self.put("bear")
        self.do({"action": "attach", "object": self.game.state.permanents()[0].id, "host": bear.id})
        self.assertLessEqual({"protection-from-R", "protection-from-U"}, set(self.seen(bear)["keywords"]))


class InsteadTest(Wordings):
    def test_a_bigger_effect_instead(self):
        text = "Tester deals 1 damage to target creature. If you control an artifact, it deals 5 damage to that creature instead."
        for artifact, damage in ((False, 1), (True, 5)):
            self.custom(text)
            wall = self.put("bear", 1)
            wall.counters["+1/+1"] = 6
            if artifact:
                self.put("sol-ring")
            self.cast("tester", "G", f"#{wall.id}")
            self.assertEqual(wall.damage, damage)

    def test_you_and_target_opponent(self):
        self.custom("You and target opponent each draw two cards.")
        self.cast("tester", "G", "Player 1")
        self.assertEqual((self.hand(), self.hand(1)), (2, 2))

    def test_escalate(self):
        self.custom("Escalate {1}\nChoose one or more —\n• You gain 1 life.\n• Draw a card.", keywords=["Escalate"])
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual([len(p["modes"]) for a in self.game.available_actions(0) if a["card"] == "tester" for p in a["plays"]], [1, 1])

    def test_spree(self):
        self.custom("Spree\n+ {1} — You gain 1 life.\n+ {2} — Draw a card.", keywords=["Spree"])
        self.put("tester", zone="hand")
        self.pool("GG")
        self.assertEqual([p["text"] for a in self.game.available_actions(0) if a["card"] == "tester" for p in a["plays"]], ["You gain 1 life"])


class SharedPartsTest(Wordings):
    """Wordings that only needed a small part, each used by several cards."""

    def test_every_mode_may_destroy_a_group(self):
        self.custom("Choose two —\n• Destroy all artifacts.\n• Destroy all enchantments.\n• Destroy all creatures.")
        self.put("bear", 1), self.put("sol-ring", 1)
        self.cast("tester", "G", "Destroy all artifacts + Destroy all creatures")
        self.assertEqual(sorted(self.graveyard(1)), ["bear", "sol-ring"])

    def test_a_spacecrafts_keyword_need_not_be_listed(self):
        obj = self.permanent("Station (Tap.)\n3+ | Vigilance\n8+ | Flying", "Artifact", subtypes=["Spacecraft"], keywords=["Station"])
        obj.counters["charge"] = 3
        self.assertEqual((self.seen(obj)["types"], self.seen(obj)["keywords"]), (["Artifact"], ["station", "vigilance"]))
        obj.counters["charge"] = 8
        self.assertEqual((self.seen(obj)["types"], self.seen(obj)["keywords"]),
                         (["Artifact", "Creature"], ["station", "vigilance", "flying"]))

    def test_equipment_that_attaches_itself(self):
        self.permanent("When Tester enters, attach it to target creature you control. That creature gains haste until end of turn.\n"
                       "Equipped creature gets +1/+1.\nEquip {2}", "Artifact", subtypes=["Equipment"])
        bear = self.put("bear")
        self.enter("tester", "Bear")
        self.assertEqual(self.size(bear), (3, 3))
        self.assertIn("haste", self.seen(bear)["keywords"])

    def test_waterbend(self):
        self.permanent("Waterbend {3}: Draw a card.")
        self.put("bear"), self.put("bear")
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), sum(o.tapped for o in self.game.state.permanents())), (1, 2))

    def test_a_counter_that_gives_a_keyword(self):
        obj = self.permanent("{G}: Put an indestructible counter on Tester.")
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertIn("indestructible", self.seen(obj)["keywords"])

    def test_a_token_that_gains_haste_for_good(self):
        self.custom("Create a token that's a copy of target creature you control. That token gains haste. Sacrifice it at the "
                    "beginning of the next end step.")
        self.put("llanowar-elves")
        self.cast("tester", "G", "Llanowar Elves")
        token, = [o for o in self.game.state.permanents() if o.card.token]
        self.do({"action": "end-turn"})
        self.assertIn("haste", self.seen(token)["keywords"])

    def test_enters_untapped(self):
        self.permanent("Tester enters tapped unless you control a Bear.\nWhen Tester enters untapped, draw a card.", "Land")
        self.enter("tester")
        self.assertEqual(self.hand(), 0)
        self.put("bear")
        self.enter("tester")
        self.assertEqual(self.hand(), 1)

    def test_mana_spent_on_that_spell(self):
        text = "Whenever you cast an instant or sorcery spell, put a +1/+1 counter on Tester. If five or more mana was spent to cast that " \
               "spell, draw a card."
        for spent in (1, 5):
            self.permanent(text)
            self.new_game(tester=self.cards["tester"], spell=card("Big Spell", "Sorcery", f"{{{spent}}}", "You gain 1 life."))
            obj = self.put("tester")
            self.put("spell", zone="hand")
            self.pool("G" * spent)
            run(self.game.priority(), "Cast Big Spell", "Pass", "Pass", "Pass", "Pass")
            self.assertEqual((obj.counters["+1/+1"], self.hand()), (1, int(spent == 5)))

    def test_increment(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Increment (Whenever you cast a spell…)", pt=(1, 2), keywords=["Increment"]),
                      spell=card("Big Spell", "Sorcery", "{2}", "You gain 1 life."))
        obj = self.put("tester")
        for size in ((2, 3), (2, 3)):
            self.put("spell", zone="hand")
            self.pool("GG")
            run(self.game.priority(), "Cast Big Spell", "Pass", "Pass", "Pass", "Pass")
            self.assertEqual(self.size(obj), size)

    def test_as_long_as_it_has_counters(self):
        obj = self.permanent("As long as there are three or more growth counters on Tester, creatures you control get +3/+3.")
        obj.counters["growth"] = 2
        self.assertEqual(self.size(obj), (2, 2))
        obj.counters["growth"] = 3
        self.assertEqual(self.size(obj), (5, 5))

    def test_creatures_target_player_controls(self):
        self.custom("Creatures target player controls get +1/+1 and gain haste until end of turn.")
        mine, theirs = self.put("bear"), self.put("bear", 1)
        self.cast("tester", "G", "Player 1")
        self.assertEqual((self.size(mine), self.size(theirs)), ((2, 2), (3, 3)))

    def test_flash_for_the_turn(self):
        self.custom("You may cast spells this turn as though they had flash.")
        self.cast("tester", "G")
        self.game.state.active = 1
        self.put("bear", zone="hand")
        self.pool("GG")
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "cast"])
        self.do({"action": "end-turn"})
        self.assertFalse([a for a in self.game.available_actions(0) if a["action"] == "cast"])

    def test_mutagen(self):
        self.custom("Create a Mutagen token.")
        bear = self.put("bear")
        self.cast("tester", "G")
        self.pool("G")
        run(self.game.priority(), "Activate Mutagen", "Bear", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.size(bear), self.tokens()), ((3, 3), []))

    def test_other_than_itself(self):
        obj = self.permanent("Bears you control other than Tester get +1/+1.", subtypes=["Bear"])
        self.assertEqual((self.size(obj), self.size(self.put("bear"))), ((2, 2), (3, 3)))

    def test_untaps_in_other_players_untap_steps(self):
        self.permanent("Untap all creatures you control during each other player's untap step.", "Enchantment")
        bear = self.put("bear")
        bear.tapped = True
        self.game.state.active = 1
        self.game.state.step = "untap"
        self.game.happened("begin-step", step="untap", player=1)
        self.game._react()
        run(self.game.carry_out([]))
        self.assertFalse(bear.tapped)

    def test_a_target_an_opponent_chose(self):
        obj = self.permanent("Whenever Tester becomes the target of a spell or ability an opponent controls, draw a card.")
        for player, cards in ((0, 0), (1, 1)):
            self.game.happened("become-target", object=obj.id, by=player)
            self.game._react()
            run(self.game.settle())
            while self.game.state.zone("stack"):
                run(self.game.resolve_top())
            self.assertEqual(self.hand(), cards)

    def test_blight_as_a_price(self):
        self.permanent("When Tester enters, you may blight 2. If you do, draw a card.")
        bear = self.put("bear")
        self.enter_and_answer("Yes", "Bear")
        self.assertEqual((self.hand(), self.graveyard()), (1, ["bear"]))

    def enter_and_answer(self, *choices):
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        run(self.game.resolve_top(), *choices)
        run(self.game.settle())

    def test_blight_or_pay(self):
        self.custom("As an additional cost to cast this spell, blight 1 or pay {3}.\nDraw a card.")
        bear = self.put("bear")
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(len(self.offered()), 1)
        run(self.game.priority(), "Cast Tester", "Bear", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), self.size(bear)), (1, (1, 1)))


class TwoPartTest(Wordings):
    def two(self, first, second, layout):
        data = card("Tester", *first, layout=layout)
        data["faces"].append(card("Other Half", *second)["faces"][0])
        self.new_game(tester=data)
        return self.put("tester", zone="hand")

    def test_adventure(self):
        other = card("Other Half", "Sorcery", "{G}", "Draw a card.", subtypes=["Adventure"])["faces"][0]
        data = card("Tester", "Creature", "{1}{G}", "", pt=(2, 2), layout="adventure")
        data["faces"].append(other)
        self.new_game(tester=data)
        self.put("tester", zone="hand")
        self.pool("GGG")
        run(self.game.priority(), "Cast Other Half", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), names(self.game, "exile")), (1, ["tester"]))
        self.assertEqual([self.game.label(a) for a in self.game.available_actions(0) if a["action"] == "cast" and a["card"] != "bear"],
                         ["Cast Tester {1}{G}"])
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual([o.key for o in self.game.state.permanents()], ["tester"])

    def test_either_half_of_a_split_card(self):
        self.two(("Instant", "{G}", "Draw a card."), ("Sorcery", "{G}", "You gain 2 life."), "split")
        self.pool("G")
        run(self.game.priority(), "Cast Other Half", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.life(), self.graveyard()), (42, ["tester"]))


class PreparedTest(Wordings):
    """Creatures that may cast a copy of their second half while they are prepared (rule 723)."""

    def prepared(self, text="This creature enters prepared.", spell=("Sorcery", "{G}", "You gain 1 life."), **extra):
        data = card("Tester", "Creature", "{1}{G}", text, pt=(2, 2), layout="prepare", keywords=["Prepared"])
        data["faces"].append(card("Other Half", *spell)["faces"][0])
        self.new_game(tester=data, **extra)

    def casts(self, player=0):
        return [a for a in self.game.available_actions(player) if a["action"] == "cast" and a["card"] == "other-half"]

    def test_casting_the_copy_unprepares_it(self):
        self.prepared()
        obj = self.enter("tester")
        self.pool("GG")
        self.assertEqual(len(self.casts()), 1)
        run(self.game.priority(), "Cast Other Half", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.life(), self.casts(), self.game.state.zone("exile"), obj.prepared), (41, [], [], None))
        self.assertEqual(self.game.state.players[0].spells, 1)

    def test_it_costs_mana_and_keeps_its_timing(self):
        self.prepared()
        self.enter("tester")
        self.assertEqual(self.casts(), [])
        self.pool("G")
        self.game.state.step = "upkeep"
        self.assertEqual(self.casts(), [])
        self.prepared(spell=("Instant", "{G}", "You gain 1 life."))
        self.enter("tester")
        self.pool("G")
        self.game.state.step = "upkeep"
        self.assertEqual(len(self.casts()), 1)

    def test_only_from_the_battlefield(self):
        self.prepared()
        self.put("tester", zone="hand")
        self.pool("GG")
        self.assertEqual(self.casts(), [])

    def test_the_copy_goes_when_the_creature_does(self):
        self.prepared()
        obj = self.enter("tester")
        self.pool("G")
        self.do({"action": "destroy", "object": obj.id})
        run(self.game.settle())
        self.assertEqual((self.casts(), self.game.state.zone("exile")), ([], []))

    def test_whoever_controls_it_may_cast_it(self):
        self.prepared()
        obj = self.enter("tester")
        obj.controller, self.game.state.active = 1, 1
        self.pool("G"), self.pool("G", 1)
        self.assertEqual((len(self.casts()), len(self.casts(1))), (0, 1))

    def test_becoming_prepared_once(self):
        self.prepared("{T}: This creature becomes prepared.")
        self.put("tester")
        for _ in range(2):
            run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
            self.game.state.permanents()[0].tapped = False
        self.assertEqual(len(self.game.state.zone("exile")), 1)

    def test_target_creature_becomes_prepared_or_unprepared(self):
        for word, copies in (("prepared", 1), ("unprepared", 0)):
            self.prepared("", maker=card("Maker", "Sorcery", "{G}", f"Target creature becomes {word}."))
            obj, bear = self.put("tester"), self.put("bear")
            if word == "unprepared":
                self.do({"action": "prepare", "object": obj.id})
            self.cast("maker", "G", "Tester")
            self.assertEqual(len(self.game.state.zone("exile")), copies)
            self.cast("maker", "G", "Bear")  # it has no spell, so nothing happens
            self.assertIsNone(bear.prepared)

    def test_in_your_upkeep_unless_it_is_already(self):
        self.prepared("At the beginning of your upkeep, if this creature isn't prepared, it becomes prepared.")
        obj = self.put("tester")
        for waiting in (1, 0):
            self.game.happened("begin-step", step="upkeep", player=0)
            self.game.state.step = "upkeep"
            self.game._react()
            self.assertEqual(len(self.game.state.pending), waiting)
            while self.game.state.pending or self.game.state.zone("stack"):
                self.resolve()
        self.assertTrue(obj.prepared)

    def test_a_token_copy_enters_prepared_too(self):
        self.prepared()
        obj = self.put("tester")
        self.do({"action": "create-token", "player": 0, "copy": obj.id, "count": 1})
        self.pool("G")
        self.assertEqual(len(self.casts()), 1)


class SneakTest(Wordings):
    """Sneak (rule 702.190)."""

    def ready(self, text, types="Creature", blocked=False, step="declare-blockers", **details):
        self.custom("Sneak {G}\n" + text, types, cost="{4}{G}", keywords=["Sneak"], pt=(3, 3) if types == "Creature" else None, **details)
        self.bear = self.put("bear")
        self.bear.tapped = True
        self.game.state.step = step
        self.game.state.attacks = {self.bear.id: combat.Attack(1, blocked=blocked)}
        self.put("tester", zone="hand")
        self.pool("G")

    def test_it_attacks_what_the_returned_creature_did(self):
        self.ready("When Tester enters, if its sneak cost was paid, you gain 1 life.")
        run(self.game.priority(), "Cast Tester", "Bear", *["Pass"] * 4)
        new, = self.game.state.permanents()
        self.assertEqual((new.key, new.tapped, self.hand(), self.life()), ("tester", True, 1, 41))
        self.assertEqual(self.game.state.attacks[new.id], combat.Attack(1, blocked=False))
        run(combat.deal_damage(self.game, first=False))
        self.assertEqual(self.life(1), 37)

    def test_only_in_your_declare_blockers_step_with_an_unblocked_attacker(self):
        for details in ({"blocked": True}, {"step": "main-1"}, {"step": "combat-damage"}):
            self.ready("", **details)
            self.assertEqual(self.offered(), [], details)
        self.ready("")
        self.game.state.active = 1
        self.assertEqual(self.offered(), [])

    def test_a_sorcery(self):
        self.ready("You gain 2 life.", "Sorcery")
        run(self.game.priority(), "Cast Tester", "Bear", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand()), (42, 1))

    def test_cast_normally_it_does_not_attack(self):
        self.ready("When Tester enters, if its sneak cost was paid, you gain 1 life.", step="main-2")
        self.game.state.attacks = {}
        self.pool("GGGGG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass")
        self.assertEqual((self.life(), self.game.state.attacks), (40, {}))

    def test_tokens_that_enter_attacking(self):
        self.custom("Create two 1/1 white Ninja creature tokens that are tapped and attacking.")
        self.put("bear")
        self.game.state.step = "declare-blockers"
        self.game.state.attacks = {self.game.state.permanents()[0].id: combat.Attack(1, blocked=False)}
        self.put("tester", zone="stack")
        run(self.game.resolve_top())
        self.assertEqual([a.defender for a in self.game.state.attacks.values()], [1, 1, 1])
        self.assertEqual([o.tapped for o in self.game.state.permanents() if o.card.token], [True, True])


    def test_tokens_that_attack_if_it_was_sneaked(self):
        for paid, tapped in (("sneak", True), (None, False)):
            self.ready("Create a 1/1 white Ninja creature token. If this spell's sneak cost was paid, it enters tapped and attacking.", "Sorcery")
            spell = self.put("tester", zone="stack")
            spell.choices = {"paid": paid}
            run(self.game.resolve_top())
            token, = [o for o in self.game.state.permanents() if o.card.token]
            self.assertEqual((token.tapped, token.id in self.game.state.attacks), (tapped, tapped))


class TeamworkTest(Wordings):
    """Teamwork (rule 702.194)."""

    def test_tapping_enough_power_changes_what_it_does(self):
        self.custom("Teamwork 3\nYou gain 1 life. If this spell was cast using teamwork, draw a card.", keywords=["Teamwork"])
        bears = self.put("bear"), self.put("bear")
        bears[0].ready = False  # it isn't a {T} cost, so this doesn't matter
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(len(self.offered()), 2)
        run(self.game.priority(), "teamwork", "Bear", "Bear", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand(), [b.tapped for b in bears]), (41, 1, [True, True]))

    def test_not_without_enough_power(self):
        self.custom("Teamwork 3\nYou gain 1 life.", keywords=["Teamwork"])
        self.put("bear")
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(len(self.offered()), 1)

    MODES = "Choose one. If this spell was {how}, choose both instead.\n• You gain 1 life.\n• Draw a card."

    def test_both_modes(self):
        self.custom("Teamwork 2\n" + self.MODES.format(how="cast using teamwork"), keywords=["Teamwork"])
        self.put("bear")
        self.put("tester", zone="hand")
        self.pool("G")
        run(self.game.priority(), "teamwork", "You gain 1 life + Draw", "Bear", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand()), (41, 1))

    def test_one_mode_without_it(self):
        self.custom("Teamwork 2\n" + self.MODES.format(how="cast using teamwork"), keywords=["Teamwork"])
        self.cast("tester", "G", "You gain 1 life")
        self.assertEqual((self.life(), self.hand()), (41, 0))

    def test_both_modes_if_kicked(self):
        self.custom("Kicker {G}\n" + self.MODES.format(how="kicked"), keywords=["Kicker"])
        self.put("tester", zone="hand")
        self.pool("GG")
        run(self.game.priority(), "kicker", "You gain 1 life + Draw", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand()), (41, 1))


class AttackCostTest(Wordings):
    """Costs to attack (rules 508.1d and 508.1g to j)."""
    TAX = "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you."

    def taxed(self, text=TAX, attackers=2, lands=0, **extra):
        self.new_game(tester=card("Tester", "Enchantment", "{G}", text), **extra)
        self.put("tester", 1)
        self.bears = [self.put("bear") for _ in range(attackers)]
        self.lands(lands)

    def attack(self, *choices):
        asked, declared = run(combat.declare_attackers(self.game), *choices)
        return [len(d.options) for d in asked]

    def untapped(self):
        return sum(not o.tapped for o in self.game.state.permanents() if o.key == "forest")

    def test_nobody_attacks_without_the_mana(self):
        self.taxed(lands=1)
        self.assertEqual(self.attack(), [])

    def test_it_is_paid_for_each_attacker(self):
        self.taxed(lands=5)
        self.attack("Bear", "Bear")
        self.assertEqual((self.untapped(), len(self.game.state.attacks)), (1, 2))

    def test_only_as_many_as_can_be_paid_for(self):
        self.taxed(lands=3)
        self.attack("Bear")  # the second can't be paid for, so there is nothing more to ask
        self.assertEqual((self.untapped(), len(self.game.state.attacks)), (1, 1))

    def test_two_of_them_add_up(self):
        self.taxed(lands=4, attackers=1)
        self.put("tester", 1)
        self.attack("Bear")
        self.assertEqual(self.untapped(), 0)

    def test_a_creature_is_never_made_to_pay(self):
        rage = card("Rage", "Enchantment", "{G}", "Creatures you control attack each combat if able.")
        self.taxed(lands=2, attackers=1, rage=rage)
        self.put("rage")
        self.assertEqual(self.attack("Done"), [2])

    def test_planeswalkers(self):
        jace = card("Jace", "Planeswalker", "{U}", subtypes=["Jace"])
        for more, options in (("", 1), (" or planeswalkers you control", 0)):
            self.taxed(self.TAX.replace("you unless", f"you{more} unless").replace("creature they control that's attacking you", "of those creatures"),
                       attackers=1, jace=jace)
            self.put("jace", 1).counters["loyalty"] = 3
            decision = next(combat.declare_attackers(self.game), None)
            self.assertEqual(len([o for o in decision.options if "attacks" in o.label]) if decision else 0, options)

    def test_an_amount_that_is_counted(self):
        self.taxed("Creatures can't attack you or planeswalkers you control unless their controller pays {X} for each of those creatures, "
                   "where X is the number of enchantments you control.", attackers=1, lands=3)
        self.put("tester", 1)
        self.attack()  # two of them, each asking for two
        self.assertEqual(self.untapped(), 3)
        self.lands(1)
        self.attack("Bear")
        self.assertEqual(self.untapped(), 0)

    def test_an_attacker_cannot_tap_for_the_mana(self):
        elf = card("Mana Elf", "Creature", "{G}", "{T}: Add {G}.", pt=(1, 1))
        self.taxed(attackers=0, lands=1, elf=elf)
        self.put("elf")
        self.assertEqual(self.attack(), [])
        bear = self.put("bear")
        self.attack("Bear")
        self.assertEqual(list(self.game.state.attacks), [bear.id])

    def test_its_controller_attacks_freely(self):
        self.taxed(attackers=0)
        self.put("bear", 1)
        self.game.state.active = 1
        self.attack("Bear")
        self.assertEqual(len(self.game.state.attacks), 1)


class WardTest(Wordings):
    """Ward with costs other than mana (rule 702.21a): counter it unless that player pays."""

    def warded(self, cost, mine="", **extra):
        """A Tester with this ward, which their Lightning Bolt has just targeted. They have a Forest and a Bear."""
        self.new_game(tester=card("Tester", "Creature", "{G}", f"Ward\u2014{cost}{mine}", pt=(2, 2), keywords=["Ward"]), **extra)
        self.tester = self.put("tester")
        self.theirs = [self.put("forest", 1), self.put("bear", 1)]

    def bolt(self, *choices, target=None):
        target = target or self.tester
        self.put("lightning-bolt", 1, "hand")
        self.pool("R", 1)
        asked, _ = run(self.game.priority(), "Pass", "Cast Lightning Bolt", f"#{target.id}", "Pass", "Pass", *choices)
        return [d for d in asked if d.kind == "offer"]

    def alive(self, obj=None):
        return (obj or self.tester).id in self.game.state.objects

    def test_paying_life(self):
        self.warded("Pay 3 life.")
        offer, = self.bolt("3 life")
        self.assertEqual(offer.player, 1)
        self.assertEqual((self.life(1), self.alive()), (37, False))

    def test_not_paying_counters_it(self):
        self.warded("Pay 3 life.")
        self.bolt("Don't")
        self.assertEqual((self.life(1), self.alive(), names(self.game, "graveyard", 1)), (40, True, ["lightning-bolt"]))

    def test_life_they_do_not_have_cannot_be_paid(self):
        self.warded("Pay 3 life.")
        self.game.state.players[1].life = 2
        self.assertEqual(self.bolt(), [])
        self.assertTrue(self.alive())

    def test_mana_and_life_together(self):
        self.warded("{1}, Pay 2 life.")
        self.bolt("{1} and 2 life")
        self.assertEqual((self.life(1), self.theirs[0].tapped, self.alive()), (38, True, False))

    def test_discarding_a_card_of_their_own(self):
        self.warded("Discard a card.")
        self.put("sol-ring", zone="hand"), self.put("bear", 1, "hand")
        self.bolt("Yes", "Bear")
        self.assertEqual((self.hand(), self.hand(1), self.alive()), (1, 0, False))

    def test_an_empty_hand_cannot_pay_a_discard(self):
        self.warded("Discard a card.")
        self.put("sol-ring", zone="hand")
        self.assertEqual(self.bolt(), [])
        self.assertTrue(self.alive())

    def test_discarding_a_card_of_some_types(self):
        self.warded("Discard an enchantment, instant, or sorcery card.")
        self.put("bear", 1, "hand")
        self.assertEqual(self.bolt(), [])
        self.put("negate", 1, "hand")
        self.bolt("Yes", "Negate")
        self.assertFalse(self.alive())

    def test_sacrificing_a_creature_of_their_own(self):
        self.warded("Sacrifice a creature.")
        self.put("bear")
        self.bolt("Yes", f"#{self.theirs[1].id}")
        self.assertEqual((self.alive(self.theirs[1]), self.alive()), (False, False))

    def test_sacrificing_several(self):
        self.warded("Sacrifice three permanents.")
        self.assertEqual(self.bolt(), [])
        self.lands(1, 1)
        self.bolt("Yes", "Bear", "Forest", "Forest")
        self.assertFalse(self.alive())

    def test_life_equal_to_its_power(self):
        self.warded("Pay life equal to this creature's power.")
        self.tester.counters["+1/+1"] = 3
        self.bolt("5 life")
        self.assertEqual(self.life(1), 35)

    def test_blight(self):
        self.warded("Blight 1.")
        self.bolt("Yes", "Bear")
        self.assertEqual(self.size(self.theirs[1]), (1, 1))

    def test_waterbend(self):
        self.warded("Waterbend {2}.")
        self.bolt("{2}")
        self.assertEqual(([o.tapped for o in self.theirs], self.alive()), ([True, True], False))

    def test_its_controller_does_not_pay(self):
        self.warded("Pay 3 life.")
        self.put("lightning-bolt", zone="hand")
        self.pool("R")
        run(self.game.priority(), "Cast Lightning Bolt", f"#{self.tester.id}")
        self.assertEqual((self.life(), self.alive()), (40, False))

    def test_given_to_other_creatures(self):
        self.warded("Pay 3 life.", '\nOther creatures you control have "Ward\u2014Pay 2 life."')
        bear = self.put("bear")
        self.bolt("2 life", target=bear)
        self.assertEqual((self.life(1), self.alive(bear)), (38, False))
        self.bolt("3 life")  # it doesn't give itself the other one
        self.assertEqual(self.life(1), 35)

    def test_701_9b_a_random_discard_is_not_chosen(self):
        seen = set()
        for seed in range(12):
            self.warded("Discard a card at random.")
            self.game.random.seed(seed)
            self.put("bear", 1, "hand"), self.put("negate", 1, "hand")
            self.bolt("Yes")
            self.assertEqual((self.hand(1), self.alive()), (1, False))
            seen.update(names(self.game, "hand", 1))
        self.assertEqual(seen, {"bear", "negate"})

    def test_a_random_discard_needs_a_card(self):
        self.warded("Discard two cards at random.")
        self.put("bear", 1, "hand")
        self.assertEqual(self.bolt(), [])
        self.assertTrue(self.alive())

    def test_701_59a_collecting_evidence(self):
        self.warded("Collect evidence 4.")
        self.put("bear"), self.put("bear", zone="graveyard")
        for _ in range(3):
            self.put("bear", 1, "graveyard")
        self.bolt("Yes", "Bear", "Bear")
        self.assertEqual((names(self.game, "exile", 1), self.alive()), (["bear", "bear"], False))

    def test_701_59b_too_little_evidence(self):
        self.warded("Collect evidence 4.")
        self.put("bear", 1, "graveyard"), self.put("forest", 1, "graveyard")
        for _ in range(3):
            self.put("bear", 0, "graveyard")
        self.assertEqual(self.bolt(), [])
        self.assertTrue(self.alive())

    def test_poison_counters(self):
        self.warded("Get five poison counters.")
        offer, = self.bolt("5 poison counters")
        self.assertEqual((self.game.state.players[1].poison, self.alive()), (5, False))
        self.warded("Get five poison counters.")
        self.bolt("Don't")
        self.assertEqual((self.game.state.players[1].poison, self.alive()), (0, True))

    def test_704_5c_paying_with_the_tenth_poison_counter(self):
        self.warded("Get five poison counters.")
        self.game.state.players[1].poison = 5
        self.bolt("5 poison counters")
        run(self.game.settle())
        self.assertTrue(self.game.state.players[1].lost)

    def test_a_choice_of_two_costs(self):
        text = "Discard a card or pay {1}."
        self.warded(text)
        self.put("bear", 1, "hand")
        self.bolt("Yes", "Bear")
        self.assertEqual((self.hand(1), self.theirs[0].tapped, self.alive()), (0, False, False))
        self.warded(text)
        self.put("bear", 1, "hand")
        self.bolt("Don't", "{1}")
        self.assertEqual((self.hand(1), self.theirs[0].tapped, self.alive()), (1, True, False))
        self.warded(text)
        self.put("bear", 1, "hand")
        self.bolt("Don't", "Don't")
        self.assertEqual((self.hand(1), self.theirs[0].tapped, self.alive()), (1, False, True))

    def test_only_one_of_two_costs_can_be_paid(self):
        self.warded("Discard a card or pay {1}.")
        self.assertEqual(len(self.bolt("{1}")), 1)
        self.assertFalse(self.alive())

    def ward_x(self, text):
        self.new_game(tester=card("Tester", "Creature", "{G}", text, pt=(2, 2), keywords=["Ward"]))
        self.tester, self.theirs = self.put("tester"), [self.put("forest", 1), self.put("forest", 1)]

    def test_702_21b_x_is_worked_out_as_ward_resolves(self):
        for start in ("This creature has ward", "Ward"):
            self.ward_x(f"{start} {{X}}, where X is the number of creatures you control.")
            self.put("bear"), self.put("bear", 1)
            offer, = self.bolt("{2}")
            self.assertEqual(([o.tapped for o in self.theirs], self.alive()), ([True, True], False))
        self.ward_x("Ward {X}, where X is its power.")
        self.tester.counters["+1/+1"] = 1
        self.assertEqual(self.bolt(), [])
        self.assertTrue(self.alive())

    def test_x_from_experience_counters(self):
        self.ward_x("This creature has ward {X}, where X is the number of experience counters you have.\n"
                    "At the beginning of your end step, you get an experience counter.\n"
                    "Creatures you control get +1/+0 for each experience counter you have.")
        self.do({"action": "add-experience", "player": 0, "amount": 2}, {"action": "add-experience", "player": 1, "amount": 7})
        self.assertEqual(self.size(self.tester), (4, 2))
        self.bolt("{2}")
        self.assertFalse(self.alive())

    def test_costs_that_cannot_be_read(self):
        for cost in ("Discard a card or a wish.", "Collect evidence.", "Get lost.", "Discard your hand at random."):
            self.assertIsNone(parse(f"Ward\u2014{cost}", keywords=["Ward"]).clips, cost)


class ExperienceTest(Wordings):
    def experience(self):
        return [p.experience for p in self.game.state.players]

    def test_getting_experience_counters(self):
        self.permanent("When ~ enters, you get two experience counters.")
        self.enter("tester")
        self.assertEqual(self.experience(), [2, 0])

    def test_701_34a_proliferate_adds_one_of_each_kind_a_player_has(self):
        for poison, experience in ((3, 0), (0, 3), (3, 3)):
            self.custom("Proliferate.")
            me = self.game.state.players[0]
            me.poison, me.experience = poison, experience
            self.cast("tester", "G", "Pass", "Pass", "Player 0", passes=0)
            self.assertEqual((me.poison, me.experience), (poison and 4, experience and 4))


class EvidenceTest(Wordings):
    def test_you_may_collect_evidence(self):
        self.custom("You may collect evidence 3. If you do, draw a card.")
        self.put("bear", zone="graveyard"), self.put("bear", zone="graveyard")
        for _ in range(2):
            self.put("forest", zone="library")
        self.cast("tester", "G", "Pass", "Pass", "Yes", "Bear", "Bear", passes=0)
        self.assertEqual((self.hand(), len(names(self.game, "exile"))), (1, 2))


class ExtraStepTest(Wordings):
    """Effects that add a step or a phase to the turn (rules 500.8 to 500.10a)."""
    def turn(self, *choices, active=0):
        """The steps of a turn in which everyone passes, apart from these choices."""
        choices = list(choices)
        for player in range(2):
            for _ in range(5):
                self.put("forest", player, "library")
        self.game.state.active, self.game.state.turn = active, 4
        turn = self.game._take_turn()
        try:
            decision = next(turn)
            while True:
                wanted = next((c for c in choices if any(c in o.label for o in decision.options)), "Pass")
                if wanted in choices:
                    choices.remove(wanted)
                options = [o.id for o in decision.options if wanted in o.label] or [decision.options[-1].id]
                decision = turn.send(options[0])
        except StopIteration:
            pass
        self.assertEqual(choices, [])
        return [e["step"] for e in self.game.log if e["action"] == "begin-step"]

    def curse(self, text):
        self.custom(f"Enchant player\n{text}", "Enchantment", subtypes=["Aura"])
        self.put("tester").host = {"player": 1}

    def test_the_first_upkeep_of_an_enchanted_player(self):
        text = "At the beginning of enchanted player's first upkeep each turn, that player gets an additional upkeep step after this step."
        self.curse(text)
        self.assertEqual(self.turn(active=1).count("upkeep"), 2)
        self.curse(text)
        self.assertEqual(self.turn(active=0).count("upkeep"), 1)

    def test_a_beginning_phase_after_a_postcombat_main_phase(self):
        self.permanent("At the beginning of each of your postcombat main phases, there is an additional beginning phase after this phase.")
        self.assertEqual(self.turn()[-6:], ["main-2", "untap", "upkeep", "draw", "end", "cleanup"])
        self.curse("At the beginning of each of enchanted player's postcombat main phases, there is an additional beginning phase after this phase.")
        self.assertEqual(self.turn(active=1).count("draw"), 2)

    def test_only_the_first_end_step(self):
        self.permanent("At the beginning of your end step, you gain 1 life. Then if it's the first end step of the turn, "
                       "there is an additional end step after this step.")
        self.assertEqual(self.turn().count("end"), 2)
        self.assertEqual(self.life(), 42)

    def test_as_many_as_the_damage(self):
        self.permanent("Whenever ~ deals combat damage to a player, you get that many additional upkeep steps after this phase.")
        self.assertEqual(self.turn("Tester").count("upkeep"), 3)

    def test_becoming_untapped_in_your_untap_step(self):
        text = "Whenever this creature becomes untapped during your untap step, you get an additional upkeep step after this step."
        self.permanent(text).tapped = True
        self.assertEqual(self.turn().count("upkeep"), 2)
        self.permanent(text).tapped = True
        self.do({"action": "untap", "object": self.game.state.permanents()[0].id})
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_wordings_of_other_steps_and_phases(self):
        fight = ["begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage", "combat-damage", "end-combat"]
        for text, steps in (("There is an additional combat phase after this phase.", fight),
                            ("After this phase, there is an additional combat phase followed by an additional main phase.", [*fight, "main-2"]),
                            ("After this main phase, there is an additional combat phase.", fight),
                            ("There are two additional upkeep steps after this phase.", ["upkeep"] * 2),
                            ("You get an additional end step after this phase.", ["end"])):
            self.custom(text)
            self.game.state.steps = ["end", "cleanup"]
            self.cast("tester", "G")
            self.assertEqual(self.game.state.steps, [*steps, "end", "cleanup"], text)

    def test_wordings_that_mean_something_else(self):
        for text in ("there is an additional draw phase after this phase", "there is an additional end step after your next turn"):
            self.assertIsNone(parse(f"At the beginning of your upkeep, {text}.").clips, text)


class BlockCostTest(Wordings):
    """Costs to block (rules 509.1c to 509.1f)."""
    TAX = "Creatures can't block unless their controller pays {1} for each of those creatures."

    def attacked(self, text=TAX, blockers=1, lands=0, attacker="bear", types="Enchantment", **extra):
        """Player 0 attacks with one creature. Player 1 has some Bears and Forests."""
        self.new_game(tester=card("Tester", types, "{G}", text, pt=(2, 2) if types == "Creature" else None,
                                  subtypes=["Aura"] if "Enchant " in text else []), **extra)
        self.tester = self.put("tester")
        self.attacker = self.tester if types == "Creature" else self.put(attacker)
        self.blockers = [self.put("bear", 1) for _ in range(blockers)]
        self.lands(lands, 1)
        self.game.state.step = "declare-blockers"
        self.game.state.attacks = {self.attacker.id: combat.Attack(1)}

    def block(self, *choices):
        asked, _ = run(combat.declare_blockers(self.game), *choices)
        return asked

    def blocked_by(self):
        return len(self.game.state.attacks[self.attacker.id].blockers)

    def untapped(self):
        return sum(not o.tapped for o in self.game.state.permanents() if o.key == "forest")

    def test_nobody_blocks_without_the_mana(self):
        self.attacked()
        self.assertEqual(self.block(), [])

    def test_it_is_paid_for_each_blocker(self):
        self.attacked(blockers=2, lands=3)
        self.block("paying {1}", "paying {1}")
        self.assertEqual((self.blocked_by(), self.untapped()), (2, 1))

    def test_only_as_many_as_can_be_paid_for(self):
        self.attacked(blockers=2, lands=1)
        self.block("Bear")
        self.assertEqual((self.blocked_by(), self.untapped()), (1, 0))

    def test_only_while_it_attacks(self):
        text = "As long as this creature is attacking, creatures can't block unless their controller pays {1} for each of those creatures."
        self.attacked(text, types="Creature")
        self.assertEqual(self.block(), [])
        self.attacked(text)  # another creature attacks
        self.block("Bear")
        self.assertEqual(self.blocked_by(), 1)

    def test_paying_life_to_block_creatures_you_control(self):
        self.attacked("Creatures can't block creatures you control unless their controller pays 1 life for each blocking creature they control.",
                      blockers=2)
        self.block("Bear", "Bear")
        self.assertEqual((self.blocked_by(), self.life(1)), (2, 38))

    def test_an_aura_on_the_attacker(self):
        self.attacked("Enchant creature\nEnchanted creature can't be blocked unless defending player pays {3} for each creature they "
                      "control that's blocking it.", lands=3)
        other = self.put("bear")
        self.tester.host = {"object": self.attacker.id}
        self.game.state.attacks[other.id] = combat.Attack(1)
        labels = [o.label for o in self.block(f"blocks Bear #{self.attacker.id}")[0].options]
        self.assertEqual([("paying {3}" in one) for one in labels], [True, False, False])
        self.assertEqual(self.untapped(), 0)

    def test_an_aura_on_a_creature_taxes_attacks_and_blocks(self):
        text = "Enchant creature\nEnchanted creature can't attack or block unless its controller pays {3}."
        self.attacked(text, blockers=2, lands=3)
        self.tester.host = {"object": self.blockers[0].id}
        labels = [o.label for o in self.block("paying {3}", "Bear")[0].options]
        self.assertEqual([("paying {3}" in one) for one in labels], [True, False, False])
        self.game.state.active, self.game.state.attacks = 1, {}
        for obj in self.game.state.permanents():
            obj.tapped = False
        run(combat.declare_attackers(self.game), "paying {3}", "Done")
        self.assertEqual((len(self.game.state.attacks), self.untapped()), (1, 0))

    def test_a_creature_is_never_made_to_pay(self):  # rule 509.1c
        self.attacked(lands=1)
        self.attacker.granted = ["must-be-blocked"]
        self.block("Done")
        self.assertEqual(self.blocked_by(), 0)

    def test_nor_is_one_whose_partner_would_have_to_pay(self):
        """A menace attacker must be blocked if able. One Bear could block it for nothing, but the other would have to pay."""
        self.attacked("Enchant creature\nEnchanted creature can't attack or block unless its controller pays {1}.", blockers=2, lands=1)
        self.attacker.granted = ["must-be-blocked", "menace"]
        self.tester.host = {"object": self.blockers[0].id}
        self.assertIn("Done", [o.label for o in self.block("Done")[0].options])
        self.block("Bear", "Bear")  # they may
        self.assertEqual(self.blocked_by(), 2)
        self.tester.host = None
        asked, _ = run(combat.declare_blockers(self.game), "Bear", "Bear")
        self.assertNotIn("Done", [o.label for o in asked[0].options])

    def test_a_blocker_can_tap_for_the_mana(self):  # unlike an attacker, it doesn't tap
        self.attacked(blockers=0, elf=card("Mana Elf", "Creature", "{G}", "{T}: Add {G}.", pt=(1, 1)))
        elf = self.put("elf", 1)
        self.block("Mana Elf")
        self.assertEqual((self.blocked_by(), elf.tapped), (1, True))

    def test_menace_needs_two_that_can_be_paid_for(self):
        menace = card("Menacer", "Creature", "{G}", "Menace", pt=(2, 2), keywords=["Menace"])
        self.attacked(blockers=2, lands=1, attacker="menacer", menacer=menace)
        self.assertEqual(self.block(), [])
        self.lands(1, 1)
        self.block("Bear", "Bear")
        self.assertEqual((self.blocked_by(), self.untapped()), (2, 0))


class AuditTest(Wordings):
    """Misreadings found by comparing parsed cards with their text."""

    def leave(self, obj, *choices):
        self.do({"action": "destroy", "object": obj.id})
        self.resolve(*choices)

    def test_its_power_as_it_died(self):
        obj = self.permanent("When Tester dies, create X 1/1 white Vampire creature tokens, where X is Tester's power.", pt=(3, 3))
        self.leave(obj)
        self.assertEqual(len(self.tokens()), 3)

    def test_the_spell_still_deals_the_bigger_damage(self):
        self.custom("Tester deals 1 damage to target creature. If you control an artifact, it deals 5 damage to that creature instead.")
        self.put("sol-ring"), self.put("bear", 1)
        self.cast("tester", "G", "Bear")
        hit, = [e for e in self.game.log if e["action"] == "damage"]
        self.assertNotEqual(hit["source"], hit["object"])

    def test_only_its_controllers_untap_step_leaves_it_tapped(self):
        obj = self.permanent("Tester doesn't untap during your untap step.")
        for active, tapped in ((0, True), (1, False)):
            obj.tapped = True
            self.game.state.active, self.game.state.step = active, "untap"
            self.do({"action": "untap", "object": obj.id})
            self.assertEqual(obj.tapped, tapped)

    def test_a_planeswalker_that_dies(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Whenever Tester or another creature or planeswalker you control dies, you "
                                  "gain 1 life.", pt=(1, 1)), jace=card("Real Jace", "Planeswalker", "{U}", subtypes=["Jace"]))
        self.put("tester")
        self.leave(self.put("jace"))
        self.assertEqual(self.life(), 41)

    def test_x_of_a_permanent_that_has_gone(self):
        self.custom("When Tester enters, each opponent loses X life.", "Creature", cost="{X}{G}", pt=(1, 1))
        spell = self.put("tester", zone="stack")
        spell.choices = {"x": 2}
        run(self.game.resolve_top())
        run(self.game.settle())
        self.do({"action": "destroy", "object": self.game.state.became[spell.id]})
        run(self.game.resolve_top())
        self.assertEqual(self.life(1), 38)

    def test_double_damage_from_a_source_that_was_sacrificed(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Sacrifice this creature: It deals 2 damage to each opponent.", pt=(1, 1)),
                      tyrant=card("Tyrant", "Enchantment", "{G}", "If a source you control would deal damage to an opponent or a permanent an "
                                  "opponent controls, it deals double that damage instead."))
        self.put("tester"), self.put("tyrant")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(1), 36)

    def test_storm_copies_a_countered_spell(self):
        self.custom("Each opponent loses 1 life.\nStorm", keywords=["Storm"])
        self.game.state.players[0].spells = 2
        self.put("tester", zone="hand")
        self.pool("G")
        steps = self.game.priority()
        decision = next(steps)
        steps.send(next(o.id for o in decision.options if "Cast Tester" in o.label))
        spell = next(id for id in self.game.state.zone("stack") if self.game.state.objects[id].card)
        self.do({"action": "counter", "object": spell})
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())
        self.assertEqual(self.life(1), 38)

    def test_mana_another_land_could_produce(self):
        self.new_game(tester=card("Tester", "Land", None, "{T}: Add one mana of any type that a land you control could produce."),
                      heath=card("Heath", "Land", None, "Heath enters tapped. As it enters, choose a color other than white.\n"
                                 "{T}: Add {W} or one mana of the chosen color."),
                      keep=card("Keep", "Land", None, "{T}: Add {B}. Activate only if you control an artifact."))
        self.put("tester")
        heath = self.put("heath")
        heath.color, heath.tapped = "U", True
        self.put("keep").tapped = True
        self.assertEqual(sorted(m for a in self.game.available_actions(0) if a["action"] == "mana" for m, in a["adds"]), ["B", "U", "W"])

    def test_life_for_the_card_it_returned(self):
        self.custom("Put target creature card from a graveyard onto the battlefield under your control. You lose life equal to that card's "
                    "mana value.")
        self.put("bear", 1, "graveyard")
        self.cast("tester", "G", "Bear")
        self.assertEqual(self.life(), 38)

    def test_hone_counters(self):
        obj = self.permanent("Equip {1}", "Artifact", subtypes=["Equipment"])
        bear = self.put("bear")
        obj.counters["hone"] = 2
        self.do({"action": "attach", "object": obj.id, "host": bear.id})
        self.assertEqual(self.size(bear), (4, 2))

    def test_a_token_that_left_cannot_come_back(self):
        self.custom("Exile target creature you control, then return that card to the battlefield under its owner's control.")
        self.do({"action": "create-token", "player": 0, "name": "Elf", "types": ["Creature"], "power": 1, "toughness": 1})
        self.cast("tester", "G", "Elf")
        self.assertEqual(self.tokens(), [])

    def test_lifelink_of_something_that_died(self):
        obj = self.permanent("Lifelink\nWhen Tester dies, it deals 1 damage to each opponent.", keywords=["Lifelink"])
        self.leave(obj)
        self.assertEqual((self.life(), self.life(1)), (41, 39))

    def test_mana_spent_on_a_spell_that_was_countered(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Whenever you cast an instant or sorcery spell, put a +1/+1 counter on Tester. "
                                  "If five or more mana was spent to cast that spell, draw a card.", pt=(1, 1)),
                      spell=card("Big Spell", "Sorcery", "{5}", "You gain 1 life."))
        self.put("tester"), self.put("spell", zone="hand")
        self.pool("GGGGG")
        steps = self.game.priority()
        steps.send(next(o.id for o in next(steps).options if "Cast Big" in o.label))
        spell = next(id for id in self.game.state.zone("stack") if self.game.state.objects[id].card)
        self.do({"action": "counter", "object": spell})
        run(self.game.resolve_top())
        self.assertEqual(self.hand(), 1)

    def test_counters_it_enters_with_are_put_on_it(self):
        self.permanent("Whenever one or more +1/+1 counters are put on Tester, draw a card.")
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield", "counters": {"+1/+1": 1}})
        self.resolve()
        self.assertEqual(self.hand(), 1)

    def test_doubling_one_token(self):
        self.permanent("If one or more tokens would be created under your control, twice that many of those tokens are created instead.",
                       "Enchantment")
        self.do({"action": "create-token", "player": 0, "name": "Elf", "types": ["Creature"], "power": 1, "toughness": 1})
        self.assertEqual(len(self.tokens()), 2)

    def attack_options(self, creature):
        """What the player may do as attackers are declared, when only this creature could attack."""
        creature.ready = True
        steps = combat.declare_attackers(self.game)
        try:
            return [option.data["action"] for option in next(steps).options]
        except StopIteration:
            return []

    def test_creatures_that_arrive_later_must_attack_too(self):
        self.custom("Creatures you control attack this turn if able.")
        self.cast("tester", "G")
        self.assertEqual(self.attack_options(self.put("bear")), ["attack"])

    def test_creatures_that_arrive_later_cannot_attack_either(self):
        self.custom("Creatures without flying can't attack this turn.")
        self.cast("tester", "G")
        self.assertEqual(self.attack_options(self.put("bear")), [])

    def test_creatures_of_a_target_player_that_arrive_later(self):
        for player, options in ((1, ["attack", "done"]), (0, [])):
            self.custom("Creatures target player controls can't attack this turn.")
            self.put("tester", zone="hand")
            self.pool("G")
            run(self.game.priority(), "Cast Tester", f"Player {player}", "Pass", "Pass")
            self.assertEqual(self.attack_options(self.put("bear")), options)

    def test_cards_named_like_a_keyword(self):
        for word in ("Storm", "Cascade", "Increment", "Crew"):
            with self.subTest(word):
                self.new_game(tester=card(f"{word} Artist", "Creature", "{G}", f"When {word} Artist dies, draw a card.", pt=(1, 1)))
                self.leave(self.put("tester"))
                self.assertEqual(self.hand(), 1)

    def test_empower_needs_a_token(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "Empower Jace 2."),
                      jace=card("Real Jace", "Planeswalker", "{U}", subtypes=["Jace"]))
        self.put("jace").counters["loyalty"] = 3
        self.cast("tester", "G")
        self.assertEqual(len(self.tokens()), 1)

    def test_players_choose_in_turn_order_and_sacrifice_together(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "Each player sacrifices a creature."),
                      watcher=card("Watcher", "Creature", "{G}", "Whenever another creature dies, you gain 1 life.", pt=(1, 1)))
        self.put("watcher"), self.put("bear", 1)
        self.put("tester", zone="hand")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Watcher", "Bear", "Pass", "Pass")
        self.assertEqual([d.player for d in asked if d.kind == "choose"], [0, 1])
        self.assertEqual(self.life(), 41)


if __name__ == "__main__":
    unittest.main()
