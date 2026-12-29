; oracle 596667e8b1ef
; Gossamer Chains
; Return this enchantment to its owner's hand: Prevent all combat damage that would be dealt by target unblocked creature this turn.

(deffacts gossamer-chains
   (needs-target (ability gossamer-chains-1)))

(defrule gossamer-chains-1
   (choosing (player ?c))
   (permanent (id ?p) (card gossamer-chains) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card gossamer-chains) (ability gossamer-chains-1)
                   (to-hand TRUE))))

(defrule gossamer-chains-1-targets
   (picking (id ?id) (ability gossamer-chains-1))
   (permanent (id ?p) (attacking ~nil) (blocked FALSE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule gossamer-chains-1-resolve
   (resolving (ability gossamer-chains-1))
   (target (object ?p))
   =>
   (assert (prevention (from ?p) (combat TRUE) (duration turn))))
