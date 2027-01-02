"""Decks that play each other in every pod, over and over: whose turn it is to play, the leaderboard, and what is kept of the games."""
import contextlib
import io
import json
import re
import tempfile
import unittest
import zlib
from collections import Counter
from itertools import combinations, islice
from pathlib import Path
from unittest import mock

from magic3.brackets import BracketError
from magic3.engine import game
from magic3.server.games import Games, Recorder, Recording, play_all
from magic3.server.league import League
from magic3.server.table import Table
from tests.test_engine import deck


class LeagueCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.now = Path(folder.name), 0

    def league(self, *keys, size=4):
        return self.rated({key: 3 for key in keys or "abcdef"}, size)

    def rated(self, brackets, size=4):
        """A league of decks with these brackets. What it prints is in `self.said`."""
        with contextlib.redirect_stdout(io.StringIO()) as said:
            league = League({key: {**deck(), "bracket": bracket} for key, bracket in brackets.items()}, self.folder / "results.jsonl", size)
        self.said = said.getvalue()
        return league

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


class BracketTest(LeagueCase):
    """Two brackets that can play, and one that is a deck short."""
    BRACKETS = {**dict.fromkeys("abcde", 4), **dict.fromkeys("wxyz", 3), **dict.fromkeys("pqr", 2)}
    PODS = {*map(frozenset, combinations("abcde", 4)), frozenset("wxyz")}

    def write(self, *results):
        text = "".join(json.dumps({"seed": seed, "decks": list(seats), "winner": seats[0], "cycle": 9, "unfinished": False, "day": "2026-12-01"})
                       + "\n" for seed, seats in results)
        (self.folder / "results.jsonl").write_bytes(text.encode())

    def test_only_decks_of_one_bracket_meet_and_every_pod_plays_before_any_plays_again(self):
        pods = [frozenset(seats) for seats in self.seats(self.rated(self.BRACKETS), 12)]
        self.assertEqual((set(pods[:6]), set(pods[6:])), (self.PODS, self.PODS))

    def test_every_order_of_play_comes_up_once_in_each_bracket(self):
        self.assertEqual(len(set(self.seats(self.rated(self.BRACKETS), 6 * 24))), 6 * 24)

    def test_a_short_bracket_sits_out_but_is_listed(self):
        league = self.rated(self.BRACKETS)
        self.assertIn("Bracket 2 sits out, as a pod needs 4 decks and it has 3: p, q, r", self.said)
        self.assertEqual(self.said.count("sits out"), 1)
        about = league.about()
        self.assertEqual([(row["deck"], row["games"], row["rank"]) for row in about["standings"][:3]], [(key, 0, None) for key in "pqr"])
        self.assertEqual(about["short"], [2])

    def test_it_is_an_error_if_every_bracket_is_short(self):
        with self.assertRaisesRegex(BracketError, "bracket 2 has p, q, r; bracket 3 has w"):
            self.rated({**dict.fromkeys("pqr", 2), "w": 3})
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_decks_are_ranked_within_their_bracket(self):
        league = self.rated(self.BRACKETS)
        for seed, (seats, winner) in enumerate([("abcd", 1), ("abce", 1), ("wxyz", 2)], 1):
            league.note(seed, list(seats), winner=winner, cycle=9)
        rows = league.about()["standings"]
        self.assertEqual([row["bracket"] for row in rows], [2] * 3 + [3] * 4 + [4] * 5)
        self.assertEqual([(row["deck"], row["rank"]) for row in rows if row["wins"]], [("y", 1), ("b", 1)])
        self.assertEqual([row["rank"] for row in rows if row["bracket"] == 4], [1, 2, 3, 4, 5])

    def test_old_results_between_brackets_are_left_out_and_stay_in_the_file(self):
        self.write((1, "abwx"), (2, "abcd"), (3, "abcz"), (4, "abcG"), (5, "pqra"))
        before = (self.folder / "results.jsonl").read_bytes()
        league = self.rated(self.BRACKETS)
        self.assertRegex(self.said, "(?m)^4 results in .*results.jsonl aren't between 4 decks of one bracket")
        self.assertEqual(league.about()["games"], 1)
        self.assertEqual((self.folder / "results.jsonl").read_bytes(), before)
        self.assertIn("1 game since", (self.folder / "leaderboard.md").read_text(encoding="utf-8"))

    def test_left_out_results_take_no_pods_turn_but_their_seeds_arent_used_again(self):
        self.write((1, "abwx"), (2, "abcd"), (3, "abcz"))
        league = self.rated(self.BRACKETS)
        games = [league.next() for _ in range(5)]
        self.assertEqual([seed for seed, _ in games], [4, 5, 6, 7, 8])
        self.assertEqual({frozenset("abcd"), *(frozenset(seats) for _, seats in games)}, self.PODS)

    def test_a_deck_that_joins_catches_up_and_no_seed_is_used_again(self):
        before = self.rated(dict.fromkeys("abcd", 4))
        for _ in range(3):
            before.note(*before.next(), winner=0, cycle=9)
        games = list(islice(self.rated(dict.fromkeys("abcde", 4)).turns, 12))
        self.assertEqual([seed for seed, _ in games], list(range(4, 16)))
        self.assertEqual(set(Counter(frozenset(seats) for _, seats in games).values()), {3})
        self.assertNotIn(frozenset("abcd"), {frozenset(seats) for _, seats in games})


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

    def test_a_game_with_too_many_combats_in_a_turn_is_a_draw(self):
        league = self.league(*"ab", size=2)
        seed, seats = league.next()
        recording = Recording(["Ann", "Bob"], seed, seats=seats, spare=True)
        games = Games([recording], self.folder, league=league)
        table = Table([deck()] * 2, seed, bots=2)
        Recorder(table, recording.names, lambda *about: games.tell(str(seed), *about))
        with mock.patch.object(game, "STEPS", ["untap", "draw", *["begin-combat", "end-combat"] * 11, "cleanup"]):
            while table.step():
                pass
        self.assertEqual(recording.over, "The game is a draw (more than 10 combats in one turn).")
        self.assertEqual((recording.winner, recording.failed, recording.unfinished), (None, False, False))
        self.assertEqual((league.about()["games"], league.about()["draws"], league.about()["unfinished"]), (1, 1, 0))
        self.assertIs(league.results[0]["winner"], None)
        replay = Recording.load(recording.path)
        self.assertEqual((replay.over, replay.failed), (recording.over, False))
        self.assertIn("A draw: more than 10 combats in one turn", [text for _, text, _ in replay.odd])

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


class LeaderboardFileTest(LeagueCase):
    def setUp(self):
        super().setUp()
        self.path = self.folder / "leaderboard.md"

    def rows(self):
        """[bracket, rank, name, ...] for every deck, as the file has them."""
        found, bracket = [], None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## Bracket "):
                bracket = int(line.split()[-1])
            elif line.startswith("|") and not re.match(r"\| *(Rank|-)", line):
                found.append([bracket, *(cell.strip() for cell in line.strip("|").split("|"))])
        return found

    def check(self, league):
        def percent(share):
            return f"{int(100 * share + .5)}%"
        self.assertEqual(self.rows(), [[
            row["bracket"], str(row["rank"] or "–"), row["name"], row["style"] or "–", str(row["games"]), str(row["wins"]),
            "–" if row["rate"] is None else percent(row["rate"]), "–" if row["rate"] is None else f"{percent(row['low'])} to {percent(row['high'])}",
            "–" if row["cycle"] is None else f"Cycle {row['cycle']:.1f}"] for row in league.about()["standings"]])

    def test_it_has_the_pages_numbers_after_every_result(self):
        league = self.rated({**dict.fromkeys("abcd", 4), **dict.fromkeys("wxyz", 3), "p": 2})
        self.check(league)
        for seed, (seats, winner) in enumerate([("abcd", 1), ("wxyz", 3), ("bcda", 0), ("abcd", None)], 1):
            league.note(seed, list(seats), winner=winner, cycle=8 + seed)
            self.check(league)
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("4 games since", text)
        self.assertIn("1 drawn", text)
        self.assertRegex(text, r"Updated \d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
        self.assertRegex(text, "(?s)## Bracket 2\n.*Sits out.*## Bracket 3")

    def test_halves_are_rounded_up_as_the_page_does(self):
        league = self.league(*"abcd")
        for seed in range(1, 9):
            league.note(seed, list("abcd"), winner=(0, 1, 1, 1, 1)[seed - 1] if seed < 6 else None, cycle=(9, 10, 10, 10, 11)[min(seed, 5) - 1])
        shown = {row[2]: row for row in self.rows()}
        self.assertEqual(shown[league.names["a"]][6], "13%")  # 1 of 8
        self.assertEqual(shown[league.names["b"]][8], "Cycle 10.3")  # 10.25

    def test_it_is_made_again_from_the_results_at_the_start(self):
        self.league().note(1, list("abcd"), winner=0, cycle=9)
        for left in (None, "something else"):
            self.path.unlink() if left is None else self.path.write_text(left, encoding="utf-8")
            self.check(self.league())
            self.assertEqual(self.rows()[0][4:6], ["1", "1"])

    def test_if_it_cant_be_written_the_earlier_one_stays_and_the_result_is_kept(self):
        league = self.league()
        league.note(1, list("abcd"), winner=0, cycle=9)
        before = self.path.read_bytes()
        for broken in ("magic3.server.league.os.replace", "pathlib.Path.write_text"):
            with mock.patch(broken, side_effect=PermissionError("in use")), contextlib.redirect_stdout(io.StringIO()) as said:
                league.note(2, list("abce"), winner=0, cycle=9)
            self.assertIn("leaderboard", said.getvalue())
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual({path.name for path in self.folder.iterdir()}, {"results.jsonl", "leaderboard.md"})
        self.assertEqual(len((self.folder / "results.jsonl").read_text(encoding="utf-8").splitlines()), 3)
        league.note(3, list("abcf"), winner=0, cycle=9)
        self.check(league)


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
