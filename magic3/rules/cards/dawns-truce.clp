; oracle 4e640b53184e
; Dawn's Truce
; Gift a card (You may promise an opponent a gift as you cast this spell. If you do, they draw a card before its other effects.)
; You and permanents you control gain hexproof until end of turn. If the gift was promised, permanents you control also gain indestructible until end of turn.

(deffacts dawns-truce
   (cast-option (card dawns-truce) (name gift) (gift TRUE)))

(defrule dawns-truce-gift
   (resolving (ability spell) (card dawns-truce) (promised ?opponent&~nil))
   =>
   (assert (todo (action draw) (player ?opponent) (count 1))))

(defrule dawns-truce-you
   (resolving (ability spell) (card dawns-truce) (controller ?c))
   =>
   (assert (note (name player-hexproof) (data ?c) (duration turn))))

(defrule dawns-truce-permanents
   (resolving (ability spell) (card dawns-truce) (controller ?c) (timestamp ?t) (promised ?opponent))
   (permanent (id ?p) (controller ?c))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords hexproof (if (eq ?opponent nil) then (create$) else indestructible)))))
