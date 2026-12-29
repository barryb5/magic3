; oracle 5f6e42d648b5
; Aetherize
; Return all attacking creatures to their owner's hand.

(defrule aetherize
   (resolving (ability spell) (card aetherize))
   (permanent (id ?p) (attacking ~nil))
   =>
   (assert (todo (action move) (object ?p) (to hand))))
