"""Triggered abilities that trigger an additional time (rule 603.2d)."""
import unittest

from tests.test_combat import attack, fight
from tests.test_engine import card, run
from tests.test_wordings import Wordings

AGAIN = "that ability triggers an additional time."
ANY = f"If a triggered ability of a permanent you control triggers, {AGAIN}"
ENTERS = f"If an artifact or creature entering causes a triggered ability of a permanent you control to trigger, {AGAIN}"


class ExtraTriggerTest(Wordings):
    def twice(self, text, seer="Whenever another creature enters, you gain 1 life.", types="Enchantment", **details):
        """A game with a Tester that has this text, and a Seer whose ability it may repeat."""
        self.new_game(tester=card("Tester", types, "{1}", text, **details),
                      seer=card("Seer", "Creature", "{1}", seer, pt=(1, 1), subtypes=["Wizard"]))
        return self.put("tester"), self.put("seer")

    def settle(self):
        run(self.game.settle())
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())

    def gained(self, player=0):
        return self.life(player) - 40

    def test_603_2d_it_triggers_an_additional_time(self):
        self.twice(ANY)
        self.enter("bear")
        self.assertEqual(self.gained(), 2)

    def test_603_2d_each_effect_adds_one_and_none_applies_to_itself(self):
        self.twice(ANY)
        self.put("tester")
        self.enter("bear")
        self.assertEqual(self.gained(), 3)

    def test_not_one_that_triggers_only_once_each_turn(self):
        self.twice(ANY, "Whenever another creature enters, you gain 1 life. This ability triggers only once each turn.")
        self.enter("bear")
        self.assertEqual(self.gained(), 1)

    def test_603_3b_the_same_ability_twice_needs_no_order(self):
        self.twice(ANY)
        obj = self.put("bear", zone="hand")
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
        self.assertEqual([d.kind for d in run(self.game.settle())[0]], [])
        self.assertEqual(len(self.game.state.zone("stack")), 2)

    def test_only_what_you_control(self):
        self.twice(ANY)
        self.put("seer", 1)
        self.enter("bear")
        self.assertEqual((self.gained(), self.gained(1)), (2, 1))

    def test_only_a_trigger_with_that_cause(self):
        self.twice(ENTERS, "Whenever another creature enters or dies, you gain 1 life.")
        bear = self.enter("bear")
        self.assertEqual(self.gained(), 2)
        self.do({"action": "destroy", "object": bear.id})
        self.settle()
        self.assertEqual(self.gained(), 3)

    def test_a_land_entering_is_no_creature(self):
        self.twice(ENTERS, "Whenever a land enters, you gain 1 life.")
        self.enter("forest")
        self.assertEqual(self.gained(), 1)
        self.twice(f"If a land entering causes a triggered ability of a permanent you control to trigger, {AGAIN}",
                   "Whenever a land enters, you gain 1 life.")
        self.enter("forest")
        self.assertEqual(self.gained(), 2)

    def test_its_own_enters_ability(self):
        self.twice(ENTERS, "When this creature enters, you gain 1 life.")
        self.enter("seer")
        self.assertEqual(self.gained(), 2)

    def test_603_10a_a_creature_dying(self):
        dying = f"If a creature dying causes a triggered ability of a permanent you control to trigger, {AGAIN}"
        self.twice(dying, "When this creature dies, you gain 1 life.")
        self.do({"action": "destroy", "object": self.game.state.zone("battlefield")[1]})
        self.settle()
        self.assertEqual(self.gained(), 2)

    def test_a_creature_attacking(self):
        for text, mine in ((f"If a creature attacking causes a triggered ability of a permanent you control to trigger, {AGAIN}", 2),
                           (f"If a creature you control attacking causes a triggered ability of a permanent you control to trigger, {AGAIN}", 2),
                           (f"If a creature dying causes a triggered ability of a permanent you control to trigger, {AGAIN}", 1)):
            _, seer = self.twice(text, "Whenever this creature attacks, you gain 1 life.")
            fight(self.game, attack(seer))
            self.assertEqual(self.gained(), mine, text)

    def test_702_189_firebending_too(self):
        _, seer = self.twice(f"If a creature attacking causes a triggered ability of a permanent you control to trigger, {AGAIN}",
                             "Firebending 2")
        fight(self.game, attack(seer))
        self.assertEqual(self.game.state.players[0].mana_lost, 4)

    def test_combat_damage_and_drawing_and_life(self):
        for cause, trigger in (("a creature you control dealing combat damage to a player", "Whenever this creature deals combat damage to a player"),
                               ("a player drawing a card", "Whenever you draw a card"),
                               ("you gaining life", "Whenever you gain life")):
            _, seer = self.twice(f"If {cause} causes a triggered ability of a permanent you control to trigger, {AGAIN}",
                                 f"{trigger}, put a +1/+1 counter on this creature.")
            if "combat" in cause:
                fight(self.game, attack(seer))
            else:
                self.do({"action": "draw", "player": 0, "count": 1} if "draw" in cause else {"action": "gain-life", "player": 0, "amount": 3})
                self.settle()
            self.assertEqual(seer.counters["+1/+1"], 2, cause)

    def test_casting_or_copying_a_spell(self):
        self.twice(f"If you casting or copying an instant or sorcery spell causes a triggered ability of a permanent you control to trigger, {AGAIN}",
                   "Whenever you cast a spell, you gain 1 life.")
        self.cast("nights-whisper", "BB", passes=6)
        self.assertEqual(self.gained(), 0)  # 2 gained and 2 lost
        self.pool("GG")
        self.put("bear", zone="hand")
        run(self.game.priority(), "Cast Bear", *["Pass"] * 6)
        self.assertEqual(self.gained(), 1)

    def test_only_the_abilities_of_some_permanents(self):
        for whose, times in (("another Wizard you control", 2), ("a Shaman or another Wizard you control", 2), ("a legendary creature you control", 1),
                             ("a creature you control with power 2 or less", 2), ("a creature you control with power 2 or greater", 1),
                             ("a permanent you control but don't own", 1), ("this enchantment", 1)):
            self.twice(f"If a triggered ability of {whose} triggers, {AGAIN}")
            self.enter("bear")
            self.assertEqual(self.gained(), times, whose)

    def test_another_of_the_chosen_type(self):
        tester, _ = self.twice("As this artifact enters, choose a creature type.\nIf a triggered ability of another creature you control of the "
                               "chosen type triggers, it triggers an additional time.", types="Artifact")
        for kind, times in (("Wizard", 2), ("Bear", 1)):
            before, tester.kind = self.gained(), kind
            self.enter("bear")
            self.assertEqual(self.gained() - before, times)

    def test_the_equipped_creature(self):
        staff, seer = self.twice(f"If a triggered ability of equipped creature triggers, {AGAIN}\nEquip {{1}}", types="Artifact",
                                 subtypes=["Equipment"])
        self.enter("bear")
        self.assertEqual(self.gained(), 1)
        staff.host = {"object": seer.id}
        self.enter("bear")
        self.assertEqual(self.gained(), 3)

    def test_only_while_something_is_true(self):
        for text in (f"If a triggered ability of another creature you control triggers while you control two or more artifacts, {AGAIN}",
                     f"As long as you control two or more artifacts, if a triggered ability of a creature you control triggers, {AGAIN}"):
            self.twice(text)
            self.enter("bear")
            self.assertEqual(self.gained(), 1)
            self.put("sol-ring"), self.put("sol-ring")
            self.enter("bear")
            self.assertEqual(self.gained(), 3)

    def test_603_2d_not_a_delayed_or_reflexive_trigger(self):
        self.twice(ANY, "Whenever this creature attacks, draw a card. At the beginning of the next end step, you gain 1 life.")
        seer = next(o for o in self.game.state.permanents() if o.card.key == "seer")
        fight(self.game, attack(seer))
        self.assertEqual(self.hand(), 2)
        self.game.happened("begin-step", step="end", player=0)
        self.game._react()
        self.settle()
        self.assertEqual(self.gained(), 2)  # the ability that made it triggered twice, but each of the two only once

    def test_each_chooses_its_own_targets(self):
        self.twice(ANY, "Whenever another creature enters, target player loses 1 life.")
        self.enter("bear", "Player 0", "Player 1")
        self.assertEqual((self.life(), self.life(1)), (39, 39))

    def test_given_in_quotation_marks(self):
        self.twice(f'Creatures you control have "If a creature dying causes a triggered ability of this creature to trigger, {AGAIN}"',
                   "Whenever another creature dies, you gain 1 life.")
        bear = self.put("bear")
        self.do({"action": "destroy", "object": bear.id})
        self.settle()
        self.assertEqual(self.gained(), 2)

    def test_what_it_cannot_read_is_refused(self):
        for text in (f"If a triggered ability of a colorless spell you control triggers, {AGAIN}",
                     f"If turning over a card causes a triggered ability of a permanent you control to trigger, {AGAIN}"):
            self.refuses(text)


if __name__ == "__main__":
    unittest.main()
