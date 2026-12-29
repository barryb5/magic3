; oracle f225619799e1
; Cryptic Command
; Choose two —
; • Counter target spell.
; • Return target permanent to its owner's hand.
; • Tap all creatures your opponents control.
; • Draw a card.

(deffacts cryptic-command
   (modes (card cryptic-command) (min 2) (max 2))
   (mode (card cryptic-command) (number 1) (text "Counter target spell"))
   (mode (card cryptic-command) (number 2) (text "Return target permanent to its owner's hand"))
   (mode (card cryptic-command) (number 3) (text "Tap all creatures your opponents control"))
   (mode (card cryptic-command) (number 4) (text "Draw a card"))
   (needs-target (card cryptic-command) (mode 1) (slot 1))
   (needs-target (card cryptic-command) (mode 2) (slot 2)))

(defrule cryptic-command-targets-1
   (picking (id ?id) (ability spell) (card cryptic-command) (mode 1))
   (stack-item (id ?p) (card ~nil))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule cryptic-command-targets-2
   (picking (id ?id) (ability spell) (card cryptic-command) (mode 2))
   (permanent (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

; Saliences keep the modes in the order printed.
(defrule cryptic-command-counter
   (declare (salience 4))
   (resolving (ability spell) (card cryptic-command))
   (target (slot 1) (object ?p))
   =>
   (assert (todo (action counter) (object ?p))))

(defrule cryptic-command-return
   (declare (salience 3))
   (resolving (ability spell) (card cryptic-command))
   (target (slot 2) (object ?p))
   =>
   (assert (todo (action move) (object ?p) (to hand))))

(defrule cryptic-command-tap
   (declare (salience 2))
   (resolving (ability spell) (card cryptic-command) (controller ?c) (modes $? 3 $?))
   (permanent (id ?p) (controller ~?c) (types $? Creature $?))
   =>
   (assert (todo (action tap) (object ?p))))

(defrule cryptic-command-draw
   (declare (salience 1))
   (resolving (ability spell) (card cryptic-command) (controller ?c) (modes $? 4 $?))
   =>
   (assert (todo (action draw) (player ?c) (count 1))))
