; oracle e1050c387c80
; Temple of Mystery
; This land enters tapped.
; When this land enters, scry 1. (Look at the top card of your library. You may put that card on the bottom.)
; {T}: Add {G} or {U}.

(deffacts temple-of-mystery
   (enters-tapped (card temple-of-mystery))
   (taps-for (card temple-of-mystery) (mana G U)))

(defrule temple-of-mystery-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card temple-of-mystery) (controller ?c))
   =>
   (assert (trigger-pending (ability temple-of-mystery-1) (source ?p) (controller ?c) (event ?event))))

(defrule temple-of-mystery-1-resolve
   (resolving (ability temple-of-mystery-1) (controller ?c))
   =>
   (assert (todo (action scry) (player ?c) (count 1))))
