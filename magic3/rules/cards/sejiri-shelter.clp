; oracle 856ce5f97b75
; Sejiri Shelter
; Target creature you control gains protection from the color of your choice until end of turn.

(deffacts sejiri-shelter
   (needs-target (card sejiri-shelter)))

(defrule sejiri-shelter-targets
   (picking (id ?id) (ability spell) (card sejiri-shelter) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule sejiri-shelter
   (resolving (ability spell) (card sejiri-shelter) (controller ?c))
   (target)
   =>
   (assert (todo (action choose-color) (player ?c) (ability sejiri-shelter-protect))))

(defrule sejiri-shelter-protect
   (resolving (ability sejiri-shelter-protect) (color ?color) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords (sym-cat protection-from- ?color)))))
