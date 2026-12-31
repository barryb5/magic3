"""What clients and the server say to each other: one JSON object for each message, on a line of its own.

A client sends Join, then a DecisionReply to each DecisionRequest. Events say what happened, and are not enough to redraw the
whole table, as continuous effects change things that no event names. A client that wants to redraw it sends Look.
"""
import json
import typing
from dataclasses import dataclass


class BadMessage(Exception):
    """The line isn't a message that this side may send."""


# --- From a client ---

@dataclass
class Join:
    """Takes a seat: this one, or any free one. With the token it was given before, a client gets its own seat back."""
    seat: int | None = None
    token: str | None = None


@dataclass
class DecisionReply:
    decision: int
    option: int


@dataclass
class Look:
    """Asks for a new Snapshot."""


# --- From the server ---

@dataclass
class Joined:
    seat: int
    token: str  # only this client is told it, and must keep it to come back
    players: int


@dataclass
class Snapshot:
    """Everything this player can see. `seq` is the last Events message that it includes."""
    seq: int
    view: dict


@dataclass
class Events:
    """What just happened. Each player's messages are numbered on their own, so a gap means that one was lost."""
    seq: int
    events: list


@dataclass
class DecisionRequest:
    decision: int  # numbered for each player on their own
    kind: str
    prompt: str
    options: list  # of {"id", "label"}, and where they apply and may be known "action", "object" and "player"


@dataclass
class Waiting:
    """The game waits for this player."""
    player: int


@dataclass
class Rejected:
    """The message had no effect. `decision` is the one that this player must still make, if any."""
    reason: str
    decision: int | None = None


@dataclass
class GameOver:
    winner: int | None
    reason: str


CLIENT = (Join, DecisionReply, Look)
SERVER = (Joined, Snapshot, Events, DecisionRequest, Waiting, Rejected, GameOver)


def encode(message):
    return json.dumps({"message": type(message).__name__, **vars(message)})


def decode(line, allowed=CLIENT + SERVER):
    """The message on this line, which must be one of the `allowed` kinds with exactly its fields."""
    try:
        fields = json.loads(line)
    except (ValueError, RecursionError):
        raise BadMessage("That is not JSON.") from None
    name = fields.pop("message", None) if isinstance(fields, dict) else None
    kind = next((kind for kind in allowed if kind.__name__ == name), None)
    if kind is None:
        raise BadMessage("That is not a message for this side.")
    try:
        message = kind(**fields)
    except TypeError:
        raise BadMessage(f"Those are not the fields of {name}.") from None
    for field, wanted in typing.get_type_hints(kind).items():
        value = getattr(message, field)
        if not isinstance(value, wanted) or isinstance(value, bool):
            raise BadMessage(f"The {field} of {name} is of the wrong type.")
    return message
