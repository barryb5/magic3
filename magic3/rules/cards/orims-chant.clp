; oracle aad43528b643
; Orim's Chant
; Kicker {W} (You may pay an additional {W} as you cast this spell.)
; Target player can't cast spells this turn. If this spell was kicked, creatures can't attack this turn.

; What cant-cast and cant-attack do is in 2-shared.clp.
(deffacts orims-chant
   (needs-target (card orims-chant))
   (cast-option (card orims-chant) (name kicker) (cost W)))

(defrule orims-chant-targets
   (picking (id ?id) (ability spell) (card orims-chant))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (player ?p))))

(defrule orims-chant
   (resolving (ability spell) (card orims-chant))
   (target (player ?p))
   =>
   (assert (note (name cant-cast) (data ?p) (duration turn))))

(defrule orims-chant-kicked
   (resolving (ability spell) (card orims-chant) (paid kicker))
   =>
   (assert (note (name cant-attack) (duration turn))))
