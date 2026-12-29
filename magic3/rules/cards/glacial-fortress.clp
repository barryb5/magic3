; oracle 9cf4af362b7c
; Glacial Fortress
; This land enters tapped unless you control a Plains or an Island.
; {T}: Add {W} or {U}.

(deffacts glacial-fortress
   (taps-for (card glacial-fortress) (mana W U)))

(defrule glacial-fortress-tapped
   (entering (line ?line) (card glacial-fortress) (controller ?c))
   (not (permanent (controller ?c) (subtypes $? Plains|Island $?)))
   =>
   (propose-tapped ?line))
