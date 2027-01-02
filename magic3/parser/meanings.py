"""Keywords that stand for sentences the parser can read, as rule 702 defines them. {1} and so on are the parts of the pattern.

One that has rules of its own in 3-keywords.clp is in KEYWORDS in words.py instead, which lets anything be given it.
"""
import re

MANA = r"(?:\{[^}]+\})+"
MEANINGS = [(re.compile(pattern, re.I), text) for pattern, text in {
    rf"Unearth ({MANA})": "{1}: Return ~ from your graveyard to the battlefield. It gains haste. Exile it at the beginning of the next end step. "
                          "If it would leave the battlefield, exile it instead of putting it anywhere else. Activate only as a sorcery.",
    r"Persist": "When ~ dies, if it had no -1/-1 counters on it, return it to the battlefield under its owner's control with a -1/-1 counter on it.",
    r"Undying": "When ~ dies, if it had no +1/+1 counters on it, return it to the battlefield under its owner's control with a +1/+1 counter on it.",
    r"Modular (\d+)": "~ enters with {1} +1/+1 counters on it.\n"
                      "When ~ dies, you may put X +1/+1 counters on target artifact creature, where X is the number of +1/+1 counters on it.",
    r"Graft (\d+)": "~ enters with {1} +1/+1 counters on it.\n"
                    "Whenever another creature enters, if ~ has a +1/+1 counter on it, you may move a +1/+1 counter from ~ onto that creature.",
    r"Annihilator (\d+)": "Whenever ~ attacks, defending player sacrifices {1} permanents of their choice.",
    r"Afterlife (\d+)": "When ~ dies, create {1} 1/1 white and black Spirit creature tokens with flying.",
    r"Afflict (\d+)": "Whenever ~ becomes blocked, defending player loses {1} life.",
    r"Bushido (\d+)": "Whenever ~ blocks or becomes blocked, it gets +{1}/+{1} until end of turn.",
    r"Battle cry": "Whenever ~ attacks, each other attacking creature gets +1/+0 until end of turn.",
    r"Exploit": "When ~ enters, you may exploit a creature.",
    r"Fabricate (\d+)": "When ~ enters, you may put {1} +1/+1 counters on ~. If you don't, create {1} 1/1 colorless Servo artifact creature tokens.",
    r"Mentor": "Whenever ~ attacks, put a +1/+1 counter on target attacking creature with lesser power.",
    r"Training": "Whenever ~ and at least one other creature with greater power attack, put a +1/+1 counter on ~.",
    r"Dethrone": "Whenever ~ attacks the player with the most life or tied for most life, put a +1/+1 counter on ~.",
    rf"Outlast ({MANA})": "{1}, {T}: Put a +1/+1 counter on ~. Activate only as a sorcery.",
    rf"Scavenge ({MANA})": "{1}, Exile ~ from your graveyard: Put {power} +1/+1 counters on target creature. Activate only as a sorcery.",
    r"Renown (\d+)": "When ~ deals combat damage to a player, if ~ isn't renowned, put {1} +1/+1 counters on ~, then ~ becomes renowned.",
    r"Mobilize (\d+)": "Whenever ~ attacks, create {1} 1/1 red Warrior creature tokens that are tapped and attacking. "
                       "Sacrifice those tokens at the beginning of the next end step.",
    r"Bloodthirst (\d+)": "If an opponent was dealt damage this turn, ~ enters with {1} +1/+1 counters on it.",
    r"Fading (\d+)": "~ enters with {1} fade counters on it.\n"
                     "At the beginning of your upkeep, if ~ has a fade counter on it, remove a fade counter from ~. Otherwise, sacrifice ~.",
    r"Vanishing (\d+)": "~ enters with {1} time counters on it.\n"
                        "At the beginning of your upkeep, if ~ has a time counter on it, remove a time counter from ~.\n"
                        "When the last time counter is removed from ~, sacrifice it.",
    r"Cumulative upkeep[ —]([^.]+)\.?": "At the beginning of your upkeep, put an age counter on ~, then sacrifice ~ unless you pay {1} for each age counter on it.",
    r"Extort": "Whenever you cast a spell, you may pay {W/B}. If you do, each opponent loses 1 life and you gain life equal to the life lost this way.",
    r"Living weapon": "When ~ enters, create a 0/0 black Phyrexian Germ creature token, then attach ~ to it.",
    r"For Mirrodin!": "When ~ enters, create a 2/2 red Rebel creature token, then attach ~ to it.",
    r"Soulshift (\d+)": "When ~ dies, you may return target Spirit card with mana value {1} or less from your graveyard to your hand.",
    rf"Spectacle ({MANA})": "If an opponent lost life this turn, you may pay {1} rather than pay ~'s mana cost.",
    rf"Surge ({MANA})": "If you've cast a spell this turn, you may pay {1} rather than pay ~'s mana cost.",
    rf"Freerunning ({MANA})": "If you dealt combat damage to a player this turn with an Assassin or commander, you may pay {1} rather than pay ~'s mana cost.",
    r"Undaunted": "~ costs {1} less to cast for each opponent you have.",
}.items()]
# Those with no number or cost, which something can be given: "creatures you control have undying".
PLAIN = "|".join(pattern.pattern.lower() for pattern, text in MEANINGS if re.fullmatch(r"[A-Z][a-z ]+", pattern.pattern) and "\n" not in text and "~ costs" not in text)


def meaning(line):
    """The sentences that this keyword stands for, one paragraph each, or None."""
    for pattern, text in MEANINGS:
        if match := pattern.fullmatch(line):
            for n, part in enumerate(match.groups(), 1):
                text = text.replace(f"{{{n}}}", part) if part else text
            return text.split("\n")
