"""Cards that put creatures and other permanents onto the battlefield from a hand, library or graveyard, and cascade several times."""
from tests.test_combat import attack, fight
from tests.test_costs_and_mana import CostCase
from tests.test_engine import card, names, run
from tests.test_parser import parse


class IntoPlayCase(CostCase):
    def library(self, *keys, player=0):
        """Makes this their library. The last is the top card."""
        self.game.state.library(player).clear()
        for key in keys:
            self.put(key, player, zone="library")

    def there(self, zone="battlefield", player=None):
        return sorted(names(self.game, zone, player))

    def new(self, text, types="Sorcery", cost="{G}", **details):
        kinds = {"small": card("Small", "Creature", "{G}", pt=(1, 1)), "big": card("Big", "Creature", "{3}{G}", pt=(4, 4)),
                 "red": card("Red", "Creature", "{R}", pt=(2, 1)), "golem": card("Golem", "Artifact Creature", "{2}", pt=(2, 2)),
                 "idol": card("Idol", "Artifact", "{3}"), "dryad": card("Dryad", "Land Creature", None, pt=(1, 1))}
        for key, color, value in (("small", "G", 1), ("big", "G", 4), ("red", "R", 1), ("golem", None, 2), ("idol", None, 3), ("dryad", "G", 0)):
            kinds[key]["faces"][0]["colors"] = [color] if color else []
            if value:
                kinds[key]["faces"][0]["manaCost"]["manaValue"] = value
        self.new_game(tester=card("Tester", types, cost, text, **details), **kinds)


class RepeatedKeywordTest(IntoPlayCase):
    def test_702_85c_each_instance_of_cascade_triggers(self):
        for line, times in (("Cascade", 1), ("Cascade, cascade", 2), ("Cascade, cascade, cascade, cascade", 4)):
            with self.subTest(line):
                self.new(line, "Creature", "{8}{G}{G}", pt=(10, 10), keywords=["Cascade"])
                self.cards["tester"]["faces"][0]["manaCost"]["manaValue"] = 10
                self.library(*["small"] * 6)
                self.put("tester", zone="hand")
                self.pool("G" * 10)
                steps = self.game.priority()
                decision = next(steps)
                try:
                    while True:  # casts everything it is offered, and passes until the stack is empty
                        wanted = next((o for o in decision.options if o.label.startswith("Cast ")), None) \
                            or next((o for o in decision.options if o.label == "Pass"), decision.options[0])
                        decision = steps.send(wanted.id)
                except StopIteration:
                    pass
                while self.game.state.zone("stack"):
                    run(self.game.resolve_top())
                self.assertEqual(sum(e["action"] == "trigger" for e in self.game.log), times)
                self.assertEqual(self.there().count("small"), times)

    def test_another_keyword_twice_is_not_read(self):
        self.assertEqual(parse("Exalted, exalted", "Creature", keywords=["Exalted"]).clips, None)


class FromHandTest(IntoPlayCase):
    ANY = "Put any number of creature cards from your hand onto the battlefield."

    def test_any_number_of_creatures(self):
        self.new(self.ANY)
        for key in ("small", "big", "idol", "red"):
            self.put(key, zone="hand")
        self.play(then=["Small", "Red", "No more"])
        self.assertEqual((self.there(), self.there("hand", 0)), (["red", "small"], ["big", "idol"]))

    def test_they_enter_together(self):
        self.new(self.ANY + "\nDraw a card.")
        for key in ("small", "big"):
            self.put(key, zone="hand")
        self.play(then=["Small", "Big"])
        entered = [i for i, e in enumerate(self.game.log) if e["action"] == "enter-battlefield"]
        self.assertEqual(entered[1] - entered[0], 1)

    def test_none_is_a_number(self):
        self.new(self.ANY)
        self.put("small", zone="hand")
        self.play(then=["No more"])
        self.assertEqual(self.there("hand", 0), ["small"])

    def test_cards_drawn_first_can_be_put_there(self):
        self.new("Draw cards equal to the greatest toughness among creatures you control, then put any number of creature cards from your hand "
                 "onto the battlefield.")
        self.put("big")
        self.library("small", "red", "idol", "idol", "idol")
        self.play(then=["Red"])
        self.assertEqual((self.there(), self.there("hand", 0)), (["big", "red"], ["idol"] * 3))

    PURPHOROS = ("{2}{R}: You may put a red creature card or an artifact creature card from your hand onto the battlefield. "
                 "Sacrifice it at the beginning of the next end step.")

    def purphoros(self, *choices):
        self.new(self.PURPHOROS, "Enchantment")
        self.put("tester")
        for key in ("small", "red", "golem", "idol"):
            self.put(key, zone="hand")
        self.pool("RRR")
        return run(self.game.priority(), "Activate Tester", "Pass", "Pass", *choices)[0]

    def test_either_of_two_kinds_of_card(self):
        asked = self.purphoros("Golem")
        labels = [o.label for d in asked if d.kind == "choose" for o in d.options]
        self.assertEqual([any(name in label for label in labels) for name in ("Red", "Golem", "Small", "Idol")], [True, True, False, False])
        self.assertEqual(self.there(), ["golem", "tester"])

    def test_603_7_it_is_sacrificed_at_the_next_end_step(self):
        self.purphoros("Red")
        self.game.state.steps = ["end"]
        run(self.game._play_steps())
        self.assertEqual((self.there(), self.there("graveyard", 0)), (["tester"], ["red"]))

    def test_nothing_is_sacrificed_if_nothing_was_put_there(self):
        self.purphoros("No more")
        self.game.state.steps = ["end"]
        run(self.game._play_steps())
        self.assertEqual((self.there(), self.there("graveyard", 0)), (["tester"], []))

    def test_you_must_be_allowed_not_to(self):
        self.assertIsNone(parse("Put a creature card from your hand onto the battlefield.").clips)


class SearchUpToXTest(IntoPlayCase):
    ZENITH = ("Search your library for a green creature card with mana value X or less, put it onto the battlefield, then shuffle. "
              "Shuffle Tester into its owner's library.")

    def test_a_card_that_costs_x_or_less(self):
        self.new(self.ZENITH, cost="{X}{G}")
        self.library("small", "big", "red")
        asked = self.play("X = 3", mana="GGGG", then=["Small"])
        self.assertEqual([o.label for d in asked if d.kind == "search" for o in d.options], ["Small", "Find nothing"])
        self.assertEqual(self.there(), ["small"])

    def test_the_spell_is_shuffled_into_its_owners_library(self):
        self.new(self.ZENITH, cost="{X}{G}")
        self.library("small", "red")
        self.play("X = 1", mana="GG", then=["Small"])
        self.assertEqual((self.there("library", 0), self.there("graveyard", 0), self.game.state.zone("stack")), (["red", "tester"], [], []))
        last = [e["action"] for e in self.game.log if e["action"] == "shuffle" or e["action"] == "move" and e.get("to") == "library"]
        self.assertEqual(last[-2:], ["move", "shuffle"])

    def test_702_34a_a_spell_cast_with_flashback_is_exiled_instead(self):
        self.new(self.ZENITH, cost="{X}{G}")
        spell = self.put("tester", zone="stack")
        spell.exile_instead, spell.choices = True, {"x": 0}
        run(self.game.resolve_top(), "Find nothing")
        self.assertEqual((self.there("exile"), "tester" in self.there("library", 0)), (["tester"], False))

    FINALE = ("Search your library and/or graveyard for a creature card with mana value X or less and put it onto the battlefield. "
              "If you search your library this way, shuffle. If X is 10 or more, creatures you control get +X/+X and gain haste until end of turn.")

    def finale(self, x, *choices):
        self.new(self.FINALE, cost="{X}{G}{G}")
        self.library("small", "red", "idol")
        self.put("small", zone="graveyard")
        self.put("big", zone="graveyard")
        return self.play(f"X = {x}", mana="G" * (x + 2), then=choices)

    def shuffles(self):
        return sum(e["action"] == "shuffle" for e in self.game.log)

    def test_the_library_and_the_graveyard(self):
        asked = self.finale(1, "Search your library too", "Small (graveyard)")
        labels = [o.label for o in [d for d in asked if d.kind == "search"][-1].options]
        self.assertEqual(labels, ["Red", "Small", "Small (graveyard)", "Find nothing"])
        self.assertEqual((self.there(), self.there("graveyard", 0), self.shuffles()), (["small"], ["big", "tester"], 1))

    def test_only_the_graveyard_does_not_shuffle(self):
        asked = self.finale(4, "Search only your graveyard", "Big")
        labels = [o.label for o in [d for d in asked if d.kind == "search"][-1].options]
        self.assertEqual(labels, ["Big (graveyard)", "Small (graveyard)", "Find nothing"])
        self.assertEqual((self.there(), self.shuffles()), (["big"], 0))

    def test_ten_or_more_also_makes_what_it_found_bigger(self):
        for x, size, haste in ((9, (4, 4), False), (10, (14, 14), True)):
            self.finale(x, "Search your library too", "Big")
            big, = self.game.state.permanents()
            self.assertEqual((self.size(big), "haste" in self.seen(big)["keywords"]), (size, haste))

    def test_to_hand_from_either_place(self):
        self.new("Search your library and/or graveyard for a card named Big, reveal it, and put it into your hand. If you search your library "
                 "this way, shuffle.")
        self.put("big", zone="graveyard")
        self.play(then=["Search only", "Big"])
        self.assertEqual(self.there("hand", 0), ["big"])


class RevealTest(IntoPlayCase):
    WAVE = ("Reveal the top X cards of your library. You may put any number of permanent cards with mana value X or less from among them onto "
            "the battlefield. Then put all cards revealed this way that weren't put onto the battlefield into your graveyard.")

    def test_any_number_of_permanents_that_cost_x_or_less(self):
        self.new(self.WAVE, cost="{X}{G}{G}{G}")
        self.library("red", "small", "big", "lightning-bolt", "forest")
        asked = self.play("X = 3", mana="G" * 6, then=["Forest"])
        dug = [[o.label for o in d.options] for d in asked if d.kind == "dig"]
        self.assertEqual(dug, [["Forest", "Take nothing"]])  # Big costs 4, and the others are too deep
        self.assertEqual((self.there(), self.there("graveyard", 0), self.there("library", 0)),
                         (["forest"], ["big", "lightning-bolt", "tester"], ["red", "small"]))

    def test_several_enter_together(self):
        self.new(self.WAVE, cost="{X}{G}{G}{G}")
        self.library("red", "small", "idol", "forest")
        self.play("X = 4", mana="G" * 7, then=["Forest", "Idol", "Red", "No more"])
        self.assertEqual((self.there(), self.there("graveyard", 0)), (["forest", "idol", "red"], ["small", "tester"]))

    ATTACK = ("Whenever Tester attacks, reveal cards from the top of your library until you reveal a creature card. Put that card onto the "
              "battlefield tapped and attacking and the rest on the bottom of your library in a random order.")

    def test_508_4_a_revealed_creature_enters_attacking(self):
        self.new(self.ATTACK, "Creature", pt=(2, 2))
        self.library("forest", "big", "idol", "idol")
        fight(self.game, attack(self.put("tester")))
        big = next(o for o in self.game.state.permanents() if o.card.key == "big")
        self.assertEqual((big.tapped, self.life(1)), (True, 34))
        self.assertEqual(names(self.game, "library", 0), ["idol", "idol", "forest"])

    def test_it_attacks_whom_you_like(self):
        self.new(self.ATTACK, "Creature", pt=(2, 2))
        self.new_game(3, **{k: self.cards[k] for k in ("tester", "big")})
        self.library("big")
        fight(self.game, attack(self.put("tester")), "Player 2")
        self.assertEqual((self.life(1), self.life(2)), (38, 36))

    def test_no_creature_to_reveal(self):
        self.new(self.ATTACK, "Creature", pt=(2, 2))
        self.library("forest", "idol")
        fight(self.game, attack(self.put("tester")))
        self.assertEqual((self.life(1), self.there("library", 0)), (38, ["forest", "idol"]))

    KASLEM = ("Whenever Tester deals combat damage to a player, reveal that many cards from the top of your library. You may put a creature card "
              "and/or a land card from among them onto the battlefield. Put the rest on the bottom in a random order.")

    def kaslem(self, cards, *choices):
        self.new(self.KASLEM, "Creature", pt=(3, 3))
        self.library(*cards)
        return [[o.label for o in d.options] for d in fight(self.game, attack(self.put("tester")), *choices) if d.kind == "dig"]

    def test_a_creature_and_a_land(self):
        dug = self.kaslem(("big", "forest", "small", "red"), "Red", "Forest")
        self.assertEqual(dug, [["Red", "Small", "Forest", "Take nothing"], ["Forest", "No more"]])
        self.assertEqual((self.there(), sorted(self.there("library", 0))), (["forest", "red", "tester"], ["big", "small"]))

    def test_a_card_that_is_both_leaves_room_for_either(self):
        dug = self.kaslem(("forest", "small", "dryad"), "Dryad", "Small")
        self.assertEqual(dug[1], ["Small", "Forest", "No more"])
        self.assertEqual(self.there(), ["dryad", "small", "tester"])

    def test_only_one_of_them_or_neither(self):
        self.kaslem(("small", "forest", "idol"), "Forest", "No more")
        self.assertEqual(self.there(), ["forest", "tester"])
        self.kaslem(("small", "forest", "idol"), "Take nothing")
        self.assertEqual((self.there(), self.there("library", 0)), (["tester"], ["forest", "idol", "small"]))


class BackTransformedTest(IntoPlayCase):
    def two_sided(self, front, back):
        self.new(front, "Creature", pt=(6, 5))
        god, land = self.cards["tester"], card("Temple", "Land", None, back)
        god["faces"].append(land["faces"][0])
        god["layout"] = "transform"
        self.new_game(tester=god, small=self.cards["small"])

    DIES = "When Tester dies, return it to the battlefield tapped and transformed under its owner's control."

    def test_712_14a_it_returns_with_its_other_side_up(self):
        self.two_sided(self.DIES, "{T}: Add {G}.")
        god = self.put("tester")
        self.do({"action": "destroy", "object": god.id})
        self.resolve()
        land, = self.game.state.permanents()
        self.assertEqual((self.seen(land)["name"], self.seen(land)["types"], land.tapped), ("Temple", ["Land"], True))

    def test_602_5_a_condition_and_a_sorcerys_timing(self):
        self.new("{T}: Add {G}.\n{2}{G}, {T}: Transform this land. Activate only if you control ten or more permanents and only as a sorcery.", "Land")
        self.put("tester")
        others = 8
        for _ in range(others):
            self.put("small")
        self.pool("GGG")
        offered = lambda: [o.label for o in next(self.game.priority()).options if o.label.startswith("Activate")]
        self.assertEqual(offered(), [])
        self.put("small")
        self.assertEqual(len(offered()), 1)
        self.game.state.step = "upkeep"
        self.assertEqual(offered(), [])
