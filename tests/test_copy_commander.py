"""The style that ramps into a commander, copies it for what it does as it enters, and transforms it when it can make no more copies."""
import json
import unittest
from pathlib import Path

from magic3.bot import roles
from magic3.bot.styles import CopyCommander, bot_for
from magic3.engine.combat import Attack
from tests.test_casino_wordings import MORE, Case
from tests.test_engine import card, names
from tests.test_styles import StyleCase

REAL = json.loads((Path(__file__).parent.parent / "decks" / "big-balls-casino.json").read_text(encoding="utf-8"))["cards"]
ETALI = "etali-primal-conqueror-etali-primal-sickness"

FRONT = ("Trample\nWhen Tester enters, each player exiles cards from the top of their library until they exile a nonland card. You may cast any number of "
         "spells from among the nonland cards exiled this way without paying their mana costs.\n{9}{G/P}: Transform Tester. Activate only as a sorcery.")
BACK = "Trample, indestructible\nWhenever Tester deals combat damage to a player, they get that many poison counters."
ROCK = "{T}: Add {G}."
BURNS = "Sacrifice Tester: Add {G}{G}."
TWIN = "Create a token that's a copy of target creature you control, except it has haste."
MIRROR = "{T}: Add {G}.\nAs Tester enters, you may have it become a copy of any creature on the battlefield until end of turn, except it has haste."
SMITH = "{1}{G}, {T}: Create a token that's a copy of another target creature you control. It gains haste. Activate only as a sorcery."
DANCER = "At the beginning of combat on your turn, create a token that's a copy of another target creature you control."
COURSER = "When Tester enters, you may put a commander you own from the command zone onto the battlefield. It gains haste."
FLARE = "You may sacrifice a nontoken red creature rather than pay this spell's mana cost.\nCopy target instant or sorcery spell. You may choose new targets for the copy."
FAVOR = "Copy target instant spell, sorcery spell, activated ability, or triggered ability. You may choose new targets for the copy."
TURN = "Change the target of target spell or ability with a single target."
SONG = "Add {G}{G}{G}{G}{G}."


class CopyCase(StyleCase):
    style = CopyCommander

    def setUp(self):
        super().setUp()
        for obj in self.game.state.objects.values():  # the commander of the made-up deck, which is gone
            obj.card.commander = False

    def boss(self, zone="battlefield", face=0, ready=True):
        data = card("Tester", "Creature", "{5}{G}{G}", FRONT, pt=(7, 7), supertypes=["Legendary"], keywords=["Trample"], layout="transform")
        data["faces"] += card("Tester Turned", "Creature", None, BACK, pt=(11, 11), supertypes=["Legendary"])["faces"]
        data["keywords"] += ["Indestructible"]
        boss = self.game.state.add_card(0, "tester", data, zone)
        boss.card.commander, boss.ready, boss.face = True, ready, face
        return boss

    def real(self, key, zone="hand", player=0):
        obj = self.game.state.add_card(player, key, REAL[key], zone)
        obj.ready = True
        return obj

    def hold(self, lands, *cards):
        """Replaces its hand with this many Forests and these real cards, or card data."""
        for id in list(self.game.state.zone("hand", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        land = card("Forest", "Land", supertypes=["Basic"], subtypes=["Forest"])
        return [self.game.state.add_card(0, f"card-{n}", REAL[c] if isinstance(c, str) else c, "hand") for n, c in enumerate([*[land] * lands, *cards])]

    def keeps(self, taken=0):
        return self.ask("mulligan", *[("", {"keep": keep, "taken": taken}) for keep in (False, True)])["keep"]

    def act(self, obj, cost, **more):
        return {"action": "activate", "object": obj.id, "card": obj.key, "ability": f"{obj.key}-2", "cost": cost, "player": 0, **more}

    def does(self, *actions):
        self.game.find_actions(0)
        self.bot.used = set()
        picked = self.ask("priority", ("Pass", {"action": "pass"}), *[("", a) for a in actions])
        return None if picked["action"] == "pass" else picked

    def casts(self, *cards):
        """Which of these real or made-up cards it casts, at the costs it would really have."""
        self.game.find_actions(0)
        picked = self.does(*[{"action": "cast", "object": c.id, "card": c.key, "face": 0, "from": c.zone, "player": 0,
                              "cost": self.bot._cost_of(c.card.data["faces"][0])} for c in cards])
        return next((c for c in cards if picked and c.id == picked["object"]), None)

    def free(self, *cards, **more):
        """What it casts for nothing, or None."""
        options = [("Cast", {"action": "cast", "object": c.id, "card": c.key, "face": 0, "player": 0, "cost": [], "free": True, **more}) for c in cards]
        picked = self.ask("cast", *options, ("Don't cast", {"action": "decline"}))
        return next((c for c in cards if c.id == picked.get("object")), None)

    def turn_action(self, boss):
        return self.act(boss, ["9", "G/P"])


class MulliganTest(CopyCase):
    def setUp(self):
        super().setUp()
        self.real(ETALI, "command").card.commander = True
        self.blank = card("Blank", "Creature", "{4}", "", pt=(4, 4))

    def test_103_5_three_lands_a_signet_and_a_ruby_medallion_count_as_five(self):
        hand = self.hold(3, "arcane-signet", "ruby-medallion", self.blank, self.blank)
        self.assertEqual(sum(self.bot._toward(c.card.data) for c in hand), 5)
        self.assertTrue(self.keeps())

    def test_what_each_card_adds(self):
        for key, adds in {"sol-ring": 2, "seething-song": 2, "simian-spirit-guide": 1, "ruby-medallion": 1, "emerald-medallion": 0, "goblin-anarchomancer": 1,
                          "cultivate": 1, "rampant-growth": 1, "sakura-tribe-elder": 1, "arboreal-grazer": 0, "cursed-mirror": 0, "twinflame": 0,
                          "orthion-hero-of-lavabrink": 0, "birds-of-paradise": 1, "fanatic-of-rhonas": 1, "delighted-halfling": 1, "wild-growth": 1,
                          "utopia-sprawl": 1, "tinder-wall": 1, "evolution-charm": 0, "beast-within": 0, "atalan-jackal": 0, "carpet-of-flowers": 0}.items():
            self.assertEqual(self.bot._toward(REAL[key]), adds, key)

    def test_103_5_two_or_three_lands_with_ramp_for_four_to_six(self):
        for lands, ramp, expected in ((3, ["sol-ring", "ruby-medallion"], True), (3, ["sol-ring", "ruby-medallion", "arcane-signet"], False), (3, ["arcane-signet"], True),
                                      (2, ["arcane-signet"], False), (2, ["sol-ring"], True), (4, ["arcane-signet"], False), (1, ["sol-ring", "seething-song"], False),
                                      (3, [], False), (3, ["emerald-medallion", "cursed-mirror"], False), (4, [], False)):
            self.hold(lands, *ramp, *[self.blank] * (7 - lands - len(ramp)))
            self.assertEqual(self.keeps(), expected, (lands, ramp))

    def test_103_5_any_hand_after_three_mulligans(self):
        self.hold(0, *[self.blank] * 5)
        self.assertEqual([self.keeps(n) for n in range(4)], [False, False, False, True])

    def bottoms(self, hand, count):
        gone = []
        for _ in range(count):
            picked = self.ask("bottom", *[("", {"object": o.id}) for o in hand])["object"]
            gone.append(next(o for o in hand if o.id == picked))
            hand.remove(gone[-1])
            self.game.state.move(gone[-1], "library")
        return [o.printed["name"] for o in gone]

    def test_103_5_lands_and_ramp_stay(self):
        self.assertEqual(self.bottoms(self.hold(3, "arcane-signet", "ruby-medallion", self.blank, "twinflame"), 2), ["Blank", "Twinflame"])
        self.assertEqual(self.bottoms(self.hold(5, "arcane-signet", self.blank), 2), ["Forest", "Forest"])
        self.assertEqual(self.bottoms(self.hold(3, "sol-ring", "arcane-signet", "ruby-medallion", "twinflame"), 1), ["Arcane Signet"])
        self.assertTrue(self.keeps())


class EarlyTest(CopyCase):
    def test_ramp_comes_first(self):
        self.lands(4)
        self.boss("command")
        rock, medal = self.put(0, "Artifact", text=ROCK, zone="hand"), self.put(0, "Artifact", text="Spells you cast cost {1} less to cast.", zone="hand")
        engine = self.put(0, "Enchantment", text="At the beginning of your upkeep, draw a card.", cost="{4}", zone="hand")
        self.assertIs(self.casts(engine, rock), rock)
        self.assertIs(self.casts(engine, medal), medal)
        self.assertIs(self.casts(engine), engine)

    def test_903_8_its_commander_comes_before_anything_else_however_dear(self):
        self.lands(13)
        boss, big = self.boss("command"), self.put(0, pt=(9, 9), cost="{9}", zone="hand")
        self.game.state.players[0].commander_casts[boss.card.id] = 3
        self.assertIs(self.casts(big, boss), boss)

    def test_a_ritual_only_when_it_pays_for_its_commander(self):
        self.lands(4)
        song = self.put(0, "Instant", text=SONG, cost="{2}", zone="hand")
        self.assertIsNone(self.casts(song))  # nothing to pay for
        boss = self.boss("command")
        self.assertIs(self.casts(song), song)
        self.game.state.players[0].commander_casts[boss.card.id] = 1
        self.assertIsNone(self.casts(song))
        self.game.state.step = "end"
        self.game.state.active = 2
        self.assertIsNone(self.casts(song))

    def test_a_ritual_is_kept_when_lands_are_enough(self):
        self.lands(7)
        song, boss = self.put(0, "Instant", text=SONG, cost="{2}", zone="hand"), self.boss("command")
        self.assertIs(self.casts(song, boss), boss)

    def test_a_rock_and_then_a_ritual(self):
        self.lands(3)
        self.boss("command")
        song = self.put(0, "Instant", text=SONG, cost="{2}", zone="hand")
        self.assertIsNone(self.casts(song))  # that makes 6
        ring = self.put(0, "Artifact", text="{T}: Add {C}{C}.", cost="{1}", zone="hand")
        self.assertIsNotNone(self.casts(song, ring))  # in either order

    def test_two_rituals(self):
        self.lands(4)
        self.boss("command")
        dear, cheap = (self.put(0, "Instant", text=text, cost=cost, zone="hand") for text, cost in ((SONG, "{4}"), ("Add {G}{G}{G}{G}.", "{2}")))
        self.assertIsNotNone(self.casts(dear, cheap))
        self.game.state.move(cheap, "exile")
        self.assertIsNone(self.casts(dear))

    def test_ramp_goes_on_after_its_commander_has_landed(self):
        self.lands(8)
        self.boss()
        rock, big = self.put(0, "Artifact", text=ROCK, zone="hand"), self.put(0, pt=(5, 5), cost="{5}", zone="hand")
        self.assertIs(self.casts(big, rock), rock)
        self.lands(2)
        self.assertIs(self.casts(big, rock), big)

    def test_it_does_not_draw_its_whole_library(self):
        self.lands(8)
        big, library = self.put(0, pt=(9, 9), cost="{9}"), self.game.state.zone("library", 0)
        draws = self.put(0, "Sorcery", text="Draw cards equal to the greatest power among creatures you control.", zone="hand")
        self.assertIs(self.casts(draws), draws)
        for id in library[16:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertIsNone(self.casts(draws))
        self.assertIsNone(self.free(draws))
        self.game.state.move(big, "exile")
        self.assertFalse(self.bot._decks_itself("draw two cards."))

    def test_it_looks_for_the_colors_of_its_commander(self):
        self.real(ETALI, "command").card.commander = True
        lands = [self.real(key) for key in ("forest", "mountain")]
        play = [("", {"action": "play-land", "object": o.id, "face": 0, "player": 0}) for o in lands]
        for key in ("forest", "karplusan-forest"):
            self.real(key, "battlefield")
        self.assertEqual(self.ask("priority", *play)["object"], lands[1].id)
        self.assertEqual(self.ask("search", *[("", {"object": o.id}) for o in lands])["object"], lands[1].id)

    def test_another_way_to_get_its_commander_into_play(self):
        self.lands(6)
        boss, courser = self.boss("command"), self.put(0, pt=(6, 5), cost="{6}", text=COURSER, zone="hand")
        self.assertIs(self.casts(courser), courser)
        self.lands(1)
        self.assertIs(self.casts(courser, boss), boss)
        self.assertIsNone(self.casts(courser))  # its commander can be cast, so this waits
        self.game.state.move(boss, "battlefield")
        self.assertIsNone(self.casts(courser))

    def test_it_sacrifices_no_mana_before_its_commander_is_there(self):
        boss = self.boss("command")
        self.lands(3)
        self.put(0, text=ROCK, pt=(0, 1), cost="{G}")
        legacy = self.put(0, "Sorcery", cost="{1}{G}", zone="hand",
                          text="As an additional cost to cast this spell, sacrifice a creature.\nDraw cards equal to the sacrificed creature's power.\nDraw two cards.")
        self.assertIsNone(self.casts(legacy))
        other = self.put(0, pt=(3, 3), cost="{3}")
        self.assertIs(self.casts(legacy), legacy)
        self.game.state.move(other, "exile")
        self.game.state.move(boss, "battlefield")
        self.assertIs(self.casts(legacy), legacy)

    def test_it_keeps_lands_until_it_has_enough_for_its_commander(self):
        self.boss("command")
        self.lands(3)
        land, other = self.hold(1, "beast-whisperer")
        cost = [("", {"object": o.id}) for o in (land, other)]
        self.assertEqual(self.ask("cost", *cost)["object"], other.id)
        self.lands(5)
        self.assertEqual(self.ask("cost", *cost)["object"], land.id)

    def test_it_discards_what_it_needs_least(self):
        self.boss("command")
        hand = self.hold(0, "twinflame", "arcane-signet", "beast-whisperer")
        self.assertEqual(self.ask("discard", *[("", {"object": o.id}) for o in hand])["object"], hand[2].id)
        self.assertEqual(self.ask("cost", *[("", {"object": o.id}) for o in hand])["object"], hand[2].id)


class FreeTest(CopyCase):
    def setUp(self):
        super().setUp()
        self.mine = self.boss()

    def spell_of(self, text, types="Sorcery", player=1, cost="{3}", **more):
        return self.put(player, types, text=text, cost=cost, zone="exile", **more)

    def test_what_is_worth_casting_is_cast(self):
        for text, types, more in (("Draw two cards.", "Sorcery", {}), ("", "Creature", {"pt": (4, 4)}), ("{T}: Add {G}.", "Artifact", {}),
                                  ("Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.", "Sorcery", {})):
            obj = self.spell_of(text, types, **more)
            self.assertIs(self.free(obj), obj, text)

    def test_a_wipe_that_only_hurts_itself_is_not(self):
        for text, types in (("Destroy all creatures.", "Sorcery"), ("When Tester enters, destroy all other creatures.", "Creature")):
            wipe = self.spell_of(text, types, **({"pt": (3, 3)} if types == "Creature" else {}))
            self.assertIsNone(self.free(wipe), text)
        for _ in range(3):
            self.put(1, pt=(6, 6), cost="{6}")
        self.assertIs(self.free(wipe), wipe)

    def test_removal_needs_something_of_theirs(self):
        for text in ("Destroy target creature.", "Destroy target creature. Draw a card."):
            self.assertIsNone(self.free(self.spell_of(text)), text)
        aura = self.spell_of("Enchant creature\nEnchanted creature can't attack or block.", "Enchantment", subtypes=["Aura"])
        self.assertIsNone(self.free(aura))
        self.put(1, pt=(6, 6), cost="{6}")
        for text in ("Destroy target creature.", "Destroy target creature. Draw a card."):
            kill = self.spell_of(text)
            self.assertIs(self.free(kill), kill, text)
        self.assertIs(self.free(aura), aura)

    def test_it_counts_what_it_would_lose_to_removal_with_several_targets(self):
        self.put(0, "Enchantment", cost="{6}"), self.put(1, "Artifact", cost="{1}")
        both = self.spell_of("Destroy target artifact and target enchantment.")
        self.assertIsNone(self.free(both))
        self.put(1, "Enchantment", cost="{3}")
        self.assertIs(self.free(both), both)

    def test_a_wipe_must_gain_more_than_casting_its_commander_again_costs(self):
        self.put(1, pt=(9, 9), cost="{9}"), self.put(1, pt=(4, 4), cost="{4}")
        wipe = self.spell_of("Destroy all creatures.")
        self.assertIsNone(self.free(wipe))
        self.put(1, pt=(9, 9), cost="{9}")
        self.assertIs(self.free(wipe), wipe)

    def test_a_mode_that_would_hit_only_its_own_things(self):
        self.put(0, "Artifact", cost="{1}")
        harm, good = "Destroy target artifact", "Draw a card"
        plays = [{"modes": [1], "text": harm, "cost": []}, {"modes": [2], "text": good, "cost": []}]
        spell = self.spell_of(f"Choose one —\n• {harm}.\n• {good}.")
        self.assertIsNone(self.free(spell, plays=plays[:1]))
        self.assertIs(self.free(spell, plays=plays), spell)
        self.assertEqual(self.ask("modes", *[("", p) for p in plays])["modes"], [2])

    def test_nothing_that_hurts_whoever_casts_spells(self):
        for text in ("Whenever a player casts a spell, if no mana was spent to cast that spell, Tester deals 5 damage to that player.",
                     "Whenever a player casts a spell with mana value 3 or less, Tester deals 2 damage to that player.",
                     "Whenever a player casts a spell, they lose 1 life for each spell they've cast this turn."):
            self.assertIsNone(self.free(self.spell_of(text, "Enchantment")), text)

    def test_it_stops_before_casting_kills_it(self):
        self.put(1, "Enchantment", text="Whenever a player casts a spell, if no mana was spent to cast that spell, Tester deals 5 damage to that player.")
        draw = self.spell_of("Draw two cards.")
        self.assertIs(self.free(draw), draw)
        self.game.state.players[0].life = 10
        self.assertIsNone(self.free(draw))
        self.game.state.players[0].life = 16
        self.assertIs(self.free(draw), draw)
        self.stack_own(2)
        self.assertIsNone(self.free(draw))

    def test_what_sends_a_permanent_away_is_for_an_opponent(self):
        warp = "The owner of target permanent shuffles it into their library, then reveals the top card of their library."
        for text in (warp, "Target creature phases out."):
            spell = self.spell_of(text, "Instant")
            self.assertIsNone(self.free(spell), text)
            theirs = self.put(1, pt=(5, 5), cost="{5}")
            self.assertIs(self.free(spell), spell, text)
            own = [obj for obj, _ in self.bot._creatures(0)]
            self.game.state.move(spell, "stack")
            options = [("", {"object": o.id}) for o in (*own, theirs)]
            self.assertEqual(self.ask("target", *options, prompt=f"Target 1 for {spell.printed['name']}")["object"], theirs.id, text)
            self.game.state.move(theirs, "exile")

    def test_it_returns_no_spell_of_its_own(self):
        back = self.spell_of("Return target spell to its owner's hand.\nDraw a card.", "Instant")
        self.stack_own(1)
        self.assertIsNone(self.free(back))
        self.spell("Draw a card.", player=1)
        self.assertIs(self.free(back), back)

    def test_no_creatures_that_would_draw_its_last_cards(self):
        self.put(0, "Enchantment", text="Whenever you cast a creature spell, draw a card.")
        bear = self.spell_of("", "Creature", pt=(4, 4))
        for id in self.game.state.zone("library", 0)[9:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertIs(self.free(bear), bear)
        self.put(0, "Enchantment", text="Whenever a nontoken creature you control enters, if it doesn't have the same name as another creature you control, draw a card.")
        self.assertIsNone(self.free(bear))

    def test_104_3c_what_waits_on_the_stack_will_take_cards_too(self):
        boss, draw = self.boss(), self.spell_of("Draw two cards.")
        for id in self.game.state.zone("library", 0)[14:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertIs(self.free(draw), draw)
        for _ in range(3):
            self.game.state.add_ability(0, {"ability": "tester-1", "source": boss.id, "event": 1})
        self.assertIsNone(self.free(draw))

    def test_104_3c_damage_that_draws_as_many_cards(self):
        self.put(0, pt=(12, 12), cost="{9}")
        insight = self.spell_of("Choose target creature you control. Whenever that creature deals combat damage to a player or planeswalker this turn, draw that many cards.")
        self.assertIs(self.free(insight), insight)
        for id in self.game.state.zone("library", 0)[16:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertIsNone(self.free(insight))

    def stack_own(self, count):
        for _ in range(count):
            self.spell("Draw a card.", player=0)

    def test_601_2b_nothing_that_its_commander_would_be_sacrificed_for(self):
        legacy = self.spell_of("As an additional cost to cast this spell, sacrifice a creature.\nDraw cards equal to the sacrificed creature's power.")
        self.assertIsNone(self.free(legacy, **{"pay-with": ["x"]}))
        small = self.put(0, pt=(1, 1), cost="{1}")
        self.assertIs(self.free(legacy, **{"pay-with": ["x"]}), legacy)
        self.assertEqual(self.ask("cost", *[("", {"object": o.id}) for o in (self.mine, small)])["object"], small.id)

    def test_a_copy_spell_only_with_its_commander_there(self):
        twin, mirror = self.spell_of(TWIN), self.spell_of(MIRROR, "Artifact")
        self.assertIs(self.free(twin), twin)
        self.game.state.move(self.mine, "command")
        self.put(0, pt=(6, 6), cost="{6}")
        self.assertIsNone(self.free(twin))
        self.assertIs(self.free(mirror), mirror)  # it would be lost otherwise

    def test_copies_are_cast_last_so_that_they_resolve_first(self):
        twin, draw = self.spell_of(TWIN), self.spell_of("Draw two cards.")
        self.assertIs(self.free(twin, draw), draw)


class CopyTest(CopyCase):
    def setUp(self):
        super().setUp()
        self.lands(8)

    def copiers(self, zone="hand"):
        return [self.put(0, "Sorcery", text=TWIN, zone=zone), self.put(0, "Artifact", text=MIRROR, cost="{3}", zone=zone),
                *(self.put(0, pt=(3, 3), text=text, cost="{4}", zone=zone) for text in (SMITH, DANCER))]

    def test_copies_wait_for_its_commander(self):
        boss, found = self.boss("command"), self.copiers()
        self.game.state.players[0].commander_casts[boss.card.id] = 5
        self.put(0, pt=(6, 6), cost="{6}")
        for obj in found:
            self.assertIsNone(self.casts(obj), obj.printed["oracleText"])
        self.game.state.move(boss, "battlefield")
        for obj in found:
            self.assertIs(self.casts(obj), obj, obj.printed["oracleText"])

    def test_once_it_has_transformed_they_are_for_other_uses(self):
        self.boss(face=1)
        twin, *others = self.copiers()
        self.assertIsNone(self.casts(twin))
        for obj in others:
            self.assertIs(self.casts(obj), obj, obj.printed["oracleText"])

    def test_real_copy_cards_are_held_and_then_cast(self):
        for _ in range(6):
            self.real("mountain", "battlefield")
        boss = self.real(ETALI, "command")
        boss.card.commander = True
        self.game.state.players[0].commander_casts[boss.card.id] = 9
        found = [self.real(key) for key in ("twinflame", "electroduplicate", "cursed-mirror", "orthion-hero-of-lavabrink", "jaxis-the-troublemaker", "rionya-fire-dancer")]
        for obj in found:
            self.assertIsNone(self.casts(obj), obj.key)
        self.game.state.move(boss, "battlefield")
        for obj in found:
            self.assertIs(self.casts(obj), obj, obj.key)

    def test_flashback_copies_too(self):
        twin = self.put(0, "Sorcery", text=TWIN + "\nFlashback {2}{G}{G}", zone="graveyard")
        again = {"action": "cast", "object": twin.id, "card": twin.key, "face": 0, "from": "graveyard", "paid": "flashback", "player": 0, "cost": ["2", "G", "G"]}
        self.assertIsNone(self.does(again))
        self.boss()
        self.assertEqual(self.does(again), again)

    def test_an_ability_copies_only_its_commander(self):
        smith, other = self.put(0, pt=(3, 3), text=SMITH), self.put(0, pt=(9, 9), cost="{9}")
        act = self.act(smith, ["1", "G"], tap=True)
        self.assertIsNone(self.does(act))
        boss = self.boss()
        self.assertEqual(self.does(act), act)
        self.assertEqual(self.target(act, other, boss), boss.id)
        boss.face = 1
        self.assertIsNone(self.does(act))

    def target(self, source, *targets, done=False, prompt="Target 1 for tester-9-2"):
        options = [("", {"object": o.id}) for o in targets] + [("No more", {"done": True})] * done
        return self.ask("target", *options, prompt=prompt).get("object")

    def test_strive_is_not_paid_for_more_targets(self):
        boss, other = self.boss(), self.put(0, pt=(9, 9), cost="{9}")
        twin = self.real("twinflame", "stack")
        self.assertEqual(self.target(twin, other, boss, done=True, prompt="Target 1 for Twinflame"), boss.id)
        self.assertIsNone(self.target(twin, other, done=True, prompt="Target 2 for Twinflame"))

    def enters_as(self, *creatures):
        return self.ask("copy", *[("", {"copy": c.id}) for c in creatures], ("Copy nothing", {"copy": "none"}))["copy"]

    def test_a_permanent_enters_as_its_commander_or_as_itself(self):
        other, boss = self.put(1, pt=(9, 9), cost="{9}"), self.boss()
        self.assertEqual(self.enters_as(other, boss), boss.id)
        boss.face = 1
        self.assertEqual(self.enters_as(other, boss), "none")

    def test_704_5j_it_keeps_the_real_one(self):
        boss = self.boss()
        token = self.game.state.add_token(0, boss.card.data)
        for pair in ((boss, token), (token, boss)):
            self.assertEqual(self.ask("keep-legend", *[("", {"object": o.id}) for o in pair])["object"], boss.id)

    def stack(self, text, *targets, types="Sorcery", player=0):
        return self.spell(text, *[{"object": t.id} for t in targets], player=player, types=types)

    def test_707_10_it_copies_the_spell_that_copies_its_commander(self):
        boss, other, flare = self.boss(), self.put(0, pt=(3, 3)), self.put(0, "Instant", text=FLARE, zone="hand")
        self.assertIsNone(self.casts(flare))
        wrong = self.stack(TWIN, other)
        self.assertIsNone(self.casts(flare))
        self.game.state.remove(wrong)
        theirs = self.stack("Draw seven cards.", player=1)
        self.assertIsNone(self.casts(flare))
        twin = self.stack(TWIN, boss)
        self.assertIs(self.casts(flare), flare)
        cast = self.stack(FLARE)
        self.assertEqual(self.target(cast, theirs, twin, prompt=f"Target 1 for {cast.printed['name']}"), twin.id)
        self.game.state.remove(cast)
        self.assertEqual(self.target(twin, other, boss, prompt=f"New target for {twin.printed['name']} #{twin.id}"), boss.id)

    def test_707_10_it_copies_what_its_commander_does_as_it_enters(self):
        boss, flare, favor = self.boss(), self.put(0, "Instant", text=FLARE, zone="hand"), self.put(0, "Instant", text=FAVOR, zone="hand")
        self.game.state.add_ability(0, {"ability": "tester-1", "source": boss.id, "event": 1})
        self.assertIsNone(self.casts(flare))  # for spells alone
        self.assertIs(self.casts(flare, favor), favor)

    def test_it_chooses_the_mode_that_copies(self):
        boss = self.boss()
        ability = self.game.state.add_ability(0, {"ability": "tester-1", "source": boss.id, "event": 1})
        modes = [("", {"modes": n, "text": text, "cost": []}) for n, text in (([1], TURN), ([1, 2], f"{FAVOR} + {TURN}"), ([2], FAVOR))]
        self.assertEqual(self.ask("modes", *modes)["modes"], [2])
        other = self.stack("Draw a card.")
        self.assertEqual(self.target(None, other, ability), ability.id)

    def test_changing_a_target_still_works_as_for_every_bot(self):
        boss = self.boss()
        favor = self.put(0, "Instant", text=f"Spree\n+ {{1}} — {FAVOR}\n+ {{1}} — {TURN}", zone="hand")
        self.stack("Exile target creature.", boss, player=1)
        self.assertIs(self.casts(favor), favor)
        modes = [("", {"modes": n, "text": text, "cost": []}) for n, text in (([1], FAVOR), ([2], TURN))]
        self.assertEqual(self.ask("modes", *modes)["modes"], [2])

    def test_its_commander_is_never_sacrificed_for_a_copy(self):
        boss, flare = self.boss(), self.put(0, "Instant", text=FLARE, zone="hand")
        boss.card.data["faces"][0]["colors"] = ["R"]
        self.stack(TWIN, boss)
        way = {"action": "cast", "object": flare.id, "card": flare.key, "face": 0, "from": "hand", "player": 0, "cost": [], "pay-with": ["x"]}
        self.assertIsNone(self.does(way))
        other = self.put(0, pt=(1, 1), cost="{1}")
        other.card.data["faces"][0]["colors"] = ["R"]
        self.assertEqual(self.does(way), way)
        self.assertEqual(self.ask("cost", *[("", {"object": o.id}) for o in (boss, other)])["object"], other.id)


    def test_no_copies_with_hardly_any_library(self):
        self.boss()
        twin = self.put(0, "Sorcery", text=TWIN, zone="hand")
        self.assertIs(self.casts(twin), twin)
        other = self.put(0, pt=(1, 1), cost="{1}")
        for id in self.game.state.zone("library", 0)[9:]:
            self.game.state.move(self.game.state.objects[id], "exile")
        self.assertIsNone(self.casts(twin))
        self.game.state.move(twin, "stack")
        self.assertEqual(self.target(None, *[obj for obj, _ in self.bot._creatures(0)], prompt=f"Target 1 for {twin.printed['name']}"), other.id)  # if it must
        self.assertFalse(self.bot._can_copy_again())


class TransformTest(CopyCase):
    def setUp(self):
        super().setUp()
        self.lands(10)
        self.mine = self.boss()

    def turns(self, boss=None):
        act = self.turn_action(boss or self.mine)
        return self.does(act) == act

    def test_before_combat_when_it_can_make_no_copy(self):
        self.assertTrue(self.turns())
        self.game.state.step = "main-2"
        self.assertFalse(self.turns())

    def test_not_while_it_holds_a_copy_that_it_can_pay_for(self):
        for text, types, zone, cost in ((TWIN, "Sorcery", "hand", "{2}"), (MIRROR, "Artifact", "hand", "{3}"), (TWIN + "\nFlashback {4}", "Sorcery", "graveyard", "{2}")):
            obj = self.put(0, types, text=text, cost=cost, zone=zone)
            self.assertFalse(self.turns(), text)
            self.game.state.move(obj, "exile")
            self.assertTrue(self.turns())
        for text, zone in ((TWIN, "graveyard"), (TWIN + "\nFlashback {R}", "graveyard")):
            self.put(0, "Sorcery", text=text, zone=zone)
            self.assertTrue(self.turns(), text)
        self.put(0, "Sorcery", text=TWIN, cost="{9}{G}{G}", zone="hand")
        self.assertTrue(self.turns())

    def test_a_copier_that_is_tapped_or_has_just_arrived_still_counts(self):
        smith = self.put(0, pt=(3, 3), text=SMITH)
        smith.tapped, smith.ready = True, False
        self.assertFalse(self.turns())
        self.game.state.move(smith, "graveyard")
        self.assertTrue(self.turns())
        self.put(0, pt=(3, 3), text=DANCER)
        self.assertFalse(self.turns())

    def test_a_copier_that_needs_a_card_to_discard(self):
        for id in list(self.game.state.zone("hand", 0)):
            self.game.state.move(self.game.state.objects[id], "exile")
        self.put(0, pt=(3, 3), text="{G}, {T}, Discard a card: Create a token that's a copy of another target creature you control. Activate only as a sorcery.")
        self.assertTrue(self.turns())
        self.put(0, pt=(9, 9), cost="{9}", zone="hand")
        self.assertFalse(self.turns())

    def test_a_mirror_in_play_has_been_used(self):
        self.put(0, "Artifact", text=MIRROR)
        self.assertTrue(self.turns())

    def test_107_4f_two_life_only_while_more_than_five_are_left(self):
        for id in self.game.state.zone("battlefield")[:]:
            if self.game.state.objects[id].key == "forest":
                self.game.state.move(self.game.state.objects[id], "exile")
        self.game.state.players[0].pool += "C" * 9
        for life, expected in ((8, True), (7, False)):
            self.game.state.players[0].life = life
            self.assertEqual(self.turns(), expected, life)
        self.lands(1)
        self.assertTrue(self.turns())
        ways = [("", {"life": 2, "mana": ["9"]}), ("", {"life": 0, "mana": ["9", "G"]})]
        self.assertEqual(self.ask("payment", *ways)["life"], 0)

    def test_707_8a_never_a_copy(self):
        token = self.game.state.add_token(0, self.mine.card.data)
        mirror = self.put(0, "Artifact", text=MIRROR)
        mirror.copies = [{"data": {**self.mine.card.data, "layout": "token", "faces": self.mine.card.data["faces"][:1]}}]
        self.assertFalse(self.turns(token) or self.turns(mirror))
        self.assertTrue(self.turns())


class AttackTest(CopyCase):
    def test_poison_goes_where_it_kills(self):
        boss = self.boss(face=1)
        self.put(1, pt=(1, 1)), self.put(2, pt=(5, 5))
        self.assertEqual(self.attacks(boss), [1])  # 10 gets through
        self.game.state.players[2].poison = 4
        self.put(1, pt=(1, 1))
        self.assertEqual(self.attacks(boss), [2])

    def test_otherwise_where_the_blockers_stop_the_least(self):
        boss = self.boss(face=1)
        self.put(1, pt=(9, 9), cost="{9}"), self.put(2, pt=(0, 8), cost="{1}")
        self.assertEqual(self.attacks(boss), [2])

    def test_it_attacks_past_what_would_beat_it(self):
        boss = self.boss(face=1)
        for p in (1, 2):
            self.put(p, pt=(20, 5), cost="{9}")
        self.assertNotEqual(self.attacks(boss), [None])

    def test_it_stays_home_only_if_it_would_lose_the_game_by_going(self):
        boss = self.boss(face=1)
        self.game.state.players[0].life = 10
        for p in (1, 2):
            self.put(p, pt=(10, 3))
        self.assertEqual(self.attacks(boss), [None])
        self.game.state.players[1].poison = 5
        self.assertEqual(self.attacks(boss), [1])

    def leave(self, count):
        for id in self.game.state.zone("library", 0)[count:]:
            self.game.state.move(self.game.state.objects[id], "exile")

    def test_104_3c_it_attacks_with_no_more_than_it_can_draw_for(self):
        self.put(0, "Enchantment", text="Whenever a creature you control deals combat damage to a player, draw a card.")
        boss, others = self.boss(face=1), [self.put(0, pt=(3, 3)) for _ in range(4)]
        self.put(1, pt=(0, 30)), self.put(2, pt=(0, 30))
        self.bot.crowds = True
        before = sum(p is not None for p in self.attacks(*others))
        self.leave(4)
        self.assertGreater(before, 2)
        self.assertLessEqual(sum(p is not None for p in self.attacks(boss, *others)), 2)
        self.leave(0)
        self.assertEqual(self.attacks(boss, *others), [None] * 5)

    def test_104_3c_unless_that_wins(self):
        self.put(0, "Enchantment", text="Whenever a creature you control deals combat damage to a player, draw a card.")
        boss = self.boss(face=1)
        self.leave(0)
        self.assertEqual(self.attacks(boss), [None])
        self.game.state.players[2].lost = True
        self.assertEqual(self.attacks(boss), [1])

    def test_104_3c_no_attack_that_draws_from_an_empty_library_first(self):
        """It would lose before its creatures deal damage."""
        boss = self.boss(face=1)
        self.game.state.players[2].lost = True
        self.put(0, "Enchantment", text="Whenever you attack a player with one or more creatures with power 4 or greater, draw a card.")
        self.assertEqual(self.attacks(boss), [1])
        self.leave(0)
        self.assertEqual(self.attacks(boss), [None])

    def test_no_risk_while_it_can_still_be_copied(self):
        boss = self.boss()
        for p in (1, 2):
            self.put(p, pt=(4, 4)), self.put(p, pt=(4, 4))
        self.bot.crowds = True
        self.assertNotEqual(self.attacks(boss), [None])
        self.lands(3)
        self.put(0, "Sorcery", text=TWIN, zone="hand")
        self.assertEqual(self.attacks(boss), [None])
        for obj, _ in self.bot._creatures(2):
            obj.tapped = True
        self.assertEqual(self.attacks(boss), [2])


class PlayedTest(Case):
    """The bot makes every choice of its own in the real engine, with cards of the real deck."""
    KEYS = [ETALI, "twinflame", "electroduplicate", "cursed-mirror", "orthion-hero-of-lavabrink", "jaxis-the-troublemaker", "rionya-fire-dancer", "seething-song",
            "generator-servant", "arcane-signet", "flare-of-duplication", "mountain", "sol-ring", "ruby-medallion", "dualcaster-mage", "goblin-anarchomancer",
            "simian-spirit-guide", "tinder-wall", "hellkite-courser", "return-the-favor", "swiftfoot-boots", "forest", "domri-anarch-of-bolas"]

    def setUp(self):
        self.new_game(3, **MORE, **{key: REAL[key] for key in self.KEYS})
        state = self.game.state
        state.active, state.step, state.turn = 0, "main-1", 9
        self.bot = CopyCommander(self.game, 0)
        for player in range(3):
            for id in list(state.library(player)):
                state.remove(state.objects[id])
            self.library(*["small"] * 30, player=player)
        for id in list(state.zone("command", 0)):
            state.remove(state.objects[id])

    def etali(self, zone="command", face=0):
        obj = self.put(ETALI, zone=zone)
        obj.card.commander, obj.face, obj.ready = True, face, True
        return obj

    ask = StyleCase.ask

    def board(self, *keys, zone="battlefield"):
        found = [self.put(key, zone=zone) for key in keys]
        for obj in found:
            obj.ready = True
        return found

    def main_phase(self):
        """Everybody has priority until all pass with an empty stack. Others only pass. Returns what it cast or activated, by name."""
        done, steps = [], self.game.priority()
        try:
            decision = next(steps)
            while True:
                picked = self.bot.choose(decision) if decision.player == 0 else 0
                option = decision.options[picked]
                if decision.kind in ("priority", "cast") and option.data["action"] in ("cast", "activate"):
                    done.append((option.data["action"], self.game.name(option.data["object"])))
                decision = steps.send(option.id)
        except StopIteration:
            return done

    def small(self):
        return self.field().count("small")

    def commander(self):
        return next(o for o in self.game.state.permanents() if o.card.commander)

    def test_a_ritual_casts_its_commander(self):
        self.etali()
        self.board(*["mountain"] * 4)
        self.board("seething-song", "ruby-medallion", zone="hand")
        self.assertEqual(self.main_phase()[:1], [("cast", "Ruby Medallion")])  # 4 + 2 isn't 7 yet
        self.assertNotIn("etali-primal-conqueror", self.field())
        for obj in self.game.state.permanents():
            obj.tapped = False
        self.assertEqual(self.main_phase(), [("cast", "Seething Song"), ("cast", "Etali, Primal Conqueror"), *[("cast", "Small")] * 3])
        self.assertEqual(self.small(), 3)

    def test_a_planeswalker_makes_mana_for_its_commander_first(self):
        self.etali()
        self.board("domri-anarch-of-bolas", *["mountain"] * 6)
        self.game.state.permanents()
        next(o for o in self.game.state.permanents() if o.key.startswith("domri")).counters["loyalty"] = 4
        self.board("arcane-signet", zone="hand")
        self.assertEqual(self.main_phase()[:2], [("activate", "Domri, Anarch of Bolas"), ("cast", "Etali, Primal Conqueror")])

    def test_each_copy_card_makes_it_trigger_again(self):
        for key, mana, many in (("twinflame", 2, 1), ("electroduplicate", 3, 1), ("cursed-mirror", 3, 1)):
            self.setUp()
            etali = self.etali("battlefield")
            self.board(*["mountain"] * mana)
            self.board(key, zone="hand")
            self.main_phase()
            self.assertEqual((self.small(), self.commander()), (3 * many, etali), key)

    def test_electroduplicate_again_from_the_graveyard(self):
        self.etali("battlefield")
        self.board(*["mountain"] * 7)
        self.board("electroduplicate", zone="hand")
        self.main_phase()
        self.assertEqual(self.small(), 6)

    def test_a_card_exiled_from_hand_for_mana_pays_only_for_its_commander(self):
        for more, expected in (("swiftfoot-boots", []), ("mountain", ["Etali, Primal Conqueror"])):
            self.setUp()
            self.etali()
            self.board(*["mountain"] * (1 if more == "swiftfoot-boots" else 5))
            self.board("simian-spirit-guide", more, zone="hand")
            self.assertEqual([name for _, name in self.main_phase() if name != "Small"], expected)
            self.assertEqual("simian-spirit-guide" in names(self.game, "exile"), bool(expected))

    def test_a_card_exiled_from_hand_for_mana_isnt_a_creature_to_cast(self):
        self.etali()
        self.board(*["mountain"] * 3)
        self.board("simian-spirit-guide", zone="hand")
        self.assertEqual(self.main_phase(), [])

    def test_it_pays_no_price_with_mana_that_it_can_make_once(self):
        self.etali()
        self.board("tinder-wall")
        self.game.find_actions(0, free=[])
        options = ("Pay {1}", {"accept": True}), ("Don't", {"accept": False})
        self.assertFalse(self.ask("offer", *options, prompt="Ward: pay {1}.")["accept"])
        self.board("mountain")
        self.game.find_actions(0, free=[])
        self.assertTrue(self.ask("offer", *options, prompt="Ward: pay {1}.")["accept"])

    def test_tinder_wall_pays_for_its_commander(self):
        self.etali()
        self.board("tinder-wall", *["mountain"] * 5)
        self.assertEqual(self.main_phase()[0], ("cast", "Etali, Primal Conqueror"))
        self.assertNotIn("tinder-wall", self.field())

    def test_hellkite_courser_brings_its_commander(self):
        self.etali()
        self.board(*["mountain"] * 6)
        self.board("hellkite-courser", zone="hand")
        self.main_phase()
        self.assertEqual(self.small(), 3)
        self.assertTrue(self.commander())
        self.game.state.steps = ["end"]
        self.auto(self.game._play_steps())
        self.assertEqual([self.game.state.objects[id].card.commander for id in self.game.state.zone("command", 0)], [True])

    def test_707_10_return_the_favor_copies_what_its_commander_does_as_it_enters(self):
        self.etali()
        self.board(*["mountain"] * 10)
        self.board("return-the-favor", zone="hand")
        self.main_phase()
        self.assertEqual(self.small(), 6)

    def test_707_10_return_the_favor_copies_an_ability_that_copies_its_commander(self):
        self.etali("battlefield")
        self.board("orthion-hero-of-lavabrink", *["mountain"] * 5)
        self.board("return-the-favor", zone="hand")
        self.main_phase()
        self.assertEqual(self.small(), 6)

    def test_abilities_that_copy(self):
        for key, mana, many in (("orthion-hero-of-lavabrink", 2, 1), ("orthion-hero-of-lavabrink", 9, 5), ("jaxis-the-troublemaker", 1, 1)):
            self.setUp()
            etali = self.etali("battlefield")
            self.board(key, *["mountain"] * mana)
            self.board("big", zone="hand")
            self.main_phase()
            self.assertEqual((self.small(), self.commander()), (3 * many, etali), (key, mana))

    def test_it_copies_the_copy_spell(self):
        for key in ("flare-of-duplication", "dualcaster-mage"):
            self.setUp()
            self.etali("battlefield")
            self.board(*["mountain"] * 5)
            self.board("twinflame", key, zone="hand")
            self.main_phase()
            self.assertEqual(self.small(), 6, key)
            self.assertTrue(self.commander())

    def test_lands_are_tapped_before_something_is_sacrificed_for_mana(self):
        self.etali()
        self.board("generator-servant", "mountain", "mountain")
        self.board("arcane-signet", zone="hand")
        self.assertEqual(self.main_phase(), [("cast", "Arcane Signet")])
        self.assertEqual(self.field(), ["arcane-signet", "generator-servant", "mountain", "mountain"])

    def test_a_copier_with_a_trigger_of_its_own_is_in_play(self):
        self.etali("battlefield")
        self.board("rionya-fire-dancer", *["mountain"] * 2)
        self.board("generator-servant", zone="hand")
        self.assertEqual(self.main_phase(), [("cast", "Generator Servant")])

    def test_what_is_sacrificed_for_mana_pays_only_for_its_commander(self):
        self.etali()
        self.board("generator-servant", "mountain")
        self.board("arcane-signet", zone="hand")
        self.assertEqual(self.main_phase(), [])
        self.board(*["mountain"] * 4)
        self.assertEqual(self.main_phase()[0], ("cast", "Etali, Primal Conqueror"))
        self.assertNotIn("generator-servant", self.field())

    def test_701_27a_it_transforms_when_nothing_is_left_to_copy_it(self):
        self.etali("battlefield")
        self.board(*["mountain"] * 9)
        self.assertEqual(self.main_phase(), [("activate", "Etali, Primal Conqueror")])
        self.assertEqual((self.seen(self.commander())["power"], self.life()), (11, 38))

    def test_it_never_pays_to_transform_a_mirror(self):
        mirror = self.put("cursed-mirror")
        mirror.copies = [{"data": {**REAL[ETALI], "layout": "token", "faces": REAL[ETALI]["faces"][:1]}, "duration": "turn", "player": 0}]
        mirror.ready = True
        self.board(*["mountain"] * 10)
        self.assertTrue([a for a in self.game.available_actions(0) if a["action"] == "activate" and a["object"] == mirror.id])  # though it is offered
        self.assertEqual(self.main_phase(), [])
        self.assertEqual(len([o for o in self.game.state.permanents() if o.tapped]), 0)

    def test_704_5c_it_attacks_and_poisons(self):
        self.etali("battlefield", face=1)
        self.put("small", 1), self.put("big", 2)
        self.game.state.steps = ["begin-combat", "declare-attackers", "declare-blockers", "combat-damage", "end-combat"]
        steps = self.game._play_steps()
        try:
            decision = next(steps)
            while True:
                decision = steps.send(self.bot.choose(decision) if decision.player == 0 else 0)
        except StopIteration:
            pass
        self.assertEqual([p.lost for p in self.game.state.players], [False, True, False])


class StyleNameTest(StyleCase):
    def test_a_deck_can_name_it(self):
        self.assertIs(type(bot_for({"playstyle": "copy-commander"}, self.game, 0)), CopyCommander)


class WordsTest(unittest.TestCase):
    def test_mana_that_words_add(self):
        for words, adds in (("{r}{r}.", [["R", "R"]]), ("{r} or {g}.", [["R"], ["G"]]), ("{c}.", [["C"]]), ("x mana of any one color.", [])):
            self.assertEqual(roles.mana_made(words), adds, words)
        self.assertEqual(roles.mana_made("two mana of any one color.")[0], ["W", "W"])

    def test_which_spells_cost_less(self):
        red = card("A", "Creature", "{2}{R}", "", pt=(1, 1), subtypes=["Goblin"])["faces"][0]
        for text, less in (("Red spells you cast cost {1} less to cast.", 1), ("Green spells you cast cost {1} less to cast.", 0), ("Spells you cast cost {2} less to cast.", 2),
                           ("Each spell you cast that's red or green costs {1} less to cast.", 1), ("Goblin spells you cast cost {1} less to cast.", 1),
                           ("Red instant spells you cast cost {1} less to cast.", 0), ("This spell costs {1} less to cast for each creature.", 0)):
            self.assertEqual(roles.discount(text, red), less, text)

    def test_which_words_copy_a_creature(self):
        for text, copies in ((TWIN, True), (MIRROR, True), (SMITH, True), (DANCER, True), (REAL["twinflame"]["faces"][0]["oracleText"], True),
                             ("You may have Tester enter as a copy of any creature on the battlefield.", True),
                             ("Create a token that's a copy of target creature you don't control.", False), ("Create a token that's a copy of target nonlegendary creature.", False),
                             ("Copy target instant or sorcery spell.", False), (REAL["fanatic-of-rhonas"]["faces"][0]["oracleText"], False),
                             ("Create a token that's a copy of target creature card in your graveyard.", False)):
            self.assertEqual(bool(roles.COPIES.search(roles.clean(text))), copies, text)


if __name__ == "__main__":
    unittest.main()
