"""Scryfall API client. Limits: 75 cards and 2 requests a second for card collections."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

BATCH = 75
PAUSE = 0.5
RATE_LIMIT_WAIT = 30
ATTEMPTS = 3


class ApiError(Exception):
    pass


def http_json(url, body=None):
    """GET url, or POST body to it as JSON. Returns (status, decoded reply)."""
    headers = {"User-Agent": "mtg-deck-importer/0.1", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=30) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.load(error)
        except ValueError:
            return error.code, {}
    except (OSError, ValueError) as error:
        raise ApiError(f"Could not read {urllib.parse.urlsplit(url).netloc}: {error}") from error


class Scryfall:
    def __init__(self, transport=http_json, sleep=time.sleep):
        self._transport = transport
        self._sleep = sleep
        self._used = False

    def _request(self, path, body=None):
        for _ in range(ATTEMPTS):
            if self._used:
                self._sleep(PAUSE)
            self._used = True
            status, reply = self._transport("https://api.scryfall.com" + path, body)
            if status != 429:
                return status, reply
            self._sleep(RATE_LIMIT_WAIT)
        raise ApiError("Scryfall is still rate limiting requests. Try again in a few minutes.")

    def fetch(self, identifiers):
        """Card data for each {"id": ...} or {"name": ...}, in order; None where there is no such card."""
        # Scryfall finds split cards by either half but not by "Fire // Ice".
        wanted = [{key: value.split(" // ")[0] for key, value in i.items()} for i in identifiers]
        found = []
        for start in range(0, len(wanted), BATCH):
            batch = wanted[start:start + BATCH]
            status, reply = self._request("/cards/collection", {"identifiers": batch})
            if status != 200:
                raise ApiError(f"Scryfall returned {status}: {reply.get('details', 'no details')}")
            # Cards come back in request order with the missing ones left out.
            missing, cards = reply.get("not_found", []), iter(reply["data"])
            if len(reply["data"]) != sum(i not in missing for i in batch):
                raise ApiError("Scryfall's reply does not match the cards requested.")
            found += [None if i in missing else next(cards) for i in batch]
        return found

    def suggest(self, name):
        """The closest real card name, or None."""
        status, reply = self._request("/cards/named?" + urllib.parse.urlencode({"fuzzy": name}))
        return reply["name"] if status == 200 else None
