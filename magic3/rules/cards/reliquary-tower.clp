; oracle 55cfe3fe96d4
; Reliquary Tower
; You have no maximum hand size.
; {T}: Add {C}.

(deffacts reliquary-tower
   (grants (card reliquary-tower) (what hand-size))
   (taps-for (card reliquary-tower) (mana C)))
