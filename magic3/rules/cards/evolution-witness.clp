; oracle 0515e44eb3d1
; Evolution Witness
; {1}{G}: Adapt 2. (If this creature has no +1/+1 counters on it, put two +1/+1 counters on it.)
; Whenever one or more +1/+1 counters are put on this creature, return target permanent card from your graveyard to your hand.

(deffacts evolution-witness
   (needs-target (ability evolution-witness-1)))

(defrule evolution-witness-adapt
   (choosing (player ?c))
   (permanent (id ?p) (card evolution-witness) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card evolution-witness)
                   (ability evolution-witness-adapt) (cost 1 G))))

(defrule evolution-witness-adapt-resolve
   (resolving (ability evolution-witness-adapt) (source ?p))
   (permanent (id ?p) (counters $?counters))
   (test (= (counter-count +1/+1 ?counters) 0))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 2))))

(defrule evolution-witness-1-trigger
   (happened (id ?event) (action add-counters) (object ?p) (counters $? +1/+1 ?n $?))
   (permanent (id ?p) (card evolution-witness) (controller ?c))
   (test (> ?n 0))
   =>
   (assert (trigger-pending (ability evolution-witness-1) (source ?p) (controller ?c) (event ?event))))

(defrule evolution-witness-1-targets
   (picking (id ?id) (ability evolution-witness-1) (controller ?c))
   (zone-card (id ?card) (zone graveyard) (owner ?c) (types $? ~Instant&~Sorcery $?))
   =>
   (assert (may-pick (for ?id) (object ?card))))

(defrule evolution-witness-1-resolve
   (resolving (ability evolution-witness-1))
   (target (object ?card))
   =>
   (assert (todo (action move) (object ?card) (to hand))))
