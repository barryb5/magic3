; oracle e69b06156590
; Thraben Charm
; Choose one —
; • Thraben Charm deals damage equal to twice the number of creatures you control to target creature.
; • Destroy target enchantment.
; • Exile any number of target players' graveyards.

(deffacts thraben-charm
   (modes (card thraben-charm) (min 1) (max 1))
   (mode (card thraben-charm) (number 1) (text "It deals damage equal to twice your creatures to target creature"))
   (mode (card thraben-charm) (number 2) (text "Destroy target enchantment"))
   (mode (card thraben-charm) (number 3) (text "Exile any number of target players' graveyards"))
   (needs-target (card thraben-charm) (mode 1) (slot 1))
   (needs-target (card thraben-charm) (mode 2) (slot 2))
   (needs-target (card thraben-charm) (mode 3) (slot 3) (min 0) (max 99)))

(defrule thraben-charm-targets-1
   (picking (id ?id) (ability spell) (card thraben-charm) (mode 1))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule thraben-charm-targets-2
   (picking (id ?id) (ability spell) (card thraben-charm) (mode 2))
   (permanent (id ?p) (types $? Enchantment $?))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

(defrule thraben-charm-targets-3
   (picking (id ?id) (ability spell) (card thraben-charm) (mode 3))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 3) (player ?p))))

(defrule thraben-charm-damage
   (resolving (ability spell) (card thraben-charm) (controller ?c) (object ?spell))
   (target (slot 1) (object ?p))
   =>
   (assert (todo (action damage) (source ?spell) (object ?p) (amount (* 2 (creatures-of ?c))))))

(defrule thraben-charm-destroy
   (resolving (ability spell) (card thraben-charm))
   (target (slot 2) (object ?p))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule thraben-charm-exile
   (resolving (ability spell) (card thraben-charm))
   (target (slot 3) (player ?p))
   (zone-card (id ?card) (zone graveyard) (owner ?p))
   =>
   (assert (todo (action move) (object ?card) (to exile))))
