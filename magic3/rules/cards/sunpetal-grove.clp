; oracle 3c3c38cad1ee
; Sunpetal Grove
; This land enters tapped unless you control a Forest or a Plains.
; {T}: Add {G} or {W}.

(deffacts sunpetal-grove
   (taps-for (card sunpetal-grove) (mana G W)))

(defrule sunpetal-grove-tapped
   (entering (line ?line) (card sunpetal-grove) (controller ?c))
   (not (permanent (controller ?c) (subtypes $? Forest|Plains $?)))
   =>
   (propose-tapped ?line))
