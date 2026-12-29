; oracle d78f07fefc90
; Jwari Ruins
; This land enters tapped.
; {T}: Add {U}.

(deffacts jwari-ruins
   (enters-tapped (card jwari-ruins))
   (taps-for (card jwari-ruins) (mana U)))
