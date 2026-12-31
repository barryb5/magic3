"""State-based actions that no other file covers (rule 704.5). Those for creatures, Auras, Sagas and so on are with their subject."""
import unittest

from tests.test_damage import PermanentCase, siege
from tests.test_engine import card, new_game, put, run
from tests.test_wordings import Wordings

RULES = """
(defrule test-never-lose (player (id 0) (life 40)) ?line <- (todo (action lose-game)) => (retract ?line))
(defrule test-instead
   (todo (id ?line) (action move) (object ?p) (to graveyard))
   (permanent (id ?p) (left FALSE))
   =>
   (assert (proposal (line ?line) (rule test-instead) (changes to exile))))"""


class WorldRuleTest(Wordings):
    def world(self, player=0, settle=True):
        self.cards["world"] = card("Tester World", "Enchantment", "{1}", supertypes=["World"])
        obj = self.put("world", player, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        if settle:
            run(self.game.settle())
        return self.game.state.became[obj.id]

    def left(self):
        return [obj.id for obj in self.game.state.permanents()]

    def test_704_5k_only_the_newest_world_permanent_stays_whoever_controls_it(self):
        self.world()
        newer = self.world(1)
        self.assertEqual(self.left(), [newer])
        newest = self.world(1)
        self.assertEqual(self.left(), [newest])

    def test_704_5k_the_newest_of_several_that_came_one_after_another(self):
        self.world(settle=False), self.world(1, settle=False)
        newest = self.world()
        self.assertEqual(self.left(), [newest])

    def test_704_5k_all_go_if_the_newest_arrived_together(self):
        self.world()
        both = [self.put("world", player, "hand") for player in (0, 1)]
        self.do(*({"action": "move", "object": obj.id, "to": "battlefield"} for obj in both))
        run(self.game.settle())
        self.assertEqual(self.left(), [])

    def test_704_5k_counts_from_when_it_became_a_world_permanent(self):
        bear = self.put("bear")
        world = self.world(1)
        self.game.board.post("effect", timestamp=99, duration="turn", affects=[bear.id], operations={"4": {"add-supertypes": ["World"]}})
        self.game.nap()
        run(self.game.settle())
        self.assertNotIn(world, self.left())
        self.assertEqual(self.left(), [bear.id])

    def test_other_enchantments_are_not_affected(self):
        self.permanent("You have no maximum hand size.", "Enchantment")
        self.enter("tester")
        self.assertEqual(len(self.left()), 2)


class CounterLimitTest(Wordings):
    def test_704_5r_counters_over_the_limit_are_removed(self):
        tester = self.permanent("Tester can't have more than three charge counters on it.", "Artifact")
        self.do({"action": "add-counters", "object": tester.id, "counters": {"charge": 5, "time": 6}})
        run(self.game.settle())
        self.assertEqual((tester.counters["charge"], tester.counters["time"]), (3, 6))

    def test_704_5r_up_to_the_limit_they_stay(self):
        tester = self.permanent("This creature can't have more than seven dream counters on it.")
        self.do({"action": "add-counters", "object": tester.id, "counters": {"dream": 7}})
        run(self.game.settle())
        self.assertEqual(tester.counters["dream"], 7)

    def test_704_5r_not_without_the_ability(self):
        tester = self.permanent("Tester can't have more than one charge counter on it.")
        self.game.board.post("effect", timestamp=99, duration="turn", affects=[tester.id], operations={"6": {"lose-all": True}})
        self.do({"action": "add-counters", "object": tester.id, "counters": {"charge": 2}})
        run(self.game.settle())
        self.assertEqual(tester.counters["charge"], 2)


class SinceLastCheckTest(PermanentCase):
    def test_704_5h_deathtouch_counts_only_at_the_next_check(self):
        idol, snake = self.creature(0, 1, 4), self.creature(1, 1, 1, "Deathtouch")
        shield = self.game.board.post("effect", timestamp=99, duration="turn", affects=[idol.id],
                                      operations={"6": {"add-keywords": ["indestructible"]}})
        self.do({"action": "damage", "source": snake.id, "object": idol.id, "amount": 1})
        self.game.board.erase(shield)
        self.game.nap()
        run(self.game.settle())
        self.assertEqual(self.alive(idol), [True])
        self.do({"action": "damage", "source": snake.id, "object": idol.id, "amount": 1})
        self.assertEqual(self.alive(idol), [False])

    def test_704_5b_an_empty_library_counts_only_at_the_next_check(self):
        self.game = new_game(rules=RULES)
        for id in list(self.game.state.library(0)):
            self.game.state.remove(self.game.state.objects[id])
        self.do({"action": "draw", "player": 0, "count": 1})
        self.do({"action": "gain-life", "player": 0, "amount": 1})
        self.assertFalse(self.game.state.players[0].lost)


class BattleTest(PermanentCase):
    def battle(self, *subtypes):
        data = siege()
        data["faces"][0]["subtypes"] = list(subtypes)
        return data

    def test_704_5x_a_battle_with_no_type_is_protected_by_its_controller(self):
        battle = self.enter(0, self.battle())
        self.assertEqual(battle.protector, 0)

    def test_704_5w_a_battle_that_is_not_a_siege_goes_without_waiting(self):
        for data, stays in ((self.battle(), False), (siege(), True)):
            self.new_game()
            battle = self.enter(0, data)
            self.game.state.add_ability(0, {"ability": "test-plus", "source": battle.id})
            battle.counters["defense"] = 0
            run(self.game.settle())
            self.assertEqual(self.alive(battle), [stays])

    def test_704_5y_a_siege_whose_controller_becomes_its_protector_gets_another_one(self):
        self.new_game(players=3)
        battle = self.enter(0, siege(), "Player 1")
        self.game.board.post("effect", timestamp=99, duration="turn", affects=[battle.id], operations={"2": {"controller": 1}})
        self.game.nap()
        run(self.game.settle(), "Player 2")
        self.assertEqual(battle.protector, 2)

    def test_704_5p_a_battle_comes_off_what_it_is_attached_to(self):
        bear, battle = self.creature(0, 2, 2), self.enter(0, self.battle("Siege", "Equipment"))
        battle.host = {"object": bear.id}
        run(self.game.settle())
        self.assertEqual((battle.host, self.alive(battle)), (None, [True]))


class TogetherTest(PermanentCase):
    def test_704_3_each_of_several_that_die_together_is_replaced(self):
        self.game = new_game()
        dying = [self.creature(0, 1, 1) for _ in range(3)]
        for obj in dying:
            obj.counters.update({"finality": 1, "-1/-1": 1})
        self.game.nap()
        run(self.game.settle())
        self.assertEqual((len(self.game.state.zone("exile")), self.game.state.zone("graveyard", 0)), (3, []))

    def test_614_several_that_enter_together_all_enter_tapped(self):
        self.game = new_game(rules="(deffacts t (enters-tapped (card forest)))")
        cards = [put(self.game, 0, "forest", "hand") for _ in range(3)]
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"} for obj in cards]))
        self.assertEqual([obj.tapped for obj in self.game.state.permanents()], [True] * 3)

    def test_704_7_one_replacement_covers_two_reasons_to_die(self):
        """With no toughness and no loyalty, it is put into the graveyard once, so its controller chooses once."""
        self.game = new_game(rules=RULES)
        tester = self.game.state.add_card(0, "x", card("Tester", "Planeswalker Creature", pt=(1, 1)), "battlefield")
        tester.counters.update({"finality": 1, "-1/-1": 1})
        self.game.nap()
        asked, _ = run(self.game.settle(), "")
        self.assertEqual((len(asked), len(self.game.state.zone("exile"))), (1, 1))


if __name__ == "__main__":
    unittest.main()
