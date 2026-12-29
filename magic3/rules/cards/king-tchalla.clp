; oracle 7f566efc6c97
; King T'Challa
; Flash
; Whenever a player draws their second card each turn, you draw a card.
; {4}{W}{U}: Transform King T'Challa. Activate only as a sorcery.

; The engine handles flash.
(defrule king-tchalla-1-trigger
   (happened (id ?event) (action draw-card) (nth 2))
   (permanent (id ?p) (card king-tchalla) (controller ?c) (left FALSE))
   =>
   (assert (trigger-pending (ability king-tchalla-1) (source ?p) (controller ?c) (event ?event))))

(defrule king-tchalla-1-resolve
   (resolving (ability king-tchalla-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))

(defrule king-tchalla-2
   (choosing (player ?c))
   (permanent (id ?p) (card king-tchalla) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card king-tchalla) (ability king-tchalla-2)
                   (cost 4 W U) (speed sorcery))))

; Naming the card means it can't turn itself back over if this ability is copied (rule 701.27f).
(defrule king-tchalla-2-resolve
   (resolving (ability king-tchalla-2) (source ?p))
   (permanent (id ?p) (card king-tchalla))
   =>
   (assert (todo (action transform) (object ?p))))
