; oracle ef99a3cd50fa
; Command Tower
; {T}: Add one mana of any color in your commander's color identity.

(defrule command-tower
   (choosing (player ?c))
   (permanent (id ?p) (card command-tower) (controller ?c) (tapped FALSE))
   (player (id ?c) (identity ?first $?rest))
   =>
   (assert (action (action mana) (player ?c) (object ?p) (card command-tower) (tap TRUE) (adds ?first ?rest))))
