; oracle 43c5c7a49bab
; Sab-Sunen, Luxa Embodied
; Reach, trample, indestructible
; Sab-Sunen can't attack or block unless it has an even number of counters on it. (Zero is even.)
; At the beginning of your first main phase, put a +1/+1 counter on Sab-Sunen. Then if it has an odd number of counters on it, draw two cards.

(defrule sab-sunen-cant-attack-or-block
   ?action <- (action (action attack|block) (object ?p))
   (permanent (id ?p) (card sab-sunen-luxa-embodied) (counters $?counters))
   (test (oddp (all-counters ?counters)))
   =>
   (retract ?action))

(defrule sab-sunen-1-trigger
   (happened (id ?event) (action begin-step) (step main-1) (player ?c))
   (permanent (id ?p) (card sab-sunen-luxa-embodied) (controller ?c))
   =>
   (assert (trigger-pending (ability sab-sunen-1) (source ?p) (controller ?c) (event ?event))))

(defrule sab-sunen-1-resolve
   (resolving (ability sab-sunen-1) (source ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1)))
   (assert (todo (action then) (ability sab-sunen-draw))))

(defrule sab-sunen-draw
   (resolving (ability sab-sunen-draw) (source ?p) (controller ?c))
   (permanent (id ?p) (counters $?counters))
   (test (oddp (all-counters ?counters)))
   =>
   (assert (todo (action draw) (player ?c) (count 2))))
