"""Stack rules that this deck barely uses, tested with made-up cards. Most tests name the rule they cover."""
import copy
import itertools
import random
import unittest
from types import SimpleNamespace

from magic3.engine import announce
from magic3.engine.game import Game
from magic3.engine.rules import ClipsRules
from tests.test_card_rules import DECK
from tests.test_engine import card, names, run
from tests.test_targets import SpellCase

MADE_UP = {
    "bolt": card("Bolt", "Instant", "{R}"),
    "sudden-bolt": card("Sudden Bolt", "Instant", "{W}", keywords=["Split second"]),
    "bear": card("Bear", "Creature", "{W}", pt=(2, 2)),
    "ogre": card("Ogre", "Creature", "{X}{W}", pt=(1, 1)),
    "wizard": card("Wizard", "Creature", "{W}", pt=(1, 1)),
    "elf": card("Elf", "Creature", "{W}", pt=(3, 1)),
    "altar": card("Altar", "Artifact", "{1}"),
    "echo": card("Echo", "Instant", "{W}"),
    "swerve": card("Swerve", "Instant", "{W}"),
    "fling": card("Fling", "Instant", "{W}"),
    "tormenting-voice": card("Tormenting Voice", "Sorcery", "{W}"),
    "delver": card("Delver", "Sorcery", "{W}"),
    "sage": card("Sage", "Creature", "{W}", pt=(1, 1)),
    "growth": card("Growth", "Enchantment", "{W}"),
    "walker": card("Walker", "Planeswalker", "{W}"),
}
RULES = """
(deffacts made-up
   (needs-target (card bolt))
   (needs-target (ability wizard-ping))
   (needs-target (ability altar-ping))
   (needs-target (card echo))
   (needs-target (card swerve))
   (needs-target (card fling))
   (cast-option (card bear) (name kicker) (cost 1))
   (object-cost (ability a-creature) (does sacrifice))
   (object-cost (ability a-card) (does discard) (from hand))
   (object-cost (ability white-creature-card) (does exile) (from hand) (types Creature) (colors W))
   (object-cost (ability two-from-graveyard) (does exile) (count 2))
   (object-cost (ability x-creatures) (does sacrifice) (count X))
   (object-cost (ability tap-a-creature) (does tap))
   (object-cost (ability return-a-creature) (does return))
   (cast-cost (card fling) (pay-with a-creature))
   (cast-cost (card tormenting-voice) (pay-with a-card))
   (cast-cost (card delver) (pay-with two-from-graveyard))
   (modes (ability sage-enters) (min 1) (max 1))
   (mode (ability sage-enters) (number 1) (text "Gain 3 life"))
   (mode (ability sage-enters) (number 2) (text "Destroy target artifact"))
   (needs-target (ability sage-enters) (mode 2))
   (loyalty-ability (card walker) (does walker-x) (loyalty -X)))

(defrule any-target (picking (id ?id) (ability spell) (card bolt|fling)) (player (id ?p)) =>
   (assert (may-pick (for ?id) (player ?p))))
(defrule any-creature (picking (id ?id) (ability spell) (card bolt|fling)) (permanent (id ?p) (types $? Creature $?)) =>
   (assert (may-pick (for ?id) (object ?p))))
(defrule ping-targets (picking (id ?id) (ability wizard-ping|altar-ping)) (player (id ?p)) =>
   (assert (may-pick (for ?id) (player ?p))))
(defrule bolt (resolving (ability spell) (card bolt) (object ?s)) (target (player ?p) (object ?o)) =>
   (assert (todo (action damage) (source ?s) (player ?p) (object ?o) (amount 3))))

(defrule wizard (happened (id ?e) (action enter-battlefield) (object ?p)) (permanent (id ?p) (card wizard) (controller ?c)) =>
   (assert (trigger-pending (ability wizard-ping) (source ?p) (controller ?c) (event ?e))))
(defrule ping (resolving (ability wizard-ping|altar-ping)) (target (player ?p)) =>
   (assert (todo (action lose-life) (player ?p) (amount 1))))
(defrule altar (choosing (player ?c)) (permanent (id ?p) (card altar) (controller ?c)) =>
   (assert (action (action activate) (player ?c) (object ?p) (card altar) (ability altar-ping) (cost 1)))
   (assert (action (action activate) (player ?c) (object ?p) (card altar) (ability altar-tap) (pay-with tap-a-creature)))
   (assert (action (action activate) (player ?c) (object ?p) (card altar) (ability altar-return) (pay-with return-a-creature)))
   (assert (action (action activate) (player ?c) (object ?p) (card altar) (ability altar-x) (pay-with x-creatures))))
(defrule altar-tap (resolving (ability altar-tap) (controller ?c) (paid-with ?o)) (permanent (id ?o) (power ?n)) =>
   (assert (todo (action gain-life) (player ?c) (amount ?n))))
(defrule altar-x (resolving (ability altar-x) (controller ?c) (x ?x&:(> ?x 0))) =>
   (assert (todo (action gain-life) (player ?c) (amount (* 10 ?x)))))

(defrule echo-targets (picking (id ?id) (ability spell) (card echo)) (stack-item (id ?s)) =>
   (assert (may-pick (for ?id) (object ?s))))
(defrule echo (resolving (ability spell) (card echo) (controller ?c)) (target (object ?s)) =>
   (assert (todo (action copy) (object ?s) (player ?c))))
(defrule swerve-targets (picking (id ?id) (ability spell) (card swerve)) (stack-item (id ?s) (targets 1)) =>
   (assert (may-pick (for ?id) (object ?s))))
(defrule swerve (resolving (ability spell) (card swerve) (controller ?c)) (target (object ?s)) =>
   (assert (todo (action new-targets) (object ?s) (player ?c) (least 1))))

(defrule own-creatures (picking (id ?id) (ability a-creature|x-creatures|return-a-creature) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?)) => (assert (may-pick (for ?id) (object ?p))))
(defrule untapped-creatures (picking (id ?id) (ability tap-a-creature) (controller ?c))
   (permanent (id ?p) (controller ?c) (tapped FALSE) (types $? Creature $?)) => (assert (may-pick (for ?id) (object ?p))))
(defrule own-graveyard (picking (id ?id) (ability two-from-graveyard) (controller ?c))
   (zone-card (id ?p) (zone graveyard) (owner ?c)) => (assert (may-pick (for ?id) (object ?p))))
(defrule fling (resolving (ability spell) (card fling) (object ?s) (paid-with ?o)) (permanent (id ?o) (power ?n))
   (target (player ?p) (object ?t)) =>
   (assert (todo (action damage) (source ?s) (player ?p) (object ?t) (amount ?n))))

(defrule kicked-bear (happened (id ?e) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card bear) (controller ?c) (paid kicker) (cast-from ?from)) =>
   (assert (trigger-pending (ability (if (eq ?from hand) then kicked-5 else kicked-1)) (source ?p) (controller ?c) (event ?e))))
(defrule kicked (resolving (ability ?a&kicked-5|kicked-1) (controller ?c)) =>
   (assert (todo (action gain-life) (player ?c) (amount (if (eq ?a kicked-5) then 5 else 1)))))
(defrule ogre-counters (entering (line ?line) (card ogre) (x ?x&~nil)) =>
   (assert (proposal (line ?line) (rule enters-with-counters) (counters +1/+1 ?x))))

(defrule sage (happened (id ?e) (action enter-battlefield) (object ?p)) (permanent (id ?p) (card sage) (controller ?c)) =>
   (assert (trigger-pending (ability sage-enters) (source ?p) (controller ?c) (event ?e))))
(defrule sage-targets (picking (id ?id) (ability sage-enters) (mode 2)) (permanent (id ?p) (types $? Artifact $?)) =>
   (assert (may-pick (for ?id) (object ?p))))
(defrule sage-1 (resolving (ability sage-enters) (controller ?c) (modes $? 1 $?)) =>
   (assert (todo (action gain-life) (player ?c) (amount 3))))
(defrule sage-2 (resolving (ability sage-enters)) (target (mode 2) (object ?p)) => (assert (todo (action destroy) (object ?p))))

(defrule growth (happened (id ?e) (action add-mana) (player ?c) (source ~nil)) (permanent (id ?p) (card growth) (controller ?c)) =>
   (assert (trigger-pending (ability growth) (source ?p) (controller ?c) (event ?e) (mana TRUE))))
(defrule growth-resolve (resolving (ability growth) (controller ?c)) =>
   (assert (todo (action add-mana) (player ?c) (mana G))))
(defrule walker-x (resolving (ability walker-x) (controller ?c) (x ?x&:(> ?x 0))) =>
   (assert (todo (action gain-life) (player ?c) (amount ?x))))
"""


class StackCase(SpellCase):
    def new_game(self, players=2, extra=""):
        deck = copy.deepcopy(DECK)
        deck["cards"].update(copy.deepcopy(MADE_UP))
        self.cards = deck["cards"]
        decks = [deck] * players
        self.game = Game(decks, rules=ClipsRules(decks, extra=RULES + extra))
        self.game.state.step = "main-1"

    def put(self, key, player=0, zone="battlefield", face=0):
        obj = self.game.state.add_card(player, key, self.cards[key], zone)
        obj.face, obj.ready = face, True
        return obj

    def offers(self, player=0, kind="activate"):
        return {a.get("ability") or a["card"] for a in self.game.available_actions(player) if a["action"] == kind}

    def at_player(self, player):
        return [{"slot": 1, "mode": None, "player": player}]


class SplitSecondTest(StackCase):
    def test_702_61_only_mana_abilities_and_triggers_work_while_it_is_on_the_stack(self):
        self.towers(3, 1), self.hand("echo", 1), self.put("altar", 1), self.put("bear", 1)
        self.on_stack("bolt", 0, targets=self.at_player(1))
        self.assertEqual(self.castable(1), {"echo"})
        self.on_stack("sudden-bolt", 0)
        self.assertEqual((self.castable(1), self.offers(1)), (set(), set()))
        self.assertTrue(self.offers(1, "mana"))
        self.game.state.pending.append({"ability": "wizard-ping", "source": 1, "controller": 1})
        run(self.game.settle(), "Player 0")
        self.assertEqual(len(self.game.state.zone("stack")), 3)

    def test_it_ends_when_the_spell_resolves(self):
        self.towers(3, 1), self.hand("echo", 1)
        self.on_stack("bolt", 0, targets=self.at_player(1)), self.on_stack("sudden-bolt", 0)
        run(self.game.resolve_top())
        self.assertEqual(self.castable(1), {"echo"})

    def test_an_effect_cannot_let_you_cast_during_it(self):
        self.hand("bear"), self.on_stack("sudden-bolt", 1)
        asked, _ = self.do({"action": "cast", "player": 0, "types": ["Creature"]})
        self.assertEqual(asked, [])


class CounterRuleTest(StackCase):
    def test_a_rule_can_protect_one_spell_from_being_countered(self):
        self.new_game(extra="(deffacts tough (cant-be-countered (card bolt)))")
        tough, weak = self.on_stack("bolt"), self.on_stack("echo")
        self.do({"action": "counter", "object": tough.id}, {"action": "counter", "object": weak.id})
        self.assertEqual(self.game.state.zone("stack"), [tough.id])

    def test_an_effect_can_protect_a_players_spells(self):
        self.new_game(extra="""(defrule shield (permanent (card altar) (controller ?c)) =>
            (assert (note (name spells-cant-be-countered) (data ?c) (duration turn))))""")
        self.put("altar", 1)
        mine, theirs = self.on_stack("echo", 0), self.on_stack("echo", 1)
        self.do({"action": "counter", "object": mine.id}, {"action": "counter", "object": theirs.id})
        self.assertEqual(self.game.state.zone("stack"), [theirs.id])


class CopyTest(StackCase):
    def ping(self, controller=1, target=0):
        obj = self.game.state.add_ability(controller, {"ability": "wizard-ping", "source": self.put("wizard", controller).id})
        obj.choices = {"targets": self.at_player(target)}
        return obj

    def test_707_10_an_ability_is_copied_with_new_targets(self):
        self.new_game(3)
        self.towers(1), self.hand("echo"), self.ping()
        self.play_out("Cast Echo", "wizard-ping", "Pass", "Pass", "Pass", "Player 2")
        self.assertEqual([self.life(p) for p in range(3)], [39, 40, 39])
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_a_copy_is_neither_cast_nor_activated(self):
        self.towers(1), self.hand("echo"), self.ping()
        self.play_out("Cast Echo", "wizard-ping", "Pass", "Pass", "Keep Player 0")
        self.assertEqual([e["action"] for e in self.game.log if e["action"] in ("cast", "activate", "trigger")], ["cast"])
        self.assertEqual(self.life(0), 38)

    def test_707_10f_a_copy_of_a_permanent_spell_becomes_a_token(self):
        self.towers(1), self.hand("echo")
        spell = self.on_stack("bear", 0, paid="kicker")
        self.play_out("Cast Echo", f"#{spell.id}")
        bears = [o for o in self.game.state.permanents() if o.key == "bear"]
        self.assertEqual([b.card.token for b in bears], [True, False])
        self.assertEqual(self.life(0), 42)  # both were kicked, and neither was cast from the hand here

    def test_115_7_the_target_is_changed_if_another_is_legal(self):
        self.new_game(3)
        self.towers(1), self.hand("swerve")
        spell = self.on_stack("bolt", targets=self.at_player(0))
        asked = self.play_out("Cast Swerve", f"#{spell.id}", "Pass", "Pass", "Pass", "Player 1")
        change = next(d for d in asked if "New target" in d.prompt)
        self.assertEqual([o.label for o in change.options], ["Player 1", "Player 2"])
        self.assertEqual([self.life(p) for p in range(3)], [40, 37, 40])

    def test_a_spells_targets_can_be_seen(self):
        self.new_game(extra="""(defrule guard (stack-item (id ?s) (target-objects $? ?p $?)) (permanent (id ?p) (card bear)) =>
            (assert (todo (action counter) (object ?s))))""")
        bear = self.put("bear")
        self.on_stack("bolt", targets=self.at_player(0))
        spell = self.on_stack("bolt", targets=[{"slot": 1, "mode": None, "object": bear.id}])
        self.game.nap()
        run(self.game.carry_out([]))
        self.assertEqual([e["object"] for e in self.game.log if e["action"] == "counter"], [spell.id])


class ObjectCostTest(StackCase):
    def test_601_2h_a_sacrificed_creature_is_remembered(self):
        self.towers(1), self.hand("fling")
        self.assertEqual(self.castable(), set())
        elf, bear = self.put("elf"), self.put("bear")
        self.play_out("Cast Fling", "Player 1", f"#{elf.id}")
        self.assertEqual(self.life(1), 37)
        self.assertIn(bear.id, self.game.state.objects)

    def test_a_card_cannot_be_discarded_to_cast_itself(self):
        self.towers(1), self.hand("tormenting-voice")
        self.assertEqual(self.castable(), set())
        self.hand("bolt"), self.hand("echo")
        self.play_out("Cast Tormenting", "Bolt")
        self.assertEqual(sorted(names(self.game, "graveyard", 0)), ["bolt", "tormenting-voice"])
        self.assertEqual(names(self.game, "hand", 0), ["echo"])

    def test_118_9_exiling_a_card_of_the_right_kind_from_hand_instead_of_paying(self):
        self.new_game(extra="""(deffacts force
            (cast-option (card bolt) (name force) (instead TRUE) (pay-with white-creature-card)))""")
        self.hand("bolt"), self.hand("wizard"), self.hand("echo")
        self.assertEqual(self.castable(), set())  # the wizard here is colourless
        self.cards["bear"]["faces"][0]["colors"] = ["W"]
        bear = self.hand("bear")
        asked = self.play_out("Cast Bolt (force)", "Player 1", f"#{bear.id}")
        self.assertEqual([len(d.options) for d in asked if d.kind == "cost"], [1])
        self.assertEqual((names(self.game, "exile"), self.life(1)), (["bear"], 37))

    def test_exiling_several_cards(self):
        self.towers(1), self.hand("delver"), self.put("bolt", 0, "graveyard")
        self.assertEqual(self.castable(), set())
        self.put("echo", 0, "graveyard"), self.put("swerve", 0, "graveyard")
        self.play_out("Cast Delver", "Bolt", "Swerve")
        self.assertEqual(names(self.game, "exile"), ["bolt", "swerve"])

    def test_118_9d_an_additional_cost_is_paid_even_for_a_free_spell(self):
        self.hand("fling")
        self.assertEqual(self.do({"action": "cast", "player": 0, "types": ["Instant"]})[0], [])
        elf = self.put("elf")
        self.do({"action": "cast", "player": 0, "types": ["Instant"]}, choices=["Cast Fling", "Player 1", f"#{elf.id}"])
        self.assertNotIn(elf.id, self.game.state.objects)

    def test_a_tapped_creature_cannot_also_pay_with_mana(self):
        self.new_game(extra="""(defrule dork (choosing (player ?c)) (permanent (id ?p) (card elf) (controller ?c) (tapped FALSE)) =>
            (assert (action (action mana) (player ?c) (object ?p) (card elf) (tap TRUE) (adds W))))
          (deffacts tapper (cast-cost (card echo) (pay-with tap-a-creature)))""")
        self.hand("echo"), self.on_stack("bolt", targets=self.at_player(1))
        elf = self.put("elf")
        self.assertEqual(self.castable(), set())
        bear = self.put("bear")
        asked = self.play_out("Cast Echo", "Bolt", "Bear", "Pass", "Pass", "Keep")
        self.assertEqual([len(d.options) for d in asked if d.kind == "cost"], [1])  # the elf is needed for mana
        self.assertTrue(elf.tapped and bear.tapped)

    def test_tapping_and_returning_for_an_ability(self):
        self.put("altar")
        self.assertEqual(self.offers(), {"altar-x"})  # X can be 0
        elf = self.put("elf")
        self.play_out("tap-a-creature", f"#{elf.id}")
        self.assertTrue(elf.tapped)
        self.assertEqual(self.life(0), 43)
        self.assertEqual(self.offers(), {"altar-return", "altar-x"})
        self.play_out("return-a-creature", f"#{elf.id}")
        self.assertEqual(names(self.game, "hand", 0), ["elf"])

    def test_x_is_limited_by_what_can_be_sacrificed(self):
        self.put("altar")
        bears = [self.put("bear") for _ in range(3)]
        asked = self.play_out("x-creatures", "X = 2", f"#{bears[0].id}", f"#{bears[2].id}")
        self.assertEqual(len(next(d for d in asked if d.kind == "x").options), 4)
        self.assertEqual(self.life(0), 60)
        self.assertEqual(names(self.game, "battlefield"), ["altar", "bear"])

    def test_606_a_loyalty_cost_of_minus_x(self):
        walker = self.put("walker")
        walker.counters["loyalty"] = 4
        asked = self.play_out("Activate Walker", "X = 3")
        self.assertEqual(len(next(d for d in asked if d.kind == "x").options), 5)
        self.assertEqual((walker.counters["loyalty"], self.life(0)), (1, 43))


TREASURE = """
(defrule treasure (choosing (player ?c)) (permanent (id ?p) (card altar) (controller ?c) (tapped FALSE)) =>
   (assert (action (action mana) (player ?c) (object ?p) (card altar) (tap TRUE) (sacrifice TRUE) (adds W))))"""


class ManaCostTest(StackCase):
    def test_a_treasure_is_sacrificed_for_its_mana(self):
        self.new_game(extra=TREASURE)
        self.put("altar"), self.hand("bear")
        self.play_out("Cast Bear")
        self.assertEqual(names(self.game, "graveyard", 0), ["altar"])

    def test_a_treasure_cannot_pay_mana_and_be_sacrificed_for_another_cost(self):
        self.new_game(extra=TREASURE + """
            (deffacts artifact-cost (object-cost (ability an-artifact) (does sacrifice)) (cast-cost (card bear) (pay-with an-artifact)))
            (defrule an-artifact (picking (id ?id) (ability an-artifact)) (permanent (id ?p) (types $? Artifact $?)) =>
               (assert (may-pick (for ?id) (object ?p))))""")
        self.put("altar"), self.hand("bear")
        self.assertEqual(self.castable(), set())
        self.put("altar")
        self.play_out("Cast Bear", "Altar")
        self.assertEqual(names(self.game, "graveyard", 0), ["altar", "altar"])

    def test_sacrificing_another_permanent_for_mana(self):
        self.new_game(extra="""(defrule ashnod (choosing (player ?c)) (permanent (id ?p) (card altar) (controller ?c)) =>
            (assert (action (action mana) (player ?c) (object ?p) (card altar) (adds WW) (pay-with a-creature))))""")
        self.put("altar"), self.hand("ogre")
        self.assertEqual(self.offers(0, "mana"), set())
        elf = self.put("elf")
        self.assertEqual((self.offers(0, "mana"), self.castable()), ({"altar"}, set()))  # never used without asking
        self.play_out("Tap Altar", f"#{elf.id}", "Cast Ogre", "X = 1")
        self.assertNotIn(elf.id, self.game.state.objects)
        self.assertIn("ogre", names(self.game, "battlefield"))


class PaymentSearchTest(unittest.TestCase):
    def test_it_agrees_with_trying_every_choice(self):
        found = {True: 0, False: 0}
        for seed in range(400):
            r = random.Random(seed)
            sources = {id: [{"object": id, "adds": [[r.choice("WU")]], "sacrifice": r.random() < .4}]
                       for id in range(1, 6) if r.random() < .6}
            game = SimpleNamespace(sources=sources, plans={}, can_pay_life=lambda player, life: True,
                                   state=SimpleNamespace(players=[SimpleNamespace(id=0, pool=[])], objects={}, became={}))
            action = {"action": "activate", "player": 0, "object": 99}
            cost = [r.choice(["1", "W", "U"]) for _ in range(r.randint(0, 3))]
            does = r.sample(["tap", "sacrifice", "return"], r.randint(1, 3))
            costs = [announce.ObjectCost(d, r.randint(1, 2), sorted(r.sample(range(1, 8), r.randint(1, 5)))) for d in does]

            def brute():
                for picks in itertools.product(*[itertools.combinations(c.options, c.count) for c in costs]):
                    busy = {id for c, pick in zip(costs, picks) for id in pick
                            if c.does == "tap" or id in sources and sources[id][0]["sacrifice"]}
                    gone = [id for c, pick in zip(costs, picks) for id in pick if c.does != "tap"]
                    if len(set(gone)) == len(gone) and announce.payments(game, action, cost, 0, busy):
                        return True
                return False
            expected = brute()
            found[expected] += 1
            self.assertEqual(bool(announce.ways_to_pay(game, action, cost, costs)), expected, seed)
        self.assertGreater(min(found.values()), 50)


class TriggerTest(StackCase):
    def test_603_3c_modes_are_chosen_as_a_trigger_goes_on_the_stack(self):
        altar = self.put("altar", 1)
        self.play("sage")
        self.play_out("Destroy target artifact", f"#{altar.id}")
        self.assertNotIn(altar.id, self.game.state.objects)

    def test_603_3c_a_mode_without_a_target_is_not_offered(self):
        self.play("sage")
        asked = self.play_out()
        self.assertNotIn("modes", [d.kind for d in asked])
        self.assertEqual(self.life(0), 43)

    def test_605_4a_a_triggered_mana_ability_does_not_use_the_stack(self):
        self.put("growth"), self.towers(1)
        tap = next(a for a in self.game.available_actions(0) if a["action"] == "mana")
        run(self.game._take_action(tap), "Add W") if len(tap["adds"]) > 1 else run(self.game._take_action(tap))
        self.assertEqual(len(self.game.state.players[0].pool), 2)
        self.assertEqual((self.game.state.pending, self.game.state.zone("stack")), ([], []))


class ResolvingTest(StackCase):
    def test_400_7d_a_permanent_remembers_how_it_was_cast(self):
        self.towers(2), self.hand("bear")
        self.play_out("Cast Bear (kicker)")
        self.assertEqual(self.life(0), 45)
        self.new_game()
        self.towers(2), self.hand("bear")
        self.play_out("Cast Bear {W}")
        self.assertEqual(self.life(0), 40)

    def test_107_3m_x_sets_the_counters_a_permanent_enters_with(self):
        self.towers(4), self.hand("ogre")
        self.play_out("Cast Ogre", "X = 3")
        ogre = self.game.state.permanents()[-1]
        self.assertEqual(self.seen(ogre)["power"], 4)
        self.assertEqual(self.seen(ogre)["mana-value"], 0)

    def test_800_4a_spells_a_losing_player_controls_leave_the_stack(self):
        self.new_game(3)
        borrowed = self.put("bolt", 1, "stack")
        borrowed.controller = 0
        self.do({"action": "lose-game", "player": 0, "reason": "0 life"})
        self.assertEqual(self.game.state.zone("stack"), [])
        self.assertEqual(names(self.game, "exile"), ["bolt"])

    def test_spells_can_be_given_flash(self):
        self.new_game(extra="""(defrule quick (choosing (player ?c)) (permanent (id ?p) (card altar) (controller ?c)) =>
            (assert (allowance (player ?c) (what flash) (source ?p))))""")
        self.towers(1, 1), self.hand("bear", 1)
        self.assertEqual(self.castable(1), set())
        self.put("altar", 1)
        self.assertEqual(self.castable(1), {"bear"})

    def test_118_9_a_permission_to_cast_for_free_still_allows_kicker(self):
        self.new_game(extra="""(defrule free (choosing (player ?c)) (permanent (id ?p) (card altar) (controller ?c)) =>
            (assert (allowance (player ?c) (what free-spells) (source ?p))))""")
        self.put("altar"), self.towers(1), self.hand("bear")
        found = [(a.get("free"), a.get("paid"), a.get("cost", [])) for a in self.game.available_actions(0)
                 if a["action"] == "cast"]
        self.assertEqual(sorted(found, key=str), [(None, None, ["W"]), (True, "kicker", ["1"]), (True, None, [])])
        self.play_out("Cast Bear for free (kicker)")
        self.assertEqual(self.life(0), 45)


if __name__ == "__main__":
    unittest.main()
