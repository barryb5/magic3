; oracle de8acabaf340
; Narset's Reversal
; Copy target instant or sorcery spell, then return it to its owner's hand. You may choose new targets for the copy.

(deffacts narsets-reversal
   (needs-target (card narsets-reversal)))

(defrule narsets-reversal-targets
   (picking (id ?id) (ability spell) (card narsets-reversal))
   (stack-item (id ?p) (card ~nil) (types $? Instant|Sorcery $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule narsets-reversal
   (resolving (ability spell) (card narsets-reversal) (controller ?c))
   (target (object ?p))
   =>
   (assert (todo (action copy) (object ?p) (player ?c)))
   (assert (todo (action move) (object ?p) (to hand))))
