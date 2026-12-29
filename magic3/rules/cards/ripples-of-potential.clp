; oracle 5f395604bb65
; Ripples of Potential
; Proliferate, then choose any number of permanents you control that had a counter put on them this way. Those permanents phase out. (To proliferate, choose any number of permanents and/or players, then give each another counter of each kind already there. Treat phased-out permanents and anything attached to them as though they don't exist until their controller's next turn.)

(defrule ripples-of-potential
   (resolving (ability spell) (card ripples-of-potential) (controller ?c))
   =>
   (assert (todo (action choose) (player ?c) (count 1000) (ability ripples-of-potential-proliferate)
                 (reason "Proliferate: give this another of each counter it has?"))))

(defrule ripples-of-potential-permanents
   (picking (id ?id) (ability ripples-of-potential-proliferate))
   (permanent (id ?p) (counters $?counters))
   (test (> (length$ (one-of-each ?counters)) 0))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule ripples-of-potential-players
   (picking (id ?id) (ability ripples-of-potential-proliferate))
   (player (id ?p) (poison ?n&:(> ?n 0)))
   =>
   (assert (may-pick (for ?id) (player ?p))))

(defrule ripples-of-potential-add-counters
   (resolving (ability ripples-of-potential-proliferate))
   (chosen (object ?p&~nil))
   (permanent (id ?p) (counters $?counters))
   =>
   (assert (todo (action add-counters) (object ?p) (counters (one-of-each ?counters)))))

(defrule ripples-of-potential-add-poison
   (resolving (ability ripples-of-potential-proliferate))
   (chosen (player ?p&~nil))
   =>
   (assert (todo (action add-poison) (player ?p) (amount 1))))

(defrule ripples-of-potential-then
   (resolving (ability ripples-of-potential-proliferate))
   (exists (chosen (object ~nil)))
   =>
   (assert (todo (action then) (ability ripples-of-potential-phase))))

(defrule ripples-of-potential-phase
   (resolving (ability ripples-of-potential-phase) (controller ?c))
   =>
   (bind ?all (create$))
   (do-for-all-facts ((?f permanent)) (and (eq ?f:controller ?c)
                                           (any-factp ((?d did)) (and (eq ?d:action add-counters) (eq ?d:object ?f:id))))
      (bind ?all (create$ ?all ?f:id)))
   (if (> (length$ ?all) 0) then
      (assert (todo (action choose) (player ?c) (count 1000) (objects ?all) (ability ripples-of-potential-phase-out)
                    (reason "Phase this out?")))))

(defrule ripples-of-potential-phase-out
   (resolving (ability ripples-of-potential-phase-out))
   (exists (chosen))
   =>
   (bind ?all (create$))
   (do-for-all-facts ((?f chosen)) TRUE (bind ?all (create$ ?all ?f:object)))
   (assert (todo (action phase-out) (objects ?all))))
