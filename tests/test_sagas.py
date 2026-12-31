"""Sagas (rule 715), and read ahead (rule 702.155). Most tests name the rule they cover."""
import unittest

from tests.test_engine import card, names, run
from tests.test_parser import ParserGame, parse

LIFE = "I \u2014 You gain 1 life.\nII \u2014 You gain 10 life.\nIII \u2014 You gain 100 life."


def saga(text=LIFE, types="Enchantment", back=None, **details):
    data = card("Tester", types, "{G}", text, subtypes=["Saga"], layout="transform" if back else "normal", **details)
    if back:
        data["faces"] += back["faces"]
    return data


class SagaGame(ParserGame):
    def start(self, text=LIFE, players=2, **details):
        self.new_game(players, tester=saga(text, **details))

    def lore(self, obj, many=1):
        """Puts lore counters on it, and resolves what that triggers."""
        self.do({"action": "add-counters", "object": obj.id, "counters": {"lore": many}})
        self.finish()

    def finish(self, *choices):
        """Resolves everything, with chapters that triggered together in any order."""
        choices = list(choices)
        for part in iter(lambda: self.game.state.zone("stack") or self.game.state.pending, []):
            steps = self.game.settle() if self.game.state.pending else self.game.resolve_top()
            try:
                decision = next(steps)
                while True:
                    wanted = "" if decision.kind == "order-triggers" else choices.pop(0)
                    decision = steps.send(next(o.id for o in decision.options if wanted in o.label))
            except StopIteration:
                pass
        run(self.game.settle())

    def alive(self, obj):
        return obj.id in self.game.state.objects


class SagaTest(SagaGame):
    def test_715_3a_it_enters_with_a_lore_counter_and_its_first_chapter_happens(self):
        self.start()
        tester = self.enter("tester")
        self.assertEqual((tester.counters["lore"], self.life()), (1, 41))

    def test_715_2b_each_chapter_happens_once_in_turn(self):
        self.start()
        tester = self.enter("tester")
        self.lore(tester)
        self.assertEqual(self.life(), 51)
        self.lore(tester)
        self.assertEqual(self.life(), 151)

    def test_715_2b_several_counters_at_once_give_every_chapter_passed(self):
        self.start()
        self.lore(self.put("tester"), 3)
        self.assertEqual(self.life(), 151)

    def test_715_2b_a_chapter_does_not_happen_again_unless_counters_were_removed(self):
        self.start("I \u2014 You gain 1 life.\nIV \u2014 You gain 100 life.")
        tester = self.enter("tester")
        self.lore(tester), self.lore(tester)
        self.assertEqual(self.life(), 41)
        self.do({"action": "add-counters", "object": tester.id, "counters": {"lore": -3}})
        self.finish()
        self.assertEqual(self.life(), 41)
        self.lore(tester)
        self.assertEqual(self.life(), 42)

    def test_715_2c_two_chapters_with_one_ability(self):
        self.start("I, II \u2014 You gain 1 life.\nIII \u2014 You gain 10 life.")
        tester = self.enter("tester")
        self.assertEqual(self.life(), 41)
        self.lore(tester)
        self.assertEqual(self.life(), 42)
        self.start("I, II \u2014 You gain 1 life.\nIII \u2014 You gain 10 life.")
        self.lore(self.put("tester"), 2)
        self.assertEqual(self.life(), 42)

    def test_715_4_it_is_sacrificed_after_its_last_chapter_has_left_the_stack(self):
        self.start()
        tester = self.put("tester")
        self.do({"action": "add-counters", "object": tester.id, "counters": {"lore": 3}})
        run(self.game.settle(), "tester-1", "tester-2")
        for _ in range(2):
            run(self.game.resolve_top()), run(self.game.settle())
            self.assertTrue(self.alive(tester))
        run(self.game.resolve_top()), run(self.game.settle())
        self.assertFalse(self.alive(tester))
        self.assertTrue([e for e in self.game.log if e["action"] == "sacrifice"])

    def test_715_4_a_saga_without_abilities_stays(self):
        self.start()
        tester = self.put("tester")
        self.game.board.post("effect", source=None, timestamp=99, duration="always", affects=[tester.id], operations={"6": {"lose-all": True}})
        self.game.nap()
        self.lore(tester, 5)
        self.assertEqual((self.alive(tester), self.life()), (True, 40))

    def test_its_controller_has_the_chapters(self):
        self.start()
        self.enter("tester", player=1)
        self.assertEqual((self.life(), self.life(1)), (40, 41))

    def test_a_chapter_with_a_target_and_a_chapter_with_modes(self):
        self.start("I \u2014 Destroy target creature.\nII \u2014 Choose one \u2014\n\u2022 You gain 1 life.\n\u2022 You gain 10 life.")
        bear = self.put("bear", 1)
        self.enter("tester", f"#{bear.id}")
        self.assertFalse(self.alive(bear))
        self.do({"action": "add-counters", "object": self.game.state.permanents()[0].id, "counters": {"lore": 1}})
        self.finish("10 life")
        self.assertEqual(self.life(), 50)

    def test_a_saga_that_is_a_creature_has_other_abilities_too(self):
        self.start("I, II \u2014 You gain 1 life.\nFlying", types="Enchantment Creature", pt=(2, 2), keywords=["Flying"])
        tester = self.enter("tester")
        self.assertEqual((self.size(tester), "flying" in self.seen(tester)["keywords"], self.life()), ((2, 2), True, 41))

    def test_it_returns_transformed(self):
        for whose in ("your", "its owner's"):
            self.start(f"I \u2014 You gain 1 life.\nII \u2014 Exile this Saga, then return it to the battlefield transformed under {whose} control.",
                       back=card("Behind", "Enchantment Creature", None, "", pt=(4, 4)))
            tester = self.enter("tester")
            self.lore(tester)
            back, = self.game.state.permanents()
            self.assertEqual((back.key, self.size(back), back.counters["lore"], self.life()), ("behind", (4, 4), 0, 41))

    def test_712_a_card_with_one_side_cannot_return_transformed(self):
        self.start("I \u2014 Exile this Saga, then return it to the battlefield transformed under your control.")
        self.lore(self.put("tester"))
        self.assertEqual((self.game.state.permanents(), names(self.game, "exile")), ([], ["tester"]))

    def test_it_returns_as_it_was_and_starts_again(self):
        self.start("I \u2014 You gain 1 life.\nII \u2014 Exile this Saga, then return it to the battlefield.")
        tester = self.enter("tester")
        self.lore(tester)
        again, = self.game.state.permanents()
        self.assertEqual((again.id != tester.id, again.counters["lore"], self.life()), (True, 1, 42))

    def test_a_token_copy_starts_at_the_first_chapter(self):
        self.start()
        tester = self.enter("tester")
        self.lore(tester)
        self.do({"action": "create-token", "player": 0, "copy": tester.id})
        self.finish()
        self.assertEqual((self.game.state.permanents()[-1].counters["lore"], self.life()), (1, 52))

    def test_207_2d_a_chapter_with_a_title(self):
        self.start("I \u2014 Song of the End! \u2014 You gain 7 life.")
        self.enter("tester")
        self.assertEqual(self.life(), 47)
        found = parse("I \u2014 Target opponent faces a villainous choice \u2014 You gain 1 life.", "Enchantment", subtypes=["Saga"])
        self.assertIsNone(found.clips)

    def test_a_chapter_that_cannot_be_read_refuses_the_card(self):
        found = parse("I \u2014 You gain 1 life.\nII \u2014 Do something odd.", "Enchantment", subtypes=["Saga"])
        self.assertEqual((found.clips, found.problems), (None, ["Do something odd"]))


class ReadAheadTest(SagaGame):
    def start(self, text=LIFE, **details):
        super().start("Read ahead (Choose a chapter and start with that many lore counters. Add one after your draw step. "
                      f"Skipped chapters don't trigger. Sacrifice after III.)\n{text}", keywords=["Read ahead"], **details)

    def arrive(self, chapter):
        obj = self.put("tester", 0, "hand")
        asked, _ = run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), chapter)
        self.finish()
        return asked[0]

    def test_702_155b_its_controller_chooses_where_to_start(self):
        self.start()
        asked = self.arrive("2")
        self.assertEqual([o.label for o in asked.options], ["Chapter 1", "Chapter 2", "Chapter 3"])
        tester, = self.game.state.permanents()
        self.assertEqual((tester.counters["lore"], self.life()), (2, 50))

    def test_702_155a_skipped_chapters_do_not_happen_on_the_turn_it_enters(self):
        self.start()
        self.arrive("Chapter 1")
        tester, = self.game.state.permanents()
        self.lore(tester, 2)
        self.assertEqual(self.life(), 141)

    def test_702_155a_but_they_do_later(self):
        self.start()
        self.arrive("Chapter 1")
        tester, = self.game.state.permanents()
        self.game.state.turn += 1
        self.lore(tester, 2)
        self.assertEqual(self.life(), 151)

    def test_the_last_chapter_first(self):
        self.start()
        self.arrive("Chapter 3")
        self.assertEqual((self.game.state.permanents(), self.life()), ([], 140))


if __name__ == "__main__":
    unittest.main()
