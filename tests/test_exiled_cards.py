"""Playing cards that something exiled: from another player's library, hidden away, or exiled until one fits."""
import unittest

from tests.test_engine import card, names, run
from tests.test_wordings import Wordings, parse

HIT = "Whenever Tester deals combat damage to a player, "
STEAL = "exile the top card of that player's library. Until end of turn, you may cast that card."


MORE = {"ornithopter": card("Ornithopter", "Creature", "{0}", "", pt=(0, 2))}


class Exiled(Wordings):
    def start(self, text, types="Creature", **extra):
        details = extra.pop("details", {})
        self.new_game(**MORE, tester=card("Tester", types, "{G}", text, **({"pt": (2, 2)} if types == "Creature" else {}), **details), **extra)
        return self.put("tester")

    def hit(self, tester, amount=2):
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": amount, "combat": True})
        self.resolve()

    def offers(self, player=0, action="cast"):
        return [a["card"] for a in self.game.available_actions(player) if a["action"] == action and a.get("from") != "command"]

    def library(self, *keys, player=0):
        """The last is on top."""
        self.game.state.library(player)[:] = []
        return [self.put(key, player, "library") for key in keys]


class StealTest(Exiled):
    def test_a_card_from_their_library(self):
        tester = self.start(HIT + "create a Treasure token and " + STEAL)
        self.library("forest", "lightning-bolt", player=1)
        self.hit(tester)
        self.assertEqual((names(self.game, "exile"), self.tokens()), (["lightning-bolt"], ["treasure"]))
        self.pool("R")
        self.pool("R", 1)
        self.assertEqual((self.offers(), self.offers(1)), (["lightning-bolt"], []))
        run(self.game.priority(), "Cast Lightning Bolt", "Player 1", "Pass", "Pass")
        self.assertEqual((self.life(1), names(self.game, "graveyard", 1)), (35, ["lightning-bolt"]))

    def test_only_this_turn(self):
        tester = self.start(HIT + STEAL)
        self.library("lightning-bolt", player=1)
        self.hit(tester)
        self.do({"action": "end-turn"})
        self.pool("R")
        self.assertEqual(self.offers(), [])

    def test_305_1_a_land_is_played_and_not_cast(self):
        tester = self.start(HIT + STEAL)
        self.library("forest", player=1)
        self.hit(tester)
        self.assertEqual(self.offers(action="play-land"), [])

    def test_an_empty_library(self):
        tester = self.start(HIT + "create a Treasure token and " + STEAL)
        self.library(player=1)
        self.hit(tester)
        self.assertEqual((names(self.game, "exile"), self.tokens()), ([], ["treasure"]))

    def test_other_ways_to_pay_are_refused(self):
        self.refuses(HIT + STEAL[:-1] + " and mana of any type can be spent to cast it.", pt=(1, 1))


class DashTest(Exiled):
    def dash(self, how="Cast Tester (dash)"):
        self.start("Dash {1}{R}", details={"keywords": ["Dash"]})
        self.game.state.remove(self.game.state.permanents()[0])
        self.put("tester", zone="hand")
        self.pool("GGR")
        run(self.game.priority(), how, "Pass", "Pass")
        return next(o for o in self.game.state.permanents() if o.key == "tester")

    def end_step(self):
        self.game.state.steps = ["end"]
        run(self.game._play_steps())

    def test_702_109a_it_has_haste_and_goes_back_to_hand(self):
        tester = self.dash()
        self.assertEqual(self.game.state.players[0].pool, ["G"])
        self.assertIn("haste", self.seen(tester)["keywords"])
        self.end_step()
        self.assertEqual((names(self.game, "hand", 0), names(self.game, "battlefield")), (["tester"], []))

    def test_702_109a_not_if_it_was_cast_for_its_mana_cost(self):
        tester = self.dash("Cast Tester {G}")
        self.assertNotIn("haste", self.seen(tester)["keywords"])
        self.end_step()
        self.assertEqual(names(self.game, "battlefield"), ["tester"])

    def test_400_7_not_if_it_left_and_came_back(self):
        tester = self.dash()
        self.do({"action": "move", "object": tester.id, "to": "exile"})
        self.do({"action": "move", "object": self.game.state.became[tester.id], "to": "battlefield"})
        self.end_step()
        self.assertEqual(names(self.game, "battlefield"), ["tester"])


HIDE = "Hideaway 4 (When this land enters, look at the top four cards of your library, exile one face down, then put the rest on the bottom in a random order.)"
PLAY = "{T}: You may play the exiled card without paying its mana cost if creatures you control have total power 10 or greater."


class HideawayTest(Exiled):
    def hide(self, *library, pick, text=PLAY, power=(5, 5)):
        self.start(HIDE + "\n" + text, "Land", details={"keywords": ["Hideaway"]}, big=card("Big", "Creature", "{9}", "", pt=(5, 5)))
        self.game.state.remove(self.game.state.permanents()[0])
        self.library(*library)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        self.resolve(pick)
        land = self.game.state.objects[self.game.state.became[obj.id]]
        for _ in power:
            self.put("big")
        return land

    def activate(self, land, *choices):
        """The ability resolves as though it had been activated at any time."""
        self.game.state.add_ability(0, {"ability": "tester-2", "source": land.id})
        return run(self.game.resolve_top(), *choices)[0]

    def play(self, *choices):
        run(self.game.priority(), "Activate Tester", "Pass", "Pass", *choices, *["Pass"] * (2 if choices and "Cast" in choices[0] else 0))

    def test_702_75a_one_is_exiled_and_the_rest_go_to_the_bottom(self):
        self.hide("sol-ring", "forest", "forest", "big", "forest", pick="Big")
        library = [self.game.state.objects[id].key for id in self.game.state.library(0)]
        self.assertEqual((names(self.game, "exile"), library), (["big"], ["forest"] * 3 + ["sol-ring"]))

    def test_702_75a_one_must_be_taken(self):
        self.start(HIDE, "Land", details={"keywords": ["Hideaway"]})
        self.library("forest", "forest")
        obj = self.put("tester", zone="hand")
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
        run(self.game.settle())
        asked, _ = run(self.game.resolve_top(), "Forest")
        self.assertEqual(len(asked[0].options), 2)

    def test_406_3a_nobody_else_learns_what_it_is(self):
        self.hide("big", pick="Big")
        self.game._draw_picture()
        shown, = [f for f in self.game.board.facts("zone-card") if f["zone"] == "exile"]
        self.assertFalse(shown.get("card") or shown.get("types"))
        self.assertEqual([e for e in self.game.log if e["action"] == "reveal"], [])

    def test_it_is_cast_for_free(self):
        self.hide("big", pick="Big")
        self.play("Cast Big")
        self.assertEqual(names(self.game, "battlefield").count("big"), 3)

    def test_too_little_power(self):
        self.hide("big", pick="Big", power=(5,))
        self.play()
        self.assertEqual(names(self.game, "exile"), ["big"])

    def test_305_2_a_land_takes_the_land_play_of_the_turn(self):
        self.hide("forest", pick="Forest")
        self.play("Play Forest")
        self.assertIn("forest", names(self.game, "battlefield"))
        self.assertEqual(self.game.state.players[0].lands_played, 1)
        self.hide("forest", pick="Forest")
        self.game.state.players[0].lands_played = 1
        self.play()
        self.assertEqual(names(self.game, "exile"), ["forest"])

    def test_305_3_no_land_on_another_players_turn(self):
        land = self.hide("forest", pick="Forest")
        self.game.state.active = 1
        self.assertEqual(self.activate(land), [])
        self.assertEqual(names(self.game, "exile"), ["forest"])

    def test_607_2a_only_the_card_that_this_one_exiled(self):
        land = self.hide("big", pick="Big")
        self.put("sol-ring", zone="exile")
        self.assertEqual(self.activate(self.put("tester")), [])
        asked, = self.activate(land, "Don't play")
        self.assertEqual(len(asked.options), 2)

    def test_the_exiled_card_needs_something_that_exiles_it(self):
        self.refuses(PLAY, "Land")


UNTIL = "each player exiles cards from the top of their library until they exile a nonland card. " \
        "You may cast any number of spells from among the nonland cards exiled this way without paying their mana costs."


class UntilTest(Exiled):
    def begin(self, text=UNTIL):
        self.start(text[0].upper() + text[1:], "Sorcery")
        self.game.state.remove(self.game.state.permanents()[0])
        self.library("sol-ring", "bear", "forest", "forest")
        self.library("sol-ring", "ornithopter", "forest", player=1)

    def test_each_player_exiles_and_you_cast_any_number(self):
        self.begin()
        run(self.cast_steps(), "Cast Ornithopter", "Cast Bear")
        self.assertEqual(sorted(names(self.game, "exile")), ["forest"] * 3)
        self.assertEqual(sorted(names(self.game, "stack")), ["bear", "ornithopter"])
        self.assertEqual({self.game.state.objects[id].controller for id in self.game.state.zone("stack")}, {0})
        self.assertEqual([len(self.game.state.library(p)) for p in (0, 1)], [1, 1])

    def test_those_not_cast_stay_exiled(self):
        self.begin()
        run(self.cast_steps(), "Don't cast")
        self.assertEqual(sorted(names(self.game, "exile")), ["bear", "forest", "forest", "forest", "ornithopter"])

    def test_nothing_from_hand_if_no_card_was_found(self):
        self.begin()
        self.library("forest")
        self.library(player=1)
        self.put("bear", zone="hand")
        asked, _ = run(self.cast_steps())
        self.assertEqual((asked, names(self.game, "exile")), ([], ["forest"]))

    def test_one_player_and_that_card(self):
        self.begin("Exile cards from the top of your library until you exile a nonland card. You may cast that card without paying its mana cost.")
        run(self.cast_steps(), "Cast Bear")
        self.assertEqual((names(self.game, "stack"), names(self.game, "exile")), (["bear"], ["forest", "forest"]))


class PoisonTest(Exiled):
    def test_that_player_and_that_many(self):
        tester = self.start(HIT + "they get that many poison counters.")
        self.hit(tester, 3)
        self.assertEqual([p.poison for p in self.game.state.players], [0, 3])


CONVOKE = "Noncreature spells you cast from exile have convoke. (Each creature you tap while casting a noncreature spell from exile pays for {1} or one mana of that creature's color.)"
DISCARD = "At the beginning of your first main phase, you may discard a card. If you do, exile the top two cards of your library, " \
          "then choose one of them. You may play that card this turn."


class ThrasherTest(Exiled):
    def exile(self, key):
        obj = self.put(key, zone="exile")
        self.game.board.post("permit", player=0, object=obj.id, duration="turn", play=True)

    def test_702_51a_a_spell_from_exile_has_convoke(self):
        tester = self.start(CONVOKE)
        self.exile("sol-ring")
        self.assertEqual(self.offers(), ["sol-ring"])
        run(self.game.priority(), "Cast Sol Ring", "Pass", "Pass")
        self.assertTrue(tester.tapped and "sol-ring" in names(self.game, "battlefield"))

    def test_two_of_them(self):
        self.start(CONVOKE)
        self.put("tester")
        self.exile("sol-ring")
        self.assertEqual(self.offers(), ["sol-ring"])

    def test_not_a_creature_or_from_hand_or_for_someone_else(self):
        self.start(CONVOKE, cub=card("Cub", "Creature", "{1}", "", pt=(1, 1)))
        self.exile("cub")
        self.put("sol-ring", zone="hand")
        self.put("sol-ring", 1, "hand")
        self.put("bear", 1)
        self.game.state.active = 1
        self.assertEqual(self.offers(1), [])
        self.game.state.active = 0
        self.assertEqual(self.offers(), [])

    def upkeep(self, *choices, hand=("bear",)):
        self.start(DISCARD)
        self.library("sol-ring", "forest", "lightning-bolt")
        for key in hand:
            self.put(key, zone="hand")
        self.game.happened("begin-step", step="main-1", player=0)
        self.game._react()
        self.resolve(*choices)

    def test_choose_one_of_the_two(self):
        self.upkeep("Yes", "Bear", "Forest")
        self.assertEqual((sorted(names(self.game, "exile")), names(self.game, "graveyard", 0)), (["forest", "lightning-bolt"], ["bear"]))
        self.pool("R")
        self.assertEqual((self.offers(), self.offers(action="play-land")), ([], ["forest"]))

    def test_nothing_without_a_discard(self):
        self.upkeep(hand=())
        self.assertEqual(names(self.game, "exile"), [])

    def test_unknown_things_to_have_are_refused(self):
        self.refuses("Noncreature spells you cast from exile have splice.")


class PictureTest(Exiled):
    """What rules see of a card in a graveyard or exile. Its picture is kept until something in it changes."""

    def shown(self, obj):
        self.game._draw_picture()
        fact, = [f for f in self.game.board.facts("zone-card") if f["id"] == obj.id]
        return fact

    def setUp(self):
        self.new_game(**MORE)

    def test_every_creature_type_comes_and_goes(self):
        mine, theirs, other = self.put("bear", 0, "graveyard"), self.put("bear", 1, "graveyard"), self.put("sol-ring", 0, "exile")
        self.assertEqual(self.shown(mine)["subtypes"], ["Bear"])
        note = self.game.board.post("note", name="every-creature-type", player=0)
        self.assertIn("Goblin", self.shown(mine)["subtypes"])
        self.assertEqual((self.shown(theirs)["subtypes"], self.shown(other)["subtypes"]), (["Bear"], []))
        self.game.board.erase(note)
        self.assertEqual(self.shown(mine)["subtypes"], ["Bear"])

    def test_discarded_only_this_turn(self):
        obj = self.put("bear", 0, "graveyard")
        self.assertFalse(self.shown(obj)["discarded"])
        obj.discarded = self.game.state.turn
        self.assertTrue(self.shown(obj)["discarded"])
        self.game.state.turn += 1
        self.assertFalse(self.shown(obj)["discarded"])

    def test_counters_and_suspend(self):
        obj = self.put("bear", 0, "exile")
        self.assertEqual((self.shown(obj)["counters"], self.shown(obj)["suspended"]), ({}, False))
        obj.counters["time"] = 2
        obj.suspended = True
        self.assertEqual((self.shown(obj)["counters"], self.shown(obj)["suspended"]), ({"time": 2}, True))
        obj.counters["time"] -= 1
        self.assertEqual(self.shown(obj)["counters"], {"time": 1})

    def test_suspended_without_counters(self):
        obj = self.put("bear", 0, "exile")
        for suspended in (False, True, False):
            obj.suspended = suspended
            self.assertEqual(self.shown(obj)["suspended"], suspended)

    def test_406_3a_turned_face_down_and_up(self):
        obj = self.put("bear", 0, "exile")
        self.assertEqual(self.shown(obj)["card"], "bear")
        obj.face_down = True
        self.assertNotIn("card", self.shown(obj))
        obj.face_down = False
        self.assertEqual(self.shown(obj)["card"], "bear")

    def test_a_copy_is_drawn_afresh(self):
        obj = self.put("bear", 0, "exile")
        self.assertEqual(self.shown(obj)["card"], "bear")
        obj.copies.append({"data": self.cards["sol-ring"]})
        self.assertEqual((self.shown(obj)["card"], self.shown(obj)["types"]), ("sol-ring", ["Artifact"]))
        obj.copies.clear()
        self.assertEqual(self.shown(obj)["card"], "bear")

    def test_x_and_words_changed_in_place(self):
        self.new_game(**MORE, tester=card("Tester", "Creature", "{X}{G}", subtypes=["Elf"], pt=(1, 1)))
        obj = self.put("tester", 0, "exile")
        self.assertEqual((self.shown(obj)["mana-value"], self.shown(obj)["subtypes"]), (1, ["Elf"]))
        for x in (2, 3):
            obj.choices["x"] = x
            self.assertEqual(self.shown(obj)["mana-value"], x + 1)
        obj.choices.clear()
        self.assertEqual(self.shown(obj)["mana-value"], 1)
        obj.words.append({"kind": "creature", "old": "Elf", "new": "Goblin"})
        self.assertEqual(self.shown(obj)["subtypes"], ["Goblin"])
        obj.words.clear()
        self.assertEqual(self.shown(obj)["subtypes"], ["Elf"])

    def test_the_other_side(self):
        obj = self.put("bear", 0, "graveyard")
        obj.card.data = {**obj.card.data, "faces": [*obj.card.data["faces"], self.cards["sol-ring"]["faces"][0]]}
        self.assertEqual(self.shown(obj)["card"], "bear")
        obj.face = 1
        self.assertEqual(self.shown(obj)["card"], "sol-ring")

    def test_cards_that_come_and_go(self):
        first, second = self.put("bear", 0, "graveyard"), self.put("sol-ring", 1, "graveyard")
        self.shown(first)
        self.do({"action": "move", "object": first.id, "to": "exile"})
        self.game._draw_picture()
        self.assertEqual({(f["card"], f["zone"]) for f in self.game.board.facts("zone-card")}, {("bear", "exile"), ("sol-ring", "graveyard")})
        self.assertEqual(self.shown(second)["owner"], 1)

    def test_pictures_of_cards_that_left_are_forgotten(self):
        obj = self.put("bear", 0, "graveyard")
        self.shown(obj)
        self.assertEqual(list(self.game._card_pictures), [obj.id])
        self.do({"action": "move", "object": obj.id, "to": "hand"})
        self.game._draw_picture()
        self.assertEqual((self.game._card_pictures, self.game.board.facts("zone-card")), ({}, []))

    def test_a_permanent_without_abilities_keeps_what_it_prints(self):
        bear = self.put("bear")
        self.game.board.post("effect", timestamp=1, duration="turn", affects=[bear.id], operations={"6": {"lose-all": True}})
        self.game._draw_picture()
        fact, = self.game.board.facts("permanent")
        self.assertEqual((fact["card"], fact["prints"]), (None, "bear"))

    def test_700_5_devotion_follows_who_controls_what(self):
        self.new_game(mixed=card("Mixed", "Creature", "{2}{R/W}{R}", pt=(1, 1)))
        mixed = [self.put("mixed"), self.put("mixed")]

        def devotion():
            self.game._draw_picture()
            counts = {f["id"]: f["devotion"] for f in self.game.board.facts("player")}
            return [[counts[player][kind] for kind in ("R", "W", "W/R", "W/U", "B/G")] for player in (0, 1)]
        self.assertEqual(devotion(), [[4, 2, 4, 2, 0], [0] * 5])
        mixed[0].controller = 1
        self.assertEqual(devotion(), [[2, 1, 2, 1, 0]] * 2)
        mixed[1].copies.append({"data": self.cards["bear"]})
        self.assertEqual(devotion(), [[0, 0, 0, 0, 1], [2, 1, 2, 1, 0]])
        mixed[1].copies.clear()
        self.do({"action": "move", "object": mixed[0].id, "to": "graveyard"})
        self.assertEqual(devotion(), [[2, 1, 2, 1, 0], [0] * 5])


if __name__ == "__main__":
    unittest.main()
