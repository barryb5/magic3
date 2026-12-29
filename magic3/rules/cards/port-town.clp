; oracle 0107ea888c21
; Port Town
; As this land enters, you may reveal a Plains or Island card from your hand. If you don't, this land enters tapped.
; {T}: Add {W} or {U}.

(deffacts port-town
   (enters-tapped-unless (card port-town) (reveal Plains Island))
   (taps-for (card port-town) (mana W U)))
