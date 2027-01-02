"""The web pages for watching games that only bots play: a list of the games, and one that plays a recording and asks for it in parts.

The bots play far faster than anyone can follow, so the page plays the recording at its own pace. That also lets it go back, and
lets several pages watch at once.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .tcp import PORT, listen

TWO_SIDED = {"transform", "modal_dfc", "reversible_card", "double_faced_token"}  # layouts with a picture for each side
PAGES = {"/": "home.html", "/watch": "watch.html"}


class WebServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, games, host="127.0.0.1", port=PORT):
        super().__init__((host, port), Handler, bind_and_activate=False)
        self.socket.close()  # it isn't bound yet, and `listen` makes one that shares its port with nobody
        self.socket = listen(host, port)
        self.server_address = self.socket.getsockname()
        self.games, self.port = games, self.server_address[1]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in PAGES:
            return self._reply("text/html", Path(__file__).with_name(PAGES[url.path]).read_bytes())
        if url.path == "/games":
            return self._reply("application/json", json.dumps(self.server.games.about()).encode())
        asked = parse_qs(url.query)
        game = self.server.games.all.get(asked.get("game", [""])[0])  # only the names of games are known, so no other file can be asked for
        if url.path not in ("/pictures", "/frames") or not game:
            return self.send_error(404)
        if url.path == "/pictures":
            return self._reply("application/json", json.dumps(game.pictures).encode())
        start, count = (asked.get(name, ["x"])[0] for name in ("from", "count"))
        if not (start.isdecimal() and count.isdecimal()):
            return self.send_error(400)
        self._reply("application/json", game.part(int(start), int(count)).encode())

    def _reply(self, kind, body):
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def pictures(decks):
    """Where Scryfall keeps the picture of each card, by its name. The browser gets them from there, in the {size} it wants."""
    found = {}
    for card in (card for deck in decks for card in deck["cards"].values() if card.get("scryfallId")):
        sides = card["faces"]
        front, back = (_address(card["scryfallId"], side) for side in ("front", "back"))
        found.update({side["name"]: back if n and card["layout"] in TWO_SIDED else front for n, side in enumerate(sides)})
        found.setdefault(card["name"], front)
    return found


def token_pictures(decks):
    """The same for the tokens their cards make. Several may share a name, so the page picks one by color and size."""
    found = []
    for token in (token for deck in decks for token in deck.get("tokens", [])):
        about = {"name": token["name"], "colors": token["colors"], "size": f"{token['power']}/{token['toughness']}" if "power" in token else "",
                 "picture": _address(token["scryfallId"], token["side"])}
        if about not in found:
            found.append(about)
    return found


def _address(id, side):
    return f"https://cards.scryfall.io/{{size}}/{side}/{id[0]}/{id[1]}/{id}.jpg"


def seat_names(decks):
    """Each player is called by their commander's name up to its comma, or by their number too if two would be the same."""
    names = [deck["cards"][deck["commanders"][0]]["faces"][0]["name"].split(",")[0] if deck["commanders"] else deck["name"] for deck in decks]
    return [f"{name} {n}" if names.count(name) > 1 else name for n, name in enumerate(names)]
