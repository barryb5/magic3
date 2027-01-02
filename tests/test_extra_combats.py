"""Attacking several times in a turn: what has attacked, combats that an effect adds, exert, and triggers about attacks and blocks."""
from unittest.mock import patch

from magic3.engine import game
from tests.test_combat import attack, block, fight
from tests.test_costs_and_mana import CostCase
from tests.test_engine import card, run
from tests.test_parser import parse


class CombatCase(CostCase):
    def turn(self, *choices, steps=("main-1", "begin-combat", "declare-attackers", "declare-blockers", "combat-damage", "end-combat", "main-2")):
        """Plays these steps, and any that are added. Each choice answers the next decision that offers it."""
        choices, asked, self.game.state.steps = list(choices), [], list(steps)
        part = self.game._play_steps()
        try:
            decision = next(part)
            while True:
                asked.append(decision)
                pick = next((o for o in decision.options if choices and choices[0] in o.label), None)
                if pick:
                    choices.pop(0)
                else:
                    pick = next((o for o in decision.options if o.label in ("Pass", "Done", "Don't")), decision.options[0])
                decision = part.send(pick.id)
        except StopIteration:
            self.assertEqual(choices, [])
            return asked

    def began(self, step="begin-combat"):
        return sum(e["action"] == "begin-step" and e["step"] == step for e in self.game.log)

    def untaps(self):
        return [e["step"] for e in self.game.log if e["action"] == "untap"]


class TooManyCombatsTest(CombatCase):
    """More than ten combats in a turn make the game a draw. This is a house rule and not a rule of Magic."""
    def setUp(self):
        super().setUp()
        self.new("Creatures you control have haste.", "Enchantment")  # so nothing is going on besides

    def combats(self, count):
        self.turn(steps=["begin-combat", "end-combat"] * count)

    def reasons(self):
        return [e["reason"] for e in self.game.log if e["action"] == "draw-game"]

    def test_ten_combats_in_a_turn_are_not_a_draw(self):
        self.combats(10)
        self.assertEqual((self.began(), self.game.over, self.reasons()), (10, False, []))

    def test_an_eleventh_is_a_draw_before_it_begins(self):
        self.combats(12)
        self.assertEqual((self.began(), self.game.over, self.game.winner), (10, True, None))
        self.assertEqual(self.reasons(), ["more than 10 combats in one turn"])

    def test_a_combat_that_is_skipped_does_not_count(self):
        for part in ("combat", "begin-combat"):
            self.setUp()
            self.game.state.skips[self.game.state.active, part] = 1
            self.combats(11)
            self.assertEqual((self.began(), self.game.over), (10, False), part)

    def test_the_count_starts_again_each_turn(self):
        for player in range(2):
            for _ in range(5):
                self.put("forest", player, "library")
        with patch.object(game, "STEPS", ["untap", *["begin-combat", "end-combat"] * 10, "cleanup"]):
            for _ in range(2):
                run(self.game._take_turn())
        self.assertEqual((self.began(), self.game.over, self.reasons()), (20, False, []))


class HasAttackedTest(CombatCase):
    def test_all_creatures_that_attacked_this_turn(self):
        self.new("Untap all creatures that attacked this turn. After this main phase, there is an additional combat phase followed by an "
                 "additional main phase.")
        big, idle = self.put("big"), self.put("small")
        idle.tapped = True
        self.put("tester", zone="hand")
        self.pool("")
        self.turn(attack(big), steps=["begin-combat", "declare-attackers", "declare-blockers", "combat-damage", "end-combat"])
        self.assertTrue(big.tapped)
        self.game.state.step = "main-2"
        self.pool("G")
        self.game.state.steps = ["end"]
        run(self.game.priority(), "Cast Tester", "Pass", "Pass")
        self.assertEqual((big.tapped, idle.tapped), (False, True))
        self.assertEqual(self.game.state.steps, ["begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage", "combat-damage",
                                                 "end-combat", "main-2", "end"])

    def test_508_4_one_that_entered_attacking_never_attacked(self):
        self.new("Whenever Tester attacks, create a 1/1 red Goblin creature token that's tapped and attacking.\n"
                 "{G}: Untap all creatures that attacked this turn.", "Creature", pt=(2, 2))
        tester = self.put("tester")
        fight(self.game, attack(tester))
        self.game.state.step = "main-2"
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass")
        self.assertEqual([o.tapped for o in self.game.state.permanents()], [False, True])

    def test_nothing_lasting_may_depend_on_it(self):
        self.assertIsNone(parse("Creatures that attacked this turn have flying.", "Enchantment").clips)

    RAZER = ("Whenever Tester deals combat damage to a player, untap each creature you control. After this phase, there is an additional combat "
             "phase.\nTester can't attack a player it has already attacked this turn.")

    def test_it_cannot_attack_the_same_player_twice(self):
        self.new(self.RAZER, "Creature", pt=(4, 4))
        tester, small = self.put("tester"), self.put("small")
        asked = self.turn(attack(tester), attack(small))
        offers = [[o.label for o in d.options] for d in asked if d.kind == "attack"]
        self.assertEqual(offers[-1] if len(offers[-1]) > 1 else offers[-2], [attack_label(self.game, small), "Done"])
        self.assertEqual((self.began(), self.life(1)), (2, 35))

    def test_it_can_attack_each_player_once(self):
        self.new(self.RAZER, "Creature", pt=(4, 4))
        self.new_game(3, tester=self.cards["tester"])
        tester = self.put("tester")
        self.turn(attack(tester, 1), attack(tester, 2))
        self.assertEqual((self.began(), self.life(1), self.life(2)), (3, 36, 36))

    def test_attacking_a_planeswalker_is_not_attacking_its_controller(self):
        self.new(self.RAZER, "Creature", pt=(4, 4))
        walker = card("Walker", "Planeswalker", "{2}")
        walker["faces"][0]["loyalty"] = {"raw": "9", "value": 9}
        self.new_game(tester=self.cards["tester"], walker=walker)
        tester, jace = self.put("tester"), self.put("walker", 1)
        jace.counters["loyalty"] = 9
        self.turn(f"#{tester.id} attacks Walker", steps=["begin-combat", "declare-attackers", "declare-blockers", "combat-damage", "end-combat"])
        tester.tapped = False
        self.turn(attack(tester), steps=["begin-combat", "declare-attackers"])

    def test_a_new_turn_forgets_it(self):
        self.new(self.RAZER, "Creature", pt=(4, 4))
        tester = self.put("tester")
        fight(self.game, attack(tester))
        self.do({"action": "end-turn"})
        tester.tapped = False
        fight(self.game, attack(tester))
        self.assertEqual(self.life(1), 32)


def attack_label(game, obj, player=1):
    return f"{game.name(obj.id)} {attack(obj, player)}"


class MoraugTest(CombatCase):
    TEXT = ("Each creature you control gets +1/+0 for each time it has attacked this turn.\n"
            "Landfall — Whenever a land you control enters, if it's your main phase, there's an additional combat phase after this phase. At the "
            "beginning of that combat, untap all creatures you control.")

    def start(self):
        self.new(self.TEXT, "Creature", pt=(6, 6), keywords=["Landfall"])
        return self.put("tester"), self.put("small")

    def land(self):
        obj = self.put("forest", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        run(self.game.settle())
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())

    def test_bigger_for_each_time_it_attacked(self):
        tester, small = self.start()
        foe = self.put("small", 1)
        for power in (2, 3):
            small.tapped = False
            fight(self.game, attack(small))
            self.assertEqual((self.size(small), self.size(tester), self.size(foe)), ((power, 1), (6, 6), (1, 1)))
        self.assertEqual(self.life(1), 40 - 2 - 3)
        self.do({"action": "end-turn"})
        self.assertEqual(self.size(small), (1, 1))

    def test_it_counts_attacks_from_before_it_came(self):
        self.new(self.TEXT, "Creature", pt=(6, 6), keywords=["Landfall"])
        small = self.put("small")
        fight(self.game, attack(small))
        self.put("tester")
        self.assertEqual(self.size(small), (2, 1))

    def test_603_7_each_added_combat_untaps_as_it_begins(self):
        for lands in (1, 2):
            tester, small = self.start()
            self.game.state.step, self.game.state.steps = "main-1", ["begin-combat", "declare-attackers", "end-combat", "main-2"]
            for _ in range(lands):
                self.land()
            self.assertEqual(self.game.state.steps.count("begin-combat"), lands + 1)
            self.game.log.clear()
            small.tapped = True
            attacks = [attack(small)] * (lands + 1)
            self.turn(*attacks[1:], steps=self.game.state.steps)
            self.assertEqual((self.began(), self.untaps()), (lands + 1, ["begin-combat"] * lands))

    def test_the_combat_that_was_there_already_untaps_nothing(self):
        tester, small = self.start()
        self.game.state.step, self.game.state.steps = "main-1", ["begin-combat", "end-combat"]
        self.land()
        steps = self.game.state.steps
        self.turn(steps=steps[:6])  # the added one
        small.tapped = True
        self.turn(steps=["begin-combat", "end-combat"])
        self.assertTrue(small.tapped)

    def test_603_4_only_in_your_main_phase(self):
        for step, active in (("end", 0), ("main-1", 1), ("begin-combat", 0)):
            self.start()
            self.game.state.step, self.game.state.active, self.game.state.steps = step, active, ["cleanup"]
            self.land()
            self.assertEqual((self.game.state.steps, [e for e in self.game.log if e["action"] == "trigger"]), (["cleanup"], []))


class BlockedTest(CombatCase):
    TEXT = ("Whenever Tester becomes blocked, untap each creature you control. After this phase, there is an additional combat phase.\n"
            "{G}: Tester must be blocked each combat this turn if able.")

    def test_509_3c_becoming_blocked_triggers_once_whatever_the_number_of_blockers(self):
        self.new(self.TEXT, "Creature", pt=(8, 8))
        tester, one, two = self.put("tester"), self.put("small", 1), self.put("small", 1)
        self.turn(attack(tester), block(one, tester), block(two, tester))
        self.assertEqual((sum(e["action"] == "trigger" for e in self.game.log), self.began(), tester.tapped), (1, 2, False))

    def test_not_if_it_is_not_blocked(self):
        self.new(self.TEXT, "Creature", pt=(8, 8))
        tester, other, foe = self.put("tester"), self.put("small"), self.put("small", 1)
        self.turn(attack(tester), attack(other), block(foe, other))
        self.assertEqual(self.began(), 1)

    def test_509_1c_it_must_be_blocked_in_each_combat(self):
        self.new(self.TEXT, "Creature", pt=(8, 8))
        tester, foe = self.put("tester"), self.put("small", 1)
        self.put("small", 1)
        self.game.state.step = "main-1"
        self.pool("G")
        run(self.game.priority(), "Activate Tester", "Pass", "Pass")
        for _ in range(2):
            tester.tapped = False
            asked = self.turn(attack(tester), steps=["begin-combat", "declare-attackers", "declare-blockers"])
            self.assertNotIn("Done", [o.label for o in next(d for d in asked if d.kind == "block").options])
        self.do({"action": "end-turn"})
        self.assertNotIn("must-be-blocked", self.seen(tester)["keywords"])


class OneOrMoreAttackTest(CombatCase):
    RADHA = ("Whenever one or more creatures you control attack, add that much mana in any combination of {R} and/or {G}. Until end of turn, "
             "you don't lose this mana as steps and phases end.")

    def radha(self, *attackers, mana="Add RG"):
        self.new(self.RADHA, "Creature", pt=(3, 4))
        self.put("tester")
        return self.turn(*[attack(self.put(key)) for key in attackers], mana)

    def test_that_much_mana_of_two_colors(self):
        asked = self.radha("small", "big")
        self.assertEqual([[o.label for o in d.options] for d in asked if d.kind == "mana"], [["Add RR", "Add RG", "Add GG"]])
        self.assertEqual(sum(e["action"] == "trigger" for e in self.game.log), 1)

    def test_106_4_it_lasts_into_the_next_main_phase_and_not_the_next_turn(self):
        self.radha("small", "big")
        me = self.game.state.players[0]
        self.assertEqual((self.game.state.step, sorted(me.pool)), ("main-2", ["G", "R"]))
        self.turn(steps=["end", "cleanup"])
        self.assertEqual((me.pool, me.mana_lost), ([], 2))

    def test_other_mana_is_still_lost_and_what_was_spent_is_gone(self):
        self.radha("small", "big")
        me = self.game.state.players[0]
        me.pool.append("G")
        self.put("small", zone="hand")
        self.turn("Cast Small", steps=["main-2"])
        self.assertEqual(sorted(me.pool), ["G", "R"])  # the mana that wouldn't have lasted went first
        self.turn(steps=["end"])
        self.assertEqual(sorted(me.pool), ["G", "R"])

    def test_firebending_mana_still_ends_with_combat(self):
        self.new(self.RADHA + "\nFirebending 1", "Creature", pt=(3, 4), keywords=["Firebending"])
        self.turn(attack(self.put("tester")), "Add G")
        self.assertEqual(self.game.state.players[0].pool, ["G"])

    WORK = "Whenever you attack a player with one or more creatures with power 4 or greater, draw a card."

    def test_once_for_each_player_attacked_by_a_big_creature(self):
        self.new(self.WORK, "Enchantment")
        for targets, drawn in (((("big", 1), ("big", 1), ("small", 2)), 1), ((("big", 1), ("big", 2)), 2), ((("small", 1),), 0)):
            self.new_game(3, **{k: self.cards[k] for k in ("tester", "big", "small")})
            self.put("tester")
            self.turn(*[attack(self.put(key), player) for key, player in targets])
            self.assertEqual(len(self.game.state.zone("hand", 0)), drawn)

    def test_702_177_exhaust_with_a_limit(self):
        self.new("Exhaust — {4}: Earthbend 4. Activate only during your turn.", "Enchantment", keywords=["Exhaust", "Earthbend"])
        self.put("tester")
        self.put("forest")
        offered = lambda: [o.label for o in next(self.game.priority()).options if o.label.startswith("Activate")]
        self.pool("GGGGGGGG")
        self.assertEqual(len(offered()), 1)
        self.game.state.active = 1
        steps = self.game.priority()
        decision = next(steps)
        if decision.player != 0:
            decision = steps.send(next(o.id for o in decision.options if o.label == "Pass"))
        self.assertEqual((decision.player, [o.label for o in decision.options if o.label.startswith("Activate")]), (0, []))
        self.game.state.active = 0
        run(self.game.priority(), "Activate Tester", "Forest", "Pass", "Pass")
        self.assertEqual(offered(), [])


class DefendingPlayerTest(CombatCase):
    TEXT = "Whenever Tester attacks, destroy target artifact or enchantment defending player controls."

    def test_508_5_only_what_the_player_it_attacks_controls(self):
        self.new(self.TEXT, "Creature", pt=(7, 6))
        self.new_game(3, **{k: self.cards[k] for k in ("tester", "idol", "charm")})
        tester, mine, theirs, other = self.put("tester"), self.put("idol"), self.put("idol", 1), self.put("idol", 2)
        self.put("idol", 1)
        asked = self.turn(attack(tester), f"#{theirs.id}")
        labels = [o.label for d in asked if d.kind == "target" for o in d.options]
        self.assertFalse([one for one in labels if f"#{mine.id}" in one or f"#{other.id}" in one])
        self.assertEqual((self.left(mine, theirs, other)), [mine, other])

    def test_508_5a_the_latest_one_it_attacked(self):
        self.new(self.TEXT, "Creature", pt=(7, 6))
        self.new_game(3, **{k: self.cards[k] for k in ("tester", "idol")})
        tester, one, two = self.put("tester"), self.put("idol", 1), self.put("idol", 2)
        self.turn(attack(tester, 1))
        self.assertEqual(self.left(one, two), [two])
        tester.tapped = False
        self.turn(attack(tester, 2))
        self.assertEqual(self.left(one, two), [])

    def test_it_must_be_about_an_attack(self):
        self.assertIsNone(parse("When Tester enters, destroy target artifact defending player controls.").clips)
        self.assertIsNone(parse("{T}: Destroy target artifact defending player controls.").clips)


class ExertTest(CombatCase):
    TEXT = ("If Tester hasn't been exerted this turn, you may exert it as it attacks. When you do, untap all other creatures you control and after "
            "this phase, there is an additional combat phase.")

    def start(self, text=TEXT):
        self.new(text, "Creature", pt=(4, 1), keywords=["Exert"])
        return self.put("tester"), self.put("small")

    def test_701_39_another_combat_for_the_others(self):
        tester, small = self.start()
        self.turn(attack(tester), attack(small), "Exert", attack(small))
        self.assertEqual((self.began(), self.life(1)), (2, 40 - 4 - 1 - 1))

    def test_it_is_optional(self):
        tester, small = self.start()
        self.turn(attack(tester), attack(small), "Don't")
        self.assertEqual((self.began(), self.life(1)), (1, 35))

    def test_701_39a_it_does_not_untap_in_your_next_untap_step(self):
        tester, small = self.start()
        self.turn(attack(tester), attack(small), "Exert")
        for tapped in (True, False):
            tester.tapped = small.tapped = True
            self.turn(steps=["untap", "upkeep"])
            self.assertEqual((tester.tapped, small.tapped), (tapped, False))

    def test_only_once_in_a_turn(self):
        tester, small = self.start()
        self.turn(attack(tester), "Exert")
        tester.tapped = False
        asked = self.turn(attack(tester))
        self.assertFalse([d for d in asked if any("Exert" in o.label for o in d.options)])

    def test_without_that_limit_each_time_it_attacks(self):
        tester, _ = self.start("You may exert Tester as it attacks. When you do, you gain 3 life.")
        for life in (43, 46):
            tester.tapped = False
            self.turn(attack(tester), "Exert")
            self.assertEqual(self.life(), life)

    def test_without_its_abilities_it_cannot_be_exerted(self):
        tester, _ = self.start()
        self.game.board.post("effect", timestamp=1, duration="turn", affects=[tester.id], operations={"6": {"lose-all": True}})
        asked = self.turn(attack(tester))
        self.assertFalse([d for d in asked if any("Exert" in o.label for o in d.options)])
