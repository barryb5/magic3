; oracle 289a3343ad49
; Space Beleren
; Space sculptor (Space Beleren divides the battlefield into alpha, beta, and gamma sectors.)
; +1: Creatures in each sector can be blocked this turn only by creatures in the same sector.
; -1: Put a +1/+1 counter on each creature in the sector of your choice.
; -5: Destroy all creatures in the sector of your choice.
; The engine asks which sector each creature is in (rule 704.5u).

(deffacts space-beleren
   (loyalty-ability (card space-beleren) (does space-beleren-walls) (loyalty 1))
   (loyalty-ability (card space-beleren) (does space-beleren-counters) (loyalty -1))
   (loyalty-ability (card space-beleren) (does space-beleren-destroy) (loyalty -5)))

(defrule space-beleren-sculptor
   (logical (permanent (id ?self) (prints space-beleren) (timestamp ?t) (left FALSE)))
   =>
   (assert (effect (source ?self) (timestamp ?t) (duration source) (printed TRUE) (affects ?self) (operations layer 6 add-keywords space-sculptor))))

(defrule space-beleren-walls
   (resolving (ability space-beleren-walls))
   =>
   (assert (note (name blocked-in-sector) (duration turn))))

(defrule space-beleren-block
   (note (name blocked-in-sector))
   ?block <- (action (action block) (object ?blocker) (attacker ?attacker))
   (permanent (id ?attacker) (sector ?sector))
   (permanent (id ?blocker) (sector ~?sector))
   =>
   (retract ?block))

(defrule space-beleren-choose
   (resolving (ability ?ability&space-beleren-counters|space-beleren-destroy) (controller ?c))
   =>
   (assert (todo (action choose-sector) (player ?c) (ability (sym-cat ?ability -there)))))

(defrule space-beleren-counters
   (resolving (ability space-beleren-counters-there) (sector ?sector))
   (permanent (id ?p) (types $? Creature $?) (sector ?sector) (left FALSE))
   =>
   (assert (todo (action add-counters) (object ?p) (counters +1/+1 1))))

(defrule space-beleren-destroy
   (resolving (ability space-beleren-destroy-there) (sector ?sector))
   (permanent (id ?p) (types $? Creature $?) (sector ?sector) (left FALSE))
   =>
   (assert (todo (action destroy) (object ?p))))
