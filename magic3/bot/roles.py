"""What a card is for, read from its Oracle text. A rough guide for choosing, never a rule of the game."""
import functools
import re

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10}
MANY = r"(?:a|an additional|one|two|three|four|five|six|seven|eight|ten|x|that many|cards)"
THINGS = "creature", "artifact", "enchantment", "planeswalker", "land", "battle"

DRAWS = re.compile(rf"(?<!opponent )(?<!player )\bdraws? {MANY}\b(?! cards? (?:from|with))|target player draws|each player draws|"
                   r"(?:exile|look at) the top [^.]*\. (?:until [^.]*, )?you may (?:play|cast|put)")
COUNTERS = re.compile(r"\bcounter (?:up to \w+ )?target ")
COMBAT_ONLY = re.compile(r"prevent all (?:combat )?damage|(?:all|each) attacking creatures?|attackers? .* becomes? unblocked")
WIPES = re.compile(r"(?:destroy|exile|return) (?:all|each) (?!cards?\b|\w+ cards?\b)[^.]*?(?:creature|permanent|artifact|enchantment|planeswalker)s?(?! cards?)|"
                   r"damage to each (?:other )?(?:non\w+ )?creature|(?:all creatures|creatures your opponents control|each (?:other )?creature) gets? (?:twice )?-|"
                   r"each player sacrifices (?:all|\w+ creatures)")
HARMS = re.compile(r"\b(?:destroy|exile|tap|goad) (?:x |up to \w+ )?(?:other |another )?target|damage[^.]*? (?:to|among) (?:any number of |any |up to \w+ |another |x |\w+ )?(?:other )?target|"
                   r"target [^.]*? gets? -|gain control of (?:up to \w+ )?target|return (?:up to \w+ )?(?:other |another )?target [^.]*? to (?:its|their) owners?'?s?'? hand|"
                   r"target [^.]*?(?:can't|doesn't untap|loses|discards?|sacrifices?|mills?)|target (?:creature|permanent)[^.]* becomes? a|fights? [^.]*target|"
                   r"put (?:up to \w+ )?target [^.]*?(?:on the bottom|on top|into) [^.]*library|-1/-1 counters? on (?:up to \w+ )?target|"
                   r"target (?:nonland |nontoken )?(?:permanent|creature|artifact)'s owner|counter target")
MINE = re.compile(r"target [^.]*?(?:you control|you own|your graveyard)|(?:an?other )?target creature card in|target [^.]*? cards? from (?:your|a|any) graveyard")
KILLS = re.compile(r"destroy|exile|damage|gets? -|gain control|owners?'?s?'? hand|library|-1/-1|fight|sacrifice|becomes? a|shuffle")
FIGHTS = re.compile(r"\bfights? |deals damage equal to its power to")
SHIELDS = re.compile(r"\bgains? [^.]*?(?:hexproof|indestructible|protection from|shroud)|\bphases? out|(?:spells|permanents|creatures) you control can't be")
PUMPS = re.compile(r"target creature[^.]*? (?:gets \+|gains (?!hexproof|indestructible|protection|shroud))")
TEAM = re.compile(r"creatures you control (?:get \+|gain (?!hexproof|indestructible|protection|shroud))|additional combat phase")
LANDS = re.compile(r"search (?:your|their) library [^.]*?(?:land|forest|plains|island|swamp|mountain)[^.]*? battlefield|"
                   r"put (?:a|up to \w+) lands? cards? from your hand onto the battlefield|play an additional land|create [^.]*treasure|"
                   r"enchanted (?:land|forest) is tapped for mana|\{t\}: untap target (?:land|forest)")
RETURNS = re.compile(r"(?:this creature|enchanted (?:creature|permanent)) dies[^.]*, return (?:it|that card) to the battlefield")
REDIRECTS = re.compile(r"change the targets? of target|choose new targets for target")
STINGS = re.compile(r"\bdeals? (?:(?:\d+|x|that much) )?damage (?:equal to its power )?to (?:that player|them|each opponent|target opponent|any target|that \w+'s controller)|"
                    r"(?:that player|they|each opponent|target player|its controller) loses? (?:\d+|x|half|life)")  # each time something happens
MULTIPLIES = re.compile(r"deals (?:double|triple|twice) that damage|loses life equal to the life (?:they|that player) lost")
SACRIFICES = re.compile(r"(?:each opponent|target player|target opponent) sacrifices (?:a|an|\w+) [^.]*?(?:creature|planeswalker|permanent)")

COPIES = re.compile(r"\bcop(?:y|ies) of (?:up to \w+ )?(?:an? |any )?(?:other |another )?(?:target )?creature(?! cards?\b| (?:you don't|an opponent) )(?: you control)?(?: with mana value (\d+) or less)?|"
                    r"target creatures? you control\. (?:for each of (?:them|those creatures), )?create a token that's a copy of (?:that creature|it)")
ENTERS_AS = re.compile(r"\benters? as a copy|\benters, you may have it become a copy")
DOUBLES = re.compile(r"copy target ((?:[^.]* )?(?:spell|ability)[^.]*)")
BRINGS = re.compile(r"put (?:a|your) commander [^.]*from the command zone onto the battlefield")
ENTERS = re.compile(r"when(?:ever)? [^,.\n]*\benters\b")
CHEAPER = re.compile(r"(?:^|\n)(?:each )?([\w, ]*?)\bspells? you cast(?: that's ([\w, ]+?))? costs? \{(\d+)\} less to cast")
COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


@functools.lru_cache(None)
def clean(text):
    """Lower case, with straight signs and without reminder text."""
    return re.sub(r" *\([^)]*\)", "", text).replace("−", "-").replace("’", "'").lower().strip()


def effect(line):
    """A line without what triggers it or what it costs."""
    line = re.sub(r"^[^:.\"]*: ", "", line)
    return re.sub(r"^(?:[\w' ]+ — )?(?:when|whenever|at) [^,]*, (?:if [^,]*, )?", "", line)


def line_of(text, action):
    """What an activated ability does: the line of the text that has its cost."""
    lines = [line for line in clean(text).split("\n") if ":" in line]
    if "loyalty" in action:
        sign = f"{action['loyalty']:+d}" if action["loyalty"] else "0"
        lines = [line for line in lines if line.split(":")[0].strip("[]") == sign]
    elif len(lines) > 1:
        wanted = [str(s).lower() for s in action.get("cost", []) if not str(s).startswith("life")]
        exact = [line for line in lines if [s for s in re.findall(r"{([^}]+)}", line.split(":")[0]) if s != "t"] == wanted]
        lines = [line for line in exact if ("{t}" in line.split(":")[0]) == bool(action.get("tap"))] or exact
    return effect(lines[0]) if lines else ""


def amount(text):
    """How much damage this deals, or None. X is 'x'."""
    found = re.search(r"deals? (\d+|x) damage|gets? -(?:\d+|x)/-(\d+|x)", text)
    number = found and (found[1] or found[2])
    return int(number) if number and number.isdigit() else number


def cards_drawn(text):
    found = re.search(rf"draws? ({MANY})", text)
    return NUMBERS.get(found[1], 3 if found[1] in ("x", "that many") else 1) if found else 0


def aim(text):
    """1 if whatever this targets is helped, -1 if it is harmed, and 0 if that isn't clear."""
    text = clean(text)
    if enchanted := " ".join(re.findall(r"[^\n]*enchanted (?:creature|permanent|player|land|artifact)[^\n]*", text)):
        return -1 if re.search(r"can't (?:attack|block|be activated)|doesn't untap|loses|gets? -|you control enchanted|damage to enchanted", enchanted) else 1
    if MINE.search(text):
        return 1
    if HARMS.search(text) or "target opponent" in text and "draw" not in text:
        return -1
    return 1 if re.search(r"\btarget|enchant ", text) else 0


def stings(text):
    """What triggers each ability that makes an opponent lose life over and over, and how likely it is in a turn of theirs."""
    for line in clean(text).split("\n"):
        found = re.match(r"(?:[\w' ]+ — )?((?:whenever|at the|when [^,]* and whenever) [^,]*), ", line)
        if not found or not STINGS.search(effect(line)):
            continue
        when = found[1]
        if re.search(r"\byour?\b|except the first|second spell", when) or re.search(r", if [^,]*\bmana\b[^,]* spent|, if no mana", line):
            yield when, 0.2
        elif re.search(r"upkeep|end step|draw step|draws a card|casts a spell$|taps a land", when):
            yield when, 1
        elif re.search(r"\bcasts |plays a land|\blands? .*enters", when):
            yield when, 0.7
        else:
            yield when, 0.4 if "enters" in when or "graveyard" in when else 0.2


def sting(text):
    """How much of the time this makes an opponent lose life during their own turn, from 0 to 1."""
    return max((often for _, often in stings(text)), default=0)


def can_hit(text):
    """The card types this could target, as far as the words say."""
    found = " ".join(re.findall(r"(?:target|enchant)\b[^.]*", clean(text)))
    if re.search(r"any (?:other )?target", found) or "any target" in clean(text):
        return {"Creature", "Planeswalker"}
    if "noncreature" in found:
        return {"Artifact", "Enchantment", "Planeswalker"}
    types = {thing.title() for thing in THINGS if re.search(rf"(?<!non){thing}", found)}
    return types or ({"Creature", "Artifact", "Enchantment", "Planeswalker"} if "permanent" in found else set())


def modes(text):
    """The choices of a modal card, or the whole text if it has none."""
    return [m.strip() for m in clean(text).split("•")[1:]] or [clean(text)]


def roles(face):
    return _roles(face["oracleText"], tuple(face["types"]))


@functools.lru_cache(None)
def _roles(oracle, types):
    text, found = clean(oracle), set()
    spell = bool({"Instant", "Sorcery"} & set(types))
    if "Land" in types:
        return frozenset({"land"})
    for line in re.split(r"\n|•", text):
        does = effect(line)
        triggered = re.match(r"(?:[\w' ]+ — )?(whenever|when|at) ([^,]*)", line)
        if DRAWS.search(does):
            once = triggered and triggered[1] == "when" or not triggered and ":" not in line
            found.add("draw" if spell or once else "draw-engine")
        if not spell and re.search(r"\badd (?:\{|one|two|three|x |an amount|that much)", does) or LANDS.search(does) or LANDS.search(line):
            found.add("ramp")
        elif re.search(r"search your library for", does):
            found.add("tutor")
        if COUNTERS.search(does):
            found.add("counterspell")
        elif COMBAT_ONLY.search(does):
            found.add("fog")
        elif WIPES.search(does):
            found.add("wipe")
        elif "target" in does and not MINE.search(does) and HARMS.search(does) and KILLS.search(does) or FIGHTS.search(does) \
                or SACRIFICES.search(does) or "enchant " in text and "target" not in text and aim(text) < 0:
            found.add("removal")
        if re.search(r"(?:return|put|cast) [^.]*cards? [^.]*graveyard", does):
            found.add("recursion")
        if spell and REDIRECTS.search(does):
            found.add("redirect")
        if spell and (SHIELDS.search(does) or RETURNS.search(line)):
            found.add("protection")
        if spell and PUMPS.search(does):
            found.add("pump")
        if spell and TEAM.search(does):
            found.add("team-pump")
    return frozenset(found)


# --- Mana, for those who count towards something dear ---

def mana_made(words):
    """The choices of mana that these words add, each a list of letters. Nothing for an amount that depends on the game."""
    if found := re.match(r"((?:\{[wubrgc]\}(?:, | or |, or )?)+)", words):
        return [[letter.upper() for letter in re.findall(r"\w", part)] for part in re.split(r", or | or |, ", found[1]) if part]
    if found := re.match(r"(?:an additional )?(\w+) mana (?:of (?:any|the chosen)|in any combination)", words):
        return [[color] * NUMBERS.get(found[1], 0) for color in "WUBRG"] if found[1] in NUMBERS else []
    return []


def mana_abilities(text):
    """(the mana symbols it costs, the choices it adds, whether it can be used only once, and whether it is only for some things), for each
    mana ability of a permanent that it can use whatever else is in play."""
    for line in clean(text).split("\n"):
        found = re.match(r"(?:[\w' ]+ — )?([^:\"]*): add ([^\"]*)", line)
        if not found or "activate only if" in line or re.search(r"sacrifice (?:an?|another|two) |discard a |\btap an|remove", found[1]):
            continue
        if adds := mana_made(found[2]):
            cost = [s.upper() for s in re.findall(r"\{([^}]+)\}", found[1]) if s != "t"]
            yield cost, adds, bool(re.search("sacrifice|exile", found[1])), "spend this mana only" in line


def extra_mana(text):
    """What an Aura adds to the mana of the land it is on."""
    found = re.search(r"enchanted (?:land|forest|\w+) is tapped for mana, its controller adds an additional ([^.\n]*)", clean(text))
    return mana_made(found[1]) if found else []


def ritual(face):
    """The choices of mana that an instant or sorcery adds, if that is all it is for."""
    found = {"Instant", "Sorcery"} & set(face["types"]) and re.match(r"add ([^\n]*)", clean(face["oracleText"]))
    return mana_made(found[1]) if found else []


def discount(text, face):
    """How much less this face costs to cast for somebody who has a permanent with this text."""
    total = 0
    letters = {*face.get("colors", []), *(part for s in (face["manaCost"] or {"symbols": []})["symbols"] for part in s.split("/"))}
    has = {name for name, letter in COLORS.items() if letter in letters} \
        | {kind.lower() for field in ("types", "subtypes", "supertypes") for kind in face.get(field, [])}
    for before, after, less in CHEAPER.findall(clean(text)):
        words = f"{before} {after}"
        wanted = set(re.findall(r"\w+", words)) - {"and", "or"}
        fits = any if re.search(r"\b(?:and|or)\b|,", words) else all
        total += int(less) * (not wanted or fits(word in has for word in wanted))
    return total


def toward(face, boss):
    """How much mana a card in hand that isn't a land adds towards casting this commander. Less what it costs, if it does that only once."""
    text, value = clean(face["oracleText"]), (face["manaCost"] or {"manaValue": 0})["manaValue"]
    if COPIES.search(text):
        return 0
    if adds := ritual(face):
        return max(max(map(len, adds)) - value, 0)
    found = [discount(text, boss), max(map(len, extra_mana(text)), default=0)]
    for cost, adds, once, _ in mana_abilities(text):
        in_hand = "exile this card from your hand" in text or re.search(r"exile [^:\n]* from your hand: add", text)
        found.append(max(map(len, adds)) - len(cost) - (value if once and not in_hand else 0))
    for line in re.split(r"\n|•", text):
        fetched = re.search(r"search your library for ([^.]*?(?:land|forest|plains|island|swamp|mountain)[^.]*)", line)
        if fetched and "onto the battlefield" in line and not re.match(r"(?:[\w' ]+ — )?whenever", line):
            many = re.search(r"up to (\w+)", fetched[1])
            found.append(1 if "one onto the battlefield" in line or not many else NUMBERS.get(many[1], 1))
    return max(found)
