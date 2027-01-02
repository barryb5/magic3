"""Copies that differ from what they copy (rules 707.2 and 707.9), and abilities given in quotation marks."""
from tests.test_engine import card, run
from tests.test_parser import parse
from tests.test_wordings import Wordings


class Copied(Wordings):
    LORD = card("Lord", "Artifact Creature", "{2}{G}", "Flying", pt=(5, 5), supertypes=["Legendary"], subtypes=["Elf", "Equipment"],
                keywords=["Flying"])
    LORD["faces"][0]["colors"] = ["G"]

    def copied(self, but, what="target creature", key="lord", rest=""):
        """What a token copy of this looks like, with this after "except"."""
        self.new_game(lord=self.LORD, tester=card("Tester", "Sorcery", "{G}", f"Create a token that's a copy of {what}, except {but}.{rest}"))
        original = self.put(key, 1)  # so that a legend isn't a second one of theirs
        self.cast("tester", "G", f"#{original.id}")
        self.token = next(o for o in self.game.state.permanents() if o.card.token)
        return self.seen(self.token)


class ExceptTest(Copied):
    def test_707_9b_a_size_color_and_type_replace_its_own(self):
        seen = self.copied("it's a 4/4 black Zombie")
        self.assertEqual((seen["power"], seen["toughness"], seen["colors"]), (4, 4, ["B"]))
        self.assertEqual((seen["types"], sorted(seen["subtypes"])), (["Artifact", "Creature"], ["Equipment", "Zombie"]))
        self.assertIn("flying", seen["keywords"])

    def test_205_1a_a_card_type_replaces_the_others(self):
        seen = self.copied("it's a 6/6 green Dinosaur creature with trample")
        self.assertEqual((seen["types"], seen["subtypes"], seen["power"]), (["Creature"], ["Dinosaur"], 6))
        self.assertIn("trample", seen["keywords"])

    def test_in_addition_to_its_other_types(self):
        seen = self.copied("it's a 3/3 black Zombie creature in addition to its other types")
        self.assertEqual((seen["colors"], sorted(seen["subtypes"])), (["B"], ["Elf", "Equipment", "Zombie"]))
        seen = self.copied("it's a 3/3 black Zombie in addition to its other colors and types")
        self.assertEqual(seen["colors"], ["G", "B"])

    def test_it_loses_all_other_card_types(self):
        for but in ("it's an enchantment and loses all other card types", "it's an enchantment and it loses all other card types"):
            seen = self.copied(but)
            self.assertEqual((seen["types"], seen["subtypes"]), (["Enchantment"], []))

    def test_legendary_or_not(self):
        for but in ("it's not legendary", "the token isn't legendary", "it isn't legendary and it's an Illusion in addition to its other types"):
            self.assertEqual(self.copied(but)["supertypes"], [], but)
        self.assertEqual(self.copied("it's legendary", key="bear")["supertypes"], ["Legendary"])
        seen = self.copied("it's legendary in addition to its other types, and it has haste", key="bear")
        self.assertEqual((seen["supertypes"], seen["types"]), (["Legendary"], ["Creature"]))
        self.assertIn("haste", seen["keywords"])

    def test_707_9_several_changes(self):
        seen = self.copied("it isn't legendary, is a Spirit in addition to its other types, and has haste")
        self.assertEqual(seen["supertypes"], [])
        self.assertIn("Spirit", seen["subtypes"])
        self.assertIn("haste", seen["keywords"])

    def test_707_9_a_different_name_keeps_the_copied_abilities(self):
        text = "Create a token that's a copy of target creature you control, except its name is Tester, the Many and it's 1/1."
        self.new_game(tester=card("Tester", "Sorcery", "{G}", text))
        elves = self.put("llanowar-elves")
        self.cast("tester", "G", f"#{elves.id}")
        token = next(o for o in self.game.state.permanents() if o.card.token)
        self.assertEqual((self.seen(token)["name"], self.size(token)), ("Tester, the Many", (1, 1)))
        token.ready = True
        self.assertEqual(sum(a["action"] == "mana" for a in self.game.available_actions(0)), 2)

    def test_they(self):
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "Create two tokens that are copies of target creature you control, except "
                                  "they're 3/3 Dragon creatures in addition to their other types, and they have flying."))
        bear = self.put("bear")
        self.cast("tester", "G", f"#{bear.id}")
        tokens = [self.seen(o) for o in self.game.state.permanents() if o.card.token]
        self.assertEqual([(t["power"], t["subtypes"], t["keywords"]) for t in tokens], [(3, ["Bear", "Dragon"], ["flying"])] * 2)

    def test_707_3_a_copy_of_a_copy_keeps_the_changes(self):
        self.copied("it's a 4/4 black Zombie")
        self.do({"action": "create-token", "player": 0, "copy": self.token.id})
        self.assertEqual(sum(self.size(o) == (4, 4) for o in self.game.state.permanents()), 2)

    def test_changeling(self):
        self.assertIn("Goblin", self.copied("it has changeling", key="bear")["subtypes"])

    def test_a_legend_says_what_he_or_she_is(self):
        text = "{G}: Tester becomes a copy of target creature until end of turn, except his name is Tester, he's 4/4, and he has flying and this ability."
        self.new_game(tester=card("Tester", "Creature", "{G}", text, pt=(1, 1), supertypes=["Legendary"]))
        tester, bear = self.put("tester"), self.put("bear", 1)
        self.pool("G")
        run(self.game.priority(), "Activate", f"#{bear.id}", "Pass", "Pass")
        seen = self.seen(tester)
        self.assertEqual((seen["name"], self.size(tester), "flying" in seen["keywords"]), ("Tester", (4, 4), True))
        self.pool("G")
        self.assertEqual(sum(a["action"] == "activate" for a in self.game.available_actions(0)), 1)

    def test_a_copy_that_enters_attacking(self):
        self.assertEqual(parse("Create a tapped and attacking token that's a copy of target creature you control, except it isn't legendary.",
                               "Sorcery").problems, [])

    def test_half_its_size(self):
        """Half of what it was as it left, with what had been done to it."""
        for how, size in (("up", (3, 3)), ("down", (2, 2))):
            self.new_game(lord=self.LORD, tester=card("Tester", "Instant", "{B}", "Destroy target creature. If that creature dies this way, its controller creates "
                          "two tokens that are copies of that creature, except their power is half that creature's power and their toughness is half that "
                          f"creature's toughness. Round {how} each time."))
            bear = self.put("bear", 1)
            bear.counters["+1/+1"] = 3
            self.cast("tester", "B", f"#{bear.id}")
            self.assertEqual([(o.controller, self.size(o)) for o in self.game.state.permanents() if o.card.token], [(1, size)] * 2)

    def test_unknown_changes_are_refused(self):
        for but in ("it doesn't copy that creature's color", "its power is half that creature's power", "it's tapped"):  # a token has no color to keep
            self.refuses(f"Create a token that's a copy of target creature, except {but}.", "Sorcery")


class QuotedTest(Copied):
    """Abilities in quotation marks, which something has besides its own."""

    def test_707_9a_a_copy_has_an_ability_its_original_lacks(self):
        self.copied('it has haste and "At the beginning of the end step, sacrifice this token."', key="bear")
        self.assertIn("haste", self.seen(self.token)["keywords"])
        self.game.state.step = "end"
        self.game.happened("begin-step", step="end")
        self.game._react()
        run(self.game.settle())
        run(self.game.resolve_top())
        self.assertEqual([o.card.token for o in self.game.state.permanents() if o.key == "bear"], [False])

    def test_what_follows_the_quotation(self):
        self.copied('it has "When this token dies, you gain 3 life."', key="bear", rest=" You gain 1 life.")
        self.assertEqual(self.life(), 41)
        self.do({"action": "destroy", "object": self.token.id})
        run(self.game.settle())
        run(self.game.resolve_top())
        self.assertEqual(self.life(), 44)

    def test_an_activated_ability(self):
        self.copied('it has "{G}: This creature gets +1/+1 until end of turn."', key="bear")
        self.pool("G")
        run(self.game.priority(), "Activate Bear", "Pass", "Pass")
        self.assertEqual(self.size(self.token), (3, 3))

    def test_a_mana_ability(self):
        self.copied('it has "{T}: Add {U}."', key="bear")
        self.token.ready = True
        self.assertEqual([a["adds"] for a in self.game.available_actions(0) if a["action"] == "mana"], [[["U"]]])

    def test_a_static_ability(self):
        self.copied('it has "Other creatures you control get +1/+1."', key="bear")
        self.assertEqual(self.size(self.put("bear")), (3, 3))
        self.assertEqual(self.size(self.token), (2, 2))

    def test_tokens_with_an_ability(self):
        self.custom('Create two 1/1 red Devil creature tokens with "When this token dies, you gain 1 life."')
        self.cast("tester", "G")
        self.do(*[{"action": "destroy", "object": o.id} for o in self.game.state.permanents()])
        run(self.game.settle(), "")
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())
        self.assertEqual(self.life(), 42)

    def test_creatures_that_have_an_ability(self):
        self.permanent('Other creatures you control have "Whenever this creature attacks, you gain 1 life."')
        bear = self.put("bear")
        self.assertEqual(len(self.seen(bear)["keywords"]), 1)
        self.game.happened("attack", object=bear.id, card="bear", by=0)
        self.game._react()
        run(self.game.settle())
        run(self.game.resolve_top())
        self.assertEqual(self.life(), 41)

    def test_an_aura_that_gives_an_ability(self):
        self.assertEqual(parse('Enchant creature\nEnchanted creature gets +1/+1 and has "{T}: Draw a card."', "Enchantment",
                               subtypes=["Aura"], keywords=["Enchant"]).problems, [])

    def test_losing_all_abilities_takes_these_too(self):
        self.copied('it has "Creatures you control get +1/+1."', key="bear")
        self.assertEqual(self.size(self.token), (3, 3))
        self.game.board.post("effect", affects=[self.token.id], operations={"6": {"lose-all": True}}, timestamp=999, duration="always")
        self.assertEqual(self.size(self.token), (2, 2))

    def test_an_ability_that_cannot_be_read_is_refused(self):
        for text in ('Create a token that\'s a copy of target creature, except it has "Do something odd."',
                     'Create a 1/1 red Devil creature token with "This token enters tapped."',
                     'Create a 1/1 red Devil creature token with "Flying."'):
            self.refuses(text, "Sorcery")


    TWICE = card("Twice", "Enchantment", "{G}", 'Enchant creature\nEnchanted creature has "Whenever this creature attacks, you gain 1 life."',
                 subtypes=["Aura"], keywords=["Enchant"])

    def attack(self, bear):
        self.game.nap()
        self.game.happened("attack", object=bear.id, card="bear", by=0)
        self.game._react()
        run(self.game.settle())
        while self.game.state.zone("stack"):
            run(self.game.resolve_top())
        return self.life() - 40

    def test_113_2c_the_same_ability_twice_triggers_twice(self):
        self.new_game(twice=self.TWICE)
        bear = self.put("bear")
        for _ in range(2):
            self.put("twice").host = {"object": bear.id}
        self.assertEqual(self.attack(bear), 2)

    def test_113_2c_a_copy_given_it_twice(self):
        self.copied('it has "Whenever this token attacks, you gain 1 life."', key="bear")
        self.put("tester", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Cast Tester", f"#{self.token.id}", "Pass", "Pass")
        token = max((o for o in self.game.state.permanents() if o.card.token), key=lambda o: o.id)
        self.assertEqual(self.attack(token), 2)

    def test_113_2c_a_static_ability_twice(self):
        self.new_game(twice=card("Twice", "Enchantment", "{G}", 'Enchant creature\nEnchanted creature has "Other creatures you control get +1/+1."',
                                 subtypes=["Aura"], keywords=["Enchant"]))
        bear, other = self.put("bear"), self.put("bear")
        for _ in range(2):
            self.put("twice").host = {"object": bear.id}
        self.assertEqual((self.size(bear), self.size(other)), ((2, 2), (4, 4)))


class BecomeTest(Wordings):
    """A permanent that becomes a copy of another, in layer 1 (rule 613.2a)."""

    def test_707_4_until_end_of_turn(self):
        for text in ("{G}: This creature becomes a copy of target creature until end of turn.",
                     "{G}: Until end of turn, this creature becomes a copy of target creature."):
            tester, elves = self.permanent(text, pt=(4, 4)), self.put("llanowar-elves")
            tester.counters["+1/+1"] = 1
            self.pool("G")
            run(self.game.priority(), "Activate Tester", f"#{elves.id}", "Pass", "Pass")
            self.assertEqual((self.seen(tester)["name"], self.size(tester)), ("Llanowar Elves", (2, 2)))
            self.assertEqual([self.game.label(a) for a in self.game.available_actions(0) if a["action"] == "activate"], [])
            self.game.expire("turn")
            self.assertEqual((self.seen(tester)["name"], self.size(tester)), ("Tester", (5, 5)))

    def test_for_good_and_with_this_ability(self):
        tester = self.permanent("{G}: This creature becomes a copy of target creature, except it has this ability.")
        elves, bear = self.put("llanowar-elves"), self.put("bear", 1)
        for target, name in ((elves, "Llanowar Elves"), (bear, "Bear")):
            self.pool("G")
            run(self.game.priority(), "Activate", f"#{target.id}", "Pass", "Pass")
            self.game.expire("turn")
            self.assertEqual(self.seen(tester)["name"], name)
        self.pool("G")
        self.assertEqual(sum(a["action"] == "activate" for a in self.game.available_actions(0)), 1)

    def test_an_earlier_copy_comes_back(self):
        tester = self.permanent("{G}: This creature becomes a copy of target creature, except it has this ability.")
        elves, bear = self.put("llanowar-elves"), self.put("bear")
        self.do({"action": "become-copy", "object": tester.id, "copy": elves.id})
        self.do({"action": "become-copy", "object": tester.id, "copy": bear.id, "duration": "turn"})
        self.assertEqual(self.seen(tester)["name"], "Bear")
        self.game.expire("turn")
        self.assertEqual(self.seen(tester)["name"], "Llanowar Elves")

    def test_offering_actions_ends_no_copy_or_changed_word(self):
        bear, copy, reworded = self.put("bear"), self.put("llanowar-elves"), self.put("llanowar-elves")
        for player in (0, 1):
            self.do({"action": "become-copy", "object": copy.id, "copy": bear.id, "duration": "next-turn", "player": player})
            reworded.words = [*reworded.words, {"kind": "creature", "old": "Elf", "new": "Goblin", "duration": "next-turn", "player": player}]
        left = []
        for end in (lambda: self.game.available_actions(0), lambda: self.game.expire("turn"), lambda: self.game.expire("next-turn", 1),
                    lambda: self.game.expire("next-turn", 0)):
            end()
            left.append(([c["player"] for c in copy.copies], [w["player"] for w in reworded.words], self.seen(copy)["name"]))
        self.assertEqual(left, [([0, 1], [0, 1], "Bear"), ([0, 1], [0, 1], "Bear"), ([0], [0], "Bear"), ([], [], "Llanowar Elves")])

    def test_you_may_have_it_become_a_copy(self):
        self.permanent("At the beginning of combat on your turn, you may have this creature become a copy of another target creature "
                       "until end of turn, except it has haste.")
        self.assertEqual(parse("At the beginning of combat on your turn, you may have this creature become a copy of another target "
                               "creature until end of turn, except it has haste.").problems, [])

    def test_each_other_creature_becomes_a_copy(self):
        text = "Choose target creature you control. Each other creature you control becomes a copy of that creature until end of turn."
        self.new_game(tester=card("Tester", "Sorcery", "{G}", text))
        elves, bear, theirs = self.put("llanowar-elves"), self.put("bear"), self.put("bear", 1)
        self.cast("tester", "G", f"#{elves.id}")
        self.assertEqual([self.seen(o)["name"] for o in (elves, bear, theirs)], ["Llanowar Elves", "Llanowar Elves", "Bear"])
        self.assertEqual(elves.copies, [])

    def test_707_9d_it_keeps_its_own_color(self):
        tester = self.permanent("{G}: This creature becomes a copy of target creature, except it doesn't copy that creature's color.")
        tester.card.data["faces"][0]["colors"] = ["U"]
        elves = self.put("llanowar-elves")
        self.pool("G")
        run(self.game.priority(), "Activate", f"#{elves.id}", "Pass", "Pass")
        self.assertEqual((self.seen(tester)["name"], self.seen(tester)["colors"], self.seen(elves)["colors"]), ("Llanowar Elves", ["U"], ["G"]))

    def test_it_does_not_enter_again(self):
        tester = self.permanent("{G}: This creature becomes a copy of target creature.")
        sage = self.put("solemn-simulacrum")
        self.do({"action": "become-copy", "object": tester.id, "copy": sage.id})
        run(self.game.settle())
        self.assertEqual(self.game.state.zone("stack"), [])


class EnterTest(Wordings):
    def enters(self, text, key, cost="{G}", **extra):
        self.new_game(tester=card("Tester", "Creature", cost, text, pt=(0, 0)), **extra)
        original = self.put(key)
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=[f"#{original.id}"])
        return next(o for o in self.game.state.permanents() if o.card.key == "tester")

    def test_707_9d_it_enters_with_its_own_color(self):
        self.new_game(tester={**(it := card("Tester", "Creature", "{U}", "You may have this creature enter as a copy of any creature on the battlefield, "
                                            "except it doesn't copy that creature's color.", pt=(0, 0))), "faces": [{**it["faces"][0], "colors": ["U"]}]})
        elves, obj = self.put("llanowar-elves"), self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"}, choices=[f"#{elves.id}"])
        clone = next(o for o in self.game.state.permanents() if o.card.key == "tester")
        self.assertEqual((self.seen(clone)["name"], self.seen(clone)["colors"]), ("Llanowar Elves", ["U"]))

    def test_an_ability_in_quotation_marks_that_gives_itself(self):
        text = ('You may have this creature enter as a copy of any creature on the battlefield, except it has "At the beginning of your upkeep, you may '
                'have this creature become a copy of target creature, except it has this ability."')
        clone = self.enters(text, "bear", elves=card("Elves", "Creature", "{G}", "", pt=(1, 1)))
        elves = self.put("elves")
        for _ in range(2):  # it still has the ability after it became the other
            self.game.state.step = "upkeep"
            self.game.happened("begin-step", step="upkeep", player=0)
            self.game._react()
            run(self.game.settle(), f"#{elves.id}")
            run(self.game.resolve_top(), "Yes")
            self.assertEqual(self.seen(clone)["name"], "Elves")

    def test_707_9e_with_another_counter(self):
        text = "You may have this creature enter as a copy of a creature you control, except it enters with an additional +1/+1 counter on it."
        self.assertEqual(self.size(self.enters(text, "bear")), (3, 3))

    def test_a_counter_only_for_some_types(self):
        text = ("You may have this creature enter as a copy of a permanent you control, except it enters with an additional +1/+1 counter on "
                "it if it's a creature, it enters with an additional loyalty counter on it if it's a planeswalker, and it isn't legendary.")
        walker = card("Walker", "Planeswalker", "{G}", supertypes=["Legendary"])
        walker["faces"][0]["loyalty"] = {"value": 3}
        self.assertEqual(self.enters(text, "walker", walker=walker).counters["loyalty"], 4)
        self.assertEqual(dict(self.enters(text, "bear").counters), {"+1/+1": 1})
        self.assertEqual(dict(self.enters(text, "forest").counters), {})

    def test_x_more_counters(self):
        self.new_game(tester=card("Tester", "Creature", "{X}{G}", "You may have this creature enter as a copy of a creature you control, "
                                  "except it enters with X additional +1/+1 counters on it.", pt=(0, 0)))
        bear = self.put("bear")
        self.cast("tester", "GGG", "2", "Pass", "Pass", f"#{bear.id}", passes=0)
        self.assertEqual(self.size(next(o for o in self.game.state.permanents() if o.card.key == "tester")), (4, 4))

    def test_707_9_a_clone_with_another_name_and_an_ability(self):
        text = ('You may have this creature enter as a copy of a creature you control, except its name is Tester, it\'s legendary in addition '
                'to its other types, and it has "{G}: You gain 1 life."')
        clone = self.enters(text, "llanowar-elves")
        seen = self.seen(clone)
        self.assertEqual((seen["name"], seen["supertypes"]), ("Tester", ["Legendary"]))
        self.pool("G")
        run(self.game.priority(), "Activate", "Pass", "Pass")
        self.assertEqual(self.life(), 41)
