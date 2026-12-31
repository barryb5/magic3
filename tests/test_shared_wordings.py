"""Wordings that several cards share: another target, paying X life, regeneration, tokens with changeling, more modes than
usual, and searching for a card of either of two types."""
from magic3.engine.combat import Attack, deal_damage
from tests.test_combat import fight
from tests.test_engine import card, run
from tests.test_parser import ParserGame, parse


class SharedCase(ParserGame):
    def new(self, text, types="Sorcery", cost="{G}", **details):
        kinds = {"small": card("Small", "Creature", "{G}", pt=(1, 1)), "big": card("Big", "Creature", "{G}", pt=(4, 4)),
                 "rat": card("Rat", "Creature", "{B}", pt=(1, 1), subtypes=["Rat"]),
                 "idol": card("Idol", "Artifact", "{3}"), "charm": card("Charm", "Enchantment", "{1}")}
        self.new_game(tester=card("Tester", types, cost, text, **details), **kinds)

    def offered(self, key="tester", mana="G"):
        self.put(key, zone="hand")
        self.pool(mana)
        return [o.label for o in next(self.game.priority()).options if o.label.startswith("Cast Tester")]

    def play(self, *targets, then=(), mana="G", key="tester"):
        """Casts it, making these choices as it is cast and those as it resolves. Returns what was asked."""
        self.put(key, zone="hand")
        self.pool(mana)
        return run(self.game.priority(), f"Cast {self.cards[key]['name']}", *targets, "Pass", "Pass", *then)[0]

    def left(self, *objects):
        """Which of these are still on the battlefield."""
        return [obj for obj in objects if obj.id in self.game.state.zone("battlefield")]


class AnotherTargetTest(SharedCase):
    BITE = "Target creature you control deals damage equal to its power to another target creature."

    def test_115_3_the_second_target_is_a_different_creature(self):
        self.new(self.BITE)
        big, small = self.put("big"), self.put("small")
        self.put("tester", zone="hand")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Cast Tester", f"#{big.id}", f"#{small.id}", "Pass", "Pass")
        second = [d for d in asked if d.kind == "target"][-1]
        self.assertFalse(any(f"#{big.id}" in o.label for o in second.options))
        self.assertEqual(self.left(big, small), [big])

    def test_it_cannot_be_cast_with_only_one_creature(self):
        self.new(self.BITE)
        self.put("big")
        self.assertEqual(self.offered(), [])

    def test_the_first_target_must_leave_one_for_the_second(self):
        self.new("Target creature deals damage equal to its power to another target creature you control.")
        mine, theirs = self.put("big"), self.put("small", 1)
        self.put("tester", zone="hand")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Cast Tester", f"#{theirs.id}", f"#{mine.id}", "Pass", "Pass")
        first = next(d for d in asked if d.kind == "target")
        self.assertEqual(len(first.options), 1)

    def test_several_kinds_of_target(self):
        self.new("Target creature you control deals damage equal to its power to another target creature, planeswalker, or battle.")
        big, small = self.put("big"), self.put("small", 1)
        self.cast("tester", "G", f"#{big.id}", f"#{small.id}")
        self.assertEqual(self.left(big, small), [big])

    def test_115_7_new_targets_stay_different(self):
        self.new(self.BITE)
        big, small, bear = self.put("big"), self.put("small"), self.put("bear")
        self.put("tester", zone="hand")
        self.pool("G")
        spell = self.put("tester", zone="stack")
        spell.choices = {"modes": [], "x": 0, "paid": None, "paid-with": [], "targets": [
            {"object": big.id, "slot": 1, "mode": None}, {"object": small.id, "slot": 2, "mode": None}]}
        self.game.nap()
        asked, _ = run(self.game.carry_out([{"action": "new-targets", "object": spell.id, "player": 0}]), "Keep", f"#{bear.id}")
        self.assertFalse(any(f"#{small.id}" in o.label for o in asked[0].options))
        self.assertFalse(any(f"#{big.id}" in o.label for o in asked[1].options))

    def test_every_other_creature_leaves_out_the_one_that_deals_it(self):
        self.new("Target creature you control deals damage equal to its power to each other creature.")
        big, bear = self.put("big"), self.put("bear", 1)
        self.cast("tester", "G", f"#{big.id}")
        self.assertEqual((self.left(big, bear), big.damage), ([big], 0))


class PayXLifeTest(SharedCase):
    def test_601_2b_x_is_chosen_and_paid_as_life(self):
        self.new("As an additional cost to cast this spell, pay X life.\nAll creatures get -X/-X until end of turn.")
        bear, big = self.put("bear"), self.put("big", 1)
        self.cast("tester", "G", "X = 3")
        self.assertEqual((self.life(), self.left(bear, big), self.size(big)), (37, [big], (1, 1)))

    def test_119_4_no_more_than_the_life_they_have(self):
        self.new("As an additional cost to cast this spell, pay X life.\nAll creatures get -X/-X until end of turn.")
        self.game.state.players[0].life = 2
        self.put("tester", zone="hand")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Cast Tester", "X = 2")  # and the game is over
        self.assertEqual([o.label for o in next(d for d in asked if d.kind == "x").options], ["X = 0", "X = 1", "X = 2"])

    def test_x_in_what_it_destroys(self):
        self.new("As an additional cost to cast this spell, pay X life.\nDestroy all artifacts and creatures with mana value X or less.")
        bear, idol, small = self.put("bear"), self.put("idol", 1), self.put("small", 1)
        self.cast("tester", "G", "X = 2")
        self.assertEqual((self.life(), self.left(bear, idol, small)), (38, [idol]))

    def test_118_9d_it_is_paid_even_if_the_mana_cost_is_not(self):
        self.new("As an additional cost to cast this spell, pay X life.\nAll creatures get -X/-X until end of turn.")
        obj = self.put("tester", zone="hand")
        run(self.game.carry_out([{"action": "cast", "player": 0, "object": obj.id}]), "Cast Tester", "X = 4")
        self.assertEqual(self.life(), 36)


class RegenerateTest(SharedCase):
    def setUp(self):
        self.new("Draw a card.")

    def shield(self, *objects):
        self.do(*[{"action": "regenerate", "object": obj.id} for obj in objects])

    def destroy(self, *objects):
        self.do(*[{"action": "destroy", "object": obj.id} for obj in objects])

    def test_701_19a_the_next_destruction_taps_it_instead(self):
        self.new("Regenerate target creature.")
        bear = self.put("bear")
        self.cast("tester", "G", f"#{bear.id}")
        bear.damage = 1
        self.destroy(bear)
        self.assertEqual((self.left(bear), bear.tapped, bear.damage), ([bear], True, 0))
        self.destroy(bear)
        self.assertEqual(self.left(bear), [])

    def test_two_shields_are_used_one_at_a_time(self):
        bear = self.put("bear")
        self.shield(bear, bear)
        self.destroy(bear)
        self.destroy(bear)
        self.assertEqual(self.left(bear), [bear])
        self.destroy(bear)
        self.assertEqual(self.left(bear), [])

    def test_it_lasts_until_the_turn_ends(self):
        bear = self.put("bear")
        self.shield(bear)
        self.do({"action": "end-turn"})
        self.destroy(bear)
        self.assertEqual(self.left(bear), [])

    def test_lethal_damage_and_deathtouch_are_destruction(self):
        self.new("Regenerate each creature you control.")
        bear, big, theirs = self.put("bear"), self.put("big"), self.put("bear", 1)
        self.cast("tester", "G")
        bear.damage, theirs.damage, big.deathtouched = 2, 2, True
        run(self.game.settle())
        self.assertEqual(self.left(bear, big, theirs), [bear, big])

    def test_no_toughness_or_a_sacrifice_is_not(self):
        bear, small = self.put("bear"), self.put("small")
        self.shield(bear, small)
        small.counters["-1/-1"] = 1
        self.game.nap()
        run(self.game.settle())
        self.do({"action": "sacrifice", "object": bear.id})
        self.assertEqual(self.left(bear, small), [])

    def test_701_19c_unless_it_cannot_be_regenerated(self):
        for text, choice in (("Destroy target creature. It can't be regenerated.", True), ("Destroy all creatures. They can't be regenerated.", False)):
            self.new(text)
            bear = self.put("bear")
            self.shield(bear)
            self.cast("tester", "G", *([f"#{bear.id}"] if choice else []))
            self.assertEqual(self.left(bear), [], text)

    def test_702_12b_indestructible_uses_no_shield(self):
        self.new_game(rock=card("Rock", "Creature", "{G}", "Indestructible", pt=(1, 1), keywords=["Indestructible"]))
        rock = self.put("rock")
        self.shield(rock)
        self.destroy(rock)
        self.assertFalse(rock.tapped)

    def test_a_named_kind_of_creature_as_an_ability(self):
        self.new("{T}: Regenerate target Insect, Rat, Spider, or Squirrel.", "Land", None)
        self.put("tester")
        rat = self.put("rat")
        self.put("bear")
        asked, _ = run(self.game.priority(), "Tester", f"#{rat.id}", "Pass", "Pass")
        self.assertEqual(len(next(d for d in asked if d.kind == "target").options), 1)
        self.destroy(rat)
        self.assertEqual(self.left(rat), [rat])

    def test_506_4_it_leaves_combat(self):
        self.new("{0}: Regenerate this creature.", "Creature", pt=(2, 2))
        tester, big = self.put("tester"), self.put("big", 1)
        self.shield(tester)
        self.game.state.active = 0
        fight(self.game, f"#{tester.id} attacks", f"blocks Tester #{tester.id}")
        self.assertEqual((self.left(tester), tester.damage, big.damage, self.life(1)), ([tester], 0, 2, 40))

    def test_506_4_no_combat_damage_once_it_has_left(self):
        bear, big = self.put("bear"), self.put("big", 1)
        self.game.state.attacks = {bear.id: Attack(1, None, True)}
        self.game.state.attacks[bear.id].blockers.append(big.id)
        self.game.nap()
        self.shield(bear)
        self.destroy(bear)
        run(deal_damage(self.game, False))
        self.assertEqual((bear.damage, big.damage), (0, 0))
        self.assertIsNone(self.game.fighters.get(bear.id))
        self.assertIn(big.id, self.game.fighters)


class ChangelingTokenTest(SharedCase):
    def test_702_73a_the_token_is_every_creature_type(self):
        self.new("Create a 3/2 colorless Shapeshifter creature token with changeling.")
        self.cast("tester", "G")
        token = next(o for o in self.game.state.permanents() if o.card.token)
        seen = self.seen(token)
        self.assertEqual((seen["power"], seen["toughness"], seen["colors"], seen["name"]), (3, 2, [], "Shapeshifter"))
        self.assertLessEqual({"Shapeshifter", "Spider", "Goblin"}, set(seen["subtypes"]))

    def test_with_another_keyword(self):
        self.new("Create a 2/2 blue Shapeshifter creature token with changeling and haste.")
        self.cast("tester", "G")
        seen = self.seen(next(o for o in self.game.state.permanents() if o.card.token))
        self.assertIn("haste", seen["keywords"])
        self.assertIn("Spider", seen["subtypes"])


class MoreModesTest(SharedCase):
    MODES = "\n• You gain 1 life.\n• Draw a card.\n• Create a Treasure token."

    def choices(self, mana, *choices):
        self.put("tester", zone="hand")
        self.pool(mana)
        asked, _ = run(self.game.priority(), *choices, "Pass", "Pass")
        return [o.label for d in asked if d.kind == "modes" for o in d.options]

    def test_kicked_any_number(self):
        self.new("Kicker {G}\nChoose one. If this spell was kicked, choose any number instead." + self.MODES, keywords=["Kicker"])
        self.assertEqual(len(self.choices("G", "Cast Tester", "Draw a card")), 3)
        self.new("Kicker {G}\nChoose one. If this spell was kicked, choose any number instead." + self.MODES, keywords=["Kicker"])
        labels = self.choices("GG", "kicker", "You gain 1 life + Draw a card + Create a Treasure token")
        self.assertEqual(len(labels), 8)
        self.assertEqual((self.life(), self.tokens()), (41, ["treasure"]))

    def test_207_2d_a_mode_may_have_a_name(self):
        self.new("Choose one or more —\n• Sell Contraband — You gain 1 life.\n• Hire a Mercenary — Draw a card.")
        self.choices("G", "Cast Tester", "You gain 1 life + Draw a card")
        self.assertEqual((self.life(), self.hand()), (41, 1))

    def test_both_if_something_is_true_as_it_is_cast(self):
        text = ("Choose one. If you control an artifact and an enchantment as you cast this spell, you may choose both instead."
                "\n• You gain 1 life.\n• Draw a card.")
        for have, expected in ((["idol"], 2), (["idol", "charm"], 3)):
            self.new(text)
            for key in have:
                self.put(key)
            self.assertEqual(len(self.choices("G", "Cast Tester", "Draw a card")), expected)

    def test_life_equal_to_the_greatest_power_they_control(self):
        self.new("Target player gains X life, where X is the greatest power among creatures they control.")
        self.put("big", 1)
        self.put("bear")
        self.cast("tester", "G", "Player 1")
        self.assertEqual((self.life(), self.life(1)), (40, 44))


class CreatureOrLandTest(SharedCase):
    EITHER = ("Search your library for a creature or land card and reveal it. Put it onto the battlefield tapped if it's a land card. "
              "Otherwise, put it into your hand. Then shuffle.")

    def test_a_land_goes_onto_the_battlefield_and_a_creature_to_hand(self):
        for key, found, expected in (("forest", "Forest", (1, 0)), ("big", "Big", (0, 1))):
            self.new(self.EITHER)
            self.put(key, zone="library")
            self.put("tester", zone="hand")
            self.pool("G")
            run(self.game.priority(), "Cast Tester", "Pass", "Pass", found)
            lands = [o for o in self.game.state.permanents()]
            self.assertEqual((len(lands), self.hand()), expected)
            self.assertTrue(all(o.tapped for o in lands))

    DELIRIUM = ("Search your library for a basic land card, reveal it, put it into your hand, then shuffle.\nDelirium — If there are four or "
                "more card types among cards in your graveyard, instead search your library for a creature or land card, reveal it, "
                "put it into your hand, then shuffle.")

    def test_delirium_replaces_the_search(self):
        for yard, finds in ((["bear", "forest", "idol"], False), (["bear", "forest", "idol", "charm"], True), (["bear", "big", "forest", "idol"], False)):
            self.new(self.DELIRIUM)
            for key in yard:
                self.put(key, zone="graveyard")
            self.put("big", zone="library")
            self.put("tester", zone="hand")
            self.pool("G")
            asked, _ = run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Forest")
            searches = [d for d in asked if d.kind == "search"]
            self.assertEqual((len(searches), any(o.label == "Big" for o in searches[0].options)), (1, finds), yard)
