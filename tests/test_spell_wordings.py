"""What spells do that several cards share: triggers that last the turn, reflexive triggers, chosen types and rad counters."""
from magic3.engine.combat import Attack, deal_damage
from tests.test_combat import attack, fight
from tests.test_costs_and_mana import CostCase
from tests.test_engine import card, names, run
from tests.test_parser import parse


class AttackingYouTest(CostCase):
    def test_508_4_only_those_that_attack_you(self):
        self.new("Create X 1/2 green Spider creature tokens with reach, where X is the number of creatures attacking you.", "Instant")
        first, second, walkers = self.put("bear", 1), self.put("bear", 1), self.put("bear", 1)
        self.game.state.active = 1
        walker = self.put("idol")
        self.game.state.attacks = {first.id: Attack(0), second.id: Attack(0), walkers.id: Attack(0, walker.id)}
        self.play(then=[], key="tester")
        self.assertEqual(names(self.game, "battlefield").count("spider"), 2)

    def play(self, *targets, then=(), mana="G", key="tester"):
        """With no other player's turn in the way."""
        self.put(key, zone="hand")
        self.pool(mana)
        return run(self.game.priority(), "Pass", f"Cast {self.cards[key]['name']}", *targets, "Pass", "Pass", *then)[0]


class PreventTest(CostCase):
    def test_615_1_combat_damage_by_creatures_of_other_types(self):
        self.new("Prevent all combat damage that would be dealt this turn by non-Rat creatures.", "Instant")
        bear, rat = self.put("bear"), self.put("rat")
        self.play()
        fight(self.game, attack(bear), attack(rat))
        self.assertEqual(self.life(1), 39)
        self.do({"action": "damage", "source": bear.id, "player": 1, "amount": 2})
        self.assertEqual(self.life(1), 37)

    def test_only_for_this_turn(self):
        self.new("Prevent all combat damage that would be dealt this turn by non-Rat creatures.", "Instant")
        bear = self.put("bear")
        self.play()
        self.do({"action": "end-turn"})
        self.do({"action": "damage", "source": bear.id, "player": 1, "amount": 2, "combat": True})
        self.assertEqual(self.life(1), 38)


class WhenYouDoTest(CostCase):
    TEXT = "Return target creature card from your graveyard to the battlefield. When you do, it fights up to one target creature you don't control."

    def test_603_12_what_came_back_fights(self):
        self.new(self.TEXT)
        big, bear = self.put("big", zone="graveyard"), self.put("bear", 1)
        self.play(f"#{big.id}", then=[f"#{bear.id}", "Pass", "Pass"])
        self.assertEqual((names(self.game, "battlefield"), self.game.state.permanents()[0].damage), (["big"], 2))

    def test_up_to_one_may_be_none(self):
        self.new(self.TEXT)
        big = self.put("big", zone="graveyard")
        self.put("bear", 1)
        self.play(f"#{big.id}", then=["No target", "Pass", "Pass"])
        self.assertEqual(sorted(names(self.game, "battlefield")), ["bear", "big"])


class ThisTurnTest(CostCase):
    INSIGHT = "Choose target creature you control. Whenever that creature deals combat damage to a player or planeswalker this turn, draw that many cards."

    def hit(self, source, *order, **where):
        self.do({"action": "damage", "source": source.id, "amount": 2, "combat": True, **where})
        run(self.game.settle(), *order)
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())

    def test_603_7a_a_trigger_that_waits_until_end_of_turn(self):
        self.new(self.INSIGHT, "Instant")
        bear, other = self.put("bear"), self.put("bear")
        self.play(f"#{bear.id}")
        self.hit(bear, player=1), self.hit(bear, player=1), self.hit(other, player=1)
        self.assertEqual(len(self.hand()), 4)
        self.do({"action": "end-turn"})
        self.hit(bear, player=1)
        self.assertEqual(len(self.hand()), 4)

    def test_or_a_planeswalker_but_not_a_creature(self):
        self.new(self.INSIGHT, "Instant")
        self.cards["walker"] = card("Walker", "Planeswalker", "{G}")
        bear, walker, foe = self.put("bear"), self.put("walker", 1), self.put("big", 1)
        walker.counters["loyalty"] = 5
        self.play(f"#{bear.id}")
        self.hit(bear, object=walker.id), self.hit(bear, object=foe.id)
        self.assertEqual(len(self.hand()), 2)

    def test_cast_twice_it_triggers_twice(self):
        self.new(self.INSIGHT, "Instant")
        bear = self.put("bear")
        self.play(f"#{bear.id}"), self.play(f"#{bear.id}")
        self.hit(bear, "tester-spell-step-2", player=1)
        self.assertEqual(len(self.hand()), 4)

    def test_each_death_shrinks_the_rest(self):
        self.new("When this creature enters, each other creature gets -1/-1 until end of turn. Whenever a creature dies this turn, "
                 "each creature other than this creature gets -1/-1 until end of turn.", "Creature", pt=(4, 4))
        self.put("small"), self.put("bear", 1), self.put("big", 1)
        tester = self.enter("tester")
        run(self.game.priority())
        self.assertEqual(names(self.game, "battlefield"), ["big", "tester"])
        self.assertEqual([self.game.look(o)["toughness"] for o in self.game.state.permanents()], [1, 4])
        self.assertEqual(self.left(tester), [tester])


class ChosenTypeTest(CostCase):
    def test_205_3m_all_but_the_chosen_type(self):
        self.new("Choose a creature type. Destroy all creatures that aren't of the chosen type.")
        self.put("rat"), self.put("bear"), self.put("rat", 1), self.put("idol")
        self.play(then=["Rat"])
        self.assertEqual(names(self.game, "battlefield"), ["rat", "rat", "idol"])

    def test_two_later_instructions_know_it(self):
        self.new("Choose a creature type. Creatures of the chosen type get +1/+1 until end of turn. Draw a card.")
        rat, bear = self.put("rat"), self.put("bear")
        self.play(then=["Rat"])
        self.assertEqual(([self.game.look(o)["power"] for o in (rat, bear)], len(self.hand())), ([2, 2], 1))


class RadTest(CostCase):
    def turn(self, *library, rad):
        self.new("Each player gets X rad counters.", cost="{X}{G}")
        self.game.state.library(0).clear()
        for key in library:
            self.put(key, zone="library")
        self.game.state.players[0].rad = rad
        self.game.state.steps = ["main-1"]
        run(self.game._play_steps())
        return self.game.state.players[0]

    def test_729_1_mills_and_loses_life_for_each_nonland_card(self):
        player = self.turn("bear", "idol", "forest", "bear", rad=3)
        self.assertEqual((player.life, player.rad, names(self.game, "graveyard", 0)), (38, 1, ["bear", "forest", "idol"]))

    def test_none_without_counters(self):
        player = self.turn("bear", rad=0)
        self.assertEqual((player.life, names(self.game, "graveyard", 0)), (40, []))
        self.assertFalse([e for e in self.game.log if e["action"] == "trigger"])

    def test_122_1_each_player_gets_them(self):
        self.new("Each creature gets twice -X/-X until end of turn. Each player gets X rad counters.", cost="{X}{G}")
        big, bear = self.put("big"), self.put("bear", 1)
        self.play("X = 1", mana="GG")
        self.assertEqual([p.rad for p in self.game.state.players], [1, 1])
        self.assertEqual((self.left(big, bear), self.game.look(big)["toughness"]), ([big], 2))

    def test_701_34a_proliferate_adds_one(self):
        self.new("Proliferate.")
        self.game.state.players[1].rad = 2
        self.play(then=["Player 1"])
        self.assertEqual(self.game.state.players[1].rad, 3)
