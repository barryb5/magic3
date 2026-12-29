; oracle 81aa608819c7
; Storm the Seedcore
; Distribute four +1/+1 counters among up to four target creatures you control. Creatures you control gain vigilance and trample until end of turn.

(deffacts storm-the-seedcore
   (needs-target (card storm-the-seedcore) (min 0) (max 4) (divide 4)))

(defrule storm-the-seedcore-targets
   (picking (id ?id) (ability spell) (card storm-the-seedcore) (controller ?c))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule storm-the-seedcore-counters
   (resolving (ability spell) (card storm-the-seedcore))
   (target (object ?p) (share ?n))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 ?n))))

(defrule storm-the-seedcore-keywords
   (resolving (ability spell) (card storm-the-seedcore) (controller ?c) (timestamp ?t))
   (permanent (id ?p) (controller ?c) (types $? Creature $?))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p)
                   (operations layer 6 add-keywords vigilance trample))))
