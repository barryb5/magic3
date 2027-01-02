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
