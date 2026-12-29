; oracle f9110fd37f9e
; Collective Resistance
; Escalate {G} (Pay this cost for each mode chosen beyond the first.)
; Choose one or more —
; • Destroy target artifact.
; • Destroy target enchantment.
; • Target creature gains hexproof and indestructible until end of turn.

(deffacts collective-resistance
   (modes (card collective-resistance) (min 1) (max 3) (extra-cost G))
   (mode (card collective-resistance) (number 1) (text "Destroy target artifact"))
   (mode (card collective-resistance) (number 2) (text "Destroy target enchantment"))
   (mode (card collective-resistance) (number 3) (text "Target creature gains hexproof and indestructible until end of turn"))
   (needs-target (card collective-resistance) (mode 1) (slot 1))
   (needs-target (card collective-resistance) (mode 2) (slot 2))
   (needs-target (card collective-resistance) (mode 3) (slot 3)))

(defrule collective-resistance-targets-1
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 1))
   (permanent (id ?p) (types $? Artifact $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule collective-resistance-targets-2
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 2))
   (permanent (id ?p) (types $? Enchantment $?))
   =>
   (assert (may-pick (for ?id) (slot 2) (object ?p))))

(defrule collective-resistance-targets-3
   (picking (id ?id) (ability spell) (card collective-resistance) (mode 3))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (slot 3) (object ?p))))

(defrule collective-resistance-destroy
   (resolving (ability spell) (card collective-resistance))
   (target (slot 1|2) (object ?p))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule collective-resistance-protect
   (declare (salience -1))
   (resolving (ability spell) (card collective-resistance) (timestamp ?t))
   (target (slot 3) (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords hexproof indestructible))))
