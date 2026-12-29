; oracle eb0023ce516e
; Evolving Wilds
; {T}, Sacrifice this land: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.

(defrule evolving-wilds-1
   (choosing (player ?c))
   (permanent (id ?p) (card evolving-wilds) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card evolving-wilds) (ability evolving-wilds-1)
                   (tap TRUE) (sacrifice TRUE))))

(defrule evolving-wilds-1-resolve
   (resolving (ability evolving-wilds-1) (controller ?c))
   =>
   (assert (todo (action search) (player ?c) (count 1) (types Land) (supertypes Basic) (to battlefield)
                 (tapped TRUE))))
