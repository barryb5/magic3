; oracle 03c7ae8fb4c3
; Swords to Plowshares
; Exile target creature. Its controller gains life equal to its power.

(deffacts swords-to-plowshares
   (needs-target (card swords-to-plowshares)))

(defrule swords-to-plowshares-targets
   (picking (id ?id) (ability spell) (card swords-to-plowshares))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule swords-to-plowshares
   (resolving (ability spell) (card swords-to-plowshares))
   (target (object ?p))
   (permanent (id ?p) (controller ?o) (power ?power))
   =>
   (assert (todo (action move) (object ?p) (to exile)))
   (assert (todo (action gain-life) (player ?o) (amount (max ?power 0)))))
