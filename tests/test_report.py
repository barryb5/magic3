import contextlib
import io
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magic3.engine import game as engine
from magic3.engine.game import Game
from magic3.report import games, pilot
from magic3.report.__main__ import main, show, typical_turn
from magic3.report.games import Result, categories, exact_share, play, play_many, summarize
from tests.test_engine import card

PATH = Path(__file__).parent.parent / "decks" / "apology-tour-deck.json"
DECK = json.loads(PATH.read_text(encoding="utf-8"))
LABELS = categories(DECK)


def seat_with(hand, battlefield=(), seed=1, turn=1):
    """The real deck, on the first main phase of the pilot's turn, with this hand and these lands in play."""
    game = Game([DECK] * 4, seed)
    player = pilot.Pilot(game, LABELS)
    game.start()
    while not (game.state.active == 0 and game.decision.player == 0 and game.state.step == "main-1"):
        game.answer(game.decision.id, 0 if game.decision.kind != "mulligan" else len(game.decision.options) - 1)
    state = game.state
    for id in list(state.zone("hand", 0)):
        state.move(state.objects[id], "library")
    for zone, keys in (("hand", hand), ("battlefield", battlefield)):
        for key in keys:
            card = next(state.objects[i] for i in state.library(0) + state.zone("command", 0) if state.objects[i].key == key)
            state.move(card, zone, controller=0)
    game.answer(game.decision.id, 0)  # pass, so the engine looks at the new hand in the next main phase
    while not (game.decision.player == 0 and game.state.step == "main-2"):
        game.answer(game.decision.id, 0)
    return game, player


def picks(game, player):
    return game.decision.options[player.choose(game.decision)].data


class CategoryTest(unittest.TestCase):
    def test_the_first_label_from_archidekt_is_used(self):
        self.assertEqual(LABELS["cyclonic-rift"], ["Boardwipes"])
        self.assertEqual(LABELS["tempt-with-bunnies"], ["Draw", "Secret Evil"])

    def test_without_labels_a_card_is_known_by_its_type(self):
        deck = {**DECK, "main": [{k: v for k, v in item.items() if k != "categories"} for item in DECK["main"]]}
        labels = categories(deck)
        self.assertEqual(labels["cyclonic-rift"], ["Instant"])
        self.assertEqual(labels["torrential-gearhulk"], ["Creature"])
        self.assertEqual(labels["jwari-disruption-jwari-ruins"], ["Land"])  # one side is a land


class MulliganTest(unittest.TestCase):
    def test_which_hands_are_kept(self):
        def keeps(count, spell, taken=0, **options):
            hand = [DECK["cards"]["brushland"]] * count + [DECK["cards"][spell]] * (7 - count)
            return pilot.keeps(hand, taken, **options)
        early, late = "noble-hierarch", "farewell"
        for lands, spell, taken, expected in [(1, early, 0, False), (2, early, 0, True), (5, early, 0, True),
                                              (6, early, 1, False), (3, late, 0, False), (0, late, 3, True)]:
            self.assertEqual(keeps(lands, spell, taken), expected, (lands, spell, taken))
        self.assertFalse(keeps(2, early, lands=(3, 5)))

    def test_a_card_that_is_also_a_land_is_not_an_early_play(self):
        hand = [DECK["cards"]["plains"]] * 3 + [DECK["cards"]["jwari-disruption-jwari-ruins"]] + [DECK["cards"]["farewell"]] * 3
        self.assertFalse(pilot.keeps(hand, 0))

    def test_the_lands_must_make_the_colors_of_the_early_play(self):
        def keeps(land, cost):
            spell = {"manaValue": 2, "faces": [{"types": ["Creature"], "manaCost": {"symbols": cost}}]}
            return pilot.keeps([DECK["cards"][land]] * 3 + [spell] * 4, 0)
        for land, cost, expected in [("plains", ["1", "W"], True), ("plains", ["1", "G"], False), ("plains", ["2"], True),
                                     ("plains", ["W", "G"], False), ("brushland", ["W", "G"], True),
                                     ("plains", ["1", "W/G"], True), ("plains", ["1", "U/P"], True), ("plains", ["1", "2/G"], True),
                                     ("plains", ["1", "C"], False), ("evolving-wilds", ["1", "G"], True)]:
            self.assertEqual(keeps(land, cost), expected, (land, cost))

    def test_a_spell_with_no_mana_cost_is_not_an_early_play(self):
        spell = {"manaValue": 0, "faces": [{"types": ["Sorcery"], "manaCost": None}]}
        self.assertFalse(pilot.keeps([DECK["cards"]["plains"]] * 3 + [spell] * 4, 0))

    def test_the_hand_is_judged_after_a_card_goes_to_the_bottom(self):
        """Six lands and an early play is a hand to keep once a land has gone back."""
        cards = {k: DECK["cards"][k] for k in ("brushland", "noble-hierarch", "ms-bumbleflower")}
        deck = {**DECK, "cards": cards, "main": [{"card": "brushland", "count": 85}, {"card": "noble-hierarch", "count": 14}]}
        for seed in range(200):
            game = Game([deck] * 2, seed)
            player = pilot.Pilot(game, categories(deck))
            game.start()
            for _ in range(2):  # two mulligans for the pilot, while the other seat keeps
                while game.decision.player:
                    game.answer(game.decision.id, len(game.decision.options) - 1)
                game.answer(game.decision.id, 0)
            while game.decision.player:
                game.answer(game.decision.id, len(game.decision.options) - 1)
            if [game.state.objects[i].card.key for i in game.state.zone("hand", 0)].count("brushland") == 6:
                break
        self.assertEqual(game.decision.kind, "bottom")
        self.assertEqual(picks(game, player)["object"], next(
            i for i in game.state.zone("hand", 0) if game.state.objects[i].card.key == "brushland"))
        game.answer(game.decision.id, player.choose(game.decision))
        self.assertTrue(picks(game, player)["keep"])


class PilotTest(unittest.TestCase):
    def test_a_real_land_is_played_before_a_card_that_could_also_be_a_spell(self):
        game, player = seat_with(["jwari-disruption", "island"])
        self.assertEqual(picks(game, player)["card"], "island")

    def test_simic_growth_chamber_is_not_the_first_land(self):
        game, player = seat_with(["simic-growth-chamber", "island"])
        self.assertEqual(picks(game, player)["card"], "island")

    def test_a_slow_land_is_played_when_the_mana_is_not_needed(self):
        game, player = seat_with(["seaside-citadel", "plains", "farewell"])
        self.assertEqual(picks(game, player)["card"], "seaside-citadel")

    def test_a_fast_land_is_played_when_it_lets_something_be_cast(self):
        game, player = seat_with(["seaside-citadel", "brushland", "noble-hierarch"])
        self.assertEqual(picks(game, player)["card"], "brushland")

    def test_ramp_is_cast_and_reactions_are_held(self):
        game, player = seat_with(["swords-to-plowshares", "selfless-spirit", "noble-hierarch"], ["brushland", "plains"])
        self.assertEqual(picks(game, player)["card"], "noble-hierarch")
        game, player = seat_with(["swords-to-plowshares", "selfless-spirit"], ["brushland", "plains"])
        self.assertEqual(picks(game, player)["action"], "pass")

    def test_the_most_expensive_spell_comes_first_and_ramp_wins_ties(self):
        lands = ["brushland", "yavimaya-coast", "plains", "island"]
        game, player = seat_with(["gyre-sage"], lands)
        self.assertEqual(picks(game, player)["card"], "ms-bumbleflower")
        game, player = seat_with(["faerie-mastermind", "gyre-sage", "sphere-grid"], lands[:2])
        self.assertEqual(picks(game, player)["card"], "gyre-sage")

    FIVE = ["brushland", "yavimaya-coast", "plains", "island", "command-tower"]

    def test_two_spells_are_better_than_one_when_the_second_would_draw(self):
        hand = ["sab-sunen-luxa-embodied", "gyre-sage", "sphere-grid"]
        game, player = seat_with(hand, self.FIVE)
        self.assertEqual(picks(game, player)["card"], "sab-sunen-luxa-embodied")
        game, player = seat_with(hand, [*self.FIVE, "ms-bumbleflower"])
        self.assertEqual(picks(game, player)["card"], "gyre-sage")

    def test_the_pair_must_be_affordable_together(self):
        game, player = seat_with(["sab-sunen-luxa-embodied", "loot-exuberant-explorer", "tempt-with-bunnies"],
                                 [*self.FIVE, "ms-bumbleflower"])
        self.assertEqual(picks(game, player)["card"], "sab-sunen-luxa-embodied")

    def test_held_cards_are_not_used_to_make_a_pair(self):
        game, player = seat_with(["sab-sunen-luxa-embodied", "gyre-sage", "swan-song"], [*self.FIVE, "ms-bumbleflower"])
        self.assertEqual(picks(game, player)["card"], "sab-sunen-luxa-embodied")

    def test_after_the_first_trigger_the_biggest_spell_comes_next(self):
        game, player = seat_with(["sab-sunen-luxa-embodied", "gyre-sage", "sphere-grid"], [*self.FIVE, "ms-bumbleflower"])
        flower = next(o.id for o in game.state.permanents() if o.key == "ms-bumbleflower")
        game.state.resolved[flower, "ms-bumbleflower-1"] = 1
        self.assertEqual(picks(game, player)["card"], "sab-sunen-luxa-embodied")

    def test_evolving_wilds_is_used(self):
        game, player = seat_with([], ["evolving-wilds"])
        self.assertEqual(picks(game, player)["card"], "evolving-wilds")
        game.answer(game.decision.id, player.choose(game.decision))
        while game.decision.kind != "search":
            game.answer(game.decision.id, player.choose(game.decision))
        self.assertIn("object", picks(game, player))


class ManaTest(unittest.TestCase):
    def test_what_untapped_lands_could_still_make(self):
        game, player = seat_with([], ["island", "simic-growth-chamber", "skycloud-expanse"])
        self.assertEqual(player.unused_mana(), 4)  # 1 + 2, and Skycloud Expanse makes 2 for 1

    def test_a_filter_land_alone_makes_nothing(self):
        game, player = seat_with([], ["skycloud-expanse"])
        self.assertEqual(player.unused_mana(), 0)

    def test_mana_spent_and_lost_is_counted(self):
        game, player = seat_with(["noble-hierarch"], ["brushland", "plains"])
        before = game.state.players[0].mana_spent
        game.answer(game.decision.id, player.choose(game.decision))
        self.assertEqual(game.state.players[0].mana_spent - before, 1)
        self.assertEqual(player.unused_mana(), 1)
        game.state.players[0].pool.append("G")
        lost = game.state.players[0].mana_lost
        while game.state.step == "main-2":
            game.answer(game.decision.id, 0)
        self.assertEqual(game.state.players[0].mana_lost - lost, 1)

    def test_what_the_hand_could_pay_for(self):
        game, player = seat_with(["swords-to-plowshares", "noxious-revival", "heliods-intervention", "aetherize", "swan-song"],
                                 ["plains", "plains"])
        # Noxious Revival can cost 2 life. X counts as 0. Swan Song needs blue, and Aetherize four mana.
        self.assertEqual(player.affordable(), {"Removal", "Recursion", "Boardwipes"})

    def test_a_card_paid_for_with_life_does_not_count_as_using_spare_mana(self):
        game, player = seat_with(["noxious-revival"])
        self.assertFalse(player.could_respond())
        game, player = seat_with(["noxious-revival"], ["plains"])
        self.assertTrue(player.could_respond())


class PlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = [play(DECK, seed) for seed in range(1, 5)]

    def test_a_game_reports_every_turn(self):
        for r in self.results:
            self.assertEqual((len(r.first_hand), len(r.lands_played), len(r.lands_in_play)), (7, 5, 5))
            self.assertEqual(r.lands_played, sorted(r.lands_played))
            self.assertEqual(len(r.kept_hand), 7 - max(r.mulligans - 1, 0))
            self.assertLessEqual(r.lands_played[0], 1)
            self.assertEqual({len(r.mana_spent), len(r.mana_unused), len(r.could_respond), len(r.casts), len(r.affordable)}, {5})
            for t in range(5):
                self.assertLessEqual(set(r.casts[t]), r.affordable[t] | {"Commander"})
            cast = [t + 1 for t in range(5) if "Commander" in r.casts[t]]
            self.assertEqual(r.commander_turn, cast[0] if cast else None)
            self.assertFalse({"Removal", "Boardwipes", "Protection", "Fog"} & {label for turn in r.casts for label in turn})

    def test_the_same_seed_gives_the_same_game(self):
        self.assertEqual(play(DECK, 3), self.results[2])

    def test_opponents_only_play_lands(self):
        with self.subTest("nothing but lands"):
            game = games.run(DECK, 1)[0]
            theirs = [game.look(p) for p in game.state.permanents() if game.look(p)["controller"] != 0]
            self.assertTrue(theirs)
            self.assertEqual([seen["types"] for seen in theirs if "Land" not in seen["types"]], [])


class BotGameTest(unittest.TestCase):
    def test_every_seat_is_a_bot_when_asked(self):
        game, result = games.run(DECK, 3, turns=4, bots=True)
        self.assertEqual({type(seat).__name__ for seat in games.seats(game, LABELS, bots=True)}, {"Value"})
        self.assertEqual({type(seat).__name__ for seat in games.seats(game, LABELS, bots=True, deck={"playstyle": "aggro"})}, {"Aggro"})
        self.assertEqual(len(result.lands_played), 4)
        cast = {event["player"] for event in game.log if event["action"] == "cast"}
        self.assertTrue(cast - {0})  # the opponents do more than play lands

    def test_a_game_that_ends_early_still_has_every_turn(self):
        r = Result(lands_played=[1, 2], lands_in_play=[1, 3], mana_spent=[0, 1], mana_unused=[1, 0], could_respond=[False, True],
                   casts=[[], ["Ramp"]], affordable=[set(), {"Ramp"}])
        games.fill(r, 4)
        self.assertEqual((r.out_on_turn, r.lands_played, r.lands_in_play), (3, [1, 2, 2, 2], [1, 3, 3, 3]))
        self.assertEqual((r.mana_spent, r.casts[2:], r.affordable[2:]), ([0, 1, 0, 0], [[], []], [set(), set()]))
        self.assertEqual(summarize([r, r])["still_in"], [1, 1, 0, 0])

    def test_the_report_says_who_plays(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main([str(PATH), "--games", "2", "--turns", "3", "--workers", "2", "--bots"])
        self.assertIn("All four seats are played by value bots", out.getvalue())
        self.assertIn("Still in the game", out.getvalue())


LOOP = ("Whenever Tester becomes tapped, untap it.\nWhenever Tester becomes untapped, tap it.\n"
        "At the beginning of your end step, tap Tester.")
NOBODY_LEFT = "At the beginning of your end step, each player loses 40 life."


def short_deck(text="", cost="{3}", lands=60, testers=39):
    """A deck of Forests and an enchantment that says this, which ends the game."""
    cards = {"forest": card("Forest", "Land", supertypes=["Basic"], subtypes=["Forest"], text="({T}: Add {G}.)"),
             "boss": card("Boss", "Creature", "{9}{G}", pt=(1, 1), supertypes=["Legendary"]),
             "tester": card("Tester", "Enchantment", cost, text=text, supertypes=["Legendary"])}
    return {"name": "short", "commanders": ["boss"], "companions": [], "cards": cards,
            "main": [{"card": "forest", "count": lands}, {"card": "tester", "count": testers}]}


FIRST = 2  # a seed with which the measured deck takes the first turn


class EarlyEndTest(unittest.TestCase):
    def test_a_drawn_game_between_bots_is_not_won(self):
        self.assertEqual(summarize([play(short_deck(LOOP), 1, bots=True)], 5)["still_in"], [1, 1, None, None, None])

    def test_a_drawn_game_without_bots_does_not_stop_the_report(self):
        r = play(short_deck(LOOP), 1)
        self.assertEqual((r.ended, r.reason, r.lands_played), ("drawn", "a loop that nobody can stop", [1, 2]))

    def test_everyone_losing_at_once_is_a_draw(self):
        for bots in (False, True):
            r = play(short_deck(NOBODY_LEFT), 1, bots=bots)
            self.assertEqual((r.ended, r.reason, len(r.casts)), ("drawn", "everyone left lost at once", 2), bots)

    def test_a_game_that_bots_won_or_lost_keeps_every_turn(self):
        won, lost = (play(short_deck("When Tester enters, each opponent loses 40 life."), seed, bots=True) for seed in (2, 1))
        self.assertEqual((won.ended, won.reason, lost.ended, lost.reason), ("won", "everyone else lost", "lost", "0 life"))
        self.assertEqual((won.lands_played, lost.lands_played), ([1, 2, 2, 2, 2], [1, 2, 2, 2, 2]))
        s = summarize([won, lost], 5)
        self.assertEqual((s["still_in"], s["games_by_turn"]), ([1, 1, 0.5, 0.5, 0.5], [2] * 5))

    def test_a_card_that_wins_the_game(self):
        mine, theirs = (play(short_deck("When Tester enters, you win the game."), seed, bots=True) for seed in (2, 1))
        self.assertEqual((mine.ended, mine.reason), ("won", "a card said so"))
        self.assertEqual((theirs.ended, theirs.reason), ("lost", "another player won the game"))
        self.assertEqual(summarize([theirs])["still_in"], [1, 1, 0, 0, 0])

    def test_the_deck_loses_without_bots(self):
        r = play(short_deck("When Tester enters, you lose 40 life."), 1)
        self.assertEqual((r.ended, r.reason, r.lands_played, r.last_hand), ("lost", "0 life", [1, 2], []))

    def test_a_turn_counts_if_the_game_ends_right_after_it(self):
        """Without an upkeep, the next player draws from an empty library before anybody is asked anything."""
        steps = [step for step in engine.STEPS if step != "upkeep"]
        with patch.object(engine, "STEPS", steps), patch.object(games, "SEATS", 2):
            game, r = games.run(short_deck(lands=8, testers=2), FIRST)
            self.assertEqual((game.state.active, game.state.step, r.ended, r.lands_played), (1, "draw", "won", [1, 2, 3, 4]))
            r = play(short_deck(lands=8, testers=2), FIRST, turns=4)
            self.assertEqual((r.ended, r.lands_played, len(r.last_hand)), (None, [1, 2, 3, 4], 4))

    def leave(self, turns, bots, after, number=2):
        """The deck's life is gone on its turn of this number, or right after it. Nobody is asked anything before the next turn."""
        choose, pass_the_turn = pilot.Pilot.choose, Game._pass_the_turn

        def stop(player, decision):
            state = player.game.state
            if player.player == 0 == state.active and state.players[0].turns == number and state.step == "main-1" and not after:
                state.players[0].life, state.steps, state.ending, player.game.settled = 0, ["cleanup"], True, False
                return 0
            return choose(player, decision)

        def leaving(game):
            if after and game.state.active == 0 and game.state.players[0].turns == number:
                game.state.players[0].life = 0
            pass_the_turn(game)

        with patch.object(games, "bot_for", lambda deck, game, player, labels, **_: pilot.Pilot(game, labels, player)), \
                patch.object(pilot.Pilot, "choose", stop), patch.object(Game, "_pass_the_turn", leaving):
            return play(short_deck(), FIRST, turns, bots=bots)

    def test_a_turn_it_lost_on_is_not_finished_even_if_nobody_is_asked_anything_before_the_next(self):
        for bots, turns in itertools.product((False, True), (2, 3)):
            r = self.leave(turns, bots, after=False)
            self.assertEqual((r.ended, r.reason), ("lost", "0 life"))
            self.assertEqual(r.lands_in_play, [1] * turns if bots else [1])
            self.assertEqual(r.out_on_turn, 2 if bots else None)

    def test_a_turn_it_lost_after_counts_with_what_it_had(self):
        for bots in (False, True):
            r = self.leave(3, bots, after=True)
            self.assertEqual((r.ended, r.lands_in_play), ("lost", [1, 2, 2] if bots else [1, 2]))
            r, whole = self.leave(2, bots, after=True), play(short_deck(), FIRST, 2)
            self.assertEqual((r.ended, r.lands_in_play, r.last_hand), (None, [1, 2], whole.last_hand))

    def test_what_it_had_is_after_discarding(self):
        deck = short_deck(cost="{9}", lands=0, testers=99)
        with patch.object(pilot, "keeps", return_value=True), patch(f"{__name__}.short_deck", return_value=deck):
            r = self.leave(2, False, after=True)
        self.assertEqual((r.ended, r.last_hand), (None, ["Enchantment"] * 7))

    def test_other_processes_return_short_games(self):
        deck = short_deck(lands=8, testers=2)
        for bots in (False, True):
            results = play_many(deck, range(1, 13), workers=2, bots=bots)
            self.assertEqual(results, play_many(deck, range(1, 13), bots=bots))
            self.assertEqual({r.ended for r in results}, {"won", "lost"})
            self.assertEqual(summarize(results, 5)["games_by_turn"][-1], 12 * bots)

    def test_an_error_in_a_game_stops_the_report(self):
        broken = short_deck()
        del broken["cards"]["tester"]
        for workers in (1, 2):
            with self.assertRaises(KeyError):
                play_many(broken, range(2), workers=workers)
        with patch.object(pilot.Pilot, "choose", side_effect=ZeroDivisionError), self.assertRaises(ZeroDivisionError):
            play_many(DECK, [1])


def drawn_on_turn_2(**changes):
    return Result(**{**dict(first_hand=["Land"] * 7, kept_hand=["Land"] * 6, mulligans=1, lands_played=[0], lands_in_play=[0],
                            commander_turn=2, mana_spent=[0], mana_unused=[2], could_respond=[True], casts=[["Ramp"]],
                            affordable=[{"Ramp"}], ended="drawn", reason="a loop that nobody can stop"), **changes})


class SummaryTest(unittest.TestCase):
    def test_shares_and_averages(self):
        a = Result(first_hand=["Land"] * 3 + ["Draw"] * 4, kept_hand=["Land"] * 3 + ["Draw"] * 4, last_hand=["Draw"],
                   mulligans=0, lands_played=[1, 2, 3, 4, 5], lands_in_play=[1, 2, 3, 4, 6], commander_turn=4,
                   mana_spent=[0, 2, 3, 4, 5], mana_unused=[1, 0, 0, 0, 1], could_respond=[False] * 4 + [True],
                   casts=[[], ["Ramp"], ["Draw"], ["Commander"], ["Draw", "Draw"]],
                   affordable=[set(), {"Ramp"}, {"Draw"}, set(), {"Draw"}])
        b = Result(first_hand=["Fog"] * 7, kept_hand=["Land"] * 2 + ["Fog"] * 5, last_hand=["Fog", "Fog"],
                   mulligans=1, lands_played=[1, 2, 3, 3, 3], lands_in_play=[1, 2, 3, 3, 3], commander_turn=None,
                   mana_spent=[0] * 5, mana_unused=[1, 2, 3, 3, 3], could_respond=[False, True, True, True, True],
                   casts=[[]] * 5, affordable=[set(), {"Fog"}, {"Fog"}, {"Fog"}, {"Fog"}])
        s = summarize([a, b])
        self.assertEqual(s["lands_played"], {3: 0.5, 5: 0.5})
        self.assertEqual(s["average_lands_played"], [1, 2, 3, 3.5, 4])
        self.assertEqual(s["hit_every_drop"], [1, 1, 1, 0.5, 0.5])
        self.assertEqual(s["hands"]["last"]["Fog"], (1, 0.5))  # average count, share of games with at least one
        self.assertEqual(s["hands"]["kept"]["Land"], (2.5, 1))
        self.assertEqual(s["commander_by"], [0, 0, 0, 0.5, 0.5])
        self.assertEqual(s["mana_spent"], [0, 1, 1.5, 2, 2.5])
        self.assertEqual(s["mana_unused"], [1, 1, 1.5, 1.5, 2])
        self.assertEqual(s["share_unused"], [1, 0.5, 0.5, 3 / 7, 4 / 9])
        self.assertEqual(s["could_respond"], [0, 0.5, 0.5, 0.5, 1])
        self.assertEqual(s["cast"]["Draw"], [0, 0, 0.5, 0, 1])  # cards a game, on each turn
        self.assertEqual(s["affordable_by"]["Fog"], [0, 0.5, 0.5, 0.5, 0.5])
        self.assertEqual(s["affordable_by"]["Ramp"], [0, 0.5, 0.5, 0.5, 0.5])

    def test_a_turn_is_over_the_games_that_finished_it(self):
        long = Result(first_hand=["Draw"] * 7, kept_hand=["Draw"] * 7, last_hand=["Fog"], lands_played=[1, 2, 2], lands_in_play=[1, 2, 3],
                      commander_turn=3, mana_spent=[1, 1, 3], mana_unused=[0, 1, 1], could_respond=[False, False, True],
                      casts=[["Ramp"], [], ["Commander"]], affordable=[{"Ramp"}, {"Draw"}, set()])
        s = summarize([drawn_on_turn_2(), long], 3)
        self.assertEqual(s, {
            "games": 2, "games_by_turn": [2, 1, 1], "ended": {("drawn", "a loop that nobody can stop"): 1},
            "mana_spent": [0.5, 1, 3], "mana_unused": [1, 1, 1], "share_unused": [2 / 3, 0.5, 0.25], "could_respond": [0.5, 0, 1],
            "cast": {"Commander": [0, 0, 1], "Draw": [0, 0, 0], "Ramp": [1, 0, 0]},
            "affordable_by": {"Commander": [0, 0, 0], "Draw": [0, 1, 1], "Ramp": [1, 1, 1]},
            "lands_played": {2: 1}, "average_lands_played": [0.5, 2, 2], "average_lands_in_play": [0.5, 2, 3], "hit_every_drop": [0.5, 1, 0],
            "first_hand_lands": {0: 0.5, 7: 0.5}, "mulligans": {0: 0.5, 1: 0.5},
            "hands": {"first": {"Draw": (3.5, 0.5), "Land": (3.5, 0.5)}, "kept": {"Draw": (3.5, 0.5), "Land": (3, 0.5)}, "last": {"Fog": (1, 1)}},
            "last_hand_size": 1, "still_in": [1, 1, 1], "commander_by": [0, 0, 1]})

    def test_no_game_got_that_far(self):
        s = summarize([drawn_on_turn_2()] * 2, 3)
        self.assertEqual((s["games_by_turn"], s["lands_played"], s["last_hand_size"], s["hands"]["last"]), ([2, 0, 0], {}, None, {}))
        for name in ("mana_spent", "share_unused", "average_lands_played", "hit_every_drop", "still_in", "commander_by"):
            self.assertEqual(s[name][1:], [None, None], name)
        self.assertEqual((s["cast"]["Ramp"], s["affordable_by"]["Ramp"]), ([1, None, None], [1, None, None]))

    def test_exact_share_of_opening_hands(self):
        self.assertAlmostEqual(sum(exact_share(36, 99, 7, n) for n in range(8)), 1)
        self.assertAlmostEqual(exact_share(1, 2, 1, 1), 0.5)


class CommandTest(unittest.TestCase):
    def test_typical_turn(self):
        self.assertEqual(typical_turn([0, 0.5, 0.25, 0.25]), 2)
        self.assertIsNone(typical_turn([0, 0, 0.001]))  # too few to say
        self.assertEqual(typical_turn([0, 0.5, None]), 2)
        self.assertIsNone(typical_turn([None, None]))

    def test_the_report_is_printed(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main([str(PATH), "--games", "4", "--workers", "1", "--keep", "3", "5"])
        for text in ("apology tour deck", "within about 49.0 points", "Lands played by the end of turn 5", "Boardwipes", "Ms. Bumbleflower", "3 to 5 lands", "Mana unused", "Cards cast on each turn", "held"):
            self.assertIn(text, out.getvalue())

    def lines(self, *results, bots=False, turns=3):
        return list(show(short_deck(), summarize(results, turns), turns, (2, 5), bots))

    def test_what_is_said_of_games_that_ended_early(self):
        short, long = drawn_on_turn_2(), drawn_on_turn_2(ended=None, last_hand=["Land"])
        for name in ("lands_played", "lands_in_play", "mana_spent", "mana_unused", "could_respond", "casts", "affordable"):
            setattr(long, name, getattr(long, name) * 3)
        lines = self.lines(short, long, short)
        start = lines.index("\nEnded before the end of turn 3: 2 of 3 games")
        self.assertEqual(lines[start + 1:start + 4], [
            "      2  drawn: a loop that nobody can stop",
            "Figures for a turn leave out every game that ended before or during that turn.",
            "Opening hands and mulligans are from all games."])
        self.assertIn("Games counted                  3       1       1", lines)
        won = drawn_on_turn_2(ended="won", reason="everyone else lost")
        games.fill(won, 3)
        lines = self.lines(short, long, short, won, bots=True)
        self.assertIn("By the end of turn 3: 1 won, 0 lost, 2 drawn and 1 still going.", lines)
        self.assertIn("Win rate: 25.0% of all games played, with drawn games and those still going included.", lines)
        self.assertIn("Still in the game         100.0%  100.0%  100.0%", lines)
        self.assertIn("Games counted                  4       2       2", lines)

    def test_nothing_is_said_if_no_game_ended_early(self):
        text = "\n".join(self.lines(drawn_on_turn_2(ended=None), turns=1, bots=True))
        for words in ("Ended before", "Win rate", "Games counted"):
            self.assertNotIn(words, text)

    def test_the_report_of_drawn_games(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "deck.json"
            path.write_text(json.dumps(short_deck(LOOP)), encoding="utf-8")
            for bots in ([], ["--bots"]):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    main([str(path), "--games", "3", "--workers", "1", *bots])
                lines = out.getvalue().splitlines()
                self.assertIn("      3  drawn: a loop that nobody can stop", lines)
                self.assertIn("Games counted                  3       3       0       0       0", lines)
                self.assertIn("Mana spent                  0.00    0.00       -       -       -", lines)
                self.assertIn("Average cards in hand at the end of turn 5: -", lines)
                self.assertEqual("Win rate: 0.0% of all games played, with drawn games and those still going included." in lines, bool(bots))


if __name__ == "__main__":
    unittest.main()
