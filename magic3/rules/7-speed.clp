; Speed (rule 702.179). The engine gives a player speed 1 once they control something with start your engines!

; Whenever one or more opponents lose life during your turn, if your speed is less than 4, your speed increases by 1. This
; ability triggers only once each turn. It comes from having speed, so it has no source.
(defrule speed-trigger
   (happened (id ?event) (action lose-life) (player ?p))
   (turn (active ?c&~?p))
   (player (id ?c) (speed ?speed&:(<= 1 ?speed 3)))
   (not (note (name speed-triggered) (player ?c)))
   =>
   (assert (note (name speed-triggered) (player ?c) (duration turn)))
   (assert (trigger-pending (ability speed) (controller ?c) (event ?event) (single TRUE))))

(defrule speed-resolve
   (resolving (ability speed) (controller ?c))
   (player (id ?c) (speed ?speed&:(< ?speed 4)))
   =>
   (assert (todo (action gain-speed) (player ?c) (amount 1))))
