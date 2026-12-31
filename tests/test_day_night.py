"""Day and night (rule 732), and daybound and nightbound (rule 702.145). Most tests name the rule they cover."""
import unittest

from tests.test_engine import card, run
from tests.test_parser import ParserGame, parse


def werewolf(name="Tester", front="", back="", keywords=()):
    """A 1/1 with daybound, whose other side, Howler, is a 3/3 with nightbound."""
    data = card(name, "Creature", "{G}", f"{front}\nDaybound (If a player casts no spells during their own turn, it becomes night "
                "next turn.)".strip(), pt=(1, 1), subtypes=["Werewolf"], keywords=["Daybound", "Nightbound", *keywords], layout="transform")
    data["faces"] += card(name + " Howler", "Creature", None, f"{back}\nNightbound (If a player casts at least two spells during their "
                          "own turn, it becomes day next turn.)".strip(), pt=(3, 3), subtypes=["Werewolf"])["faces"]
    return data


class DayNight(ParserGame):
    def setUp(self):
        self.new_game(tester=werewolf())

    def become(self, time):
        self.do({"action": f"become-{time}"})

    def now(self):
        return self.game.state.time

    def settle(self, *choices):
        self.game.nap()
        run(self.game.settle(), *choices)

    def after_a_turn(self, spells, others=0):
        """What it is once the next player's turn has begun, if the player before them cast this many spells."""
        state = self.game.state
        state.players[state.active].spells, state.players[1 - state.active].spells = spells, others
        self.game._pass_the_turn()
        state.step = "cleanup"
        steps = self.game._take_turn()
        while state.step != "upkeep":
            next(steps)
        return self.now()


class TurnsTest(DayNight):
    def test_732_1_it_starts_as_neither(self):
        self.assertIsNone(self.now())
        self.assertIsNone(self.after_a_turn(0))
        self.assertIsNone(self.after_a_turn(2))

    def test_732_2a_day_becomes_night_after_a_turn_without_spells(self):
        self.become("day")
        self.assertEqual(self.after_a_turn(1), "day")
        self.assertEqual(self.after_a_turn(0, others=3), "night")  # only the player whose turn it was counts

    def test_732_2a_night_becomes_day_after_a_turn_with_two(self):
        self.become("night")
        self.assertEqual(self.after_a_turn(1, others=3), "night")
        self.assertEqual(self.after_a_turn(2), "day")

    def test_the_first_turn_has_none_before_it(self):
        self.become("day")
        self.game.state.active = 0
        steps = self.game._take_turn()
        next(steps)
        self.assertEqual((self.game.state.turn, self.now()), (1, "day"))

    def test_502_2_it_changes_before_permanents_untap(self):
        self.become("day")
        self.put("tester", 1).tapped = True
        self.after_a_turn(0)
        order = [e["action"] for e in self.game.log if e["action"] in ("become-night", "transform", "untap")]
        self.assertEqual(order, ["become-night", "transform", "untap"])


class DayboundTest(DayNight):
    def test_702_145d_it_becomes_day_once_there_is_one(self):
        self.enter("tester")
        self.assertEqual(self.now(), "day")

    def test_702_145f_it_transforms_as_night_falls_and_back(self):
        wolf = self.enter("tester")
        self.become("night")
        self.assertEqual((wolf.key, self.size(wolf)), ("tester-howler", (3, 3)))
        self.become("day")
        self.assertEqual((wolf.key, self.size(wolf)), ("tester", (1, 1)))

    def test_every_one_of_them_does(self):
        wolves = [self.put("tester", player) for player in (0, 0, 1)]
        self.settle()
        self.become("night")
        self.assertEqual([w.face for w in wolves], [1, 1, 1])

    def test_702_145b_at_night_it_enters_with_its_other_side_up(self):
        self.become("night")
        wolf = self.enter("tester")
        self.assertEqual((wolf.key, self.now()), ("tester-howler", "night"))
        self.assertFalse([e for e in self.game.log if e["action"] == "transform"])

    def test_it_is_still_cast_as_its_front(self):
        self.become("night")
        self.cast("tester", "G")
        wolf, = self.game.state.permanents()
        self.assertEqual(wolf.key, "tester-howler")

    def test_what_happens_as_it_enters_is_that_of_the_side_it_enters_with(self):
        self.new_game(tester=werewolf(front="This creature enters tapped.", back="This creature enters with two +1/+1 counters on it."))
        day = self.enter("tester")
        self.become("night")
        night = self.enter("tester")
        self.assertEqual((day.tapped, self.size(day), night.tapped, self.size(night)), (True, (3, 3), False, (5, 5)))

    def test_702_145b_nothing_else_can_transform_it(self):
        wolf = self.enter("tester")
        self.do({"action": "transform", "object": wolf.id})
        self.assertEqual(wolf.key, "tester")

    def test_damage_is_checked_after_it_transforms(self):
        wolf = self.put("tester")
        self.become("night")
        wolf.damage = 2
        self.become("day")
        self.assertEqual(wolf.key, "tester")
        self.settle()
        self.assertNotIn(wolf.id, self.game.state.objects)

    def test_702_145g_with_only_nightbound_it_becomes_night(self):
        wolf = self.put("tester")
        wolf.face = 1
        self.settle()
        self.assertEqual((self.now(), wolf.face), ("night", 1))
        self.new_game(tester=werewolf())
        self.put("tester").face = 1
        self.put("tester")
        self.settle()
        self.assertEqual(self.now(), "day")

    def test_without_its_abilities_it_does_not_transform(self):
        wolf = self.enter("tester")
        self.game.board.post("effect", source=None, timestamp=99, duration="turn", affects=[wolf.id], operations={"6": {"lose-all": True}})
        self.game.nap()
        self.become("night")
        self.settle()
        self.assertEqual(wolf.face, 0)
        self.game.expire("turn")
        self.settle()
        self.assertEqual(wolf.face, 1)

    def test_a_copy_with_only_one_side_stops_nothing_else(self):
        wolf, bear = self.enter("tester"), self.put("bear")
        self.do({"action": "create-token", "player": 0, "copy": wolf.id})
        self.become("night")
        bear.damage = 2
        self.settle()
        self.assertNotIn(bear.id, self.game.state.objects)

    def test_it_waits_as_its_front_everywhere_else(self):
        self.become("night")
        wolf = self.enter("tester")
        self.do({"action": "move", "object": wolf.id, "to": "hand"})
        self.assertEqual(self.game.state.objects[self.game.state.zone("hand", 0)[0]].key, "tester")


class DayWordingTest(DayNight):
    CHANGES = "Whenever day becomes night or night becomes day, you gain 1 life."

    def test_it_becomes_day_as_this_enters(self):
        text = "If it's neither day nor night, it becomes day as this creature enters."
        self.custom(text, "Creature", pt=(1, 1))
        self.enter("tester")
        self.assertEqual(self.now(), "day")
        self.custom(text, "Creature", pt=(1, 1))
        self.become("night")
        self.enter("tester")
        self.assertEqual(self.now(), "night")

    def test_a_trigger_when_it_changes(self):
        self.custom(self.CHANGES, "Enchantment")
        self.put("tester")
        self.become("day")
        self.settle()
        self.assertEqual(self.game.state.zone("stack"), [])  # it was neither
        self.become("day")
        self.settle()
        self.assertEqual(self.game.state.zone("stack"), [])  # it was day already
        self.become("night")
        self.resolve()
        self.become("day")
        self.resolve()
        self.assertEqual(self.life(), 42)

    def test_it_becomes_night_or_day(self):
        for time in ("day", "night"):
            self.custom(f"It becomes {time}.")
            self.cast("tester", "G")
            self.assertEqual(self.now(), time)

    def test_one_or_the_other(self):
        self.custom("If it's night, it becomes day. Otherwise, it becomes night.")
        for time in ("night", "day", "night"):
            self.cast("tester", "G")
            self.assertEqual(self.now(), time)

    def test_a_spell_that_costs_less_at_night(self):
        self.custom("This spell costs {2} less to cast if it's night.\nDraw a card.", cost="{2}{G}")
        self.put("tester", zone="hand")
        self.pool("G")
        for time, count in (("day", 0), ("night", 1)):
            self.become(time)
            self.assertEqual(len([a for a in self.game.available_actions(0) if a["card"] == "tester"]), count)

    def test_something_else_instead_at_night(self):
        for time, size in (("day", (4, 4)), ("night", (1, 1))):
            self.custom("Target creature gets -1/-1 until end of turn. If it's night, that creature gets -4/-4 until end of turn instead.")
            bear = self.put("bear")
            bear.counters["+1/+1"] = 3
            self.become(time)
            self.cast("tester", "G", f"#{bear.id}")
            self.assertEqual(self.size(bear), size)

    def test_a_static_ability_by_day(self):
        self.custom("As long as it's day, creatures you control get +1/+1.", "Enchantment")
        self.put("tester")
        bear = self.put("bear")
        sizes = [self.size(bear)]
        for time in ("day", "night"):
            self.become(time)
            sizes.append(self.size(bear))
        self.assertEqual(sizes, [(2, 2), (3, 3), (2, 2)])

    def test_when_it_enters_or_transforms_into_this(self):
        gain = "Whenever this creature enters or transforms into {}, you gain 1 life."
        self.new_game(tester=werewolf(back=gain.format("Tester Howler")))
        wolf = self.enter("tester")
        self.become("night")
        self.resolve()
        self.assertEqual(self.life(), 41)
        self.become("day")
        self.settle()
        self.assertEqual((wolf.face, self.game.state.zone("stack")), (0, []))
        self.become("night")
        self.resolve()
        self.enter("tester")  # by night it enters as the Howler
        self.assertEqual(self.life(), 43)

    def test_daybound_must_be_among_the_cards_keywords(self):
        self.assertIsNone(parse("Daybound").clips)
        self.assertIsNotNone(parse("Daybound", keywords=["Daybound"]).clips)


if __name__ == "__main__":
    unittest.main()
