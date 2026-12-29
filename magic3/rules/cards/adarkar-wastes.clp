; oracle d2254dd98594
; Adarkar Wastes
; {T}: Add {C}.
; {T}: Add {W} or {U}. This land deals 1 damage to you.

(deffacts adarkar-wastes
   (taps-for (card adarkar-wastes) (mana C))
   (taps-for (card adarkar-wastes) (mana W U) (ability pain)))
