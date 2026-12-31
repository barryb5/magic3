"""Keywords that stand for a sentence the parser can read, and those that change blocking or damage (rule 702)."""
from magic3.engine import combat
from tests.test_engine import card, names, run
from tests.test_parser import parse
from tests.test_wordings import Wordings


class Keywords(Wordings):
    def has(self, line, *more, types="Creature", **details):
        """A Tester on the battlefield with this keyword."""
        return self.permanent("\n".join([line, *more]), types, keywords=[line.split("—")[0].split(" {")[0].rstrip(" 0123456789")], **details)

    def attack(self, *choices, active=0):
        self.game.state.active, self.game.state.step = active, "declare-attackers"
        run(combat.declare_attackers(self.game), *(choices or ("Tester",)))

    def block(self, *choices):
        self.game.state.step = "declare-blockers"
        run(combat.declare_blockers(self.game), *choices)

    def go(self, *choices):
        """Puts triggers on the stack and resolves everything there."""
        run(self.game.settle())
        choices = list(choices)
        while self.game.state.zone("stack"):
            run(self.game.resolve_top(), *choices)
            choices = []
            run(self.game.settle())

    def go_targeting(self, *choices):
        run(self.game.settle(), *choices)
        self.go()

    def life(self, player=0):
        return self.game.state.players[player].life

    def upkeep(self, *choices, active=0):
        self.game.state.active = active
        self.game.happened("begin-step", step="upkeep", player=active, nth=1)
        self.game._react()
        self.go(*choices)

    def kill(self, obj, *choices):
        self.do({"action": "destroy", "object": obj.id})
        self.go(*choices)

    def counters(self, obj, kind="+1/+1"):
        return obj.counters[kind]

    def alive(self, obj):
        return obj.id in self.game.state.zone("battlefield")

    def only(self, key="tester", player=0):
        found = [obj for obj in self.game.state.permanents() if obj.card.key == key and obj.controller == player]
        self.assertEqual(len(found), 1)
        return found[0]


class ComesBackTest(Keywords):
    def test_702_79a_persist(self):
        self.kill(self.has("Persist"))
        back = self.only()
        self.assertEqual(self.counters(back, "-1/-1"), 1)
        self.kill(back)
        self.assertEqual(self.graveyard(), ["tester"])

    def test_702_93a_undying(self):
        self.kill(self.has("Undying"))
        self.assertEqual(self.size(self.only()), (3, 3))
        self.kill(self.only())
        self.assertEqual(self.graveyard(), ["tester"])

    def test_702_84a_unearth(self):
        self.custom("Unearth {G}", "Creature", pt=(2, 2), keywords=["Unearth"])
        self.put("tester", zone="graveyard")
        self.pool("G")
        run(self.game.priority(), "Tester", "Pass", "Pass")
        back = self.only()
        self.assertIn("haste", self.seen(back)["keywords"])
        self.do({"action": "move", "object": back.id, "to": "hand"})  # it is exiled instead
        self.assertEqual(names(self.game, "exile"), ["tester"])

    def test_702_84a_unearth_exiles_it_at_the_end(self):
        self.custom("Unearth {G}", "Creature", pt=(2, 2), keywords=["Unearth"])
        self.put("tester", zone="graveyard")
        self.pool("G")
        run(self.game.priority(), "Tester", "Pass", "Pass")
        self.game.happened("begin-step", step="end", player=0, nth=1)
        self.game._react()
        self.go()
        self.assertEqual(names(self.game, "exile"), ["tester"])


class DeathTest(Keywords):
    def test_702_43a_modular(self):
        self.has("Modular 2", types="Artifact Creature".split()[1], pt=(0, 0))
        tester = self.enter("tester")
        self.assertEqual(self.size(tester), (2, 2))

    def test_702_135a_afterlife(self):
        self.kill(self.has("Afterlife 2"))
        spirits = [self.seen(obj) for obj in self.game.state.permanents()]
        self.assertEqual([(s["name"], sorted(s["colors"]), s["keywords"]) for s in spirits], [("Spirit", ["B", "W"], ["flying"])] * 2)


class AttackTest(Keywords):
    def test_702_86a_annihilator(self):
        self.has("Annihilator 2")
        for _ in range(3):
            self.put("forest", 1)
        self.attack()
        self.go("Forest", "Forest")
        self.assertEqual(len(self.game.state.permanents()), 2)

    def test_702_91a_battle_cry(self):
        tester = self.has("Battle cry")
        bear, other = self.put("bear"), self.put("bear")
        self.attack("Tester", f"#{bear.id}", "Done")
        self.go()
        self.assertEqual([self.size(o) for o in (tester, bear, other)], [(2, 2), (3, 2), (2, 2)])

    def test_702_134a_mentor(self):
        self.has("Mentor", pt=(3, 3))
        bear = self.put("bear")
        self.put("bear")
        self.attack("Tester", f"#{bear.id}", "Done")
        self.go_targeting("Bear")
        self.assertEqual(self.size(bear), (3, 3))

    def test_702_149a_training(self):
        tester = self.has("Training", pt=(1, 1))
        self.put("bear")
        self.attack("Tester", "Bear")
        self.go()
        self.assertEqual(self.size(tester), (2, 2))

    def test_702_149a_no_training_alone(self):
        tester = self.has("Training", pt=(1, 1))
        self.put("bear")
        self.attack("Tester", "Done")
        self.go()
        self.assertEqual(self.size(tester), (1, 1))

    def test_702_105a_dethrone(self):
        tester = self.has("Dethrone")
        self.attack()
        self.go()
        self.assertEqual(self.size(tester), (3, 3))

    def test_702_105a_dethrone_needs_the_player_with_the_most_life(self):
        tester = self.has("Dethrone")
        self.game.state.players[0].life = 41
        self.attack()
        self.go()
        self.assertEqual(self.size(tester), (2, 2))

    def test_702_112a_renown(self):
        tester = self.has("Renown 1", "As long as ~ is renowned, it has flying.".replace("~", "this creature"))
        for _ in range(2):
            self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 2, "combat": True})
            self.go()
            self.assertEqual(self.size(tester), (3, 3))
        self.assertIn("flying", self.seen(tester)["keywords"])

    def test_702_147a_decayed(self):
        tester = self.has("Decayed")
        self.attack()
        self.go()
        self.game.happened("begin-step", step="end-combat", player=0, nth=1)
        self.game._react()
        self.go()
        self.assertFalse(self.alive(tester))

    def test_702_142a_boast(self):
        self.permanent("Boast — {G}: You gain 3 life.", keywords=["Boast"])
        self.pool("GG")
        self.assertEqual(self.offered(), [])
        self.attack()
        self.assertEqual(len(self.offered()), 1)
        run(self.game.priority(), "Tester", "Pass", "Pass")
        self.assertEqual((self.life(), self.offered()), (43, []))


class BlockTest(Keywords):
    def pair(self, line, **details):
        tester, bear = self.has(line, **details), self.put("bear", 1)
        self.attack()
        self.block("Bear")
        self.go()
        return tester, bear

    def test_702_45a_bushido(self):
        self.assertEqual(self.size(self.pair("Bushido 2")[0]), (4, 4))

    def test_702_25a_flanking(self):
        self.assertFalse(self.alive(self.pair("Flanking")[1]) and self.size(self.pair("Flanking")[1]) == (2, 2))
        self.assertEqual(self.size(self.pair("Flanking")[1]), (1, 1))

    def test_702_130a_afflict(self):
        self.pair("Afflict 3")
        self.assertEqual(self.life(1), 37)

    def evades(self, line, color=None, **details):
        """Whether these can block a creature with this: a colorless Bear, and another of the same creature."""
        tester = self.has(line, **details)
        self.cards["tester"]["faces"][0]["colors"] = [color] if color else []
        found = []
        for key in ("bear", "tester"):
            blocker = self.put(key, 1)
            self.attack(f"#{tester.id} attacks")
            try:
                self.block(f"#{blocker.id} blocks")
                found.append(True)
            except AssertionError:
                found.append(False)
            self.game.state.attacks = {}
            tester.tapped = False
            self.game.state.remove(blocker)
        return found

    def test_702_28b_shadow(self):
        self.assertEqual(self.evades("Shadow"), [False, True])

    def test_702_28b_a_creature_with_shadow_cant_block_others(self):
        self.has("Shadow")
        self.game.state.permanents()[0].controller = 1
        self.put("bear")
        self.attack("Bear")
        self.assertRaises(AssertionError, self.block, "Tester")

    def test_702_31b_horsemanship(self):
        self.assertEqual(self.evades("Horsemanship"), [False, True])

    def test_702_36b_fear(self):
        self.assertEqual(self.evades("Fear", color="B"), [False, True])

    def test_702_13b_intimidate(self):
        self.assertEqual(self.evades("Intimidate", color="R"), [False, True])

    def test_702_13b_intimidate_without_a_color(self):
        self.assertEqual(self.evades("Intimidate"), [False, False])

    def test_702_118b_skulk(self):
        self.assertEqual(self.evades("Skulk", pt=(1, 1)), [False, True])

    def test_702_98a_unleash(self):
        self.has("Unleash")
        tester = self.enter("tester")
        self.assertEqual(self.size(tester), (2, 2))


class UnleashTest(Keywords):
    def test_702_98a_with_the_counter_it_cant_block(self):
        self.has("Unleash")
        self.game.state.remove(self.game.state.permanents()[0])
        card = self.put("tester", 1, "hand")
        self.do({"action": "move", "object": card.id, "to": "battlefield"}, choices=["counter"])
        tester = self.only(player=1)
        self.assertEqual(self.size(tester), (3, 3))
        self.put("bear")
        self.attack("Bear")
        self.assertRaises(AssertionError, self.block, "Tester")


class DamageTest(Keywords):
    def test_702_90b_infect(self):
        tester, bear = self.has("Infect"), self.put("bear", 1)
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 2})
        self.assertEqual((self.life(1), self.game.state.players[1].poison), (40, 2))
        self.do({"action": "damage", "source": tester.id, "object": bear.id, "amount": 1})
        self.assertEqual((self.counters(bear, "-1/-1"), bear.damage), (1, 0))

    def test_702_80a_wither(self):
        tester, bear = self.has("Wither"), self.put("bear", 1)
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 2})
        self.do({"action": "damage", "source": tester.id, "object": bear.id, "amount": 1})
        self.assertEqual((self.life(1), self.counters(bear, "-1/-1"), bear.damage), (38, 1, 0))

    def test_702_164c_toxic(self):
        tester = self.has("Toxic 2")
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 1, "combat": True})
        self.assertEqual((self.life(1), self.game.state.players[1].poison), (39, 2))
        self.do({"action": "damage", "source": tester.id, "player": 1, "amount": 1})
        self.assertEqual(self.game.state.players[1].poison, 2)


class UpkeepTest(Keywords):
    def test_702_30a_echo(self):
        tester = self.has("Echo {G}")
        self.pool("G")
        self.upkeep("Don't")
        self.assertFalse(self.alive(tester))

    def test_702_30a_echo_is_paid_once(self):
        tester = self.has("Echo {G}")
        self.pool("G")
        self.upkeep("Pay")
        self.upkeep()
        self.assertTrue(self.alive(tester))

    def test_702_32a_fading(self):
        self.has("Fading 1")
        tester = self.enter("tester")
        self.game.state.remove(self.game.state.permanents()[0])
        self.assertEqual(self.counters(tester, "fade"), 1)
        self.upkeep()
        self.assertEqual((self.counters(tester, "fade"), self.alive(tester)), (0, True))
        self.upkeep()
        self.assertFalse(self.alive(tester))

    def test_702_63a_vanishing(self):
        self.has("Vanishing 2")
        tester = self.enter("tester")
        self.game.state.remove(self.game.state.permanents()[0])
        self.upkeep()
        self.assertEqual((self.counters(tester, "time"), self.alive(tester)), (1, True))
        self.upkeep()
        self.assertFalse(self.alive(tester))

    def test_702_24a_cumulative_upkeep(self):
        tester = self.has("Cumulative upkeep {1}")
        self.pool("GGG")
        self.upkeep("Pay {1}")
        self.pool("GG")
        self.upkeep("Pay {2}")
        self.assertEqual(self.counters(tester, "age"), 2)
        self.pool("GG")
        self.upkeep()
        self.assertFalse(self.alive(tester))


class EntersTest(Keywords):
    def test_702_123a_fabricate(self):
        self.has("Fabricate 1")
        self.enter_choosing("Yes")
        self.assertIn((3, 3), [self.size(o) for o in self.game.state.permanents()])

    def test_702_123a_fabricate_servos(self):
        self.has("Fabricate 2")
        self.enter_choosing("Don't")
        self.assertEqual(sum(self.seen(o)["name"] == "Servo" for o in self.game.state.permanents()), 2)

    def enter_choosing(self, *choices):
        obj = self.put("tester", zone="hand")
        self.do({"action": "move", "object": obj.id, "to": "battlefield"})
        self.go(*choices)

    def test_702_110a_exploit(self):
        self.has("Exploit", "When this creature exploits a creature, you gain 5 life.")
        self.put("bear")
        self.enter_choosing("Yes", "Bear")
        self.assertEqual((self.life(), self.graveyard()), (45, ["bear"]))

    def test_702_110a_exploit_may_be_declined(self):
        self.has("Exploit", "When this creature exploits a creature, you gain 5 life.")
        self.enter_choosing("Don't")
        self.assertEqual(self.life(), 40)

    def test_702_92a_living_weapon(self):
        self.has("Living weapon", "Equipped creature gets +2/+2.", "Equip {2}", types="Artifact", subtypes=["Equipment"])
        self.enter_choosing()
        self.assertIn(("Phyrexian Germ", 2, 2), [(s["name"], s["power"], s["toughness"]) for s in map(self.seen, self.game.state.permanents()) if s["power"] is not None])

    def test_702_163a_for_mirrodin(self):
        self.has("For Mirrodin!", "Equipped creature gets +1/+1.", "Equip {2}", types="Artifact", subtypes=["Equipment"])
        self.enter_choosing()
        self.assertIn(("Rebel", 3, 3), [(s["name"], s["power"], s["toughness"]) for s in map(self.seen, self.game.state.permanents()) if s["power"] is not None])

    def test_702_54a_bloodthirst(self):
        self.has("Bloodthirst 2")
        self.assertEqual(self.size(self.enter("tester")), (2, 2))
        self.do({"action": "damage", "source": self.put("bear").id, "player": 1, "amount": 1})
        self.assertEqual(self.size(self.enter("tester")), (4, 4))


class CastTest(Keywords):
    def test_702_101a_extort(self):
        self.has("Extort")
        self.put("bear", zone="hand")
        self.pool("GGW")
        self.game.priority()
        steps = self.game.priority()
        run(steps, "Cast Bear", "Pass", "Pass", "Pay", "Pass", "Pass")
        self.assertEqual((self.life(), self.life(1)), (41, 39))

    def test_702_107a_outlast(self):
        tester = self.has("Outlast {G}")
        self.pool("G")
        run(self.game.priority(), "Tester", "Pass", "Pass")
        self.assertEqual((self.size(tester), tester.tapped), ((3, 3), True))

    def test_702_131_ascend(self):
        self.has("Ascend", "As long as you have the city's blessing, this creature gets +2/+2.")
        tester = self.only()
        self.lands(8)
        self.enter("forest")
        self.assertEqual(self.size(tester), (4, 4))
        for land in [o for o in self.game.state.permanents() if o.card.key == "forest"]:
            self.game.state.remove(land)
        self.assertEqual(self.size(tester), (4, 4))  # it lasts for the rest of the game

    def test_702_131_no_blessing_at_nine(self):
        self.has("Ascend", "As long as you have the city's blessing, this creature gets +2/+2.")
        self.lands(7)
        self.enter("forest")
        self.assertEqual(self.size(self.only()), (2, 2))


class GivenTest(Keywords):
    def test_shadow_and_infect_can_be_given(self):
        self.permanent("Creatures you control have infect and shadow.", "Enchantment")
        self.assertLessEqual({"infect", "shadow"}, set(self.seen(self.put("bear"))["keywords"]))

    def test_undying_can_be_given_too(self):
        self.permanent("Other creatures you control have undying.", "Enchantment")
        self.kill(self.put("bear"))
        self.assertEqual(self.size(self.only("bear")), (3, 3))

    def test_one_with_a_number_cant_be_given_yet(self):
        self.assertIsNone(parse("Creatures you control have bushido 1.", "Enchantment").clips)


class GraveyardCastTest(Keywords):
    """Casting it again from the graveyard for more than its mana cost."""

    def buried(self, line, *more, **details):
        self.assertEqual(parse("\n".join(["Draw a card.", line]), "Sorcery", keywords=[line.split("—")[0]], **details).problems, [])
        self.new_game(tester=card("Tester", "Sorcery", "{G}", "\n".join(["Draw a card.", line]), keywords=[line.split("—")[0]], **details))
        self.game.state.active = 0
        self.put("tester", zone="graveyard")
        for key in more:
            self.put(key, zone="library")
        self.pool("GG")

    def where(self):
        return next(zone for zone in ("graveyard", "exile", "hand", "stack") if "tester" in names(self.game, zone, 0 if zone != "stack" else None))

    def keep_in_hand(self, *keys):
        for id in list(self.game.state.zone("hand", 0)):
            self.game.state.remove(self.game.state.objects[id])
        for key in keys:
            self.put(key, zone="hand")

    def test_702_133a_jump_start(self):
        self.buried("Jump-start")
        self.keep_in_hand()
        self.assertEqual(self.offered(), [])
        self.keep_in_hand("bear")
        run(self.game.priority(), "Tester", "Bear", *["Pass"] * 4)
        self.assertEqual((self.where(), "bear" in names(self.game, "graveyard", 0)), ("exile", True))

    def test_702_81a_retrace(self):
        self.buried("Retrace")
        self.keep_in_hand("bear")
        self.assertEqual(self.offered(), [])
        self.keep_in_hand("bear", "forest")
        run(self.game.priority(), "Tester", "Forest", *["Pass"] * 4)
        self.assertEqual((self.where(), "forest" in names(self.game, "graveyard", 0)), ("graveyard", True))

    def test_702_138a_escape(self):
        self.buried("Escape—{G}, Exile two other cards from your graveyard.")
        self.put("bear", zone="graveyard")
        self.assertEqual(self.offered(), [])
        self.put("forest", zone="graveyard")
        run(self.game.priority(), "Tester", "Bear", "Forest", *["Pass"] * 4)
        self.assertEqual(sorted(names(self.game, "exile")), ["bear", "forest"])
        self.assertEqual(self.where(), "graveyard")


class MoreKeywordsTest(Keywords):
    def test_702_42a_entwine(self):
        text = "Choose one —\n• You gain 2 life.\n• Draw a card.\nEntwine {G}"
        self.assertEqual(parse(text, "Sorcery", keywords=["Entwine"]).problems, [])
        self.new_game(tester=card("Tester", "Sorcery", "{G}", text, keywords=["Entwine"]))
        self.game.state.active = 0
        self.put("tester", zone="hand")
        self.pool("GG")
        before = len(names(self.game, "hand", 0))
        run(self.game.priority(), "entwine", "You gain 2 life + Draw a card", *["Pass"] * 4)
        self.assertEqual((self.life(), len(names(self.game, "hand", 0))), (42, before))

    def test_702_58a_graft(self):
        tester = self.has("Graft 2", pt=(0, 0))
        self.do({"action": "add-counters", "object": tester.id, "counters": {"+1/+1": 2}})
        self.do({"action": "move", "object": self.put("bear", zone="hand").id, "to": "battlefield"})
        self.go("Yes")
        bear = next(p for p in self.game.state.permanents() if p.key == "bear")
        self.assertEqual((self.size(tester), self.size(bear)), ((1, 1), (3, 3)))

    def test_702_181a_mobilize(self):
        self.has("Mobilize 2")
        self.attack()
        self.go()
        tokens = [p for p in self.game.state.permanents() if p.card.token]
        self.assertEqual([(p.tapped, p.id in self.game.state.attacks) for p in tokens], [(True, True)] * 2)
        self.game.happened("begin-step", step="end", player=0, nth=1)
        self.game._react()
        run(self.game.settle(), "tester")  # one for each token, in either order
        self.go()
        self.assertEqual(len(self.game.state.permanents()), 1)

    def test_702_97a_scavenge(self):
        self.custom("Scavenge {G}", "Creature", pt=(3, 1), keywords=["Scavenge"])
        self.game.state.active, self.game.state.step = 0, "main-1"
        bear = self.put("bear")
        self.put("tester", zone="graveyard")
        self.pool("G")
        run(self.game.priority(), "Tester", "Bear", *["Pass"] * 4)
        self.assertEqual(self.size(bear), (5, 5))

    def test_a_card_in_exile_has_no_power_to_ask_for(self):
        self.assertIsNone(parse("{1}, Exile this card from your graveyard: You gain X life, where X is this card's power.").clips)

    def test_702_46a_soulshift(self):
        spirit = card("Ghost", "Creature", "{1}{G}", pt=(1, 1), subtypes=["Spirit"])
        self.new_game(tester=card("Tester", "Creature", "{G}", "Soulshift 2", pt=(1, 1), keywords=["Soulshift"]), ghost=spirit)
        self.put("ghost", zone="graveyard")
        self.do({"action": "destroy", "object": self.put("tester").id})
        run(self.game.settle(), "Ghost")
        run(self.game.resolve_top(), "Yes")
        self.assertIn("ghost", names(self.game, "hand", 0))

    def test_702_137a_spectacle(self):
        self.new_game(tester=card("Tester", "Creature", "{5}", "Spectacle {G}", pt=(1, 1), keywords=["Spectacle"]))
        self.game.state.active = 0
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(self.offered(), [])
        self.do({"action": "lose-life", "player": 1, "amount": 1})
        self.assertEqual(len(self.offered()), 1)

    def test_702_117a_surge(self):
        self.new_game(tester=card("Tester", "Creature", "{5}", "Surge {G}", pt=(1, 1), keywords=["Surge"]))
        self.game.state.active = 0
        self.put("tester", zone="hand")
        self.put("bear", zone="hand")
        self.pool("GGG")
        self.assertEqual(self.offered(), [])
        run(self.game.priority(), "Cast Bear", *["Pass"] * 4)
        self.pool("G")
        self.assertEqual(len(self.offered()), 1)

    def test_702_125a_undaunted(self):
        self.new_game(4, tester=card("Tester", "Creature", "{4}", "Undaunted", pt=(1, 1), keywords=["Undaunted"]))
        self.game.state.active = 0
        self.put("tester", zone="hand")
        self.pool("G")
        self.assertEqual(len(self.offered()), 1)
