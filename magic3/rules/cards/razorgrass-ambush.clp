; oracle 3163dd111fcd
; Razorgrass Ambush
; Razorgrass Ambush deals 3 damage to target attacking or blocking creature.

(deffacts razorgrass-ambush
   (needs-target (card razorgrass-ambush)))

(defrule razorgrass-ambush-targets
   (picking (id ?id) (ability spell) (card razorgrass-ambush))
   (or (permanent (id ?p) (attacking ~nil)) (permanent (id ?p) (blocking ~nil)))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule razorgrass-ambush
   (resolving (ability spell) (card razorgrass-ambush) (object ?spell))
   (target (object ?p))
   =>
   (assert (todo (action damage) (source ?spell) (object ?p) (amount 3))))
