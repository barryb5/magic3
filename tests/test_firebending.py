"""Firebending: red mana that an attack makes, and that lasts until end of combat (rule 702.189)."""
import unittest

from tests.test_engine import card, run
from tests.test_wordings import Wordings


class FirebendingTest(Wordings):
    def fight(self, *attackers, steps=("declare-attackers", "declare-blockers", "combat-damage", "end-combat"), choices=()):
        """Attacks player 1 with these. Returns the mana player 0 had as each step they could act in ended."""
        self.game.state.steps, pools, choices = list(steps), {}, list(choices)
        mine = [f"#{obj.id} attacks" for obj in attackers]
        part = self.game._play_steps()
        try:
            decision = next(part)
            while True:
                labels = [o.label for o in decision.options]
                if decision.kind == "priority" and decision.player == 0:
                    pools[self.game.state.step] = "".join(self.game.state.players[0].pool)
                wanted = mine.pop(0) if decision.kind == "attack" and mine else None
                if choices and any(choices[0] in label for label in labels):
                    wanted = choices.pop(0)
                pick = next((o for o in decision.options if wanted and wanted in o.label), None) or \
                    next((o for o in decision.options if o.label in ("Pass", "Done")), decision.options[0])
                decision = part.send(pick.id)
        except StopIteration:
            self.assertEqual((mine, choices), ([], []))
            return pools

    def test_702_189a_attacking_adds_mana_that_lasts_until_end_of_combat(self):
        tester = self.permanent("Firebending 2", keywords=["Firebending"])
        pools = self.fight(tester, steps=("declare-attackers", "declare-blockers", "combat-damage", "end-combat", "main-2"))
        self.assertEqual(pools, {"declare-attackers": "RR", "declare-blockers": "RR", "combat-damage": "RR", "end-combat": "RR", "main-2": ""})
        self.assertEqual(self.game.state.players[0].mana_lost, 2)

    def test_106_4_other_mana_is_still_lost(self):
        tester = self.permanent("Firebending 1")
        self.game.state.steps = []
        self.pool("GR")
        self.assertEqual(self.fight(tester)["declare-blockers"], "R")

    def test_106_4_mana_that_was_spent_does_not_last(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", "Firebending 1", pt=(2, 2)),
                      outlet=card("Outlet", "Enchantment", "{1}", "{R}: You gain 1 life."))
        tester = self.put("tester")
        self.put("outlet")
        pools = self.fight(tester, choices=["Activate Outlet"])
        self.assertEqual((pools["declare-blockers"], self.life()), ("", 41))

    def test_each_instance_triggers(self):
        tester = self.permanent("Firebending 2")
        for n in (2, 1):
            self.game.board.post("effect", timestamp=n, duration="turn", affects=[tester.id],
                                 operations={"6": {"add-keywords": [f"firebending-{n}"]}})
        self.assertEqual(self.fight(tester)["combat-damage"], "RRRRR")

    def test_x_is_worked_out_as_it_resolves(self):
        for text, mana in (("Firebending X, where X is this creature's power.", "RRR"),
                           ("Firebending X, where X is the number of creatures you control.", "RR")):
            tester = self.permanent(text, pt=(3, 3))
            self.put("bear")
            self.assertEqual(self.fight(tester)["end-combat"], mana)

    def test_in_a_list_of_keywords(self):
        tester = self.permanent("Flying, firebending 3, haste", keywords=["Flying", "Haste", "Firebending"])
        self.assertEqual(self.fight(tester)["end-combat"], "RRR")

    def test_given_to_others(self):
        self.permanent("Other creatures you control have firebending 1.")
        self.assertEqual(self.fight(self.put("bear"))["end-combat"], "R")

    def test_given_until_end_of_turn(self):
        self.custom("Each creature you control gains firebending 5 until end of turn.")
        bear = self.put("bear")
        self.cast("tester", "G")
        self.assertEqual(self.fight(bear)["end-combat"], "RRRRR")

    def test_a_token_with_it(self):
        self.custom("Create a 2/2 red Soldier creature token with firebending 1.")
        self.cast("tester", "G")
        token = next(o for o in self.game.state.permanents() if o.card.token)
        token.ready = True
        self.assertEqual(self.fight(token)["end-combat"], "R")

    def test_only_while_something_is_true(self):
        tester = self.permanent("This creature has firebending 2 as long as there's a creature card in your graveyard.")
        self.assertEqual(self.fight(tester)["end-combat"], "")
        tester.tapped = False
        self.put("bear", zone="graveyard")
        self.assertEqual(self.fight(tester)["end-combat"], "RR")

    def test_720_an_ended_turn_ends_combat(self):
        tester = self.permanent("Firebending 1")
        self.fight(tester, steps=("declare-attackers", "main-2"))
        self.assertEqual(self.game.state.players[0].pool, [])


if __name__ == "__main__":
    unittest.main()
