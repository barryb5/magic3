"""Rooms, whose two halves are doors that are unlocked one at a time (rule 709.5)."""
from magic3.bot.player import Bot
from magic3.engine.game import Decision, Option, copy_data
from magic3.report.pilot import Pilot
from tests.test_engine import card, names, run
from tests.test_parser import parse
from tests.test_wordings import Wordings


def room(left, right, name="Hall", other="Cellar", costs=("{G}", "{1}{G}"), colors=(["G"], ["W"])):
    data = card(name, "Enchantment", costs[0], left, subtypes=["Room"], layout="split")
    data["faces"].append(card(other, "Enchantment", costs[1], right, subtypes=["Room"])["faces"][0])
    for face, color in zip(data["faces"], colors):
        face["colors"] = list(color)
    return {**data, "name": f"{name} // {other}"}


class RoomTest(Wordings):
    LEFT, RIGHT = "Creatures you control get +1/+0.", "Creatures you control get +0/+1."

    def rooms(self, left=LEFT, right=RIGHT, **extra):
        self.new_game(hall=room(left, right), **extra)

    def build(self, half="Hall", mana="GG", *choices):
        """Casts one half, and returns the permanent it becomes."""
        self.put("hall", zone="hand")
        self.pool(mana)
        run(self.game.priority(), f"Cast {half}", "Pass", "Pass", *choices)
        return next(o for o in self.game.state.permanents() if "hall" == o.card.key)

    def unlocks(self, player=0):
        return [self.game.label(a) for a in self.game.available_actions(player) if a["action"] == "unlock"]

    def test_709_5d_only_the_half_that_was_cast_is_unlocked(self):
        for half, size, name in (("Hall", (3, 2), "Hall"), ("Cellar", (2, 3), "Cellar")):
            self.rooms()
            bear = self.put("bear")
            hall = self.build(half)
            self.assertEqual(self.size(bear), size)
            self.assertEqual(self.seen(hall)["name"], name)

    def test_709_5d_neither_is_if_neither_was_cast(self):
        self.rooms()
        bear, hall = self.put("bear"), self.enter("hall")
        seen = self.seen(hall)
        self.assertEqual(self.size(bear), (2, 2))
        self.assertEqual((seen["name"], seen["mana-value"], seen["colors"], seen["types"], seen["subtypes"]),
                         ("", 0, [], ["Enchantment"], ["Room"]))

    def test_709_5e_the_locked_half_can_be_unlocked_for_its_cost(self):
        self.rooms()
        bear, hall = self.put("bear"), self.build()
        self.assertEqual(self.unlocks(), [])
        self.pool("GG")
        self.assertEqual(self.unlocks(), ["Unlock Cellar {1}{G}"])
        run(self.game.priority(), "Unlock Cellar", "Pass", "Pass")
        seen = self.seen(hall)
        self.assertEqual(self.size(bear), (3, 3))
        self.assertEqual((seen["name"], seen["mana-value"], seen["colors"]), ("Hall // Cellar", 3, ["G", "W"]))
        self.pool("GGGG")
        self.assertEqual(self.unlocks(), [])

    def test_709_5e_only_when_a_sorcery_could_be_cast(self):
        self.rooms()
        self.enter("hall")
        self.pool("GGG")
        self.pool("GGG", 1)
        self.assertEqual(self.unlocks(), ["Unlock Hall {G}", "Unlock Cellar {1}{G}"])
        self.assertEqual(self.unlocks(1), [])
        self.game.state.step = "upkeep"
        self.assertEqual(self.unlocks(), [])
        self.game.state.step = "main-1"
        self.put("bear", 1, "stack")
        self.assertEqual(self.unlocks(), [])

    def test_116_2m_unlocking_does_not_use_the_stack(self):
        self.rooms()
        bear, _ = self.put("bear"), self.enter("hall")
        self.pool("G")
        asked, _ = run(self.game.priority(), "Unlock Hall", "Pass", "Pass")
        self.assertEqual(self.game.state.zone("stack"), [])
        self.assertEqual((self.size(bear), len([d for d in asked if d.kind == "priority"])), ((3, 2), 3))

    def test_709_5h_a_door_triggers_however_it_is_unlocked(self):
        self.rooms("When you unlock this door, you gain 3 life.", "When you unlock this door, draw a card.")
        self.build("Hall", "G", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand()), (43, 0))
        self.pool("GG")
        run(self.game.priority(), "Unlock Cellar", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.life(), self.hand()), (43, 1))

    def test_709_5h_nothing_is_unlocked_by_entering_locked(self):
        self.rooms("When you unlock this door, you gain 3 life.")
        self.enter("hall")
        self.assertEqual(self.life(), 40)

    def test_709_5i_fully_unlocking(self):
        self.rooms(watcher=card("Watcher", "Creature", "{G}", pt=(1, 1), keywords=["Eerie"], text=(
            "Eerie — Whenever an enchantment you control enters and whenever you fully unlock a Room, you gain 1 life.")))
        self.put("watcher")
        self.build("Hall", "G", "Pass", "Pass")
        self.assertEqual(self.life(), 41)
        self.pool("GG")
        run(self.game.priority(), "Unlock Cellar", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(), 42)

    def test_a_locked_door_that_has_no_rules_cannot_be_unlocked(self):
        self.rooms(right="Do something nobody has heard of.")
        self.build()
        self.pool("GG")
        self.assertEqual(self.unlocks(), [])

    def test_709_4_a_split_card_has_both_halves_elsewhere(self):
        self.rooms()
        for zone in ("hand", "graveyard", "library", "exile"):
            obj = self.put("hall", zone=zone)
            self.assertEqual((obj.mana_value, obj.printed["name"], obj.printed["colors"]), (3, "Hall // Cellar", ["G", "W"]))
        self.assertEqual(self.put("hall", zone="stack").mana_value, 1)

    def test_707_2_a_copy_has_both_halves_and_both_are_locked(self):
        self.rooms()
        bear, hall = self.put("bear"), self.build()
        self.do({"action": "create-token", "player": 0, "copy": hall.id})
        self.assertEqual(self.size(bear), (3, 2))
        self.pool("GG")
        self.assertEqual(self.unlocks(), ["Unlock Cellar {1}{G}", "Unlock Hall {G}", "Unlock Cellar {1}{G}"])
        self.assertEqual(len(copy_data(hall, {})["faces"]), 2)

    def test_613_a_room_that_loses_all_abilities(self):
        self.rooms()
        bear, hall = self.put("bear"), self.build()
        self.game.board.post("effect", affects=[hall.id], operations={"6": {"lose-all": True}}, timestamp=999, duration="always")
        self.assertEqual(self.size(bear), (2, 2))

    def test_709_5f_an_effect_unlocks_a_door(self):
        self.rooms(tester=card("Tester", "Sorcery", "{G}", "Unlock a locked door of target Room you control."))
        bear, _ = self.put("bear"), self.enter("hall")
        self.cast("tester", "G", "", "Pass", "Pass", "Cellar", passes=0)
        self.assertEqual(self.size(bear), (2, 3))

    def test_709_5g_an_effect_locks_a_door(self):
        self.rooms(tester=card("Tester", "Sorcery", "{G}", "Lock or unlock a door of target Room you control."))
        bear, _ = self.put("bear"), self.build()
        self.cast("tester", "G", "", "Pass", "Pass", "Lock Hall", passes=0)
        self.assertEqual(self.size(bear), (2, 2))

    def test_709_5c_counting_unlocked_doors(self):
        self.rooms("When you unlock this door, you gain X life, where X is the number of unlocked doors among Rooms you control.")
        self.build("Cellar", "GG")
        self.pool("G")
        run(self.game.priority(), "Unlock Hall", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(), 42)

    def test_a_dead_room_goes_to_the_graveyard_whole(self):
        self.rooms()
        hall = self.build()
        self.do({"action": "destroy", "object": hall.id})
        self.assertEqual(names(self.game, "graveyard", 0), ["hall"])

    def test_this_room(self):
        self.assertEqual(parse("At the beginning of your end step, this Room deals 1 damage to each opponent.", "Enchantment",
                               subtypes=["Room"]).problems, [])

    def test_rules_that_would_not_see_the_door_are_refused(self):
        for text in ("This enchantment enters tapped.", "This enchantment enters with two charge counters on it."):
            self.assertTrue(parse(text, "Enchantment", subtypes=["Room"]).problems, text)

    def test_a_door_that_allows_something(self):
        self.rooms("You have no maximum hand size.")
        self.build("Cellar", "GG")
        for expected, unlocked in ((7, False), (9, True)):
            while self.hand() < 9:
                self.put("forest", zone="hand")
            if unlocked:
                self.pool("G")
                run(self.game.priority(), "Unlock Hall", "Pass", "Pass")
            run(self.game._discard_to_hand_size(), *["Forest"] * (9 - expected))
            self.assertEqual(self.hand(), expected)

    def test_the_players_of_simulated_games_unlock_doors(self):
        self.rooms()
        self.enter("hall")
        self.pool("GG")
        action = next(a for a in self.game.available_actions(0) if a["action"] == "unlock")
        options = [Option(0, "Pass", {"action": "pass"}), Option(1, "Unlock", action)]
        decision = Decision(1, 0, "priority", "", options)
        self.assertEqual(Bot(self.game).choose(decision), 1)
        self.assertEqual(Pilot(self.game, {}).choose(decision), 1)
