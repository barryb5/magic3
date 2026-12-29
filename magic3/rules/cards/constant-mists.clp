; oracle 141b58e87ca9
; Constant Mists
; Buyback—Sacrifice a land. (You may sacrifice a land in addition to any other costs as you cast this spell. If you do, put this card into your hand as it resolves.)
; Prevent all combat damage that would be dealt this turn.

(deffacts constant-mists
   (cast-option (card constant-mists) (name buyback) (pay-with any-land)))

(defrule constant-mists
   (resolving (ability spell) (card constant-mists))
   =>
   (assert (prevention (combat TRUE) (duration turn))))

(defrule constant-mists-buyback
   (resolving (ability spell) (card constant-mists) (object ?spell) (paid buyback))
   =>
   (assert (todo (action move) (object ?spell) (to hand))))
