; oracle 70838237ecfa
; Cut a Deal
; Each opponent draws a card, then you draw a card for each opponent who drew a card this way.

(defrule cut-a-deal
   (resolving (ability spell) (card cut-a-deal) (controller ?c))
   (player (id ?opponent&~?c))
   =>
   (assert (todo (action draw) (player ?opponent) (count 1))))

(defrule cut-a-deal-then
   (resolving (ability spell) (card cut-a-deal))
   =>
   (assert (todo (action then) (ability cut-a-deal-you))))

(defrule cut-a-deal-you
   (resolving (ability cut-a-deal-you) (controller ?c))
   (player (id ?opponent&~?c))
   (exists (did (action draw-card) (player ?opponent)))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))
