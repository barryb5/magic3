"""Costs that several cards share, what mana abilities do besides, and spells that depend on how they were paid for."""
import unittest
from unittest.mock import patch

from magic3.engine import announce
from magic3.engine.mana import plan_payment
from tests.test_engine import card, names, run
from tests.test_parser import parse
from tests.test_shared_wordings import SharedCase


class CostCase(SharedCase):
    def options(self, mana="", word="Tester"):
        self.pool(mana)
        return [o.label for o in next(self.game.priority()).options if word in o.label]

    def life(self, player=0):
        return self.game.state.players[player].life

    def hand(self):
        return names(self.game, "hand", 0)

    def activate(self, *choices, mana="", then=()):
        self.pool(mana)
        return run(self.game.priority(), "Activate Tester", *choices, "Pass", "Pass", *then)[0]


class AlternativeCostTest(CostCase):
    TEXT = "You may pay {B} rather than pay this spell's mana cost if there are three or more creatures on the battlefield.\nDraw a card."

    def test_118_9_a_cost_to_pay_instead(self):
        self.new(self.TEXT, cost="{5}")
        self.put("tester", zone="hand")
        self.put("bear"), self.put("bear", 1)
        self.assertEqual(self.options("B"), [])
        self.put("bear", 1)
        self.assertEqual(self.options("B"), ["Cast Tester (alternative) {B}"])
        self.assertEqual(len(self.options("BBBBB")), 2)

    def test_with_the_condition_first_or_none(self):
        self.new("If you control an artifact, you may pay {B} rather than pay this spell's mana cost.\nDraw a card.", cost="{5}")
        self.put("tester", zone="hand")
        self.assertEqual(self.options("B"), [])
        self.put("idol")
        self.assertEqual(len(self.options("B")), 1)
        self.new("You may pay {B} rather than pay this spell's mana cost.\nDraw a card.", cost="{5}")
        self.put("tester", zone="hand")
        self.assertEqual(len(self.options("B")), 1)


class CostOnItselfTest(CostCase):
    def test_putting_a_counter_on_it(self):
        self.new("Put a -1/-1 counter on this creature: Untap this creature.", "Creature", pt=(0, 2))
        tester = self.put("tester")
        tester.tapped = True
        self.activate()
        self.assertEqual((tester.tapped, tester.counters["-1/-1"]), (False, 1))

    def test_exiling_it_from_the_battlefield(self):
        self.new("{1}, Exile this creature: Draw a card.", "Creature", pt=(1, 1))
        self.put("tester", zone="graveyard")
        self.assertEqual(self.options("G"), [])
        self.put("tester")
        self.activate(mana="G")
        self.assertEqual((names(self.game, "exile"), len(self.hand())), (["tester"], 1))

    def test_exiling_it_from_a_graveyard_still_needs_it_there(self):
        self.new("{1}, Exile this card from your graveyard: Draw a card.", "Creature", pt=(1, 1))
        self.put("tester")
        self.assertEqual(self.options("G"), [])

    def test_903_4_life_for_each_colour_of_the_commander(self):
        self.new("{T}: Add {C}.\n{3}, {T}, Pay life equal to the number of colors in your commanders' color identity: Draw a card.", "Land")
        self.put("tester")
        self.activate(mana="GGG")
        self.assertEqual((self.life(), len(self.hand())), (38, 1))

    def test_a_colourless_commander_costs_no_life(self):
        self.new("{T}, Pay life equal to the number of colors in your commanders' color identity: Draw a card.", "Land")
        self.put("tester")
        self.game.state.players[0].identity = []
        self.activate()
        self.assertEqual((self.life(), len(self.hand())), (40, 1))


class ManaTest(CostCase):
    def test_605_1a_a_mana_ability_that_does_more(self):
        self.new("{T}: Add one mana of any color. Put a nest counter on this creature.", "Creature", pt=(2, 2))
        tester = self.put("tester")
        run(self.game._take_action(self.game.available_actions(0)[0]), "Add G")
        self.assertEqual((self.game.state.players[0].pool, tester.counters["nest"]), (["G"], 1))
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_and_does_it_while_paying(self):
        self.new("{T}: Add {G}. Put a nest counter on this creature.", "Creature", pt=(2, 2))
        tester = self.put("tester")
        self.put("small", zone="hand")
        run(self.game.priority(), "Cast Small", "Pass", "Pass")
        self.assertEqual(tester.counters["nest"], 1)

    def test_for_each_counter_of_any_kind(self):
        self.new("{T}, Sacrifice this creature: Create a 2/2 green Spider creature token with reach for each counter on this creature. "
                 "Activate only as a sorcery.", "Creature", pt=(2, 2))
        self.put("tester").counters.update({"nest": 2, "+1/+1": 1})
        self.activate()
        self.assertEqual(names(self.game, "battlefield"), ["spider"] * 3)

    def test_one_of_two_colours_for_each_destroyed(self):
        self.new("Destroy each nonland permanent with mana value 2 or less. Add {B} or {G} for each permanent destroyed this way.")
        self.put("bear"), self.put("bear", 1), self.put("small", 1), self.put("idol"), self.put("forest")
        self.play(then=["Add BGG"])
        self.assertEqual(self.game.state.players[0].pool, ["B", "G", "G"])
        self.assertEqual(names(self.game, "battlefield"), ["idol", "forest"])

    def test_nothing_destroyed_is_no_mana(self):
        self.new("Destroy each nonland permanent with mana value 2 or less. Add {B} or {G} for each permanent destroyed this way.")
        self.play()
        self.assertEqual(self.game.state.players[0].pool, [])


class SpentManaTest(CostCase):
    """The commander is a Bear."""
    PATH = ("{T}: Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares "
            "a creature type with your commander, you gain 1 life.")

    def start(self):
        self.new_game(tester=card("Tester", "Land", None, self.PATH), cub=card("Cub", "Creature", "{G}", pt=(1, 1), subtypes=["Bear"]),
                      elf=card("Elf", "Creature", "{G}", pt=(1, 1), subtypes=["Elf"]), trick=card("Trick", "Sorcery", "{G}", "Draw a card."))
        self.put("tester")

    def spend(self, key):
        self.put(key, zone="hand")
        run(self.game.priority(), f"Cast {self.cards[key]['name']}", *["Pass"] * 4 if key == "cub" else ["Pass"] * 2)
        return self.life() - 40

    def test_106_6_only_on_such_a_spell(self):
        for key, gained in (("cub", 1), ("elf", 0), ("trick", 0)):
            self.start()
            self.assertEqual(self.spend(key), gained, key)

    def test_other_mana_does_nothing(self):
        self.start()
        self.game.state.permanents()[0].tapped = True
        self.put("forest")
        self.put("cub", zone="hand")
        run(self.game.priority(), "Cast Cub", "Pass", "Pass")
        self.assertEqual(self.life(), 40)

    def test_mana_that_was_already_in_the_pool(self):
        self.start()
        self.put("cub", zone="hand")
        run(self.game.priority(), "Tap Tester", "Add G", "Cast Cub", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(), 41)

    def test_mana_lost_unspent_is_forgotten(self):
        self.start()
        run(self.game.priority(), "Tap Tester", "Add G", "Pass", "Pass")
        self.game._empty_pools()
        self.game.nap()
        self.put("forest")
        self.put("cub", zone="hand")
        run(self.game.priority(), "Cast Cub", "Pass", "Pass")
        self.assertEqual(self.life(), 40)

    def test_a_land_that_copies_what_lands_could_produce(self):
        self.new_game(tester=card("Tester", "Land", None, self.PATH),
                      orchard=card("Orchard", "Land", None, "{T}: Add one mana of any color that a land an opponent controls could produce."))
        self.put("tester", 1), self.put("orchard")
        adds = [a["adds"] for a in self.game.available_actions(0) if a["action"] == "mana"]
        self.assertEqual(sorted(m for one in adds for (m,) in one), ["G", "W"])


class EternalizeTest(CostCase):
    def test_702_129a_a_token_copy_that_is_a_black_four_four_zombie(self):
        self.new("Flying\nEternalize {2}{G}", "Creature", "{5}", pt=(1, 1), keywords=["Flying", "Eternalize"], subtypes=["Snake"])
        self.put("tester", zone="graveyard")
        self.activate(mana="GGG")
        token, = self.game.state.permanents()
        seen = self.game.look(token)
        self.assertEqual((seen["power"], seen["toughness"], seen["colors"], seen["subtypes"], seen["mana-value"], seen["keywords"]),
                         (4, 4, ["B"], ["Snake", "Zombie"], 0, ["flying", "eternalize"]))
        self.assertEqual((token.card.token, names(self.game, "exile"), names(self.game, "graveyard", 0)), (True, ["tester"], []))

    def test_702_128a_embalm_makes_it_white(self):
        self.new("Embalm {G}", "Creature", "{5}", pt=(1, 2), keywords=["Embalm"], subtypes=["Snake"])
        self.put("tester", zone="graveyard")
        self.activate(mana="G")
        seen = self.game.look(self.game.state.permanents()[0])
        self.assertEqual((seen["power"], seen["toughness"], seen["colors"], seen["subtypes"]), (1, 2, ["W"], ["Snake", "Zombie"]))

    def test_only_as_a_sorcery_and_from_the_graveyard(self):
        self.new("Eternalize {G}", "Creature", "{5}", pt=(1, 1), keywords=["Eternalize"])
        self.put("tester")
        self.assertEqual(self.options("G"), [])
        self.put("tester", zone="graveyard")
        self.assertEqual(len(self.options("G")), 1)
        self.game.state.step = "end"
        self.assertEqual(self.options("G"), [])


class StriveTest(CostCase):
    TEXT = ("Strive — This spell costs {G} more to cast for each target beyond the first.\n"
            "Any number of target creatures each get +1/+1 until end of turn.")

    def sizes(self, *objects):
        return [self.game.look(o)["power"] for o in objects]

    def test_207_2c_each_target_after_the_first_costs_more(self):
        self.new(self.TEXT)
        bears = [self.put("bear") for _ in range(3)]
        asked = self.play(f"#{bears[0].id}", f"#{bears[1].id}", mana="GG")
        self.assertEqual(self.sizes(*bears), [3, 3, 2])
        self.assertEqual(len([d for d in asked if d.kind == "target"]), 2)  # there was no mana for a third
        self.assertEqual(self.game.state.players[0].pool, [])

    def test_one_or_none_cost_nothing_more(self):
        self.new(self.TEXT)
        bear = self.put("bear")
        self.play(f"#{bear.id}", mana="GG")
        self.assertEqual((self.sizes(bear), self.game.state.players[0].pool), ([3], ["G"]))

    def test_an_ability_with_a_target_of_its_own(self):
        self.new('Any number of target creatures each get +1/+1 and gain "{T}: This creature fights another target creature." until end of turn.')
        self.assertEqual(parse('Until end of turn, any number of target creatures each get +1/+1 and gain "{T}: This creature fights '
                               'another target creature."', "Instant").problems, [])


class KickedTargetTest(CostCase):
    TEXT = "Kicker {B}\nExile target artifact. If this spell was kicked, exile target nonland permanent instead."

    def test_601_2c_kicked_it_has_the_other_target(self):
        self.new(self.TEXT, keywords=["Kicker"])
        idol, bear = self.put("idol", 1), self.put("bear", 1)
        self.put("tester", zone="hand")
        self.pool("GB")
        asked, _ = run(self.game.priority(), "Cast Tester (kicker)", f"#{bear.id}", "Pass", "Pass")
        self.assertEqual(len([d for d in asked if d.kind == "target"]), 1)
        self.assertEqual(self.left(idol, bear), [idol])

    def test_not_kicked(self):
        self.new(self.TEXT, keywords=["Kicker"])
        idol, bear = self.put("idol", 1), self.put("bear", 1)
        asked = self.play(f"#{idol.id}")
        self.assertEqual(len([d for d in asked if d.kind == "target"][0].options), 1)
        self.assertEqual(self.left(idol, bear), [bear])

    def test_kicked_with_no_artifact(self):
        self.new(self.TEXT, keywords=["Kicker"])
        self.put("bear")
        self.put("tester", zone="hand")
        self.assertEqual(self.options("GB"), ["Cast Tester (kicker) {G}{B}"])


class SacrificedCreatureTest(CostCase):
    COST = "As an additional cost to cast this spell, sacrifice a creature.\n"

    def test_draw_and_gain_from_what_was_sacrificed(self):
        self.new(self.COST + "You draw cards equal to the sacrificed creature's power, then you gain life equal to its toughness.")
        self.put("bear").counters["+1/+1"] = 1
        self.play("Bear")
        self.assertEqual((len(self.hand()), self.life()), (3, 43))

    def test_search_for_one_that_costs_up_to_two_more(self):
        self.new(self.COST + "Search your library for a creature card with mana value X or less, where X is 2 plus the sacrificed creature's "
                 "mana value. Put that card onto the battlefield, then shuffle. Exile Tester.")
        self.cards["three"] = card("Three", "Creature", "{3}", pt=(3, 3))
        self.cards["four"] = card("Four", "Creature", "{4}", pt=(3, 3))
        self.put("three", zone="library"), self.put("four", zone="library"), self.put("small")
        asked = self.play("Small", then=["Three"])
        self.assertEqual([o.label for d in asked if d.kind == "search" for o in d.options], ["Three", "Find nothing"])
        self.assertEqual((names(self.game, "battlefield"), names(self.game, "exile")), (["three"], ["tester"]))

    def test_targets_and_what_to_sacrifice_are_asked_for_once_and_only_if_it_can_be_paid(self):
        self.new(self.COST + "Exile target artifact.")
        self.put("tester", zone="hand")
        with patch("magic3.engine.announce.candidates", wraps=announce.candidates) as asked:
            idol = self.put("idol", 1)
            self.assertEqual(self.options("G"), [])  # nothing to sacrifice
            self.put("small")
            self.assertEqual(self.options("G"), ["Cast Tester {G} with tester-1-cost"])
            self.assertEqual([len(call.args[1]) for call in asked.call_args_list], [2, 2])
            self.game.state.move(idol, "exile")
            self.assertEqual(self.options("G"), [])  # nothing to exile
            self.put("idol", 1)
            asked.reset_mock()
            self.assertEqual(self.options(), [])
            asked.assert_not_called()

    def test_nothing_was_sacrificed(self):
        self.assertTrue(parse("You draw cards equal to the sacrificed creature's power.", "Sorcery").problems)


class AsItWasCastTest(CostCase):
    TEXT = ("Draw X cards, where X is the greatest power among creatures you controlled as you cast this spell. "
            "If this spell was cast from exile, you gain twice X life.\nForetell {G}")

    def test_608_2h_the_number_is_set_as_it_is_cast(self):
        self.new(self.TEXT, keywords=["Foretell"])
        big = self.put("big")
        self.put("tester", zone="hand")
        self.pool("G")
        steps = self.game.priority()
        decision = next(steps)
        decision = steps.send(next(o.id for o in decision.options if "Cast Tester" in o.label))
        self.game.state.move(big, "graveyard")
        for _ in range(2):
            decision = steps.send(0)
        self.assertEqual((len(self.hand()), self.life()), (4, 40))

    def test_cast_from_exile(self):
        self.new(self.TEXT, keywords=["Foretell"])
        self.put("big")
        self.put("tester", zone="exile").foretold = 0
        self.game.state.turn = 1
        self.pool("G")
        run(self.game.priority(), "Cast Tester (foretold)", "Pass", "Pass")
        self.assertEqual((len(self.hand()), self.life()), (4, 48))


class PlentyOfManaTest(unittest.TestCase):
    """Something that makes mana again and again can leave hundreds unspent."""

    def test_most_of_it_is_of_no_use(self):
        plan = plan_payment(["1", "G"], ["R"] * 3_000 + ["G"], {})
        self.assertEqual(sorted(plan["spend"]), ["G", "R"])
        self.assertIsNone(plan_payment(["1", "W"], ["R"] * 3_000, {}))

    def test_most_of_it_is_spent(self):
        self.assertEqual(len(plan_payment(["2900", "G"], ["R"] * 3_000 + ["G"], {})["spend"]), 2_901)


class KeptPlansTest(CostCase):
    """Ways to pay are kept until the player has other sources of mana. These are the times they must be found again."""
    PAIN = "{T}: Add {C}.\n{T}: Add {W}. This land deals 1 damage to you."
    TEMPLE = "{T}: Add {C}{C}. Spend this mana only to cast creature spells."

    def start(self, *lands, costs=("{W}", "{2}"), **cards):
        """A game with these lands, and a Tester of each of these costs in hand."""
        spells = {f"spell-{n}": card(f"Spell {n}", "Sorcery", cost, "Draw a card.") for n, cost in enumerate(costs)}
        self.new_game(plains=card("Plains", "Land", supertypes=["Basic"], subtypes=["Plains"]), pain=card("Pain", "Land", None, self.PAIN),
                      temple=card("Temple", "Land", None, self.TEMPLE), moon=card("Moon", "Enchantment", "{2}{R}", "Nonbasic lands are Mountains."),
                      tower=card("Tower", "Creature", "{1}", "{1}, {T}: Draw a card.", pt=(1, 1)),
                      rock=card("Rock", "Artifact", "{1}", "{T}: Add {C}.\n{1}, {T}: Draw a card."), **spells, **cards)
        for key in spells:
            self.put(key, zone="hand")
        return [self.put(key) for key in lands]

    def spells(self):
        return [a for a in self.game.available_actions(0) if a["action"] in ("cast", "activate") and a["card"] != "bear"]

    def can(self):
        """What they could cast or activate besides the commander, which must be the same with nothing kept."""
        self.game.nap()
        found = [self.game.label(a) for a in self.spells()]
        kept, self.game.plans = self.game.plans, {}
        self.assertEqual([self.game.label(a) for a in self.spells()], found)
        self.game.plans = {"kept": kept["kept"]}
        return found

    def test_plans_are_made_once_while_the_sources_stay_the_same(self):
        self.start("plains", "forest")
        with patch.object(announce, "plan_payment", wraps=announce.plan_payment) as planned:
            self.game.available_actions(0)
            self.assertEqual(planned.call_count, 3)  # the commander's too
            self.game.available_actions(1)
            self.game.available_actions(0)
            self.assertEqual(planned.call_count, 3)

    def test_a_land_that_comes_taps_or_goes(self):
        plains, = self.start("plains")
        self.assertEqual(self.can(), ["Cast Spell 0 {W}"])
        forest = self.put("forest")
        self.assertEqual(len(self.can()), 2)
        plains.tapped = True
        self.assertEqual(self.can(), [])
        plains.tapped = False
        self.assertEqual(len(self.can()), 2)
        self.do({"action": "move", "object": forest.id, "to": "graveyard"})
        self.assertEqual(self.can(), ["Cast Spell 0 {W}"])

    def test_the_same_land_makes_other_mana(self):
        self.start("pain")
        self.assertEqual(self.can(), ["Cast Spell 0 {W}"])
        self.put("moon")
        self.assertEqual(self.can(), [])

    def test_mana_in_the_pool(self):
        self.start("forest")
        self.assertEqual(self.can(), [])
        for mana, many in (("W", 2), ("G", 1), ("", 0)):
            self.pool(mana)
            self.assertEqual(len(self.can()), many, mana)

    def test_what_taps_for_the_cost_cannot_pay_it(self):
        self.start("rock", "tower", costs=["{1}"])
        self.assertEqual(self.can(), ["Cast Spell 0 {1}", next(a for a in self.can() if "Tower" in a)])
        self.put("plains")
        self.assertEqual(len(self.can()), 3)  # the Rock too

    def test_106_6_mana_for_some_spells_only(self):
        self.start("temple", costs=["{2}"], beast=card("Beast", "Creature", "{2}", pt=(2, 2)))
        self.put("beast", zone="hand")
        for _ in range(2):
            self.assertEqual(self.can(), ["Cast Beast {2}"])

    def test_702_51_creatures_that_convoke_do_not_pay_for_other_spells(self):
        self.start("plains", costs=["{1}{W}"], helped=card("Helped", "Sorcery", "{1}{W}", "Convoke\nDraw a card.", keywords=["Convoke"]))
        self.put("helped", zone="hand"), self.put("bear")
        for _ in range(2):
            self.assertEqual(self.can(), ["Cast Helped {1}{W}"])

    def test_life_is_looked_at_each_time(self):
        self.start(costs=["{W/P}"])
        self.assertEqual(len(self.can()), 1)
        self.game.state.players[0].life = 1
        self.assertEqual(self.can(), [])

    def test_x_is_part_of_the_cost(self):
        self.start("plains", "forest", "forest", costs=["{X}{W}"])
        asked = run(self.game.priority(), "Cast Spell 0", "2", "Pass", "Pass")[0]
        self.assertEqual([o.label for o in asked[1].options], ["X = 0", "X = 1", "X = 2"])

    def test_the_sources_are_used_in_their_order(self):
        """The same lands in another order are tapped in another order."""
        first, second = self.start("forest", "forest", costs=["{1}"])
        self.game.available_actions(0)
        for land in (first, second):
            self.game.state.zone("battlefield").sort(key=lambda id: id != land.id)
            action, = self.spells()
            way, = announce.payments(self.game, action, ["1"])
            self.assertEqual([step["ability"]["object"] for step in way["steps"]], [land.id])
