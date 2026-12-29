; oracle 1c66fb500faf
; Farewell
; Choose one or more —
; • Exile all artifacts.
; • Exile all creatures.
; • Exile all enchantments.
; • Exile all graveyards.

(deffacts farewell
   (modes (card farewell) (min 1) (max 4))
   (mode (card farewell) (number 1) (text "Exile all artifacts"))
   (mode (card farewell) (number 2) (text "Exile all creatures"))
   (mode (card farewell) (number 3) (text "Exile all enchantments"))
   (mode (card farewell) (number 4) (text "Exile all graveyards")))

(defrule farewell-1
   (resolving (ability spell) (card farewell) (modes $? 1 $?))
   (permanent (id ?p) (types $? Artifact $?))
   =>
   (assert (todo (action move) (object ?p) (to exile))))

(defrule farewell-2
   (resolving (ability spell) (card farewell) (modes $? 2 $?))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (todo (action move) (object ?p) (to exile))))

(defrule farewell-3
   (resolving (ability spell) (card farewell) (modes $? 3 $?))
   (permanent (id ?p) (types $? Enchantment $?))
   =>
   (assert (todo (action move) (object ?p) (to exile))))

(defrule farewell-4
   (resolving (ability spell) (card farewell) (modes $? 4 $?))
   (zone-card (id ?p) (zone graveyard))
   =>
   (assert (todo (action move) (object ?p) (to exile))))
