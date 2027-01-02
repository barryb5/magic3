"""Watching a game that only bots play: what a watcher is told, and the web page's server."""
import contextlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from magic3.engine import combat
from magic3.server.messages import Events, GameOver, Snapshot, decode, encode
from magic3.server.table import Local, Table
from magic3.server.views import WATCHER, Views
from magic3.server.web import WebServer, pictures, token_pictures
from magic3.server.games import Games, Narrator, Packer, Recorder, Recording, Spotter, play_all, unpack
from tests.test_engine import card, deck, run
from tests.test_text_keywords import Keywords


def bots_only(turns=6, seed=3):
    table = Table([deck()] * 4, seed, bots=4)
    table.watcher = Local(table)
    table.watch(table.watcher)
    while table.step() and table.game.state.turn < turns:
        pass
    return table


class WatcherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = bots_only()
        cls.heard = cls.table.watcher.hear()

    def test_a_picture_of_the_table_follows_whatever_happens(self):
        kinds = [type(message) for message in self.heard]
        self.assertGreater(kinds.count(Events), 20)
        for before, after in zip(kinds, kinds[1:]):
            if before is Events:
                self.assertIs(after, Snapshot)

    def test_every_hand_is_shown(self):
        view = next(message.view for message in self.heard if isinstance(message, Snapshot) and message.view["turn"] > 2)
        self.assertEqual([len(hand) for hand in view["hands"]], [player["hand"] for player in view["players"]])
        self.assertTrue(all("name" in card for hand in view["hands"] for card in hand))
        self.assertIsNone(view["you"])

    def test_draws_are_named(self):
        draws = [e for message in self.heard if isinstance(message, Events) for e in message.events if e["action"] == "draw-card"]
        self.assertTrue(draws and all(draw["object"].get("name") for draw in draws))

    def test_libraries_stay_hidden(self):
        for obj in map(self.table.game.state.objects.get, self.table.game.state.library(0)):
            self.assertFalse(self.table.views.may_see(WATCHER, obj))

    def test_nobody_watches_a_game_with_a_person_in_it(self):
        table = Table([deck()] * 4, 3, bots=3)
        with self.assertRaises(ValueError):
            table.watch(Local(table))

    def test_players_are_not_shown_the_hands(self):
        self.assertNotIn("hands", self.table.views.snapshot(0))

    def test_the_end_is_told(self):
        table = bots_only(turns=1)
        table.watcher.hear()
        table.report = lambda: None
        table._break_down()
        self.assertEqual([type(message) for message in table.watcher.hear()], [GameOver])


class RecorderTest(unittest.TestCase):
    def test_it_tells_the_same_as_from_lines_of_json(self):
        """It is given the messages themselves, and nothing in them may be something that JSON would change."""
        told, again = [], []
        table = Table([deck()] * 4, 3, bots=4)
        recorder = Recorder(table, ["Ann", "Bob", "Cat", "Dan"], lambda *about: told.append(about))
        other = Recorder(Table([deck()] * 4, 3, bots=4), recorder.names, lambda *about: again.append(about))

        class Both:
            def take(self, message):
                copy = decode(encode(message))
                test.assertEqual(copy, message)
                recorder.take(message)
                other.take(copy)
        test, table.watcher = self, Both()
        while table.step() and table.game.state.turn < 6:
            pass
        table.report = lambda: None
        table._break_down()
        self.assertGreater(len(told), 20)
        self.assertEqual(told, again)
        self.assertEqual(told[-1][0], "over")


class PackerTest(unittest.TestCase):
    """A packed frame has only the cards that changed, and becomes the same JSON again."""

    def view(self, *battlefield, hands=((), ()), graveyard=()):
        return {"turn": 1, "players": [{"id": 0, "command": [], "graveyard": [*graveyard], "life": 40}], "hands": [[*hand] for hand in hands],
                "exile": [], "phased_out": [], "battlefield": [*battlefield], "stack": [{"id": 9, "name": "A \\u0000 \u00e9\n"}]}

    def check(self, *views):
        packer, whole = Packer(), [json.dumps({"lines": [f"{n}, \"12.0\""], "view": view}).encode() for n, view in enumerate(views)]
        packed = [packer.pack([f"{n}, \"12.0\""], view) for n, view in enumerate(views)]
        self.assertEqual(unpack(packed), whole)
        for start in range(len(views) + 1):  # each part can be had without the others
            self.assertEqual(unpack(packed, start, 2), whole[start:start + 2])
        return [zlib.decompress(frame).count(b"\n") - 1 for frame in packed]  # how many cards each has

    def test_a_card_is_sent_again_only_when_it_changes(self):
        bear, tapped, elf = {"id": 1, "tapped": False}, {"id": 1, "tapped": True}, {"id": 2, "name": "Elf"}
        self.assertEqual(self.check(self.view(bear), self.view(bear, elf), self.view({**bear}, elf), self.view(tapped, elf), self.view(elf, bear),
                                    self.view(), self.view(elf, graveyard=[bear]), self.view(hands=[[elf], [bear]])), [1, 1, 0, 1, 1, 0, 2, 0])

    def test_what_python_finds_equal_may_be_different_json(self):
        self.assertEqual(self.check(self.view({"id": 1, "n": 1}), self.view({"id": 1, "n": True}),
                                    self.view({"id": 1, "counters": {"a": 1, "b": 1}}), self.view({"id": 1, "counters": {"b": 1, "a": 1}})), [1] * 4)

    def test_a_recorded_game_is_what_its_watcher_saw(self):
        table, recording, seen = Table([deck()] * 4, 3, bots=4), Recording(["Ann", "Bob", "Cat", "Dan"], 3), []
        recorder = Recorder(table, recording.names, recording.tell)

        class Both:
            def take(self, message):
                recorder.take(message)
                if isinstance(message, Snapshot):
                    seen.append(json.dumps(message.view))
                    live = json.loads(recording.part(len(seen) - 1, 1))["frames"]  # while it is played
                    test.assertEqual([json.dumps(frame["view"]) for frame in live], seen[-1:])
        test, table.watcher = self, Both()
        while table.step() and table.game.state.turn < 6:
            pass
        with tempfile.TemporaryDirectory() as folder:
            before = [recording.part(start, 50) for start in range(0, len(seen), 50)]
            recording.save(Path(folder))
            self.assertEqual([Recording.load(recording.path).part(start, 50) for start in range(0, len(seen), 50)], before)
        self.assertEqual([json.dumps(frame["view"]) for part in before for frame in json.loads(part)["frames"]], seen)


class ArrivalTest(Keywords):
    """Rule 302.6. A creature that just arrived says so, and where its haste comes from if it has any."""

    def fetched(self, *others):
        """A creature that a spell like Natural Order put onto the battlefield, as the page shows it, and whether it may attack."""
        text = "Search your library for a creature card, put it onto the battlefield, then shuffle."
        self.new_game(order=card("Order", "Sorcery", "{G}", text), **{f"tester-{n}": card(f"Tester {n}", "Enchantment", "{1}", line)
                                                                      for n, line in enumerate(others, 1)})
        for n, line in enumerate(others, 1):
            self.put(f"tester-{n}", player=1)
        self.put("bear", zone="library")
        views = Views(self.game)
        self.game.state.active, self.game.state.step = 0, "main-1"
        self.put("order", zone="hand")
        self.pool("G")
        run(self.game.priority(), "Order", *["Pass"] * 2, "Bear", *["Pass"] * 2)
        self.game.nap()
        bear = next(p for p in views.snapshot(0)["battlefield"] if p["name"] == "Bear")
        self.game.state.step = "declare-attackers"
        try:
            asked = next(combat.declare_attackers(self.game))
        except StopIteration:
            asked = None
        return bear, bool(asked and any("Bear" in option.label for option in asked.options))

    def test_302_6_it_cant_attack_yet(self):
        bear, attacks = self.fetched()
        self.assertTrue(bear["sick"])
        self.assertEqual((attacks, bear.get("haste_from")), (False, None))

    def test_702_10b_haste_from_an_opponents_enchantment(self):
        bear, attacks = self.fetched("All creatures have haste.", "All creatures have trample.")
        self.assertEqual((attacks, bear["haste_from"]), (True, ["Tester 1"]))


class SpellHasteTest(Keywords):
    def test_702_10b_haste_from_a_spell_that_is_gone(self):
        self.new_game(spell=card("Rush", "Instant", "{G}", "Target creature gains haste until end of turn."))
        self.put("bear").ready = False
        self.put("spell", zone="hand")
        self.pool("G")
        self.game.state.active, self.game.state.step = 0, "main-1"
        views = Views(self.game)
        run(self.game.priority(), "Rush", "Bear", *["Pass"] * 4)
        self.game.nap()
        bear = next(p for p in views.snapshot(0)["battlefield"] if p["name"] == "Bear")
        self.assertIn("haste", bear["keywords"])
        self.assertNotIn("haste_from", bear)


class NarratorTest(unittest.TestCase):
    def test_an_event_may_have_no_player(self):
        event = {"action": "tap", "turn": 1, "step": "main-1", "object": {"id": 4, "name": "Bear"}}
        said = Narrator(["Ann", "Bob"]).lines([{**event, "action": "destroy"}, event])
        self.assertEqual(said, ["Bear #4 is destroyed."])


class PicturesTest(unittest.TestCase):
    def of(self, layout, *faces):
        card = {"scryfallId": "ab12", "name": " // ".join(faces), "layout": layout, "faces": [{"name": name} for name in faces]}
        return pictures([{"cards": {"x": card}}])

    def test_a_card_has_one(self):
        self.assertEqual(self.of("normal", "Bear"), {"Bear": "https://cards.scryfall.io/{size}/front/a/b/ab12.jpg"})

    def test_only_a_card_with_two_sides_has_a_back(self):
        back = "https://cards.scryfall.io/{size}/back/a/b/ab12.jpg"
        for layout in ("transform", "modal_dfc"):
            self.assertEqual(self.of(layout, "Man", "Wolf")["Wolf"], back)
        split = self.of("split", "Fire", "Ice")
        self.assertEqual(len(set(split.values())), 1)
        self.assertEqual(set(split), {"Fire", "Ice", "Fire // Ice"})

    def test_tokens_have_theirs(self):
        token = {"name": "Bird", "scryfallId": "ab12", "side": "back", "colors": ["U"], "power": "1", "toughness": "1"}
        self.assertEqual(token_pictures([{"tokens": [token]}, {}, {"tokens": [token]}]), [
            {"name": "Bird", "colors": ["U"], "size": "1/1", "picture": "https://cards.scryfall.io/{size}/back/a/b/ab12.jpg"}])

    def test_a_made_up_card_has_none(self):
        self.assertEqual(pictures([deck()]), {})


def seen(life=40, library=60, lost=False, cycle=3, turns=3, power=2):
    """What a watcher sees of a table where only the first of two players changes."""
    other = {"id": 1, "life": 40, "library": 60, "lost": False}
    return {"cycle": cycle, "turn": 6, "turns": [turns, 3], "active": 0, "players": [{"id": 0, "life": life, "library": library, "lost": lost}, other],
            "battlefield": [{"name": "Bear", "power": power, "toughness": 2, "controller": 0}]}


class SpotterTest(unittest.TestCase):
    def spots(self, *steps):
        spotter = Spotter(["Ann", "Bob"])
        return [text for events, view in steps for _, text in spotter.look(events, view)]

    def test_nothing_odd(self):
        self.assertEqual(self.spots(([], seen()), ([], seen(life=30, library=59))), [])

    def test_a_library_that_is_drawn_out(self):
        draw = {"action": "draw-card", "player": 0}
        self.assertEqual(self.spots(([], seen(library=2)), ([draw], seen(library=0)), ([], seen(library=0))), ["Ann drew the last card of their library"])

    def test_a_library_that_is_emptied_in_another_way(self):
        self.assertEqual(self.spots(([], seen(library=2)), ([{"action": "draw-card", "player": 1}], seen(library=0))), ["Ann has no library left"])

    def test_a_player_who_lost_has_no_library_and_that_is_normal(self):
        self.assertEqual(self.spots(([], seen()), ([], seen(library=0, lost=True))), [])

    def test_ways_to_lose_and_win(self):
        lost = {"action": "lose-game", "player": 0, "reason": "drew from an empty library"}
        self.assertEqual(self.spots(([lost], seen())), ["Ann lost by drawing from an empty library"])
        self.assertEqual(self.spots(([{**lost, "reason": "0 life"}], seen())), [])
        self.assertEqual(self.spots(([{"action": "win-game", "player": 1}], seen())), ["Bob won with a card that says so"])

    def test_big_numbers_are_told_once(self):
        self.assertEqual(self.spots(*[([], seen(life=100, power=50))] * 2), ["Ann reached 100 life", "Bear reached 50 power"])

    def test_an_extra_turn_is_ordinary(self):
        self.assertEqual(self.spots(([{"action": "extra-turn", "player": 0}], seen())), [])


class GamesTest(unittest.TestCase):
    """What the first page lists."""

    def games(self, *cycles, over="Ann wins."):
        self.now = 0
        games = Games([Recording(["Ann", "Bob"], seed, clock=lambda: self.now) for seed in range(len(cycles))])
        for game, count in zip(games.all.values(), cycles):
            game.tell("frame", 1, {"cycle": count, "active": 0, "players": []}, zlib.compress(b'{"lines": []}'))
            if over:
                game.tell("over", over, False)
        return games

    def order(self, games):
        return [game["seed"] for game in games.about()["games"]]

    def test_odd_games_come_first(self):
        games = self.games(10, 10, 10)
        games.all["2"].tell("odd", 5, "Ann drew the last card of their library")
        listed = games.about()["games"]
        self.assertEqual([game["seed"] for game in listed], [2, 0, 1])
        self.assertEqual(listed[0]["odd"], [{"text": "Ann drew the last card of their library", "frame": 0}])

    def test_unusually_long_is_half_as_long_again_as_most(self):
        games = self.games(10, 10, 10, 14, 15)
        self.assertEqual(self.order(games), [4, 0, 1, 2, 3])
        self.assertEqual(games.about()["games"][0]["odd"][0]["text"], "Long: 15 turn cycles, when 10 is typical")

    def test_a_few_games_dont_say_what_is_usual(self):
        self.assertFalse(any(game["odd"] for game in self.games(5, 30).about()["games"]))

    def test_a_game_that_stands_still(self):
        games = self.games(10, over=None)
        self.now = 50
        self.assertEqual(games.about()["games"][0]["odd"], [])
        self.now = 200
        self.assertEqual(games.about()["games"][0]["odd"][0]["text"], "Stuck? Nothing has happened for 3 minutes")

    def test_a_draw_and_a_failure(self):
        self.assertTrue(self.games(10, over="The game is a draw.").about()["games"][0]["odd"] == [])  # the recorder says so instead
        games = self.games(10, 10, over=None)
        games.all["0"].tell("over", "The server hit an error.", True)
        self.assertEqual(games.about()["games"][0]["state"], "failed")

    def test_one_that_hasnt_begun(self):
        self.assertEqual(Games([Recording(["Ann"], 1)]).about()["games"][0]["state"], "waiting")

    def test_games_are_played_in_other_processes(self):
        games = Games([Recording(["Ann", "Bob"], seed) for seed in (3, 4)])
        with play_all(games, [deck()] * 2, "uncastable", 2) as playing:
            playing.until(lambda: all(game.frames for game in games.all.values()), 60)
        self.assertTrue(all(game.frames and game.last["cycle"] >= 1 for game in games.all.values()))


class ReplayTest(unittest.TestCase):
    """Odd games are saved, and the others are forgotten."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.now = Path(folder.name) / "replays", 0

    def play(self, *cycles, odd=(), games=None):
        games = games or Games([Recording(["Ann", "Bob"], seed, {"cards": {"Bear": "a"}, "tokens": []}, lambda: self.now)
                                for seed in range(len(cycles))], self.folder)
        for (id, game), count in zip([one for one in games.all.items() if not one[1].path], cycles):
            for n in range(3):
                game.tell("frame", n + 1, {"cycle": count, "active": 0, "players": []}, zlib.compress(json.dumps({"lines": [f"{id} {n}"]}).encode()))
            if game.seed in odd:
                game.tell("odd", 5, "Ann drew the last card of their library")
            game.tell("over", "Ann wins.", False)
            games.settle()
        return games

    def files(self):
        return sorted(path.name.split("-")[1] for path in self.folder.glob("*")) if self.folder.exists() else []

    def seeds(self, games):
        return sorted(game["seed"] for game in games.about()["games"])

    def test_only_odd_games_are_kept(self):
        games = self.play(10, 10, 10, 10, 10, odd=[1])
        self.assertEqual((self.files(), self.seeds(games), games.about()["ordinary"]), (["1"], [1], 4))

    def test_a_long_game_is_kept_though_it_ended_before_others_showed_what_is_usual(self):
        games = self.play(20, 10, 10, 10, 10)
        self.assertEqual((self.files(), self.seeds(games)), (["0"], [0]))
        self.assertIn("Long: 20", games.about()["games"][0]["odd"][0]["text"])

    def test_with_few_games_the_ordinary_ones_go_once_all_are_over(self):
        self.assertEqual(self.seeds(self.play(10, 10)), [])

    def test_a_replay_is_played_from_its_file(self):
        before = self.play(10, 10, odd=[1])
        after = Games([], self.folder)
        saved, = after.about()["games"]
        self.assertEqual((saved["seed"], saved["state"], saved["over"], saved["cycle"], saved["replay"]), (1, "over", "Ann wins.", 10, True))
        self.assertEqual(saved["odd"], [{"text": "Ann drew the last card of their library", "frame": 2}])
        game = after.all[saved["game"]]
        self.assertEqual(json.loads(game.part(1, 5)), json.loads(before.all["1"].part(1, 5)))
        self.assertEqual([frame["lines"] for frame in json.loads(game.part(1, 5))["frames"]], [["1 1"], ["1 2"]])
        self.assertEqual(game.pictures["cards"], {"Bear": "a"})

    def test_the_same_game_is_saved_once(self):
        self.play(10, 10, odd=[1])
        again = self.play(10, 10, odd=[1])
        self.assertEqual((self.files(), len(Games([], self.folder).all)), (["1"], 1))
        self.assertEqual(self.seeds(Games([Recording(["Ann"], 5)], self.folder)), [1, 5])
        self.assertTrue(again)

    def test_someone_watching_an_ordinary_game_can_finish(self):
        games = self.play(10, 10)
        game = Recording(["Ann"], 9, clock=lambda: self.now)
        games.all["9"] = game
        game.part(0, 1)
        self.play(10, games=games)
        self.assertEqual((self.seeds(games), "9" in games.all), ([], True))
        self.now = 3600
        games.settle()
        self.assertNotIn("9", games.all)

    def test_a_spoiled_file_is_passed_over(self):
        self.play(10, 10, odd=[1])
        for name, content in (("seed-7-x.replay.xz", b"nonsense"), ("seed-8-x.replay.xz", b"")):
            (self.folder / name).write_bytes(content)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(self.seeds(Games([], self.folder)), [1])
        self.assertEqual(said.getvalue().count("can't be replayed"), 2)

    def test_an_odd_game_that_is_cut_short_is_saved_too(self):
        games = Games([Recording(["Ann"], seed) for seed in (1, 2)], self.folder)
        for game in games.all.values():
            game.tell("frame", 1, {"cycle": 1, "active": 0, "players": []}, zlib.compress(b"{}"))
        games.all["1"].tell("odd", 5, "Something")
        games.stop()
        self.assertEqual(self.files(), ["1"])
        self.assertEqual(Games([], self.folder).about()["games"][0]["over"], "Stopped before the end.")


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = Table([deck()] * 4, 3, bots=4)
        cls.recorder = Recording(["Ann", "Bob", "Cat", "Dan"], 2, {"cards": {"Bear": "https://example.test/{size}/bear.jpg"}, "tokens": []})
        Recorder(cls.table, cls.recorder.names, cls.recorder.tell)
        while cls.table.step() and cls.table.game.state.turn < 5:
            pass
        cls.server = WebServer(Games([Recording(["Eve"], 1), cls.recorder]), port=0)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.server.port}{path}", timeout=10) as reply:
            return reply.headers["Content-Type"], reply.read().decode("utf-8")

    def frames(self, path):
        return json.loads(self.get(path)[1])

    def test_the_page(self):
        for path in ("/", "/watch?game=2", "/watch?game=2&at=5"):
            kind, page = self.get(path)
            self.assertIn("text/html", kind)
            self.assertIn("<title>", page)

    def test_the_list_of_games(self):
        listed = {game["game"]: game for game in self.frames("/games")["games"]}
        self.assertEqual((listed["1"]["state"], listed["2"]["state"]), ("waiting", "playing"))
        self.assertEqual([p["name"] for p in listed["2"]["players"]], ["Ann", "Bob", "Cat", "Dan"])
        self.assertEqual(sum(p["turns"] for p in listed["2"]["players"]), 5)

    def test_frames_come_in_order_from_any_place(self):
        first, rest = self.frames("/frames?game=2&from=0&count=5"), self.frames("/frames?game=2&from=3&count=5")
        self.assertEqual((len(first["frames"]), first["frames"][3:]), (5, rest["frames"][:2]))
        self.assertEqual(first["total"], len(self.recorder.frames))
        self.assertEqual(first["players"], ["Ann", "Bob", "Cat", "Dan"])

    def test_past_the_end_there_are_none_yet(self):
        self.assertEqual(self.frames("/frames?game=2&from=99999&count=5")["frames"], [])

    def test_what_happened_is_in_words_with_the_players_names(self):
        total = len(self.recorder.frames)
        lines = [line for start in range(0, total, 50) for frame in self.frames(f"/frames?game=2&from={start}&count=50")["frames"] for line in frame["lines"]]
        self.assertTrue(any(line.startswith("Ann draws") for line in lines), lines[:20])
        self.assertFalse([line for line in lines if "player 0" in line.lower()])

    def test_where_each_turn_starts(self):
        for turn, frame in self.frames("/frames?game=2&from=0&count=1")["turns"]:
            self.assertEqual(self.frames(f"/frames?game=2&from={frame}&count=1")["frames"][0]["view"]["turn"], turn)

    def test_the_pictures(self):
        self.assertEqual(self.frames("/pictures?game=2"), {"cards": {"Bear": "https://example.test/{size}/bear.jpg"}, "tokens": []})

    def test_nonsense_is_refused(self):
        for path, status in (("/frames?game=2&from=x", 400), ("/frames?game=2&from=-1&count=5", 400), ("/frames?from=0&count=5", 404), ("/pictures", 404), ("/frames?game=../CLAUDE.md&from=0&count=5", 404),
                             ("/frames?game=0&from=0&count=5", 404), ("/frames?game=3&from=0&count=5", 404), ("/../CLAUDE.md", 404), ("/nothing", 404)):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.get(path)
            self.assertEqual(caught.exception.code, status, path)


if __name__ == "__main__":
    unittest.main()
