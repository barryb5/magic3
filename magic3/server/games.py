"""Games that bots play for someone to watch: playing several at once, recording them, and noticing which are out of the ordinary.

Each game runs in a process of its own, as they would otherwise take turns on one processor. It sends its recording here as it goes.
Once a game is over it is saved if anything about it was odd, and forgotten if not. A saved one, a replay, is a file with a line of JSON
about the game and then one for each frame. It has all that the page needs, so nothing is played again to show it.
"""
import functools
import hashlib
import json
import lzma
import multiprocessing
import os
import queue
import statistics
import threading
import time
import zlib
from collections import deque
from pathlib import Path

from .. import client
from .messages import Events, GameOver, Snapshot
from .table import Table

MOST = 50  # frames in one reply
LONG, ENOUGH = 1.5, 4  # a game this many times as long as most is unusual, once this many are over
STUCK = 120  # seconds in which nothing happened
MANY_LIFE, MUCH_POWER = 100, 40
WATCHED = 600  # seconds after a page last asked for an ordinary game that it is forgotten
LIMIT = 1200  # seconds after which a game that is one of many is stopped
TASKS = 25  # games that a process plays before another takes its place, so that no memory it kept can add up
REPLAY, VERSION = ".replay.xz", 1
ZONES = {"command", "graveyard", "exile", "phased_out", "battlefield"}  # the lists of cards in a view, besides the hands
HERE = "\0"  # stands for a list of cards in a packed frame. No text has it


class Narrator(client.Client):
    """The text client's words for events, with names for the players."""

    def __init__(self, names):
        super().__init__(send=None)
        self.names = names

    def who(self, player):
        return "nobody" if player is None else self.names[player]

    def lines(self, events):
        found = [sentence for event in events if (sentence := self.sentence(event))]
        return [line[0].upper() + line[1:] for line in found]


class Spotter:
    """Notices what is out of the ordinary in a game, and says each thing once."""

    def __init__(self, names):
        self.names, self.told = names, set()
        self.libraries = {}  # player -> how many cards were in it before

    def look(self, events, view):
        """(how odd, what) for what this step brought."""
        return [(weight, text) for key, weight, text in self._all(events, view) if key not in self.told and not self.told.add(key)]

    def _all(self, events, view):
        drew = {event["player"] for event in events if event["action"] == "draw-card"}
        for p in view["players"]:
            id, name = p["id"], self.names[p["id"]]
            if p["library"] == 0 and self.libraries.get(id) and not p["lost"]:
                yield ("library", id), 5, f"{name} drew the last card of their library" if id in drew else f"{name} has no library left"
            self.libraries[id] = p["library"]
            if p["life"] >= MANY_LIFE:
                yield ("life", id), 2, f"{name} reached {p['life']} life"
        for event in events:
            name = self.names[event["player"]] if event.get("player") is not None else ""
            if event["action"] == "lose-game" and "library" in event["reason"]:
                yield ("decked", name), 3, f"{name} lost by drawing from an empty library"
            elif event["action"] == "win-game":
                yield "win", 3, f"{name} won with a card that says so"
            elif event["action"] == "draw-game":
                yield "draw", 4, f"A draw: {event['reason']}"
        big = max((c for c in view["battlefield"] if isinstance(c.get("power"), int)), key=lambda c: c["power"], default=None)
        if big and big["power"] >= MUCH_POWER:
            yield "power", 2, f"{big['name']} reached {big['power']} power"


class Packer:
    """Makes each frame small, as few cards change from one to the next. A packed frame is compressed lines: the frame as JSON, with HERE
    for each list of cards, then which cards are in those lists, then the JSON of each card that wasn't the same in the frame before.
    A card is known by the number of the frame that has its JSON and its place there, as in 12.0. So `unpack` needs all the frames."""

    def __init__(self):
        self.count = 0  # frames so far
        self.cards = {}  # object ID -> a card in the last frame, its JSON, and where that is

    def pack(self, lines, view):
        before, self.cards, lists, new = self.cards, {}, [], []

        def put(cards):
            places = []
            for card in cards:
                kept = before.get(card["id"])
                if not kept or kept[0] is not card:  # a view has the same one again only if nothing about it changed
                    text = json.dumps(card)
                    if kept and kept[1] == text:
                        kept = card, text, kept[2]
                    else:
                        kept = card, text, f"{self.count}.{len(new)}"
                        new.append(text)
                self.cards[card["id"]] = kept
                places.append(kept[2])
            lists.append(" ".join(places))
            return HERE

        def without_cards(about):
            return {key: put(value) if key in ZONES else [put(hand) for hand in value] if key == "hands"
                    else [without_cards(player) for player in value] if key == "players" else value for key, value in about.items()}
        frame = json.dumps({"lines": lines, "view": without_cards(view)})
        self.count += 1
        return zlib.compress("\n".join([frame, ",".join(lists), *new]).encode(), 1)


def unpack(frames, start=0, count=None):
    """The JSON of so many of these packed frames. One that is a single line is whole already."""
    opened, found = {}, []

    def lines(number):
        if number not in opened:
            opened[number] = zlib.decompress(frames[number]).split(b"\n")
        return opened[number]

    def card(place):
        number, nth = place.split(b".")
        return lines(int(number))[2 + int(nth)]
    for number in range(len(frames))[start:None if count is None else start + count]:
        frame, *more = lines(number)
        if more:
            between = frame.split(json.dumps(HERE).encode())
            lists = [b"[" + b", ".join(map(card, places.split())) + b"]" for places in more[0].split(b",")]
            frame = b"".join(part for pair in zip(between, [*lists, b""]) for part in pair)
        found.append(frame)
    return found


class Recorder:
    """Watches a table, and tells a recording about it. A frame is what one choice led to, in words, and the table after it."""

    def __init__(self, table, names, tell):
        self.names, self.tell = names, tell
        self.narrator, self.spotter = Narrator(names), Spotter(names)
        self.events, self.packer = [], Packer()
        table.watch(self)

    def take(self, message):
        """Told of each message itself rather than sent a line of JSON, as it is in the same process and only reads them."""
        if isinstance(message, Events):
            self.events = message.events
        elif isinstance(message, Snapshot):
            view = message.view
            players = [{"life": p["life"], "lost": p["lost"], "library": p["library"], "turns": view["turns"][p["id"]]} for p in view["players"]]
            frame = self.packer.pack(self.narrator.lines(self.events), view)
            odd = self.spotter.look(self.events, view)
            self.tell("frame", view["turn"], {"cycle": view["cycle"], "active": view["active"], "players": players}, frame)
            for weight, text in odd:
                self.tell("odd", weight, text)
        elif isinstance(message, GameOver):
            failed = message.winner is None and "error" in message.reason
            self.tell("over", message.reason if message.winner is None else f"{self.names[message.winner]} wins.", failed, message.winner)


class Recording:
    """One game, as far as it has been played. `pictures` is where its cards' pictures are, for the page. `seats` are the decks, if it
    counts for a league. The replay of a spare one may be deleted to make room for an odder game."""

    def __init__(self, names, seed, pictures=None, clock=time.monotonic, seats=None, spare=False):
        self.seats, self.spare = seats, spare
        self.names, self.seed, self.pictures, self.clock = names, seed, pictures or {"cards": {}, "tokens": []}, clock
        self.frames = []  # each packed, as a long game has thousands. None once they are in a file
        self.turns = []  # of (turn, its first frame)
        self.odd = []  # of (how odd, what, the frame that shows it)
        self.last = {"cycle": 0, "active": None, "players": []}
        self.over, self.failed, self.winner, self.unfinished = None, False, None, False
        self.moved = self.asked = None  # when it last got further, and when a page last asked for some of it
        self.path = None  # its file, once it is a replay
        self.ordinary = False

    @classmethod
    def load(cls, path):
        """A replay, without its frames until they are asked for."""
        with lzma.open(path) as file:
            about = json.loads(file.readline())
        if about["version"] != VERSION:
            raise ValueError(f"it is of version {about['version']}")
        found = cls(about["names"], about["seed"], about["pictures"], spare=about.get("spare", False))
        found.turns, found.odd, found.last, found.over, found.failed = (about[name] for name in ("turns", "odd", "last", "over", "failed"))
        found.path, found.frames = path, None
        return found

    def save(self, folder):
        """Writes it to a file named after what is in it, so the same game played again has the same one."""
        frames = unpack(self.frames)
        mark = hashlib.sha256(b"\n".join(frames)).hexdigest()[:8]
        about = {"version": VERSION, "seed": self.seed, "names": self.names, "over": self.over, "failed": self.failed, "last": self.last,
                 "odd": self.odd, "turns": self.turns, "pictures": self.pictures, "spare": self.spare}
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"seed-{self.seed}-{mark}{REPLAY}"
        part = path.with_suffix(".part")
        part.write_bytes(lzma.compress(b"\n".join([json.dumps(about).encode(), *frames]), preset=1))
        os.replace(part, path)  # so that a file with the right name is a whole one
        self.path, self.frames = path, None

    def tell(self, what, *about):
        self.moved = self.clock()
        if what == "frame":
            turn, self.last, frame = about
            if not self.turns or self.turns[-1][0] != turn:
                self.turns.append((turn, len(self.frames)))
            self.frames.append(frame)
        elif what == "odd":
            self.odd.append((*about, max(len(self.frames) - 1, 0)))
        elif what == "over":
            self.over, self.failed, self.winner, self.unfinished = (*about, *(None, False)[len(about) - 2:])

    @property
    def state(self):
        return "failed" if self.failed else "over" if self.over else "playing" if self.frames else "waiting"

    def part(self, start, count):
        """These frames as JSON, or as many of them as there are yet."""
        self.asked = self.clock()
        over, frames = self.over, self.frames  # first, as another thread adds frames: once it is over there are no more
        lines = _read(self.path) if frames is None else frames
        asked = lines[start:start + min(count, MOST)] if frames is None else unpack(frames, start, min(count, MOST))
        about = json.dumps({"total": len(lines), "turns": self.turns, "players": self.names, "seed": self.seed, "over": over})
        return f'{about[:-1]}, "frames": [{b",".join(asked).decode()}]}}'


@functools.lru_cache(3)
def _read(path):
    """The frames of a replay."""
    return lzma.decompress(path.read_bytes()).split(b"\n")[1:]


class Games:
    """Every game there is to watch: the replays in the folder, and those that are being played, each by the name that addresses use."""

    def __init__(self, recordings, folder=None, most=None, league=None):
        """`most` is how many replays of spare games to keep. A league hears of each game that ends."""
        self.folder, self.all, self.most, self.league = folder and Path(folder), {}, most, league
        self.lasted, self.ordinary = deque(maxlen=500), 0  # how many turn cycles games lasted, for comparing, and how many weren't kept
        for path in sorted(self.folder.glob(f"*{REPLAY}")) if folder else ():
            try:
                self.all[path.name.removesuffix(REPLAY)] = Recording.load(path)
            except (OSError, EOFError, lzma.LZMAError, ValueError, KeyError, TypeError) as problem:
                print(f"{path} can't be replayed: {problem}")
        for game in recordings:
            self.add(game)

    def add(self, game):
        self.all[str(game.seed)] = game
        return game

    def tell(self, id, *about):
        """What the process that plays a game sends. Nothing it says once the game is over matters, as one that was stopped may go on."""
        game = self.all.get(id)
        if not game or game.over:
            return
        game.tell(*about)
        if game.over:
            if self.league:
                self.league.note(game.seed, game.seats, game.winner, game.last["cycle"], game.failed or game.unfinished)
            self.settle()

    def settle(self):
        """Saves the games that have ended if they were odd, and forgets the others. One is only ordinary once there are enough
        to say how long is usual, or no more are to come."""
        typical, live = self._typical(), [(id, game) for id, game in self.all.items() if not game.path]
        for id, game in live:
            if game.ordinary:
                if game.asked is None or game.clock() - game.asked > WATCHED:
                    del self.all[id]
            elif game.over and (odd := self._odd(game, typical)):
                self._save(game, odd)
            elif game.over and (typical or all(other.over for _, other in live)):
                game.ordinary = True
                self.ordinary += 1
                self.lasted.append(game.last["cycle"])
                if game.asked is None:
                    del self.all[id]

    def stop(self):
        """No more will be played. A game with something odd in it is saved as far as it got."""
        for game in list(self.all.values()):
            if game.state == "playing" and not game.spare and (odd := self._odd(game, self._typical())):
                game.tell("over", "Stopped before the end.", False)
                self._save(game, odd)

    def _save(self, game, odd):
        if not self.folder:
            return
        game.odd = odd
        try:
            game.save(self.folder)
        except OSError as problem:
            self.folder = None  # they can still be watched until the server stops
            return print(f"Games can't be saved: {problem}", flush=True)
        self.lasted.append(game.last["cycle"])
        self.all.pop(game.path.name.removesuffix(REPLAY), None)  # the same game, from an earlier time
        self._make_room()

    def _make_room(self):
        """Deletes the least odd of the spare replays, and the older of two alike, but none that someone may be watching."""
        spare = [(id, game) for id, game in self.all.items() if game.path and game.spare]
        if self.most is None or len(spare) <= self.most:
            return
        spare.sort(key=lambda one: (sum(weight for weight, *_ in one[1].odd), one[1].seed))
        for id, game in spare[:len(spare) - self.most]:
            if game.asked is None or game.clock() - game.asked > WATCHED:
                del self.all[id]
                game.path.unlink(missing_ok=True)

    def _typical(self):
        done = [*self.lasted] + [game.last["cycle"] for game in list(self.all.values())
                              if game.state == "over" and not game.path and not game.ordinary]
        return statistics.median(done) if len(done) >= ENOUGH else None

    def _odd(self, game, typical):
        """(how odd, what, frame) for all that is out of the ordinary about it, the oddest first."""
        found = list(game.odd)
        if not game.path:
            end, cycles = max(len(game.frames) - 1, 0), game.last["cycle"]
            if typical and cycles >= LONG * typical:
                found.append((4, f"Long: {cycles} turn cycles, when {typical:g} is typical", 0))
            if game.failed:
                found.append((6, "An error stopped it", end))
            elif game.state == "playing" and (still := game.clock() - game.moved) >= STUCK:
                found.append((6, f"Stuck? Nothing has happened for {still // 60:.0f} minutes", end))
        return sorted(found, key=lambda one: -one[0])

    def about(self):
        """What the first page shows: the oddest game first."""
        typical = self._typical()
        listed = [(self._odd(game, typical), id, game) for id, game in list(self.all.items()) if not game.ordinary]
        listed.sort(key=lambda one: -sum(weight for weight, *_ in one[0]))
        return {"typical": typical, "ordinary": self.ordinary, "league": self.league and self.league.about(), "games": [{
            "game": id, "seed": game.seed, "state": game.state, "over": game.over, "cycle": game.last["cycle"], "active": game.last["active"],
            "players": [{"name": name, **about} for name, about in zip(game.names, game.last["players"] or [{}] * len(game.names))],
            "odd": [{"text": text, "frame": frame} for _, text, frame in odd], "replay": bool(game.path)} for odd, id, game in listed]}


class play_all:
    """Plays the games, so many at a time. As a context manager, it stops those still running at the end."""

    def __init__(self, games, decks, missing, workers):
        self.games, self.missing, self.sent = games, missing, multiprocessing.Queue()
        self.pool = multiprocessing.Pool(workers, _join, (self.sent,), TASKS)
        for game in [game for game in games.all.values() if not game.path]:
            self.start(game, decks)

    def start(self, game, decks, limit=None):
        """Plays one more, when a process is free, for no longer than this many seconds."""
        id = str(game.seed)
        self.pool.apply_async(_play, (id, decks, game.seed, self.missing, game.names, limit),
                              error_callback=lambda problem: self.sent.put((id, "over", f"It could not be played: {problem!r}", True)))

    def __enter__(self):
        return self

    def __exit__(self, *problem):
        self.pool.terminate()

    def until(self, done, seconds=float("inf")):
        """Takes in what the games send until `done()`, or for this long, and settles those that end."""
        end = time.monotonic() + seconds
        while not done() and time.monotonic() < end:
            try:
                id, *about = self.sent.get(timeout=1)  # Windows can't interrupt a wait without an end
            except queue.Empty:
                self.games.settle()
                continue
            self.games.tell(id, *about)


def _join(sent):
    global _sent
    _sent = sent


def _play(id, decks, seed, missing, names, limit):
    if limit:
        timer = threading.Timer(limit, _give_up, (id, limit))
        timer.daemon = True
        timer.start()
    table = Table(decks, seed, len(decks), missing)
    Recorder(table, names, lambda *about: _sent.put((id, *about)))
    parent = multiprocessing.parent_process()
    while table.step():
        if not parent.is_alive():
            os._exit(1)
    if limit:
        timer.cancel()


def _give_up(id, limit):
    """Ends the process, as its game may be stuck in one long step. The pool starts another."""
    _sent.put((id, "odd", 6, "It went on for too long"))
    _sent.put((id, "over", f"Stopped after {limit / 60:.0f} minutes.", False, None, True))
    _sent.close()
    _sent.join_thread()
    os._exit(1)
