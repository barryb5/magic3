; oracle d23be17f3e5c
; Noble Hierarch
; Exalted (Whenever a creature you control attacks alone, that creature gets +1/+1 until end of turn.)
; {T}: Add {G}, {W}, or {U}.

; Exalted is in 3-keywords.clp.
(deffacts noble-hierarch
   (taps-for (card noble-hierarch) (mana G W U)))
