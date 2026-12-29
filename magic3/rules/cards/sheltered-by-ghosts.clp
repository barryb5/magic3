; oracle e1a128ed4e11
; Sheltered by Ghosts
; Enchant creature you control
; When this Aura enters, exile target nonland permanent an opponent controls until this Aura leaves the battlefield.
; Enchanted creature gets +1/+0 and has lifelink and ward {2}.

(deffacts sheltered-by-ghosts
   (enchant (card sheltered-by-ghosts) (types Creature) (controller you))
   (attached-gets (card sheltered-by-ghosts) (operations layer 6 add-keywords lifelink ward-2 layer 7c power 1))
   (needs-target (ability sheltered-by-ghosts-1)))

(defrule sheltered-by-ghosts-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card sheltered-by-ghosts) (controller ?c))
   =>
   (assert (trigger-pending (ability sheltered-by-ghosts-1) (source ?p) (controller ?c) (event ?event))))

(defrule sheltered-by-ghosts-1-targets
   (picking (id ?id) (ability sheltered-by-ghosts-1) (controller ?c))
   (permanent (id ?p) (controller ~?c) (types $?types&:(not (member$ Land ?types))))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule sheltered-by-ghosts-1-resolve
   (resolving (ability sheltered-by-ghosts-1) (source ?p))
   (target (object ?target))
   =>
   (exile-until-left ?p ?target))
