"""The bot that plays any seat: what it takes a card to be for, and what it does with it."""
import unittest

from magic3.bot.player import Bot
from magic3.bot.roles import aim, amount, line_of, roles
from magic3.engine.combat import Attack
from magic3.engine.game import Decision, Option
from tests.test_engine import CARDS, card, new_game


def role(text, types="Instant", cost="{1}{G}", **more):
    return roles(card("Tester", types, cost, text=text, **more)["faces"][0])


class RolesTest(unittest.TestCase):
    def test_what_a_card_is_for(self):
        for text, types, expected in [
                ("Whenever a creature you control attacks, draw a card.", "Enchantment", "draw-engine"),
                ("At the beginning of your upkeep, you draw a card and you lose 1 life.", "Enchantment", "draw-engine"),
                ("{2}, {T}: Draw a card.", "Artifact", "draw-engine"),
                ("Whenever Tester deals combat damage to a player, exile the top card of your library. You may play it this turn.",
                 "Creature", "draw-engine"),
                ("Draw three cards.", "Sorcery", "draw"),
                ("{T}: Add {G}.", "Creature", "ramp"),
                ("Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.", "Sorcery", "ramp"),
                ("Search your library for a creature card, reveal it, put it into your hand, then shuffle.", "Sorcery", "tutor"),
                ("Destroy target creature.", "Instant", "removal"),
                ("Tester deals 3 damage to any target.", "Instant", "removal"),
                ("Return target nonland permanent to its owner's hand.", "Instant", "removal"),
                ("Target creature gets -3/-3 until end of turn.", "Instant", "removal"),
                ("Each opponent sacrifices a creature with the greatest mana value.", "Instant", "removal"),
                ("Tester deals X damage divided as you choose among any number of target creatures.", "Instant", "removal"),
                ("Enchant creature\nEnchanted creature can't attack or block.", "Enchantment", "removal"),
                ("Enchant land\nWhenever enchanted land is tapped for mana, its controller adds an additional {G}.", "Enchantment", "ramp"),
                ("{T}: Untap target Forest.", "Creature", "ramp"),
                ("Counter target noncreature spell.", "Instant", "counterspell"),
                ("Destroy all creatures.", "Sorcery", "wipe"),
                ("Tester deals 4 damage to each creature.", "Sorcery", "wipe"),
                ("Return all nonland permanents to their owners' hands.", "Sorcery", "wipe"),
                ("Target creature you control gains hexproof and indestructible until end of turn.", "Instant", "protection"),
                ("Permanents you control phase out.", "Instant", "protection"),
                ("Prevent all combat damage that would be dealt this turn.", "Instant", "fog"),
                ("Return all attacking creatures to their owner's hand.", "Instant", "fog"),
                ("Creatures you control get +3/+3 and gain trample until end of turn.", "Sorcery", "team-pump"),
                ("Untap all creatures you control. After this main phase, there is an additional combat phase.", "Sorcery", "team-pump"),
                ("Target creature gets +4/+4 until end of turn.", "Instant", "pump"),
                ("Return target creature card from your graveyard to your hand.", "Sorcery", "recursion")]:
            self.assertIn(expected, role(text, types), text)

    def test_what_a_card_is_not_for(self):
        for text, types, wrong in [
                ("When Tester enters, draw a card.", "Creature", "draw-engine"),
                ("Whenever an opponent draws a card, you gain 1 life.", "Enchantment", "draw-engine"),
                ("Whenever you draw a card, put a +1/+1 counter on Tester.", "Creature", "draw-engine"),
                ("Destroy all creatures.", "Sorcery", "removal"),
                ("Exile target creature you control, then return it to the battlefield.", "Instant", "removal"),
                ("Return all attacking creatures to their owner's hand.", "Instant", "wipe"),
                ("Exile all cards from all graveyards.", "Sorcery", "wipe"),
                ("Return target creature card from your graveyard to your hand.", "Sorcery", "removal"),
                ("Flying (This creature can't be blocked except by creatures that draw a card.)", "Creature", "draw")]:
            self.assertNotIn(wrong, role(text, types), text)

    def test_whether_a_target_is_helped_or_harmed(self):
        for text, expected in [("Destroy target creature.", -1), ("Target creature gets +2/+2.", 1), ("Target opponent discards a card.", -1),
                               ("Target player draws two cards.", 1), ("Exile target creature you control, then return it.", 1),
                               ("Put a +1/+1 counter on target creature.", 1), ("Tap target creature.", -1), ("Untap target land.", 1),
                               ("Enchant creature\nEnchanted creature can't attack or block.", -1),
                               ("Enchant creature\nWhen Tester enters, tap enchanted creature.\nEnchanted creature doesn't untap.", -1),
                               ("Enchant creature\nEnchanted creature gets +2/+2.", 1), ("Gain control of target creature.", -1)]:
            self.assertEqual(aim(text.lower()), expected, text)

    def test_how_much_damage(self):
        self.assertEqual(amount("tester deals 3 damage to any target."), 3)
        self.assertIsNone(amount("destroy target creature."))

    def test_the_line_an_ability_comes_from(self):
        text = "{T}: Add {C}.\n{1}{U}, {T}: Return target Wizard you control to its owner's hand.\n+2: Draw a card.\n−3: Destroy target creature."
        self.assertEqual(line_of(text, {"cost": ["1", "U"], "tap": True}), "return target wizard you control to its owner's hand.")
        self.assertEqual(line_of(text, {"loyalty": 2}), "draw a card.")
        self.assertEqual(line_of(text, {"loyalty": -3}), "destroy target creature.")


class BotTest(unittest.TestCase):
    def setUp(self):
        self.game = new_game(players=3)
        self.bot = Bot(self.game, 0)
        self.game.state.active, self.game.state.step, self.game.state.turn = 0, "main-1", 9
        self.made = 0

    def put(self, player, types="Creature", pt=None, text="", cost="{2}", zone="battlefield", **more):
        self.made += 1
        obj = self.game.state.add_card(player, f"tester-{self.made}", card(f"Tester {self.made}", types, cost, text, pt, **more), zone)
        obj.ready = True
        return obj

    def lands(self, count, player=0):
        for _ in range(count):
            self.game.state.add_card(player, "forest", CARDS["forest"], "battlefield").ready = True

    def ask(self, kind, *options, prompt="", player=0):
        decision = Decision(1, player, kind, prompt, [Option(n, label, data) for n, (label, data) in enumerate(options)])
        return options[self.bot.choose(decision)][1]

    def priority(self, *cards):
        """What it does when it may cast these cards or pass."""
        self.game.find_actions(0)
        options = [("Pass", {"action": "pass"})] + [("Cast", {
            "action": "cast", "object": c.id, "card": c.key, "face": 0, "from": "hand", "player": 0,
            "cost": c.printed["manaCost"]["symbols"]}) for c in cards]
        picked = self.ask("priority", *options)
        return next((c for c in cards if c.id == picked.get("object")), None)

    def spell(self, text, *targets, player=1, types="Instant", cost="{2}"):
        """An opponent's spell on the stack."""
        obj = self.put(player, types, text=text, cost=cost, zone="stack")
        obj.controller = player
        obj.choices = {"targets": [{"mode": None, "slot": 1, **t} for t in targets]}
        return obj

    # --- Its main phase ---

    def test_a_draw_engine_comes_before_a_bigger_creature(self):
        self.lands(6)
        big = self.put(0, pt=(6, 6), cost="{6}", zone="hand")
        engine = self.put(0, "Enchantment", text="At the beginning of your upkeep, draw a card.", cost="{3}", zone="hand")
        self.assertIs(self.priority(big, engine), engine)
        self.assertIs(self.priority(big), big)

    def test_early_ramp_comes_before_a_draw_engine_but_late_ramp_does_not(self):
        engine = self.put(0, "Enchantment", text="At the beginning of your upkeep, draw a card.", zone="hand")
        ramp = self.put(0, "Artifact", text="{T}: Add {C}{C}.", zone="hand")
        self.lands(3)
        self.assertIs(self.priority(engine, ramp), ramp)
        self.lands(6)
        self.assertIs(self.priority(engine, ramp), engine)

    def test_removal_waits_for_something_worth_it(self):
        self.lands(3)
        kill = self.put(0, "Sorcery", text="Destroy target creature.", zone="hand")
        self.put(1, pt=(1, 1), cost="{1}")
        self.assertIsNone(self.priority(kill))
        self.put(1, pt=(6, 6), cost="{6}")
        self.assertIs(self.priority(kill), kill)

    def test_removal_that_cannot_hit_the_threat_waits(self):
        self.lands(3)
        self.put(1, pt=(6, 6), cost="{6}")
        for text in ("Destroy target artifact.", "Tester deals 2 damage to target creature."):
            self.assertIsNone(self.priority(self.put(0, "Sorcery", text=text, zone="hand")), text)

    def test_removal_ignores_what_it_cannot_target_or_destroy(self):
        self.lands(3)
        kill = self.put(0, "Sorcery", text="Destroy target creature.", zone="hand")
        self.put(1, pt=(6, 6), cost="{6}", keywords=["Hexproof"])
        self.put(1, pt=(6, 6), cost="{6}", keywords=["Indestructible"])
        self.assertIsNone(self.priority(kill))

    def test_a_board_wipe_only_when_behind(self):
        self.lands(5)
        wipe = self.put(0, "Sorcery", text="Destroy all creatures.", cost="{4}", zone="hand")
        self.put(0, pt=(5, 5), cost="{5}")
        self.put(1, pt=(5, 5), cost="{5}")
        self.assertIsNone(self.priority(wipe))
        self.put(1, pt=(7, 7), cost="{7}")
        self.assertIs(self.priority(wipe), wipe)

    def test_reactions_are_not_cast_with_nothing_to_react_to(self):
        self.lands(5)
        self.put(0, pt=(5, 5), cost="{5}")
        for text in ("Creatures you control gain indestructible until end of turn.", "Prevent all combat damage that would be dealt this turn."):
            self.assertIsNone(self.priority(self.put(0, text=text, types="Instant", zone="hand")), text)

    def test_mana_is_held_for_a_counterspell_rather_than_a_small_creature(self):
        self.lands(6)
        self.put(0, pt=(6, 6), cost="{6}")
        small = self.put(0, pt=(3, 3), cost="{5}", zone="hand")
        self.assertIs(self.priority(small), small)
        self.put(0, "Instant", text="Counter target spell.", cost="{2}", zone="hand")
        self.assertIsNone(self.priority(small))

    def test_a_team_pump_needs_a_team_and_comes_before_combat(self):
        self.lands(6)
        pump = self.put(0, "Sorcery", text="Creatures you control get +3/+3 and gain trample until end of turn.", zone="hand")
        self.assertIsNone(self.priority(pump))
        self.put(0, pt=(3, 3)), self.put(0, pt=(3, 3))
        self.assertIs(self.priority(pump), pump)
        self.game.state.step = "main-2"
        self.assertIsNone(self.priority(pump))

    def test_an_aura_that_helps_needs_a_creature_of_its_own(self):
        self.lands(3)
        aura = self.put(0, "Enchantment", text="Enchant creature\nEnchanted creature gets +2/+2.", subtypes=["Aura"], zone="hand")
        self.put(1, pt=(6, 6))
        self.assertIsNone(self.priority(aura))
        self.put(0, pt=(2, 2))
        self.assertIs(self.priority(aura), aura)

    def test_a_commander_that_has_become_dear_waits_for_other_spells(self):
        self.lands(9)
        boss = self.put(0, pt=(3, 3), cost="{4}", zone="hand")
        boss.card.commander = True
        other = self.put(0, pt=(6, 6), cost="{6}", zone="hand")
        self.assertIs(self.priority(boss, other), boss)
        self.game.state.players[0].commander_casts[boss.card.id] = 2
        self.assertIs(self.priority(boss, other), other)

    def test_a_second_copy_of_a_legend_stays_in_hand(self):
        self.lands(3)
        self.put(0, pt=(3, 3), supertypes=["Legendary"])
        again = self.put(0, pt=(3, 3), supertypes=["Legendary"], zone="hand")
        again.card.data["faces"][0]["name"] = f"Tester {self.made - 1}"
        self.assertIsNone(self.priority(again))

    def test_an_instant_that_draws_waits_for_the_end_of_the_turn_before(self):
        self.lands(5)
        draw = self.put(0, "Instant", text="Draw two cards.", zone="hand")
        self.assertIsNone(self.priority(draw))
        self.game.state.active, self.game.state.step = 2, "end"
        self.assertIs(self.priority(draw), draw)

    def test_an_ability_is_used_once_a_turn(self):
        rock = self.put(0, "Artifact", text="{0}: Draw a card.")
        self.game.find_actions(0)
        use = ("Activate", {"action": "activate", "object": rock.id, "card": rock.key, "ability": "x", "cost": ["0"], "player": 0})
        self.assertEqual(self.ask("priority", ("Pass", {"action": "pass"}), use)["action"], "activate")
        self.assertEqual(self.ask("priority", ("Pass", {"action": "pass"}), use)["action"], "pass")

    # --- Attacking and blocking ---

    # --- What a permanent has done so far ---

    def hurt(self, source, amount, player=0, times=1):
        for _ in range(times):
            self.game.happened("damage", source=source.id, player=player, amount=amount, combat=True, by=1)
            self.game.happened("lose-life", player=player, amount=amount)

    def test_removal_hits_what_has_done_the_most_damage(self):
        self.lands(3)
        big, busy = self.put(1, pt=(5, 5)), self.put(2, pt=(3, 3))
        target = lambda: self.ask("target", *[("", {"object": o.id}) for o in (big, busy)], prompt=f"Target 1 for {kill.printed['name']}")["object"]
        kill = self.put(0, "Sorcery", text="Destroy target creature.", zone="stack")
        self.assertEqual(target(), big.id)
        self.hurt(busy, 3)
        self.assertEqual(target(), busy.id)

    def test_damage_to_anyone_counts_but_not_to_its_own_controller_or_to_creatures(self):
        mine, other = self.put(1, pt=(2, 2)), self.put(1, pt=(2, 2))
        before = self.bot.worth(mine)
        self.hurt(mine, 4, player=1)
        self.game.happened("damage", source=mine.id, object=other.id, amount=4, combat=False, by=1, excess=0)
        self.assertEqual(self.bot.worth(mine), before)
        self.hurt(mine, 4, player=2)
        self.assertEqual(self.bot.worth(mine), before + 4)

    def test_what_it_does_each_turn_cycle_matters_and_not_the_total(self):
        slow, fast = self.put(1, pt=(2, 2)), self.put(1, pt=(2, 2))
        players = len(self.game.state.players)
        self.game.state.turn = 1 + 4 * players
        slow.entered, fast.entered = 1, 1 + 3 * players
        self.hurt(slow, 4), self.hurt(fast, 4)
        self.assertEqual(self.bot.worth(fast) - self.bot.worth(slow), 3)

    def test_a_record_counts_for_only_so_much(self):
        giant = self.put(1, pt=(2, 2))
        before = self.bot.worth(giant)
        self.hurt(giant, 500)
        self.assertEqual(self.bot.worth(giant), before + 12)

    def attacks(self, *creatures, attacked=None):
        """Whom each of these attacks, or None."""
        self.bot.last = None
        options = [{"action": "attack", "object": c.id, "defender": p, "player": 0} for c in creatures for p in (1, 2)]
        if attacked:
            options += [{"action": "attack", "object": c.id, "defender": attacked.controller, "attacked": attacked.id, "player": 0} for c in creatures]
        found = {}
        while options:
            picked = self.ask("attack", *[("Attack", o) for o in options], ("Done", {"action": "done"}))
            if picked["action"] == "done":
                break
            found[picked["object"]] = picked.get("attacked", picked["defender"])
            options = [o for o in options if o["object"] != picked["object"]]
        return [found.get(c.id) for c in creatures]

    def test_it_attacks_when_that_is_safe_and_not_when_it_would_just_die(self):
        bear = self.put(0, pt=(2, 2))
        self.put(1, pt=(4, 4)), self.put(2, pt=(4, 4))
        self.assertEqual(self.attacks(bear), [None])
        giant = self.put(0, pt=(5, 5))
        self.assertNotEqual(self.attacks(bear, giant)[1], None)

    def test_it_attacks_the_player_who_cannot_block(self):
        bear = self.put(0, pt=(2, 2))
        self.put(1, pt=(4, 4))
        self.assertEqual(self.attacks(bear), [2])

    def combat(self, attacker, *then, defender=2, attacked=None, turn=9):
        """An attack earlier this turn, and what came of it."""
        attack = {"action": "attack", "object": attacker.id, "by": 0, "defender": defender, **({"attacked": attacked} if attacked else {"player": defender})}
        self.game.log += [{"turn": turn, "step": "declare-attackers", **e} for e in ({"action": "begin-step"}, attack)] + [{"turn": turn, "step": "combat-damage", **e} for e in then]

    def test_it_stops_attacking_when_that_keeps_coming_to_nothing(self):
        """All combat damage is prevented this turn, say, and something gives another combat each time."""
        bear = self.put(0, pt=(2, 2))
        self.put(1, pt=(4, 4))
        self.combat(bear)
        self.assertEqual(self.attacks(bear), [2])
        self.combat(bear)
        self.assertEqual(self.attacks(bear), [None])

    def test_another_player_may_still_be_worth_attacking(self):
        bear = self.put(0, pt=(2, 2))
        self.combat(bear), self.combat(bear)
        self.assertEqual(self.attacks(bear), [1])

    def test_attacks_of_an_earlier_turn_do_not_count(self):
        bear = self.put(0, pt=(2, 2))
        self.put(1, pt=(4, 4))
        self.combat(bear, turn=5), self.combat(bear)
        self.assertEqual(self.attacks(bear), [2])

    def test_an_attack_that_did_something_was_worth_it(self):
        bear, walker = self.put(0, pt=(2, 2)), self.put(2, "Planeswalker")
        self.put(1, pt=(4, 4))
        hit = {"action": "damage", "source": bear.id, "amount": 2, "combat": True, "by": 0}
        gone = {"action": "move", "object": 99, "was": 98, "player": 2, "from": "battlefield", "to": "graveyard"}
        for came in ({**hit, "player": 2}, gone, {"action": "draw-card", "player": 0}):
            with self.subTest(came["action"]):
                self.game.log.clear()
                self.combat(bear), self.combat(bear), self.combat(bear, came)
                self.assertEqual(self.attacks(bear), [2])
        self.game.log.clear()
        self.combat(bear), self.combat(bear, {**hit, "object": walker.id}, attacked=walker.id)
        self.assertEqual(self.attacks(bear), [2])

    def test_a_flyer_passes_over_ground_creatures(self):
        self.put(1, pt=(4, 4)), self.put(2, pt=(4, 4), text="Reach", keywords=["Reach"])
        self.assertEqual(self.attacks(self.put(0, pt=(2, 2), keywords=["Flying"])), [1])

    def test_everyone_attacks_when_that_kills(self):
        self.game.state.players[2].life = 4
        mine = [self.put(0, pt=(2, 2)) for _ in range(3)]
        self.put(2, pt=(5, 5))
        self.assertEqual(self.attacks(*mine), [2, 2, 2])

    def test_it_keeps_blockers_home_when_the_swing_back_would_kill(self):
        mine = [self.put(0, pt=(3, 3)), self.put(0, pt=(3, 4))]
        self.put(1, pt=(9, 1)).tapped = True
        self.assertEqual(self.attacks(*mine), [1, 1])  # its only creature is tapped
        self.game.state.players[0].life = 5
        self.assertEqual(sum(a is not None for a in self.attacks(*mine)), 1)

    def test_it_leaves_a_margin_for_creatures_that_could_join_the_swing_back(self):
        mine = [self.put(0, pt=(3, 3)), self.put(0, pt=(3, 4))]
        self.put(1, pt=(9, 1)).tapped = True
        self.game.state.players[0].life = 11
        self.assertEqual(sum(a is not None for a in self.attacks(*mine)), 1)

    def test_a_crowd_attacks_past_one_good_blocker(self):
        self.put(1, pt=(4, 4)), self.put(2, pt=(4, 4))
        self.game.state.players[2].life = 20
        crowd = [self.put(0, pt=(2, 2), cost="{1}") for _ in range(6)]
        self.assertEqual(set(self.attacks(*crowd)), {2})
        self.assertEqual(set(self.attacks(*crowd[:2])), {None})

    def test_vigilance_attacks_and_stays_home(self):
        self.game.state.players[0].life = 5
        self.put(1, pt=(9, 1)).tapped = True
        self.assertEqual(self.attacks(self.put(0, pt=(3, 3), keywords=["Vigilance"])), [1])

    def test_a_planeswalker_is_attacked_with_just_enough(self):
        walker = self.put(1, "Planeswalker")
        walker.counters["loyalty"] = 3
        self.assertEqual(sorted(map(str, self.attacks(self.put(0, pt=(3, 3)), self.put(0, pt=(4, 4)), attacked=walker)))[-1], str(walker.id))

    def test_mana_creatures_stay_home(self):
        self.assertEqual(self.attacks(self.put(0, pt=(1, 1), text="{T}: Add {G}.")), [None])

    def blocks(self, blockers, *attackers):
        self.game.state.active, self.bot.last = 1, None
        self.game.state.attacks = {a.id: Attack(0) for a in attackers}
        options = [{"action": "block", "object": b.id, "attacker": a.id, "player": 0} for b in blockers for a in attackers]
        found = {}
        while options:
            picked = self.ask("block", *[("Block", o) for o in options], ("Done", {"action": "done"}))
            if picked["action"] == "done":
                break
            found[picked["object"]] = picked["attacker"]
            options = [o for o in options if o["object"] != picked["object"]]
        return [found.get(b.id) for b in blockers]

    def test_a_block_that_kills_and_survives(self):
        wall, bear = self.put(0, pt=(3, 5)), self.put(1, pt=(2, 2))
        self.assertEqual(self.blocks([wall], bear), [bear.id])

    def test_no_block_that_only_loses_a_creature_unless_it_saves_the_game(self):
        bear, giant = self.put(0, pt=(2, 2)), self.put(1, pt=(7, 7), cost="{7}")
        self.assertEqual(self.blocks([bear], giant), [None])
        self.game.state.players[0].life = 7
        self.assertEqual(self.blocks([bear], giant), [giant.id])

    def test_a_creature_that_can_block_several_blocks_as_many_as_it_survives(self):
        wall, bears = self.put(0, pt=(3, 5)), [self.put(1, pt=(2, 2)) for _ in range(3)]
        self.game.state.active, self.bot.last = 1, None
        self.game.state.attacks = {b.id: Attack(0) for b in bears}
        options, found = [{"action": "block", "object": wall.id, "attacker": b.id, "player": 0, "blocks": 99} for b in bears], []
        while (picked := self.ask("block", *[("Block", o) for o in options if o["attacker"] not in found], ("Done", {"action": "done"})))["action"] != "done":
            found.append(picked["attacker"])
        self.assertEqual(len(found), 2)

    def test_a_trade_up_is_taken_and_a_trade_down_is_not(self):
        cheap, dear = self.put(0, pt=(3, 1), cost="{1}"), self.put(1, pt=(5, 3), cost="{5}")
        self.assertEqual(self.blocks([cheap], dear), [dear.id])
        dear, cheap = self.put(0, pt=(5, 3), cost="{5}"), self.put(1, pt=(3, 1), cost="{1}")
        self.assertEqual(self.blocks([dear], cheap), [None])

    # --- Reacting ---

    def test_a_counterspell_for_a_big_spell_and_not_a_small_one(self):
        self.game.state.active = 1
        self.lands(3)
        counter = self.put(0, "Instant", text="Counter target spell.", zone="hand")
        self.spell("Draw a card.", cost="{1}")
        self.assertIsNone(self.priority(counter))
        self.spell("Flying", types="Creature", cost="{7}")
        self.assertIs(self.priority(counter), counter)

    def test_a_counterspell_never_for_its_own_spell(self):
        self.lands(3)
        counter = self.put(0, "Instant", text="Counter target spell.", zone="hand")
        self.spell("Draw seven cards.", cost="{7}", player=0)
        self.assertIsNone(self.priority(counter))

    def test_protection_answers_removal_aimed_at_something_good(self):
        self.lands(3)
        save = self.put(0, "Instant", text="Target creature you control gains hexproof until end of turn.", zone="hand")
        small, big = self.put(0, pt=(1, 1), cost="{1}"), self.put(0, pt=(6, 6), cost="{6}")
        self.spell("Destroy target creature.", {"object": small.id})
        self.assertIsNone(self.priority(save))
        self.spell("Destroy target creature.", {"object": big.id})
        self.assertIs(self.priority(save), save)
        prompt = f"Target 1 for {save.printed['name']}"
        self.assertEqual(self.ask("target", ("", {"object": small.id}), ("", {"object": big.id}), prompt=prompt)["object"], big.id)

    def test_protection_must_be_the_right_kind(self):
        self.lands(3)
        hexproof = self.put(0, "Instant", text="Creatures you control gain hexproof until end of turn.", zone="hand")
        tough = self.put(0, "Instant", text="Creatures you control gain indestructible until end of turn.", zone="hand")
        big = self.put(0, pt=(6, 6), cost="{6}")
        self.spell("Exile target creature.", {"object": big.id})
        self.assertIs(self.priority(hexproof, tough), hexproof)
        self.spell("Destroy all creatures.", types="Sorcery")
        self.assertIs(self.priority(hexproof, tough), tough)
        self.spell("Exile all creatures.", types="Sorcery")
        self.assertIsNone(self.priority(hexproof, tough))

    def test_a_creature_already_safe_is_not_saved_again(self):
        self.lands(3)
        save = self.put(0, "Instant", text="Target creature you control gains hexproof until end of turn.", zone="hand")
        big = self.put(0, pt=(6, 6), cost="{6}", keywords=["Hexproof"])
        self.spell("Destroy target creature.", {"object": big.id})
        self.assertIsNone(self.priority(save))

    def fight(self, attacker, *blockers, step="declare-blockers"):
        self.game.state.step = step
        self.game.state.attacks = {attacker.id: Attack(1 - attacker.controller, blocked=bool(blockers), blockers=[b.id for b in blockers])}

    def test_with_little_life_it_still_makes_others_lose_life(self):
        self.game.state.players[0].life = 5
        for prompt, accepts in (("Have that player lose 1 life?", True), ("Pay 2 life?", False)):
            picked = self.ask("offer", ("Yes", {"accept": True}), ("No", {"accept": False}), prompt=prompt)
            self.assertEqual(picked["accept"], accepts, prompt)

    def test_a_fog_only_when_the_attack_would_kill(self):
        self.lands(3)
        fog = self.put(0, "Instant", text="Prevent all combat damage that would be dealt this turn.", zone="hand")
        self.game.state.active = 1
        self.fight(self.put(1, pt=(7, 7)))
        self.assertIsNone(self.priority(fog))
        self.game.state.players[0].life = 7
        self.assertIs(self.priority(fog), fog)

    def test_protection_saves_a_creature_losing_a_fight(self):
        self.lands(3)
        save = self.put(0, "Instant", text="Target creature gains indestructible until end of turn.", zone="hand")
        mine = self.put(0, pt=(5, 5), cost="{6}")
        self.fight(mine, self.put(1, pt=(2, 2)))
        self.assertIsNone(self.priority(save))
        self.fight(mine, self.put(1, pt=(6, 6)))
        self.assertIs(self.priority(save), save)

    def test_an_instant_removes_an_attacker(self):
        self.lands(3)
        kill = self.put(0, "Instant", text="Destroy target creature.", zone="hand")
        self.game.state.active = 1
        self.fight(self.put(1, pt=(6, 6), cost="{6}"), step="declare-attackers")
        self.assertIs(self.priority(kill), kill)

    # --- Its other choices ---

    def test_what_it_targets(self):
        mine, small, big = self.put(0, pt=(8, 8), cost="{8}"), self.put(1, pt=(2, 2)), self.put(2, pt=(6, 6), cost="{6}")
        targets = [("", {"object": o.id}) for o in (mine, small, big)]
        kill = self.put(0, "Instant", text="Destroy target creature.", zone="stack")
        self.assertEqual(self.ask("target", *targets, prompt=f"Target 1 for {kill.printed['name']}")["object"], big.id)
        grow = self.put(0, "Instant", text="Target creature gets +2/+2 until end of turn.", zone="stack")
        self.assertEqual(self.ask("target", *targets, prompt=f"Target 1 for {grow.printed['name']}")["object"], mine.id)

    def test_it_would_rather_have_no_target_than_harm_its_own(self):
        mine = self.put(0, pt=(8, 8), cost="{8}")
        source = self.put(0, pt=(2, 2), text="When Tester enters, destroy up to one target creature.")
        picked = self.ask("target", ("", {"object": mine.id}), ("No target", {"done": True}), prompt=f"Target 1 for {source.key}-1")
        self.assertEqual(picked, {"done": True})

    def test_a_mode_is_chosen_for_what_it_does_now(self):
        self.put(1, "Artifact", cost="{6}")
        modes = [("", {"modes": [n], "text": text}) for n, text in enumerate(("Destroy target enchantment", "Destroy target artifact", "You gain 2 life"))]
        self.assertEqual(self.ask("modes", *modes)["modes"], [1])

    def test_what_it_gives_up_and_what_it_takes(self):
        small, big = self.put(0, pt=(1, 1), cost="{1}"), self.put(0, pt=(6, 6), cost="{6}")
        options = [("", {"object": o.id}) for o in (big, small)]
        self.assertEqual(self.ask("cost", *options, prompt="Choose what to sacrifice.")["object"], small.id)
        self.assertEqual(self.ask("choose", *options, prompt="Choose what to sacrifice.")["object"], small.id)
        self.assertEqual(self.ask("choose", *options, prompt="Choose what to put onto the battlefield.")["object"], big.id)
        self.assertEqual(self.ask("copy", ("", {"copy": small.id}), ("", {"copy": big.id}))["copy"], big.id)
        self.assertEqual(self.ask("copy", ("", {"copy": "none"}), ("", {"copy": big.id}))["copy"], big.id)

    def test_it_never_reads_another_hand_or_library(self):
        """A choice doesn't change with the hidden cards."""
        self.lands(6)
        mine = [self.put(0, pt=(4, 4), cost="{4}", zone="hand"), self.put(0, "Enchantment", text="At the beginning of your upkeep, draw a card.", zone="hand")]
        before = self.priority(*mine)
        for _ in range(4):
            self.put(1, "Instant", text="Counter target spell.", zone="hand"), self.put(1, pt=(9, 9), zone="library")
        self.assertIs(self.priority(*mine), before)

    def test_it_names_the_number_or_quality_it_sees_most(self):
        for _ in range(3):
            self.put(1, pt=(3, 3), cost="{3}")
        numbers = [("", {"value": n}) for n in range(1, 6)]
        self.assertEqual(self.ask("value", *numbers)["value"], 3)
        self.put(0, pt=(2, 2), cost="{4}", zone="hand"), self.put(0, pt=(2, 2), cost="{2}", zone="hand")
        self.assertEqual(self.ask("value", ("", {"value": "odd"}), ("", {"value": "even"}))["value"], "even")

    def test_late_in_the_game_it_discards_lands_before_spells(self):
        self.lands(8)
        big = self.put(0, pt=(8, 8), cost="{8}", zone="hand")
        small = self.put(0, pt=(1, 1), cost="{1}", zone="hand")
        land = self.game.state.add_card(0, "forest", CARDS["forest"], "hand")
        options = [("", {"object": o.id}) for o in (big, small, land)]
        self.assertEqual(self.ask("discard", *options)["object"], land.id)
        self.assertEqual(self.ask("discard", *options[:2])["object"], small.id)

    def test_early_on_it_discards_what_it_cannot_cast_for_a_long_time(self):
        self.lands(2)
        big, small = self.put(0, pt=(8, 8), cost="{8}", zone="hand"), self.put(0, pt=(1, 1), cost="{1}", zone="hand")
        self.assertEqual(self.ask("discard", ("", {"object": small.id}), ("", {"object": big.id}))["object"], big.id)

    def test_every_other_question_gets_an_answer(self):
        for kind in ("order", "order-triggers", "sector", "venture", "chapter", "replacement", "something-new"):
            self.assertEqual(self.ask(kind, ("a", {"object": 1}), ("b", {})), {"object": 1})


if __name__ == "__main__":
    unittest.main()
