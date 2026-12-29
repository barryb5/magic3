; oracle 5f6205efe94b
; Austere Command
; Choose two —
; • Destroy all artifacts.
; • Destroy all enchantments.
; • Destroy all creatures with mana value 3 or less.
; • Destroy all creatures with mana value 4 or greater.

(deffacts austere-command
   (modes (card austere-command) (min 2) (max 2))
   (mode (card austere-command) (number 1) (text "Destroy all artifacts"))
   (mode (card austere-command) (number 2) (text "Destroy all enchantments"))
   (mode (card austere-command) (number 3) (text "Destroy all creatures with mana value 3 or less"))
   (mode (card austere-command) (number 4) (text "Destroy all creatures with mana value 4 or greater")))

(defrule austere-command-1
   (resolving (ability spell) (card austere-command) (modes $? 1 $?))
   (permanent (id ?p) (types $? Artifact $?))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule austere-command-2
   (resolving (ability spell) (card austere-command) (modes $? 2 $?))
   (permanent (id ?p) (types $? Enchantment $?))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule austere-command-3
   (resolving (ability spell) (card austere-command) (modes $? 3 $?))
   (permanent (id ?p) (types $? Creature $?) (mana-value ?value&:(<= ?value 3)))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule austere-command-4
   (resolving (ability spell) (card austere-command) (modes $? 4 $?))
   (permanent (id ?p) (types $? Creature $?) (mana-value ?value&:(>= ?value 4)))
   =>
   (assert (todo (action destroy) (object ?p))))
