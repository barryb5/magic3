; oracle 12c9e8c5236d
; Witch's Clinic
; {T}: Add {C}.
; {2}, {T}: Target commander gains lifelink until end of turn.

(deffacts witchs-clinic
   (taps-for (card witchs-clinic) (mana C))
   (needs-target (ability witchs-clinic-1)))

(defrule witchs-clinic-1
   (choosing (player ?c))
   (permanent (id ?p) (card witchs-clinic) (controller ?c))
   =>
   (assert (action (action activate) (player ?c) (object ?p) (card witchs-clinic) (ability witchs-clinic-1)
                   (cost 2) (tap TRUE))))

(defrule witchs-clinic-1-targets
   (picking (id ?id) (ability witchs-clinic-1))
   (permanent (id ?p) (commander TRUE))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule witchs-clinic-1-resolve
   (resolving (ability witchs-clinic-1) (timestamp ?t))
   (target (object ?p))
   =>
   (assert (effect (timestamp ?t) (duration turn) (affects ?p) (operations layer 6 add-keywords lifelink))))
