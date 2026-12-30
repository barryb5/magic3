"""Turns a card's Oracle text into the same kind of CLIPS rules that are written by hand in magic3/rules/cards.

words.py     the vocabulary
things.py    noun phrases: "nonland permanents you control"
ability.py   writes the rules for one ability
effects.py   sentences: "Destroy target creature."
card.py      whole cards: triggers, costs, static abilities, keywords and modes

A card is read completely or not at all.
"""
from .card import Parsed, parse_face

__all__ = ["Parsed", "parse_face"]
