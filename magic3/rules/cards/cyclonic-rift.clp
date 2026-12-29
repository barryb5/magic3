; oracle c6622e2c086f
; Cyclonic Rift
; Return target nonland permanent you don't control to its owner's hand.
; Overload {6}{U} (You may cast this spell for its overload cost. If you do, change "target" in its text to "each.")

(deffacts cyclonic-rift
   (needs-target (card cyclonic-rift) (without overload))
   (cast-option (card cyclonic-rift) (name overload) (cost 6 U) (instead TRUE)))

(defrule cyclonic-rift-targets
   (picking (id ?id) (ability spell) (card cyclonic-rift) (controller ?c))
   (permanent (id ?p) (controller ~?c) (types $?types&:(not (member$ Land ?types))))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule cyclonic-rift
   (resolving (ability spell) (card cyclonic-rift))
   (target (object ?p))
   =>
   (assert (todo (action move) (object ?p) (to hand))))

(defrule cyclonic-rift-overload
   (resolving (ability spell) (card cyclonic-rift) (controller ?c) (paid overload))
   (permanent (id ?p) (controller ~?c) (types $?types&:(not (member$ Land ?types))))
   =>
   (assert (todo (action move) (object ?p) (to hand))))
