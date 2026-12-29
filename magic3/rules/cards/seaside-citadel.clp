; oracle 8252998ceba8
; Seaside Citadel
; This land enters tapped.
; {T}: Add {G}, {W}, or {U}.

(deffacts seaside-citadel
   (enters-tapped (card seaside-citadel))
   (taps-for (card seaside-citadel) (mana G W U)))
