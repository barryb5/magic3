; oracle 9c077d90c3d3
; Heliod's Intervention
; Choose one —
; • Destroy X target artifacts and/or enchantments.
; • Target player gains twice X life.

(deffacts heliods-intervention
   (modes (card heliods-intervention) (min 1) (max 1))
   (mode (card heliods-intervention) (number 1) (text "Destroy X target artifacts and/or enchantments"))
   (mode (card heliods-intervention) (number 2) (text "Target player gains twice X life"))
   (needs-target (card heliods-intervention) (mode 1) (min X) (max X))
   (needs-target (card heliods-intervention) (mode 2) (slot 2)))

(defrule heliods-intervention-targets-1
   (picking (id ?id) (ability spell) (card heliods-intervention) (mode 1))
   (permanent (id ?p) (types $? Artifact|Enchantment $?))
   =>
   (assert (may-pick (for ?id) (object ?p))))

(defrule heliods-intervention-targets-2
   (picking (id ?id) (ability spell) (card heliods-intervention) (mode 2))
   (player (id ?p))
   =>
   (assert (may-pick (for ?id) (slot 2) (player ?p))))

(defrule heliods-intervention-destroy
   (resolving (ability spell) (card heliods-intervention))
   (target (slot 1) (object ?p))
   =>
   (assert (todo (action destroy) (object ?p))))

(defrule heliods-intervention-life
   (resolving (ability spell) (card heliods-intervention) (x ?x))
   (target (slot 2) (player ?p))
   =>
   (assert (todo (action gain-life) (player ?p) (amount (* 2 ?x)))))
