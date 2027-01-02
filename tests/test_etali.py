"""Etali, Primal Conqueror with the cards of its own deck: what it exiles and casts, copies of it, and both of its faces."""
import json
import unittest
from pathlib import Path

from tests.test_casino_wordings import MORE, Case
from tests.test_engine import names

REAL = json.loads((Path(__file__).parent.parent / "decks" / "big-balls-casino.json").read_text(encoding="utf-8"))["cards"]
ETALI = "etali-primal-conqueror-etali-primal-sickness"
USED = [ETALI, "cursed-mirror", "twinflame", "electroduplicate", "orthion-hero-of-lavabrink", "rionya-fire-dancer", "jaxis-the-troublemaker",
        "panharmonicon"]


class EtaliTest(Case):
    def setUp(self):
        self.new_game(3, **MORE, **{key: REAL[key] for key in USED})
        for player in range(3):  # five Forests each
            for id in self.game.state.library(player)[5:]:
                self.game.state.remove(self.game.state.objects[id])

    def stack_library(self, player, *keys):
        """These cards go on top, the last of them at the very top."""
        return [self.put(key, player, "library") for key in keys]

    def etali(self, player=0, face=0):
        obj = self.put(ETALI, player)
        obj.face = face
        return obj

    def etalis(self):
        return [o for o in self.game.state.permanents() if self.seen(o)["name"].startswith("Etali")]

    def transforms(self, player=0):
        return [a for a in self.game.available_actions(player) if a["action"] == "activate" and "etali" in a["ability"]]

    def test_each_player_exiles_until_a_nonland_card(self):
        self.stack_library(0, "small", "big", "forest")
        self.stack_library(1, "small", "greeter", "forest", "island")
        self.stack_library(2, "relic")
        self.enters_field(self.put(ETALI, zone="hand"), "Cast Big", "Cast Greeter", "Cast Relic")
        self.assertEqual(self.field(), sorted(["big", "greeter", "etali-primal-conqueror", "relic"]))
        self.assertEqual(sorted(names(self.game, "exile")), ["forest", "forest", "island"])
        self.assertEqual([self.game.state.objects[self.game.state.library(p)[-1]].key for p in range(3)], ["small", "small", "forest"])
        owners = {o.key: (o.controller, o.card.owner) for o in self.game.state.permanents()}
        self.assertEqual((owners["greeter"], owners["relic"]), ((0, 1), (0, 2)))
        self.assertEqual(self.life(), 41)  # the greeter is mine
        self.assertEqual(sum(p.pool != [] for p in self.game.state.players), 0)

    def test_any_number_may_be_none(self):
        self.stack_library(0, "big")
        self.stack_library(1, "small")
        self.enters_field(self.put(ETALI, zone="hand"), "Cast Small", "Don't")
        self.assertEqual((self.field(), names(self.game, "exile")), (["etali-primal-conqueror", "small"], ["big", "forest", "forest", "forest", "forest", "forest"]))

    def test_608_2m_spells_go_to_their_owners_graveyards(self):
        self.stack_library(1, "bolt")
        self.enters_field(self.put(ETALI, zone="hand"), "Cast Bolt", "Player 1")
        self.assertEqual((self.life(1), names(self.game, "graveyard", 1), names(self.game, "graveyard", 0)), (37, ["bolt"], []))

    def copied(self):
        """Etali's ability triggered for the copy, though the legend rule put one of the two into the graveyard."""
        self.assertIn("big", self.field())
        self.assertEqual(len(self.etalis()), 1)

    def test_704_5j_a_token_copy_triggers_though_one_of_them_goes(self):
        for keep in ("first", "second"):
            self.setUp()
            old = self.etali()
            self.stack_library(1, "big")
            self.spell("twinflame", 0, old)
            self.auto(self.game.resolve_top())
            token = next(o for o in self.game.state.permanents() if o.card.token)
            self.go(f"Keep Etali, Primal Conqueror #{(old if keep == 'first' else token).id}", "Cast Big")
            self.copied()
            self.assertEqual(self.etalis(), [old if keep == "first" else token])

    def test_704_5j_cursed_mirror_as_etali(self):
        for keep in ("first", "second"):
            self.setUp()
            old = self.etali()
            self.stack_library(1, "big")
            mirror = self.put("cursed-mirror", zone="hand")
            self.auto(self.game.carry_out([{"action": "move", "object": mirror.id, "to": "battlefield"}]), "Etali")
            mirror = self.game.state.objects[self.game.state.became[mirror.id]]
            self.assertIn("haste", self.seen(mirror)["keywords"])
            self.assertEqual(self.size(mirror), (7, 7))
            self.go(f"Keep Etali, Primal Conqueror #{(old if keep == 'first' else mirror).id}", "Cast Big")
            self.copied()
            if keep == "second":  # at end of turn it is a Mirror again
                self.game.expire("turn")
                self.assertEqual((self.seen(mirror)["name"], self.seen(mirror)["types"]), ("Cursed Mirror", ["Artifact"]))

    def test_more_copies_trigger_more_often(self):
        old = self.etali()
        orthion = self.put("orthion-hero-of-lavabrink")
        for player in range(3):
            self.stack_library(player, *["small"] * 5)
        self.pool("RRRRRRRRR")
        action = next(a for a in self.game.available_actions(0) if a["action"] == "activate" and a["object"] == orthion.id and "6" in a["cost"])
        self.auto(self.game._activate(action), "Etali")
        self.go("Keep", "Cast Small")
        self.assertEqual(self.field().count("small"), 15)
        self.assertEqual(len(self.etalis()), 1)
        self.assertEqual(old.card.key, ETALI)

    def test_panharmonicon_doubles_it(self):
        self.put("panharmonicon")
        self.stack_library(1, "small", "small")
        self.enters_field(self.put(ETALI, zone="hand"), "Cast Small")
        self.assertEqual(self.field().count("small"), 2)

    def test_701_27a_it_transforms_for_mana_or_life(self):
        for mana, life in (("R" * 9 + "G", 40), ("R" * 9, 38)):
            self.setUp()
            etali = self.etali()
            self.pool(mana)
            action, = self.transforms()
            self.auto(self.game._activate(action))
            self.assertEqual((self.game.state.players[0].pool, self.life()), ([], life))
            self.go()
            seen = self.seen(etali)
            self.assertEqual((seen["name"], seen["power"], seen["toughness"]), ("Etali, Primal Sickness", 11, 11))
            self.assertLessEqual({"trample", "indestructible"}, set(seen["keywords"]))
            self.assertEqual(self.transforms(), [])

    def test_it_transforms_only_as_a_sorcery(self):
        etali = self.etali()
        self.pool("R" * 9 + "G")
        self.assertEqual(len(self.transforms()), 1)
        self.game.state.step = "end"
        self.assertEqual(self.transforms(), [])
        self.game.state.step = "main-1"
        self.put("rite", zone="stack")
        self.assertEqual(self.transforms(), [])
        self.game.state.zone("stack").clear()
        self.game.state.active = 1
        self.assertEqual(self.transforms(), [])
        self.assertEqual(etali.face, 0)

    def test_107_4f_8_mana_and_life_arent_enough(self):
        self.etali()
        self.pool("R" * 8)
        self.assertEqual(self.transforms(), [])

    def test_707_8a_a_token_copy_can_transform(self):
        old = self.etali()
        self.spell("electroduplicate", 0, old)
        self.auto(self.game.resolve_top())
        token = next(o for o in self.game.state.permanents() if o.card.token)
        self.go(f"Keep Etali, Primal Conqueror #{token.id}", "Don't")
        self.assertIn("haste", self.seen(token)["keywords"])
        self.pool("R" * 9 + "G")
        action, = self.transforms()
        self.assertEqual(action["object"], token.id)
        self.auto(self.game._activate(action))
        self.go()
        seen = self.seen(token)
        self.assertEqual((seen["name"], seen["power"]), ("Etali, Primal Sickness", 11))
        self.assertLessEqual({"trample", "indestructible", "haste"}, set(seen["keywords"]))  # the changes are to both faces

    def test_707_8a_a_copy_of_the_back_has_the_back_up(self):
        self.stack_library(1, "big")
        self.spell("electroduplicate", 0, self.etali(face=1))
        self.auto(self.game.resolve_top())
        token = next(o for o in self.game.state.permanents() if o.card.token)
        self.assertEqual(self.seen(token)["name"], "Etali, Primal Sickness")
        self.go()
        self.assertEqual(names(self.game, "exile"), [])  # which has no ability for entering

    def test_701_27d_a_mirror_cant_transform(self):
        old = self.etali()
        mirror = self.put("cursed-mirror", zone="hand")
        self.auto(self.game.carry_out([{"action": "move", "object": mirror.id, "to": "battlefield"}]), "Etali")
        mirror = self.game.state.objects[self.game.state.became[mirror.id]]
        self.go(f"Keep Etali, Primal Conqueror #{mirror.id}", "Don't")
        self.assertNotIn(old.id, self.game.state.objects)
        self.pool("R" * 9 + "G")
        self.auto(self.game._activate(self.transforms()[0]))
        self.go()
        self.assertEqual(self.seen(mirror)["name"], "Etali, Primal Conqueror")

    def test_704_5c_11_damage_is_11_poison(self):
        etali = self.etali(face=1)
        self.do({"action": "damage", "source": etali.id, "player": 1, "amount": 11, "combat": True})
        self.assertEqual(self.life(1), 29)
        self.go()
        self.assertTrue(self.game.state.players[1].lost)
        self.assertFalse(self.game.state.players[2].lost)

    def test_it_is_as_many_as_the_damage(self):
        etali = self.etali(face=1)
        self.do({"action": "damage", "source": etali.id, "player": 1, "amount": 4, "combat": True})
        self.go()
        self.assertEqual(self.game.state.players[1].poison, 4)
        self.do({"action": "damage", "source": etali.id, "player": 2, "amount": 4})  # not in combat
        self.go()
        self.assertEqual(self.game.state.players[2].poison, 0)

    def test_the_front_gives_no_poison(self):
        etali = self.etali()
        self.do({"action": "damage", "source": etali.id, "player": 1, "amount": 7, "combat": True})
        self.go()
        self.assertEqual(self.game.state.players[1].poison, 0)


if __name__ == "__main__":
    unittest.main()
