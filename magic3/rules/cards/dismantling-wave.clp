; oracle 496112cb4485
; Dismantling Wave
; For each opponent, destroy up to one target artifact or enchantment that player controls.
; Cycling {6}{W}{W} ({6}{W}{W}, Discard this card: Draw a card.)
; When you cycle this card, destroy all artifacts and enchantments.

(deffacts dismantling-wave
   (needs-target (card dismantling-wave) (min 0) (each-opponent TRUE))
   (hand-ability (card dismantling-wave) (does cycling) (cost 6 W W)))

(defrule dismantling-wave-targets
   (picking (id ?id) (ability spell) (card dismantling-wave))
   (permanent (id ?p) (types $? Artifact|Enchantment $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule dismantling-wave
   (resolving (ability spell) (card dismantling-wave))
   (target (object ?p))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule dismantling-wave-cycled
   (happened (id ?event) (action activate) (ability cycling) (card dismantling-wave) (object ?card) (player ?c))
   =>
   (assert (trigger-pending (ability dismantling-wave-1) (source ?card) (controller ?c) (event ?event))))

(defrule dismantling-wave-1-resolve
   (resolving (ability dismantling-wave-1))
   (permanent (id ?p) (types $? Artifact|Enchantment $?))
   =>
   (assert (todo (action destroy) (object ?p))))
