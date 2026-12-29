; oracle 292722c032fd
; Black Panther, Hope Enduring
; Flash
; Double strike
; Prevent all damage that would be dealt to Black Panther.
; Whenever Black Panther deals combat damage to a player, draw a card.

; The engine handles flash, and combat handles double strike.
(defrule black-panther-hope-enduring-prevents
   ?line <- (todo (action damage) (object ?p))
   (permanent (id ?p) (card black-panther-hope-enduring))
   =>
   (retract ?line))

(defrule black-panther-hope-enduring-1-trigger
   (happened (id ?event) (action damage) (combat TRUE) (source ?p) (player ~nil))
   (permanent (id ?p) (card black-panther-hope-enduring) (controller ?c))
   =>
   (assert (trigger-pending (ability black-panther-hope-enduring-1) (source ?p) (controller ?c) (event ?event))))

(defrule black-panther-hope-enduring-1-resolve
   (resolving (ability black-panther-hope-enduring-1) (controller ?c))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))
