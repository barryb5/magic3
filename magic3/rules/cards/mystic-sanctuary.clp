; oracle e2e5754dc358
; Mystic Sanctuary
; ({T}: Add {U}.)
; This land enters tapped unless you control three or more other Islands.
; When this land enters untapped, you may put target instant or sorcery card from your graveyard on top of your library.

; It makes {U} because it is an Island, which the engine handles.
(deffacts mystic-sanctuary
   (needs-target (ability mystic-sanctuary-1)))

(defrule mystic-sanctuary-tapped
   (entering (line ?line) (card mystic-sanctuary) (controller ?c))
   (not (and (permanent (id ?x) (controller ?c) (subtypes $? Island $?))
             (permanent (id ?y&~?x) (controller ?c) (subtypes $? Island $?))
             (permanent (id ?z&~?x&~?y) (controller ?c) (subtypes $? Island $?))))
   =>
   (propose-tapped ?line))

(defrule mystic-sanctuary-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card mystic-sanctuary) (controller ?c) (tapped FALSE))
   =>
   (assert (trigger-pending (ability mystic-sanctuary-1) (source ?p) (controller ?c) (event ?event))))

(defrule mystic-sanctuary-1-targets
   (picking (id ?id) (ability mystic-sanctuary-1) (controller ?c))
   (zone-card (id ?card) (zone graveyard) (owner ?c) (types $? Instant|Sorcery $?))
   =>
   (assert (may-pick (for ?id) (object ?card))))

(defrule mystic-sanctuary-1-resolve
   (resolving (ability mystic-sanctuary-1) (controller ?c))
   =>
   (assert (todo (action offer) (player ?c) (ability mystic-sanctuary-return)
                 (reason "Put the card on top of your library?"))))

(defrule mystic-sanctuary-return
   (resolving (ability mystic-sanctuary-return))
   (target (object ?card))
   =>
   (assert (todo (action move) (object ?card) (to library))))
