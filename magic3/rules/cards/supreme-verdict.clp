; oracle d3ee91b20ebd
; Supreme Verdict
; This spell can't be countered.
; Destroy all creatures.

(deffacts supreme-verdict
   (cant-be-countered (card supreme-verdict)))

(defrule supreme-verdict
   (resolving (ability spell) (card supreme-verdict))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (todo (action destroy) (object ?p))))
