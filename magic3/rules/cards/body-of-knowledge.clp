; oracle d9fb40edab41
; Body of Knowledge
; Body of Knowledge's power and toughness are each equal to the number of cards in your hand.
; You have no maximum hand size.
; Whenever this creature is dealt damage, draw that many cards.

(deffacts body-of-knowledge
   (grants (card body-of-knowledge) (what hand-size)))

; "logical" takes the old effect away as soon as the hand changes.
(defrule body-of-knowledge-size
   (logical (permanent (id ?p) (card body-of-knowledge) (controller ?c) (timestamp ?t) (left FALSE))
            (player (id ?c) (hand ?n)))
   =>
   (assert (effect (source ?p) (timestamp ?t) (duration source) (affects ?p)
                   (operations layer 7a power ?n toughness ?n))))

(defrule body-of-knowledge-1-trigger
   (happened (id ?event) (action damage) (object ?p) (amount ?n))
   (permanent (id ?p) (card body-of-knowledge) (controller ?c))
   =>
   (assert (trigger-pending (ability body-of-knowledge-1) (source ?p) (controller ?c) (event ?event) (about ?n))))

(defrule body-of-knowledge-1-resolve
   (resolving (ability body-of-knowledge-1) (controller ?c) (about ?n))
   =>
   (assert (todo (action draw) (player ?c) (count ?n))))
