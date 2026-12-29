; oracle 10c99ca86c49
; Delay
; Counter target spell. If the spell is countered this way, exile it with three time counters on it instead of putting it into its owner's graveyard. If it doesn't have suspend, it gains suspend. (At the beginning of its owner's upkeep, they remove a time counter. When the last is removed, they may play it without paying its mana cost. If it's a creature, it has haste.)

; Suspend is in 3-keywords.clp.
(deffacts delay
   (needs-target (card delay)))

(defrule delay-targets
   (picking (id ?id) (ability spell) (card delay))
   (stack-item (id ?p) (card ~nil))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule delay
   (resolving (ability spell) (card delay))
   (target (object ?p))
   =>
   (assert (todo (action counter) (object ?p) (to exile) (counters time 3) (suspend TRUE))))
