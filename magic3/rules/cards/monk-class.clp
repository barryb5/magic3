; oracle c73b39e1ed18
; Monk Class
; (Gain the next level as a sorcery to add its ability.)
; The second spell you cast each turn costs {1} less to cast.
; {W}{U}: Level 2
; When this Class becomes level 2, return up to one target nonland permanent to its owner's hand.
; {1}{W}{U}: Level 3
; At the beginning of your upkeep, exile the top card of your library. For as long as it remains exiled, it has "You may cast this card from exile as long as you've cast another spell this turn."

(deffacts monk-class
   (needs-target (ability monk-class-2) (min 0)))

(defrule monk-class-discount
   (choosing (player ?c))
   (permanent (id ?p) (card monk-class) (controller ?c))
   (player (id ?c) (spells 1))
   =>
   (assert (cost-change (player ?c) (amount -1) (source ?p))))

(defrule monk-class-level-up
   (choosing (player ?c))
   (permanent (id ?p) (card monk-class) (controller ?c) (level ?level&1|2))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card monk-class) (speed sorcery)
                   (ability (if (= ?level 1) then monk-class-level-2 else monk-class-level-3))
                   (cost (if (= ?level 1) then (create$ W U) else (create$ 1 W U))))))

(defrule monk-class-level-up-resolve
   (resolving (ability ?ability&monk-class-level-2|monk-class-level-3) (source ?p))
   =>
   (assert (todo (action level-up) (object ?p) (amount (if (eq ?ability monk-class-level-2) then 2 else 3)))))

(defrule monk-class-2-trigger
   (happened (id ?event) (action level-up) (object ?p) (amount 2))
   (permanent (id ?p) (card monk-class) (controller ?c))
   =>
   (assert (trigger-pending (ability monk-class-2) (source ?p) (controller ?c) (event ?event))))

(defrule monk-class-2-targets
   (picking (id ?id) (ability monk-class-2))
   (permanent (id ?p) (types $?types&:(not (member$ Land ?types))))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule monk-class-2-resolve
   (resolving (ability monk-class-2))
   (target (object ?p))
   =>
   (assert (todo (action move) (object ?p) (to hand))))

(defrule monk-class-3-trigger
   (happened (id ?event) (action begin-step) (step upkeep) (player ?c))
   (permanent (id ?p) (card monk-class) (controller ?c) (level 3))
   =>
   (assert (trigger-pending (ability monk-class-3) (source ?p) (controller ?c) (event ?event))))

(defrule monk-class-3-resolve
   (resolving (ability monk-class-3) (controller ?c))
   =>
   (assert (todo (action exile-top) (player ?c) (count 1) (ability monk-class-exiled))))

(defrule monk-class-exiled
   (resolving (ability monk-class-exiled) (controller ?c))
   (chosen (object ?card))
   =>
   (assert (note (name monk-class) (data ?card ?c))))

; "You may cast this card from exile as long as you've cast another spell this turn."
(defrule monk-class-cast-exiled
   (choosing (player ?c))
   (note (name monk-class) (data ?card ?c))
   (zone-card (id ?card) (zone exile))
   (player (id ?c) (spells ?n&:(> ?n 0)))
   =>
   (assert (permit (player ?c) (object ?card) (duration choice))))
