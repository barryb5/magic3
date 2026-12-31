; Dungeon of the Mad Mage

(deffacts dungeon-of-the-mad-mage
   (dungeon (name "Dungeon of the Mad Mage") (key dungeon-of-the-mad-mage))
   (room (card dungeon-of-the-mad-mage) (number 1) (name "Yawning Portal") (leads 2) (does yawning-portal))
   (room (card dungeon-of-the-mad-mage) (number 2) (name "Dungeon Level") (leads 3 4) (does dungeon-level))
   (room (card dungeon-of-the-mad-mage) (number 3) (name "Goblin Bazaar") (leads 5) (does goblin-bazaar))
   (room (card dungeon-of-the-mad-mage) (number 4) (name "Twisted Caverns") (leads 5) (does twisted-caverns))
   (room (card dungeon-of-the-mad-mage) (number 5) (name "Lost Level") (leads 6 7) (does lost-level))
   (room (card dungeon-of-the-mad-mage) (number 6) (name "Runestone Caverns") (leads 8) (does runestone-caverns))
   (room (card dungeon-of-the-mad-mage) (number 7) (name "Muiral's Graveyard") (leads 8) (does muirals-graveyard))
   (room (card dungeon-of-the-mad-mage) (number 8) (name "Deep Mines") (leads 9) (does deep-mines))
   (room (card dungeon-of-the-mad-mage) (number 9) (name "Mad Wizard's Lair") (does mad-wizards-lair))
   (needs-target (ability twisted-caverns))
   (targets-creature (room twisted-caverns)))

; You gain 1 life.
(defrule yawning-portal
   (resolving (ability yawning-portal) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount 1))))

; Scry 1.
(defrule dungeon-level
   (resolving (ability dungeon-level) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))

; Create a Treasure token.
(defrule goblin-bazaar
   (resolving (ability goblin-bazaar) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Treasure") (types Artifact) (subtypes Treasure))))

; Target creature can't attack until your next turn.
(defrule twisted-caverns
   (resolving (ability twisted-caverns) (controller ?c) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration next-turn) (player ?c) (affects ?p) (operations layer 6 add-keywords cant-attack))))

; Scry 2.
(defrule lost-level
   (resolving (ability lost-level) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 2))))

; Exile the top two cards of your library. You may play them. This lasts for as long as they stay in exile.
(defrule runestone-caverns
   (resolving (ability runestone-caverns) (controller ?c))
   =>
   (assert (todo (action exile-top) (player ?c) (count 2) (ability runestone-caverns-play))))

(defrule runestone-caverns-play
   (resolving (ability runestone-caverns-play) (controller ?c))
   (chosen (object ?card))
   =>
   (assert (permit (player ?c) (object ?card) (play TRUE))))

; Create two 1/1 black Skeleton creature tokens.
(defrule muirals-graveyard
   (resolving (ability muirals-graveyard) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 2) (name "Skeleton") (types Creature) (subtypes Skeleton) (colors B)
                 (power 1) (toughness 1))))

; Scry 3.
(defrule deep-mines
   (resolving (ability deep-mines) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 3))))

; Draw three cards and reveal them. You may cast one of them without paying its mana cost.
(defrule mad-wizards-lair
   (resolving (ability mad-wizards-lair) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 3)))
   (assert (todo (action then) (ability mad-wizards-lair-cast))))

(defrule mad-wizards-lair-cast
   (resolving (ability mad-wizards-lair-cast) (controller ?c))
   (exists (did (action draw-card) (player ?c)))
   =>
   (bind ?drawn (create$))
   (do-for-all-facts ((?f did)) (and (eq ?f:action draw-card) (eq ?f:player ?c)) (bind ?drawn (create$ ?drawn ?f:object)))
   (assert (todo (action cast) (player ?c) (objects ?drawn))))
