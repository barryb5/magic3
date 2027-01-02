"""The two styles built around what a commander does: one that attacks with a tribe, and one that hurts everybody a little each turn."""
import unittest

from magic3.bot import roles
from magic3.bot.styles import Punisher, Tribal
from tests.test_punishers import Punishers
from tests.test_styles import StyleCase

MANA = "{T}: Add {G}."
TRIBE = ("Whenever Tester attacks, put X +1/+1 counters on each creature you control, where X is the number of Elves you control. "
         "Draw a card for each Wolf you control.")
AGAIN = "Untap all creatures you control that attacked this turn. After this main phase, there is an additional combat phase."
EVERY = "Until end of turn, creatures you control get +2/+0 and gain all creature types."
STINGS = "Whenever an opponent loses life for the first time during each of their turns, put a +1/+1 counter on Tester and draw a card."
UPKEEP = "At the beginning of each player's upkeep, Tester deals 1 damage to that player."
RETURNS = "Enchant creature or planeswalker you control\nWhen enchanted permanent dies or is put into exile, return that card to the battlefield under your control."
REBIRTH = ('Choose target creature. You lose 2 life. Until end of turn, that creature gains "When this creature dies, return it to the battlefield '
           'tapped under its owner\'s control."')
BOOTS = "Equipped creature has haste and shroud.\nEquip {0}"
TURNS_AWAY = "Change the target of target spell or ability with a single target."


class TribalTest(StyleCase):
    style = Tribal

    def boss(self, zone="battlefield", ready=True, **more):
        boss = self.put(0, pt=(5, 5), cost="{5}", zone=zone, text=TRIBE, keywords=["Vigilance"], supertypes=["Legendary"], subtypes=["Wolf"], **more)
        boss.card.commander, boss.ready = True, ready
        return boss

    def elf(self, zone="battlefield", **more):
        return self.put(0, **{"pt": (1, 1), "cost": "{1}", "zone": zone, "subtypes": ["Elf"], **more})

    def attacked(self, *creatures):
        for n, obj in enumerate(creatures):
            self.game.board.post("note", name="attacked", data=[obj.id, n, 1, 1])

    def test_mana_elves_come_before_other_mana_and_other_creatures(self):
        self.lands(4)
        elf, rock, big = self.elf("hand", text=MANA), self.put(0, "Enchantment", text=MANA, cost="{1}", zone="hand"), self.put(0, pt=(4, 4), cost="{4}", zone="hand")
        self.boss("command")
        self.assertIs(self.priority(big, rock, elf), elf)

    def test_it_finds_the_color_that_its_first_elves_need(self):
        self.elf("hand", text=MANA, cost="{G}")
        lands = []
        for makes in (["R", "W"], ["G"], ["R"]):
            lands.append(self.put(0, "Land", cost=None, zone="library"))
            lands[-1].card.data["producedMana"] = makes
        self.assertEqual(self.ask("search", *[("", {"object": o.id}) for o in lands])["object"], lands[1].id)
        self.game.state.move(lands[1], "battlefield")
        self.assertEqual(self.ask("search", *[("", {"object": o.id}) for o in lands[::2]])["object"], lands[0].id)

    def test_its_commander_comes_as_soon_as_it_can(self):
        self.lands(5)
        boss, elf = self.boss("command"), self.elf("hand", text=MANA)
        self.assertIs(self.priority(elf, boss), boss)

    def test_creatures_its_commander_counts_come_before_bigger_ones(self):
        self.lands(6)
        self.boss("command")
        big = self.put(0, pt=(6, 6), cost="{6}", zone="hand")
        for kin in (self.elf("hand"), self.put(0, pt=(1, 1), cost="{2}", zone="hand", keywords=["Changeling"], subtypes=["Shapeshifter"])):
            self.assertIs(self.priority(big, kin), kin)

    def test_its_commander_attacks_into_danger_when_it_has_elves_to_grow(self):
        boss = self.boss()
        for p in (1, 2):
            for _ in range(2):
                self.put(p, pt=(9, 9))
        self.assertEqual(self.attacks(boss), [None])
        self.elf(), self.elf()
        self.assertNotIn(None, self.attacks(boss))

    def test_elves_attack_as_big_as_they_are_about_to_be(self):
        elves = [self.elf() for _ in range(3)]
        for p in (1, 2):
            self.put(p, pt=(2, 2)), self.put(p, pt=(2, 2))
        self.assertEqual(set(self.attacks(*elves)), {None})
        boss = self.boss()
        self.assertNotIn(None, self.attacks(boss, *elves))
        self.assertEqual(self.bot.boost, 0)

    def test_it_does_not_draw_its_last_cards_by_attacking(self):
        boss = self.boss()
        self.elf()
        self.assertNotIn(None, self.attacks(boss))
        for id in list(self.game.state.zone("library", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        self.put(0, zone="library")
        self.assertEqual(self.attacks(boss), [None])

    def test_another_combat_once_its_commander_has_attacked(self):
        self.lands(6)
        again, boss = self.put(0, "Sorcery", text=AGAIN, zone="hand"), self.boss()
        self.elf(), self.elf()
        self.game.state.step = "main-2"
        self.assertIsNone(self.priority(again))
        self.attacked(boss)  # with vigilance, so it isn't tapped
        self.assertIs(self.priority(again), again)
        self.game.state.step = "main-1"
        self.assertIsNone(self.priority(again))

    def test_another_combat_during_combat(self):
        text = ("Cast this spell only during combat on your turn.\nChoose one —\n• Creatures you control gain double strike until end of turn.\n"
                "• Untap all creatures you control. After this phase, there is an additional combat phase.")
        self.lands(6)
        beating, boss = self.put(0, "Instant", text=text, zone="hand"), self.boss()
        self.elf(), self.elf()
        self.fight(boss)
        self.game.state.step = "declare-blockers"
        self.assertIsNone(self.priority(beating))
        self.attacked(boss)
        self.assertIs(self.priority(beating), beating)
        modes = [("", {"modes": [n], "text": line[2:], "cost": []}) for n, line in enumerate(text.split("\n")[2:])]
        self.assertEqual(self.ask("modes", *modes)["modes"], [1])

    def test_all_creature_types_before_its_commander_attacks(self):
        self.lands(6)
        claws = self.put(0, "Instant", text=EVERY, cost="{3}", zone="hand")
        others = [self.put(0, pt=(2, 2)) for _ in range(3)]
        boss = self.boss(ready=False)
        for obj in others:
            obj.ready = False
        self.assertIsNone(self.priority(claws))  # nobody can attack
        boss.ready = True
        self.assertIs(self.priority(claws), claws)

    def test_all_creature_types_from_an_ability_with_x(self):
        text = "{X}: Until end of turn, creatures you control have base power and toughness X/X and gain all creature types."
        entity = self.put(0, pt=(1, 1), text=text, keywords=["Changeling"])
        [self.put(0, pt=(1, 1)) for _ in range(3)]
        act = {"action": "activate", "object": entity.id, "card": entity.key, "ability": entity.key + "-1", "cost": ["X"], "player": 0}
        options = ("Pass", {"action": "pass"}), ("Activate", act)
        self.lands(4)
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options)["action"], "pass")
        self.boss()
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options), act)

    def test_a_land_joins_in_as_every_type(self):
        text = "{T}: Add {C}.\n{1}: Tester becomes a 2/2 creature with all creature types until end of turn. It's still a land."
        land = self.put(0, "Land", text=text, cost=None)
        act = {"action": "activate", "object": land.id, "card": land.key, "ability": land.key + "-2", "cost": ["1"], "player": 0}
        options = ("Pass", {"action": "pass"}), ("Activate", act)
        self.lands(2), self.elf()
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options)["action"], "pass")
        self.boss()
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options), act)

    def test_the_chosen_type_is_its_commanders(self):
        self.elf(), self.elf(), self.boss()
        self.assertEqual(self.ask("creature-type", ("Elf", {"kind": "Elf"}), ("Wolf", {"kind": "Wolf"})), {"kind": "Wolf"})

    def test_what_doubles_its_trigger_comes_before_creatures(self):
        self.lands(5)
        self.boss()
        text = "If a triggered ability of a legendary creature you control triggers, that ability triggers an additional time."
        twice, elf = self.put(0, "Enchantment", text=text, cost="{4}", zone="hand"), self.elf("hand")
        self.assertIs(self.priority(elf, twice), twice)

    def test_mana_is_kept_to_protect_its_commander(self):
        self.lands(3)
        self.put(0, "Instant", text="Permanents you control gain hexproof and indestructible until end of turn.", cost="{2}", zone="hand")
        elf = self.elf("hand", cost="{2}")
        self.assertIs(self.priority(elf), elf)
        self.boss()
        self.assertIsNone(self.priority(elf))


class PunisherTest(StyleCase):
    style = Punisher

    def boss(self, zone="battlefield", pt=(4, 4), **more):
        boss = self.put(0, pt=pt, cost="{4}", zone=zone, text=STINGS, keywords=["Flying"], supertypes=["Legendary"], **more)
        boss.card.commander = True
        return boss

    def hurts(self, zone="battlefield", text=UPKEEP, cost="{2}", **more):
        return self.put(0, "Enchantment", text=text, cost=cost, zone=zone, **more)

    def test_how_often_a_card_hurts_an_opponent_in_their_own_turn(self):
        for text in (UPKEEP, "Whenever an opponent draws a card, Tester deals 1 damage to that player.", "Whenever a player casts a spell, they lose 1 life.",
                     "At the beginning of each opponent's upkeep, Tester deals 2 damage to that player unless they sacrifice a creature of their choice.",
                     "Whenever a player taps a land for mana, Tester deals 1 damage to that player.",
                     "At the beginning of each player's end step, Tester deals X damage to that player, where X is the number of untapped lands they control."):
            self.assertEqual(roles.sting(text), 1, text)
        for text in ("Whenever a land enters, Tester deals 2 damage to that land's controller.", "Whenever a player casts a noncreature spell, they lose 2 life.",
                     "Whenever a creature an opponent controls enters, you may have that player lose 1 life.",
                     "Whenever Tester or another creature dies, target player loses 1 life and you gain 1 life.",
                     "Whenever a player casts a spell, if no mana was spent to cast that spell, Tester deals 5 damage to that player."):
            self.assertTrue(0 < roles.sting(text) < 1, text)
        for text in ("At the beginning of your upkeep, you lose 1 life.", "Whenever Tester attacks, draw a card.", "Tester deals 3 damage to any target.",
                     "Flying", "When Tester enters, each opponent loses 2 life.", STINGS):
            self.assertEqual(roles.sting(text), 0, text)

    def test_what_hurts_comes_before_its_commander_until_something_hurts_most_turns(self):
        self.lands(4)
        boss, first = self.boss("command"), self.hurts("hand")
        self.assertIs(self.priority(boss, first), first)
        self.hurts(text="Whenever a creature an opponent controls enters, you may have that player lose 1 life.")
        self.assertIs(self.priority(boss, first), first)
        self.hurts(text="Whenever a player casts a noncreature spell, they lose 2 life.")  # most turns will do
        self.assertIs(self.priority(boss, first), boss)

    def test_its_commander_is_put_off_only_at_first(self):
        self.lands(4)
        boss, cheap, first = self.boss("command"), self.hurts("hand", cost="{1}"), self.hurts("hand")
        self.assertIs(self.priority(boss, cheap), boss)  # not for one mana
        self.assertIs(self.priority(boss, first), first)
        self.game.state.players[0].commander_casts[boss.card.id] = 1
        self.assertIs(self.priority(boss, first), boss)
        self.game.state.players[0].commander_casts[boss.card.id] = 0
        self.lands(2)
        self.assertIs(self.priority(boss, first), boss)  # there is mana for both

    def test_103_5c_a_hand_with_two_lands_goes_back_while_that_is_free(self):
        for id in list(self.game.state.zone("hand", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        for _ in range(5):
            self.hurts("hand")
        for _ in range(2):
            self.put(0, "Land", cost=None, zone="hand")

        def keeps(taken):
            return self.ask("mulligan", *[("", {"keep": keep, "taken": taken}) for keep in (False, True)])["keep"]
        self.assertEqual((keeps(0), keeps(1)), (False, True))
        self.put(0, "Land", cost=None, zone="hand")
        self.assertTrue(keeps(0))

    def test_its_commander_comes_when_nothing_else_hurts(self):
        self.lands(5)
        boss, other = self.boss("command"), self.put(0, pt=(5, 5), cost="{5}", zone="hand")
        self.assertIs(self.priority(boss, other), boss)

    def test_what_hurts_more_often_comes_first(self):
        self.lands(5)
        often = self.hurts("hand")
        seldom = self.hurts("hand", "Whenever a creature an opponent controls enters, that player loses 1 life.", "{3}")
        self.assertIs(self.priority(seldom, often), often)

    def test_more_damage_needs_something_to_multiply(self):
        self.lands(6)
        triple = self.hurts("hand", "If a source you control would deal damage to a permanent or player, it deals triple that damage to that permanent or player instead.", "{6}")
        draws = self.put(0, "Sorcery", text="Draw three cards.", zone="hand")
        self.assertIs(self.priority(triple, draws), draws)
        self.hurts(), self.hurts()
        self.assertIs(self.priority(triple, draws), triple)

    def test_it_does_not_hurt_itself_when_it_would_die_first(self):
        self.lands(4)
        both = self.hurts("hand")
        self.game.state.players[0].life = 7
        self.assertIsNone(self.priority(both))
        only = self.hurts("hand", "Whenever an opponent draws a card, Tester deals 1 damage to that player.")
        self.assertIs(self.priority(only), only)
        for p in (1, 2):
            self.game.state.players[p].life = 5
        self.assertIs(self.priority(both), both)

    def test_a_spell_aimed_at_its_commander_is_turned_on_another_creature(self):
        self.lands(2)
        boss, theirs, small = self.boss(), self.put(2, pt=(6, 6), cost="{6}"), self.put(1, pt=(1, 1), cost="{1}")
        turn = self.put(0, "Instant", text=TURNS_AWAY, cost="{2}", zone="hand")
        self.assertIsNone(self.priority(turn))
        kill = self.spell("Destroy target creature.", {"object": boss.id})
        self.assertIs(self.priority(turn), turn)
        options = [("", {"object": o.id}) for o in (boss, theirs, small)]
        self.assertEqual(self.ask("target", *options, prompt=f"New target for {kill.printed['name']}")["object"], theirs.id)

    def test_of_several_modes_the_one_that_turns_a_spell_away(self):
        self.lands(2)
        modes = ["Destroy target artifact.", TURNS_AWAY]
        both = self.put(0, "Instant", text="Choose one —\n" + "\n".join("• " + m for m in modes), cost="{2}", zone="hand")
        boss = self.boss()
        self.put(1, "Artifact", cost="{5}")
        self.spell("Destroy target creature.", {"object": boss.id})
        self.assertIs(self.priority(both), both)
        self.assertEqual(self.ask("modes", *[("", {"modes": [n], "text": m}) for n, m in enumerate(modes)])["modes"], [1])

    def test_mana_is_kept_to_protect_its_commander_rather_than_hurt_more(self):
        self.lands(3)
        more = self.hurts("hand")
        self.put(0, "Instant", text=TURNS_AWAY, cost="{2}", zone="hand")
        self.assertIs(self.priority(more), more)
        self.boss(), self.hurts()
        self.assertIsNone(self.priority(more))
        self.lands(1)
        self.assertIs(self.priority(more), more)

    def test_an_aura_that_brings_it_back_waits_for_its_commander(self):
        self.lands(2)
        ghost, other = self.hurts("hand", RETURNS, "{1}", subtypes=["Aura"]), self.put(0, pt=(9, 9), cost="{9}")
        self.assertIsNone(self.priority(ghost))
        boss = self.boss()
        self.assertIs(self.priority(ghost), ghost)
        picked = self.ask("target", *[("", {"object": o.id}) for o in (other, boss)], prompt=f"Target 1 for {ghost.printed['name']}")
        self.assertEqual(picked["object"], boss.id)

    def test_it_does_not_wipe_away_its_own_commander_unless_it_is_about_to_die(self):
        self.lands(6)
        wipe = self.put(0, "Sorcery", text="Destroy all creatures.", cost="{4}", zone="hand")
        for _ in range(4):
            self.put(1, pt=(5, 5), cost="{6}")
        self.assertIs(self.priority(wipe), wipe)
        self.boss()
        self.assertIsNone(self.priority(wipe))
        self.game.state.players[0].life = 20
        self.assertIs(self.priority(wipe), wipe)

    def test_it_never_sacrifices_its_commander_to_pay_for_a_spell(self):
        text = "You may sacrifice a nontoken black creature rather than pay this spell's mana cost.\nEach opponent sacrifices a creature of their choice."
        flare = self.put(0, "Instant", text=text, cost="{2}{B}{B}", zone="hand")
        boss = self.boss()
        boss.card.data["faces"][0]["colors"] = ["B"]
        for p in (1, 2):
            self.put(p, pt=(7, 7), cost="{7}")
        self.game.find_actions(0)
        cast = {"action": "cast", "object": flare.id, "card": flare.key, "face": 0, "from": "hand", "player": 0, "cost": [], "pay-with": "tester-cost"}
        options = ("Pass", {"action": "pass"}), ("Cast", cast)
        self.assertEqual(self.ask("priority", *options)["action"], "pass")
        self.put(0, pt=(1, 1), cost="{1}")  # of the wrong color
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options)["action"], "pass")
        small = self.put(0, pt=(1, 1), cost="{1}")
        small.card.data["faces"][0]["colors"] = ["B"]
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options), cast)

    def test_903_9a_it_leaves_its_commander_where_something_will_return_it(self):
        """Played by the engine, as it decides when it asks."""
        for enchanted, ends in ((False, "command"), (True, "battlefield")):
            table = Punishers()
            ghost = table.start(RETURNS, "Enchantment", 2, subtypes=["Aura"])
            game, boss = table.game, table.put("bear")
            boss.card.commander = True
            ghost.host = {"object": boss.id} if enchanted else {"object": table.put("bear").id}
            bot = Punisher(game, 0)

            def play(steps):
                try:
                    decision = next(steps)
                    while True:
                        decision = steps.send(bot.choose(decision))
                except StopIteration:
                    pass
            play(game.carry_out([{"action": "destroy", "object": boss.id}]))
            play(game.settle())
            while game.state.zone("stack"):
                play(game.resolve_top())
                play(game.settle())
            self.assertEqual([obj.zone for obj in game.state.objects.values() if obj.card and obj.card is boss.card], [ends])

    def test_a_spell_that_returns_it_answers_destruction_and_not_bouncing(self):
        self.lands(1)
        boss, rebirth = self.boss(), self.put(0, "Instant", text=REBIRTH, cost="{1}", zone="hand")
        kill = self.spell("Destroy target creature.", {"object": boss.id})
        self.assertIs(self.priority(rebirth), rebirth)
        picked = self.ask("target", *[("", {"object": o.id}) for o in (self.put(0, pt=(9, 9)), boss)], prompt=f"Target 1 for {rebirth.printed['name']}")
        self.assertEqual(picked["object"], boss.id)
        self.game.state.move(kill, "graveyard")
        self.spell("Return target creature to its owner's hand.", {"object": boss.id})
        self.assertIsNone(self.priority(rebirth))

    def test_it_waits_a_turn_to_have_mana_for_protection_too(self):
        self.lands(4)
        boss, more = self.boss("command"), self.hurts("hand")
        self.hurts()
        self.assertIs(self.priority(more, boss), boss)
        ghost = self.hurts("hand", RETURNS, "{1}", subtypes=["Aura"])
        self.assertIs(self.priority(more, boss), boss)  # no land to play next turn
        self.put(0, "Land", cost=None, zone="hand")
        self.assertIs(self.priority(more, boss), more)
        self.assertIs(self.priority(boss), boss)  # with nothing else to do
        self.lands(1)
        self.assertIs(self.priority(more, boss), boss)
        self.game.state.move(ghost, "graveyard")
        self.put(0, "Instant", text="This spell costs {3} less to cast if you control a creature with power 4 or greater.\n" + TURNS_AWAY, cost="{4}", zone="hand")
        self.assertIs(self.priority(more, boss), boss)  # which will cost one

    def test_boots_come_before_its_commander_once_something_hurts(self):
        self.lands(3)
        boots, more = self.put(0, "Artifact", text=BOOTS, cost="{2}", zone="hand", subtypes=["Equipment"]), self.hurts("hand")
        self.boss("command")
        self.assertIs(self.priority(boots, more), more)
        self.hurts()
        self.assertIs(self.priority(boots, more), boots)

    def test_an_aura_goes_on_before_the_boots_that_would_stop_it(self):
        self.lands(2)
        ghost = self.hurts("hand", RETURNS, "{1}", subtypes=["Aura"])
        boots = self.put(0, "Artifact", text=BOOTS, subtypes=["Equipment"])
        self.boss()
        self.game.find_actions(0)
        equip = {"action": "activate", "object": boots.id, "card": boots.key, "ability": "equip", "cost": ["0"], "player": 0}
        cast = {"action": "cast", "object": ghost.id, "card": ghost.key, "face": 0, "from": "hand", "player": 0, "cost": ["1"]}
        self.assertEqual(self.ask("priority", ("Pass", {"action": "pass"}), ("Equip", equip), ("Cast", cast)), cast)

    def test_it_discards_what_protects_its_commander_last(self):
        self.lands(6)
        keep = self.put(0, "Instant", text=TURNS_AWAY, cost="{1}", zone="hand")
        other = self.put(0, pt=(3, 3), cost="{3}", zone="hand")
        self.assertEqual(self.ask("discard", *[("", {"object": o.id}) for o in (keep, other)])["object"], other.id)

    def test_it_attacks_when_staying_home_would_not_save_it(self):
        boss = self.boss(pt=(7, 7))
        self.game.state.players[0].life = 20
        self.put(1, pt=(15, 15))
        self.assertEqual(self.attacks(boss), [None])  # it can block that
        for p in (1, 2):
            for _ in range(3):
                self.put(p, pt=(10, 10))
        self.assertNotIn(None, self.attacks(boss))

    def test_boots_move_to_its_commander(self):
        boots = self.put(0, "Artifact", text="Equipped creature has haste and shroud.\nEquip {0}", subtypes=["Equipment"])
        other = self.put(0, pt=(2, 2))
        boots.host = {"object": other.id}
        equip = {"action": "activate", "object": boots.id, "card": boots.key, "ability": "equip", "cost": ["0"], "player": 0}
        options = ("Pass", {"action": "pass"}), ("Equip", equip)
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options)["action"], "pass")
        boss = self.boss()
        self.game.find_actions(0)
        self.assertEqual(self.ask("priority", *options), equip)
        boots.host = {"object": boss.id}
        self.bot.used.clear()
        self.assertEqual(self.ask("priority", *options)["action"], "pass")

    def test_creatures_that_hurt_do_not_trade_with_ordinary_ones(self):
        mine = self.put(0, pt=(2, 2), cost="{2}", text=UPKEEP)
        for p in (1, 2):
            self.put(p, pt=(2, 2), cost="{2}")
        self.assertEqual(self.attacks(mine), [None])
        self.assertNotIn(None, self.attacks(self.put(0, pt=(2, 2), cost="{2}")))

    def test_its_commander_attacks_whoever_is_closest_to_dying_when_that_is_safe(self):
        boss = self.boss()
        self.put(1, pt=(6, 6), cost="{6}")
        self.game.state.players[2].life = 15
        self.assertEqual(self.attacks(boss), [2])
        for p in (1, 2):
            self.put(p, pt=(9, 9), cost="{2}", keywords=["Flying"])
        self.assertEqual(self.attacks(boss), [None])

    def test_903_10a_it_finishes_someone_with_commander_damage(self):
        boss = self.boss(pt=(7, 7))
        self.game.state.players[2].life = 20
        self.game.state.players[1].commander_damage[boss.card.id] = 14
        self.assertEqual(self.attacks(boss), [1])


if __name__ == "__main__":
    unittest.main()
