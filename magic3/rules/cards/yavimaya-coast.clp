; oracle ca031f5ef566
; Yavimaya Coast
; {T}: Add {C}.
; {T}: Add {G} or {U}. This land deals 1 damage to you.

(deffacts yavimaya-coast
   (taps-for (card yavimaya-coast) (mana C))
   (taps-for (card yavimaya-coast) (mana G U) (ability pain)))
