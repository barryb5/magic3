; oracle 505d188cdd9c
; Together Forever
; When this enchantment enters, support 2. (Put a +1/+1 counter on each of up to two target creatures.)
; {1}: Choose target creature with a counter on it. When that creature dies this turn, return that card to its owner's hand.

(deffacts together-forever
   (needs-target (ability together-forever-1) (min 0) (max 2))
   (needs-target (ability together-forever-2)))

(defrule together-forever-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card together-forever) (controller ?c))
   =>
   (assert (trigger-pending (ability together-forever-1) (source ?p) (controller ?c) (event ?event))))

(defrule together-forever-1-targets
   (picking (id ?id) (ability together-forever-1))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule together-forever-1-resolve
   (resolving (ability together-forever-1))
   (target (object ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

(defrule together-forever-2
   (choosing (player ?c))
   (permanent (id ?p) (card together-forever) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card together-forever) (ability together-forever-2)
                   (cost 1))))

(defrule together-forever-2-targets
   (picking (id ?id) (ability together-forever-2))
   (permanent (id ?p) (types $? Creature $?) (counters $?counters))
   (test (> (all-counters ?counters) 0))
   =>
   (assert (may-pick (for ?id) (object ?p))))

; "When that creature dies this turn" is remembered in a note. The timestamp keeps two uses apart.
(defrule together-forever-2-resolve
   (resolving (ability together-forever-2) (source ?source) (controller ?c) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (note (name together-forever) (source ?source) (data ?p ?c ?t) (duration turn))))

(defrule together-forever-3-trigger
   (happened (id ?event) (from battlefield) (to graveyard) (was ?p) (object ?card))
   (note (name together-forever) (source ?source) (data ?p ?c ?))
   =>
   (assert (trigger-pending (ability together-forever-3) (source ?source) (controller ?c) (event ?event)
                            (about ?card))))

(defrule together-forever-3-resolve
   (resolving (ability together-forever-3) (about ?card))
   =>
   (assert (todo (action move) (object ?card) (to hand))))
