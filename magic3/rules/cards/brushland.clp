; oracle 0cbbde32df5a
; Brushland
; {T}: Add {C}.
; {T}: Add {G} or {W}. This land deals 1 damage to you.

(deffacts brushland
   (taps-for (card brushland) (mana C))
   (taps-for (card brushland) (mana G W) (ability pain)))
