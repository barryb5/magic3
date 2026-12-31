"""Abilities that trigger when a creature that was dealt damage this turn dies, as Shelob, Child of Ungoliant has."""
from tests.test_engine import card, run
from tests.test_parser import ParserGame, parse

FOOD = ("create a token that's a copy of that creature, except it's a Food artifact with \"{2}, {T}, Sacrifice this token: "
        "You gain 3 life,\" and it loses all other card types.")
SHELOB = "Whenever another creature dealt damage this turn by a Spider you controlled dies, " + FOOD


class DamagedDiesTest(ParserGame):
    TEXT = SHELOB

    def setUp(self):
        spider = card("Spider", "Creature", "{G}", pt=(2, 4), subtypes=["Spider"])
        ogre = card("Ogre", "Creature", "{G}", "When this creature enters, you gain 1 life.", pt=(3, 3), supertypes=["Legendary"], subtypes=["Ogre"])
        self.new_game(spider=spider, ogre=ogre, tester=card("Tester", "Creature", "{G}", self.TEXT, pt=(8, 8), subtypes=["Spider"]))

    def hit(self, source, target, amount=1):
        self.do({"action": "damage", "source": source.id, "object": target.id, "amount": amount})

    def kill(self, *objects, choices=()):
        self.do(*[{"action": "destroy", "object": obj.id} for obj in objects])
        run(self.game.settle(), *choices)

    def triggers(self):
        return len(self.game.state.zone("stack"))

    def test_a_creature_that_a_spider_damaged_becomes_a_food(self):
        self.put("tester")
        ogre = self.put("ogre", 1)
        self.hit(self.put("spider"), ogre, 3)
        self.resolve()
        [token] = [o for o in self.game.state.permanents() if o.card.token]
        seen = self.seen(token)
        self.assertEqual((seen["controller"], seen["name"], seen["supertypes"]), (0, "Ogre", ["Legendary"]))
        self.assertEqual((seen["types"], seen["subtypes"]), (["Artifact"], ["Food"]))

    def test_707_2_the_food_keeps_the_abilities_and_can_be_eaten(self):
        self.put("tester")
        ogre = self.put("ogre", 1)
        self.hit(self.put("spider"), ogre, 3)
        self.resolve()
        run(self.game.settle())
        run(self.game.resolve_top())  # the Ogre's own ability
        self.assertEqual(self.life(), 41)
        [token] = [o for o in self.game.state.permanents() if o.card.token]
        self.pool("GG")
        run(self.game.priority(), next(o.label for o in self.offers() if o.data.get("object") == token.id and o.data["action"] == "activate"),
            "Pass", "Pass")
        self.assertEqual((self.life(), self.tokens()), (44, []))

    def offers(self):
        return next(self.game.priority()).options

    def test_it_can_die_later_in_the_turn_of_something_else(self):
        self.put("tester")
        bear = self.put("ogre", 1)
        self.hit(self.put("spider"), bear)
        self.kill(bear)
        self.assertEqual(self.triggers(), 1)

    def test_not_without_damage_from_a_spider_you_controlled(self):
        self.put("tester")
        hurt = [self.put("ogre", 1), self.put("bear", 1), self.put("bear", 1)]
        self.hit(self.put("spider", 1), hurt[0])
        self.hit(self.put("bear"), hurt[1])
        self.kill(*hurt)
        self.assertEqual(self.triggers(), 0)

    def test_once_however_many_spiders_damaged_it(self):
        self.put("tester")
        ogre = self.put("ogre", 1)
        for _ in range(2):
            self.hit(self.put("spider"), ogre)
        self.kill(ogre)
        self.assertEqual(self.triggers(), 1)

    def test_each_of_several_that_die_together(self):
        self.put("tester")
        spider, hurt = self.put("spider"), [self.put("bear", 1), self.put("bear", 1)]
        for bear in hurt:
            self.hit(spider, bear)
        self.kill(*hurt, choices=["tester-3"])  # which of the two goes on the stack first
        self.assertEqual(self.triggers(), 2)

    def test_the_controller_as_the_damage_was_dealt_counts(self):
        self.put("tester")
        for before, after, expected in ((0, 1, 1), (1, 0, 0)):
            ogre, spider = self.put("ogre", 1), self.put("spider", before)
            self.hit(spider, ogre)
            spider.controller = after
            self.game.nap()
            self.kill(ogre)
            self.assertEqual(self.triggers(), expected, before)
            self.game.state.zone("stack").clear()

    def test_a_spider_that_has_left_counts(self):
        self.put("tester")
        ogre, spider = self.put("ogre", 1), self.put("spider")
        self.hit(spider, ogre)
        self.kill(spider)
        self.kill(ogre)
        self.assertEqual(self.triggers(), 1)

    def test_damage_from_before_this_card_entered_counts(self):
        ogre = self.put("ogre", 1)
        self.hit(self.put("spider"), ogre)
        self.put("tester")
        self.kill(ogre)
        self.assertEqual(self.triggers(), 1)

    def test_603_10a_they_die_together(self):
        tester, ogre = self.put("tester"), self.put("ogre", 1)
        self.hit(tester, ogre)
        self.kill(tester, ogre)
        self.assertEqual(self.triggers(), 1)

    def test_not_itself(self):
        tester = self.put("tester")
        self.hit(self.put("spider"), tester)
        self.kill(tester)
        self.assertEqual(self.triggers(), 0)

    def test_not_damage_from_an_earlier_turn(self):
        self.put("tester")
        ogre = self.put("ogre", 1)
        self.hit(self.put("spider"), ogre)
        self.do({"action": "end-turn"})
        self.kill(ogre)
        self.assertEqual(self.triggers(), 0)


class DamagedByItselfTest(DamagedDiesTest):
    """The older wording, as Madame Vastra has."""
    TEXT = "Whenever a creature dealt damage by this creature this turn dies, you gain 1 life."

    def test_only_damage_from_this_creature_counts(self):
        tester, ogre, bear = self.put("tester"), self.put("ogre", 1), self.put("bear", 1)
        self.hit(tester, ogre)
        self.hit(self.put("spider"), bear)
        self.kill(ogre, bear)
        self.assertEqual(self.triggers(), 1)


for name in [n for n in vars(DamagedDiesTest) if n.startswith("test_")]:
    setattr(DamagedByItselfTest, name, None)  # those are about Spiders


class RefusedTest(ParserGame):
    def test_sources_that_cannot_be_recognised_are_refused(self):
        for source in ("a source you controlled", "another Spider you controlled"):
            text = f"Whenever a creature dealt damage this turn by {source} dies, draw a card."
            self.assertIsNone(parse(text, pt=(1, 1)).clips, source)
