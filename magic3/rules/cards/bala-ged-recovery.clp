; oracle 4c76bdf975e7
; Bala Ged Recovery
; Return target card from your graveyard to your hand.

(deffacts bala-ged-recovery
   (needs-target (card bala-ged-recovery)))

(defrule bala-ged-recovery-targets
   (picking (id ?id) (ability spell) (card bala-ged-recovery) (controller ?c))
   (zone-card (id ?p) (zone graveyard) (owner ?c))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule bala-ged-recovery
   (resolving (ability spell) (card bala-ged-recovery))
   (target (object ?p))
   =>
   (assert (todo (action move) (object ?p) (to hand))))
