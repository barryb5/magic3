; oracle 5c07262fa092
; Final Showdown
; Spree (Choose one or more additional costs.)
; + {1} — All creatures lose all abilities until end of turn.
; + {1} — Choose a creature you control. It gains indestructible until end of turn.
; + {3}{W}{W} — Destroy all creatures.

(deffacts final-showdown
   (modes (card final-showdown) (min 1) (max 3))
   (mode (card final-showdown) (number 1) (text "All creatures lose all abilities until end of turn") (cost 1))
   (mode (card final-showdown) (number 2) (text "Choose a creature you control. It gains indestructible until end of turn") (cost 1))
   (mode (card final-showdown) (number 3) (text "Destroy all creatures") (cost 3 W W)))

; Saliences keep the modes in the order printed.
(defrule final-showdown-1
   (declare (salience 3))
   (resolving (ability spell) (card final-showdown) (modes $? 1 $?) (timestamp ?t))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p) (operations layer 6 lose-all TRUE))))

(defrule final-showdown-2
   (declare (salience 2))
   (resolving (ability spell) (card final-showdown) (controller ?c) (modes $? 2 $?))
   =>
   (assert (todo (action choose) (player ?c) (count 1) (least 1) (ability final-showdown-protect)
                 (reason "Choose a creature to gain indestructible."))))

(defrule final-showdown-2-choices
   (picking (id ?id) (ability final-showdown-protect) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule final-showdown-protect
   (resolving (ability final-showdown-protect) (timestamp ?t))
   (chosen (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords indestructible))))

(defrule final-showdown-3
   (declare (salience 1))
   (resolving (ability spell) (card final-showdown) (modes $? 3 $?))
   =>
   (assert (todo (action then) (ability final-showdown-destroy))))

(defrule final-showdown-destroy
   (resolving (ability final-showdown-destroy))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (todo (action destroy) (object ?p))))
