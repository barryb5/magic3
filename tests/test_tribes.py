"""Wordings of decks built on creature types and on attacking more than once: changing what creatures are, more counters as they
enter, extra combats, and what protects them."""
from tests.test_combat import attack, block, fight
from tests.test_engine import card, names, run
from tests.test_punishers import Punishers

ELF = {"elf": card("Elf", "Creature", "{G}", pt=(1, 1), subtypes=["Elf"]), "orc": card("Orc", "Creature", "{G}", pt=(2, 2), subtypes=["Orc"])}


class Tribes(Punishers):
    def holding(self, text, types="Instant", cost="{G}", players=2, **more):
        """A game with nothing in play, and this card in player 0's hand."""
        details = {key: more.pop(key) for key in ("keywords",) if key in more}
        self.start("", "Creature", players, spell=card("Tester", types, cost, text, **details), **{**ELF, **more})
        self.game.state.remove(self.game.state.permanents()[0])
        from tests.test_parser import parse
        self.assertEqual(parse(text, types, **details).problems, [], text)

    def casts(self, mana, *choices):
        self.spell(0, "spell", mana, *choices)

    def types(self, obj):
        return self.seen(obj)["subtypes"]

    def activates(self, mana, *choices, label="Activate Tester"):
        self.pool(mana)
        choices = [label, *choices]
        self.go_on(self.game.priority(), choices)
        self.answer(*choices)


class KindsTest(Tribes):
    def test_base_size_and_another_type(self):
        self.start("{G}: Until end of turn, each Elf creature you control has base power and toughness 5/5 and becomes a Dinosaur in addition "
                   "to its other creature types.", "Creature", **ELF)
        elf, orc, theirs = self.put("elf"), self.put("orc"), self.put("elf", 1)
        elf.counters["+1/+1"] = 1
        self.activates("G")
        self.assertEqual([self.size(o) for o in (elf, orc, theirs)], [(6, 6), (2, 2), (1, 1)])
        self.assertEqual(self.types(elf), ["Elf", "Dinosaur"])
        self.next_turn(1)
        self.assertEqual((self.size(elf), self.types(elf)), ((2, 2), ["Elf"]))

    def test_base_size_x_and_all_creature_types(self):
        self.start("{X}: Until end of turn, creatures you control have base power and toughness X/X and gain all creature types.", "Creature", **ELF)
        elf, theirs = self.put("elf"), self.put("elf", 1)
        self.activates("GGG", "X = 3")
        self.assertEqual((self.size(elf), self.size(theirs)), ((3, 3), (1, 1)))
        self.assertTrue({"Elf", "Wolf", "Dragon"} <= set(self.types(elf)))

    def test_all_creature_types_with_more_power(self):
        self.holding("Until end of turn, creatures you control get +2/+0 and gain all creature types.")
        elf = self.put("elf")
        self.casts("G")
        self.assertEqual(self.size(elf), (3, 1))
        self.assertIn("Wolf", self.types(elf))

    def test_creatures_target_player_controls(self):
        self.holding("Creatures target player controls get +0/+1 and gain all creature types until end of turn.")
        elf, theirs = self.put("elf"), self.put("elf", 1)
        self.casts("G", "Player 1")
        self.assertEqual((self.size(elf), self.size(theirs)), ((1, 1), (1, 2)))
        self.assertIn("Wolf", self.types(theirs))

    def test_a_land_becomes_a_creature_with_all_creature_types(self):
        self.start("{G}: Tester becomes a 2/2 creature with all creature types until end of turn. It's still a land.", "Land")
        land = self.game.state.permanents()[0]
        self.activates("G")
        seen = self.seen(land)
        self.assertEqual((self.size(land), set(seen["types"]), "Elf" in seen["subtypes"]), ((2, 2), {"Land", "Creature"}, True))
        self.next_turn(1)
        self.assertEqual(self.seen(land)["types"], ["Land"])

    def test_target_land_becomes_a_creature_and_is_still_a_land(self):
        self.start("{T}: Target land you control becomes a 3/3 Elemental creature with haste until end of turn. It's still a land. Activate only as a sorcery.", "Creature")
        self.lands(1), self.lands(1, 1)
        land = self.game.state.permanents()[1]
        self.game.state.step = "main-1"
        self.activates("", f"#{land.id}")
        seen = self.seen(land)
        self.assertEqual((self.size(land), set(seen["types"]), set(seen["subtypes"])), ((3, 3), {"Land", "Creature"}, {"Forest", "Elemental"}))
        self.assertIn("haste", seen["keywords"])

    def test_it_is_the_chosen_type_and_its_companions_trigger_twice(self):
        self.start("As Tester enters, choose a creature type.\nTester is the chosen type in addition to its other types.\n"
                   "If a triggered ability of another creature you control of the chosen type triggers, it triggers an additional time.", "Artifact Creature",
                   subtypes=["Golem"], friend=card("Friend", "Creature", "{G}", "When Friend enters, you gain 1 life.", pt=(1, 1), subtypes=["Elf"]),
                   stranger=card("Stranger", "Creature", "{G}", "When Stranger enters, you gain 1 life.", pt=(1, 1), subtypes=["Orc"]))
        tester = self.game.state.permanents()[0]
        tester.kind = "Elf"
        self.assertEqual(self.types(tester), ["Golem", "Elf"])
        for key, gained in (("friend", 2), ("stranger", 1)):
            obj = self.put(key, 0, "hand")
            self.loses(-gained, {"action": "move", "object": obj.id, "to": "battlefield"}, player=0)


class EntersWithTest(Tribes):
    def comes(self, key, player=0):
        obj = self.put(key, player, "hand")
        self.go_on(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), [])
        self.answer()
        return self.game.state.permanents()[-1].counters["+1/+1"]

    def test_others_of_a_type_enter_with_another_counter(self):
        text = "Each other Elf creature you control enters with an additional +1/+1 counter on it."
        self.start(text, "Creature", subtypes=["Elf"], odd=card("Odd", "Creature", "{G}", pt=(1, 1), keywords=["Changeling"]), **ELF)
        self.assertEqual([self.comes("elf"), self.comes("orc"), self.comes("elf", 1), self.comes("odd")], [1, 0, 0, 1])
        self.assertEqual(self.comes("tester"), 1)  # from the one already there
        self.assertEqual(self.comes("elf"), 2)

    def test_so_do_tokens(self):
        self.start("Each other Elf creature you control enters with an additional +1/+1 counter on it.", "Creature")
        self.do({"action": "create-token", "player": 0, "count": 2, "name": "Elf", "types": ["Creature"], "subtypes": ["Elf"], "power": 1, "toughness": 1})
        self.assertEqual([o.counters["+1/+1"] for o in self.game.state.permanents()], [0, 1, 1])

    def test_a_spell_enters_with_a_counter_for_each_of_something(self):
        self.start("Whenever you cast your first Elf creature spell each turn, that creature enters with an additional +1/+1 counter on it for each Dog and/or Wolf you control.",
                   "Creature", subtypes=["Wolf"], dog=card("Dog", "Creature", "{G}", pt=(1, 1), subtypes=["Dog"]), **ELF)
        self.put("dog"), self.put("dog", 1)
        for counters in (2, 0):
            self.spell(0, "elf", "G")
            self.assertEqual(self.game.state.permanents()[-1].counters["+1/+1"], counters)


class ProtectTest(Tribes):
    def test_creature_spells_cant_be_countered(self):
        self.start("Creature spells can't be countered.", "Creature", no=card("No", "Instant", "{G}", "Counter target spell."),
                   free=card("Free", "Instant", "{G}", "You gain 1 life."))
        for key, where in (("bear", "battlefield"), ("free", "graveyard")):
            spell = self.put(key, 1, "hand")
            self.game.state.active = 1
            self.go_on(self.game.carry_out([{"action": "cast", "object": spell.id, "player": 1}]), ["Cast"])
            on_stack = self.game.state.zone("stack")[-1]
            self.do({"action": "counter", "object": on_stack})
            self.assertEqual(on_stack in self.game.state.zone("stack"), key == "bear")

    def test_phasing_out_one_or_if_kicked_all(self):
        text = "Kicker {2}\nTarget creature phases out. If this spell was kicked, each creature target player controls phases out instead."
        self.holding(text, keywords=["Kicker"])
        mine, first, second = self.put("elf"), self.put("elf", 1), self.put("orc", 1)
        self.casts("G", f"#{first.id}")
        self.assertEqual([o.zone for o in (mine, first, second)], ["battlefield", "phased-out", "battlefield"])
        self.put("spell", 0, "hand")
        self.pool("GGG")
        third = self.put("elf", 1)
        choices = ["kicker", "Player 1"]
        self.go_on(self.game.priority(), choices)
        self.answer(*choices)
        self.assertEqual([o.zone for o in (mine, second, third)], ["battlefield", "phased-out", "phased-out"])

    def test_life_total_cant_change_and_protection_from_everything(self):
        self.holding("Until your next turn, your life total can't change and you gain protection from everything. All permanents you control phase out.\nExile Tester.",
                     poke=card("Poke", "Instant", "{G}", "Spell deals 2 damage to target player.".replace("Spell", "Poke")))
        elf, theirs = self.put("elf"), self.put("elf", 1)
        self.casts("G")
        self.assertEqual((elf.zone, theirs.zone, names(self.game, "exile")), ("phased-out", "battlefield", ["spell"]))
        self.loses(0, self.loss(0, 3), {"action": "gain-life", "player": 0, "amount": 2}, player=0)
        self.put("poke", 1, "hand")
        self.game.state.active = 1
        self.pool("G", 1)
        steps = self.game.priority()
        decision = next(steps)
        while "Poke" not in " ".join(o.label for o in decision.options):
            decision = steps.send(next(o.id for o in decision.options if o.label == "Pass"))
        decision = steps.send(next(o.id for o in decision.options if "Poke" in o.label))
        self.assertNotIn("Player 0", " ".join(o.label for o in decision.options))

    def test_all_creatures_able_to_block_it_do_so(self):
        lure = self.start("All creatures able to block Tester do so.", "Creature", players=2)
        other = self.put("bear")
        blocker = self.put("bear", 1)
        self.game.state.active = 0
        asked = fight(self.game, attack(lure, 1), attack(other, 1), block(blocker, lure))
        offered = next(d for d in asked if any("blocks" in o.label for o in d.options))
        self.assertFalse(any(o.label == "Done" for o in offered.options))
        self.assertEqual([o.label for o in offered.options if f"#{other.id}" in o.label.split("blocks")[-1]], [])


class CombatsTest(Tribes):
    def added(self):
        return list(self.game.state.steps)

    def test_another_combat_in_your_combat_phase(self):
        self.holding("Untap all creatures you control. If it's your combat phase, there is an additional combat phase after this phase.")
        elf = self.put("elf")
        for player, step, more in ((0, "main-1", 0), (0, "declare-blockers", 1)):
            elf.tapped = True
            self.game.state.step, self.game.state.steps = step, []
            self.casts("G")
            self.assertEqual((elf.tapped, self.added().count("declare-attackers")), (False, more), step)

    def test_another_combat_and_main_phase_in_your_main_phase(self):
        self.holding("Untap all creatures you control that attacked this turn. If it's your main phase, there is an additional combat phase after this phase, "
                     "followed by an additional main phase.", "Sorcery")
        self.game.state.step, self.game.state.steps = "main-1", []
        self.casts("G")
        found = self.added()
        self.assertEqual((found[0], found[-1], found.count("declare-attackers")), ("begin-combat", "main-2", 1))

    def test_702_173_freerunning(self):
        killer = card("Killer", "Creature", "{G}", pt=(1, 1), subtypes=["Assassin"])
        self.holding("Freerunning {G} (You may cast this spell for its freerunning cost if you dealt combat damage to a player this turn with an Assassin or commander.)\nYou gain 1 life.",
                     "Instant", "{5}", keywords=["Freerunning"], killer=killer)
        self.put("spell", 0, "hand")
        one, two = self.put("elf"), self.put("killer")
        for attacker, may in ((one, False), (two, True)):
            fight(self.game, attack(attacker, 1))
            self.game.state.step = "main-2"
            self.pool("G")
            self.assertEqual(any("Cast Tester" in self.game.label(a) for a in self.game.available_actions(0)), may)

    def test_cast_only_during_combat_on_your_turn(self):
        self.holding("Cast this spell only during combat on your turn.\nYou gain 1 life.")
        self.put("spell", 0, "hand")
        for active, step, may in ((0, "main-1", False), (0, "begin-combat", True), (0, "end-combat", True), (1, "declare-attackers", False)):
            self.game.state.active, self.game.state.step = active, step
            self.pool("G")
            self.assertEqual(any("Cast Tester" in self.game.label(a) for a in self.game.available_actions(0)), may, (active, step))


class OthersTest(Tribes):
    def test_603_7_damage_to_the_player_who_was_chosen(self):
        self.holding("Choose target opponent. Whenever a creature you control deals combat damage to that player this turn, create a tapped Treasure token.", players=3)
        one, two = self.put("elf"), self.put("orc")
        self.casts("G", "Player 2")
        fight(self.game, attack(one, 1), attack(two, 2))
        self.assertEqual(len(self.tokens()), 1)
        self.assertTrue(self.game.state.permanents()[-1].tapped)

    def test_one_mana_of_each_color_among_permanents(self):
        two = card("Two", "Creature", "{G}", pt=(1, 1))
        two["faces"][0]["colors"] = ["W", "G"]
        self.start("Vivid — {T}: For each color among permanents you control, add one mana of that color.", "Creature", two=two,
                   gold=card("Gold", "Instant", "{W}{G}", "You gain 1 life."), rich=card("Rich", "Instant", "{G}{G}", "You gain 1 life."))
        self.put("gold", 0, "hand"), self.put("rich", 0, "hand"), self.put("two")
        offered = [self.game.label(a) for a in self.game.available_actions(0)]
        self.assertTrue(any("Gold" in label for label in offered))
        self.assertFalse(any("Rich" in label for label in offered))

    def test_that_player_is_the_controller_of_what_was_destroyed(self):
        text = ("Destroy target artifact, enchantment, or nonbasic land an opponent controls. That player may search their library for a land card "
                "with a basic land type, put it onto the battlefield, then shuffle.")
        dual = card("Dual", "Land", None, "{T}: Add {G}.", subtypes=["Swamp", "Forest"])
        self.holding(text, players=3, rock=card("Rock", "Artifact", "{1}", "{T}: Add {C}."), cave=card("Cave", "Land", None, "{T}: Add {C}."), dual=dual)
        rock = self.put("rock", 2)
        for key in ("cave", "dual"):
            self.put(key, 2, "library")
        self.casts("G", f"#{rock.id}", "Yes", "Dual")
        self.assertEqual(names(self.game, "battlefield"), ["dual"])
        self.assertEqual(self.game.state.permanents()[0].controller, 2)
        self.assertIn("cave", names(self.game, "library", 2))

    def test_channel_costs_less_for_each_legendary_creature(self):
        text = "Channel — {3}{G}, Discard this card: You gain 1 life. This ability costs {1} less to activate for each legendary creature you control."
        self.start(text, "Land", keywords=["Channel"], hero=card("Hero", "Creature", "{G}", pt=(1, 1), supertypes=["Legendary"]))
        self.put("tester", 0, "hand")
        for heroes, may in ((0, False), (1, True)):
            [self.put("hero") for _ in range(heroes)]
            self.pool("GGG")
            self.assertEqual(any(a["action"] == "activate" for a in self.game.available_actions(0)), may)

    def test_its_controller_sacrifices_it_then_creates_tokens(self):
        self.holding("Target creature's controller sacrifices it, then creates X 1/1 green and white Elf Warrior creature tokens, where X is that creature's power.")
        orc = self.put("orc", 1)
        orc.counters["+1/+1"] = 1
        self.casts("G", f"#{orc.id}")
        self.assertEqual((names(self.game, "graveyard", 1), len(self.tokens(1)), self.tokens(0)), (["orc"], 3, []))

    def test_tokens_for_excess_damage(self):
        self.holding("Target creature you control deals damage equal to its power to target creature you don't control. "
                     "Create a number of 1/1 green Elf Warrior creature tokens equal to the amount of excess damage dealt this way.")
        orc, elf = self.put("orc"), self.put("elf", 1)
        orc.counters["+1/+1"] = 2
        self.casts("G", f"#{orc.id}", f"#{elf.id}")
        self.assertEqual(len(self.tokens()), 3)

    def test_mills_a_random_number_then_digs_for_a_different_card(self):
        self.holding("Counter target spell. Choose 1, 2, or 3 at random. Its controller mills that many cards, then exiles cards from the top of their library "
                     "until they exile a nonland card with a different name than that spell. They may cast that card without paying its mana cost. "
                     "Then they put the exiled cards on the bottom of their library in a random order.", free=card("Free", "Instant", "{G}", "You gain 1 life."))
        seen = set()
        for _ in range(8):
            for zone in ("library", "graveyard", "hand"):
                for id in list(self.game.state.zone(zone, 1)):
                    self.game.state.remove(self.game.state.objects[id])
            for obj in self.game.state.permanents():
                self.game.state.remove(obj)
            for key in ("orc", "free", "forest", "forest", "forest", "forest"):  # the last is on top
                self.put(key, 1, "library")
            self.go_on(self.game.carry_out([{"action": "cast", "object": self.put("free", 1, "hand").id, "player": 1}]), ["Cast"])
            self.casts("G", "Cast Orc")
            milled = names(self.game, "graveyard", 1).count("forest")
            self.assertEqual((names(self.game, "battlefield"), names(self.game, "exile")), (["orc"], []))
            self.assertCountEqual(names(self.game, "library", 1), ["free"] + ["forest"] * (4 - milled))
            self.assertEqual(self.life(1), 40)
            seen.add(milled)
        self.assertTrue(seen <= {1, 2, 3} and len(seen) > 1, seen)

    def test_614_12b_what_was_chosen_as_it_entered_is_all_it_does(self):
        text = ("As Tester enters, choose Mardu or Jeskai.\n• Mardu — If a creature attacking causes a triggered ability of a permanent you control to trigger, "
                "that ability triggers an additional time.\n• Jeskai — At the beginning of your upkeep, create a 1/1 red Goblin creature token. It gains lifelink and haste until end of turn.")
        brave = card("Brave", "Creature", "{G}", "Whenever Brave attacks, you gain 1 life.", pt=(1, 1))
        for choice, tokens, gained in (("Mardu", 0, 2), ("Jeskai", 1, 1)):
            self.start(text, brave=brave)
            self.game.state.remove(self.game.state.permanents()[0])
            obj = self.put("tester", 0, "hand")
            choices = [choice]
            self.go_on(self.game.carry_out([{"action": "move", "object": obj.id, "to": "battlefield"}]), choices)
            self.assertEqual(choices, [])
            self.begin("upkeep", 0)
            self.answer()
            self.assertEqual(len(self.tokens()), tokens)
            if tokens:
                self.assertTrue({"lifelink", "haste"} <= set(self.seen(self.game.state.permanents()[-1])["keywords"]))
            brave_ = self.put("brave")
            fight(self.game, attack(brave_, 1))
            self.assertEqual(self.life(), 40 + gained)
