"""Dungeons, venturing into them, and the initiative (rules 309, 701.49, 704.5t and 727)."""
import unittest

from tests.test_engine import card, names, run
from tests.test_wordings import Wordings

MINE, MAGE, TOMB = "Lost Mine of Phandelver", "Dungeon of the Mad Mage", "Tomb of Annihilation"


class DungeonCase(Wordings):
    def setUp(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "Venture into the dungeon.\nYou take the initiative."), idol=card("Idol", "Artifact", "{1}"),
                      boss=card("Boss", "Creature", "{G}", pt=(3, 3)), **{"flash-cat": card("Flash Cat", "Creature", "{G}", pt=(1, 1), keywords=["Flash"])})

    def venture(self, *choices, player=0, resolve=(), to=None):
        """Moves on, and resolves the room's ability. `choices` are for where to go, and `resolve` for the ability."""
        self.do({"action": "venture", "player": player, **({"to": to} if to else {})}, choices=choices)
        self.finish(*resolve)

    def finish(self, *choices):
        self.drive(self.game.settle())
        while self.game.state.zone("stack"):
            if choices:
                run(self.game.resolve_top(), *choices)
                choices = ()
            else:
                self.drive(self.game.resolve_top())
            self.drive(self.game.settle())

    def drive(self, part, wanted=None, way=0):
        """Answers each question with `wanted` if that is an option, or takes this way out of a room, or picks the first."""
        try:
            decision = next(part)
            while True:
                picked = next((o for o in decision.options if o.label == wanted), decision.options[way if decision.kind == "venture" else 0])
                decision = part.send(picked.id)
        except StopIteration:
            pass

    def where(self, player=0):
        """The number of the room this player is in, counted from the top."""
        return next((obj.room for id in self.game.state.zone("command", player) if (obj := self.game.state.objects[id]).room), None)

    def done(self, player=0):
        return self.game.state.players[player].completed


class VentureTest(DungeonCase):
    def test_701_49a_choose_a_dungeon_and_enter_its_first_room(self):
        asked, _ = run(self.game.carry_out([{"action": "venture", "player": 0}]), MINE)
        self.assertEqual(sorted(o.label for o in asked[0].options), sorted([MINE, MAGE, TOMB]))
        self.assertEqual(self.where(), 1)
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)

    def test_309_5a_the_player_picks_which_way_to_go(self):
        self.venture(MINE, resolve=["Keep"])
        asked, _ = run(self.game.carry_out([{"action": "venture", "player": 0}]), "Goblin Lair")
        self.assertEqual([o.label for o in asked[0].options], ["Goblin Lair", "Mine Tunnels"])
        self.finish()
        self.assertEqual(self.tokens(), ["goblin"])

    def through_the_mine(self):
        self.venture(MINE, resolve=["Keep"])
        self.venture("Mine Tunnels")
        self.venture("Dark Pool")
        self.assertEqual((self.life(0), self.life(1)), (41, 39))

    def test_704_5t_it_is_completed_once_the_last_ability_has_left_the_stack(self):
        self.through_the_mine()
        run(self.game.carry_out([{"action": "venture", "player": 0}]))
        run(self.game.settle())
        self.assertEqual((self.where(), self.done()), (7, []))
        self.finish()
        self.assertEqual((self.where(), len(self.done()), self.hand()), (None, 1, 1))

    def test_704_5t_countering_the_last_ability_completes_it_too(self):
        self.through_the_mine()
        run(self.game.carry_out([{"action": "venture", "player": 0}]))
        run(self.game.settle())
        self.do({"action": "counter", "object": self.game.state.zone("stack")[-1]})
        run(self.game.settle())
        self.assertEqual((self.where(), len(self.done()), self.hand()), (None, 1, 0))

    def test_309_5b_venturing_again_from_the_last_room_completes_it_first(self):
        self.through_the_mine()
        self.do({"action": "venture", "player": 0})
        run(self.game.settle())
        self.do({"action": "venture", "player": 0}, choices=[TOMB])
        self.assertEqual((self.where(), len(self.done())), (1, 1))
        self.finish()
        self.assertEqual((self.hand(), self.life()), (1, 40))

    def test_309_3_each_player_has_their_own(self):
        self.venture(MINE, resolve=["Keep"])
        self.venture(TOMB, player=1)
        self.assertEqual((self.where(0), self.where(1), self.life(0), self.life(1)), (1, 1, 39, 39))

    def test_a_dungeon_is_not_offered_as_a_spell(self):
        self.venture(TOMB)
        self.pool("GGGGG")
        self.assertEqual([a for a in self.game.available_actions(0) if a["action"] == "cast" and a["card"] != "bear"], [])

    def test_a_player_who_loses_takes_their_dungeon_along(self):
        self.venture(TOMB, player=1)
        self.do({"action": "lose-game", "player": 1, "reason": "test"})
        self.assertIsNone(self.where(1))

    def test_a_card_that_ventures(self):
        self.custom("Whenever Tester attacks, venture into the dungeon.\nWhen Tester dies, venture into the dungeon.", "Creature", pt=(1, 1))
        tester = self.put("tester")
        self.do({"action": "destroy", "object": tester.id})
        run(self.game.settle())
        run(self.game.resolve_top(), TOMB)
        self.assertEqual(self.where(), 1)


class CompletedTest(DungeonCase):
    def complete(self, player=0):
        self.venture(TOMB, player=player)
        self.game.state.objects[self.game.state.zone("command", player)[-1]].room = 5  # the last one
        self.finish()
        self.assertEqual(len(self.done(player)), 1)

    def test_as_long_as_you_have_completed_a_dungeon(self):
        tester = self.permanent("When this creature enters, venture into the dungeon.\n"
                                "As long as you've completed a dungeon, this creature gets +3/+0 and has flying.")
        self.assertEqual(self.size(tester), (2, 2))
        self.complete(1)
        self.assertEqual(self.size(tester), (2, 2))
        self.complete()
        self.assertEqual(self.size(tester), (5, 2))

    def test_whenever_you_complete_a_dungeon(self):
        self.permanent("When Tester enters, venture into the dungeon.\nWhenever you complete a dungeon, you gain 7 life.", "Enchantment")
        self.complete(1)
        life = self.life()
        self.complete()
        self.assertEqual(self.life(), life - 1 + 7)

    def test_if_you_have_not_completed_a_certain_dungeon(self):
        text = "When Tester enters, if you haven't completed Tomb of Annihilation, venture into the dungeon."
        self.permanent(text, "Artifact")
        self.complete()
        self.enter("tester")
        self.assertIsNone(self.where())

    def test_if_you_have_completed_a_dungeon(self):
        self.permanent("When Tester enters, if you've completed a dungeon, draw a card.\nWhen Tester dies, venture into the dungeon.", "Creature")
        self.enter("tester")
        self.assertEqual(self.hand(), 0)
        self.complete()
        self.enter("tester")
        self.assertEqual(self.hand(), 1)


class RoomTest(DungeonCase):
    """Each room whose effect the parser doesn't write, and a walk through all of them."""
    def go_to(self, dungeon, number, to=None):
        """Puts the player's marker into a room without passing through the others."""
        self.do({"action": "venture", "player": 0, **({"to": to} if to else {})}, choices=[] if to else [dungeon])
        self.game.state.pending.clear()
        for id in list(self.game.state.zone("stack")):
            self.game.state.remove(self.game.state.objects[id])
        obj = self.game.state.objects[self.game.state.zone("command", 0)[-1]]
        obj.room = number
        self.game.happened("enter-room", object=obj.id, card=obj.key, player=0, nth=number)
        self.game._react()
        run(self.game.settle())

    def test_veils_of_fear_discard_or_lose_2_life(self):
        for player in (0, 1):
            self.put("forest", player, "hand")
        self.go_to(TOMB, 2)
        run(self.game.resolve_top(), "Yes", "Forest", "Don't")
        self.assertEqual((self.life(0), self.hand(0), self.life(1), self.hand(1)), (40, 0, 38, 1))

    def test_veils_of_fear_with_nothing_to_discard(self):
        self.go_to(TOMB, 2)
        run(self.game.resolve_top())
        self.assertEqual((self.life(0), self.life(1)), (38, 38))

    def test_sandfall_cell_sacrifice_or_lose_2_life(self):
        self.put("bear"), self.put("forest", 1)
        self.go_to(TOMB, 3)
        run(self.game.resolve_top(), "Yes", "Bear", "Don't")
        self.assertEqual((self.life(0), self.life(1), self.graveyard()), (40, 38, ["bear"]))

    def test_oubliette_costs_a_card_and_three_permanents(self):
        for key in ("bear", "forest", "idol"):
            self.put(key)
        self.put("forest", zone="hand")
        self.go_to(TOMB, 4)
        run(self.game.resolve_top(), "Bear", "Idol", "Forest")
        self.assertEqual((sorted(self.graveyard()), self.hand()), (["bear", "forest", "forest", "idol"], 0))

    def test_cradle_of_the_death_god(self):
        self.go_to(TOMB, 5)
        run(self.game.resolve_top())
        token, = [o for o in self.game.state.permanents()]
        self.assertEqual((token.printed["name"], self.size(token), "deathtouch" in self.seen(token)["keywords"]), ("The Atropal", (4, 4), True))

    def test_runestone_caverns_the_cards_may_be_played_for_good(self):
        self.go_to(MAGE, 6)
        run(self.game.resolve_top())
        self.assertEqual(len(self.game.state.zone("exile")), 2)
        self.do({"action": "end-turn"})
        self.game.state.turn += 2
        self.assertTrue(any(a["object"] in self.game.state.zone("exile") for a in self.game.available_actions(0)))

    def test_mad_wizards_lair_draws_three_and_casts_one_of_them(self):
        self.put("bear", zone="hand")
        library = self.game.state.library(0)
        library[-3:] = []
        for key in ("forest", "boss", "flash-cat"):
            self.put(key, zone="library")
        self.go_to(MAGE, 9)
        asked, _ = run(self.game.resolve_top(), "Boss")
        labels = " ".join(o.label for o in asked[-1].options)
        self.assertIn("Flash Cat", labels)
        self.assertNotIn("Bear", labels)
        self.assertEqual((names(self.game, "stack")[-1], self.hand()), ("boss", 3))

    def test_twisted_caverns_until_your_next_turn(self):
        bear = self.put("bear", 1)
        self.do({"action": "venture", "player": 0}, choices=[MAGE])
        self.finish()
        self.venture()
        self.do({"action": "venture", "player": 0}, choices=["Twisted Caverns"])
        self.drive(self.game.settle())
        run(self.game.resolve_top())
        self.assertIn("cant-attack", self.seen(bear)["keywords"])
        self.do({"action": "end-turn"})
        self.assertIn("cant-attack", self.seen(bear)["keywords"])
        self.game.expire("next-turn", 0)
        self.assertNotIn("cant-attack", self.seen(bear)["keywords"])

    def test_throne_of_the_dead_three(self):
        library = self.game.state.library(0)
        self.put("boss", zone="library")
        size = len(library)
        self.go_to("", 9, "undercity")
        run(self.game.resolve_top(), "Boss")
        boss, = self.game.state.permanents()
        self.assertEqual((self.size(boss), "hexproof" in self.seen(boss)["keywords"], len(library)), ((6, 6), True, size - 1))
        self.assertEqual(self.game.log[-1]["action"], "shuffle")

    def test_undercity_rooms_with_targets(self):
        bear = self.put("bear")
        for number, target, check in ((2, f"#{bear.id}", lambda: bear.counters["+1/+1"] == 2), (4, "Player 1", lambda: self.life(1) == 35),
                                      (5, f"#{bear.id}", lambda: any(n["name"] == "goaded" for n in self.game.board.facts("note")))):
            for id in list(self.game.state.zone("command", 0)):
                self.game.state.remove(self.game.state.objects[id])
            self.do({"action": "venture", "player": 0, "to": "undercity"})
            self.game.state.pending.clear()
            obj = self.game.state.objects[self.game.state.zone("command", 0)[-1]]
            obj.room = number
            self.game.happened("enter-room", object=obj.id, card=obj.key, player=0, nth=number)
            self.game._react()
            asked, _ = run(self.game.settle(), *([target] if number == 4 else [""]))
            run(self.game.resolve_top())
            self.assertTrue(check(), number)

    def test_every_room_of_every_dungeon_can_be_visited(self):
        for start in (MINE, MAGE, TOMB, "undercity"):
            for way in (0, -1):
                self.setUp()
                for player in (0, 1):
                    for key in ("bear", "forest", "idol"):
                        self.put(key, player)
                    self.put("forest", player, "hand")
                to = start if start == "undercity" else None
                rooms = 0
                while not self.done():
                    part = self.game.carry_out([{"action": "venture", "player": 0, **({"to": to} if to else {})}])
                    self.drive(part, start, way)
                    self.drive(self.game.settle(), start, way)
                    while self.game.state.zone("stack"):
                        self.drive(self.game.resolve_top(), start, way)
                        self.drive(self.game.settle(), start, way)
                    rooms += 1
                self.assertEqual(rooms, {MINE: 4, MAGE: 7, TOMB: 3 if way else 4, "undercity": 5}[start])
                visited = [e["nth"] for e in self.game.log if e["action"] == "enter-room"]
                self.assertEqual(len([e for e in self.game.log if e["action"] == "trigger"]), len(visited))


class InitiativeTest(DungeonCase):
    def take(self, player=0):
        self.do({"action": "take-initiative", "player": player})
        run(self.game.settle())

    def test_727_2_taking_it_ventures_into_undercity(self):
        self.take()
        run(self.game.resolve_top())
        dungeon = self.game.state.objects[self.game.state.zone("command", 0)[-1]]
        self.assertEqual((self.game.state.initiative, dungeon.key, dungeon.room), (0, "undercity", 1))

    def test_701_49d_someone_in_another_dungeon_moves_on_in_that_one(self):
        self.venture(TOMB)
        self.take()
        run(self.game.resolve_top(), "Oubliette")
        self.assertEqual(self.where(), 4)

    def test_727_2_at_the_beginning_of_their_upkeep(self):
        self.game.state.initiative = 1
        for player, triggers in ((0, 0), (1, 1)):
            self.game.state.active = player
            self.game.happened("begin-step", step="upkeep", player=player, nth=1)
            self.game._react()
            run(self.game.settle())
            self.assertEqual(len(self.game.state.zone("stack")), triggers)
        run(self.game.resolve_top())
        self.assertEqual(self.where(1), 1)

    def test_727_2_combat_damage_by_creatures_takes_it(self):
        self.game.state.initiative = 1
        bears = [self.put("bear"), self.put("bear")]
        self.do(*({"action": "damage", "source": bear.id, "player": 1, "amount": 2, "combat": True} for bear in bears))
        run(self.game.settle())
        self.assertEqual(len(self.game.state.zone("stack")), 1)
        run(self.game.resolve_top())
        self.assertEqual(self.game.state.initiative, 0)

    def test_727_2_other_damage_does_not(self):
        self.game.state.initiative = 1
        bear = self.put("bear")
        self.do({"action": "damage", "source": bear.id, "player": 1, "amount": 2})
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])

    def test_727_5_taking_it_again_ventures_again(self):
        self.game.state.initiative = 0
        self.take()
        self.assertEqual(len(self.game.state.zone("stack")), 1)

    def test_727_4_when_its_holder_leaves_the_active_player_takes_it(self):
        self.new_game(players=3, tester=card("Tester", "Sorcery", "{G}", "You take the initiative."))
        self.game.state.initiative = 2
        self.do({"action": "lose-game", "player": 2, "reason": "test"})
        self.assertEqual(self.game.state.initiative, 0)
        self.game.state.active = 0
        self.do({"action": "lose-game", "player": 0, "reason": "test"})
        self.assertEqual(self.game.state.initiative, 1)

    def test_cards_that_ask_who_has_it(self):
        self.permanent("When Tester enters, you take the initiative and create a Treasure token.\n"
                       "At the beginning of your end step, if you have the initiative, draw a card.")
        self.put("tester", zone="hand")
        for holder, hand in ((None, 0), (1, 0), (0, 1)):
            self.game.state.initiative = holder
            self.game.nap()
            self.game.happened("begin-step", step="end", player=0, nth=1)
            self.game._react()
            run(self.game.settle())
            self.assertEqual(len(self.game.state.zone("stack")), hand)


if __name__ == "__main__":
    unittest.main()
