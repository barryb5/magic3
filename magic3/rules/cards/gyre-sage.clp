; oracle 63252473ed83
; Gyre Sage
; Evolve (Whenever a creature you control enters, if that creature has greater power or toughness than this creature, put a +1/+1 counter on this creature.)
; {T}: Add {G} for each +1/+1 counter on this creature.

; Evolve is in 3-keywords.clp.
(defrule gyre-sage-mana
   (choosing (player ?c))
   (permanent (id ?p) (card gyre-sage) (controller ?c) (tapped FALSE) (counters $?counters))
   (test (> (counter-count +1/+1 ?counters) 0))
   =>
   (assert (action (action mana) (player ?c) (object ?p) (card gyre-sage) (tap TRUE)
                   (adds (mana-times G (counter-count +1/+1 ?counters))))))
