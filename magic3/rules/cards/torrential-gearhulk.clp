; oracle 6e6cb02202ee
; Torrential Gearhulk
; Flash
; When this creature enters, you may cast target instant card from your graveyard without paying its mana cost. If that spell would be put into your graveyard, exile it instead.

; The engine handles flash.
(deffacts torrential-gearhulk
   (needs-target (ability torrential-gearhulk-1)))

(defrule torrential-gearhulk-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card torrential-gearhulk) (controller ?c))
   =>
   (assert (trigger-pending (ability torrential-gearhulk-1) (source ?p) (controller ?c) (event ?event))))

(defrule torrential-gearhulk-1-targets
   (picking (id ?id) (ability torrential-gearhulk-1) (controller ?c))
   (zone-card (id ?card) (zone graveyard) (owner ?c) (types $? Instant $?))
   =>
   (assert (may-pick (for ?id) (object ?card))))

(defrule torrential-gearhulk-1-resolve
   (resolving (ability torrential-gearhulk-1) (controller ?c))
   (target (object ?card))
   =>
   (assert (todo (action cast) (player ?c) (object ?card) (exile TRUE))))
