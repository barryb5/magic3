; oracle 75cd40ccde9f
; Simic Growth Chamber
; This land enters tapped.
; When this land enters, return a land you control to its owner's hand.
; {T}: Add {G}{U}.

(deffacts simic-growth-chamber
   (enters-tapped (card simic-growth-chamber))
   (taps-for (card simic-growth-chamber) (mana GU)))

(defrule simic-growth-chamber-1-trigger
   (happened (id ?event) (action enter-battlefield) (object ?p))
   (permanent (id ?p) (card simic-growth-chamber) (controller ?c))
   =>
   (assert (trigger-pending (ability simic-growth-chamber-1) (source ?p) (controller ?c) (event ?event))))

(defrule simic-growth-chamber-1-resolve
   (resolving (ability simic-growth-chamber-1) (controller ?c))
   =>
   (assert (todo (action choose) (player ?c) (count 1) (least 1) (ability simic-growth-chamber-return)
                 (reason "Return a land to its owner's hand."))))

(defrule simic-growth-chamber-choices
   (picking (id ?id) (ability simic-growth-chamber-return) (controller ?c))
   (permanent (id ?land) (controller ?c) (types $? Land $?))
   =>
   (assert (may-pick (for ?id) (object ?land))))

(defrule simic-growth-chamber-return
   (resolving (ability simic-growth-chamber-return))
   (chosen (object ?land))
   =>
   (assert (todo (action move) (object ?land) (to hand))))
