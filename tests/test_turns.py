"""Turn structure: extra and skipped turns, extra phases, limits and durations."""
import random
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_engine import keep_all, new_game, pick, put, run, names, deck, CARDS
from magic3.engine.game import Game
from magic3.engine import announce
from magic3.engine.mana import plan_payment


class TurnOrderTest(unittest.TestCase):
    def play_turns(self, count, plan=None, players=3):
        """Who took each turn, with nobody acting. `plan` maps a turn number to lines carried out during it.
        `self.counts` becomes the turn cycle of each, and how many turns that player has now taken."""
        self.counts = []
        game, plan, order, turn = new_game(players=players), dict(plan or {}), [], 0
        game.start()
        keep_all(game)
        while len(order) < count:
            if game.state.turn != turn:
                turn = game.state.turn
                order.append((game.state.active - self.first) % players if order else 0)
                self.counts.append((game.state.cycle, game.state.players[game.state.active].turns))
                if len(order) == 1:
                    self.first = game.state.active
                for line in plan.pop(turn, []):
                    run(game.carry_out([{**line, "player": (self.first + line["player"]) % players}]))
            discard = game.decision.kind != "priority"
            game.answer(game.decision.id, 0) if discard else pick(game, "Pass")
        self.game = game
        return order

    def test_500_7_extra_turns_come_next_and_the_latest_first(self):
        extra = [{"action": "extra-turn", "player": 0}, {"action": "extra-turn", "player": 2}]
        self.assertEqual(self.play_turns(6, {1: extra}), [0, 2, 0, 1, 2, 0])

    def test_a_skipped_turn_is_passed_over_once(self):
        self.assertEqual(self.play_turns(5, {1: [{"action": "skip", "player": 1, "step": "turn"}]}), [0, 2, 0, 1, 2])
        self.assertEqual(self.counts, [(1, 1), (1, 1), (2, 2), (2, 1), (2, 2)])

    def test_an_extra_turn_is_in_the_same_cycle(self):
        extra = [{"action": "extra-turn", "player": 0}, {"action": "extra-turn", "player": 2}]
        self.play_turns(6, {1: extra})
        self.assertEqual(self.counts, [(1, 1), (1, 1), (1, 2), (1, 1), (1, 2), (2, 3)])

    def test_cycles_are_counted_once_the_first_player_has_left(self):
        order = self.play_turns(6, {2: [{"action": "lose-game", "player": 0, "reason": "test"}]})
        self.assertEqual((order, [cycle for cycle, _ in self.counts]), ([0, 1, 2, 1, 2, 1], [1, 1, 1, 2, 2, 3]))

    def test_a_player_who_has_left_takes_no_extra_turn(self):
        lines = [{"action": "extra-turn", "player": 1}, {"action": "lose-game", "player": 1, "reason": "test"}]
        self.assertEqual(self.play_turns(4, {1: lines}), [0, 2, 0, 2])

    def test_skipped_step_happens_once(self):
        self.play_turns(6, {1: [{"action": "skip", "player": 1, "step": "draw"}]})
        draws = [e["turn"] for e in self.game.log if e["action"] == "draw-card"]
        self.assertEqual(draws[:4], [1, 3, 4, 5])

    def test_skipped_combat_and_extra_combat(self):
        self.play_turns(3, {1: [{"action": "skip", "player": 1, "step": "combat"},
                                {"action": "extra-phase", "player": 0, "step": "combat"}]})
        starts = [e["turn"] for e in self.game.log if e["action"] == "begin-step" and e["step"] == "begin-combat"]
        self.assertEqual(starts[:2], [1, 1])
        self.assertNotIn(2, starts)

    def test_103_8a_first_player_skips_their_draw_only_with_two_players(self):
        for players, first_draw in ((2, 2), (3, 1)):
            self.play_turns(3, players=players)
            self.assertEqual(next(e["turn"] for e in self.game.log if e["action"] == "draw-card"), first_draw)


class ExtraStepTest(unittest.TestCase):
    """Steps added to a turn (rules 500.9 and 500.10)."""
    REST = ["draw", "main-1", "begin-combat", "declare-attackers", "end-combat", "main-2", "end", "cleanup"]

    def follow(self, step, *lines, active=0):
        """The steps that come after this one, if these lines are carried out in it."""
        self.game = game = new_game(players=3)
        for player in range(3):
            for _ in range(5):
                put(game, player, "forest", "library")
        game.state.active = active
        turn, sent = game._take_turn(), False
        decision = next(turn)
        try:
            while True:
                if decision.kind == "priority" and game.state.step == step and not sent:
                    sent = True
                    run(game.carry_out([dict(line) for line in lines]))
                decision = turn.send(next(o.id for o in decision.options if decision.kind != "priority" or o.label == "Pass"))
        except StopIteration:
            pass
        steps = [e["step"] for e in game.log if e["action"] == "begin-step"]
        return steps[steps.index(step) + 1:]

    def extra(self, step, **more):
        return {"action": "extra-step", "step": step, **more}

    def test_500_9_a_step_after_this_one(self):
        self.assertEqual(self.follow("upkeep", self.extra("upkeep")), ["upkeep", *self.REST])
        self.assertEqual(self.follow("end", self.extra("end")), ["end", "cleanup"])

    def test_500_9_several_at_once(self):
        self.assertEqual(self.follow("end", self.extra("end", count=3)), ["end"] * 3 + ["cleanup"])

    def test_500_10_a_step_after_a_phase_comes_in_a_phase_of_its_own(self):
        found = self.follow("begin-combat", self.extra("upkeep", after="phase", count=2))
        self.assertEqual(found, ["declare-attackers", "end-combat", "upkeep", "upkeep", "main-2", "end", "cleanup"])

    def test_500_10a_you_get_a_step_only_in_your_own_turn(self):
        self.assertEqual(self.follow("upkeep", self.extra("upkeep", player=1)), self.REST)
        self.assertEqual(self.follow("upkeep", self.extra("upkeep", player=1), active=1), ["upkeep", *self.REST])
        self.assertEqual(self.follow("main-2", {"action": "extra-phase", "step": "combat", "player": 1}), ["end", "cleanup"])

    def test_500_8_an_extra_beginning_phase(self):
        beginning = {"action": "extra-phase", "step": "beginning"}
        self.assertEqual(self.follow("main-2", beginning), ["untap", "upkeep", "draw", "end", "cleanup"])
        self.assertEqual(len([e for e in self.game.log if e["action"] == "draw-card"]), 2)
        self.assertEqual(self.follow("upkeep", beginning), ["draw", "untap", "upkeep", "draw", *self.REST[1:]])

    def test_which_upkeep_of_the_turn_it_is(self):
        self.follow("upkeep", self.extra("upkeep"))
        self.assertEqual([e["nth"] for e in self.game.log if e["action"] == "begin-step" and e["step"] == "upkeep"], [1, 2])


class LimitTest(unittest.TestCase):
    LIMIT = "(defrule more (choosing (player ?c)) (permanent (id ?p) (card idol) (controller ?c)) => " \
            "(assert (allowance (player ?c) (what {}) (amount {}) (source ?p))))"

    def test_extra_land_plays(self):
        game = new_game(self.LIMIT.format("lands", 1))
        game.state.step = "main-1"
        put(game, 0, "forest", "hand")
        for played, idol, expected in ((0, 0, True), (1, 0, False), (1, 1, True), (2, 0, False), (2, 1, True)):
            game.state.players[0].lands_played = played
            if idol:
                put(game, 0, "idol")
            offered = "play-land" in [a["action"] for a in game.available_actions(0)]
            self.assertEqual(offered, expected, (played, idol))

    def test_514_1_cleanup_discards_all_at_once(self):
        game = new_game("(defrule seen (happened (action move) (to graveyard) (object ?o)) "
                        "(happened (action move) (to graveyard) (object ~?o)) => (assert (note (name together))))")
        for _ in range(9):
            put(game, 0, "bear", "hand")
        run(game._clean_up(), "Bear", "Bear")
        self.assertEqual(len(game.state.zone("hand", 0)), 7)
        self.assertEqual(len(game.board.facts("note")), 1)

    def test_effect_until_your_next_turn(self):
        game = new_game(players=2)
        game.start()
        keep_all(game)
        me = game.state.active
        game.board.post("effect", source=None, timestamp=1, duration="next-turn", player=me, affects=[],
                        operations={"6": {"add-keywords": ["hexproof"]}})
        while game.state.turn < 3:
            self.assertEqual(len(game.board.facts("effect")), 1)
            pick(game, "Pass") if game.decision.kind == "priority" else game.answer(game.decision.id, 0)
        self.assertEqual(game.board.facts("effect"), [])

    def test_715_3c_sagas_gain_a_lore_counter_each_first_main_phase(self):
        for chapters, lore in (("(deffacts idol (chapter (card idol) (number 2) (does idol-2)))", 1), ("", 0)):
            game = new_game(chapters, players=3)
            saga = put(game, 0, "idol")
            saga.card.data = {**saga.card.data, "faces": [{**saga.printed, "subtypes": ["Saga"]}]}
            game.state.active = 0
            run(game._take_turn())
            self.assertEqual(saga.counters["lore"], lore)

    def test_725_ending_the_turn_exiles_the_stack_and_goes_to_cleanup(self):
        game = new_game("""
            (defrule offer (choosing (player 0)) (permanent (id ?p) (card idol)) (turn (step upkeep)) =>
               (assert (action (action activate) (player 0) (object ?p) (card idol) (ability stop) (tap TRUE))))
            (defrule stop (resolving (ability stop)) => (assert (todo (action end-the-turn)))) """)
        put(game, 0, "idol")
        spell = put(game, 0, "bear", "stack")
        game.state.active = 0
        run(game._take_turn(), "Activate Idol")
        steps = [e["step"] for e in game.log if e["action"] == "begin-step"]
        self.assertEqual(steps, ["untap", "upkeep", "cleanup"])
        self.assertEqual(names(game, "exile"), ["bear"])


class FilterManaTest(unittest.TestCase):
    """Mana abilities that cost mana, such as {1}, {T}: Add {W}{U}."""
    def plan(self, cost, *sources, pool=()):
        return plan_payment(cost, list(pool), {i: [{"object": i, **a} for a in s] for i, s in enumerate(sources)})

    SKY = [{"cost": ["1"], "adds": [["W", "U"]]}]
    GROVE = [{"adds": [["C"]]}, {"cost": ["G/U"], "adds": [["G", "G"], ["G", "U"], ["U", "U"]]}]
    PLAIN = [{"adds": [["W"]]}]

    def test_one_land_feeds_another(self):
        plan = self.plan(["W", "U"], self.SKY, self.PLAIN)
        self.assertEqual([s["ability"]["object"] for s in plan["steps"]], [1, 0])
        self.assertEqual((plan["steps"][1]["spend"], sorted(plan["spend"])), (["W"], ["U", "W"]))

    def test_filters_cannot_feed_each_other_from_nothing(self):
        self.assertIsNone(self.plan(["W"], self.SKY, self.SKY))
        self.assertIsNone(self.plan(["U"], self.SKY))

    def test_filters_chain_in_whichever_order_works(self):
        for sources in ((self.SKY, self.GROVE, self.PLAIN), (self.GROVE, self.PLAIN, self.SKY)):
            self.assertIsNotNone(self.plan(["G", "G", "W"], *sources))

    def test_filter_land_is_left_alone_when_not_needed(self):
        plan = self.plan(["W"], self.SKY, self.PLAIN)
        self.assertEqual([s["ability"]["object"] for s in plan["steps"]], [1])


class PaymentShortcutTest(unittest.TestCase):
    """What is answered without searching for a plan, or from a plan made before."""
    def test_counting_the_mana_first_never_changes_the_plan(self):
        kinds = [[{"adds": [["W"]]}], [{"adds": [["W"], ["U"]]}], [{"adds": [["C", "C"]]}], [{"adds": [["G"]]}, {"adds": [["W", "U"]]}],
                 FilterManaTest.SKY, FilterManaTest.GROVE]
        found = Counter()
        for seed in range(600):
            r = random.Random(seed)
            cost = r.choices(["0", "1", "2", "W", "U", "C", "2/W", "G/U", "X"], [1, 4, 4, 4, 4, 1, 3, 3, .3], k=r.randint(0, 4))
            sources, pool = r.choices(kinds, k=r.randint(0, 4)), r.choices("WUG", k=r.choice([0, 0, 1, 2]))
            quick = FilterManaTest().plan(cost, *sources, pool=pool)
            with patch("magic3.engine.mana.too_little", return_value=False):
                self.assertEqual(quick, FilterManaTest().plan(cost, *sources, pool=pool), seed)
            found[quick is not None] += 1
        self.assertGreater(min(found[True], found[False]), 100)

    def test_a_plan_is_not_used_again_for_other_mana(self):
        game = SimpleNamespace(plans={})
        elf = {"object": 1, "only-ability": ["any", "Elf"], "adds": [["G"]]}
        goblin = {"object": 1, "only-ability": ["any", "Goblin"], "adds": [["R"]]}
        other = {"object": 2, "adds": [["G"]]}

        def plan(pool, *abilities):
            return announce._plan(game, ["G"], pool, {a["object"]: [a] for a in abilities})
        self.assertIs(plan([], elf)["steps"][0]["ability"], elf)  # the same land, whose mana depends on what it is for
        self.assertIsNone(plan([], goblin))
        self.assertIs(plan([], other)["steps"][0]["ability"], other)
        self.assertEqual(plan(["G"], other), {"steps": [], "spend": ["G"]})
        self.assertIsNone(plan(["R"]))
        self.assertIs(plan([], elf)["steps"][0]["ability"], elf)


class PassedAgainTest(unittest.TestCase):
    """A player who passed gets the same answer when asked again, without rules being asked, if nothing has changed but the step."""
    STEPS = ("upkeep", "begin-combat", "end-combat", "end")
    ONLY = "(defrule only ?a <- (action (action mana) (player ?c)) (not (turn {})) => (retract ?a))"

    def start(self, rules=""):
        self.game = new_game(rules)
        self.game.state.turn, self.game.state.steps = 1, list(self.STEPS)
        for player in (0, 1):
            put(self.game, player, "forest")
            put(self.game, player, "flash-cat", "hand")

    def play(self):
        """What each player is offered in each step as both only pass, and how often it was worked out."""
        offered = {}
        with patch.object(announce, "possible", wraps=announce.possible) as asked:
            steps = self.game._play_steps()
            decision = next(steps, None)
            while decision:
                mana = {o.data["object"] for o in decision.options if o.data["action"] == "mana"}
                self.assertEqual(set(self.game.sources), mana)
                offered[self.game.state.step, decision.player] = [o.label for o in decision.options[1:]]
                try:
                    decision = steps.send(0)
                except StopIteration:
                    break
        return offered, asked.call_count

    def test_nothing_is_asked_again_after_mere_passes(self):
        self.start()
        offered, asked = self.play()
        self.assertEqual(len(offered), 8)
        self.assertEqual({tuple(labels) for labels in offered.values()}, {("Tap Forest for {G}", "Cast Flash Cat {G}")})
        self.assertEqual(asked, 2)

    def test_a_rule_that_names_a_step_is_asked_again_in_it(self):
        self.start(self.ONLY.format("(step end-combat|end)"))
        offered, asked = self.play()
        self.assertEqual([step for (step, player), labels in offered.items() if labels and player == 1], ["end-combat", "end"])
        self.assertEqual(asked, 4)

    def test_a_rule_about_a_step_of_your_own_turn_matters_only_to_the_active_player(self):
        self.start(self.ONLY.format("(active ?c) (step end-combat)"))
        active = self.game.state.active
        offered, asked = self.play()
        self.assertEqual([key for key, labels in offered.items() if labels], [("end-combat", active)])
        self.assertEqual(asked, 4)  # the active player's answer changes twice

    def test_a_rule_about_another_players_step_matters_to_them(self):
        self.start(self.ONLY.format("(active ~?c) (step end-combat)"))
        offered, _ = self.play()
        self.assertEqual([key for key, labels in offered.items() if labels], [("end-combat", 1 - self.game.state.active)])

    def test_a_rule_that_counts_steps_is_always_asked(self):
        self.start(self.ONLY.format("(nth 2)"))
        self.game.state.steps = ["upkeep", "upkeep"]
        offered, _ = self.play()
        self.assertTrue(offered["upkeep", 0] and offered["upkeep", 1])

    def test_106_4_mana_that_is_lost_as_the_step_ends(self):
        self.start()
        for obj in self.game.state.permanents():
            obj.tapped = True
        self.game.state.players[1].pool = ["G"]
        offered, _ = self.play()
        self.assertEqual([key for key, labels in offered.items() if labels], [("upkeep", 1)])

    def test_601_3_sorcery_timing_comes_with_the_main_phase(self):
        self.start()
        active = self.game.state.active
        self.game.state.steps = ["upkeep", "main-1", "begin-combat"]
        offered, _ = self.play()
        self.assertEqual([key for key, labels in offered.items() if "Cast Boss {G}" in labels], [("main-1", active)])

    def test_a_card_swapped_for_another_counts_though_the_picture_is_the_same(self):
        """As many cards in hand and library as before, which is all that rules see of them."""
        self.start()
        hand = self.game.state.zone("hand", 1)
        idol = put(self.game, 1, "idol", "library")
        run(self.game.priority())
        before = self.game.board.versions(but="turn")
        run(self.game.carry_out([{"action": "move", "object": hand[0], "to": "library"}, {"action": "move", "object": idol.id, "to": "hand"}]))
        self.assertEqual(self.game.board.versions(but="turn"), before)
        asked = run(self.game.priority())[0]
        self.assertEqual({d.player: [o.label for o in d.options if "Cast" in o.label] for d in asked}, {0: ["Cast Flash Cat {G}"], 1: []})

    def test_an_offer_that_changes_the_next_one_is_not_repeated(self):
        """Being offered a spell lets the second player cast anything as though it had flash from then on."""
        self.start("(defrule seen (action (action cast) (player 1)) => (assert (note (name seen))))"
                   "(defrule free (choosing (player 1)) (note (name seen)) (not (action)) => (assert (allowance (player 1) (what flash) (amount 1))))")
        offered, asked = self.play()  # each has a commander to cast
        self.assertEqual([key for key, labels in offered.items() if "Cast Boss {G}" in labels], [("begin-combat", 1), ("end-combat", 1), ("end", 1)])
        self.assertEqual(asked, 4)  # the note is news to the first player too


if __name__ == "__main__":
    unittest.main()
