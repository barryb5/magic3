; oracle 0ff8e45e0c49
; Flooded Grove
; {T}: Add {C}.
; {G/U}, {T}: Add {G}{G}, {G}{U}, or {U}{U}.

(deffacts flooded-grove
   (taps-for (card flooded-grove) (mana C))
   (taps-for (card flooded-grove) (mana GG GU UU) (cost G/U)))
