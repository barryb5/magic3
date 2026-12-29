; oracle b2da03d15086
; Bountiful Promenade
; This land enters tapped unless you have two or more opponents.
; {T}: Add {G} or {W}.

(deffacts bountiful-promenade
   (taps-for (card bountiful-promenade) (mana G W)))

(defrule bountiful-promenade-tapped
   (entering (line ?line) (card bountiful-promenade) (controller ?c))
   (not (and (player (id ?a&~?c)) (player (id ?b&~?a&~?c))))
   =>
   (propose-tapped ?line))
