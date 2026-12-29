; oracle ab783fae342c
; Inspiring Call
; Draw a card for each creature you control with a +1/+1 counter on it. Those creatures gain indestructible until end of turn. (Damage and effects that say "destroy" don't destroy them.)

(defrule inspiring-call
   (resolving (ability spell) (card inspiring-call) (controller ?c) (timestamp ?t))
   (permanent (id ?p) (controller ?c) (types $? Creature $?) (counters $?counters))
   (test (> (counter-count +1/+1 ?counters) 0))
   =>
   (assert (todo (action draw) (player ?c) (count 1)))
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords indestructible))))
