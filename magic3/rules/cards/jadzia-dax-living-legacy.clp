; oracle fedd0ab0f34d
; Jadzia Dax, Living Legacy
; At the beginning of your first main phase, put a +1/+1 counter on Jadzia Dax, then add an amount of {G} equal to the number of counters on her.
; Transfer Symbiont — {2}{G}, Discard this card: Put two +1/+1 counters on target creature.

(deffacts jadzia-dax-living-legacy
   (hand-ability (card jadzia-dax-living-legacy) (does transfer-symbiont) (cost 2 G))
   (needs-target (ability transfer-symbiont)))

(defrule jadzia-dax-1-trigger
   (happened (id ?event) (action begin-step) (step main-1) (player ?c))
   (permanent (id ?p) (card jadzia-dax-living-legacy) (controller ?c))
   =>
   (assert (trigger-pending (ability jadzia-dax-1) (source ?p) (controller ?c) (event ?event))))

(defrule jadzia-dax-1-resolve
   (resolving (ability jadzia-dax-1) (source ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1)))
   (assert (todo (action then) (ability jadzia-dax-mana))))

; It counts every kind of counter on her.
(defrule jadzia-dax-mana
   (resolving (ability jadzia-dax-mana) (source ?p) (controller ?c))
   (permanent (id ?p) (counters $?counters))
   =>
   (assert (todo (action add-mana) (player ?c) (mana (mana-list G (all-counters ?counters))))))

(defrule transfer-symbiont-targets
   (picking (id ?id) (ability transfer-symbiont))
   (permanent (id ?p) (types $? Creature $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule transfer-symbiont-resolve
   (resolving (ability transfer-symbiont))
   (target (object ?p))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 2))))
