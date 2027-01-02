"""Wordings of big balls casino: protection from spells by color, copies of creatures and abilities, casting what was just exiled, and mana."""
import unittest

from magic3.engine import announce, combat
from magic3.engine.combat import Attack
from tests.test_engine import card, names, run
from tests.test_exiled_cards import Exiled
from tests.test_parser import parse


def colored(name, types, cost, text, colors, **details):
    made = card(name, types, cost, text, **details)
    made["faces"][0]["colors"] = list(colors)
    return made


MORE = {"big": card("Big", "Creature", "{5}", "", pt=(5, 5)), "small": card("Small", "Creature", "{1}", "", pt=(1, 1)),
        "flyer": card("Flyer", "Creature", "{1}", "Flying", pt=(1, 1), keywords=["Flying"]),
        "reacher": card("Reacher", "Creature", "{1}", "Reach", pt=(1, 1), keywords=["Reach"]),
        "relic": card("Relic", "Artifact", "{2}", ""), "shrine": card("Shrine", "Enchantment", "{2}", ""),
        "island": card("Island", "Land", supertypes=["Basic"], subtypes=["Island"], text="({T}: Add {U}.)"),
        "greeter": card("Greeter", "Creature", "{3}", "When Greeter enters, you gain 1 life.", pt=(3, 3)),
        "bolt": colored("Bolt", "Instant", "{1}", "Bolt deals 3 damage to any target.", "R"),
        "blue-bolt": colored("Blue Bolt", "Instant", "{1}", "Blue Bolt deals 3 damage to any target.", "U"),
        "blue-shooter": colored("Blue Shooter", "Artifact", "{1}", "{T}: Blue Shooter deals 1 damage to any target.", "U"),
        "blue-no": colored("Blue No", "Instant", "{1}", "Counter target spell.", "U"),
        "white-no": colored("White No", "Instant", "{1}", "Counter target spell.", "W"),
        "toss": card("Toss", "Sorcery", "{1}", "As an additional cost to cast this spell, discard a card.\nYou gain 1 life."),
        "rite": card("Rite", "Sorcery", "{1}", "You gain 1 life."), "trick": card("Trick", "Instant", "{1}", "You gain 1 life.")}


class Case(Exiled):
    def begin(self, text, types="Instant", players=2, cost="{G}", **details):
        size = {"pt": (2, 2)} if types == "Creature" else {}
        self.assertEqual(parse(text, types, **size, **details).problems, [], text)
        self.new_game(players, **MORE, tester=card("Tester", types, cost, text, **size, **details))

    def auto(self, steps, *wanted):
        """Takes the first option that has one of these words, and otherwise passes or takes the first. Returns what was asked."""
        asked = []
        try:
            decision = next(steps)
            while True:
                asked.append(decision)
                option = next((o for word in wanted for o in decision.options if word in o.label), None) or \
                    next((o for o in decision.options if o.label == "Pass"), decision.options[0])
                decision = steps.send(option.id)
        except StopIteration:
            return asked

    def go(self, *wanted):
        """Everything on the stack resolves."""
        asked = self.auto(self.game.settle(), *wanted)
        while self.game.state.zone("stack"):
            asked += self.auto(self.game.resolve_top(), *wanted)
            asked += self.auto(self.game.settle(), *wanted)
        return asked

    def spell(self, key, player, *targets, slot=1):
        """A spell on the stack with these targets, as though it had just been cast."""
        obj = self.put(key, player, "stack")
        obj.choices = {"targets": [{"object": t.id, "slot": slot, "mode": None} for t in targets], "x": 0}
        return obj

    def resolve_tester(self, *wanted):
        """The Tester, which has no targets, resolves as a spell."""
        self.spell("tester", 0)
        return self.auto(self.game.resolve_top(), *wanted)

    def play(self, key, mana, *wanted, player=0):
        """Casts this from hand and leaves it on the stack."""
        self.put(key, player, "hand")
        self.pool(mana, player)
        found = [a for a in self.game.available_actions(player) if a["card"] == key and a["action"] == "cast"]
        self.assertTrue(found, f"{key} can't be cast")
        return self.auto(self.game.cast(found[0]), *wanted)

    def may_target(self, key, player):
        """What this spell, or this permanent's first ability, could target."""
        spell = "Instant" in self.cards[key]["faces"][0]["types"]
        source = self.put(key, player, "hand" if spell else "battlefield")
        about = {"ability": "spell", "card": key} if spell else {"ability": f"{key}-1"}
        found, = announce.candidates(self.game, [{**about, "source": source.id, "controller": player, "targeted": True}])
        return {c["player"] if "player" in c else self.game.state.objects[c["object"]].key for c in found[1]}

    def enters_field(self, obj, *wanted):
        self.auto(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), *wanted)
        self.go(*wanted)
        return self.game.state.objects.get(self.game.state.became[obj.id])

    def field(self, player=0):
        return sorted(o.key for o in self.game.state.permanents() if self.game.look(o)["controller"] == player)

    def end_step(self):
        self.game.state.steps = ["end"]
        return self.auto(self.game._play_steps())


class SpellsOfAColorTest(Case):
    VEIL = ("Spells you control can't be countered by blue or black spells this turn, and creatures you control can't be the targets of blue "
            "or black spells this turn.")
    SUMMER = ("Draw a card if an opponent has cast a blue or black spell this turn. Spells you control can't be countered this turn. "
              "You and permanents you control gain hexproof from blue and from black until end of turn.")

    def counters(self, key):
        """Whether this counters a spell of player 0."""
        mine = self.put("big", 0, "stack")
        self.spell(key, 1, mine)
        self.auto(self.game.resolve_top())
        if mine.id not in self.game.state.objects:
            return True
        self.game.state.remove(mine)
        return False

    def test_701_6_spells_cant_be_countered_by_spells_of_a_color(self):
        self.begin(self.VEIL)
        self.assertTrue(self.counters("blue-no"))
        self.resolve_tester()
        self.assertEqual((self.counters("blue-no"), self.counters("white-no")), (False, True))
        self.game.expire("turn")
        self.assertTrue(self.counters("blue-no"))

    def test_611_2c_creatures_cant_be_targets_of_spells_of_a_color(self):
        self.begin(self.VEIL)
        self.resolve_tester()
        self.put("big"), self.put("small", 1), self.put("relic")  # one that arrives later is covered too
        self.assertEqual(self.may_target("blue-bolt", 1), {0, 1, "small"})
        self.assertEqual(self.may_target("blue-bolt", 0), {0, 1, "small"})
        self.assertEqual(self.may_target("bolt", 1), {0, 1, "small", "big"})
        self.assertEqual(self.may_target("blue-shooter", 1), {0, 1, "small", "big"})  # an ability isn't a spell

    def test_702_11d_hexproof_from_colors_for_a_turn(self):
        self.begin(self.SUMMER)
        self.put("big"), self.put("small", 1)
        self.resolve_tester()
        self.assertEqual(self.may_target("blue-bolt", 1), {1, "small"})
        self.assertEqual(self.may_target("blue-shooter", 1), {1, "small"})
        self.assertEqual(self.may_target("blue-bolt", 0), {0, 1, "small", "big"})
        self.assertEqual(self.may_target("bolt", 1), {0, 1, "small", "big"})
        self.assertFalse(self.counters("blue-no") or self.counters("white-no"))
        self.game.expire("turn")
        self.assertEqual(self.may_target("blue-bolt", 1), {0, 1, "small", "big"})

    def test_702_11d_hexproof_from_a_color_as_printed(self):
        self.begin("Hexproof from blue", "Creature", keywords=["Hexproof from", "Hexproof"])
        self.put("tester")
        self.assertEqual(self.may_target("blue-bolt", 1), {0, 1})
        self.assertEqual(self.may_target("blue-bolt", 0), {0, 1, "tester"})
        self.assertEqual(self.may_target("bolt", 1), {0, 1, "tester"})

    def test_611_2c_hexproof_from_colors_is_only_for_what_was_there(self):
        self.begin(self.SUMMER)
        self.resolve_tester()
        self.put("big")
        self.assertEqual(self.may_target("blue-bolt", 1), {1, "big"})

    def test_draw_if_an_opponent_cast_a_spell_of_a_color(self):
        for key, caster, drawn in (("blue-bolt", 1, 1), ("bolt", 1, 0), ("blue-bolt", 0, 0)):
            self.begin(self.SUMMER)
            self.library("forest", "forest")
            self.play(key, "G", player=caster)
            self.go()
            hand = self.hand()
            self.resolve_tester()
            self.assertEqual(self.hand() - hand, drawn, (key, caster))

    def test_one_target_spell_cant_be_countered(self):
        self.begin("{G}: Target spell can't be countered.", "Creature")
        self.put("tester")
        mine, other = self.put("big", 0, "stack"), self.put("small", 0, "stack")
        self.pool("G")
        self.auto(self.game._activate(next(a for a in self.game.available_actions(0) if a["action"] == "activate")), "Big")
        self.auto(self.game.resolve_top())
        for spell, kept in ((mine, True), (other, False)):
            self.do({"action": "counter", "object": spell.id})
            self.assertEqual(spell.id in self.game.state.objects, kept)

    def test_creature_spells_you_cast_this_turn(self):
        self.begin("Add {R} or {G}. Creature spells you cast this turn can't be countered.", "Sorcery")
        self.resolve_tester("Add G")
        self.assertEqual(self.game.state.players[0].pool, ["G"])
        for key, player, kept in (("small", 0, True), ("rite", 0, False), ("small", 1, False)):
            self.game.state.active = player
            self.play(key, "G", player=player)
            spell = self.game.state.zone("stack")[-1]
            self.do({"action": "counter", "object": spell})
            self.assertEqual(spell in self.game.state.objects, kept, (key, player))
            self.go()


class AuraTest(Case):
    COVER = ("Enchant creature\nEnchanted creature can't be blocked except by creatures with flying or reach.\n"
             "Enchanted creature can't be the target of spells or abilities your opponents control.")

    def cover(self):
        self.begin(self.COVER, "Enchantment", subtypes=["Aura"])
        big = self.put("big")
        self.put("tester").host = {"object": big.id}
        return big

    def test_509_1b_only_some_can_block_it(self):
        big = self.cover()
        for key in ("small", "flyer", "reacher"):
            self.put(key, 1)
        self.game.state.attacks = {big.id: Attack(1)}
        self.game.state.active, self.game.state.step = 0, "declare-blockers"
        asked = self.auto(combat.declare_blockers(self.game), "blocks")
        self.assertEqual({self.game.state.objects[o.data["object"]].key for d in asked for o in d.options if "object" in o.data}, {"flyer", "reacher"})

    def test_115_it_cant_be_a_target_for_opponents(self):
        self.cover()
        self.put("small")
        self.assertEqual(self.may_target("bolt", 1), {0, 1, "small"})
        self.assertEqual(self.may_target("bolt", 0), {0, 1, "small", "big"})


class EachMainPhaseTest(Case):
    CARPET = ("At the beginning of each of your main phases, if you haven't added mana with this ability this turn, you may add X mana of "
              "any one color, where X is the number of Islands target opponent controls.")

    def main(self, step, *wanted):
        """The mana that it adds as this phase begins."""
        self.game.happened("begin-step", step=step, player=self.game.state.active)
        self.game._react()
        self.go(*wanted)
        pool, self.game.state.players[0].pool = self.game.state.players[0].pool, []
        return pool

    def grow(self, islands=2):
        self.begin(self.CARPET, "Enchantment")
        self.put("tester")
        for _ in range(islands):
            self.put("island", 1)

    def test_505_1_once_in_either_main_phase(self):
        self.grow()
        self.assertEqual(self.main("main-1", "Yes", "Red"), ["R", "R"])
        self.assertEqual(self.main("main-2", "Yes", "Red"), [])
        self.game.expire("turn")
        self.assertEqual(self.main("main-2", "Yes", "Red"), ["R", "R"])

    def test_it_may_wait_for_the_second(self):
        self.grow()
        self.assertEqual(self.main("main-1", "Don't"), [])
        self.assertEqual(self.main("main-2", "Yes", "Red"), ["R", "R"])

    def test_no_mana_was_added_if_there_are_no_islands(self):
        self.grow(0)
        self.assertEqual(self.main("main-1", "Yes", "Red"), [])
        self.put("island", 1)
        self.assertEqual(self.main("main-2", "Yes", "Red"), ["R"])

    def test_not_in_an_opponents_main_phase(self):
        self.grow()
        self.game.state.active = 1
        self.assertEqual(self.main("main-1", "Yes", "Red"), [])


class CastNowTest(Case):
    CHANDRA = "Exile the top card of your library. You may cast that card. If you don't, Tester deals 2 damage to each opponent."
    EMBLEM = 'You get an emblem with "Whenever you cast a spell, this emblem deals 5 damage to any target."'

    def flip(self, top, mana, wanted):
        self.begin(self.CHANDRA, "Sorcery")
        self.library("forest", top)
        self.pool(mana)
        self.spell("tester", 0)
        self.auto(self.game.resolve_top(), wanted)

    def test_608_2g_it_is_cast_for_its_cost(self):
        self.flip("small", "GG", "Cast Small")
        self.assertEqual((self.game.state.players[0].pool, self.life(1), names(self.game, "stack")), (["G"], 40, ["small"]))

    def test_608_2g_damage_if_it_isnt_cast(self):
        for top, mana, wanted in (("small", "G", "Don't"), ("small", "", "Cast"), ("forest", "G", "Cast")):
            self.flip(top, mana, wanted)
            self.assertEqual((self.life(1), self.life(), names(self.game, "exile")), (38, 40, [top]), top)

    def test_it_cant_be_cast_later(self):
        self.flip("small", "G", "Don't")
        self.assertEqual(self.offers(), [])

    def test_114_4_an_emblem_that_triggers(self):
        self.begin(self.EMBLEM, "Sorcery")
        self.resolve_tester(), self.resolve_tester()  # two emblems
        self.game.expire("turn")
        self.play("rite", "G")
        self.go("Player 1")
        self.assertEqual(self.life(1), 30)
        self.game.state.active = 1
        self.play("rite", "G", player=1)
        self.go("Player 1")
        self.assertEqual(self.life(1), 31)


class CopyTest(Case):
    def test_614_12_a_copy_until_end_of_turn_as_it_enters(self):
        self.begin("{T}: Add {R}.\nAs Tester enters, you may have it become a copy of any creature on the battlefield until end of turn, except it has haste.",
                   "Artifact")
        self.put("greeter", 1)
        for choice, kinds in (("Greeter", ["Creature"]), ("Copy nothing", ["Artifact"])):
            there = self.enters_field(self.put("tester", zone="hand"), choice)
            self.assertEqual((self.seen(there)["types"], self.life()), (kinds, 41))
            self.assertEqual("haste" in self.seen(there)["keywords"], choice == "Greeter")
            self.game.expire("turn")
            self.assertEqual((self.seen(there)["types"], self.seen(there)["name"]), (["Artifact"], "Tester"))
            self.assertNotIn("haste", self.seen(there)["keywords"])

    def test_five_tokens(self):
        self.begin("Create five tokens that are copies of target creature you control. They gain haste. Sacrifice them at the beginning of the next end step.",
                   "Sorcery")
        self.spell("tester", 0, self.put("greeter"))
        self.go()
        self.assertEqual((self.tokens(), self.life()), (["greeter"] * 5, 45))
        self.assertTrue(all("haste" in self.seen(o)["keywords"] for o in self.game.state.permanents() if o.card.token))
        self.end_step()
        self.assertEqual(self.field(), ["greeter"])

    def test_as_many_as_the_spells_cast_this_turn(self):
        self.begin("At the beginning of combat on your turn, create X tokens that are copies of another target creature you control, where X is one plus "
                   "the number of instant and sorcery spells you've cast this turn. They gain haste. Exile them at the beginning of the next end step.", "Creature")
        self.put("tester"), self.put("greeter")
        for key, player in (("rite", 0), ("trick", 0), ("small", 0), ("trick", 1)):
            self.play(key, "G", player=player), self.go()
        self.game.happened("begin-step", step="begin-combat", player=0)
        self.game._react()
        self.go("Greeter")
        self.assertEqual(self.tokens(), ["greeter"] * 3)
        self.end_step()
        self.assertEqual(self.field(), ["greeter", "small", "tester"])

    def test_one_for_each_target(self):
        self.begin("Strive — This spell costs {2} more to cast for each target beyond the first.\nChoose any number of target creatures you control. For each of "
                   "them, create a token that's a copy of that creature, except it has haste. Exile those tokens at the beginning of the next end step.", "Sorcery")
        for key in ("big", "small", "greeter"):
            self.put(key)
        self.play("tester", "GGG", "Big", "Greeter", "No more")
        self.assertEqual(self.game.state.players[0].pool, [])
        self.go()
        self.assertEqual(sorted(self.tokens()), ["big", "greeter"])
        self.assertTrue(all("haste" in self.seen(o)["keywords"] for o in self.game.state.permanents() if o.card.token))
        self.end_step()
        self.assertEqual(self.field(), ["big", "greeter", "small"])

    def test_707_10_a_copy_of_an_ability(self):
        self.begin("Copy target instant spell, sorcery spell, activated ability, or triggered ability. You may choose new targets for the copy.")
        ability = self.game.state.add_ability(1, {"ability": "greeter-1", "source": self.put("greeter", 1).id})
        creature, trick = self.put("big", 1, "stack"), self.put("trick", 1, "stack")
        tester = self.put("tester", zone="hand")
        found, = announce.candidates(self.game, [{"ability": "spell", "card": "tester", "source": tester.id, "controller": 0, "targeted": True}])
        self.assertEqual({c["object"] for c in found[1]}, {ability.id, trick.id})
        self.game.state.remove(creature), self.game.state.remove(trick)
        self.spell("tester", 0, ability)
        self.go()
        self.assertEqual((self.life(0), self.life(1)), (41, 41))


class NameTest(Case):
    PROJECT = ("Whenever a nontoken creature you control enters, if it doesn't have the same name as another creature you control or a creature card in "
               "your graveyard, draw a card.")

    def project(self):
        self.begin(self.PROJECT, "Enchantment")
        self.put("tester")
        self.library(*["forest"] * 5)

    def test_201_2_the_same_name(self):
        for drawn, *before in ((1,), (1, ("battlefield", 0, "small"), ("graveyard", 0, "small")), (1, ("battlefield", 1, "big"), ("graveyard", 1, "big")),
                               (0, ("battlefield", 0, "big")), (0, ("graveyard", 0, "big"))):
            self.project()
            for zone, player, key in before:
                self.put(key, player, zone)
            self.enters_field(self.put("big", zone="library"))
            self.assertEqual(self.hand(), drawn, before)

    def test_603_4_it_is_checked_again(self):
        self.project()
        self.do({"action": "move", "object": self.put("big", zone="hand").id, "to": "battlefield"})
        self.auto(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)
        self.put("big", zone="graveyard")
        self.auto(self.game.resolve_top())
        self.assertEqual(self.hand(), 0)

    def test_603_4_it_doesnt_trigger_at_all(self):
        self.project()
        self.put("big", zone="graveyard")
        self.do({"action": "move", "object": self.put("big", zone="hand").id, "to": "battlefield"})
        self.auto(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_708_2_face_down_creatures_have_no_name(self):
        self.project()
        for _ in range(2):
            top = self.put("small", zone="hand")
            self.auto(self.game.carry_out([{"action": "move", "object": top.id, "to": "battlefield", "face-down": "manifest"}]))
            self.go()
        self.assertEqual(self.hand(), 2)


class CommandZoneTest(Case):
    """The commander here is a Bear."""
    TEXT = ("When Tester enters, you may put a commander you own from the command zone onto the battlefield. It gains haste. Return it to the command "
            "zone at the beginning of the next end step.")

    def borrow(self):
        self.begin(self.TEXT, "Creature")
        self.enters_field(self.put("tester", zone="hand"), "Yes", "Bear")
        return next(o for o in self.game.state.permanents() if o.key == "bear")

    def test_a_commander_for_a_turn(self):
        bear = self.borrow()
        self.assertIn("haste", self.seen(bear)["keywords"])
        self.assertEqual(names(self.game, "command", 0), [])
        self.end_step()
        self.assertEqual((names(self.game, "command", 0), self.field()), (["bear"], ["tester"]))
        self.assertFalse(any(self.game.state.players[0].commander_casts.values()))  # it wasn't cast

    def test_400_7_it_stays_where_it_went(self):
        bear = self.borrow()
        self.auto(self.game.carry_out([{"action": "move", "object": bear.id, "to": "hand"}]), "Leave it")
        self.end_step()
        self.assertEqual((names(self.game, "command", 0), names(self.game, "hand", 0)), ([], ["bear"]))

    def test_nobody_is_there(self):
        self.borrow()
        self.enters_field(self.put("tester", zone="hand"), "Yes")
        self.assertEqual(self.field(), ["bear", "tester", "tester"])


class BlitzTest(Case):
    def blitz(self, how="Cast Tester (blitz)"):
        self.begin("Blitz {1}{R}", "Creature", keywords=["Blitz"])
        self.library("forest", "forest")
        self.put("tester", zone="hand")
        self.pool("GGR")
        run(self.game.priority(), how, "Pass", "Pass")
        return next(o for o in self.game.state.permanents() if o.key == "tester")

    def test_702_152a_haste_a_card_and_a_sacrifice(self):
        tester = self.blitz()
        self.assertEqual(self.game.state.players[0].pool, ["G"])
        self.assertIn("haste", self.seen(tester)["keywords"])
        self.end_step()
        self.assertEqual((names(self.game, "graveyard", 0), self.hand()), (["tester"], 1))

    def test_702_152a_it_draws_whenever_it_dies(self):
        self.do({"action": "destroy", "object": self.blitz().id})
        self.go()
        self.assertEqual(self.hand(), 1)

    def test_702_152a_not_if_it_was_cast_for_its_mana_cost(self):
        tester = self.blitz("Cast Tester {G}")
        self.assertNotIn("haste", self.seen(tester)["keywords"])
        self.end_step()
        self.assertEqual((self.field(), self.hand()), (["tester"], 0))

    def test_701_21a_someone_else_who_controls_it_doesnt_sacrifice_it(self):
        self.blitz().controller = 1
        self.end_step()
        self.assertEqual(self.field(1), ["tester"])


class FoundTest(Case):
    CLANS = ("Search your library for three creature cards and reveal them. If you reveal three cards with different names, choose one of them at random and put "
             "that card into your hand. Shuffle the rest into your library.")

    def search(self, library, *choices):
        self.begin(self.CLANS)
        self.library(*library)
        self.spell("tester", 0)
        run(self.game.resolve_top(), *choices)
        return names(self.game, "hand", 0), len(self.game.state.library(0))

    def test_one_of_three_at_random(self):
        hand, left = self.search(["big", "small", "greeter", "forest"], "Big", "Small", "Greeter")
        self.assertEqual((len(hand), left), (1, 3))
        self.assertIn(hand[0], ("big", "small", "greeter"))
        self.assertEqual(sum(e["action"] == "reveal" for e in self.game.log), 3)

    def test_201_2_nothing_without_three_different_names(self):
        self.assertEqual(self.search(["big", "big", "greeter", "forest"], "Big", "Big", "Greeter"), ([], 4))
        self.assertEqual(self.search(["big", "small", "forest"], "Big", "Small", "Find nothing"), ([], 3))


class HandManaTest(Case):
    def ape(self, *others):
        self.begin("Exile this card from your hand: Add {R}.", "Creature", cost="{R}")
        for key in ("tester", *others):
            self.put(key, zone="hand")

    def cast_first(self, key):
        self.auto(self.game.cast(next(a for a in self.game.available_actions(0) if a["card"] == key and a["action"] == "cast")))

    def test_605_1a_mana_from_hand(self):
        self.ape("trick")
        self.cast_first("trick")
        self.assertEqual((names(self.game, "exile"), names(self.game, "hand", 0), self.game.state.players[0].pool), (["tester"], [], []))

    def test_605_3a_a_player_may_use_it_at_any_time(self):
        self.ape()
        run(self.game.priority(), "Exile Tester for {R}", "Pass", "Pass")
        self.assertEqual(names(self.game, "exile"), ["tester"])

    def test_601_2a_it_doesnt_pay_for_itself(self):
        self.ape()
        self.assertEqual(self.offers(), [])
        self.put("tester", zone="hand")
        self.cast_first("tester")
        self.assertEqual((names(self.game, "exile"), names(self.game, "hand", 0), names(self.game, "stack")), (["tester"], [], ["tester"]))

    def test_601_2h_it_cant_be_discarded_for_the_same_spell(self):
        self.ape("toss")
        self.assertEqual(self.offers(), [])
        self.put("big", zone="hand")
        self.assertEqual(self.offers(), ["toss"])
        self.cast_first("toss")
        self.assertEqual((names(self.game, "exile"), names(self.game, "graveyard", 0)), (["tester"], ["big"]))

    def test_only_from_its_owners_hand(self):
        self.ape("trick")
        self.game.state.move(self.game.state.objects[self.game.state.zone("hand", 0)[0]], "graveyard")
        self.put("tester"), self.put("tester", 1, "hand")
        self.assertEqual(self.offers(), [])

    def test_what_is_used_up_pays_last(self):
        self.ape("trick")
        self.put("forest")
        self.cast_first("trick")
        self.assertEqual(names(self.game, "exile"), [])


class BlockedByItTest(Case):
    def test_608_2h_what_it_blocked_is_remembered_once_it_is_sacrificed(self):
        self.begin("Defender\n{R}, Sacrifice Tester: It deals 2 damage to target creature it's blocking.", "Creature", keywords=["Defender"])
        tester, big, small = self.put("tester"), self.put("big", 1), self.put("small", 1)
        self.game.state.attacks = {o.id: Attack(0) for o in (big, small)}
        self.game.state.attacks[big.id].blockers = [tester.id]
        self.game.state.active, self.game.state.step = 1, "declare-blockers"
        self.pool("R")
        asked = self.auto(self.game._activate(next(a for a in self.game.available_actions(0) if a["action"] == "activate")))
        self.assertEqual([len(d.options) for d in asked if d.kind == "target"], [1])
        self.assertEqual(self.field(), [])
        self.go()
        self.assertEqual((big.damage, small.damage), (2, 0))


class ManyTargetsTest(Case):
    def test_601_2c_one_of_each_kind(self):
        self.begin("Destroy target artifact, target creature, target enchantment, and target land.", "Sorcery")
        for key in ("relic", "big", "shrine"):
            self.put(key, 1)
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(self.offers(), [])
        self.put("island", 1)
        self.play("tester", "G")
        self.go()
        self.assertEqual(self.field(1), [])


if __name__ == "__main__":
    unittest.main()
