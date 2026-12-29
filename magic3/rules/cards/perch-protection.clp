; oracle 783e0cdf079f
; Perch Protection
; Gift an extra turn (You may promise an opponent a gift as you cast this spell. If you do, they take an extra turn after this one.)
; Create four 2/2 blue Bird creature tokens with flying. If the gift was promised, all permanents you control phase out, and until your next turn, your life total can't change and you gain protection from everything.
; Exile Perch Protection.

(deffacts perch-protection
   (cast-option (card perch-protection) (name gift) (gift TRUE)))

(defrule perch-protection
   (resolving (ability spell) (card perch-protection) (controller ?c) (promised ?opponent))
   =>
   (if (neq ?opponent nil) then (assert (todo (action extra-turn) (player ?opponent))))
   (assert (todo (action create-token) (player ?c) (count 4) (name "Bird") (types Creature) (subtypes Bird) (colors U)
                 (keywords flying) (power 2) (toughness 2)))
   (assert (todo (action then) (ability perch-protection-rest))))

; A further step, because the new Birds phase out too.
(defrule perch-protection-promised
   (declare (salience 1))
   (resolving (ability perch-protection-rest) (controller ?c) (promised ~nil))
   =>
   (bind ?all (create$))
   (do-for-all-facts ((?f permanent)) (and (eq ?f:controller ?c) (eq ?f:left FALSE)) (bind ?all (create$ ?all ?f:id)))
   (assert (todo (action phase-out) (objects ?all)))
   (assert (note (name life-cant-change) (data ?c) (duration next-turn) (player ?c)))
   (assert (note (name player-protected) (data ?c) (duration next-turn) (player ?c))))

(defrule perch-protection-exile
   (resolving (ability perch-protection-rest) (object ?spell))
   =>
   (assert (todo (action move) (object ?spell) (to exile))))
