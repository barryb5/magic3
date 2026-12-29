; oracle d8c2620e6f09
; Aetherspouts
; For each attacking creature, its owner puts it on their choice of the top or bottom of their library.

(defrule aetherspouts
   (resolving (ability spell) (card aetherspouts))
   =>
   (bind ?all (create$))
   (do-for-all-facts ((?f permanent)) (neq ?f:attacking nil) (bind ?all (create$ ?all ?f:id)))
   (assert (todo (action to-library) (objects ?all))))
