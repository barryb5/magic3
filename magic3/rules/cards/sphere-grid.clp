; oracle 2d5250a4d43b
; Sphere Grid
; Whenever a creature you control deals combat damage to a player, put a +1/+1 counter on that creature.
; Unlock Ability — Creatures you control with +1/+1 counters on them have reach and trample.

(defrule sphere-grid-1-trigger
   (happened (id ?event) (action damage) (combat TRUE) (source ?creature) (player ~nil))
   (permanent (id ?creature) (controller ?c) (types $? Creature $?))
   (permanent (id ?p) (card sphere-grid) (controller ?c))
   =>
   (assert (trigger-pending (ability sphere-grid-1) (source ?p) (controller ?c) (event ?event) (about ?creature))))

(defrule sphere-grid-1-resolve
   (resolving (ability sphere-grid-1) (about ?creature))
   =>
   (assert (todo (action add-counters) (object ?creature) (counters +1/+1 1))))

; "logical" takes the effect away as soon as a creature has no counters.
(defrule sphere-grid-unlock
   (logical (permanent (id ?p) (card sphere-grid) (controller ?c) (timestamp ?t) (left FALSE))
            (permanent (id ?creature) (controller ?c) (types $? Creature $?) (counters $?counters) (left FALSE))
            (test (> (counter-count +1/+1 ?counters) 0)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?creature)
                   (operations layer 6 add-keywords reach trample))))
