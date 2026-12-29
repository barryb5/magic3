; oracle d5f8d5f6404a
; Flare of Fortitude
; You may sacrifice a nontoken white creature rather than pay this spell's mana cost.
; Until end of turn, your life total can't change, and permanents you control gain hexproof and indestructible.

(deffacts flare-of-fortitude
   (cast-option (card flare-of-fortitude) (name sacrifice) (instead TRUE) (pay-with nontoken-white-creature))
   (object-cost (ability nontoken-white-creature) (does sacrifice)))

(defrule flare-of-fortitude-cost
   (picking (id ?id) (ability nontoken-white-creature) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?) (colors $? W $?) (token FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule flare-of-fortitude-life
   (resolving (ability spell) (card flare-of-fortitude) (controller ?c))
   =>
   (assert (note (name life-cant-change) (data ?c) (duration turn))))

(defrule flare-of-fortitude-permanents
   (resolving (ability spell) (card flare-of-fortitude) (controller ?c) (timestamp ?t))
   (permanent (id ?p) (controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords hexproof indestructible))))
