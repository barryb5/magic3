; oracle 616b903e97ac
; Noxious Revival
; ({G/P} can be paid with either {G} or 2 life.)
; Put target card from a graveyard on top of its owner's library.

(deffacts noxious-revival
   (needs-target (card noxious-revival)))

(defrule noxious-revival-targets
   (picking (id ?id) (ability spell) (card noxious-revival))
   (zone-card (id ?p) (zone graveyard))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule noxious-revival
   (resolving (ability spell) (card noxious-revival))
   (target (object ?p))
   =>
   (assert (todo (action move) (object ?p) (to library))))
