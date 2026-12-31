"""Combat: attacking, blocking and damage. Test names give the rule they cover."""
import unittest

from magic3.bot.player import Bot
from tests.test_card_rules import CardTest
from tests.test_engine import card, names, new_game, put, run

COMBAT = ["begin-combat", "declare-attackers", "declare-blockers", "first-strike-damage", "combat-damage", "end-combat"]


def creature(game, player, power, toughness, *keywords, colors=(), commander=False):
    data = card(f"{'-'.join(keywords) or 'plain'} {power}/{toughness}", "Creature", "{1}", pt=(power, toughness),
                keywords=keywords)
    data["faces"][0]["colors"] = list(colors)
    obj = game.state.add_card(player, "x", data, "battlefield", commander=commander)
    obj.ready = True
    return obj


def fight(game, *choices):
    """Plays a combat phase. Each choice answers the next decision offering it. Otherwise players pass or are done."""
    choices, asked, game.state.steps = list(choices), [], list(COMBAT)
    steps = game._play_steps()
    try:
        decision = next(steps)
        while True:
            asked.append(decision)
            option = next((o for o in decision.options if choices and choices[0] in o.label), None)
            if option:
                choices.pop(0)
            else:
                option = next((o for o in decision.options if o.label in ("Pass", "Done")), None)
                assert option, f"{choices[:1]} is not one of {[o.label for o in decision.options]}"
            decision = steps.send(option.id)
    except StopIteration:
        assert not choices, f"never asked for {choices}"
    return asked


def attack(attacker, player=1):
    return f"#{attacker.id} attacks player {player}"


def block(blocker, attacker):
    return f"#{blocker.id} blocks {attacker.printed['name']} #{attacker.id}"


class CombatCase(unittest.TestCase):
    def setUp(self):
        self.game = new_game()

    def creature(self, player, power, toughness, *keywords, **more):
        return creature(self.game, player, power, toughness, *keywords, **more)

    def life(self):
        return [p.life for p in self.game.state.players]

    def alive(self, *objects):
        return [o.id in self.game.state.objects for o in objects]

    def steps(self):
        return [e["step"] for e in self.game.log if e["action"] == "begin-step"]


class AttackTest(CombatCase):
    def test_508_an_unblocked_attacker_taps_and_deals_its_power(self):
        bear = self.creature(0, 2, 2)
        fight(self.game, attack(bear))
        self.assertEqual((self.life(), bear.tapped), ([40, 38], True))

    def test_508_8_without_attackers_there_are_no_blockers_or_damage(self):
        self.creature(0, 2, 2)
        fight(self.game)
        self.assertEqual(self.steps(), ["begin-combat", "declare-attackers", "end-combat"])

    def test_508_1a_who_can_attack(self):
        ready, sick, hasty, tapped, wall = (self.creature(0, 1, 1), self.creature(0, 1, 1),
                                            self.creature(0, 1, 1, "Haste"), self.creature(0, 1, 1),
                                            self.creature(0, 1, 1, "Defender"))
        sick.ready = hasty.ready = False
        tapped.tapped = True
        self.creature(1, 1, 1), put(self.game, 0, "idol")
        asked = fight(self.game)
        offered = next(d for d in asked if d.kind == "attack").options
        self.assertEqual([o.data.get("object") for o in offered], [ready.id, hasty.id, None])

    def test_702_20_vigilance_does_not_tap(self):
        guard = self.creature(0, 2, 2, "Vigilance")
        fight(self.game, attack(guard))
        self.assertFalse(guard.tapped)

    def test_802_each_attacker_picks_an_opponent_and_only_they_may_block_it(self):
        self.game = new_game(players=4)
        a, b = self.creature(0, 2, 2), self.creature(0, 3, 3)
        self.creature(1, 1, 1), self.creature(2, 1, 1), self.creature(3, 1, 1)
        asked = fight(self.game, attack(a, 1), attack(b, 3))
        self.assertEqual(self.life(), [40, 38, 40, 37])
        self.assertEqual([(d.player, len(d.options)) for d in asked if d.kind == "block"], [(1, 2), (3, 2)])

    def test_players_get_priority_in_every_step(self):
        asked = fight(self.game, attack(self.creature(0, 2, 2)))
        prompts = [d.prompt for d in asked if d.kind == "priority" and d.player == 0]
        self.assertEqual(len(prompts), 5)

    def test_an_attacker_removed_before_damage_deals_none(self):
        bear = self.creature(0, 2, 2)
        steps, self.game.state.steps = self.game._play_steps(), ["declare-attackers", "declare-blockers", "combat-damage"]
        decision = next(steps)
        decision = steps.send(0)
        run(self.game.carry_out([{"action": "destroy", "object": bear.id}]))
        with self.assertRaises(StopIteration):
            while True:
                decision = steps.send(0)
        self.assertEqual(self.life(), [40, 40])

    def test_511_3_creatures_leave_combat_when_it_ends(self):
        bear = self.creature(0, 2, 2)
        fight(self.game, attack(bear))
        self.game.state.steps = ["main-2"]
        run(self.game._play_steps())
        self.assertIsNone(self.game.picture_of(bear)["attacking"])

    def test_an_extra_combat_phase_is_a_whole_one(self):
        bear = self.creature(0, 2, 2, "Vigilance")
        self.game.state.step = "main-1"
        run(self.game.carry_out([{"action": "extra-phase", "player": 0, "step": "combat"}]))
        self.assertEqual(self.game.state.steps, COMBAT)
        fight(self.game, attack(bear))
        fight(self.game, attack(bear))
        self.assertEqual(self.life(), [40, 36])


class BlockTest(CombatCase):
    def test_509_a_blocked_attacker_and_its_blocker_fight(self):
        bear, wall = self.creature(0, 2, 2), self.creature(1, 2, 3)
        fight(self.game, attack(bear), block(wall, bear))
        self.assertEqual((self.life(), self.alive(bear, wall), wall.damage), ([40, 40], [False, True], 2))

    def test_509_1a_tapped_creatures_cannot_block(self):
        self.creature(1, 1, 1).tapped = True
        asked = fight(self.game, attack(self.creature(0, 2, 2)))
        self.assertNotIn("block", [d.kind for d in asked])

    def test_509_1h_a_blocked_attacker_stays_blocked_when_its_blocker_leaves(self):
        for keywords, expected in (((), 40), (("Trample",), 38)):
            self.setUp()
            bear, wall = self.creature(0, 2, 2, *keywords), self.creature(1, 0, 3)
            self.game.state.steps = COMBAT[1:]
            steps = self.game._play_steps()
            decision, killed = next(steps), False
            try:
                while True:
                    if self.game.state.step == "declare-blockers" and decision.kind == "priority" and not killed:
                        killed = True
                        run(self.game.carry_out([{"action": "destroy", "object": wall.id}]))
                    decision = steps.send(0)
            except StopIteration:
                pass
            self.assertEqual((killed, self.life()[1]), (True, expected))
            self.assertIn("block", [e["action"] for e in self.game.log])

    def test_702_9_flying_and_reach(self):
        bird = self.creature(0, 2, 2, "Flying")
        self.creature(1, 1, 1)
        reach, other = self.creature(1, 1, 1, "Reach"), self.creature(1, 1, 1, "Flying")
        asked = fight(self.game, attack(bird))
        offered = next(d for d in asked if d.kind == "block").options
        self.assertEqual([o.data.get("object") for o in offered], [reach.id, other.id, None])

    def test_702_16f_protection_stops_blocking(self):
        knight = self.creature(0, 2, 2)
        knight.granted = ["protection-from-G"]
        self.creature(1, 1, 1, colors="G")
        self.assertNotIn("block", [d.kind for d in fight(self.game, attack(knight))])

    def test_510_1c_attacker_divides_damage_among_blockers(self):
        ogre = self.creature(0, 4, 4)
        one, two = self.creature(1, 1, 3), self.creature(1, 1, 3)
        fight(self.game, attack(ogre), block(one, ogre), block(two, ogre), "3 to")
        self.assertEqual((self.alive(one, two), two.damage, ogre.damage), ([False, True], 1, 2))


class KeywordTest(CombatCase):
    def test_702_19b_trample_needs_lethal_damage_first(self):
        rhino = self.creature(0, 5, 5, "Trample")
        wall = self.creature(1, 0, 3)
        wall.damage = 1
        asked = fight(self.game, attack(rhino), block(wall, rhino), "2 to")
        self.assertEqual(self.life(), [40, 37])
        self.assertEqual(len(next(d for d in asked if d.kind == "assign").options), 4)  # 2, 3, 4 or 5

    def test_trample_too_small_to_kill_the_blocker_gives_the_player_nothing(self):
        fight_with = self.creature(0, 2, 2, "Trample")
        fight(self.game, attack(fight_with), block(self.creature(1, 0, 5), fight_with))
        self.assertEqual(self.life(), [40, 40])

    def test_702_2c_deathtouch_with_trample_needs_one_each(self):
        snake = self.creature(0, 3, 3, "Trample", "Deathtouch")
        wall = self.creature(1, 0, 9)
        fight(self.game, attack(snake), block(wall, snake), "1 to")
        self.assertEqual((self.life(), self.alive(wall)), ([40, 38], [False]))

    def test_702_7_first_strike_kills_before_the_other_strikes(self):
        knight, bear = self.creature(0, 2, 1, "First strike"), self.creature(1, 2, 2)
        fight(self.game, attack(knight), block(bear, knight))
        self.assertEqual(self.alive(knight, bear), [True, False])
        self.assertIn("first-strike-damage", self.steps())

    def test_510_4_there_is_no_first_strike_step_without_need(self):
        fight(self.game, attack(self.creature(0, 2, 2)))
        self.assertNotIn("first-strike-damage", self.steps())

    def test_702_4_double_strike_deals_damage_twice(self):
        both, plain = self.creature(0, 2, 2, "Double strike"), self.creature(0, 3, 3)
        fight(self.game, attack(both), attack(plain))
        self.assertEqual(self.life(), [40, 33])

    def test_702_15_lifelink(self):
        fight(self.game, attack(self.creature(0, 3, 3, "Lifelink")))
        self.assertEqual(self.life(), [43, 37])

    def test_903_10_commander_combat_damage(self):
        boss = self.creature(0, 21, 21, commander=True)
        fight(self.game, attack(boss))
        self.assertEqual(self.game.winner, 0)

    def test_a_player_who_loses_midway_ends_only_their_part(self):
        self.game = new_game(players=3)
        first, second = self.creature(0, 40, 1, "First strike"), self.creature(0, 2, 2)
        guard = self.creature(1, 1, 1)
        fight(self.game, attack(first, 1), attack(second, 2))
        self.assertTrue(self.game.state.players[1].lost)
        self.assertEqual((self.life()[2], self.alive(guard)), (38, [False]))


class DemoPlayerTest(CombatCase):
    def test_it_gives_the_first_blocker_just_enough_damage_to_kill_it(self):
        ogre, one, two = self.creature(0, 4, 4), self.creature(1, 1, 3), self.creature(1, 1, 3)
        self.game.state.steps = list(COMBAT)
        steps = self.game._play_steps()
        with self.assertRaises(StopIteration):
            decision = next(steps)
            while True:
                blocks = decision.kind == "block"  # which the bot would rather not do
                decision = steps.send(0 if blocks else Bot(self.game, decision.player).choose(decision))
        self.assertEqual((self.alive(one, two), two.damage), ([False, True], 1))


class CombatCardTest(CardTest):
    def fight(self, *choices):
        return fight(self.game, *choices)

    def life(self):
        return [p.life for p in self.game.state.players]

    def test_noble_hierarch_exalted_only_when_attacking_alone(self):
        for attackers, life in ((1, 37), (2, 36)):
            self.new_game()
            self.put("noble-hierarch"), self.put("noble-hierarch", 1)
            spirits = [self.put("selfless-spirit") for _ in range(attackers)]
            self.fight(*(attack(s) for s in spirits))
            self.assertEqual(self.life()[1], life)
        self.assertEqual(self.mana(), ["G", "U", "W"])

    def test_aetherize(self):
        self.lands("command-tower", 4, player=1), self.put("aetherize", 1, "hand"), self.put("gyre-sage", 1)
        sage, home = self.put("selfless-spirit"), self.put("gyre-sage")
        self.fight(attack(sage), "Cast Aetherize")
        self.assertEqual((names(self.game, "hand", 0), self.life()), (["selfless-spirit"], [40, 40]))
        self.assertIn(home.id, self.game.state.objects)

    def test_aetherspouts_owner_picks_top_or_bottom_and_the_order(self):
        self.lands("command-tower", 5, player=1), self.put("aetherspouts", 1, "hand")
        a, b, c = self.put("selfless-spirit"), self.put("faerie-mastermind"), self.put("evolution-witness")
        self.fight(attack(a), attack(b), attack(c), "Cast Aetherspouts", f"#{b.id} on the bottom",
                   f"#{c.id} on top", f"#{a.id} on top")
        library = names(self.game, "library", 0)
        self.assertEqual((library[0], library[-2:]), ("faerie-mastermind", ["evolution-witness", "selfless-spirit"]))

    def test_aetherspouts_without_attackers_does_nothing(self):
        self.lands("command-tower", 5), self.put("aetherspouts", 0, "hand"), self.put("gyre-sage")
        run(self.game.priority(), "Cast Aetherspouts")
        self.assertIn("gyre-sage", names(self.game, "battlefield"))
        self.assertEqual(names(self.game, "graveyard", 0), ["aetherspouts"])

    def test_together_forever_sees_every_kind_of_counter(self):
        self.put("together-forever"), self.lands("command-tower", 1)
        for counters, legal in (({"charge": 1, "+1/+1": 1}, True), ({"charge": 0, "+1/+1": 0}, False)):
            self.sage = self.put("gyre-sage")
            self.sage.counters.update(counters)
            actions = [a["action"] for a in self.game.available_actions(0)]
            self.assertEqual("activate" in actions, legal)
            self.do({"action": "move", "object": self.sage.id, "to": "exile"})

    def test_razorgrass_ambush_hits_only_creatures_in_combat(self):
        self.lands("command-tower", 2, player=1)
        self.put("razorgrass-ambush-razorgrass-field", 1, "hand")
        self.assertNotIn("cast", [a["action"] for a in self.game.available_actions(1)])
        spirit = self.put("selfless-spirit")
        self.put("gyre-sage")
        asked = self.fight(attack(spirit), "Cast Razorgrass", f"#{spirit.id}")
        self.assertEqual(len(next(d for d in asked if d.kind == "target").options), 1)
        self.assertEqual(self.life(), [40, 40])

    def test_sab_sunen_attacks_and_blocks_only_with_an_even_number_of_counters(self):
        god = self.put("sab-sunen-luxa-embodied")
        self.fight(attack(god))
        self.assertEqual(self.life()[1], 34)
        god.tapped, god.counters["+1/+1"] = False, 1
        self.assertNotIn("attack", [d.kind for d in self.fight()])
        theirs = self.put("sab-sunen-luxa-embodied", 1)
        god.counters["+1/+1"], theirs.counters["+1/+1"] = 2, 1
        self.assertNotIn("block", [d.kind for d in self.fight(attack(god))])

    def test_sab_sunen_grows_each_first_main_phase(self):
        self.put("sab-sunen-luxa-embodied")
        for drawn in (2, 2, 4):
            self.game.happened("begin-step", step="main-1", player=0)
            self.game._react()
            run(self.game.priority())
            self.assertEqual(len(self.game.state.zone("hand", 0)), drawn)

    def test_sphere_grid(self):
        self.put("sphere-grid")
        spirit = self.put("evolution-witness")
        self.assertNotIn("trample", self.seen(spirit)["keywords"])
        self.fight(attack(spirit))
        self.assertEqual(spirit.counters["+1/+1"], 1)
        self.assertLessEqual({"trample", "reach"}, set(self.seen(spirit)["keywords"]))
        spirit.counters["+1/+1"] = 0
        self.assertNotIn("trample", self.seen(spirit)["keywords"])

    def test_stormtide_leviathan(self):
        fish = self.put("stormtide-leviathan")
        self.lands("plains", 1, player=1)
        self.put("gyre-sage"), self.put("evolution-witness", 1)
        flyer = self.put("selfless-spirit")
        asked = self.fight(attack(fish), attack(flyer))
        self.assertEqual(len(asked[2].options), 3)  # the Leviathan, the flyer, or done
        self.assertEqual((asked[2].kind, self.life()[1]), ("attack", 30))
        self.assertNotIn("block", [d.kind for d in asked])
        self.assertEqual(self.mana(1), ["U", "W"])

    def test_stormtide_leviathan_can_be_blocked_without_an_island(self):
        fish = self.put("stormtide-leviathan")
        blocker = self.put("evolution-witness", 1)
        self.fight(attack(fish), block(blocker, fish))
        self.assertEqual(self.life()[1], 40)

    def test_orims_chant_kicked_stops_attacks(self):
        for kicked in (False, True):
            self.new_game()
            self.put("gyre-sage"), self.put("orims-chant", 1, "hand"), self.lands("command-tower", 2, player=1)
            label = "kicker" if kicked else "Cast Orim's Chant"
            asked = self.fight(label, "Player 0")
            self.assertEqual("attack" in [d.kind for d in asked], not kicked)

    def test_exploration_broodship_stations_with_another_creatures_power(self):
        ship, god = self.put("exploration-broodship"), self.put("sab-sunen-luxa-embodied")
        self.assertNotIn("Creature", self.seen(ship)["types"])
        god.ready = False
        run(self.game.priority(), "Activate Exploration Broodship", f"#{god.id}")
        self.assertEqual((ship.counters["charge"], god.tapped), (6, True))
        self.game.state.players[0].lands_played = 1
        self.put("plains", 0, "hand")
        self.assertIn("play-land", [a["action"] for a in self.game.available_actions(0)])
        self.assertNotIn("Creature", self.seen(ship)["types"])
        ship.counters["charge"] = 8
        seen = self.seen(ship)
        self.assertEqual((seen["power"], "Creature" in seen["types"], "flying" in seen["keywords"]), (4, True, True))

    def test_station_uses_the_power_of_a_creature_that_has_since_left(self):
        ship, god = self.put("exploration-broodship"), self.put("sab-sunen-luxa-embodied")
        action = next(a for a in self.game.available_actions(0) if a["action"] == "activate")
        run(self.game._take_action(action), f"#{god.id}")
        self.do({"action": "move", "object": god.id, "to": "exile"})
        run(self.game.resolve_top())
        self.assertEqual(ship.counters["charge"], 6)

    def test_exploration_broodship_casts_one_permanent_a_turn_from_the_graveyard(self):
        ship = self.put("exploration-broodship")
        ship.counters["charge"] = 8
        for key in ("gyre-sage", "evolution-witness", "supreme-verdict"):
            self.put(key, 0, "graveyard")
        self.assertNotIn("cast", [a["action"] for a in self.game.available_actions(0)])
        self.lands("command-tower", 4)
        self.assertEqual({a["card"] for a in self.game.available_actions(0) if a["action"] == "cast"}
                         - {"ms-bumbleflower"}, {"gyre-sage", "evolution-witness"})
        run(self.game.priority(), "Cast Gyre Sage", "Command Tower")
        self.assertEqual(names(self.game, "battlefield").count("command-tower"), 3)
        self.assertIn("gyre-sage", names(self.game, "battlefield"))
        self.assertNotIn("cast", [a["action"] for a in self.game.available_actions(0)])
        self.do({"action": "end-turn"})
        self.game.state.active = 1
        self.assertNotIn("cast", [a["action"] for a in self.game.available_actions(0)])

    def test_evolve_uses_the_size_of_a_creature_that_has_since_left(self):
        sage = self.put("gyre-sage")
        spirit = self.play("selfless-spirit")
        run(self.game.settle())
        self.do({"action": "move", "object": spirit.id, "to": "exile"})
        run(self.game.resolve_top())
        self.assertEqual(sage.counters["+1/+1"], 1)


if __name__ == "__main__":
    unittest.main()
