; Lost Mine of Phandelver

(deffacts lost-mine-of-phandelver
   (dungeon (name "Lost Mine of Phandelver") (key lost-mine-of-phandelver))
   (room (card lost-mine-of-phandelver) (number 1) (name "Cave Entrance") (leads 2 3) (does cave-entrance))
   (room (card lost-mine-of-phandelver) (number 2) (name "Goblin Lair") (leads 4 5) (does goblin-lair))
   (room (card lost-mine-of-phandelver) (number 3) (name "Mine Tunnels") (leads 5 6) (does mine-tunnels))
   (room (card lost-mine-of-phandelver) (number 4) (name "Storeroom") (leads 7) (does storeroom))
   (room (card lost-mine-of-phandelver) (number 5) (name "Dark Pool") (leads 7) (does dark-pool))
   (room (card lost-mine-of-phandelver) (number 6) (name "Fungi Cavern") (leads 7) (does fungi-cavern))
   (room (card lost-mine-of-phandelver) (number 7) (name "Temple of Dumathoin") (does temple-of-dumathoin))
   (needs-target (ability storeroom))
   (needs-target (ability fungi-cavern))
   (targets-creature (room storeroom))
   (targets-creature (room fungi-cavern)))

; Scry 1.
(defrule cave-entrance
   (resolving (ability cave-entrance) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))

; Create a 1/1 red Goblin creature token.
(defrule goblin-lair
   (resolving (ability goblin-lair) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Goblin") (types Creature) (subtypes Goblin) (colors R)
                 (power 1) (toughness 1))))

; Create a Treasure token.
(defrule mine-tunnels
   (resolving (ability mine-tunnels) (controller ?c))
   =>
   (assert (todo (action create-token) (player ?c) (count 1) (name "Treasure") (types Artifact) (subtypes Treasure))))

; Put a +1/+1 counter on target creature.
(defrule storeroom
   (resolving (ability storeroom))
   (target (object ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

; Each opponent loses 1 life and you gain 1 life.
(defrule dark-pool-lose
   (resolving (ability dark-pool) (controller ?c))
   (player (id ?o&~?c))
   =>
   (assert (todo (action lose-life) (player ?o) (amount 1))))

(defrule dark-pool-gain
   (declare (salience -1))
   (resolving (ability dark-pool) (controller ?c))
   =>
   (assert (todo (action gain-life) (player ?c) (amount 1))))

; Target creature gets -4/-0 until your next turn.
(defrule fungi-cavern
   (resolving (ability fungi-cavern) (controller ?c) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration next-turn) (player ?c) (affects ?p) (operations layer 7c power -4 toughness 0))))

; Draw a card.
(defrule temple-of-dumathoin
   (resolving (ability temple-of-dumathoin) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))
