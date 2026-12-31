"""The words the parser knows. A word that isn't here can't be read, which makes its card unsupported."""

NUMBERS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
NUMBERS |= {"a": 1, "an": 1, "twenty": 20}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
CARD_TYPES = {word: word.capitalize() for word in
              "artifact creature enchantment land planeswalker battle instant sorcery".split()}
CARD_TYPES |= {word + "s": kind for word, kind in CARD_TYPES.items()} | {"sorceries": "Sorcery"}
SPELL_TYPES = {"Instant", "Sorcery"}
SUPERTYPES = {"basic": "Basic", "legendary": "Legendary", "snow": "Snow", "world": "World"}

# Rule 205.3. Each is written as on the card, one word each except Time Lord, which the parser doesn't read.
_CREATURES = """
    Advisor Aetherborn Alien Ally Angel Antelope Ape Archer Archon Armadillo Army Artificer Assassin Assembly-Worker
    Astartes Atog Aurochs Avatar Azra Badger Balloon Barbarian Bard Basilisk Bat Bear Beast Beaver Beeble Beholder
    Berserker Bird Bison Blinkmoth Boar Bringer Brushwagg Camarid Camel Capybara Caribou Carrier Cat Centaur Child
    Chimera Citizen Cleric Clown Cockatrice Construct Coward Coyote Crab Crocodile Custodes Cyberman Cyclops Dalek Dauthi
    Demigod Demon Deserter Detective Devil Dinosaur Djinn Doctor Dog Dragon Drake Dreadnought Drix Drone Druid Dryad Dwarf
    Echidna Efreet Egg Elder Eldrazi Elemental Elephant Elf Elk Employee Eye Faerie Ferret Fish Flagbearer Fox Fractal
    Frog Fungus Gamer Gargoyle Germ Giant Gith Glimmer Gnoll Gnome Goat Goblin God Golem Gorgon Graveborn Gremlin Griffin
    Guest Hag Halfling Hamster Harpy Hedgehog Hellion Hero Hippo Hippogriff Homarid Homunculus Horror Horse Human Hydra Hyena
    Illusion Imp Incarnation Inkling Inquisitor Insect Jackal Jellyfish Juggernaut Kavu Kirin Kithkin Knight Kobold Kor
    Kraken Llama Lamia Lammasu Leech Leviathan Lhurgoyf Licid Lizard Lobster Manticore Masticore Mercenary Merfolk Metathran
    Minion Minotaur Mite Mole Monger Mongoose Monk Monkey Moogle Moonfolk Mount Mouse Mutant Myr Mystic Nautilus Necron
    Nephilim Nightmare Nightstalker Ninja Noble Noggle Nomad Nymph Octopus Ogre Ooze Orb Orc Orgg Otter Ouphe Ox Oyster
    Pangolin Peasant Pegasus Pentavite Performer Pest Phelddagrif Phoenix Phyrexian Pilot Pincher Pirate Plant Platypus
    Porcupine Possum Praetor Primarch Prism Processor Rabbit Raccoon Ranger Rat Rebel Reflection Rhino Rigger Robot Rogue
    Sable Salamander Samurai Sand Saproling Satyr Scarecrow Scientist Scion Scorpion Scout Sculpture Seal Serf Serpent
    Servo Shade Shaman Shapeshifter Shark Sheep Siren Skeleton Skrull Skunk Slith Sliver Sloth Slug Snail Snake Soldier
    Soltari Spawn Specter Spellshaper Sphinx Spider Spike Spirit Splinter Sponge Squid Squirrel Starfish Surrakar
    Survivor Symbiote Synth Tentacle Tetravite Thalakos Thopter Thrull Tiefling Toy Treefolk Trilobite Triskelavite Troll
    Turtle Tyranid Unicorn Varmint Vampire Vedalken Villain Volver Wall Walrus Warlock Warrior Weasel Weird Werewolf Whale
    Wizard Wolf Wolverine Wombat Worm Wraith Wurm Yeti Zombie Zubera
    Aenar Andorian Android Automaton Bajoran Betazoid Bolian Borg Brainiac Brikar C'tan Caitian Cardassian Chicken Denobulan
    Edosian El-Aurian Eternal Excalbian Ferengi Gamma Giraffe Gorn Head Hirogen Illyrian Inhuman Jem'Hadar Kangaroo Kelpien
    Klingon Kree Kwejian Lanthanite Lemur Medusan Melkotian Mindless-One Na'kuhl Naga Ocampa Officer Orion Q Qu Reveler Romulan
    Rukh Shi'ar Sorcerer Spy Talaxian Talosian Tamarian Teddy Tellarite Tholian Tosk Tribble Trill Urzan Utrom Vau-N'Akat Vorta
    Vulcan Xindi""".split()
_OTHERS = {"Land": """
    Plains Island Swamp Mountain Forest Cave Desert Gate Lair Locus Sphere Tower Town Cloud Mine Planet Power-Plant Urza's""".split(),
           "Enchantment": "Aura Background Cartouche Curse Plan Role Rune Saga Shard Shrine Class Case Room".split(),
           "Artifact": """
    Attraction Blood Bobblehead Book Clue Communicator Contraption Equipment Food Fortification Gold Incubator Infinity Junk
    Map Powerstone Spacecraft Stone Terminus Treasure Vehicle""".split(),
           "Planeswalker": """
    Ajani Aminatou Angrath Arlinn Ashiok Basri Bolas Calix Chandra Comet Dack Dakkon Daretti Davriel Dellian Dihada Domri Dovin
    Ellywick Elminster Elspeth Estrid Freyalise Garruk Gideon Grist Guff Huatli Jace Jared Jaya Jeska Kaito Karn Kasmina Kaya
    Kiora Koth Liliana Lolth Lukka Minsc Mordenkainen Nahiri Narset Niko Nissa Nixilis Oko Quintorius Ral Rowan Saheeli Samut
    Sarkhan Serra Sivitri Sorin Szat Tamiyo Tasha Teferi Teyo Tezzeret Tibalt Tyvar Ugin Urza Venser Vivien Vraska Vronos Will
    Windgrace Wrenn Xenagos Yanggu Yanling Zariel""".split(),
           "Instant": "Adventure Arcane Lesson Omen Trap".split()}  # sorceries share these (rule 205.3k)
ROLES = ["Cursed", "Monster", "Royal", "Sorcerer", "Virtuous", "Wicked", "Young Hero"]  # 5-roles.clp says what they do
BASIC_LAND_TYPES = ["Plains", "Island", "Swamp", "Mountain", "Forest"]
_PLURALS = {"Dwarf": "Dwarves", "Elf": "Elves", "Wolf": "Wolves", "Werewolf": "Werewolves", "Ox": "Oxen", "Mouse": "Mice",
            "Fungus": "Fungi", "Homunculus": "Homunculi", "Pegasus": "Pegasi", "Child": "Children", "Fish": "Fish",
            "Merfolk": "Merfolk", "Treefolk": "Treefolk", "Moonfolk": "Moonfolk", "Kithkin": "Kithkin", "Plains": "Plains",
            "Eldrazi": "Eldrazi", "Samurai": "Samurai", "Equipment": "Equipment", "Sheep": "Sheep", "Myr": "Myr",
            "Kor": "Kor", "Vedalken": "Vedalken"}


def _plural(word):
    if word in _PLURALS:
        return _PLURALS[word]
    if word.endswith("y") and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + ("es" if word.endswith(("s", "x", "ch", "sh")) else "s")


CREATURE_TYPES = set(_CREATURES)
SUBTYPES_OF = {**{kind: set(names) for kind, names in _OTHERS.items()}, "Creature": CREATURE_TYPES}
SUBTYPES_OF["Sorcery"] = SUBTYPES_OF["Instant"]
SUBTYPES = {form: word for word in _CREATURES + sum(_OTHERS.values(), []) for form in (_plural(word), word)}

# Keywords the engine or 3-keywords.clp gives a meaning to. The first group needs only its name.
KEYWORDS = """
    flying reach defender haste vigilance trample deathtouch lifelink first-strike double-strike menace indestructible hexproof
    shroud flash evolve exalted split-second plainswalk islandwalk swampwalk mountainwalk forestwalk prowess
    nonbasic-landwalk start-your-engines! shadow fear intimidate skulk horsemanship infect wither decayed flanking""".split()
# These work too, but only on a card that has them printed, not when something else gives them.
PRINTED_KEYWORDS = "changeling convoke improvise delve storm cascade station increment daybound nightbound umbra-armor rebound soulbond unleash ascend".split()
# Words that only matter when a deck is built.
DECK_KEYWORDS = {"partner"}
# Italic words with no rules meaning (rule 207.2c). Anything else before a dash may change how an ability works.
ABILITY_WORDS = """
    adamant alliance battalion bloodrush celebration channel chroma constellation converge corrupted coven delirium descend
    disappear domain eminence enrage eerie federation fateful-hour ferocious formidable grandeur hellbent heroic imprint infusion inspired join-forces
    kinship landfall lieutenant magecraft metalcraft morbid opus pack-tactics paradox parley radiance raid rally repartee revolt
    secret-council spell-mastery strange-new-worlds strive survival sweep tempting-offer threshold undergrowth valiant vivid void
    will-of-the-council""".split()
# Keywords that change what follows their dash. Any other word there that the card's data lists is a flavor word (207.2d).
DASH_KEYWORDS = "boast companion exhaust forecast power-up max-speed renew solved unlock".split()
# Counters with no rules of their own, plus those the layers or state-based actions handle.
COUNTERS = """+1/+1 -1/-1 loyalty charge quest time lore dream verse age fuse storage study page oil blood ki fade level luck gem
    depletion divinity growth energy-cell brick bounty plan stun
    indestructible flying deathtouch haste hexproof lifelink menace reach trample vigilance
    finality hone hope nest rust training vow wish""".split()
