"""Loops that nobody can stop, which make the game a draw (rules 104.4b and 733)."""
from tests.test_engine import card, run
from tests.test_parser import ParserGame

SWING = "Whenever this creature becomes tapped, untap it.{}\nWhenever this creature becomes untapped, tap it.{}"


class LoopTest(ParserGame):
    LIMIT = 700  # decisions, by when a loop should have been noticed

    def swinging(self, first="", second="", **details):
        """A Tester that taps and untaps itself for ever, doing these things on the way."""
        self.custom(SWING.format(first, second), "Creature", pt=(1, 1), **details)
        self.tester = self.put("tester")

    def play(self, answer=lambda decision: None, steps=None):
        """Plays on, passing priority and taking the first option otherwise, unless `answer` gives part of a label."""
        if steps is None:
            self.do({"action": "tap", "object": self.tester.id})
        steps, self.asked = steps or self.game.priority(), []
        try:
            decision = next(steps)
            while len(self.asked) < self.LIMIT:
                self.asked.append(decision)
                wanted = answer(decision) or ""
                decision = steps.send(next(o.id for o in decision.options if wanted in o.label))
        except StopIteration:
            pass
        return self.game.over

    def drawn(self):
        return self.game.state.drawn and self.game.over and self.game.winner is None

    def test_104_4b_a_loop_of_mandatory_actions_is_a_draw(self):
        self.swinging()
        self.play()
        self.assertTrue(self.drawn())
        self.assertEqual([e["action"] for e in self.game.log if e["action"] == "draw-game"], ["draw-game"])

    def test_104_4b_permanents_that_exile_each_other(self):
        self.custom("When this enchantment enters, exile another target nonland permanent until this enchantment leaves the battlefield.",
                    "Enchantment")
        for _ in range(3):
            obj = self.put("tester", zone="hand")
            run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
            self.play(steps=self.game.priority())
        self.assertTrue(self.drawn())

    def test_104_4b_a_loop_with_an_optional_action_is_not(self):
        self.swinging(" You may gain 1 life.")
        self.game.state.players[0].life = 1000
        self.assertFalse(self.play(lambda decision: "Yes" if decision.kind == "offer" else None))

    def test_733_6_an_action_nobody_takes_does_not_count(self):
        self.swinging(" You may gain 1 life.")
        self.play(lambda decision: "Don't" if decision.kind == "offer" else None)
        self.assertTrue(self.drawn())

    def test_a_choice_that_could_be_made_differently_is_not_a_draw(self):
        self.swinging(" Tap target land.")
        self.lands(2)
        self.assertFalse(self.play())

    def test_a_loop_that_kills_someone_ends_by_itself(self):
        self.swinging(" Each opponent loses 1 life.")
        self.play()
        self.assertEqual((self.game.over, self.game.winner, self.game.state.drawn), (True, 0, False))

    def test_a_loop_that_only_gains_life_is_a_draw_in_the_end(self):
        self.swinging(" You gain 1 life.")
        self.play()
        self.assertTrue(self.drawn())

    def test_a_loop_that_runs_out_of_something_first(self):
        self.swinging(" You mill a card.")
        for _ in range(40):
            self.put("forest", zone="library")
        self.play()
        self.assertEqual((self.drawn(), len(self.game.state.zone("library", 0))), (True, 0))

    def test_a_loop_that_makes_something_grow_goes_on(self):
        self.swinging(" Put a +1/+1 counter on it.")
        self.LIMIT = 300
        self.assertFalse(self.play())

    def test_acting_starts_the_count_again(self):
        self.new_game(tester=card("Tester", "Creature", "{G}", SWING.format("", ""), pt=(1, 1)),
                      cat=card("Flash Cat", "Creature", "{G}", pt=(1, 1), keywords=["Flash"]))
        self.tester = self.put("tester")
        self.lands(6)
        for _ in range(6):
            self.put("cat", zone="hand")

        waited = iter(range(50, 1000, 50))
        self.next = next(waited)

        def answer(decision):
            cast = next((o.label for o in decision.options if "Flash Cat" in o.label), None)
            if cast and len(self.asked) >= self.next:
                self.next = next(waited)
                return cast
        self.play(answer)
        self.assertEqual((self.drawn(), self.hand()), (True, 0))
        self.assertGreater(len(self.asked), 300)

    def test_a_loop_of_extra_steps(self):
        self.custom("At the beginning of your upkeep, you get an additional upkeep step after this step.", "Enchantment")
        self.put("tester")
        for player in range(2):
            for _ in range(5):
                self.put("forest", player, "library")
        self.play(steps=self.game._take_turn())
        self.assertTrue(self.drawn())

    def test_many_triggers_are_not_a_loop(self):
        self.custom("When this creature enters, you gain 1 life.", "Creature", pt=(1, 1))
        self.do(*[{"action": "move", "object": self.put("tester", zone="hand").id, "to": "battlefield"} for _ in range(60)])
        self.play(steps=self.game.priority())
        self.assertEqual((self.game.over, self.life()), (False, 100))


if __name__ == "__main__":
    import unittest
    unittest.main()
