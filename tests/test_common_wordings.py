"""Common static abilities and actions, one wording of each kind."""
from magic3.engine import checks
from tests.test_common_triggers import Events
from tests.test_engine import CARDS, card


class StaticTest(Events):
    def new_game(self, *args, **cards):
        super().new_game(*args, **{"boss": CARDS["boss"], **cards})

    def static(self, text, types="Enchantment", **details):
        self.assertEqual(self.problems(text, types, **details), [], text)
        return self.permanent(text, types, **details)

    def test_a_siege_names_itself(self):
        self.assertEqual(self.problems("When this Siege enters, draw a card.", "Battle", subtypes=["Siege"]), [])

    def test_players_and_opponents_cant_gain_life(self):
        for who, mine in (("Players", 0), ("Your opponents", 3)):
            self.static(f"{who} can't gain life.")
            self.do({"action": "gain-life", "player": 0, "amount": 3}, {"action": "gain-life", "player": 1, "amount": 3})
            self.assertEqual((self.life(), self.life(1)), (40 + mine, 40))

    def test_702_11c_a_player_with_hexproof(self):
        self.static("You have hexproof.")
        self.cards["bolt"] = card("Bolt", "Instant", "{G}", "Bolt deals 3 damage to target player.")
        self.new_game(tester=self.cards["tester"], bolt=self.cards["bolt"])
        self.put("tester")
        for caster, allowed in ((1, ["Player 1"]), (0, ["Player 0", "Player 1"])):
            found = self.targets_of("bolt", caster)
            self.assertEqual(sorted(found), allowed)

    def targets_of(self, key, player):
        self.put(key, player, "hand")
        self.pool("G", player)
        self.game.state.active = player
        steps = self.game.priority()
        decision = next(steps)
        while decision.player != player:
            decision = steps.send(next(o.id for o in decision.options if o.label == "Pass"))
        decision = steps.send(next(o.id for o in decision.options if "Cast" in o.label))
        return [o.label for o in decision.options]

    def test_the_legend_rule_doesnt_apply(self):
        self.static('The "legend rule" doesn\'t apply to permanents you control.')
        for player in (0, 0, 1, 1):
            self.put("boss", player)
        self.game.nap()
        self.assertEqual([line["player"] for line in checks.legend_rule(self.game)], [1])

    def test_skip_your_draw_step(self):
        for text, drawn in (("Skip your draw step.", 0), ("Flying", 1)):
            self.new_game(tester=card("Tester", "Enchantment", "{G}", text))
            self.put("tester")
            for _ in range(3):
                self.put("forest", zone="library")
            self.game.state.turn = 3
            self.game.state.active = 0
            self.game.state.steps = ["draw"]
            hand = len(self.game.state.zone("hand", 0))
            self.auto(self.game._play_steps())
            self.assertEqual(len(self.game.state.zone("hand", 0)) - hand, drawn, text)

    def test_all_colors(self):
        tester = self.static("This creature is all colors.", "Creature")
        self.game.nap()
        self.assertEqual(sorted(self.game.look(tester)["colors"]), sorted("WUBRG"))

    def test_two_cards_instead(self):
        self.static("If you would draw a card, draw two cards instead.")
        for _ in range(6):
            self.put("forest", zone="library")
        before = len(self.game.state.zone("hand", 0))
        self.do({"action": "draw", "player": 0, "count": 2})
        self.assertEqual(len(self.game.state.zone("hand", 0)) - before, 4)

    def test_exiled_instead_of_dying(self):
        self.static("If a creature an opponent controls would die, exile it instead.")
        for player, zone in ((0, "graveyard"), (1, "exile")):
            self.do({"action": "destroy", "object": self.put("bear", player).id})
            self.assertEqual(len(self.game.state.zone(zone, player)), 1)

    def test_exiled_instead_of_put_into_a_graveyard(self):
        for whose, theirs in (("a", "exile"), ("an opponent's", "exile"), ("your", "graveyard")):
            self.static(f"If a card would be put into {whose} graveyard from anywhere, exile it instead.")
            self.do({"action": "move", "object": self.put("bear", 1, "library").id, "to": "graveyard"})
            self.assertEqual(len(self.game.state.zone(theirs, 1)), 1, whose)

    def test_prevents_combat_damage_to_itself(self):
        tester = self.static("Prevent all combat damage that would be dealt to this creature.", "Creature", pt=(1, 9))
        bear = self.put("bear", 1)
        self.do({"action": "damage", "source": bear.id, "object": tester.id, "amount": 2, "combat": True})
        self.assertEqual(tester.damage, 0)
        self.do({"action": "damage", "source": bear.id, "object": tester.id, "amount": 2})
        self.assertEqual(tester.damage, 2)

    def test_double_damage_to_an_opponent(self):
        self.static("If a source you control would deal damage to an opponent, it deals double that damage instead.")
        bear = self.put("bear")
        self.do({"action": "damage", "source": bear.id, "player": 1, "amount": 2})
        self.assertEqual(self.life(1), 36)

    def test_twice_as_many_tokens(self):
        self.static("If you would create one or more tokens, instead create twice that many.")
        self.do({"action": "create-token", "player": 0, "count": 2, "name": "Elf", "types": ["Creature"], "power": 1, "toughness": 1})
        self.assertEqual(len(self.game.state.permanents()), 5)

    def test_no_more_than_twice_each_turn(self):
        tester = self.static("{G}: This creature gets +1/+0 until end of turn. Activate no more than twice each turn.", "Creature")
        self.pool("GGGG")
        for _ in range(2):
            self.auto(self.game.priority(), "Tester")
        with self.assertRaises(AssertionError):
            self.auto(self.game.priority(), "Tester")
        self.go()
        self.assertEqual(self.size(tester), (4, 2))


class BlockTest(Events):
    def new_game(self, *args, **cards):
        super().new_game(*args, **{"boss": CARDS["boss"], **cards})

    def blocks(self, text, *blockers, **details):
        """Whether each of these can block a creature with this text alone, or all of them together."""
        self.assertEqual(self.problems(text, "Creature", **details), [], text)
        self.permanent(text, "Creature", **details)
        found = [self.put(key, 1) for key in blockers]
        self.attack()
        options = [o for o in self.offered_blocks()]
        return [any(o["object"] == one.id for o in options) for one in found]

    def offered_blocks(self):
        """What the blocking player may do."""
        self.game.state.step = "declare-blockers"
        self.game.nap()
        from magic3.engine import combat
        steps, found = combat.declare_blockers(self.game), []
        try:
            decision = next(steps)
            while True:
                found += [o.data for o in decision.options if "attacker" in o.data]
                decision = steps.send(next(o.id for o in decision.options if "attacker" not in o.data))
        except StopIteration:
            return found

    def test_by_power(self):
        self.assertEqual(self.blocks("This creature can't be blocked by creatures with power 2 or less.", "bear", "boss"), [False, True])
        self.assertEqual(self.blocks("This creature can't be blocked by creatures with power 3 or greater.", "bear", "boss"), [True, False])

    def test_except_by_a_kind(self):
        self.assertEqual(self.blocks("This creature can't be blocked except by legendary creatures.", "bear", "boss"), [False, True])

    def test_except_by_two_or_more(self):
        self.assertEqual(self.problems("This creature can't be blocked except by two or more creatures.", "Creature"), [])
        self.assertEqual(self.problems("This creature can't be blocked except by three or more creatures.", "Creature"), [])
        for many, enough in (("two", 2), ("three", 3)):
            self.permanent(f"This creature can't be blocked except by {many} or more creatures.")
            blockers = [self.put("bear", 1) for _ in range(3)]
            self.attack()
            self.game.nap()
            self.assertEqual(self.least(), enough)

    def least(self):
        """How many must block the attacker, if any do."""
        from magic3.engine import combat
        self.game.state.step = "declare-blockers"
        seen = []
        keep = self.game.board.clear
        self.game.board.clear = lambda kind: (seen.extend(f["least"] for f in self.game.board.facts("limit") if f.get("least")) if kind == "limit" else None, keep(kind))[1]
        try:
            self.auto(combat.declare_blockers(self.game))
        finally:
            self.game.board.clear = keep
        return max(seen, default=1)

    def test_cant_attack_unless_defending_player_controls(self):
        text = "This creature can't attack unless defending player controls a legendary creature."
        self.assertEqual(self.problems(text, "Creature"), [])
        self.permanent(text)
        with self.assertRaises(AssertionError):
            self.attack()
        self.permanent(text)
        self.put("boss", 1)
        self.attack()

    def test_as_though_it_didnt_have_defender(self):
        text = "Creatures you control can attack as though they didn't have defender."
        self.assertEqual(self.problems(text), [])
        self.new_game(tester=card("Tester", "Enchantment", "{G}", text), wall=card("Wall", "Creature", "{G}", "Defender", pt=(1, 1), keywords=["Defender"]))
        self.put("wall")
        with self.assertRaises(AssertionError):
            self.attack("Wall")
        self.put("tester")
        self.game.nap()
        self.attack("Wall")


class ActionTest(Events):
    def new_game(self, *args, **cards):
        super().new_game(*args, **{"boss": CARDS["boss"], **cards})

    def resolve(self, text, *choices, before=None):
        """A Tester with this text when it enters. `before` puts more there first."""
        text = f"When this enchantment enters, {text}"
        self.assertEqual(self.problems(text), [], text)
        self.new_game(tester=card("Tester", "Enchantment", "{G}", text))
        if before:
            before()
        self.arrive("tester")
        self.choose(*choices)
        return self.game.state

    def arrive(self, key, player=0):
        self.do({"action": "move", "object": self.put(key, player, "hand").id, "to": "battlefield"})

    def choose(self, *choices):
        """Resolves everything, taking each of these in turn when it is offered."""
        left = list(choices)

        def go(steps):
            try:
                decision = next(steps)
                while True:
                    option = next((o for o in decision.options if left and left[0] in o.label), None)
                    if option:
                        left.pop(0)
                    decision = steps.send((option or next((o for o in decision.options if o.label == "Pass"), decision.options[0])).id)
            except StopIteration:
                pass
        go(self.game.settle())
        while self.game.state.zone("stack"):
            go(self.game.resolve_top())
            go(self.game.settle())
        self.assertEqual(left, [])

    def top(self, *keys, player=0):
        """Puts these on top of the library, the first uppermost."""
        return lambda: [self.put(key, player, "library") for key in reversed(keys)]

    def named(self, zone, player=0):
        return [self.game.state.objects[id].key for id in self.game.state.zone(zone, player)]

    def test_701_44_explore(self):
        def before():
            self.bear = self.put("bear")
            self.put("forest", zone="library")
        self.resolve("target creature you control explores.", before=before)
        self.assertEqual((self.named("hand")[-1], self.size(self.bear)), ("forest", (2, 2)))

        def before():
            self.bear = self.put("bear")
            self.put("boss", zone="library")
        self.resolve("target creature you control explores.", "Graveyard", before=before)
        self.assertEqual((self.named("graveyard"), self.size(self.bear)), (["boss"], (3, 3)))

    def test_701_32_populate(self):
        self.resolve("create a 3/3 green Beast creature token, then populate.")
        self.assertEqual(len(self.game.state.permanents()), 3)

    def test_724_the_monarch(self):
        self.resolve("you become the monarch.")
        self.assertEqual(self.game.state.monarch, 0)
        hand = len(self.named("hand"))
        self.put("forest", zone="library")
        self.game.happened("begin-step", step="end", player=0, nth=1)
        self.game._react()
        self.go()
        self.assertEqual(len(self.named("hand")), hand + 1)
        for _ in range(2):  # two creatures of one player make them the monarch
            self.game.happened("damage", source=self.put("bear", 1).id, player=0, amount=2, combat=True)
        self.game._react()
        self.go()
        self.assertEqual(self.game.state.monarch, 1)

    def test_724_4_the_monarch_leaves(self):
        self.new_game(3, tester=card("Tester", "Enchantment", "{G}", "When this enchantment enters, you become the monarch."))
        self.arrive("tester")
        self.go()
        self.game.state.active = 1
        self.do({"action": "lose-game", "player": 0, "reason": "0 life"})
        self.assertEqual(self.game.state.monarch, 1)

    def test_youre_the_monarch(self):
        self.waits("At the beginning of your upkeep, if you're the monarch")
        for monarch, many in ((None, 0), (1, 0), (0, 1)):
            self.game.state.monarch = monarch
            self.game.nap()
            before = self.life()
            self.upkeep()
            self.assertEqual(self.life() - before, many)

    def test_701_37_monstrosity(self):
        text = "{G}: Monstrosity 2.\nWhen this creature becomes monstrous, you gain 1 life."
        self.assertEqual(self.problems(text, "Creature"), [])
        tester = self.permanent(text)
        for _ in range(2):
            self.pool("G")
            self.auto(self.game.priority(), "Tester")
            self.go()
        self.assertEqual((self.size(tester), self.life()), ((4, 4), 41))

    def test_701_39_bolster(self):
        def before():
            self.bear, self.boss = self.put("bear"), self.put("boss")
        self.resolve("bolster 2.", before=before)
        self.assertEqual((self.size(self.bear), self.size(self.boss)), ((4, 4), (3, 3)))

    def test_705_flip_a_coin(self):
        text = "flip a coin. If you win the flip, you gain 1 life. If you lose the flip, you lose 1 life."
        seen = set()
        for seed in range(8):
            self.resolve(text, before=lambda: self.game.random.seed(seed))
            seen.add(self.life())
        self.assertEqual(seen, {39, 41})

    def test_705_only_one_side_of_the_coin_does_something(self):
        for word, does, life in (("win", "you gain 1 life", 41), ("lose", "you lose 1 life", 39)):
            seen = set()
            for seed in range(8):
                self.resolve(f"flip a coin. If you {word} the flip, {does}.", before=lambda: self.game.random.seed(seed))
                seen.add(self.life())
            self.assertEqual(seen, {40, life})

    def test_reveal_the_top_card_and_if(self):
        text = "reveal the top card of your library. If it's a land card, put it onto the battlefield. Otherwise, put it into your hand."
        self.resolve(text, before=self.top("forest"))
        self.assertIn("forest", [p.key for p in self.game.state.permanents()])
        self.resolve(text, before=self.top("bear"))
        self.assertEqual(self.named("hand")[-1], "bear")

    def test_look_at_the_top_card_and_if(self):
        text = "look at the top card of your library. If it's a creature card, you may reveal it and put it into your hand."
        self.resolve(text, "Bear", before=self.top("bear"))
        self.assertEqual(self.named("hand")[-1], "bear")
        self.resolve(text, before=self.top("forest"))
        self.assertEqual(self.named("library")[-1], "forest")

    def test_you_choose_a_card_from_their_hand(self):
        text = "target opponent reveals their hand. You choose a nonland card from it. That player discards that card."
        self.resolve(text, "Boss", before=lambda: [self.put(key, 1, "hand") for key in ("forest", "bear", "boss")])
        self.assertEqual(self.named("graveyard", 1), ["boss"])
        self.assertIn("bear", self.named("hand", 1))
        self.resolve(text.replace("That player discards", "Exile").replace("Exile that card", "Exile that card"),
                     "Boss", before=lambda: [self.put(key, 1, "hand") for key in ("forest", "boss")])
        self.assertEqual(self.named("exile", 1), ["boss"])

    def test_for_as_long_as_you_control_this(self):
        def before():
            self.bear = self.put("bear", 1)
        self.resolve("gain control of target creature for as long as you control this enchantment.", before=before)
        self.assertEqual(self.game.look(self.bear)["controller"], 0)
        tester = next(p for p in self.game.state.permanents() if p.key == "tester")
        self.do({"action": "destroy", "object": tester.id})
        self.assertEqual(self.game.look(self.bear)["controller"], 1)

    def test_counter_target_ability(self):
        self.new_game(tester=card("Tester", "Instant", "{G}", "Counter target activated or triggered ability."),
                      other=card("Other", "Creature", "{G}", "When this creature enters, you gain 5 life.", pt=(1, 1)))
        self.assertEqual(self.problems("Counter target activated or triggered ability.", "Instant"), [])
        self.arrive("other", 1)
        self.auto(self.game.settle())
        self.put("tester", zone="hand")
        self.pool("G")
        self.auto(self.game.priority(), "Cast")
        self.go()
        self.assertEqual(self.life(1), 40)

    def test_blood_and_map_and_either_of_two(self):
        self.resolve("create a Blood token.")
        self.put("forest", zone="hand")
        hand = len(self.named("hand"))
        self.put("bear", zone="library")
        self.pool("G")
        self.auto(self.game.priority(), "Blood")
        self.go()
        self.assertEqual((len(self.named("hand")), "bear" in self.named("hand")), (hand, True))

        def before():
            self.bear = self.put("bear")
            self.put("forest", zone="library")
        self.resolve("create a Map token.", before=before)
        self.pool("G")
        self.game.state.active, self.game.state.step = 0, "main-1"
        self.auto(self.game.priority(), "Map")
        self.go()
        self.assertEqual(self.named("hand")[-1], "forest")
        self.resolve("create a Food token or a Treasure token.", "Treasure")
        self.assertEqual([p.key for p in self.game.state.permanents()], ["tester", "treasure"])

    def test_701_63_endure(self):
        text = "When this creature enters, it endures 2."
        self.assertEqual(self.problems(text, "Creature"), [])
        for choice, count in (("Put", 1), ("Create", 2)):
            self.new_game(tester=card("Tester", "Creature", "{G}", text, pt=(1, 1)))
            self.arrive("tester")
            self.choose(choice)
            self.assertEqual(len(self.game.state.permanents()), count)

    def test_double_its_power(self):
        def before():
            self.bear = self.put("bear")
        self.resolve("double target creature's power until end of turn.", before=before)
        self.assertEqual(self.size(self.bear), (4, 2))

    def test_shuffle_your_graveyard_in(self):
        self.resolve("shuffle your graveyard into your library.", before=lambda: self.put("bear", zone="graveyard"))
        self.assertEqual((self.named("graveyard"), "bear" in self.named("library")), ([], True))

    def test_life_for_each_spell_youve_cast(self):
        def before():
            self.game.state.players[0].spells = 3
        self.resolve("you gain 1 life for each spell you've cast this turn.", before=before)
        self.assertEqual(self.life(), 43)

    def test_life_equal_to_a_toughness(self):
        self.resolve("you gain life equal to target creature's toughness.", before=lambda: self.put("boss"))
        self.assertEqual(self.life(), 43)

    def test_each_player_may(self):
        self.resolve("each player may draw a card.", "Yes", "Don't", before=lambda: [self.put("bear", p, "library") for p in (0, 1)])
        self.assertEqual(("bear" in self.named("hand"), "bear" in self.named("hand", 1)), (True, False))


class MoreEventsTest(Events):
    def new_game(self, *args, **cards):
        super().new_game(*args, **{"boss": CARDS["boss"], **cards})

    def test_cycle_a_card(self):
        self.waits("Whenever you cycle a card")
        self.game.happened("activate", player=0, ability="cycling", object=0, card="bear")
        self.game._react()
        self.gains(1)

    def test_attacks_you_or_a_planeswalker(self):
        self.waits("Whenever a creature attacks you or a planeswalker you control")
        self.put("bear", 1)
        self.attack("Bear", active=1)
        self.gains(1)

    def test_two_or_more_attack_a_player(self):
        self.waits("Whenever two or more creatures you control attack a player")
        self.put("bear")
        self.put("boss")
        self.attack("Bear", "Done")
        self.gains(0)
        self.put("bear")
        self.attack("Bear", "Boss")
        self.gains(1)
