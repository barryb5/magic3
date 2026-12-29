; oracle 5b9c43d65b4a
; Ms. Bumbleflower
; Vigilance
; Whenever you cast a spell, target opponent draws a card. Put a +1/+1 counter on target creature. It gains flying until end of turn. If this is the second time this ability has resolved this turn, you draw two cards.

(deffacts ms-bumbleflower
   (needs-target (ability ms-bumbleflower-1) (slot 1))
   (needs-target (ability ms-bumbleflower-1) (slot 2)))

; She doesn't see herself being cast, because she is still on the stack.
(defrule ms-bumbleflower-1-trigger
   (happened (id ?event) (action cast) (player ?c))
   (permanent (id ?p) (card ms-bumbleflower) (controller ?c))
   =>
   (assert (trigger-pending (ability ms-bumbleflower-1) (source ?p) (controller ?c) (event ?event))))

(defrule ms-bumbleflower-1-opponents
   (picking (id ?id) (ability ms-bumbleflower-1) (controller ?c))
   (player (id ?o&~?c))
   =>
   (assert (may-pick (for ?id) (slot 1) (player ?o))))

(defrule ms-bumbleflower-1-creatures
   (picking (id ?id) (ability ms-bumbleflower-1))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

; Saliences keep the parts in the order they are written on the card.
(defrule ms-bumbleflower-1-they-draw
   (declare (salience 3))
   (resolving (ability ms-bumbleflower-1))
   (target (slot 1) (player ?o))
   =>
   (assert (todo (action draw) (player ?o) (count 1))))

(defrule ms-bumbleflower-1-grow
   (declare (salience 2))
   (resolving (ability ms-bumbleflower-1) (timestamp ?t))
   (target (slot 2) (object ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1)))
   (assert (effect (timestamp ?t) (duration turn) (affects ?p) (operations layer 6 add-keywords flying))))

(defrule ms-bumbleflower-1-you-draw
   (declare (salience 1))
   (resolving (ability ms-bumbleflower-1) (controller ?c) (nth 2))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))
