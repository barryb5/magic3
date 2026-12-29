; oracle a0e3fd677708
; Fortified Village
; As this land enters, you may reveal a Forest or Plains card from your hand. If you don't, this land enters tapped.
; {T}: Add {G} or {W}.

(deffacts fortified-village
   (enters-tapped-unless (card fortified-village) (reveal Forest Plains))
   (taps-for (card fortified-village) (mana G W)))
