"""Scripted engine tests. Most name the Comprehensive Rules entry they cover."""
import json
import unittest
from pathlib import Path

from magic3.bot.player import Bot
from magic3.engine.game import Game, IllegalAnswer
from magic3.engine.mana import plan_payment
from magic3.engine.rules import ClipsRules
from magic3.engine.whiteboard import Whiteboard

REAL_DECK = Path(__file__).parent.parent / "decks" / "apology-tour-deck.json"


def card(name, types, cost=None, text="", pt=None, supertypes=(), subtypes=(), keywords=(), layout="normal"):
    symbols = cost.strip("{}").split("}{") if cost else []
    value = sum(int(s) if s.isdigit() else s != "X" for s in symbols)
    face = {"name": name, "manaCost": {"raw": cost, "symbols": symbols, "manaValue": value} if cost else None,
            "colors": [], "supertypes": list(supertypes), "types": types.split(), "subtypes": list(subtypes),
            "oracleText": text}
    if pt:
        face["power"], face["toughness"] = ({"raw": str(n), "value": n} for n in pt)
    return {"name": name, "layout": layout, "manaValue": value, "keywords": list(keywords), "producedMana": [], "colorIdentity": [],
            "faces": [face]}


OWN_RULES = "The test that uses this gives it rules."  # so that the parser can't
CARDS = {
    "forest": card("Forest", "Land", supertypes=["Basic"], subtypes=["Forest"], text="({T}: Add {G}.)"),
    "bear": card("Bear", "Creature", "{1}{G}", pt=(2, 2), subtypes=["Bear"]),
    "boss": card("Boss", "Creature", "{G}", pt=(3, 3), supertypes=["Legendary"]),
    "flash-cat": card("Flash Cat", "Creature", "{G}", pt=(1, 1), keywords=["Flash"]),
    "ritual": card("Ritual", "Sorcery", "{G}", text=OWN_RULES),
    "visionary": card("Visionary", "Creature", "{G}", pt=(1, 1), text=OWN_RULES),
    "idol": card("Idol", "Artifact", "{1}", text="Indestructible"),
}


def deck(**counts):
    counts = counts or {"forest": 50, "bear": 49}
    return {"name": "test", "commanders": ["boss"], "companions": [], "cards": CARDS,
            "main": [{"card": key.replace("_", "-"), "count": n} for key, n in counts.items()]}


def new_game(rules="", players=2, **options):
    """A game that has not started, for setting up a board by hand. `rules` is CLIPS text."""
    decks = [deck() for _ in range(players)]
    return Game(decks, rules=ClipsRules(decks, extra=rules), **options)


def put(game, player, key, zone="battlefield"):
    obj = game.state.add_card(player, key, CARDS[key], zone)
    obj.ready = True
    return obj


def run(steps, *choices):
    """Runs part of the engine, answering each decision with the option whose label contains the next choice."""
    choices, asked = list(choices), []
    try:
        decision = next(steps)
        while True:
            asked.append(decision)
            wanted = choices.pop(0) if choices else "Pass"
            option = next((o for o in decision.options if wanted in o.label), None)
            assert option, f"{wanted!r} is not one of {[o.label for o in decision.options]}"
            decision = steps.send(option.id)
    except StopIteration as stop:
        assert not choices, f"never asked for {choices}"
        return asked, stop.value


def names(game, zone, player=None):
    return [game.state.objects[i].card.key for i in game.state.zone(zone, player)]


def pick(game, text):
    decision = game.decision
    game.answer(decision.id, next(o.id for o in decision.options if text in o.label))


def keep_all(game):
    while game.decision.kind == "mulligan":
        pick(game, "Keep")


INDESTRUCTIBLE_IDOL = """
(defrule idol
   ?line <- (todo (action destroy) (object ?p))
   (permanent (id ?p) (card idol))
   =>
   (retract ?line))"""


def replacement(name, to):
    return f"""
(defrule {name}
   (todo (id ?line) (action move) (to graveyard))
   =>
   (assert (proposal (line ?line) (rule {name}) (changes to {to}))))"""


VISIONARY = """
(defrule visionary-1-trigger
   (happened (id ?e) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card visionary) (controller ?c))
   =>
   (assert (trigger-pending (ability visionary-1) (source ?p) (controller ?c) (event ?e))))

(defrule visionary-1-resolve
   (resolving (ability visionary-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))"""


class ClipsTest(unittest.TestCase):
    """The bridge between the whiteboard and CLIPS."""

    def run_rules(self, rules, *facts):
        board, runner = Whiteboard(), ClipsRules(extra=rules)
        posted = [board.post(kind, **fields) for kind, fields in facts]
        return board, runner, posted, runner.run(board)

    def test_a_rule_fires_once_for_the_same_facts(self):
        board, runner, _, fired = self.run_rules(
            "(defrule add (turn (number 1)) => (assert (todo (action draw) (player 0) (count 1))))",
            ("turn", {"number": 1}))
        self.assertEqual((fired, runner.run(board)), (1, 0))
        self.assertEqual([f.fields for f in board.facts("todo")], [{"action": "draw", "player": 0, "count": 1}])

    def test_a_changed_fact_matches_again(self):
        board, runner, (turn,), _ = self.run_rules(
            "(defrule see (turn (step ?s)) => (assert (note (name ?s))))", ("turn", {"step": "upkeep"}))
        board.change(turn, step="draw")
        runner.run(board)
        self.assertEqual([n["name"] for n in board.facts("note")], ["upkeep", "draw"])

    def test_two_rules_can_plan_the_same_thing(self):
        rules = "".join(f"(defrule r{n} (turn) => (assert (todo (action draw) (player 0) (count 1))))" for n in "ab")
        board, *_ = self.run_rules(rules, ("turn", {"number": 1}))
        self.assertEqual(len(board.facts("todo")), 2)

    def test_rule_rewrites_a_line_and_leaves_its_other_fields(self):
        board, _, (line,), _ = self.run_rules(
            "(defrule more ?l <- (todo (action draw) (count 1)) => (modify ?l (count 3)))",
            ("todo", {"action": "draw", "player": 2, "count": 1}))
        self.assertEqual(line.fields, {"action": "draw", "player": 2, "count": 3})

    def test_values_survive_the_trip_to_clips_and_back(self):
        fields = {"action": "activate", "player": 0, "object": 7, "card": "x", "tap": True, "cost": ["2", "G/W"],
                  "adds": [["G", "U"], ["C"]]}
        board, *_ = self.run_rules(
            "(defrule copy ?a <- (action (object 7)) => (duplicate ?a (object 8)))", ("action", fields))
        self.assertEqual(board.facts("action")[1].fields, {**fields, "object": 8})

    def test_effect_layers_are_decoded(self):
        board, *_ = self.run_rules("""(defrule e (turn) => (assert (effect (timestamp 4) (duration turn)
            (affects types Creature controller you) (operations layer 6 add-keywords flying reach
                                                                layer 7c power 1 toughness -1))))""", ("turn", {}))
        self.assertEqual(board.facts("effect")[0].fields, {
            "timestamp": 4, "duration": "turn", "affects": {"types": "Creature", "controller": "you"},
            "operations": {"6": {"add-keywords": ["flying", "reach"]}, "7c": {"power": 1, "toughness": -1}}})

    def test_edits_are_traced_to_the_rule_that_made_them(self):
        board, runner, edits = Whiteboard(), ClipsRules(extra="(defrule nosy (turn) => (assert (note (name hi))))"), []
        board.on_edit = lambda writer, verb, fact: edits.append((writer, verb, fact.kind))
        board.post("turn", number=1)
        runner.run(board)
        self.assertEqual(edits, [("engine", "add", "turn"), ("nosy", "add", "note")])

    def test_clips_frees_the_facts_we_remove(self):
        board, runner = Whiteboard(), ClipsRules()
        used = []
        for _ in range(3):
            for n in range(300):
                board.erase(board.post("happened", action="draw-card", player=0, nth=n % 5))
                board.clear("todo")
                fact = board.post("todo", action="draw", player=0, count=n)
                runner.run(board)
                board.erase(fact)
            runner.run(board)
            used.append(runner._env.eval("(mem-used)"))
        self.assertLess(used[2] - used[1], 5_000)

    def test_changing_different_kinds_of_fact_in_turn_keeps_memory_sound(self):
        # clipspy's own modify_slots makes CLIPS free the wrong amount here, which can crash Python later.
        board, runner, used = Whiteboard(), ClipsRules(), []
        line, turn = board.post("todo", action="tap", object=1), board.post("turn", number=0)
        for _ in range(3):
            for n in range(300):
                board.change(line, object=n)
                board.change(turn, number=n)
                runner.run(board)
            used.append(runner._env.eval("(mem-used)"))
        self.assertLess(used[2] - used[1], 200)

    def test_a_reused_environment_starts_clean(self):
        rules = "(defrule see (turn (number ?n)) => (assert (note (data ?n))))"
        board, runner = Whiteboard(), ClipsRules(extra=rules)
        board.post("turn", number=1)
        runner.run(board)
        first = runner._env
        del runner
        board, runner = Whiteboard(), ClipsRules(extra=rules)
        self.assertIs(runner._env, first)
        self.assertEqual(runner.run(board), 0)
        self.assertEqual(board.facts("note"), [])

    def test_rules_that_edit_the_game_picture_are_refused(self):
        for rule in ("(defrule cheat ?p <- (permanent) => (retract ?p))",
                     "(defrule cheat (turn) => (assert (note (name a)) (player (id 9))))"):
            with self.assertRaisesRegex(PermissionError, "cheat"):
                ClipsRules(extra=rule)

    def test_misspelled_fact_is_refused(self):
        with self.assertRaisesRegex(ValueError, "permenant"):
            ClipsRules(extra="(defrule typo (permenant) => (assert (note (name a))))")

    def test_endless_rules_are_stopped(self):
        with self.assertRaisesRegex(RuntimeError, "loop"):
            self.run_rules("(defrule loop ?l <- (todo (count ?n)) => (modify ?l (count (+ ?n 1))))",
                           ("todo", {"action": "draw", "count": 1}))


class BrokenRuleTest(unittest.TestCase):
    def test_an_error_inside_a_rule_stops_the_game(self):
        for rule in ("(defrule bad (player (id 0) (life ?n)) => (assert (note (name x) (data (+ ?n word)))))",
                     "(defrule bad (player (id 0) (life ?life)) (test (> ?life (length$ ?life))) =>)"):
            with self.assertRaisesRegex(RuntimeError, "word|length"):
                new_game(rule).nap()


class PlanTest(unittest.TestCase):
    def test_rule_erases_a_planned_line(self):
        game = new_game(INDESTRUCTIBLE_IDOL)
        idol, bear = put(game, 0, "idol"), put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": o.id} for o in (idol, bear)]))
        self.assertEqual(names(game, "battlefield"), ["idol"])
        self.assertEqual(names(game, "graveyard", 0), ["bear"])

    def test_lone_replacement_applies_without_asking(self):
        game = new_game(replacement("rest", "exile"))
        bear = put(game, 0, "bear")
        asked, _ = run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        self.assertEqual(asked, [])
        self.assertEqual(names(game, "exile"), ["bear"])

    def test_616_1_affected_player_chooses_between_replacements_in_any_rule_order(self):
        rules = [replacement("rest", "exile"), replacement("wheel", "library")]
        for ordered in (rules, rules[::-1]):
            game = new_game("".join(ordered))
            bear = put(game, 1, "bear")
            asked, _ = run(game.carry_out([{"action": "destroy", "object": bear.id}]), "rest")
            self.assertEqual([d.player for d in asked], [1])
            self.assertEqual(names(game, "exile"), ["bear"])

    def test_400_7_an_object_that_changes_zones_gets_a_new_id(self):
        game = new_game()
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "move", "object": bear.id, "to": "hand"}]))
        self.assertNotIn(bear.id, game.state.objects)
        self.assertEqual(names(game, "hand", 0), ["bear"])

    def test_603_10_simultaneous_deaths_see_each_other(self):
        game = new_game("""
            (defrule dies
               (happened (id ?e) (from battlefield) (to graveyard))
               (permanent (id ?p) (card bear))
               =>
               (assert (trigger-pending (ability d) (source ?p) (controller 0) (event ?e))))""")
        bears = [put(game, 0, "bear") for _ in range(2)]
        run(game.carry_out([{"action": "destroy", "object": b.id} for b in bears]))
        self.assertEqual(len(game.state.pending), 4)

    def test_rules_that_never_settle_are_stopped(self):
        # Each nap posts a new effect, which changes the picture, which matches the rule again.
        game = new_game("""
            (defrule grow
               (permanent (id ?p) (card bear) (power ?n))
               =>
               (assert (effect (source ?p) (timestamp ?n) (duration turn) (affects ?p)
                               (operations layer 7c power 1))))""")
        put(game, 0, "bear")
        with self.assertRaisesRegex(RuntimeError, "settle"):
            game.nap()

    def test_unknown_action_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "teleport"):
            run(new_game().carry_out([{"action": "teleport"}]))


class HandlerTest(unittest.TestCase):
    def do(self, *lines, choices=()):
        run(self.game.carry_out(list(lines)), *choices)

    def setUp(self):
        self.game = new_game()

    def test_gaining_or_losing_no_life_is_not_an_event(self):  # rule 119.9
        self.do({"action": "gain-life", "player": 0, "amount": 0}, {"action": "lose-life", "player": 0, "amount": 0})
        self.assertEqual(self.game.log, [])

    def test_mill_stops_at_an_empty_library(self):
        size = len(self.game.state.library(0))
        self.do({"action": "mill", "player": 0, "count": 3})
        self.assertEqual((len(self.game.state.library(0)), len(self.game.state.zone("graveyard", 0))), (size - 3, 3))
        self.do({"action": "mill", "player": 0, "count": 1000})
        self.assertFalse(self.game.state.library(0) or self.game.state.players[0].drew_from_empty)

    def test_discard_asks_only_when_there_is_a_choice(self):
        for key in ("bear", "idol", "boss"):
            put(self.game, 0, key, "hand")
        self.do({"action": "discard", "player": 0, "count": 1}, choices=["Idol"])
        self.assertEqual(names(self.game, "graveyard", 0), ["idol"])
        self.do({"action": "discard", "player": 0, "count": 5})
        self.assertEqual(self.game.state.zone("hand", 0), [])


class StackTest(unittest.TestCase):
    def test_trigger_goes_on_the_stack_and_then_draws(self):
        game = new_game(VISIONARY)
        run(game.carry_out([{"action": "move", "object": put(game, 0, "visionary", "hand").id,
                             "to": "battlefield"}]))
        game.state.library(0).append(put(game, 0, "bear", "exile").id)
        game.state.step = "main-1"
        run(game.settle())
        self.assertEqual(len(game.state.zone("stack")), 1)
        self.assertEqual(names(game, "hand", 0), [])
        run(game.resolve_top())
        self.assertEqual(len(game.state.zone("hand", 0)), 1)
        self.assertEqual(game.state.zone("stack"), [])

    def test_603_3b_triggers_stack_in_turn_order_from_the_active_player(self):
        game = new_game()
        game.state.active = 1
        game.state.pending = [{"ability": f"p{p}", "source": 0, "controller": p, "event": 0} for p in (0, 1)]
        run(game.settle())
        self.assertEqual([game.state.objects[i].controller for i in game.state.zone("stack")], [1, 0])

    def test_opponent_can_respond_and_the_response_resolves_first(self):
        game = new_game()
        for p, key in ((0, "bear"), (1, "flash-cat")):
            put(game, p, key, "hand")
            put(game, p, "forest"), put(game, p, "forest")
        game.state.step = "main-1"
        run(game.priority(), "Cast Bear", "Pass", "Cast Flash Cat", *["Pass"] * 6)
        entered = [e["card"] for e in game.log if e["action"] == "enter-battlefield"]
        self.assertEqual(entered, ["flash-cat", "bear"])

    def test_307_1_sorcery_speed_cards_wait_for_your_own_empty_stack_main_phase(self):
        game = new_game()
        put(game, 0, "bear", "hand"), put(game, 0, "forest"), put(game, 0, "forest")
        for active, step, expected in ((0, "main-1", True), (0, "upkeep", False), (1, "main-1", False)):
            game.state.active, game.state.step = active, step
            self.assertEqual("bear" in [a["card"] for a in game.available_actions(0)], expected)

    def test_rule_crosses_an_action_off(self):
        game = new_game("(defrule mage ?a <- (action (action cast) (card bear)) => (retract ?a))")
        put(game, 0, "bear", "hand"), put(game, 0, "forest"), put(game, 0, "forest")
        game.state.step = "main-1"
        self.assertEqual({a["card"] for a in game.available_actions(0) if a["action"] == "cast"}, {"boss"})

    def test_cards_without_rules_are_not_castable_unless_asked_for(self):
        for unsupported, expected in (("uncastable", False), ("blank", True)):
            game = new_game(unsupported=unsupported)
            put(game, 0, "ritual", "hand"), put(game, 0, "forest")
            game.state.step = "main-1"
            self.assertEqual("ritual" in [a["card"] for a in game.available_actions(0)], expected)

    def test_activated_ability_uses_the_stack(self):
        game = new_game("""
            (defrule idol-1
               (choosing (player ?c))
               (permanent (id ?p) (card idol) (controller ?c))
               =>
               (assert (action (action activate) (player ?c) (object ?p) (card idol) (ability idol-1)
                               (cost 1) (tap TRUE))))
            (defrule idol-1-resolve
               (resolving (ability idol-1) (controller ?c))
               =>
               (assert (todo (action gain-life) (player ?c) (amount 3))))""")
        idol = put(game, 0, "idol")
        put(game, 0, "forest")
        game.state.step = "upkeep"
        run(game.priority(), "Activate Idol", *["Pass"] * 4)
        self.assertTrue(idol.tapped)
        self.assertEqual(game.state.players[0].life, 43)


    def test_rule_offers_its_action_every_time_the_player_chooses(self):
        game = new_game("""
            (defrule free
               (choosing (player ?c))
               (permanent (id ?p) (card idol) (controller ?c))
               =>
               (assert (action (action activate) (player ?c) (object ?p) (card idol) (ability free))))""")
        put(game, 0, "idol")
        game.state.step = "upkeep"
        for _ in range(3):
            self.assertEqual([a["ability"] for a in game.available_actions(0)], ["free"])


class ManaTest(unittest.TestCase):
    def pay(self, cost, *sources, pool=()):
        return plan_payment(cost, list(pool), {i: [{"object": i, "adds": [list(m)]} for m in s]
                                               for i, s in enumerate(sources)})

    def test_flexible_land_is_saved_for_the_colour_only_it_makes(self):
        self.assertIsNotNone(self.pay(["W", "U"], ["W", "U"], ["W"]))
        self.assertIsNone(self.pay(["U", "U"], ["W", "U"], ["W"]))

    def test_two_mana_source_generic_and_floating_mana(self):
        self.assertIsNotNone(self.pay(["3"], ["CC"], pool=["G"]))
        self.assertIsNone(self.pay(["4"], ["CC"], pool=["G"]))

    def test_hybrid(self):
        self.assertIsNotNone(self.pay(["G/W", "2/U"], ["W"], ["U"]))
        self.assertIsNotNone(self.pay(["2/U"], ["W"], ["W"]))
        self.assertIsNone(self.pay(["G/W"], ["U"]))

    def test_colourless_symbol_needs_colourless_mana(self):
        self.assertIsNone(self.pay(["C"], ["G"]))

    def test_cost_we_cannot_pay_yet(self):
        self.assertIsNone(self.pay(["X", "G"], ["G"]))


class CommanderTest(unittest.TestCase):
    def test_903_8_tax_is_two_more_for_each_earlier_cast(self):
        game = new_game()
        for _ in range(4):
            put(game, 0, "forest")
        game.state.step = "main-1"
        run(game.priority(), "Cast Boss", *["Pass"] * 4)
        boss = next(o for o in game.state.permanents() if o.card.key == "boss")
        run(game.carry_out([{"action": "destroy", "object": boss.id}]))
        run(game.settle(), "command zone")
        self.assertEqual(names(game, "command", 0), ["boss"])
        cast = next(a for a in game.available_actions(0) if a["action"] == "cast")
        self.assertEqual(cast["cost"], ["G", "2"])

    def test_903_9a_owner_may_leave_it_in_the_graveyard_and_is_asked_once(self):
        game = new_game()
        boss = put(game, 0, "boss")
        boss.card.commander = True
        run(game.carry_out([{"action": "destroy", "object": boss.id}]))
        asked, _ = run(game.settle(), "Leave")
        self.assertEqual(len(asked), 1)
        self.assertEqual(run(game.settle())[0], [])

    def test_903_9b_commander_may_replace_going_to_hand(self):
        for choice, zone in (("command zone", "command"), ("Leave", "hand")):
            game = new_game()
            boss = put(game, 0, "boss")
            boss.card.commander = True
            run(game.carry_out([{"action": "move", "object": boss.id, "to": "hand"}]), choice)
            # Player 0's own commander is already in the command zone.
            self.assertEqual(names(game, zone, 0).count("boss"), 2 if zone == "command" else 1)

    def test_903_10_twenty_one_combat_damage_from_one_commander(self):
        game = new_game()
        boss = put(game, 0, "boss")
        boss.card.commander = True
        hit = {"action": "damage", "player": 1, "source": boss.id, "amount": 20, "combat": True}
        run(game.carry_out([hit]))
        run(game.settle())
        self.assertFalse(game.state.players[1].lost)
        run(game.carry_out([{**hit, "amount": 1}]))
        run(game.settle())
        self.assertTrue(game.state.players[1].lost)


class StateBasedActionTest(unittest.TestCase):
    def test_damage_destroys_and_minus_toughness_does_not_destroy(self):
        game = new_game()
        hurt, shrunk = put(game, 0, "bear"), put(game, 0, "bear")
        shrunk.counters["-1/-1"] = 2
        run(game.carry_out([{"action": "damage", "object": hurt.id, "source": None, "amount": 2}]))
        run(game.settle())
        self.assertEqual(names(game, "graveyard", 0), ["bear", "bear"])
        self.assertEqual([e["action"] for e in game.log].count("destroy"), 1)

    def test_erased_result_does_not_repeat_forever(self):
        game = new_game("(defrule shield ?l <- (todo (action destroy)) => (retract ?l))")
        put(game, 0, "bear").damage = 5
        self.assertFalse(run(game.settle())[1])
        self.assertEqual(names(game, "battlefield"), ["bear"])

    def test_704_5j_legend_rule(self):
        game = new_game()
        bosses = [put(game, 0, "boss"), put(game, 0, "boss")]
        put(game, 1, "boss")
        asked, _ = run(game.settle(), f"#{bosses[1].id}")
        self.assertEqual(len(asked), 1)
        self.assertNotIn(bosses[0].id, game.state.objects)
        self.assertEqual(len(game.state.permanents()), 2)

    def test_704_5q_counters_cancel(self):
        game = new_game()
        bear = put(game, 0, "bear")
        bear.counters.update({"+1/+1": 3, "-1/-1": 1})
        run(game.settle())
        self.assertEqual(+bear.counters, {"+1/+1": 2})

    def test_player_at_zero_leaves_with_everything_they_own(self):
        game = new_game(players=3)
        put(game, 0, "bear"), put(game, 1, "bear")
        game.state.players[0].life = 0
        run(game.settle())
        self.assertEqual([o.card.owner for o in game.state.permanents()], [1])
        self.assertFalse(game.over)
        game.state.players[1].life = 0
        run(game.settle())
        self.assertTrue(game.over)
        self.assertEqual(game.winner, 2)

    def test_player_can_lose_while_their_other_choices_are_due(self):
        game = new_game(players=3)
        put(game, 0, "boss"), put(game, 0, "boss")
        put(game, 0, "boss", "graveyard").card.commander = True
        game.state.players[0].life = 0
        asked, _ = run(game.settle())
        self.assertEqual(asked, [])
        self.assertEqual(game.state.objects.keys(), {o.id for o in game.state.objects.values() if o.card.owner})

    def test_drawing_from_an_empty_library_loses(self):
        game = new_game()
        for id in list(game.state.library(0)):
            game.state.remove(game.state.objects[id])
        run(game.carry_out([{"action": "draw", "player": 0, "count": 1}]))
        run(game.settle())
        self.assertEqual(game.winner, 1)


class LayerTest(unittest.TestCase):
    def effect(self, game, timestamp, affects, **layers):
        game.board.post("effect", source=None, timestamp=timestamp, duration="turn", affects=affects,
                        operations={name.strip("_"): op for name, op in layers.items()})

    def pt(self, game, obj):
        game.nap()
        seen = game.look(obj)
        return seen["power"], seen["toughness"]

    def test_7b_set_applies_before_7c_bonus_whatever_the_timestamps(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.effect(game, 1, [bear.id], _7c={"power": 3, "toughness": 3})
        self.effect(game, 2, {"types": "Creature"}, _7b={"power": 1, "toughness": 1})
        self.assertEqual(self.pt(game, bear), (4, 4))

    def test_613_7_older_timestamp_first(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.effect(game, 9, [bear.id], _7b={"power": 9, "toughness": 9})
        self.effect(game, 5, [bear.id], _7b={"power": 5, "toughness": 5})
        self.assertEqual(self.pt(game, bear), (9, 9))

    def test_static_ability_lasts_while_its_source_does(self):
        game = new_game("""
            (defrule anthem
               (permanent (id ?p) (card idol) (timestamp ?t))
               =>
               (assert (effect (source ?p) (timestamp ?t) (duration source)
                               (affects types Creature controller you)
                               (operations layer 7c power 1 toughness 1))))""")
        idol, mine, theirs = put(game, 0, "idol"), put(game, 0, "bear"), put(game, 1, "bear")
        self.assertEqual(self.pt(game, mine), (3, 3))
        self.assertEqual(self.pt(game, theirs), (2, 2))
        idol.tapped = True  # the rule matches again, but must not add a second bonus
        self.assertEqual(self.pt(game, mine), (3, 3))
        run(game.carry_out([{"action": "destroy", "object": idol.id}]))
        self.assertEqual(self.pt(game, mine), (2, 2))

    def test_613_6_effect_keeps_applying_to_what_it_first_applied_to(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.effect(game, 1, {"types": "Creature"}, _4={"set-types": ["Artifact"]}, _7b={"power": 7, "toughness": 7})
        self.assertEqual(self.pt(game, bear), (7, 7))

    def test_unbuilt_layer_is_an_error(self):
        game = new_game()
        self.effect(game, 1, [put(game, 0, "bear").id], _1a={"copy": 1})
        with self.assertRaisesRegex(NotImplementedError, "1a"):
            game.nap()


class WholeGameTest(unittest.TestCase):
    def start(self, players=4, seed=1, **counts):
        game = Game([deck(**counts) for _ in range(players)], seed=seed)
        game.start()
        return game

    def test_setup(self):
        game = self.start()
        for p in range(4):
            self.assertEqual(game.state.players[p].life, 40)
            self.assertEqual(len(game.state.zone("hand", p)), 7)
            self.assertEqual(len(game.state.library(p)), 92)
            self.assertEqual(names(game, "command", p), ["boss"])

    def test_103_5_first_mulligan_is_free_then_one_card_goes_to_the_bottom(self):
        game = self.start(players=2)
        first = game.decision.player
        pick(game, "Mulligan"), pick(game, "Keep")
        self.assertEqual(game.decision.player, first)
        pick(game, "Mulligan")
        self.assertEqual(game.decision.kind, "bottom")
        game.answer(game.decision.id, 0)
        self.assertEqual(game.decision.kind, "mulligan")  # it decides once it has seen what is left
        self.assertEqual(len(game.state.zone("hand", first)), 6)
        self.assertEqual(len(game.state.library(first)), 93)
        pick(game, "Keep")
        self.assertEqual(game.state.turn, 1)

    def test_103_5_everyone_declares_before_anyone_draws_a_new_hand(self):
        game = self.start(players=2)
        first = game.decision.player
        hand = list(game.state.zone("hand", first))
        pick(game, "Mulligan")
        self.assertEqual(game.state.zone("hand", first), hand)
        pick(game, "Mulligan")
        self.assertNotEqual(game.state.zone("hand", first), hand)
        pick(game, "Mulligan"), pick(game, "Mulligan")
        self.assertEqual([len(game.state.zone("hand", p)) for p in (0, 1)], [7, 7])  # both have drawn before either puts one back
        self.assertEqual((game.decision.kind, game.decision.player), ("bottom", first))

    def test_103_5_no_more_mulligans_with_no_cards_left(self):
        game = self.start(players=2)
        first = game.decision.player
        pick(game, "Mulligan"), pick(game, "Keep")
        for taken in range(1, 8):
            pick(game, "Mulligan")
            for _ in range(taken):
                self.assertEqual(game.decision.kind, "bottom")
                game.answer(game.decision.id, 0)
        self.assertEqual(game.state.zone("hand", first), [])
        self.assertEqual([o.label for o in game.decision.options], ["Keep"])

    def test_the_watched_game_mulligans_a_hand_without_lands(self):
        for cards, expected in (({"bear": 99}, False), ({"forest": 50, "bear": 49}, True)):
            game = self.start(players=2, **cards)
            if expected:
                while not 2 <= names(game, "hand", game.decision.player).count("forest") <= 5:
                    pick(game, "Mulligan")
                    while game.decision.kind == "bottom":
                        game.answer(game.decision.id, 0)
            option = game.decision.options[Bot(game, game.decision.player).choose(game.decision)]
            self.assertEqual(option.data["keep"], expected)

    def test_everyone_draws_on_their_first_turn_with_four_players(self):
        game = self.start()
        keep_all(game)
        while game.state.step != "main-1":
            pick(game, "Pass")
        self.assertEqual(len(game.state.zone("hand", game.state.active)), 8)

    def test_one_land_a_turn_without_the_stack(self):
        game = self.start(players=2, forest=99)
        keep_all(game)
        while game.state.step != "main-1":
            pick(game, "Pass")
        pick(game, "Play Forest")
        self.assertEqual(names(game, "battlefield"), ["forest"])
        self.assertFalse(any("Play" in o.label for o in game.decision.options))

    def test_mana_empties_between_steps(self):
        game = self.start(players=2, forest=99)
        keep_all(game)
        while game.state.step != "main-1":
            pick(game, "Pass")
        pick(game, "Play Forest"), pick(game, "Tap Forest")
        self.assertEqual(game.state.players[game.state.active].pool, ["G"])
        pick(game, "Pass"), pick(game, "Pass")
        self.assertEqual(game.state.step, "begin-combat")
        self.assertEqual(game.state.players[game.state.active].pool, [])

    def test_discard_to_hand_size(self):
        game = self.start(bear=99)
        keep_all(game)
        active = game.state.active
        while game.decision.kind == "priority":
            pick(game, "Pass")
        self.assertEqual((game.decision.kind, game.decision.player), ("discard", active))
        game.answer(game.decision.id, 0)
        self.assertEqual(len(game.state.zone("graveyard", active)), 1)

    def test_bad_answers_are_refused_and_change_nothing(self):
        game = self.start()
        before = game.decision
        for decision_id, option in ((before.id + 1, 0), (before.id, 99), (before.id, -1)):
            with self.assertRaises(IllegalAnswer):
                game.answer(decision_id, option)
        self.assertIs(game.decision, before)

    def test_decisions_survive_json(self):
        game = self.start()
        self.assertEqual(json.loads(json.dumps(game.decision.to_json()))["kind"], "mulligan")

    def play_real_deck(self, seed, turns, choices=None):
        """Always takes the last option offered, unless given choices to replay."""
        deck_json = json.loads(REAL_DECK.read_text(encoding="utf-8"))
        game = Game([deck_json] * 4, seed=seed, unsupported="blank")
        game.start()
        while not game.over and game.state.turn <= turns:
            if choices is not None and len(game.choices) == len(choices):
                break
            pick_id = choices[len(game.choices)] if choices is not None else len(game.decision.options) - 1
            game.answer(game.decision.id, pick_id)
        return game

    def test_demo_player_copes_with_an_option_to_leave_things_alone(self):
        game = new_game()
        boss = put(game, 0, "boss")
        boss.card.commander = True
        decision = next(game.carry_out([{"action": "move", "object": boss.id, "to": "hand"}]))
        self.assertIn(Bot(game).choose(decision), (0, 1))

    def test_same_seed_and_choices_replay_the_same_game(self):
        first = self.play_real_deck(seed=5, turns=16)
        again = self.play_real_deck(seed=5, turns=99, choices=first.choices)
        self.assertIn("cast", [e["action"] for e in first.log])
        self.assertEqual(first.log, again.log)

    def test_no_card_is_lost_or_duplicated(self):
        game = self.play_real_deck(seed=3, turns=8)
        cards = [o.card.id for o in game.state.objects.values() if o.card]
        self.assertEqual(len(cards), 400)
        self.assertEqual(len(set(cards)), 400)
        zoned = [i for zone in game.state.zones.values() for i in zone]
        self.assertEqual(sorted(zoned), sorted(game.state.objects))


if __name__ == "__main__":
    unittest.main()
