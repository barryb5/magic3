; oracle b61c9094e46e
; Wave Goodbye
; Return each creature without a +1/+1 counter on it to its owner's hand.

(defrule wave-goodbye
   (resolving (ability spell) (card wave-goodbye))
   (permanent (id ?p) (types $? Creature $?) (counters $?counters))
   (test (= (counter-count +1/+1 ?counters) 0))
   =>
   (assert (todo (action move) (object ?p) (to hand))))
