"""The ways a bot can play a deck, and how a deck names one."""
import json
import unittest
from pathlib import Path

from magic3.bot import styles
from magic3.engine.combat import Attack
from magic3.bot.styles import Aggro, BigSpells, Control, Value, bot_for
from tests import test_bot

DECKS = Path(__file__).parent.parent / "decks"
WIPE = "Destroy all creatures."
DRAWS = "At the beginning of your upkeep, draw a card."
STRIKES = "Whenever Tester attacks, you may cast a spell from among cards exiled with Tester without paying its mana cost."

THREAT = "Creature", (4, 4), "{4}", ""
ENGINE = "Enchantment", None, "{3}", DRAWS
CARDS = "Sorcery", None, "{3}", "Draw three cards."
FINDS = "Sorcery", None, "{2}", "Search your library for a creature card, put it onto the battlefield, then shuffle."
ELF = "Creature", (1, 1), "{1}", "{T}: Add {G}."


class StyleCase(unittest.TestCase):
    """The made-up boards of the shared bot's tests, played by each style."""
    put, lands, ask, priority, spell = (getattr(test_bot.BotTest, n) for n in ("put", "lands", "ask", "priority", "spell"))
    attacks, blocks, fight, hurt = (getattr(test_bot.BotTest, n) for n in ("attacks", "blocks", "fight", "hurt"))
    style = Value

    def setUp(self):
        test_bot.BotTest.setUp(self)
        for id in list(self.game.state.zone("command", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        self.bot = self.style(self.game, 0)

    def boss(self, zone="battlefield", ready=True, text=STRIKES, **more):
        boss = self.put(0, pt=(1, 3), cost="{4}", zone=zone, text=text, keywords=["Flying"], supertypes=["Legendary"], **more)
        boss.card.commander, boss.ready = True, ready
        return boss


class DeckStyleTest(StyleCase):
    def test_a_deck_names_its_style(self):
        for name, style in (("aggro", Aggro), ("control", Control), ("value", Value), ("big-spells", BigSpells)):
            self.assertIs(type(bot_for({"playstyle": name}, self.game, 2)), style)
        self.assertEqual(bot_for({"playstyle": "aggro"}, self.game, 2).player, 2)

    def test_a_deck_without_one_is_played_for_value(self):
        self.assertIs(type(bot_for({}, self.game, 0)), Value)

    def test_an_unknown_style_is_refused_with_the_names_that_exist(self):
        with self.assertRaisesRegex(ValueError, "aggro, big-spells, control, copy-commander, punisher, tribal, value"):
            bot_for({"playstyle": "agro"}, self.game, 0)

    def test_the_six_decks_each_have_their_own(self):
        found = {}
        for path in DECKS.glob("*.json"):
            found[path.stem] = json.loads(path.read_text(encoding="utf-8")).get("playstyle")
        self.assertEqual({k: found.get(k) for k in ("fatass-creatures", "shelob-fr", "apology-tour-deck", "grix-dix",
                                                           "voja-jaws-of-the-conclave", "valgavoth-harrower-of-souls")}, {
            "fatass-creatures": "aggro", "shelob-fr": "control", "apology-tour-deck": "value", "grix-dix": "big-spells",
            "voja-jaws-of-the-conclave": "tribal", "valgavoth-harrower-of-souls": "punisher"})

    def test_every_style_has_a_name(self):
        self.assertEqual(set(styles.STYLES), {"aggro", "control", "value", "big-spells", "tribal", "punisher", "copy-commander"})


class AggroTest(StyleCase):
    style = Aggro

    def test_creatures_come_before_draw_engines(self):
        self.lands(8)
        big, engine = self.put(0, pt=(6, 6), cost="{6}", zone="hand"), self.put(0, "Enchantment", text=DRAWS, cost="{3}", zone="hand")
        self.assertIs(self.priority(big, engine), big)

    def test_it_swings_where_the_others_stay_home(self):
        self.put(1, pt=(5, 5)), self.put(2, pt=(5, 5))
        mine = [self.put(0, pt=(4, 4)) for _ in range(3)]
        self.assertNotIn(None, self.attacks(*mine))
        self.bot = Value(self.game, 0)
        self.assertEqual(set(self.attacks(*mine)), {None})

    def hand(self, lands, *cards):
        """Replaces its hand. A card is its type, size, cost and text."""
        for id in list(self.game.state.zone("hand", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        for _ in range(lands):
            self.put(0, "Land", cost=None, zone="hand")
        return [self.put(0, kind, pt=pt, cost=cost, text=text, zone="hand") for kind, pt, cost, text in cards]

    def keeps(self, taken=0):
        return self.ask("mulligan", *[("", {"keep": keep, "taken": taken}) for keep in (False, True)])["keep"]

    def test_103_5_it_keeps_three_or_four_lands_with_a_threat_or_cards_to_draw(self):
        for card in (THREAT, ENGINE, CARDS, FINDS):
            for lands, expected in ((2, False), (3, True), (4, True), (5, False)):
                with self.subTest(card=card, lands=lands):
                    self.hand(lands, card, *[ELF] * (6 - lands))
                    self.assertEqual(self.keeps(), expected)

    def test_103_5_lands_and_mana_creatures_alone_go_back(self):
        for other in (ELF, ("Creature", (3, 3), "{3}", ""), ("Instant", None, "{1}", "Draw a card.")):
            self.hand(4, *[other] * 3)
            self.assertFalse(self.keeps(), other)

    def test_103_5_a_threat_must_be_castable_within_two_turns_of_its_lands(self):
        huge = "Creature", (6, 6), "{6}", ""
        self.hand(3, huge, *[("Instant", None, "{1}", "")] * 3)
        self.assertFalse(self.keeps())
        self.hand(3, huge, ELF, *[("Instant", None, "{1}", "")] * 2)
        self.assertTrue(self.keeps())
        self.hand(4, huge, *[("Instant", None, "{1}", "")] * 2)
        self.assertTrue(self.keeps())

    def test_103_5c_it_asks_for_less_once_a_mulligan_costs_a_card(self):
        for lands, others, expected in ((2, [THREAT, ELF], True), (2, [THREAT, THREAT], False), (5, [THREAT], True), (1, [THREAT, ELF], False),
                                        (6, [THREAT], False), (4, [ELF, ELF], False)):
            self.hand(lands, *others)
            self.assertEqual(self.keeps(1), expected, (lands, others))
        self.hand(2, ELF)
        self.assertTrue(self.keeps(2))
        self.hand(0, ELF)
        self.assertTrue(self.keeps(3))

    def test_103_5_its_only_threat_doesnt_go_to_the_bottom(self):
        threat, elf, _ = self.hand(4, THREAT, ELF, ELF)
        self.assertNotEqual(self.ask("bottom", *[("", {"object": o.id}) for o in (threat, elf)])["object"], threat.id)
        first, second, elf = self.hand(4, THREAT, ("Creature", (5, 5), "{5}", ""), ELF)
        self.assertEqual(self.ask("bottom", *[("", {"object": o.id}) for o in (first, second, elf)])["object"], second.id)

    def test_it_attacks_one_player_with_everything(self):
        self.game.state.players[1].life = 12
        self.assertEqual(set(self.attacks(*(self.put(0, pt=(4, 4)) for _ in range(2)))), {1})

    def test_it_does_not_throw_away_one_small_creature(self):
        self.put(1, pt=(5, 5)), self.put(2, pt=(5, 5))
        self.assertEqual(self.attacks(self.put(0, pt=(2, 2))), [None])

    def test_it_swings_back_rather_than_guard_until_it_would_die(self):
        mine = [self.put(0, pt=(3, 3)), self.put(0, pt=(3, 4))]
        self.put(1, pt=(9, 1)).tapped = True
        self.game.state.players[0].life = 11
        self.assertNotIn(None, self.attacks(*mine))

    def test_506_4_an_attacker_that_phased_out_is_no_longer_coming(self):
        attacker, trick = self.put(1, pt=(5, 5)), self.put(0, "Instant", text="Prevent all combat damage that would be dealt this turn.", zone="hand")
        self.game.state.active, self.game.state.step = 1, "declare-blockers"
        self.game.state.attacks = {attacker.id: Attack(0)}
        self.game.state.players[0].life = 5
        for style in styles.STYLES.values():
            self.bot = style(self.game, 0)
            self.assertIs(self.priority(trick), trick, style)
        self.game.state.phase(attacker, "phased-out")
        self.game.nap()
        for style in styles.STYLES.values():
            self.bot = style(self.game, 0)
            self.assertIsNone(self.priority(trick), style)

    def test_it_attacks_whoever_is_ahead(self):
        self.put(2, "Enchantment", cost="{6}"), self.put(2, "Artifact", cost="{5}")
        self.game.state.players[1].life = 34
        mine = [self.put(0, pt=(4, 4)) for _ in range(2)]
        self.assertEqual(self.attacks(*mine), [2, 2])

    def test_what_has_done_much_puts_its_controller_ahead(self):
        engine = self.put(2, "Enchantment", cost="{3}")
        self.put(1, "Enchantment", cost="{4}")
        mine = self.put(0, pt=(4, 4))
        self.assertEqual(self.attacks(mine), [1])
        self.hurt(engine, 6)
        self.assertEqual(self.attacks(mine), [2])

    def test_it_leaves_a_leader_alone_that_would_only_eat_its_creatures(self):
        for _ in range(3):
            self.put(2, pt=(6, 6), cost="{6}")
        mine = [self.put(0, pt=(4, 4)) for _ in range(3)]
        self.assertEqual(self.attacks(*mine), [1, 1, 1])
        for _ in range(3):
            self.put(1, pt=(6, 6), cost="{6}")
        self.assertEqual(self.attacks(*mine), [None] * 3)

    def test_it_kills_a_player_rather_than_attack_the_leader(self):
        self.put(2, "Enchantment", cost="{9}")
        self.game.state.players[1].life = 4
        self.assertEqual(self.attacks(self.put(0, pt=(4, 4))), [1])

    def test_it_counts_on_two_blockers_for_one_attacker(self):
        mine = self.put(0, pt=(5, 5), cost="{5}")
        for p in (1, 2):
            self.put(p, pt=(4, 4))
        self.assertNotIn(None, self.attacks(mine))
        for p in (1, 2):
            self.put(p, pt=(4, 4))
        self.assertEqual(self.attacks(mine), [None])

    def test_those_that_get_through_go_and_the_others_stay(self):
        for p in (1, 2):
            for _ in range(2):
                self.put(p, pt=(6, 6), cost="{6}")
        flier, walker = self.put(0, pt=(4, 4), keywords=["Flying"]), self.put(0, pt=(4, 4))
        self.assertEqual([who is None for who in self.attacks(flier, walker)], [False, True])

    def test_mana_is_never_held(self):
        self.lands(6)
        self.put(0, pt=(6, 6), cost="{6}")
        small = self.put(0, pt=(3, 3), cost="{5}", zone="hand")
        self.put(0, "Instant", text="Counter target spell.", zone="hand")
        self.assertIs(self.priority(small), small)

    def test_an_extra_combat_waits_until_after_combat(self):
        self.lands(6)
        again = self.put(0, "Sorcery", text="Untap all creatures that attacked this turn. After this main phase, there is an additional combat phase.",
                         zone="hand")
        mine = [self.put(0, pt=(4, 4)) for _ in range(2)]
        self.assertIsNone(self.priority(again))
        self.game.state.step = "main-2"
        self.assertIsNone(self.priority(again))  # nobody attacked
        for creature in mine:
            creature.tapped = True
        self.assertIs(self.priority(again), again)


class ControlTest(StyleCase):
    style = Control

    def test_a_wipe_when_many_creatures_are_in_play(self):
        self.lands(6)
        wipe = self.put(0, "Sorcery", text=WIPE, cost="{4}", zone="hand")
        self.put(0, pt=(4, 4), cost="{4}")
        for n in range(4):
            self.put(1 + n % 2, pt=(2, 2))
        self.assertIsNone(self.priority(wipe))
        self.put(1, pt=(2, 2))
        self.assertIs(self.priority(wipe), wipe)

    def test_a_wipe_when_one_player_threatens_half_its_life(self):
        self.lands(6)
        wipe = self.put(0, "Sorcery", text=WIPE, cost="{4}", zone="hand")
        self.put(1, pt=(10, 10), cost="{8}")
        self.assertIsNone(self.priority(wipe))
        self.game.state.players[0].life = 20
        self.assertIs(self.priority(wipe), wipe)

    def test_two_big_creatures_are_not_a_crowd(self):
        self.lands(6)
        wipe = self.put(0, "Sorcery", text=WIPE, cost="{4}", zone="hand")
        self.put(1, pt=(1, 9), cost="{9}"), self.put(2, pt=(1, 9), cost="{9}")
        self.assertIsNone(self.priority(wipe))

    def test_creatures_stay_in_hand_with_a_wipe(self):
        self.lands(6)
        third = self.put(0, pt=(3, 3), cost="{3}", zone="hand")
        self.put(0, pt=(2, 2)), self.put(0, pt=(2, 2))
        self.assertIs(self.priority(third), third)
        self.put(0, "Sorcery", text=WIPE, cost="{4}", zone="hand")
        self.assertIsNone(self.priority(third))

    def test_cards_come_before_creatures(self):
        self.lands(6)
        big, draw = self.put(0, pt=(6, 6), cost="{6}", zone="hand"), self.put(0, "Sorcery", text="Draw two cards.", zone="hand")
        self.assertIs(self.priority(big, draw), draw)

    def test_x_is_no_more_than_it_needs(self):
        self.put(1, pt=(3, 3)), self.put(2, pt=(4, 4)), self.put(1, pt=(4, 4)), self.put(1, pt=(2, 2)), self.put(1, pt=(2, 2))
        self.bot.text = "as an additional cost to cast this spell, pay x life.\nall creatures get -x/-x until end of turn."
        self.assertEqual(self.ask("x", *[(f"X = {n}", {"x": n}) for n in range(41)]), {"x": 4})

    def test_x_for_mana_value(self):
        self.put(1, "Artifact", cost="{5}"), self.put(1, pt=(9, 9), cost="{2}"), self.put(0, "Artifact", cost="{6}")
        self.bot.text = "destroy each nonland permanent with mana value x or less."
        self.assertEqual(self.ask("x", *[(f"X = {n}", {"x": n}) for n in range(9)]), {"x": 5})


class ValueTest(StyleCase):
    style = Value

    def test_a_draw_engine_comes_before_its_commander(self):
        self.lands(8)
        boss, engine = self.boss("hand"), self.put(0, "Enchantment", text=DRAWS, cost="{3}", zone="hand")
        self.assertIs(self.priority(boss, engine), engine)

    def test_a_crowd_is_not_thrown_away(self):
        self.put(1, pt=(4, 4)), self.put(2, pt=(4, 4))
        self.game.state.players[2].life = 20
        self.assertEqual(set(self.attacks(*(self.put(0, pt=(2, 2), cost="{1}") for _ in range(6)))), {None})

    def test_but_it_still_takes_a_kill(self):
        self.game.state.players[2].life = 4
        self.put(2, pt=(5, 5))
        self.assertEqual(set(self.attacks(*(self.put(0, pt=(2, 2)) for _ in range(3)))), {2})


class BigSpellsTest(StyleCase):
    style = BigSpells

    def test_a_big_spell_comes_before_a_commander_that_has_died_three_times(self):
        self.lands(12)
        boss, huge = self.boss("hand"), self.put(0, "Sorcery", text="Take an extra turn after this one.", cost="{8}", zone="hand")
        self.assertIs(self.priority(boss, huge), boss)
        self.game.state.players[0].commander_casts[boss.card.id] = 3
        self.assertIs(self.priority(boss, huge), huge)

    def test_its_commander_comes_first_and_stays_first_when_dear(self):
        self.lands(9)
        boss, engine = self.boss("hand"), self.put(0, "Enchantment", text=DRAWS, cost="{3}", zone="hand")
        self.game.state.players[0].commander_casts[boss.card.id] = 2
        self.assertIs(self.priority(boss, engine), boss)

    def test_a_big_spell_comes_before_creatures(self):
        self.lands(9)
        huge = self.put(0, "Sorcery", text="Take two extra turns after this one.", cost="{8}", zone="hand")
        self.assertIs(self.priority(self.put(0, pt=(5, 5), cost="{5}", zone="hand"), huge), huge)

    def exiled_with(self, boss, **more):
        card = self.put(0, "Sorcery", zone="exile", **more)
        self.game.board.post("note", name="exiled-with", source=boss.id, data=[card.id])

    def test_a_commander_with_nothing_big_to_cast_stays_out_of_danger(self):
        boss = self.boss()
        self.put(1, pt=(5, 5), keywords=["Flying"]), self.put(2, pt=(5, 5), keywords=["Flying"])
        self.exiled_with(boss, text="Draw two cards.", cost="{2}")
        self.assertEqual(self.attacks(boss), [None])
        self.exiled_with(boss, text="Take an extra turn.", cost="{7}")
        self.assertNotIn(None, self.attacks(boss))

    def test_a_commander_that_casts_for_free_attacks_into_danger(self):
        boss = self.boss()
        self.exiled_with(boss, text="Take an extra turn.", cost="{7}")
        self.put(1, pt=(5, 5), keywords=["Flying"]), self.put(2, pt=(5, 5), keywords=["Flying"]), self.put(2, pt=(5, 5), keywords=["Flying"])
        self.assertEqual(self.attacks(boss), [1])  # where fewest can block it
        self.game.state.players[0].life = 3
        self.assertEqual(self.attacks(boss), [1])  # it is not kept home either

    def test_a_commander_that_does_nothing_by_attacking_does_not(self):
        boss = self.boss(text="Flying")
        self.put(1, pt=(5, 5), keywords=["Flying"]), self.put(2, pt=(5, 5), keywords=["Flying"])
        self.assertEqual(self.attacks(boss), [None])

    def test_haste_first_when_both_can_be_paid(self):
        haste = self.put(0, "Enchantment", text="Creatures you control have haste.", zone="hand")
        boss = self.boss("command")
        self.lands(4)
        self.assertIs(self.priority(haste, boss), boss)
        self.lands(2)
        self.assertIs(self.priority(haste, boss), haste)

    def test_a_haste_spell_for_a_commander_that_just_arrived(self):
        self.lands(2)
        spell = self.put(0, "Instant", text="Target creature gains haste until end of turn.", cost="{1}", zone="hand")
        bigger = self.put(0, pt=(7, 7), cost="{7}")
        self.assertIsNone(self.priority(spell))
        boss = self.boss(ready=False)
        self.assertIs(self.priority(spell), spell)
        picked = self.ask("target", ("", {"object": bigger.id}), ("", {"object": boss.id}), prompt=f"Target 1 for {spell.printed['name']}")
        self.assertEqual(picked["object"], boss.id)

    def test_equipment_goes_on_the_commander(self):
        boots = self.put(0, "Artifact", text="Equipped creature has haste.\nEquip {0}", subtypes=["Equipment"])
        bigger, boss = self.put(0, pt=(7, 7), cost="{7}"), self.boss(ready=False)
        self.game.find_actions(0)
        equip = {"action": "activate", "object": boots.id, "card": boots.key, "ability": "equip", "cost": ["0"], "player": 0}
        self.assertEqual(self.ask("priority", ("Pass", {"action": "pass"}), ("Equip", equip)), equip)
        picked = self.ask("target", ("", {"object": bigger.id}), ("", {"object": boss.id}), prompt="Target 1 for equip")
        self.assertEqual(picked["object"], boss.id)

    def test_a_free_spell_does_not_undo_its_own_attack(self):
        bounce = self.put(0, "Instant", text="Return all attacking creatures to their owner's hand.", cost="{4}", zone="exile")
        options = ("", {"action": "cast", "object": bounce.id, "card": bounce.key, "face": 0, "free": True}), ("No", {"action": "decline"})
        self.assertEqual(self.ask("cast", *options)["action"], "decline")
        self.game.state.active = 1
        self.assertEqual(self.ask("cast", *options)["action"], "cast")

    def library(self, size):
        for id in list(self.game.state.zone("library", 0))[size:]:
            self.game.state.move(self.game.state.objects[id], "exile")

    def test_it_does_not_exile_the_last_of_its_own_library(self):
        self.lands(6)
        boss = self.boss("hand", text="When Tester enters, each player exiles the top X cards of their library, where X is the mana spent. "
                         "Whenever Tester attacks, draw a card.")
        self.library(0)
        for n in range(20):
            self.put(0, zone="library")
        self.assertIs(self.priority(boss), boss)
        self.library(8)
        self.assertIsNone(self.priority(boss))

    def test_the_biggest_free_spell_is_cast(self):
        small, big = self.put(0, "Sorcery", text="Draw two cards.", zone="exile"), self.put(0, "Sorcery", text="Take an extra turn.", cost="{9}", zone="exile")
        options = [("Cast", {"action": "cast", "object": o.id, "card": o.key, "face": 0, "free": True}) for o in (small, big)]
        self.assertEqual(self.ask("cast", *options, ("No", {"action": "decline"}))["object"], big.id)


class SharedFixesTest(StyleCase):
    def test_a_fight_uses_its_own_biggest_creature_on_their_best(self):
        self.lands(4)
        text = "Target creature you control fights target creature you don't control."
        fight = self.put(0, "Sorcery", text=text, zone="hand")
        small, big = self.put(0, pt=(1, 1)), self.put(0, pt=(5, 5))
        theirs, huge = self.put(1, pt=(4, 4), cost="{5}"), self.put(1, pt=(9, 9), cost="{9}")
        self.assertIs(self.priority(fight), fight)
        prompt = f"Target 1 for {fight.printed['name']}"
        self.assertEqual(self.ask("target", *[("", {"object": o.id}) for o in (small, big)], prompt=prompt)["object"], big.id)
        self.assertEqual(self.ask("target", *[("", {"object": o.id}) for o in (theirs, huge)], prompt=prompt)["object"], theirs.id)

    def test_a_fight_it_would_lose_is_not_worth_it(self):
        self.lands(4)
        fight = self.put(0, "Sorcery", text="Target creature you control fights target creature you don't control.", zone="hand")
        self.put(0, pt=(5, 5), cost="{8}")
        self.put(1, pt=(5, 4), cost="{4}")
        self.assertIsNone(self.priority(fight))
        self.put(1, pt=(4, 4), cost="{4}")
        self.assertIs(self.priority(fight), fight)

    def test_one_sided_damage_from_its_creature_is_always_safe(self):
        self.lands(4)
        text = "Target creature you control deals damage equal to its power to target creature you don't control."
        bite = self.put(0, "Sorcery", text=text, zone="hand")
        self.put(0, pt=(5, 1), cost="{8}")
        self.put(1, pt=(5, 4), cost="{4}")
        self.assertIs(self.priority(bite), bite)

    def test_x_is_for_the_free_spell_it_cast_not_the_last_it_looked_at(self):
        burn = "As an additional cost to cast this spell, pay X life.\nTester deals X damage divided as you choose among any number of target creatures."
        self.put(1, pt=(3, 3), cost="{3}"), self.put(2, pt=(4, 4), cost="{5}")
        first, second = self.put(0, "Instant", text=burn, cost="{9}", zone="exile"), self.put(0, "Sorcery", text="Draw two cards.", zone="exile")
        self.ask("cast", *[("", {"action": "cast", "object": o.id, "card": o.key, "face": 0, "free": True}) for o in (first, second)])
        self.assertEqual(self.ask("x", *[("", {"x": n}) for n in range(41)]), {"x": 7})  # enough to kill both, and no more

    def test_divided_damage_kills_what_it_can(self):
        small, big = self.put(1, pt=(2, 2), cost="{2}"), self.put(2, pt=(3, 4), cost="{4}")
        self.bot.text = "tester deals six damage divided as you choose among any number of target creatures."
        for obj in (small, big):
            self.ask("target", ("", {"object": obj.id}), prompt="Target 1 for Tester")
        self.assertEqual(self.ask("divide", *[("", {"shares": [n, 6 - n]}) for n in range(1, 6)]), {"shares": [2, 4]})

    def test_divided_damage_one_creature_at_a_time(self):
        small, big = self.put(1, pt=(2, 2), cost="{2}"), self.put(2, pt=(3, 4), cost="{4}")
        for obj in (small, big, small):
            self.ask("target", ("", {"object": obj.id}), prompt="Target 1 for Tester")
        for want in (2, 4):
            self.assertEqual(self.ask("divide", *[("", {"count": n}) for n in range(1, 9)]), {"count": want})

    def test_it_does_not_draw_more_cards_than_it_has(self):
        self.lands(4)
        draw = self.put(0, "Sorcery", text="Draw seven cards.", zone="hand")
        for id in list(self.game.state.zone("library", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        for n in range(8):
            self.put(0, zone="library")
        self.assertIsNone(self.priority(draw))
        for n in range(8):
            self.put(0, zone="library")
        self.assertIs(self.priority(draw), draw)

    def test_it_pays_life_for_cards_only_while_it_has_some_to_spare(self):
        cheap, dear = "Create a Treasure token. You lose 1 life.", "Draw a card. You lose 2 life."
        options = [("", {"modes": m, "text": t}) for m, t in (([0], cheap), ([1], dear), ([0, 1], cheap + " " + dear))]
        self.assertEqual(self.ask("modes", *options)["modes"], [0, 1])
        self.game.state.players[0].life = 3
        self.assertEqual(self.ask("modes", *options)["modes"], [0])

    def test_it_declines_cards_it_does_not_have(self):
        options = ("Yes", {"accept": True}), ("No", {"accept": False})
        self.assertTrue(self.ask("offer", *options, prompt="Have this happen: you draw three cards?")["accept"])
        for id in list(self.game.state.zone("library", 0))[2:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertFalse(self.ask("offer", *options, prompt="Have this happen: you draw three cards?")["accept"])
        for n in range(5):
            self.put(0, zone="library")
        self.assertFalse(self.ask("offer", *options, prompt="Have this happen: you draw three cards?")["accept"])  # nearly empty
        self.assertTrue(self.ask("offer", *options, prompt="Search your library for a land card?")["accept"])

    def test_wipes_worded_in_other_ways(self):
        for text in ("Each creature gets twice -X/-X until end of turn.", "When Tester enters, each other creature gets -1/-1 until end of turn.",
                     "Destroy each nonland permanent with mana value X or less.", "Each player sacrifices thirteen creatures of their choice."):
            self.assertIn("wipe", test_bot.role(text, "Sorcery"), text)


if __name__ == "__main__":
    unittest.main()
