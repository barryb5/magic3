"""Speed: start your engines!, and what max speed gives (rules 702.178 and 702.179)."""
import unittest

from tests.test_engine import card, run
from tests.test_wordings import Wordings

START = "Start your engines! (If you have no speed, it starts at 1. It increases once on each of your turns when an opponent loses life. Max speed is 4.)"


class SpeedCase(Wordings):
    def racer(self, text="", types="Creature", speed=None, **details):
        """A game with a Tester that starts its controller's engines, or with this much speed already."""
        tester = self.permanent(START + ("\n" + text if text else ""), types,
                                keywords=["Start your engines!", *(["Max speed"] if "Max speed" in text else []), *details.pop("keywords", [])], **details)
        if speed is not None:
            self.game.state.players[0].speed = speed
        run(self.game.settle())
        return tester

    def speeds(self):
        return [p.speed for p in self.game.state.players]

    def lose(self, player=1, amount=1):
        self.do({"action": "lose-life", "player": player, "amount": amount})
        run(self.game.settle())
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())
            run(self.game.settle())


class SpeedTest(SpeedCase):
    def test_704_5aa_speed_starts_at_1(self):
        self.racer()
        self.assertEqual(self.speeds(), [1, 0])

    def test_704_5aa_it_only_starts_once(self):
        self.racer(speed=3)
        self.enter("tester")
        self.assertEqual(self.speeds(), [3, 0])

    def test_702_179d_an_opponent_losing_life_on_your_turn_raises_it_once(self):
        self.racer()
        self.lose()
        self.lose()
        self.assertEqual(self.speeds(), [2, 0])
        self.do({"action": "end-turn"})
        self.lose()
        self.assertEqual(self.speeds(), [3, 0])

    def test_702_179d_damage_counts(self):
        tester = self.racer()
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 2})
        self.resolve()
        self.assertEqual(self.speeds(), [2, 0])

    def test_702_179d_not_your_own_life_and_not_in_another_turn(self):
        self.racer()
        self.lose(0)
        self.game.state.active = 1
        self.game.nap()
        self.lose(1)
        self.assertEqual(self.speeds(), [1, 0])

    def test_702_179d_two_opponents_at_once_trigger_it_once(self):
        self.new_game(players=3, tester=card("Tester", "Creature", "{G}", START, pt=(1, 1), keywords=["Start your engines!"]))
        self.enter("tester")
        self.do({"action": "lose-life", "player": 1, "amount": 1}, {"action": "lose-life", "player": 2, "amount": 1})
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)

    def test_702_179d_it_stops_at_4_and_needs_no_permanent(self):
        tester = self.racer(speed=3)
        self.do({"action": "move", "object": tester.id, "to": "graveyard"})
        self.lose()
        self.do({"action": "end-turn"})
        self.lose()
        self.assertEqual(self.speeds(), [4, 0])

    def test_702_179b_without_speed_nothing_triggers(self):
        self.permanent("Haste", keywords=["Haste"])
        self.lose()
        self.assertEqual(self.speeds(), [0, 0])

    def test_702_179f_speed_as_a_number(self):
        self.racer("Other creatures you control get +X/+0, where X is your speed.", speed=2)
        self.assertEqual(self.size(self.put("bear")), (4, 2))
        self.racer("At the beginning of your end step, you gain life equal to your speed.", speed=3)
        self.do_step("end")
        self.assertEqual(self.life(), 43)

    def do_step(self, step):
        self.game.state.step = step
        self.game.happened("begin-step", step=step, player=0, nth=1)
        self.game._react()
        self.resolve()


class MaxSpeedTest(SpeedCase):
    def test_702_178a_a_static_ability(self):
        tester = self.racer("Max speed — This creature gets +1/+1 and has menace.")
        self.assertEqual((self.size(tester), "menace" in self.seen(tester)["keywords"]), ((2, 2), False))
        self.game.state.players[0].speed = 4
        self.game.nap()
        self.assertEqual((self.size(tester), "menace" in self.seen(tester)["keywords"]), ((3, 3), True))

    def test_702_178a_a_triggered_ability(self):
        for speed, hand in ((3, 0), (4, 1)):
            self.racer("Max speed — Whenever a creature you control dies, draw a card.", "Artifact", speed=speed)
            self.do({"action": "destroy", "object": self.put("bear").id})
            run(self.game.settle())
            self.assertEqual(len(self.game.state.zone("stack")), hand)

    def test_702_178a_a_trigger_that_has_triggered_does_not_need_speed_any_more(self):
        self.racer("Max speed — Whenever a creature you control dies, draw a card.", "Artifact", speed=4)
        self.do({"action": "destroy", "object": self.put("bear").id})
        run(self.game.settle())
        self.game.state.players[0].speed = 1
        run(self.game.resolve_top())
        self.assertEqual(self.hand(), 1)

    def test_702_178a_an_activated_ability(self):
        self.racer("Max speed — {T}: Draw a card.", "Artifact")
        self.assertEqual(self.offered(), [])
        self.game.state.players[0].speed = 4
        self.assertEqual(len(self.offered()), 1)

    def test_702_178a_a_mana_ability(self):
        for speed, found in ((1, []), (4, [["R", "R"]])):
            tester = self.racer("Max speed — {T}: Add {R}{R}.", "Artifact", speed=speed)
            self.game.available_actions(0)
            self.assertEqual([mana for a in self.game.sources.get(tester.id, []) for mana in a["adds"]], found)

    def test_702_178b_an_ability_that_works_in_the_graveyard(self):
        for speed, offers in ((1, 0), (4, 1)):
            tester = self.racer("Max speed — {3}, Exile this card from your graveyard: Draw a card.", speed=speed)
            self.do({"action": "move", "object": tester.id, "to": "graveyard"})
            self.pool("GGG")
            self.assertEqual(len(self.offered()), offers)

    def test_702_178a_a_cheaper_cost(self):
        self.racer("Max speed — Spells you cast cost {1} less to cast.", "Artifact", speed=4)
        self.put("bear", zone="hand")
        self.pool("G")
        self.assertTrue(any("Cast Bear" in self.game.label(a) for a in self.game.available_actions(0)))
        self.game.state.players[0].speed = 3
        self.assertFalse(any("Cast Bear" in self.game.label(a) for a in self.game.available_actions(0)))

    def test_an_ability_that_cannot_be_made_to_wait_for_max_speed_is_refused(self):
        for text in ("Max speed — You may cast this card from your graveyard.", "Max speed — Ward {2}", "Max speed — You may look at the top card of your library any time."):
            self.refuses(text, keywords=["Max speed"])

    def test_unless_you_have_max_speed(self):
        tester = self.racer("Tester can't attack or block unless you have max speed.")
        self.assertIn("cant-attack", self.seen(tester)["keywords"])
        self.game.state.players[0].speed = 4
        self.game.nap()
        self.assertNotIn("cant-attack", self.seen(tester)["keywords"])


if __name__ == "__main__":
    unittest.main()
