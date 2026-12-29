; oracle bb3558f4911f
; Press the Enemy
; Return target spell or nonland permanent an opponent controls to its owner's hand. You may cast an instant or sorcery spell with equal or lesser mana value from your hand without paying its mana cost.

(deffacts press-the-enemy
   (needs-target (card press-the-enemy)))

(defrule press-the-enemy-targets
   (picking (id ?id) (ability spell) (card press-the-enemy) (controller ?c))
   (or (stack-item (id ?p) (card ~nil) (controller ~?c))
       (permanent (id ?p) (controller ~?c) (types $?types&:(not (member$ Land ?types)))))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule press-the-enemy
   (resolving (ability spell) (card press-the-enemy) (controller ?c))
   (target (object ?p))
   (or (stack-item (id ?p) (mana-value ?value)) (permanent (id ?p) (mana-value ?value)))
   =>
   (assert (todo (action move) (object ?p) (to hand)))
   (assert (todo (action cast) (player ?c) (types Instant Sorcery) (amount ?value))))
