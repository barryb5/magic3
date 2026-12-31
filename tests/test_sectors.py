"""Space Beleren and the sectors it divides creatures into (rules 702.158 and 704.5u)."""
import unittest

from magic3.engine.game import Game
from tests.test_combat import attack, fight
from tests.test_damage import PermanentCase
from tests.test_engine import card, run
from tests.test_parser import deck

TEXT = ("Space sculptor (Space Beleren divides the battlefield into alpha, beta, and gamma sectors. If a creature isn't assigned to a sector, its "
        "controller assigns it to one. Opponents assign first.)\n+1: Creatures in each sector can be blocked this turn only by creatures in the same "
        "sector.\n−1: Put a +1/+1 counter on each creature in the sector of your choice.\n−5: Destroy all creatures in the sector of your choice.")


def beleren(loyalty=5):
    data = card("Space Beleren", "Planeswalker", "{2}{U}{U}", TEXT, supertypes=["Legendary"], subtypes=["Jace"],)
    data["faces"][0]["loyalty"] = {"raw": str(loyalty), "value": loyalty}
    return data


class SectorTest(PermanentCase):
    def new_game(self, players=2):
        self.game = Game([deck(**{"space-beleren": beleren()})] * players)
        self.game.state.step = "main-1"

    def sectors(self, *objects):
        return [obj.sector for obj in objects]

    def test_704_5u_opponents_choose_first_and_each_for_their_own(self):
        mine, theirs = self.creature(0, 2, 2), self.creature(1, 1, 1)
        obj = self.game.state.add_card(0, "x", beleren(), "hand")
        run(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]))
        asked, _ = run(self.game.settle(), "beta", "gamma")
        self.assertEqual([d.player for d in asked], [1, 0])
        self.assertEqual(self.sectors(mine, theirs), ["gamma", "beta"])

    def test_704_5u_a_creature_that_arrives_later(self):
        self.enter(0, beleren())
        bear = self.enter(1, card("Bear", "Creature", "{G}", pt=(2, 2)), "alpha")
        self.assertEqual(bear.sector, "alpha")

    def test_702_158b_they_are_forgotten_once_nothing_has_space_sculptor(self):
        bear = self.creature(1, 2, 2)
        jace = self.enter(0, beleren(), "alpha")
        self.do({"action": "move", "object": jace.id, "to": "graveyard"})
        self.assertEqual(bear.sector, None)

    def test_only_creatures_in_the_same_sector_can_block(self):
        attacker, same, other = self.creature(0, 2, 2), self.creature(1, 0, 3), self.creature(1, 0, 3)
        self.enter(0, beleren(), "alpha", "beta", "alpha")
        run(self.game.priority(), "[+1]")
        asked = fight(self.game, attack(attacker))
        blocks = [o.label for d in asked if d.kind == "block" for o in d.options]
        self.assertTrue(any(f"#{same.id}" in b for b in blocks))
        self.assertFalse(any(f"#{other.id} " in b and "blocks" in b for b in blocks))

    def test_counters_on_a_sector_of_your_choice(self):
        one, two = self.creature(0, 2, 2), self.creature(1, 2, 2)
        self.enter(0, beleren(), "alpha", "beta")
        run(self.game.priority(), "[-1]", "Pass", "Pass", "alpha")
        self.assertEqual((one.counters["+1/+1"], two.counters["+1/+1"]), (0, 1))

    def test_destroy_a_sector(self):
        one, two = self.creature(0, 2, 2), self.creature(1, 2, 2)
        self.enter(0, beleren(), "alpha", "beta")
        run(self.game.priority(), "[-5]", "Pass", "Pass", "beta")
        self.assertEqual(self.alive(one, two), [False, True])


if __name__ == "__main__":
    unittest.main()
