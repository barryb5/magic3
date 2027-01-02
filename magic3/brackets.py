"""Commander brackets: how strong a deck is meant to be, from 1 to 5. Different decks only meet within one.

People choose a deck's bracket, so a missing one is never guessed.
"""
BRACKETS = range(1, 6)


class BracketError(ValueError):
    """These decks can't meet."""


def bracket_of(deck):
    """Its bracket, or None if its file names none, or none that exists."""
    bracket = deck.get("bracket")
    return bracket if type(bracket) is int and bracket in BRACKETS else None


def check_brackets(decks):
    """Every deck has a bracket. `decks` is (file, deck) for each."""
    wrong = [f"{file} has {deck['bracket']!r}" if "bracket" in deck else f"{file} has none" for file, deck in decks if bracket_of(deck) is None]
    if wrong:
        raise BracketError(f'to meet other decks, a deck\'s file needs a "bracket" from {BRACKETS[0]} to {BRACKETS[-1]}: '
                           + ", ".join(dict.fromkeys(wrong)))


def check_one_bracket(decks):
    """Decks that share a table are all of one bracket. One deck against copies of itself needs none."""
    if all(deck == decks[0][1] for _, deck in decks):
        return
    check_brackets(decks)
    if len({bracket_of(deck) for _, deck in decks}) > 1:
        raise BracketError("only decks of the same bracket can meet: "
                           + ", ".join(dict.fromkeys(f"{file} is bracket {bracket_of(deck)}" for file, deck in decks)))
