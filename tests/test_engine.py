"""Scripted engine tests. Most name the Comprehensive Rules entry they cover."""
import json
import unittest
from pathlib import Path
from unittest import mock

import clips

from magic3.bot.player import Bot
from magic3.engine import rules as rules_module
from magic3.engine.combat import Attack
from magic3.engine.checks import commanders_to_return
from magic3.engine.game import Game, IllegalAnswer
from magic3.engine.layers import characteristics
from magic3.engine.mana import plan_payment
from magic3.engine.rules import OPEN, RULES, SENT, ClipsRules, _constructs
from magic3.engine.whiteboard import Whiteboard
from magic3.server.table import Table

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

    def test_every_sort_of_value_is_read_from_clips(self):
        board, *_ = self.run_rules("""(defrule e (turn) => (assert (note (name "Æther TRUE") (source "TRUE") (duration "nil")
            (data nil "nil" FALSE "two words" 4 0.5) (player -3) (timestamp 1.5))))""", ("turn", {}))
        self.assertEqual(repr(board.facts("note")[0].fields), repr({  # repr, because True == 1
            "name": "Æther TRUE", "source": True, "data": ["nil", "nil", False, "two words", 4, 0.5],
            "player": -3, "timestamp": 1.5}))

    def test_a_fact_shows_nothing_of_the_one_read_before(self):
        board, *_ = self.run_rules("""(defrule n (turn) => (assert (note (name full) (source 7) (data a b)))
                                                            (assert (note (name bare))))""", ("turn", {}))
        self.assertEqual([f.fields for f in board.facts("note")],
                         [{"name": "full", "source": 7, "data": ["a", "b"]}, {"name": "bare"}])

    def test_nil_keeps_its_address_in_clips(self):
        # Facts are read by comparing addresses with that of nil. CLIPS frees words nobody uses and gives their place to others.
        rules = "(defrule see (turn (number ?n)) => (assert (note (name (sym-cat word- ?n)))))"
        board, runner = Whiteboard(), ClipsRules(extra=rules)
        turn = board.post("turn", number=0)
        for n in range(300):
            board.change(turn, number=n)
            runner.run(board)
            self.assertEqual([f.fields for f in board.facts("note")], [{"name": f"word-{n}"}])
            self.assertEqual(runner._readers["note"][-1], runner._reader("note")[-1])
            board.clear("note")

    def test_effect_layers_are_decoded(self):
        board, *_ = self.run_rules("""(defrule e (turn) => (assert (effect (timestamp 4) (duration turn)
            (affects types Creature controller you) (operations layer 6 add-keywords flying reach
                                                                layer 7c power 1 toughness -1))))""", ("turn", {}))
        self.assertEqual(board.facts("effect")[0].fields, {
            "timestamp": 4, "duration": "turn", "affects": {"types": "Creature", "controller": "you"},
            "operations": {"6": {"add-keywords": ["flying", "reach"]}, "7c": {"power": 1, "toughness": -1}}})

    def remembered(self, runner, fact):
        """What the bridge remembers that CLIPS has for a fact, and what CLIPS has. With their order and types, as 1 == True."""
        _, copy, _, (_, fields) = runner._copies[fact.id]
        return repr(fields), repr(runner._decode(fact.kind, copy))

    def test_what_was_sent_is_remembered_as_clips_would_give_it_back(self):
        odd = [
            {}, {"action": "nil", "text": "nil", "name": "nil"}, {"action": "TRUE", "text": "FALSE", "reason": "TRUE"},
            {"name": "Two Words", "text": 'A "quoted" line\nand another', "reason": "", "action": "two words"},
            {"tap": True, "player": 0, "object": False, "count": -3, "amount": 1.5},
            {"cost": [2, "G/W", True, None], "mana": ["nil", "1"], "types": ["Two Words", "nil", "TRUE", None, 3, False]},
            {"cost": [], "counters": {}, "types": (), "adds": []}, {"types": ("Creature", "Artifact")},
            {"adds": [["G", "U"], ["C"], []]}, {"adds": [("G",)]}, {"counters": {"+1/+1": 2, "first strike": 1}},
            {"counters": {"a b": 1, "a-b": 2}}, {"line": 5}, {"line": "gen0"}, {"line": "nil"},
            {"types": [["Two Words", None], "x"]},  # CLIPS flattens this
        ]
        for kind in ("todo", "action"):
            board, runner = Whiteboard(), ClipsRules()
            known = runner._slots[kind]
            line = board.post(kind)
            for n, fields in enumerate(odd):
                fields = {name: value for name, value in reversed(fields.items()) if name in known}
                with self.subTest(kind=kind, fields=fields):
                    fact = board.post(kind, **fields)
                    board.change(line, **{**dict.fromkeys(line.fields), **fields})
                    if kind == "action":  # CLIPS has no two facts alike
                        board.change(fact, id=n)
                        board.change(line, id=-1)
                    runner._send(board)
                    for sent in (fact, line):
                        self.assertEqual(*self.remembered(runner, sent))

    def test_a_changed_effect_is_remembered_as_clips_would_give_it_back(self):
        board, runner, *_ = self.run_rules("""
            (defrule words (turn) => (assert (effect (timestamp 4) (affects types Creature controller "the host"))))
            (defrule numbers (turn) => (assert (effect (timestamp 5) (affects 7 8))))""", ("turn", {}))
        for effect in board.facts("effect"):
            board.change(effect, duration="turn")
            runner._send(board)
            self.assertEqual(*self.remembered(runner, effect))

    def test_what_a_rule_added_is_remembered_as_it_is(self):
        board, runner, *_ = self.run_rules("""
            (defrule a (turn) => (assert (todo (action draw) (player 0) (reason "two words") (types "two words" nil TRUE))))
            (defrule b ?l <- (todo (id ?id)) => (assert (proposal (line ?id))))
            (defrule c (turn) => (assert (effect (affects 3 4) (operations layer 6 add-keywords flying layer 7c power 1))))
            (defrule d (turn) => (assert (action (action mana) (adds GU C) (cost 2 G))))""", ("turn", {}))
        facts = [fact for kind in ("todo", "proposal", "effect", "action") for fact in board.facts(kind)]
        self.assertEqual(len(facts), 4)
        for fact in facts:
            self.assertEqual(*self.remembered(runner, fact))
        self.assertEqual(runner._copies[facts[1].id][3][1]["line"], facts[0].id)

    def test_what_is_remembered_is_right_throughout_a_real_game(self):
        decks = [json.loads((REAL_DECK.parent / f"{name}.json").read_text(encoding="utf-8"))
                 for name in ("apology-tour-deck", "shelob-fr", "fatass-creatures", "grix-dix")]
        seen, track = {True: 0, False: 0}, ClipsRules._track

        def checked(runner, fact, copy, sent=False):
            track(runner, fact, copy, sent)
            if fact.kind in OPEN:
                seen[sent] += 1
                self.assertEqual(*self.remembered(runner, fact))

        with mock.patch.object(ClipsRules, "_track", checked):
            table = Table(decks, 3, bots=4)
            while table.game.state.turn < 12 and table.step():
                pass
        self.assertGreater(min(seen.values()), 300)

    def test_what_is_remembered_does_not_follow_the_fact(self):
        board, runner, *_ = self.run_rules(
            "(defrule d (turn) => (assert (effect (affects 3) (operations layer 6 add-keywords flying))))", ("turn", {}))
        effect, = board.facts("effect")
        effect["affects"].append(4)
        effect["operations"]["6"]["add-keywords"].append("reach")
        self.assertEqual(*self.remembered(runner, effect))

    def test_edits_are_traced_to_the_rule_that_made_them(self):
        board, runner, edits = Whiteboard(), ClipsRules(extra="(defrule nosy (turn) => (assert (note (name hi))))"), []
        board.on_edit = lambda writer, verb, fact: edits.append((writer, verb, fact.kind))
        board.post("turn", number=1)
        runner.run(board)
        self.assertEqual(edits, [("engine", "add", "turn"), ("nosy", "add", "note")])

    def test_time_tags_are_where_we_read_them(self):
        # If this fails after an update of clipspy, games still work, but every open fact is read again after each rule.
        self.assertTrue(rules_module._time_tags_found())

    def test_every_later_edit_of_a_fact_is_read_back(self):
        board, runner, (turn, kept, line), _ = self.run_rules("""
            (defrule count (turn (number ?n)) ?l <- (todo (action draw) (amount ?m&~?n)) => (modify ?l (amount ?n)))
            (defrule stop (turn (number 9)) ?l <- (todo (action draw)) => (retract ?l))""",
            ("turn", {"number": 1}), ("todo", {"action": "tap", "object": 5}), ("todo", {"action": "draw", "amount": 0}))
        for number in (2, 1, 2):  # back to a value it had before
            board.change(turn, number=number)
            runner.run(board)
            self.assertEqual((line["amount"], kept.version), (number, 0))
        board.change(line, amount=7)  # by the engine, then by a rule in the same run
        runner.run(board)
        self.assertEqual(line["amount"], 2)
        board.change(turn, number=9)
        runner.run(board)
        self.assertEqual(board.facts("todo"), [kept])

    def test_facts_added_together_keep_the_order_clips_has_them_in(self):
        board, *_ = self.run_rules("""(defrule add (turn) => (bind ?first (assert (note (name a))))
            (assert (note (name b)) (todo (action tap)) (note (name c))) (modify ?first (name d)))""", ("turn", {}))
        self.assertEqual([n["name"] for n in board.facts("note")], ["d", "b", "c"])
        self.assertLess(board.facts("todo")[0].id, board.facts("note")[0].id)

    def test_a_proposal_moved_to_a_line_just_added_learns_its_whiteboard_id(self):
        # The proposal is read before the new line has an ID, and nothing in CLIPS changes it afterwards.
        board, runner, (turn, _), _ = self.run_rules("""
            (defrule suggest (turn (number 1)) (todo (id ?l) (action tap)) => (assert (proposal (line ?l) (rule r))))
            (defrule move (turn (number 2)) ?p <- (proposal (rule r)) =>
                (bind ?l (gensym*)) (assert (todo (id ?l) (action draw))) (modify ?p (line ?l) (rule moved)))
            (defrule other (turn (number 3)) => (assert (note (name x))))""",
            ("turn", {"number": 1}), ("todo", {"action": "tap"}))
        for number in (2, 3):
            board.change(turn, number=number)
            runner.run(board)
        self.assertEqual(board.facts("proposal")[0]["line"], board.facts("todo")[1].id)

    def test_two_clips_facts_that_read_the_same_are_both_followed(self):
        board, runner, (turn,), _ = self.run_rules("""
            (defrule add (turn (number 1)) => (assert (note (name same)) (note (name "same"))))
            (defrule first (turn (number 2)) ?n <- (note (name same)) => (modify ?n (name one)))
            (defrule second (turn (number 3)) ?n <- (note (name "same")) => (modify ?n (name two)))""", ("turn", {"number": 1}))
        self.assertEqual([n["name"] for n in board.facts("note")], ["same"])
        for number in (2, 3):
            board.change(turn, number=number)
            runner.run(board)
        self.assertEqual(sorted(n["name"] for n in board.facts("note")), ["one", "two"])

    def test_new_facts_are_found_when_the_last_known_one_is_changed_or_gone(self):
        board, runner, (turn,), _ = self.run_rules("""
            (defrule start (turn (number 1)) => (assert (note (name a)) (note (name b)) (note (name c))))
            (defrule change-last (turn (number 2)) ?n <- (note (name c)) => (assert (note (name d))) (modify ?n (name c2)))
            (defrule drop-last (turn (number 3)) ?n <- (note (name d)) => (assert (note (name e))) (retract ?n))
            (defrule drop-first (turn (number 4)) ?n <- (note (name a)) => (retract ?n) (assert (note (name f))))
            (defrule after (turn (number 5)) => (assert (note (name g))))""", ("turn", {"number": 1}))
        seen = [[n["name"] for n in board.facts("note")]]
        for number in (2, 3, 4):
            board.change(turn, number=number)
            runner.run(board)
            seen.append([n["name"] for n in board.facts("note")])
        board.erase(board.facts("note")[-1])  # by the engine
        board.change(turn, number=5)
        runner.run(board)
        seen.append([n["name"] for n in board.facts("note")])
        self.assertEqual([" ".join(names) for names in seen], ["a b c", "a b c2 d", "a b c2 e", "b c2 e f", "b c2 e g"])

    def test_lines_a_rule_adds_are_told_from_those_sent_in_the_same_run(self):
        board, runner, (turn, _), _ = self.run_rules("""
            (defrule more (turn (number ?n)) => (assert (todo (action draw) (count ?n))))""",
            ("turn", {"number": 1}), ("todo", {"action": "tap", "object": 1}))
        for number in (2, 3):
            board.change(turn, number=number)
            board.post("todo", action="tap", object=number)
            runner.run(board)
        self.assertEqual([line.get("object", line.get("count")) for line in board.facts("todo")], [1, 1, 2, 2, 3, 3])

    def test_a_fact_whose_reason_ended_goes_though_no_rule_fires(self):
        board, runner, (turn, event), _ = self.run_rules("""
            (defrule while (logical (turn (number ?n&:(< ?n 3)))) => (assert (note (name ?n))))
            (defrule see (happened (object ?o)) => (assert (note (data ?o))))""", ("turn", {"number": 1}), ("happened", {"object": 7}))
        self.assertEqual(len(board.facts("note")), 2)
        board.change(turn, number=3)
        self.assertTrue(runner.run(board))
        self.assertEqual([n.fields for n in board.facts("note")], [{"data": [7]}])
        self.assertFalse(runner.run(board))
        board.change(event, object=8)
        runner.run(board)
        self.assertEqual([n["data"] for n in board.facts("note")], [[7], [8]])

    def test_slots_are_where_we_read_them(self):
        # If this fails after an update of clipspy, games still work, but reading facts back is slower.
        self.assertIsNotNone(rules_module._slots_place())

    def test_reading_from_memory_gives_what_clips_gives_when_asked(self):
        facts = [("todo", {"action": "draw", "player": 0, "reason": "two words"}),
                 ("action", {"object": 7, "tap": True, "cost": ["2", "G/W"], "adds": [["G", "U"]]}), ("todo", {}), ("turn", {"number": 1})]
        board, runner, posted, _ = self.run_rules("""
            (defrule m (turn) ?l <- (todo (action draw)) => (modify ?l (action mill) (types a "nil" nil 1.5)))
            (defrule e (turn) => (assert (effect (affects types Creature) (operations layer 7c power 1)) (note (name "TRUE"))))""", *facts)
        open_facts = [fact for kind in OPEN for fact in board.facts(kind)]
        self.assertEqual(len(open_facts), 5)
        read = [runner._decode(fact.kind, runner._copies[fact.id][1]) for fact in open_facts]
        with mock.patch.object(rules_module, "_slots_place", lambda: None):
            asked = [runner._decode(fact.kind, runner._copies[fact.id][1]) for fact in open_facts]
        self.assertEqual(repr(read), repr(asked))

    def test_no_edit_by_a_rule_is_missed_throughout_a_real_game(self):
        decks = [json.loads((REAL_DECK.parent / f"{name}.json").read_text(encoding="utf-8"))
                 for name in ("apology-tour-deck", "shelob-fr", "fatass-creatures", "grix-dix")]
        seen, wrong, run = set(), [], ClipsRules.run

        def checked(runner, board):
            result = run(runner, board)
            if list(runner._open) != [id for id, (*_, read) in runner._copies.items() if read]:
                wrong.append("the open facts are not those in _copies")
            for kind in OPEN:
                in_clips = {repr(runner._decode(kind, copy)) for copy in runner._templates[kind].facts()}
                if in_clips != {repr(read[1]) for fact, _, _, read in runner._copies.values() if fact.kind == kind}:
                    wrong.append(kind)
                seen.update([kind] if in_clips else [])
            return result

        with mock.patch.object(ClipsRules, "run", checked):
            table = Table(decks, 3, bots=4)
            while table.game.state.turn < 8 and table.step():
                pass
        self.assertEqual(wrong, [])
        self.assertGreater(len(seen), 4)

    def test_what_rules_add_is_seen_though_the_last_fact_sent_has_gone(self):
        board, runner = Whiteboard(), ClipsRules(extra="""
            (defrule swap ?a <- (action (action old)) => (retract ?a) (assert (action (action new)) (note (name swapped))))
            (defrule alone (turn) (not (choosing)) => (assert (note (name alone))))""")
        board.post("turn", number=1)
        choosing = board.post("choosing", player=0)
        runner.run(board)
        self.assertEqual(board.facts("note"), [])
        board.erase(choosing)  # the engine takes away the last one, and sends nothing new
        runner.run(board)
        self.assertEqual([note["name"] for note in board.facts("note")], ["alone"])
        for _ in range(2):
            board.clear("note")
            board.clear("action")
            board.post("action", action="old")  # a rule takes this one away
            runner.run(board)
            self.assertEqual([fact["action"] for fact in board.facts("action")], ["new"])
            self.assertEqual([note["name"] for note in board.facts("note")], ["swapped"])

    def test_what_rules_add_is_posted_by_kind_then_age_though_they_change_the_last_fact(self):
        board, runner = Whiteboard(), ClipsRules(extra="""
            (defrule mixed ?a <- (action (action old) (player ?n)) =>
                (assert (note (name a) (player ?n)) (action (action b) (player ?n)) (note (name c) (player ?n)))
                (modify ?a (action changed)) (assert (action (action d) (player ?n))))""")
        for n in range(3):
            board.post("action", action="old", player=n)
            runner.run(board)
            added = sorted([*board.facts("action"), *board.facts("note")], key=lambda fact: fact.id)
            self.assertEqual([fact.get("action") or fact["name"] for fact in added if fact["player"] == n], ["changed", "b", "d", "a", "c"])

    def test_two_facts_in_clips_that_are_one_to_the_engine_stay_until_both_have_gone(self):
        for first, second in (("stringp", "symbolp"), ("symbolp", "stringp")):
            with self.subTest(first=first):
                board, runner = Whiteboard(), ClipsRules(extra=f"""
                    (defrule add (turn) => (assert (note (name same)) (note (name "same"))))
                    (defrule less (choosing) ?n <- (note (name ?name)) (test ({first} ?name)) => (retract ?n))
                    (defrule least (target) ?n <- (note (name ?name)) (test ({second} ?name)) => (retract ?n))""")
                board.post("turn", number=1)
                runner.run(board)
                self.assertEqual(len(board.facts("note")), 1)
                board.post("choosing", player=0)
                runner.run(board)
                self.assertEqual([note["name"] for note in board.facts("note")], ["same"])
                board.post("target", object=1)
                runner.run(board)
                self.assertEqual(board.facts("note"), [])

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

    def send_and_read(self, runner, kind, **fields):
        """What CLIPS has for a new fact with these fields, which is then taken away again."""
        board = Whiteboard()
        fact = board.post(kind, **fields)
        runner._send(board)
        sent = dict(runner._copies[fact.id][1])
        board.erase(fact)
        runner._send(board)
        return sent

    def check_words_last(self, runner):
        def words(n):
            return {"action": f"act-{n}", "name": f"Name {n}", "types": [f"type-{n}", "Creature"]}

        for _ in range(3):
            for n in range(40):
                sent = self.send_and_read(runner, "todo", **words(n))
                self.assertEqual({name: list(v) if name == "types" else v for name, v in sent.items() if name in words(n)}, words(n))
            # CLIPS frees the words nobody uses, and puts these in their place.
            for n in range(500):
                runner._env.assert_string(f'(todo (action other-{n}) (name "Other {n}"))').retract()

    def test_words_sent_before_are_still_right_after_clips_cleans_up(self):
        self.check_words_last(ClipsRules())

    def test_words_are_right_in_the_next_game_with_the_same_environment(self):
        runner = ClipsRules()
        self.check_words_last(runner)
        env = runner._env
        del runner
        runner = ClipsRules()
        self.assertIs(runner._env, env)
        self.check_words_last(runner)

    def test_words_are_right_after_the_remembered_ones_are_forgotten(self):
        runner = ClipsRules()
        with mock.patch.object(rules_module._Values, "LIMIT", 7):
            self.check_words_last(runner)
            values = runner._writer("todo").values
            self.assertLessEqual(len(values._symbols) + len(values._texts), 7)
        self.check_words_last(runner)

    def check_repeated_facts_last(self, runner):
        """Sends the same few actions again and again, while CLIPS frees whatever nothing in it uses and puts other values there."""
        for _ in range(3):
            for n in range(12):
                fields = {"action": f"act-{n}", "object": 70_000 + n, "mana-value": n + .5, "tap": True,
                          "cost": [f"cost-{n}", 80_000 + n], "types": [], "adds": [[f"G{n}", "U"]]}
                for _ in range(2):
                    board = Whiteboard()
                    fact = board.post("action", **fields)
                    runner._send(board)
                    self.assertEqual(*self.remembered(runner, fact))
                    sent = dict(runner._copies[fact.id][1])
                    self.assertEqual({name: sent[name] for name in fields},
                                     {**fields, "tap": "TRUE", "cost": tuple(fields["cost"]), "types": (), "adds": (f"G{n}U",)})
                    board.erase(fact)
                    runner._send(board)
            for n in range(300):
                runner._env.assert_string(f"(action (object {90_000 + n}) (mana-value {n}.25) (cost other-{n} {95_000 + n}))").retract()
            runner._env.run()

    def test_a_fact_sent_again_is_right_after_clips_cleans_up(self):
        runner = ClipsRules()
        self.check_repeated_facts_last(runner)
        env = runner._env
        del runner
        runner = ClipsRules()  # the next game
        self.assertIs(runner._env, env)
        self.check_repeated_facts_last(runner)

    def test_a_fact_sent_again_is_right_after_those_kept_are_forgotten(self):
        runner = ClipsRules()
        runner._writer("action")._ready.clear()  # from other tests
        with mock.patch.object(rules_module._Writer, "LIMIT", 5):
            self.check_repeated_facts_last(runner)
            self.assertLessEqual(len(runner._writer("action")._ready), 5)
        with mock.patch.object(rules_module._Values, "LIMIT", 7):  # the words are forgotten, but not the facts that use them
            self.check_repeated_facts_last(runner)

    def test_clips_makes_its_own_copy_of_a_list_we_keep(self):
        # It frees the list of a fact that is gone, which must not be our memory.
        board, runner = Whiteboard(), ClipsRules()
        runner._writer("action")._ready.clear()  # from other tests
        for n in range(2):
            fact = board.post("action", cost=["a", "b"])
            runner._send(board)
            (_, _, memories), = runner._writer("action")._ready.values()
            ours, = [int(rules_module.FFI.cast("uintptr_t", memory)) for memory in memories if memory is not None]
            value = rules_module.FFI.new("CLIPSValue *")
            rules_module.READ_SLOT(runner._copies[fact.id][1]._fact, b"cost", value)
            self.assertNotEqual(int(rules_module.FFI.cast("uintptr_t", value.multifieldValue)), ours)
            board.erase(fact)
            runner._send(board)

    def test_facts_that_python_finds_equal_are_still_sent_apart(self):
        runner = ClipsRules()
        for _ in range(2):
            for value in (1, True, 1.0, "1", 0, False, None):
                sent = self.send_and_read(runner, "action", object=value, cost=[value])
                expected = {True: "TRUE", False: "FALSE"}[value] if type(value) is bool else "nil" if value is None else value
                for found in (sent["object"], *sent["cost"]):
                    self.assertEqual((found, isinstance(found, str), isinstance(found, float)),
                                     (expected, isinstance(expected, str), isinstance(expected, float)))

    def test_a_fact_whose_list_was_edited_is_sent_as_it_is_now(self):
        runner, cost = ClipsRules(), ["a"]
        for expected in (("a",), ("a", "b"), ("a", "b", "b")):
            self.assertEqual(self.send_and_read(runner, "action", cost=cost)["cost"], expected)
            cost.append("b")

    def test_a_refused_fact_that_comes_back_is_refused_again(self):
        runner = ClipsRules()
        plain = self.send_and_read(runner, "action", action="tap")
        for _ in range(3):
            with self.assertRaises(IndexError):
                self.send_and_read(runner, "action", action="tap", player=1, object=[1, 2])
            self.assertEqual(self.send_and_read(runner, "action", action="tap"), plain)

    def test_every_change_of_a_fact_rules_only_read_reaches_clips(self):
        board, runner, types = Whiteboard(), ClipsRules(), ["a"]
        fact = board.post("permanent", controller=1, types=types)
        runner._send(board)
        for value in (2, 1, True, 1.0, 1, None, "x", "x", None, 1):
            types.append("b")  # an edit in place
            board.change(fact, controller=value)
            runner._send(board)
            sent = dict(runner._copies[fact.id][1])
            self.assertEqual(sent, dict(runner._templates["permanent"].assert_fact(**runner._encode(fact))))
            self.assertEqual(repr(sent["controller"]), "'nil'" if value is None else "'TRUE'" if value is True else repr(value))
            self.assertEqual(len(sent["types"]), len(types))
        board.erase(fact)
        runner._send(board)
        self.assertEqual(runner._sent, {})

    def test_the_engine_can_undo_what_a_rule_changed(self):
        board, runner, (turn, offer), _ = self.run_rules("""
            (defrule dearer (turn (number ?n)) ?a <- (action (object 5) (exile nil)) => (modify ?a (exile ?n) (speed slow)))""",
            ("turn", {"number": 1}), ("action", {"action": "cast", "object": 5}))
        for number in (2, 3):
            self.assertEqual(offer["speed"], "slow")
            board.change(offer, speed=None, exile=None)
            board.change(turn, number=number)
            runner.run(board)
            self.assertEqual(offer["exile"], number)
            self.assertEqual(*self.remembered(runner, offer))

    def test_a_word_and_the_same_text_stay_apart(self):
        runner = ClipsRules()
        for _ in range(2):
            sent = self.send_and_read(runner, "todo", action="flying", name="flying")
            self.assertEqual([type(sent["action"]), type(sent["name"])], [rules_module.SYMBOL, str])
            sent = self.send_and_read(runner, "todo", name="reach", action="reach")
            self.assertEqual([type(sent["action"]), type(sent["name"])], [rules_module.SYMBOL, str])

    def test_a_refused_fact_leaves_nothing_behind(self):
        runner = ClipsRules()
        plain = self.send_and_read(runner, "todo", action="tap")
        for bad, error in (([1, 2], IndexError), (2 ** 70, OverflowError), ("\ud800", UnicodeEncodeError)):
            for _ in range(2):
                with self.subTest(bad=bad):
                    with self.assertRaises(error):
                        self.send_and_read(runner, "todo", player=1, reason="left over", object=bad)
                    self.assertEqual(self.send_and_read(runner, "todo", action="tap"), plain)

    def test_a_new_fact_has_every_slot_it_would_have_if_all_were_sent(self):
        runner = ClipsRules()
        for kind in sorted(SENT):
            with self.subTest(kind):
                board = Whiteboard()
                fact = board.post(kind)
                runner._send(board)
                sent = dict(runner._copies[fact.id][1])
                board.erase(fact)
                runner._send(board)
                whole = dict(runner._templates[kind].assert_fact(**runner._encode(fact)))
                self.assertEqual(sent, whole)
                self.assertEqual({k: type(v) for k, v in sent.items()}, {k: type(v) for k, v in whole.items()})

    def test_every_edit_between_runs_reaches_clips(self):
        board, runner = Whiteboard(), ClipsRules()

        def shares():
            runner.run(board)
            return [(fact["object"], fact["share"]) for fact in runner._templates["target"].facts()]

        first, second = board.post("target", object=0, share=40), board.post("target", object=1, share=40)
        board.change(first, share=39)  # before it was ever sent
        board.erase(second)
        self.assertEqual(shares(), [(0, 39)])
        board.change(first, share=38)
        board.change(first, share=None)
        third = board.post("target", object=2, share=40)
        self.assertEqual(shares(), [(0, "nil"), (2, 40)])
        board.change(third, share=1)
        board.erase(third)
        self.assertEqual(shares(), [(0, "nil")])
        board.clear("target")
        self.assertEqual(shares(), [])
        self.assertEqual(board.touched, {})  # nothing is kept once it has been sent

    def test_the_engine_can_change_a_line_a_rule_added_or_changed(self):
        board, runner, (turn,), _ = self.run_rules(
            """(defrule add (turn (number 1)) => (assert (todo (action draw) (player 0) (count 1))))
               (defrule more ?l <- (todo (action draw) (count 5)) => (modify ?l (count 6) (reason "more")))""", ("turn", {"number": 1}))
        line, = board.facts("todo")
        board.change(line, count=5)
        runner.run(board)
        self.assertEqual(line.fields, {"action": "draw", "player": 0, "count": 6, "reason": "more"})
        board.change(line, reason=None, count=7)
        runner.run(board)
        copy, = runner._templates["todo"].facts()
        self.assertEqual((copy["count"], copy["reason"]), (7, "nil"))

    def test_facts_are_sent_in_the_same_order_however_they_were_edited(self):
        rules = """(defrule see-target (target (object ?n) (share ?)) => (assert (note (name target) (data ?n))))
                   (defrule see-turn (turn (number ?n)) => (assert (note (name turn) (data ?n))))
                   (defrule see-event (happened (object ?n)) => (assert (note (name event) (data ?n))))"""
        board, runner = Whiteboard(), ClipsRules(extra=rules)

        def seen():
            board.clear("note")
            runner.run(board)
            return [(note["name"], *note["data"]) for note in board.facts("note")]

        # Of rules that match equally well, CLIPS fires the one whose fact came last.
        event, turn = board.post("happened", object=7), board.post("turn", number=3)
        targets = [board.post("target", object=n, share=4) for n in range(3)]
        self.assertEqual(seen(), [("event", 7), ("turn", 3), ("target", 2), ("target", 1), ("target", 0)])
        for fact, field in [(event, "nth"), (targets[2], "share"), (turn, "step"), (targets[0], "share")]:
            board.change(fact, **{field: 1})
        self.assertEqual(seen(), [("event", 7), ("turn", 3), ("target", 2), ("target", 0)])

    def test_a_fact_clips_refused_does_not_hide_the_others(self):
        board, runner = Whiteboard(), ClipsRules()
        wrong, _ = board.post("player", id=0, tpyo=1), board.post("turn", number=1)
        with self.assertRaisesRegex(ValueError, "no slot for tpyo"):
            runner.run(board)
        board.erase(wrong)
        runner.run(board)
        self.assertEqual([fact["number"] for fact in runner._templates["turn"].facts()], [1])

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

    def test_a_rule_clips_cannot_read_is_refused_with_its_error(self):
        for rule in ("(defrule broken (turn (number (+ 1 2))) => (assert (note (name a))))",
                     "(defrule broken (turn) => (assert (note (nothing a))))",
                     "(defrule broken (turn) => (no-such-function))"):
            env = clips.Environment()
            for construct in _constructs((RULES / "1-facts.clp").read_text(encoding="utf-8")):
                env.build(construct)
            with self.assertRaises(clips.CLIPSError) as plain:
                env.build(rule)
            for _ in range(2):  # a refusal is never remembered as a success
                with self.assertRaises(clips.CLIPSError) as ours:
                    ClipsRules(extra=rule)
                self.assertIn("broken", str(ours.exception))
                self.assertEqual((str(ours.exception), ours.exception.code), (str(plain.exception), plain.exception.code))

    def test_rules_are_loaded_in_order_and_errors_are_collected_afterwards(self):
        runner = ClipsRules(extra="(defrule zebra (turn) =>)\n(defrule apple (turn) =>)")
        self.assertEqual([rule.name for rule in runner._env.rules()][-2:], ["zebra", "apple"])
        with self.assertRaises(clips.CLIPSError):
            runner._env.build("(defrule broken (turn (number (+ 1 2))) =>)")
        with self.assertRaisesRegex(RuntimeError, "broken"):
            runner._check()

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


class PictureTest(unittest.TestCase):
    """The picture isn't drawn again when nothing it shows can have changed. These are the times it must be."""

    NOTICE = """
        (defrule notice
           (permanent (card bear) (power ?n))
           =>
           (assert (note (name saw) (data ?n))))"""

    def noted(self, game):
        return [fact["data"] for fact in game.board.facts("note") if fact["name"] == "saw"]

    def test_rules_see_an_effect_that_a_rule_changed_in_the_same_nap(self):
        game = new_game(self.NOTICE + """
            (defrule grow
               (player (id 0) (life 40))
               (permanent (id ?p) (card bear))
               =>
               (assert (effect (source ?p) (timestamp 1) (duration turn) (affects ?p) (operations layer 7c power 5))))
            (defrule grow-more
               (player (id 0) (life 39))
               ?e <- (effect (operations layer 7c power 5))
               =>
               (modify ?e (operations layer 7c power 10)))""")
        put(game, 0, "bear")
        game.nap()
        game.state.players[0].life = 39
        game.nap()
        self.assertEqual(self.noted(game), [[2], [7], [12]])

    def test_rules_see_what_a_note_changes_in_the_same_nap(self):
        game = new_game("""
            (defrule every
               (player (id 0))
               =>
               (assert (note (name every-creature-type) (player 0))))
            (defrule goblin-card
               (zone-card (id ?c) (subtypes $? Goblin $?))
               =>
               (assert (note (name saw) (data ?c))))""")
        bear = put(game, 0, "bear", "graveyard")
        game.nap()
        self.assertEqual(self.noted(game), [[bear.id]])

    def test_rules_see_what_a_line_they_added_would_put_onto_the_battlefield(self):
        game = new_game("""
            (defrule reanimate
               (todo (action gain-life))
               (zone-card (id ?c) (card bear))
               =>
               (assert (todo (action move) (object ?c) (to battlefield))))
            (defrule arriving
               (entering (object ?c))
               =>
               (assert (note (name saw) (data ?c))))""")
        bear = put(game, 0, "bear", "graveyard")
        run(game.carry_out([{"action": "gain-life", "player": 0, "amount": 1}]))
        self.assertEqual(self.noted(game), [[bear.id]])

    def test_what_has_died_is_shown_only_until_rules_have_reacted(self):
        game = new_game()
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        self.assertEqual(game.board.facts("permanent"), [])

    def test_an_offer_can_set_off_an_effect_that_rules_then_see(self):
        game = new_game(self.NOTICE + """
            (defrule threaten
               (action (action play-land))
               (permanent (id ?p) (card bear))
               =>
               (assert (effect (source ?p) (timestamp 1) (duration turn) (affects ?p) (operations layer 7c power 5))))""")
        put(game, 0, "bear")
        put(game, 0, "forest", "hand")
        game.state.step = "main-1"
        game.available_actions(0)
        self.assertEqual(self.noted(game), [[2], [7]])

    def test_offers_follow_what_changed_since_the_last_ones(self):
        game = new_game("""
            (defrule only-if-rich
               ?a <- (action (action play-land) (player ?p))
               (player (id ?p) (life ?n&:(< ?n 40)))
               =>
               (retract ?a))""")
        put(game, 0, "forest", "hand")
        game.state.step = "main-1"
        self.assertEqual([a["action"] for a in game.available_actions(0)], ["play-land"])
        game.state.players[0].life = 39  # by hand, so nothing but the next offer can notice
        self.assertEqual(game.available_actions(0), [])

    def permanent_shown(self, game, obj):
        """The fact for a permanent after a redraw, having checked it against a picture made from nothing."""
        game._draw_picture()
        fact, = [fact for fact in game.board.facts("permanent") if fact["id"] == obj.id]
        self.assertEqual(fact.fields, game.picture_of(obj, characteristics(game.state, game.board.facts("effect"))[obj.id]))
        return fact

    def test_a_permanents_picture_follows_all_that_it_shows(self):
        game = new_game()
        bear = put(game, 0, "bear")
        version = self.permanent_shown(game, bear).version
        self.assertEqual(self.permanent_shown(game, bear).version, version)
        for field, shown, value in [
                ("tapped", "tapped", True), ("controller", "controller", 1), ("level", "level", 2), ("host", "attached-to", {"object": 99}),
                ("protector", "protector", 1), ("color", "chosen-color", "R"), ("kind", "chosen-type", "Goblin"), ("value", "chosen-value", 3),
                ("sector", "sector", "alpha"), ("prepared", "prepared", 50), ("cast", "paid", {"paid": ["kicker"]})]:
            with self.subTest(field):
                before, old = self.permanent_shown(game, bear).get(shown), getattr(bear, field)
                setattr(bear, field, value)
                self.assertNotEqual(self.permanent_shown(game, bear).get(shown), before)
                setattr(bear, field, old)
                self.assertEqual(self.permanent_shown(game, bear).get(shown), before)

    def test_a_permanents_picture_follows_what_is_changed_in_place(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.permanent_shown(game, bear)
        for many in (1, 2, 0):
            version = self.permanent_shown(game, bear).version
            bear.counters["charge"] = many
            self.assertEqual(self.permanent_shown(game, bear)["counters"], {"charge": many})
            self.assertEqual(self.permanent_shown(game, bear).version, version + 1)  # or CLIPS wouldn't be told
        for x in (1, 2):
            bear.cast["x"] = x
            self.assertEqual(self.permanent_shown(game, bear)["x"], x)
        bear.granted.append("haste")
        self.assertEqual(self.permanent_shown(game, bear)["keywords"], ["haste"])

    def test_a_permanents_picture_follows_combat(self):
        game = new_game()
        bear, blocker = put(game, 0, "bear"), put(game, 1, "bear")
        self.assertIsNone(self.permanent_shown(game, bear)["attacking"])
        game.state.attacks = {bear.id: Attack(1)}
        self.assertEqual(self.permanent_shown(game, bear)["attacking"], 1)
        game.state.attacks[bear.id].blockers.append(blocker.id)
        self.assertEqual(self.permanent_shown(game, blocker)["blocks"], [bear.id])
        game.state.out_of_combat.add(bear.id)
        self.assertIsNone(self.permanent_shown(game, bear)["attacking"])
        self.assertEqual(self.permanent_shown(game, blocker)["blocks"], [])
        game.state.attacks = {}
        self.assertIsNone(self.permanent_shown(game, blocker)["blocking"])

    def test_a_permanents_picture_follows_what_it_was_cast_with(self):
        game = new_game()
        bear = put(game, 0, "bear")
        bear.cast = {"x": 0}
        for x in (1, 2):
            bear.cast["x"] = x
            self.assertEqual(self.permanent_shown(game, bear)["x"], x)

    def test_the_picture_of_a_player_follows_all_that_it_shows(self):
        game = new_game()
        player, other = game.state.players

        def shown():
            game._draw_picture()
            fact, = [fact for fact in game.board.facts("player") if fact["id"] == 0]
            return fact
        version = shown().version
        self.assertEqual(shown().version, version)
        for field in ("life", "poison", "experience", "rad", "speed", "spells"):
            with self.subTest(field):
                setattr(player, field, 7)
                self.assertEqual(shown()[field], 7)
        for dungeon in ("one", "two"):  # in place
            player.completed.append(dungeon)
            self.assertEqual(shown()["completed"], player.completed)
        for field in ("initiative", "monarch"):
            for holder in (0, 1, None):
                setattr(game.state, field, holder)
                self.assertEqual(shown()[field], holder == 0)
        for zone in ("hand", "library"):
            before = shown()[zone]
            card = put(game, 0, "bear", zone)
            self.assertEqual(shown()[zone], before + 1)
            game.state.remove(card)
            self.assertEqual(shown()[zone], before)
        other.lost = True
        shown()
        self.assertEqual([fact["id"] for fact in game.board.facts("player")], [0])

    def test_a_permanent_shown_as_it_was_leaves_the_others_shown(self):
        game = new_game()
        bear, other = put(game, 0, "bear"), put(game, 1, "bear")
        self.permanent_shown(game, bear)
        gone = {**game.picture_of(bear), "left": True}
        game.state.remove(bear)
        for departed in ({bear.id: gone}, {}, {bear.id: gone}, {}):  # with nothing else changing
            game.departed = departed
            game._draw_picture()
            self.assertEqual({fact["id"]: fact["left"] for fact in game.board.facts("permanent")}, {other.id: False, **{id: True for id in departed}})

    def test_a_permanent_that_phases_out_is_drawn_again_as_it_comes_back(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.permanent_shown(game, bear)
        game.state.phase(bear, "phased-out")
        game._draw_picture()
        self.assertEqual(game.board.facts("permanent"), [])
        bear.color = "G"
        game.state.phase(bear, "battlefield")
        self.assertEqual(self.permanent_shown(game, bear)["chosen-color"], "G")

    def test_a_permanent_shown_as_it_was_is_shown_as_it_is_again(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.permanent_shown(game, bear)
        game.departed = {bear.id: {**game.picture_of(bear), "left": True}}
        game._draw_picture()
        self.assertEqual([fact["left"] for fact in game.board.facts("permanent")], [True])
        game.departed = {}
        self.assertFalse(self.permanent_shown(game, bear)["left"])

    def test_a_new_controller_has_not_had_it_since_their_turn_began(self):
        game = new_game()
        bear = put(game, 0, "bear")
        self.permanent_shown(game, bear)
        bear.ready = True
        bear.tapped = True
        self.permanent_shown(game, bear)
        self.assertTrue(bear.ready)
        bear.controller = 1
        self.permanent_shown(game, bear)
        self.assertFalse(bear.ready)
    def test_rules_see_what_a_line_that_follows_another_would_bury(self):
        game = new_game("""
            (defrule buried
               (todo (id ?line) (action move))
               (burying (line ?line) (object ?o))
               =>
               (assert (note (name saw) (data ?o))))""")
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        self.assertEqual(self.noted(game), [[bear.id]])

    def test_rules_see_an_effect_that_a_resolving_ability_made_before_its_lines_happen(self):
        game = new_game("""
            (defrule resolves
               (resolving (ability grow))
               (permanent (id ?p) (card bear))
               =>
               (assert (effect (source ?p) (timestamp 1) (duration turn) (affects ?p) (operations layer 7c power 5)))
               (assert (todo (action gain-life) (player 0) (amount 1))))
            (defrule notice
               (todo (action gain-life))
               (permanent (card bear) (power ?n))
               =>
               (assert (note (name saw) (data ?n))))""")
        put(game, 0, "bear")
        run(game.follow_rules({"ability": "grow", "controller": 0}))
        self.assertEqual(self.noted(game), [[2], [7]])

    def test_what_a_resolving_ability_is_about_is_gone_before_its_lines_happen(self):
        game = new_game("""
            (defrule resolves
               (resolving (ability mourn) (about ?p))
               (permanent (id ?p) (left TRUE))
               =>
               (assert (todo (action gain-life) (player 0) (amount 1))))
            (defrule notice
               (todo (action gain-life))
               (not (permanent (left TRUE)))
               =>
               (assert (note (name saw) (data gone))))""")
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        run(game.follow_rules({"ability": "mourn", "controller": 0, "about": bear.id}))
        self.assertEqual(self.noted(game), [["gone"]])

    def test_a_source_of_damage_that_has_gone_is_shown_though_nothing_else_changed(self):  # rule 113.7a
        game = new_game("""
            (defrule notice
               (todo (action damage) (source ?s))
               (permanent (id ?s) (power ?n))
               =>
               (assert (note (name saw) (data ?n))))""")
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        run(game.carry_out([{"action": "damage", "source": bear.id, "player": 1, "amount": 2}], drawn=True))
        self.assertEqual(self.noted(game), [[2]])

    def test_rules_see_what_happened_along_with_mana(self):
        game = new_game("""
            (defrule notice
               (happened (action gain-life))
               (player (id 0) (life ?n))
               =>
               (assert (note (name saw) (data ?n))))""")
        run(game.carry_out([{"action": "add-mana", "player": 0, "mana": ["G"]}, {"action": "gain-life", "player": 0, "amount": 1}]))
        self.assertEqual(self.noted(game), [[41]])

    def test_the_picture_is_right_after_every_nap_of_a_real_game(self):
        decks = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(REAL_DECK.parent.glob("*.json"))[:4]]
        game, checked = Game(decks, seed=3, unsupported="uncastable"), 0

        def check(method):
            def checking(*args, **kwargs):
                nonlocal checked
                method(*args, **kwargs)
                shown = {key: (fact.id, fact.version) for key, fact in game._picture.items()}
                game._draw_picture()
                self.assertEqual({key: (fact.id, fact.version) for key, fact in game._picture.items()}, shown)
                self.assertFalse(game.rules.run(game.board))
                checked += 1
            return checking
        game.nap, game._react = check(game.nap), check(game._react)
        bots = [Bot(game, p) for p in range(4)]
        game.start()
        while game.state.turn < 9:
            game.answer(game.decision.id, bots[game.decision.player].choose(game.decision))
        self.assertGreater(checked, 200)

    def test_nothing_had_changed_when_a_real_game_says_so(self):
        decks = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(REAL_DECK.parent.glob("*.json"))[:4]]
        game, checked = Game(decks, seed=3, unsupported="uncastable"), 0
        nap, follow_rules = game.nap, game.follow_rules

        def check():
            nonlocal checked
            shown = game.board.versions(but=None)
            game._draw_picture()
            self.assertEqual(game.board.versions(but=None), shown)
            checked += 1

        def checked_nap(drawn=False):
            if drawn:
                check()
            nap(drawn)

        def checked_follow_rules(about, drawn=False):
            if drawn:
                check()
            return follow_rules(about, drawn)
        game.nap, game.follow_rules = checked_nap, checked_follow_rules
        bots = [Bot(game, p) for p in range(4)]
        game.start()
        while game.state.turn < 9:
            game.answer(game.decision.id, bots[game.decision.player].choose(game.decision))
        self.assertGreater(checked, 200)

    def test_511_3_nothing_attacks_any_more_as_the_second_main_phase_begins(self):
        game = new_game("""
            (defrule notice
               (happened (action begin-step) (step ?step))
               (turn (step ?now))
               (permanent (card bear) (attacking ?whom))
               =>
               (assert (note (name saw) (data ?step ?now ?whom))))""")
        put(game, 0, "bear")
        game.state.steps = ["begin-combat", "declare-attackers", "end-combat", "main-2"]
        run(game._play_steps(), "Pass", "Pass", "attacks")
        self.assertEqual(self.noted(game), [["begin-combat", "begin-combat", "nil"], ["declare-attackers", "declare-attackers", "nil"],
                                            ["end-combat", "end-combat", 1], ["main-2", "main-2", "nil"]])

    def test_514_3a_cleanup_repeats_with_the_picture_right(self):
        game = new_game("""
            (defrule once
               (happened (action begin-step) (step cleanup))
               =>
               (assert (trigger-pending (ability test) (controller 0))))
            (defrule notice
               (todo (id ?line) (action end-turn))
               (turn (priority ?who))
               =>
               (assert (note (name saw) (data ?line ?who))))""")
        game.state.steps = ["cleanup"]
        run(game._play_steps())
        self.assertEqual([who for _, who in self.noted(game)], ["nil", "nil"])

    def test_rules_see_each_land_tapped_as_the_next_one_pays(self):
        game = new_game("""
            (defrule notice
               (todo (id ?line) (action tap))
               =>
               (assert (note (name saw) (data ?line (length$ (find-all-facts ((?f permanent)) ?f:tapped))))))""")
        for _ in range(2):
            put(game, 0, "forest")
        put(game, 0, "bear", "hand")
        game.state.step, game.state.steps = "main-1", []
        run(game.priority(), "Cast Bear")
        self.assertEqual([tapped for _, tapped in self.noted(game)], [0, 1])

    def test_601_2_rules_see_the_targets_of_a_spell_as_the_first_land_pays(self):
        game = new_game("""
            (deffacts aims (needs-target (card boss)))
            (defrule aim
               (picking (id ?id) (card boss))
               (player (id ?p))
               =>
               (assert (may-pick (for ?id) (player ?p))))
            (defrule notice
               (todo (action tap))
               (stack-item (card boss) (target-players $?whom))
               =>
               (assert (note (name saw) (data $?whom))))""")
        put(game, 0, "forest")
        put(game, 0, "boss", "hand")
        game.state.step, game.state.steps = "main-1", []
        run(game.priority(), "Cast Boss", "1")
        self.assertEqual(self.noted(game), [[1]])

    def test_an_ability_whose_source_has_gone_still_sees_it_though_nothing_else_changed(self):
        game = new_game("""
            (defrule resolves
               (resolving (ability mourn) (about ?p))
               (permanent (id ?p) (left TRUE))
               =>
               (assert (note (name saw) (data gone))))""")
        bear = put(game, 0, "bear")
        run(game.carry_out([{"action": "destroy", "object": bear.id}]))
        run(game.follow_rules({"ability": "mourn", "controller": 0, "about": bear.id}, drawn=True))
        self.assertEqual(self.noted(game), [["gone"]])

    def test_121_2_rules_see_what_came_before_each_card_drawn(self):
        game = new_game("""
            (defrule notice
               (todo (id ?line) (action draw-card))
               (player (id 0) (hand ?cards) (life ?life))
               =>
               (assert (note (name saw) (data ?line ?cards ?life))))""")
        run(game.carry_out([{"action": "gain-life", "player": 0, "amount": 1}, {"action": "draw", "player": 0, "count": 2}]))
        self.assertEqual([seen[1:] for seen in self.noted(game)], [[0, 41], [1, 41]])


class KeptOffersTest(unittest.TestCase):
    """What a card's offers were made into is kept, and posted again when it is offered again. These are the times it can't be."""

    def setUp(self):
        self.game = new_game("""
            (defrule notice
               (action (action cast) (object ?o) (subtypes $?types))
               =>
               (assert (note (name saw) (data ?o ?types))))""")
        self.game.state.step = "main-1"
        for _ in range(6):
            put(self.game, 0, "forest")

    def offered(self, obj, player=0):
        """(action, cost, how it is paid) for each way to use this card."""
        return [(a["action"], a.get("cost"), a.get("paid")) for a in self.game.find_actions(player) if a["object"] == obj.id]

    def test_the_same_offer_is_made_once_and_posted_each_time(self):
        bear, actions = put(self.game, 0, "bear", "hand"), self.game.find_actions(0)
        with mock.patch.object(self.game, "_card_offers", side_effect=AssertionError("made again")):
            self.assertEqual(self.game.find_actions(0), actions)
        self.assertIn(("cast", ["1", "G"], None), self.offered(bear))

    def test_what_rules_or_players_do_to_an_offer_ends_with_it(self):
        self.game = new_game("""
            (defrule dearer
               (turn (number 1))
               ?action <- (action (action cast) (cost $?cost&:(= 2 (length$ ?cost))))
               =>
               (modify ?action (cost ?cost 1)))""")
        self.game.state.step, self.game.state.turn = "main-1", 1
        for _ in range(6):
            put(self.game, 0, "forest")
        bear = put(self.game, 0, "bear", "hand")
        for _ in range(2):
            self.assertEqual(self.offered(bear), [("cast", ["1", "G", "1"], None)])
        self.game.state.turn = 2
        self.assertEqual(self.offered(bear), [("cast", ["1", "G"], None)])
        for action in self.game.find_actions(0):
            action.clear()
        self.assertEqual(self.offered(bear), [("cast", ["1", "G"], None)])

    def test_a_card_is_offered_anew_when_the_time_has_changed(self):
        bear, forest = put(self.game, 0, "bear", "hand"), put(self.game, 0, "forest", "hand")
        self.assertEqual([len(self.offered(bear)), len(self.offered(forest))], [1, 1])
        self.game.state.players[0].lands_played = 1
        self.assertEqual([len(self.offered(bear)), len(self.offered(forest))], [1, 0])
        self.game.state.step = "upkeep"
        self.assertEqual(self.offered(bear), [])
        self.game.state.step = "main-1"
        self.assertEqual(len(self.offered(bear)), 1)

    def test_903_8_a_commander_costs_more_after_it_was_cast(self):
        boss = next(obj for obj in self.game.state.objects.values() if obj.card.commander and obj.card.owner == 0)
        self.assertEqual(self.offered(boss), [("cast", ["G"], None)])
        self.game.state.players[0].commander_casts[boss.card.id] = 1
        self.assertEqual(self.offered(boss), [("cast", ["G", "2"], None)])

    def test_an_allowance_to_cast_a_type_as_though_it_had_flash(self):
        self.game = new_game("""
            (defrule hurry
               (choosing (player 0))
               (player (id 0) (life 39))
               =>
               (assert (allowance (player 0) (what flash-types) (types Creature))))""")
        self.game.state.step = "upkeep"
        for _ in range(2):
            put(self.game, 0, "forest")
        bear = put(self.game, 0, "bear", "hand")
        for life, offers in ((40, 0), (39, 1), (40, 0)):
            self.game.state.players[0].life = life
            self.assertEqual(len(self.offered(bear)), offers)

    def test_702_190_sneak_is_offered_only_as_blockers_are_declared(self):
        self.game = new_game("(deffacts sneaky (cast-option (card bear) (name sneak) (cost G) (instead TRUE)))")
        put(self.game, 0, "forest")
        bear = put(self.game, 0, "bear", "hand")
        made = lambda: [offer["paid"] for key, kept in self.game._offered.items() if key[0] == bear.id for offer in kept[1]]
        self.game.state.step = "combat-damage"
        self.game.find_actions(0)
        self.assertEqual(made(), [])
        self.game.state.step = "declare-blockers"
        self.game.find_actions(0)
        self.assertEqual(made(), ["sneak"])

    def test_rules_see_that_it_has_become_every_creature_type(self):
        bear = put(self.game, 0, "bear", "hand")
        self.game.find_actions(0)
        self.game.board.post("note", name="every-creature-type", player=0)
        self.game.find_actions(0)
        seen = [note["data"] for note in self.game.board.facts("note") if note["name"] == "saw" and note["data"][0] == bear.id]
        self.assertEqual(seen[0], [bear.id, "Bear"])
        self.assertIn("Goblin", seen[1])

    def test_a_card_whose_data_was_replaced(self):
        bear = put(self.game, 0, "bear", "hand")
        self.offered(bear)
        bear.card.data = CARDS["flash-cat"]
        self.assertEqual(self.offered(bear), [("cast", ["G"], None)])

    def test_305_6_a_land_whose_type_or_controller_has_changed(self):
        grove = put(self.game, 0, "forest")
        made = lambda player=0: [a["adds"] for a in self.game.find_actions(player) if a["object"] == grove.id and a["action"] == "mana"]
        self.assertEqual(made(), [[["G"]]])
        effect = self.game.board.post("effect", source=grove.id, timestamp=99, duration="always", affects=[grove.id],
                                      operations={"4": {"set-subtypes": ["Island"]}})
        self.assertEqual(made(), [[["U"]]])
        self.game.board.erase(effect)
        self.assertEqual(made(), [[["G"]]])
        grove.controller = 1
        self.assertEqual([made(), made(1)], [[], [[["G"]]]])

    def test_an_allowance_to_cast_spells_as_though_they_had_flash(self):
        self.game = new_game("""
            (deffacts warp (cast-option (card flash-cat) (name flash) (cost 1)))
            (defrule hurry
               (choosing (player 0))
               (player (id 0) (life 39))
               =>
               (assert (allowance (player 0) (what flash))))""")
        for _ in range(4):
            put(self.game, 0, "forest")
        bear, cat = put(self.game, 0, "bear", "hand"), put(self.game, 0, "flash-cat", "hand")
        self.game.state.step = "upkeep"
        for life, offers in ((40, 0), (39, 1), (40, 0)):
            self.game.state.players[0].life = life
            self.assertEqual(len(self.offered(bear)), offers)
        self.game.state.players[0].life, self.game.state.players[0].lands_played = 39, 1
        self.assertEqual(self.offered(cat), [("cast", ["G", "1"], "flash")])  # a sorcery couldn't be cast now, so it costs more
        self.game.state.step = "main-1"
        self.assertEqual(self.offered(cat), [("cast", ["G"], None)])

    def test_a_card_that_is_free_this_time(self):
        bear = put(self.game, 0, "bear", "hand")
        for _ in range(2):
            self.assertEqual(self.offered(bear), [("cast", ["1", "G"], None)])
            self.assertEqual([(a["cost"], a["free"]) for a in self.game.find_actions(0, free=[bear])], [([], True)])

    def test_permits_for_the_same_card_that_differ(self):
        bear = put(self.game, 0, "bear", "exile")
        for more in ({}, {"exile": True}, {"permit": 7}):
            permit = self.game.board.post("permit", player=0, object=bear.id, duration="turn", **more)
            found = [a for a in self.game.find_actions(0) if a["object"] == bear.id]
            self.assertEqual([{k: a[k] for k in ("exile", "permit") if k in a} for a in found], [more])
            self.game.board.erase(permit)

    def test_each_side_of_a_card(self):
        sides = card("Two", "Instant", "{G}", layout="split")
        sides["faces"].append(card("Too", "Instant", "{1}{G}")["faces"][0])
        two = self.game.state.add_card(0, "two", sides, "hand")
        for face in (0, 1, 0):
            self.assertEqual([a["face"] for a in self.game.find_actions(0, free=[two], face=face)], [face])

    def test_offers_do_not_pile_up(self):
        for _ in range(3):
            put(self.game, 0, "bear", "hand")
        with mock.patch("magic3.engine.game.OFFERS_KEPT", 4):
            actions = [self.game.find_actions(0) for _ in range(3)]
            self.assertLessEqual(len(self.game._offered), 4)
        self.assertEqual(actions[0], actions[1])
        self.assertEqual(actions[0], actions[2])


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

    def test_704_5d_and_e_tokens_and_copies_cease_to_exist_wherever_they_go(self):
        game = new_game()
        for zone in ("library", "hand", "graveyard", "exile", "command"):
            token = game.state.add_token(0, CARDS["bear"])
            run(game.settle())
            self.assertIn(token.id, game.state.objects)
            moved = game.state.move(token, zone)
            run(game.settle())
            self.assertNotIn(moved.id, game.state.objects, zone)
        for zone, stays in (("stack", True), ("phased-out", True), ("exile", False)):
            token = game.state.add_token(0, CARDS["bear"], "battlefield" if zone == "phased-out" else zone)
            if zone == "phased-out":
                game.state.phase(token, zone)
            run(game.settle())
            self.assertEqual(token.id in game.state.objects, stays, zone)
        self.assertEqual(game.state.tokens, {id: obj for id, obj in game.state.objects.items() if obj.card.token})

    def test_903_9a_commanders_in_every_graveyard_and_in_exile_are_offered_the_oldest_first(self):
        game = new_game()
        bosses = [put(game, player, "boss", zone) for player, zone in ((1, "graveyard"), (0, "exile"), (0, "graveyard"))]
        for boss in bosses:
            boss.card.commander = True
        self.assertEqual([line["object"] for line in commanders_to_return(game)], [boss.id for boss in bosses])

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
