; oracle 3a0b8061274b
; Jwari Disruption
; Counter target spell unless its controller pays {1}.

(deffacts jwari-disruption
   (needs-target (card jwari-disruption)))

(defrule jwari-disruption-targets
   (picking (id ?id) (ability spell) (card jwari-disruption))
   (stack-item (id ?p) (card ~nil))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule jwari-disruption
   (resolving (ability spell) (card jwari-disruption))
   (target (object ?p))
   (stack-item (id ?p) (controller ?o))
   =>
   (assert (todo (action offer) (player ?o) (cost 1) (otherwise jwari-disruption-counter)
                 (reason "Pay {1}, or your spell is countered."))))

(defrule jwari-disruption-counter
   (resolving (ability jwari-disruption-counter))
   (target (object ?p))
   =>
   (assert (todo (action counter) (object ?p))))
