; oracle 320f10422dad
; Selfless Spirit
; Flying
; Sacrifice this creature: Creatures you control gain indestructible until end of turn.

(defrule selfless-spirit-1
   (choosing (player ?c))
   (permanent (id ?p) (card selfless-spirit) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card selfless-spirit)
                   (ability selfless-spirit-1) (sacrifice TRUE))))

(defrule selfless-spirit-1-resolve
   (resolving (ability selfless-spirit-1) (controller ?c) (timestamp ?t))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords indestructible))))
