"""Decks that play each other in every pod, over and over: whose turn it is to play, the leaderboard, and what is kept of the games."""
import contextlib
import io
import tempfile
import unittest
import zlib
from collections import Counter
from itertools import combinations, islice
from pathlib import Path

from magic3.server.games import Games, Recording, play_all
from magic3.server.league import League
from tests.test_engine import deck


class LeagueCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.now = Path(folder.name), 0

    def league(self, *keys, size=4):
        return League({key: deck() for key in keys or "abcdef"}, self.folder / "results.jsonl", size)

    def seats(self, league, count):
        return [tuple(seats) for _, seats in islice(iter(league.next, None), count)]


class ScheduleTest(LeagueCase):
    def test_every_pod_plays_before_any_plays_again(self):
        pods = [frozenset(seats) for seats in self.seats(self.league(), 30)]
        self.assertEqual(set(pods[:15]), set(map(frozenset, combinations("abcdef", 4))))
        self.assertEqual(pods[15:], pods[:15])

    def test_every_deck_sits_in_every_seat_of_every_pod(self):
        counts = Counter((frozenset(seats), n, key) for seats in self.seats(self.league(), 60) for n, key in enumerate(seats))
        self.assertEqual((len(counts), set(counts.values())), (15 * 4 * 4, {1}))

    def test_in_time_every_order_of_play_comes_up_once(self):
        self.assertEqual(len(set(self.seats(self.league(), 360))), 360)

    def test_seeds_are_never_used_twice(self):
        league = self.league()
        self.assertEqual(len({league.next()[0] for _ in range(50)}), 50)

    def test_it_goes_on_where_it_stopped(self):
        league = self.league()
        first, second, third = (league.next() for _ in range(3))
        league.note(*first, winner=0, cycle=9)
        league.note(*third, winner=0, cycle=9)
        again = self.league()
        self.assertEqual(again.next(), second)  # it was not over
        self.assertNotIn(again.next(), (first, second, third))

    def test_four_decks_make_one_pod(self):
        self.assertEqual(set(map(frozenset, self.seats(self.league(*"abcd"), 5))), {frozenset("abcd")})


class LeaderboardTest(LeagueCase):
    def standings(self, league):
        return {row["deck"]: row for row in league.about()["standings"]}

    def test_the_best_share_of_wins_comes_first(self):
        league = self.league()
        for seed, (seats, winner) in enumerate([("abcd", 1), ("abce", 1), ("abcf", 0), ("cdef", 3)]):
            league.note(seed, list(seats), winner=winner, cycle=10 + seed)
        rows = league.about()["standings"]
        self.assertEqual([row["deck"] for row in rows[:3]], ["b", "f", "a"])
        self.assertEqual({k: rows[0][k] for k in ("games", "wins", "cycle")}, {"games": 3, "wins": 2, "cycle": 10.5})
        self.assertAlmostEqual(rows[0]["rate"], 2 / 3)
        self.assertTrue(0 < rows[0]["low"] < 2 / 3 < rows[0]["high"] < 1)

    def test_a_deck_that_hasnt_played_is_last_and_has_no_rate(self):
        league = self.league()
        league.note(1, list("abcd"), winner=0, cycle=9)
        self.assertIsNone(self.standings(league)["f"]["rate"])
        self.assertEqual({row["deck"] for row in league.about()["standings"][-2:]}, {"e", "f"})

    def test_a_draw_is_a_game_without_a_winner(self):
        league = self.league()
        league.note(1, list("abcd"), winner=None, cycle=9)
        self.assertEqual((self.standings(league)["a"]["games"], self.standings(league)["a"]["wins"], league.about()["draws"]), (1, 0, 1))

    def test_a_game_that_broke_down_or_never_ended_counts_for_nobody(self):
        league = self.league()
        league.note(1, list("abcd"), winner=None, cycle=9, unfinished=True)
        self.assertEqual((self.standings(league)["a"]["games"], league.about()["games"], league.about()["unfinished"]), (0, 0, 1))

    def test_each_pod_has_its_own_count(self):
        league = self.league()
        league.note(1, list("abcd"), winner=0, cycle=9)
        league.note(2, list("bcda"), winner=3, cycle=9)
        pods = league.about()["pods"]
        self.assertEqual(len(pods), 15)
        self.assertEqual(pods[0], {"games": 2, "wins": {"a": 2, "b": 0, "c": 0, "d": 0}})

    def test_it_is_kept_for_next_time_and_a_broken_line_is_passed_over(self):
        self.league().note(1, list("abcd"), winner=2, cycle=9)
        with open(self.folder / "results.jsonl", "a", encoding="utf-8") as file:
            file.write('{"seed": 2, "de')
        with contextlib.redirect_stdout(io.StringIO()):
            self.league().note(3, list("abcd"), winner=2, cycle=9)
            self.assertEqual(self.standings(self.league())["c"]["wins"], 2)

    def test_results_of_other_decks_dont_count(self):
        self.league("a", "b", "c", "z").note(1, list("abcz"), winner=0, cycle=9)
        self.assertEqual(self.league().about()["games"], 0)


class NonstopTest(LeagueCase):
    def recording(self, seed, odd=0, spare=True):
        game = Recording(["Ann", "Bob"], seed, clock=lambda: self.now, spare=spare)
        game.tell("frame", 1, {"cycle": 5, "active": 0, "players": []}, zlib.compress(b'{"lines": [%d]}' % seed))
        if odd:
            game.tell("odd", odd, "Something")
        game.tell("over", "Ann wins.", False, 0)
        return game

    def seeds(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return sorted(game["seed"] for game in Games([], self.folder).about()["games"])

    def test_only_the_oddest_are_kept(self):
        games = Games([], self.folder, most=2)
        for seed, odd in ((1, 2), (2, 5), (3, 3), (4, 1)):
            games.add(self.recording(seed, odd))
            games.settle()
        self.assertEqual(self.seeds(), [2, 3])
        self.assertEqual(sorted(game["seed"] for game in games.about()["games"]), [2, 3])

    def test_replays_saved_in_another_way_are_never_deleted(self):
        Games([self.recording(seed, 1, spare=False) for seed in (1, 2, 3)], self.folder).settle()
        games = Games([], self.folder, most=1)
        for seed in (4, 5):
            games.add(self.recording(seed, seed))
            games.settle()
        self.assertEqual(self.seeds(), [1, 2, 3, 5])

    def test_one_that_someone_is_watching_stays(self):
        games = Games([], self.folder, most=1)
        games.add(self.recording(1, 1))
        games.settle()
        next(iter(games.all.values())).part(0, 1)
        games.add(self.recording(2, 5))
        games.settle()
        self.assertEqual(self.seeds(), [1, 2])

    def test_a_game_that_takes_too_long_is_stopped_and_the_next_is_played(self):
        league = self.league(*"ab", size=2)
        games = Games([], self.folder, league=league)
        with play_all(games, [], "uncastable", 1) as play:
            slow, next_one = (games.add(Recording(["Ann", "Bob"], seed, seats=seats)) for seed, seats in (league.next(), league.next()))
            play.start(slow, [deck()] * 2, limit=0.05)
            play.start(next_one, [deck()] * 2)
            play.until(lambda: next_one.over, 60)
        self.assertIn("Stopped after", slow.over)
        self.assertEqual((league.about()["games"], league.about()["unfinished"]), (1, 1))
        self.assertEqual(games.about()["league"]["games"], 1)
        self.assertIs(next_one.unfinished, False)

    def test_one_cut_short_when_the_server_stops_isnt_saved_as_it_will_be_played_again(self):
        game = Recording(["Ann", "Bob"], 1, spare=True)
        game.tell("frame", 1, {"cycle": 5, "active": 0, "players": []}, zlib.compress(b"{}"))
        game.tell("odd", 5, "Something")
        Games([game], self.folder).stop()
        self.assertEqual(self.seeds(), [])

    def test_a_game_that_cant_be_played_is_noted_too(self):
        league = self.league(*"ab", size=2)
        games = Games([], self.folder, league=league)
        with play_all(games, [], "uncastable", 1) as play:
            seed, seats = league.next()
            game = games.add(Recording(["Ann", "Bob"], seed, seats=seats))
            play.start(game, [{}] * 2)
            play.until(lambda: game.over, 60)
        self.assertTrue(game.failed)
        self.assertEqual(league.about()["unfinished"], 1)


if __name__ == "__main__":
    unittest.main()
