; oracle c4a411dd6f77
; Stuck in Summoner's Sanctum
; Flash
; Enchant artifact or creature
; When this Aura enters, tap enchanted permanent.
; Enchanted permanent doesn't untap during its controller's untap step and its activated abilities can't be activated.

; The engine handles flash.
(deffacts stuck-in-summoners-sanctum
   (enchant (card stuck-in-summoners-sanctum) (types Artifact Creature))
   (attached-cant (card stuck-in-summoners-sanctum) (what untap))
   (attached-cant (card stuck-in-summoners-sanctum) (what activate)))

(defrule stuck-in-summoners-sanctum-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card stuck-in-summoners-sanctum) (controller ?c) (attached-to ?host))
   =>
   (assert (trigger-pending (ability stuck-in-summoners-sanctum-1) (source ?p) (controller ?c) (event ?event)
                            (about ?host))))

; It taps what the Aura is on now, or if the Aura has gone, what it entered on.
(defrule stuck-in-summoners-sanctum-1-resolve
   (resolving (ability stuck-in-summoners-sanctum-1) (source ?p) (about ?first))
   =>
   (bind ?host ?first)
   (do-for-fact ((?f permanent)) (eq ?f:id ?p) (bind ?host ?f:attached-to))
   (assert (todo (action tap) (object ?host))))
