; Undercity
; You can't enter this dungeon unless you "venture into Undercity."

(deffacts undercity
   (dungeon (name "Undercity") (key undercity) (quality undercity))
   (room (card undercity) (number 1) (name "Secret Entrance") (leads 2 3) (does secret-entrance))
   (room (card undercity) (number 2) (name "Forge") (leads 4 5) (does forge))
   (room (card undercity) (number 3) (name "Lost Well") (leads 5 6) (does lost-well))
   (room (card undercity) (number 4) (name "Trap!") (leads 7) (does trap))
   (room (card undercity) (number 5) (name "Arena") (leads 7 8) (does arena))
   (room (card undercity) (number 6) (name "Stash") (leads 8) (does stash))
   (room (card undercity) (number 7) (name "Archives") (leads 9) (does archives))
   (room (card undercity) (number 8) (name "Catacombs") (leads 9) (does catacombs))
   (room (card undercity) (number 9) (name "Throne of the Dead Three") (does throne-of-the-dead-three))
   (needs-target (ability forge))
   (needs-target (ability trap))
   (needs-target (ability arena))
   (targets-creature (room forge))
   (targets-creature (room arena)))

; Search your library for a basic land card, reveal it, put it into your hand, then shuffle.
(defrule secret-entrance
   (resolving (ability secret-entrance) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (reveals taken) (count 1) (supertypes Basic) (types Land) (to hand))))

; Put two +1/+1 counters on target creature.
(defrule forge
   (resolving (ability forge))
   (target (object ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 2))))

; Scry 2.
(defrule lost-well
   (resolving (ability lost-well) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 2))))

; Target player loses 5 life.
(defrule trap-choices
   (picking (id ?id) (ability trap))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (player ?p))))

(defrule trap
   (resolving (ability trap))
   (target (player ?p))
   =>
   (assert (todo (action lose-life) (player ?p) (amount 5))))

; Goad target creature.
(defrule arena
   (resolving (ability arena) (controller ?c))
   (target (object ?p))
   =>
   (goad ?p ?c))

; Create a Treasure token.
(defrule stash
   (resolving (ability stash) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Treasure") (types Artifact) (subtypes Treasure))))

; Draw a card.
(defrule archives
   (resolving (ability archives) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

; Create a 4/1 black Skeleton creature token with menace.
(defrule catacombs
   (resolving (ability catacombs) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Skeleton") (types Creature) (subtypes Skeleton) (colors B)
                 (keywords menace) (power 4) (toughness 1))))

; Reveal the top ten cards of your library. Put a creature card from among them onto the battlefield with three +1/+1 counters
; on it. It gains hexproof until your next turn. Then shuffle.
(defrule throne-of-the-dead-three
   (resolving (ability throne-of-the-dead-three) (controller ?c))
   =>
   (assert (todo (action dig) (player ?c) (reveals all) (count 10) (types Creature) (least 1) (most 1) (to battlefield) (counters +1/+1 3)
                 (rest bottom)))
   (assert (todo (action then) (ability throne-of-the-dead-three-after))))

(defrule throne-of-the-dead-three-hexproof
   (resolving (ability throne-of-the-dead-three-after) (controller ?c) (timestamp ?t))
   (did (action enter-battlefield) (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration next-turn) (player ?c) (affects ?p) (operations layer 6 add-keywords hexproof))))

(defrule throne-of-the-dead-three-shuffle
   (resolving (ability throne-of-the-dead-three-after) (controller ?c))
   =>
   (assert (todo (action shuffle) (player ?c))))
