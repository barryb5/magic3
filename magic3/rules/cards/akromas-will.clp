; oracle 036aef4e4be4
; Akroma's Will
; Choose one. If you control a commander as you cast this spell, you may choose both instead.
; • Creatures you control gain flying, vigilance, and double strike until end of turn.
; • Creatures you control gain lifelink, indestructible, and protection from each color until end of turn.

(deffacts akromas-will
   (modes (card akromas-will) (min 1) (max 1))
   (mode (card akromas-will) (number 1) (text "Creatures you control gain flying, vigilance, and double strike"))
   (mode (card akromas-will) (number 2) (text "Creatures you control gain lifelink, indestructible, and protection from each color")))

(defrule akromas-will-both
   ?action <- (action (action cast) (card akromas-will) (player ?c) (most nil))
   (exists (permanent (controller ?c) (commander TRUE)))
   =>
   (modify ?action (most 2)))

(defrule akromas-will-1
   (resolving (ability spell) (card akromas-will) (controller ?c) (modes $? 1 $?)
              (timestamp ?t))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords flying vigilance double-strike))))

(defrule akromas-will-2
   (resolving (ability spell) (card akromas-will) (controller ?c) (modes $? 2 $?)
              (timestamp ?t))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords lifelink indestructible
                               protection-from-W protection-from-U protection-from-B protection-from-R
                               protection-from-G))))
