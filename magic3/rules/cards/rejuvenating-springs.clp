; oracle 1d60a348b15c
; Rejuvenating Springs
; This land enters tapped unless you have two or more opponents.
; {T}: Add {G} or {U}.

(deffacts rejuvenating-springs
   (taps-for (card rejuvenating-springs) (mana G U)))

(defrule rejuvenating-springs-tapped
   (entering (line ?line) (card rejuvenating-springs) (controller ?c))
   (not (and (player (id ?a&~?c)) (player (id ?b&~?a&~?c))))
   =>
   (propose-tapped ?line))
