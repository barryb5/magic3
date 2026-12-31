"""Mayhem: casting a card from the graveyard on the turn it was discarded (rule 702.187)."""
import unittest

from tests.test_engine import card, names, run
from tests.test_wordings import Wordings


class MayhemTest(Wordings):
    def discard(self, key="tester", player=0):
        """Discards it, and returns the card it becomes in the graveyard."""
        obj = self.put(key, player, "hand")
        self.do({"action": "discard", "player": player, "count": 1}, choices=[obj.card.data["name"]] if self.hand(player) > 1 else [])
        return self.game.state.objects[self.game.state.became[obj.id]]

    def casts(self):
        """What can be cast, apart from the commander."""
        return [self.game.label(a) for a in self.game.available_actions(0) if a["action"] == "cast" and a["from"] != "command"]

    def test_702_187b_it_can_be_cast_the_turn_it_was_discarded(self):
        self.custom("Draw a card.\nMayhem {G}{G}", cost="{5}")
        self.discard()
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.pool("GG")
        self.assertEqual(self.offered(), ["Cast Tester (mayhem) {G}{G}"])
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.hand(), self.graveyard(), names(self.game, "exile")), (1, ["tester"], []))

    def test_702_187b_not_if_it_went_there_another_way(self):
        self.custom("Draw a card.\nMayhem {G}")
        self.put("tester", zone="graveyard")
        self.pool("GGG")
        self.assertEqual(self.offered(), [])
        self.put("tester", zone="library")
        self.do({"action": "mill", "player": 0, "count": 1})
        self.assertEqual((self.graveyard(), self.offered()), (["tester", "tester"], []))

    def test_702_187b_not_on_a_later_turn(self):
        self.custom("Draw a card.\nMayhem {G}")
        self.discard()
        self.pool("GGG")
        self.assertEqual(len(self.offered()), 1)
        self.game.state.turn += 1
        self.assertEqual(self.offered(), [])

    def test_400_7_not_again_once_it_has_resolved(self):
        self.custom("Draw a card.\nMayhem {G}")
        self.discard()
        self.pool("GG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.graveyard(), self.offered()), (["tester"], []))

    def test_702_187b_paying_a_cost_by_discarding_counts(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "Draw a card.\nMayhem {G}"),
                      outlet=card("Outlet", "Enchantment", "{1}", "Discard a card: You gain 1 life."))
        self.put("outlet")
        self.put("tester", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Activate Outlet", "Tester", "Pass", "Pass", "Cast Tester (mayhem)", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.hand(), 1)

    def test_a_permanent_and_when_it_can_be_cast(self):
        for text, instant in (("Mayhem {G}", False), ("Flash\nMayhem {G}", True)):
            self.custom(text, "Creature", pt=(2, 2), keywords=["Flash", "Mayhem"] if instant else ["Mayhem"])
            self.discard()
            self.pool("GG")
            self.game.state.step = "upkeep"
            self.assertEqual(bool(self.offered()), instant)
            self.game.state.step = "main-1"
            run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
            self.assertEqual([o.card.key for o in self.game.state.permanents()], ["tester"])

    def test_702_187c_a_land_can_be_played(self):
        self.custom("When this land enters from a graveyard, you lose 2 life.\n{T}: Add {R}.\nMayhem", "Land", cost=None)
        self.discard()
        self.assertEqual(self.offered(), ["Play Tester"])
        run(self.game.priority(), "Play Tester", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual((self.life(), self.offered()[:1]), (38, ["Tap Tester for {R}"]))
        self.custom("When this land enters from a graveyard, you lose 2 life.\n{T}: Add {R}.\nMayhem", "Land", cost=None)
        self.put("tester", zone="graveyard")
        self.assertEqual(self.offered(), [])
        self.enter("tester")
        self.assertEqual(self.life(), 40)

    def test_if_its_mayhem_cost_was_paid(self):
        text = "You gain 1 life. If this spell's mayhem cost was paid, you gain 5 life instead.\nMayhem {G}"
        for mayhem, life in ((True, 45), (False, 41)):
            self.custom(text)
            self.discard() if mayhem else self.put("tester", zone="hand")
            self.pool("GG")
            run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Pass", "Pass")
            self.assertEqual(self.life(), life)

    def test_if_it_was_cast_from_your_graveyard(self):
        text = "When this creature enters, if it was cast from your graveyard, it deals 2 damage to target opponent.\nMayhem {G}"
        self.custom(text, "Creature", pt=(1, 1))
        self.discard()
        self.pool("GG")
        run(self.game.priority(), "Cast Tester", "Pass", "Pass", "Player 1", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.life(1), 38)
        self.enter("tester")
        self.assertEqual(self.life(1), 38)

    GIVES = "Each nonland card in your graveyard has mayhem. The mayhem cost is equal to its mana cost."

    def test_702_187b_every_card_in_your_graveyard_can_have_it(self):
        self.permanent(self.GIVES)
        self.discard("bear")
        self.discard("forest")
        self.put("bear", zone="graveyard")
        self.discard("bear", player=1)
        self.pool("GG")
        self.assertEqual(self.casts(), ["Cast Bear (mayhem) {1}{G}"])
        self.assertFalse(any(a["action"] == "play-land" for a in self.game.available_actions(0)))
        run(self.game.priority(), "Cast Bear (mayhem)", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(self.graveyard(), ["forest", "bear"])

    def test_702_34a_so_can_flashback(self):
        self.permanent("During your turn, each instant and sorcery card in your graveyard has flashback. "
                       "The flashback cost is equal to that card's mana cost.")
        self.put("nights-whisper", zone="graveyard")
        self.put("bear", zone="graveyard")
        self.pool("BBGG")
        self.assertEqual(self.casts(), ["Cast Night's Whisper (flashback) {1}{B}"])
        run(self.game.priority(), "Cast Night", "Pass", "Pass", "Pass", "Pass")
        self.assertEqual(names(self.game, "exile"), ["nights-whisper"])

    def test_601_2f_spells_from_your_graveyard_can_cost_less(self):
        self.permanent("Spells you cast from your graveyard cost {1} less to cast.\n" + self.GIVES)
        self.discard("bear")
        self.put("bear", zone="hand")
        self.pool("GG")
        self.assertEqual(set(self.casts()), {"Cast Bear (mayhem) {G}", "Cast Bear {1}{G}"})


if __name__ == "__main__":
    unittest.main()
