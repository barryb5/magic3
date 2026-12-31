"""Creatures, creature spells and creature cards that are every creature type."""
from tests.test_engine import card
from tests.test_shared_wordings import SharedCase

NEXUS = ("Creatures you control are every creature type. The same is true for creature spells you control and "
         "creature cards you own that aren't on the battlefield.")


class EveryTypeTest(SharedCase):
    def start(self, text="Draw a card.", types="Sorcery", nexus=NEXUS):
        self.new_game(nexus=card("Nexus", "Artifact", "{4}", nexus), tester=card("Tester", types, "{G}", text),
                      small=card("Small", "Creature", "{G}", pt=(1, 1)), idol=card("Idol", "Artifact", "{3}"),
                      lord=card("Lord", "Artifact", "{3}", "Whenever you cast a Goblin spell, you gain 1 life."),
                      cheap=card("Cheap", "Artifact", "{3}", "Elf spells you cast cost {1} less to cast."))
        self.nexus = self.put("nexus")

    def kinds(self, obj):
        self.game.nap()
        return self.game.look(obj)["subtypes"]

    def test_your_creatures_on_the_battlefield(self):
        self.start()
        mine, theirs, idol = self.put("bear"), self.put("bear", 1), self.put("idol")
        self.assertTrue({"Bear", "Elf", "Goblin", "Zubera"} <= set(self.kinds(mine)))
        self.assertEqual((self.kinds(theirs), self.kinds(idol)), (["Bear"], []))

    def test_only_while_it_is_there(self):
        self.start()
        mine = self.put("bear")
        self.kinds(mine)
        self.do({"action": "move", "object": self.nexus.id, "to": "graveyard"})
        self.assertEqual(self.kinds(mine), ["Bear"])

    def test_the_first_sentence_alone(self):
        self.start("Return target Elf card from your graveyard to your hand.", nexus="Creatures you control are every creature type.")
        self.put("small", zone="graveyard")
        self.assertEqual(self.offered(), [])

    def test_creature_spells_you_control(self):
        self.start()
        self.put("lord")
        self.cast("small", "G")
        self.assertEqual(self.game.state.players[0].life, 41)

    def test_what_they_cost(self):
        self.start()
        self.put("cheap")
        self.put("bear", zone="hand")
        self.pool("G")
        self.assertIn("Cast Bear {G}", [o.label for o in next(self.game.priority()).options])

    def test_creature_cards_in_a_graveyard(self):
        self.start("Return target Elf card from your graveyard to your hand.")
        elf, _ = self.put("small", zone="graveyard"), self.put("idol", zone="graveyard")
        self.put("small", 1, zone="graveyard")
        self.cast("tester", "G", f"#{elf.id}")
        self.assertEqual([self.game.state.objects[i].key for i in self.game.state.zone("hand", 0)], ["small"])

    def test_creature_cards_in_a_library(self):
        self.start("Search your library for an Elf card, reveal it, put it into your hand, then shuffle.")
        self.put("small", zone="library")
        self.play(then=["Small"])
        self.assertEqual([self.game.state.objects[i].key for i in self.game.state.zone("hand", 0)], ["small"])
