; oracle f8a9f29fcb2b
; Obscuring Haze
; If you control a commander, you may cast this spell without paying its mana cost.
; Prevent all damage that would be dealt this turn by creatures your opponents control.

(deffacts obscuring-haze
   (cast-option (card obscuring-haze) (name free) (instead TRUE)))

(defrule obscuring-haze-needs-a-commander
   ?action <- (action (action cast) (card obscuring-haze) (paid free) (player ?c))
   (not (permanent (controller ?c) (commander TRUE)))
   =>
   (retract ?action))

(defrule obscuring-haze
   (resolving (ability spell) (card obscuring-haze) (controller ?c))
   =>
   (assert (note (name obscuring-haze) (data ?c) (duration turn))))

; It also covers creatures that arrive later in the turn.
(defrule obscuring-haze-prevents
   (note (name obscuring-haze) (data ?c))
   ?line <- (todo (action damage) (source ?source))
   (permanent (id ?source) (controller ~?c) (types $? Creature $?))
   =>
   (retract ?line))
