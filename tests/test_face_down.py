"""Face-down spells and permanents: morph, disguise, manifest and cloak (rules 708, 702.37, 702.168, 701.40 and 701.58)."""
import unittest

from tests.test_engine import run
from tests.test_wordings import Wordings

BLANK = ("", ["Creature"], [], [], 0, 2, 2)


class FaceDown(Wordings):
    def start(self, text="Morph {1}{G}", types="Creature", cost="{3}{G}", pt=(4, 5), **details):
        self.custom(text, types, cost, pt=pt if "Creature" in types else None, **{"subtypes": ["Elf"] if types == "Creature" else [], **details})
        self.library()

    def library(self, *keys, player=0):
        """The last is on top."""
        for id in list(self.game.state.library(player)):
            self.game.state.remove(self.game.state.objects[id])
        return [self.put(key, player, "library") for key in keys]

    def put_down(self, key="tester", how="morph", player=0):
        """This card, face down on the battlefield."""
        obj = self.put(key, player, "hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield", "controller": player, "face-down": how})
        new = self.game.state.objects[self.game.state.became[obj.id]]
        new.ready = True
        return new

    def looks(self, obj):
        seen = self.seen(obj)
        return tuple(seen[slot] for slot in ("name", "types", "subtypes", "colors", "mana-value", "power", "toughness"))

    def ups(self, player=0):
        return [self.game.label(a) for a in self.game.available_actions(player) if a["action"] == "turn-face-up"]

    def turn_up(self, *choices, passes=1):
        run(self.game.priority(), "face up", *choices, *["Pass"] * passes)

    def last(self):
        return self.game.state.objects[self.game.state.zone("battlefield")[-1]]


class MorphTest(FaceDown):
    def cast_down(self, *passes):
        self.put("tester", zone="hand")
        self.pool("GGG")
        run(self.game.priority(), "Cast Tester (morph) {3}", *(passes or ["Pass", "Pass"]))

    def test_702_37c_cast_for_three_as_a_blank_2_2(self):
        self.start("Morph {1}{G}\nFlying", keywords=["Morph", "Flying"])
        self.cast_down()
        self.assertEqual(self.looks(self.last()), BLANK)
        self.assertEqual(self.seen(self.last())["keywords"], [])

    def test_708_4_the_spell_is_blank_too(self):
        self.start("Morph {1}{G}\nWhen you cast this spell, draw a card.")
        self.put("sol-ring", 1)
        self.put("tester", zone="hand")
        self.pool("GGG")
        steps = self.game.priority()
        decision = next(steps)
        steps.send(next(o.id for o in decision.options if "(morph)" in o.label))
        spell = self.game.state.objects[self.game.state.zone("stack")[-1]]
        self.assertEqual((spell.printed["name"], spell.printed["subtypes"], spell.mana_value, spell.key), ("", [], 0, "face-down"))
        self.assertEqual(len(self.game.state.zone("stack")), 1)  # its own ability doesn't see it

    def test_702_37e_it_is_turned_up_for_its_morph_cost_without_the_stack(self):
        self.start()
        self.put_down()
        self.assertEqual(self.ups(), [])
        self.pool("GG")
        self.assertEqual(self.ups(), ["Turn Tester face up {1}{G}"])
        self.assertEqual(self.ups(1), [])
        self.turn_up()
        self.assertEqual(self.looks(self.last()), ("Tester", ["Creature"], ["Elf"], [], 4, 4, 5))
        self.assertEqual((self.game.state.players[0].pool, self.ups()), ([], []))

    def test_116_2b_whenever_a_player_has_priority(self):
        self.start()
        self.put_down()
        self.pool("GG")
        self.game.state.active, self.game.state.step = 1, "declare-blockers"
        self.assertEqual(len(self.ups()), 1)

    def test_only_when_a_sorcery_could_be_cast_even_if_the_card_has_flash(self):
        self.start("Flash\nMorph {1}{G}", keywords=["Flash", "Morph"])
        self.put("tester", zone="hand")
        self.pool("GGGG")
        self.game.state.active = 1
        self.assertEqual(self.offered(), ["Cast Tester {3}{G}"])

    def test_702_37b_megamorph_adds_a_counter(self):
        self.start("Megamorph {G}")
        self.put_down()
        self.pool("G")
        self.turn_up()
        self.assertEqual(self.size(self.last()), (5, 6))

    def test_708_3_it_does_not_enter_with_or_trigger_anything(self):
        self.start("This creature enters with two +1/+1 counters on it.\nWhen this creature enters, draw a card.\nMorph {G}")
        obj = self.put_down()
        run(self.game.settle())
        self.assertEqual((obj.tapped, dict(obj.counters), self.game.state.zone("stack")), (False, {}, []))
        self.pool("G")
        self.turn_up()  # nor as it is turned up (rule 708.8)
        self.assertEqual((self.hand(), self.size(obj)), (0, (4, 5)))

    def test_708_8_what_applied_to_it_still_does(self):
        self.start()
        obj = self.put_down()
        self.do({"action": "add-counters", "object": obj.id, "counters": {"+1/+1": 1}})
        obj.damage = 2
        self.pool("GG")
        self.turn_up()
        self.assertEqual((self.size(obj), obj.damage), ((5, 6), 2))

    def test_the_other_costs_of_morph(self):
        self.start("Morph—Discard a card.")
        self.put_down()
        self.assertEqual(self.ups(), [])
        self.put("bear", zone="hand")
        self.turn_up("Bear")
        self.assertEqual((self.graveyard(), self.looks(self.last())[0]), (["bear"], "Tester"))
        self.start("Morph—Pay 5 life.")
        self.put_down()
        self.turn_up()
        self.assertEqual((self.life(), self.looks(self.last())[0]), (35, "Tester"))

    def test_702_37f_x_in_a_morph_cost(self):
        self.start("Morph {X}{G}\nWhen this creature is turned face up, draw X cards.")
        self.put_down()
        self.library("bear", "bear", "bear")
        self.pool("GGG")
        self.turn_up("X = 2", passes=2)
        self.assertEqual(self.hand(), 2)

    def test_708_9_it_dies_as_a_blank_creature_and_is_known_afterwards(self):
        self.start("Morph {G}\nWhen this creature dies, draw a card.")
        obj = self.put_down()
        self.library("bear")
        self.do({"action": "destroy", "object": obj.id})
        run(self.game.settle())
        self.assertEqual((self.graveyard(), self.game.state.zone("stack")), (["tester"], []))

    def test_707_2_a_copy_of_it_is_a_blank_2_2(self):
        self.start()
        obj = self.put_down(how="disguise")
        self.do({"action": "create-token", "player": 0, "count": 1, "copy": obj.id})
        self.assertEqual(self.looks(self.last()), BLANK)
        self.assertEqual((self.seen(self.last())["keywords"], self.ups()), (["ward-2"], []))

    def test_708_10_becoming_a_copy_shows_once_it_is_face_up(self):
        self.start()
        obj, bear = self.put_down(), self.put("bear", 1)
        self.do({"action": "become-copy", "object": obj.id, "copy": bear.id})
        self.assertEqual(self.looks(obj), BLANK)
        self.pool("GGGG")
        self.assertEqual(self.ups(), [])  # a bear has no morph
        self.do({"action": "turn-face-up", "object": obj.id})
        self.assertEqual(self.looks(obj)[0], self.cards["bear"]["name"])

    def test_a_morph_commander_costs_two_more_each_time(self):
        self.start()
        obj = self.put("tester", zone="command")
        obj.card.commander = True
        self.game.state.players[0].commander_casts[obj.card.id] = 1
        self.pool("GGGGG")
        self.assertIn("Cast Tester (morph) {3}{2}", self.offered())

    def test_disguise_has_ward(self):
        self.start("Disguise {G}")
        self.put("tester", zone="hand")
        self.pool("GGG")
        run(self.game.priority(), "Cast Tester (disguise) {3}", "Pass", "Pass")
        self.assertEqual((self.looks(self.last()), self.seen(self.last())["keywords"]), (BLANK, ["ward-2"]))

    def test_702_21a_the_ward_works(self):
        self.start("Disguise {G}")
        obj = self.put_down(how="disguise")
        self.put("lightning-bolt", 1, "hand")
        self.pool("R", 1)
        self.game.state.active = 1
        run(self.game.priority(), "Cast Lightning Bolt", f"#{obj.id}", "Pass", "Pass", "Pass", "Pass")
        self.assertIn(obj.id, self.game.state.objects)


class TurnedUpTest(FaceDown):
    def test_when_it_is_turned_face_up(self):
        self.start("Morph {G}\nWhen this creature is turned face up, draw a card.")
        self.put_down()
        self.library("bear")
        self.pool("G")
        self.turn_up(passes=2)
        self.assertEqual(self.hand(), 1)

    def test_enters_or_is_turned_face_up(self):
        self.start("Morph {G}\nWhen this creature enters or is turned face up, draw a card.")
        self.library("bear", "bear")
        self.enter("tester")
        self.assertEqual(self.hand(), 1)
        self.put_down()
        self.pool("G")
        self.turn_up(passes=2)
        self.assertEqual(self.hand(), 2)

    def test_whenever_a_permanent_you_control_is(self):
        self.start("Morph {G}\nWhenever a permanent you control is turned face up, you gain 1 life.")
        self.put("tester")
        mine, theirs = self.put_down(), self.put_down(player=1)
        for obj in (mine, theirs):
            self.do({"action": "turn-face-up", "object": obj.id})
        run(self.game.settle(), "tester-1")
        self.assertEqual([self.game.state.objects[id].controller for id in self.game.state.zone("stack")], [0, 0, 1])  # each sees its own player's

    def test_whenever_you_turn_one_face_up(self):
        self.start("Whenever you turn a permanent face up, put a +1/+1 counter on it.\nMorph {G}")
        self.put("tester")
        obj = self.put_down("bear", "manifest")
        self.do({"action": "turn-face-up", "object": obj.id})
        self.resolve()
        self.assertEqual(self.size(obj), (3, 3))

    def test_708_11_counters_as_it_is_turned_face_up(self):
        self.start("As this creature is turned face up, put five +1/+1 counters on it.\nMorph {G}", pt=(0, 0))
        self.put_down()
        self.pool("G")
        self.turn_up()
        self.assertEqual(self.size(self.last()), (5, 5))

    def test_603_2d_again(self):
        self.start("Morph {G}\nWhen this creature is turned face up, you gain 1 life.\nIf turning a face-down permanent face up causes a "
                   "triggered ability of a permanent you control to trigger, that ability triggers an additional time.")
        self.put_down()
        self.pool("G")
        self.turn_up(passes=3)
        self.assertEqual(self.life(), 42)

    def test_turning_things_up_and_down(self):
        self.start("Turn target face-down creature face up.", "Sorcery")
        obj, _ = self.put_down("bear", "manifest"), self.put("bear", 1)
        self.cast("tester", "GGGG", f"#{obj.id}")
        self.assertEqual(self.looks(obj)[0], self.cards["bear"]["name"])
        self.start("Turn target creature face down.", "Instant")
        bear = self.put("bear", 1)
        self.cast("tester", "GGGG", f"#{bear.id}")
        self.assertEqual((self.looks(bear), self.ups(1)), (BLANK, []))

    def test_712_13_a_double_faced_permanent_stays_up(self):
        self.start()
        obj = self.put("bear")
        obj.card.data = {**obj.card.data, "layout": "transform", "faces": obj.card.data["faces"] * 2}
        self.do({"action": "turn-face-down", "object": obj.id})
        self.assertNotEqual(self.looks(obj), BLANK)

    def test_712_12a_a_face_down_one_does_not_transform(self):
        self.start()
        obj = self.put_down("bear", "manifest")
        obj.card.data = {**obj.card.data, "layout": "transform", "faces": obj.card.data["faces"] * 2}
        self.do({"action": "transform", "object": obj.id})
        self.assertEqual((obj.face, self.looks(obj)), (0, BLANK))


class ManifestTest(FaceDown):
    def test_701_40a_the_top_card(self):
        self.start("Manifest the top card of your library.", "Sorcery")
        self.library("forest", "bear")
        self.cast("tester", "GGGG")
        self.assertEqual((self.looks(self.last()), len(self.game.state.library(0))), (BLANK, 1))
        self.pool("GG")
        self.turn_up()
        self.assertEqual(self.looks(self.last())[0], self.cards["bear"]["name"])

    def test_701_40b_not_if_it_is_no_creature(self):
        self.start("Manifest the top two cards of your library.", "Sorcery")
        self.library("sol-ring", "forest")
        self.cast("tester", "GGGG")
        self.pool("GGGG")
        self.assertEqual((len(self.game.state.zone("battlefield")), self.ups()), (2, []))

    def test_701_40g_an_instant_is_shown_and_stays_down(self):
        self.start()
        obj = self.put_down("lightning-bolt", "manifest")
        self.do({"action": "turn-face-up", "object": obj.id})
        self.assertEqual(self.looks(obj), BLANK)
        done = [event["action"] for event in self.game.log]
        self.assertIn("reveal", done)
        self.assertNotIn("turn-face-up", done)

    def test_701_40c_with_morph_either_cost_will_do(self):
        self.start()
        self.put_down(how="manifest")
        self.pool("GGGG")
        self.assertEqual(self.ups(), ["Turn Tester face up {1}{G}", "Turn Tester face up {3}{G}"])

    def test_cloak(self):
        self.start("Cloak the top card of your library.", "Sorcery")
        self.library("bear")
        self.cast("tester", "GGGG")
        self.assertEqual((self.looks(self.last()), self.seen(self.last())["keywords"]), (BLANK, ["ward-2"]))

    def test_its_controller_manifests(self):
        self.start("Exile target creature. Its controller manifests the top card of their library.", "Instant")
        self.library("bear", player=1)
        bear = self.put("bear", 1)
        self.cast("tester", "GGGG", f"#{bear.id}")
        self.assertEqual((self.looks(self.last()), self.last().controller), (BLANK, 1))

    def test_701_62a_manifest_dread_then_counters(self):
        self.start("Manifest dread, then put two +1/+1 counters on that creature.", "Sorcery")
        self.library("forest", "sol-ring", "bear")
        self.put("tester", zone="hand")
        self.pool("GGGG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", self.cards["bear"]["name"], "Pass")
        self.assertEqual((self.size(self.last()), self.graveyard()), ((4, 4), ["sol-ring", "tester"]))

    def test_701_62b_whenever_you_manifest_dread(self):
        self.start("Whenever you manifest dread, draw a card.")
        self.put("tester")
        self.library("forest")
        self.do({"action": "manifest-dread", "player": 0}, choices=["Forest"])
        self.library("bear")
        self.resolve()
        self.assertEqual(self.hand(), 1)

    def test_cloaking_some_of_the_cards_looked_at(self):
        self.start("Look at the top three cards of your library, cloak two of them, and put the rest on the bottom of your library in a random order.",
                   "Sorcery")
        self.library("forest", "sol-ring", "bear")
        self.put("tester", zone="hand")
        self.pool("GGGG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Forest", "Sol Ring", "Pass")
        self.assertEqual([self.looks(obj) for obj in self.game.state.permanents()], [BLANK, BLANK])
        self.assertEqual([self.game.state.objects[id].key for id in self.game.state.library(0)], ["bear"])

    def test_from_hand(self):
        self.start("Manifest a card from your hand.", "Sorcery")
        self.put("sol-ring", zone="hand")
        self.put("tester", zone="hand")
        self.pool("GGGG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Sol Ring", "Pass")
        self.assertEqual(self.looks(self.last()), BLANK)

    def test_put_face_down_without_a_way_up(self):
        self.start("Put the top card of your library onto the battlefield face down.", "Sorcery")
        self.library("bear")
        self.cast("tester", "GGGG")
        self.pool("GGGG")
        self.assertEqual((self.looks(self.last()), self.ups()), (BLANK, []))


class DescribedTest(FaceDown):
    def test_face_down_creatures_you_control(self):
        self.start("Face-down creatures you control get +1/+1 and have flying.", "Enchantment")
        self.put("tester")
        obj, bear = self.put_down("bear", "manifest"), self.put("bear")
        self.assertEqual((self.size(obj), self.size(bear)), ((3, 3), (2, 2)))
        self.do({"action": "turn-face-up", "object": obj.id})
        self.assertEqual(self.size(obj), (2, 2))

    def test_whenever_a_face_down_creature_dies(self):
        self.start("Whenever a face-down creature you control dies, you gain 1 life.")
        self.put("tester")
        for obj in (self.put_down("bear", "manifest"), self.put("bear")):
            self.do({"action": "destroy", "object": obj.id})
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)

    def test_face_down_creature_spells_cost_less(self):
        self.start("Face-down creature spells you cast cost {1} less to cast.\nMorph {G}")
        self.put("tester")
        self.put("tester", zone="hand")
        self.pool("GGGG")
        self.assertEqual(self.offered(), ["Cast Tester {3}{G}", "Cast Tester (morph) {2}"])

    def test_spells_of_a_kind_it_does_not_have(self):
        self.start("Elf spells you cast cost {1} less to cast.\nMorph {G}")
        self.put("tester")
        self.put("tester", zone="hand")
        self.pool("GGGG")
        self.assertEqual(self.offered(), ["Cast Tester {2}{G}", "Cast Tester (morph) {3}"])

    def test_what_it_cannot_read_is_refused(self):
        for text in ("Morph—Reveal a white card.", "As this creature is turned face up, choose a color.", "Manifest a Forest.",
                     "Turn all your cards face down."):
            self.refuses(text)


class BotTest(FaceDown):
    def test_it_turns_a_better_creature_up(self):
        from magic3.bot.player import Bot
        self.start()
        self.put_down()
        self.lands(2)
        self.game.state.remove(self.game.state.objects[self.game.state.zone("command", 0)[0]])
        bot = Bot(self.game, 0)
        steps = self.game.priority()
        decision = next(steps)
        self.game.decision = decision
        self.assertIn("face up", decision.options[bot.choose(decision)].label)


if __name__ == "__main__":
    unittest.main()
