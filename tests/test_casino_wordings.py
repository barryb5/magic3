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


if __name__ == "__main__":
    unittest.main()
